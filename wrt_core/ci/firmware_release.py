#!/usr/bin/env python3
"""Create a new tag and publish only the verified files from this build."""
import argparse
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import time
from urllib.parse import urlencode

from firmware_outputs import CORE, N1, select_models, verify_images

DEVICES = {
    "aliyun_ap8220": "阿里云 AP8220",
    "cmcc_rax3000m": "中国移动 RAX3000M",
    "gemtek_w1701k": "Gemtek W1701K",
    "jdcloud_ax6000": "京东云 AX6000（百里）",
    "jdcloud_ipq60xx": "京东云 AX6600",
    "link_nn6000v2": "Link NN6000v2",
    "linksys_mx4x00": "Linksys MX4200 v1/v2、MX4300",
    "n1": "斐讯 N1",
    "qihoo_360v6": "奇虎 360 V6",
    "redmi_ax5": "红米 AX5",
    "redmi_ax6": "红米 AX6",
    "supergateway_s20m": "Supergateway S20M",
    "x64": "x86-64",
    "zn_m2": "兆能 M2",
}
SUMS = "sha256sums.txt"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def core_commit(model):
    require(select_models(model) == [model], "Expected one device configuration")
    ini = (CORE / "compilecfg" / (model + ".ini")).read_text(encoding="utf-8")
    commits = re.findall(r"^COMMIT_HASH=([a-f0-9]{40})$", ini, re.M)
    require(len(commits) == 1, "Missing pinned firmware source")
    return commits[0]


def title(model, kernel, day):
    device, variant = model.rsplit("_", 1)
    distribution = {"immwrt": "ImmortalWrt", "libwrt": "LiBwrt"}[variant]
    return f"{DEVICES[device]} · {distribution} · 内核 {kernel} · {day}"


def kernel_version(folder, model):
    if model == N1:
        names = [p.name for p in folder.glob("*.img.gz")]
        match = re.search(r"_k(\d+\.\d+\.\d+)", names[0]) if len(names) == 1 else None
        require(match, "Expected one Packit kernel")
        return match[1]
    versions = set()
    for path in folder.glob("*.manifest"):
        found = re.findall(r"^kernel[ \t]+(?:-[ \t]+)?(\d+\.\d+\.\d+)", path.read_text(), re.M)
        require(len(found) == 1, f"Missing or ambiguous kernel in {path.name}")
        versions.update(found)
    require(len(versions) == 1, "Expected one kernel version in manifests")
    return versions.pop()


def archive_name(model, kernel):
    return f"kmods_{model}_{kernel}.tar.gz"


def package_kmods(workspace, model):
    require(model != N1, "Packit replaces the original kernel")
    folder = workspace / "firmware"
    kernel = kernel_version(folder, model)
    base = workspace / "action_build/bin"
    modules = sorted(p for p in base.rglob("kmod*") if p.suffix in (".ipk", ".apk")
                     and not p.is_symlink() and p.is_file())
    require(modules, "No kernel modules from this build")
    with tarfile.open(folder / archive_name(model, kernel), "x:gz") as archive:
        for item in modules:
            require(item.stat().st_size, f"Invalid module {item.name}")
            archive.add(item, arcname=item.relative_to(base), recursive=False)
    print(f"Packaged {len(modules)} kernel modules")


def files(folder):
    result = {}
    for path in sorted(folder.iterdir()):
        require(path.is_file() and not path.is_symlink() and path.stat().st_size > 0
                and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._+-]*", path.name),
                f"Unexpected release input {path.name}")
        result[path.name] = digest(path)
    return result


def checksums(entries):
    return "".join(f"{sha}  {name}\n" for name, sha in entries.items() if name != SUMS).encode()


def write_checksums(folder):
    data = checksums(files(folder))
    (folder / SUMS).write_bytes(data)
    return digest(folder / SUMS)


def validate(folder, model, checksum_sha):
    hashes = files(folder)
    require(hashes.get(SUMS) == checksum_sha and (folder / SUMS).read_bytes() == checksums(hashes),
            "The build checksum or release file list changed")
    primary = verify_images(model, folder)
    kernel = kernel_version(folder, model)
    if model == N1:
        require(set(hashes) == {primary[0].name, SUMS}, "N1 must contain only Packit image and checksums")
    else:
        name = archive_name(model, kernel)
        require([f for f in hashes if f.startswith("kmods_")] == [name], "Wrong kernel module archive")
        with tarfile.open(folder / name, "r:gz") as modules:
            members = modules.getmembers()
            require(members and all(m.isfile() and m.size and not m.name.startswith("/")
                                    and ".." not in PurePosixPath(m.name).parts
                                    and PurePosixPath(m.name).name.startswith("kmod")
                                    and m.name.endswith((".ipk", ".apk")) for m in members),
                    "Unexpected kernel module archive contents")
    return hashes, kernel, primary


def github(method, path, data=None):
    """Never replay a write with an uncertain result, or follow redirects."""
    upload = isinstance(data, Path)
    host = "uploads.github.com" if upload else "api.github.com"
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "wrt-release",
               "Accept": "application/vnd.github+json"}
    if upload:
        headers.update({"Content-Type": "application/octet-stream", "Content-Length": str(data.stat().st_size)})
    elif data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    url = "/repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path
    for attempt in range(4):
        connection = http.client.HTTPSConnection(host, timeout=300)
        try:
            if upload:
                with data.open("rb") as stream:
                    connection.request(method, url, stream, headers)
            else:
                connection.request(method, url, data, headers)
            response = connection.getresponse()
            payload = response.read()
            if 200 <= response.status < 300:
                return json.loads(payload)
            # Only retry writes explicitly rejected by the rate limiter. An
            # ambiguous timeout or server error must leave the draft alone.
            delay = response.getheader("Retry-After", "")
            if (response.status in (403, 429) and attempt < 3 and delay.isdecimal()
                    and 0 < int(delay) <= 300):
                time.sleep(int(delay))
                continue
            if method != "GET" or response.status < 500 or attempt == 3:
                raise RuntimeError(f"{method} {path} returned {response.status}: {payload[:400]!r}")
        except (OSError, http.client.HTTPException):
            if method != "GET" or attempt == 3:
                raise
        finally:
            connection.close()
        time.sleep(2 ** attempt)


def check_assets(record, folder, hashes):
    assets = record["assets"]
    require(len(assets) == len(hashes) and {x["name"] for x in assets} == set(hashes),
            "Release asset list mismatch")
    for asset in assets:
        name = asset["name"]
        require(asset["state"] == "uploaded" and asset["size"] == (folder / name).stat().st_size
                and asset.get("digest") == "sha256:" + hashes[name], f"Release asset mismatch: {name}")


def publish(folder, model, api=github):
    env = os.environ
    sha, run, attempt = env["GITHUB_SHA"], env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    build_attempt = env["BUILD_ATTEMPT"]
    require(env["GITHUB_REF"] == "refs/heads/master" and re.fullmatch("[a-f0-9]{40}", sha),
            "Releases must use a master commit")
    require(all(re.fullmatch("[1-9][0-9]*", n) for n in (run, attempt, build_attempt))
            and int(build_attempt) <= int(attempt), "Invalid build identity")
    source = core_commit(model)
    require(source == env["CORE_SHA"], "Firmware source does not match the device lock")
    day = datetime.datetime.strptime("20" + env["BUILD_DATE"], "%Y.%m.%d_%H.%M.%S").date()
    hashes, kernel, primary = validate(folder, model, env["CHECKSUM_SHA"])
    tag = f"{model}_k{kernel}_{day:%Y%m%d}_r{run}.{attempt}_{sha[:12]}"
    root = "https://github.com/" + env["GITHUB_REPOSITORY"]
    devices = DEVICES[model.rsplit("_", 1)[0]]
    if model.startswith("jdcloud_ipq60xx_"):
        devices = "京东云雅典娜（RE-CS-02）、亚瑟（RE-SS-01）、太乙（RE-CS-07）、红米 AX5 京东云版"
    plugins = sorted({item for m in folder.glob("*.manifest")
                      for item in re.findall(r"^luci-app-[A-Za-z0-9_-]+", m.read_text(), re.M)})
    body = [f"适用机型为 {devices}。请核对硬件版本、分区布局及升级方式。", "",
            f"- 配置 `{model}`，内核 `{kernel}`",
            f"- 项目提交 [`{sha}`]({root}/commit/{sha})",
            f"- 固件源码 `{source}`，见[配置文件]({root}/blob/{sha}/wrt_core/compilecfg/{model}.ini)",
            f"- [编译记录]({root}/actions/runs/{run}/attempts/{build_attempt})，发布尝试 {attempt}",
            f"- `{SUMS}` 的 SHA-256 为 `{hashes[SUMS]}`", "", "### 主要镜像", ""]
    body.extend(f"- `{image.name}`" for image in primary)
    body.extend(["", "下载对应文件后，在同一目录执行 `sha256sum --ignore-missing -c sha256sums.txt`，核对所选文件显示 OK。"])
    if model == N1:
        body.append("N1 使用 Packit 最终镜像，原始 ARM 内核模块与该镜像不配套。")
    if plugins:
        body.extend(["", "### 构建清单中的管理界面插件", "", "、".join(plugins)])
    # Creating a ref is atomic. A collision must fail before any release mutation.
    ref = "refs/tags/" + tag
    created = api("POST", "git/refs", {"ref": ref, "sha": sha})

    def check_ref(record):
        require(record["ref"] == ref and record["object"]["type"] == "commit"
                and record["object"]["sha"] == sha, "Tag is not bound to the requested commit")

    check_ref(created)
    draft = api("POST", "releases", {"tag_name": tag, "target_commitish": sha, "name": title(model, kernel, day),
                                    "body": "\n".join(body), "draft": True, "prerelease": False})
    path = f"releases/{draft['id']}"

    def check_release(record, is_draft):
        # GitHub can ignore target_commitish for an existing tag. Check the
        # actual ref before and after publication, including its full SHA.
        require(record["id"] == draft["id"] and record["draft"] is is_draft and record["tag_name"] == tag
                and not record["prerelease"], "Release identity changed")

    check_release(draft, True)
    require(not draft["assets"], "Expected a fresh draft")
    for name, sha256 in hashes.items():
        api("POST", path + "/assets?" + urlencode({"name": name}), folder / name)
        print(f"{sha256}  {name}", flush=True)
    for is_draft in (True, False):
        check_ref(api("GET", "git/ref/tags/" + tag))
        record = api("GET", path)
        check_release(record, is_draft)
        check_assets(record, folder, hashes)
        if is_draft:
            # Only this invocation's new draft can be published.
            api("PATCH", path, {"draft": False})
    print(f"Published {record['html_url']} ({len(hashes)} assets)")
    return record["html_url"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["kmods", "publish"])
    args = parser.parse_args()
    model = os.environ["BUILD_DEVICE"]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    require(head == os.environ["GITHUB_SHA"], "Wrong project checkout")
    if args.action == "kmods":
        package_kmods(Path.cwd(), model)
    else:
        result = publish(Path("staged"), model)
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"- [{model}]({result})", file=summary)
