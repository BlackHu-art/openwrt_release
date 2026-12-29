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
            if method == "DELETE" and response.status == 204:
                return None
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


def release_body(model, kernel, plugins, images, *, root, sha, source, run, build_attempt, attempt, checksum):
    device = model.rsplit("_", 1)[0]
    devices = DEVICES[device]
    if device == "jdcloud_ipq60xx":
        devices = "京东云雅典娜（RE-CS-02）、亚瑟（RE-SS-01）、太乙（RE-CS-07）、红米 AX5 京东云版"
    lines = [f"**适用机型**：{devices}", "",
             f"- 📦 内核版本：`{kernel}`",
             "- 🔧 默认 LAN 地址：`10.0.0.1`"]
    # Only boards handled by patches/992_set-wifi-uci.sh get this initial key.
    if device in {"aliyun_ap8220", "cmcc_rax3000m", "gemtek_w1701k", "jdcloud_ipq60xx",
                  "link_nn6000v2", "linksys_mx4x00", "qihoo_360v6", "redmi_ax5", "redmi_ax6"}:
        note = "（不含太乙）" if device == "jdcloud_ipq60xx" else ""
        lines.append(f"- 📶 初始 Wi-Fi 密码：`12345678`{note}")

    hint = {
        "jdcloud_ipq60xx": "请按机身板号选择升级文件。红米 AX5 京东云版对应 `redmi_ax5-jdcloud`。",
        "linksys_mx4x00": "MX4200 请区分 v1 和 v2，MX4300 请选择文件名含 `mx4300` 的镜像。",
        "redmi_ax6": "请按当前分区布局选择 `redmi_ax6-stock` 或 `redmi_ax6` 镜像。",
        "x64": "提供 ext4 和 squashfs 两种 EFI 镜像，请按所需文件系统选择。",
        "n1": "请下载 Packit 打包的 `.img.gz` 镜像，校验通过后再写入启动介质。",
    }.get(device, "升级已有系统时，请核对硬件版本和分区布局，再选择对应的 `sysupgrade` 镜像。")
    lines.extend(["", hint])
    if plugins:
        apps = sorted(set(plugins))
        require(all(re.fullmatch(r"luci-app-[A-Za-z0-9_-]+", app) for app in apps),
                "Invalid LuCI plugin name")
        width = max(29, max(map(len, apps)) + 1)
        lines.extend(["", "🧩 Installed Plugins:", "```"])
        for start in range(0, len(apps), 3):
            lines.append("".join(app.ljust(width) for app in apps[start:start + 3]).rstrip())
        lines.append("```")

    lines.extend(["", "<details>", "<summary>镜像文件、SHA-256 校验与编译记录</summary>", "",
                  "**主要镜像**", ""])
    lines.extend(f"- `{name}`" for name in images)
    lines.extend(["", "**下载校验**", "",
                  f"将镜像和本页的 `{SUMS}` 放在同一目录，运行以下命令，确认所选文件显示 `OK`。", "",
                  "```sh", f"sha256sum --ignore-missing -c {SUMS}", "```", "",
                  f"校验清单 SHA-256：`{checksum}`", "",
                  "**编译记录**", "",
                  f"- 设备配置 [`{model}`]({root}/blob/{sha}/wrt_core/compilecfg/{model}.ini)",
                  f"- 项目提交 [`{sha}`]({root}/commit/{sha})",
                  f"- 固件源码 `{source}`",
                  f"- [Actions #{run}]({root}/actions/runs/{run}/attempts/{build_attempt})，发布尝试 {attempt}",
                  "", "</details>"])
    return "\n".join(lines)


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
    plugins = {item for m in folder.glob("*.manifest")
               for item in re.findall(r"^luci-app-[A-Za-z0-9_-]+", m.read_text(), re.M)}
    body = release_body(model, kernel, plugins, [image.name for image in primary],
                        root=root, sha=sha, source=source, run=run, build_attempt=build_attempt,
                        attempt=attempt, checksum=hashes[SUMS])
    # Creating a ref is atomic. A collision must fail before any release mutation.
    ref = "refs/tags/" + tag
    created = api("POST", "git/refs", {"ref": ref, "sha": sha})

    def check_ref(record):
        require(record["ref"] == ref and record["object"]["type"] == "commit"
                and record["object"]["sha"] == sha, "Tag is not bound to the requested commit")

    check_ref(created)
    draft = api("POST", "releases", {"tag_name": tag, "target_commitish": sha, "name": title(model, kernel, day),
                                    "body": body, "draft": True, "prerelease": False})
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
