#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess
import tempfile

import yaml
from shell_test_helpers import bash_executable, bash_path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = [
    ROOT / ".github/workflows/release_wrt.yml",
    ROOT / ".github/workflows/build_wrt.yml",
]


def workflow_steps(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["build"]["steps"]


def step_named(steps, name):
    return next(step for step in steps if step.get("name") == name)


for workflow in WORKFLOWS:
    text = workflow.read_text(encoding="utf-8")
    assert "hashFiles(" not in text, f"legacy repo_flag scan remains in {workflow.name}"
    steps = workflow_steps(workflow)
    cache = step_named(steps, "Cache Dependencies")
    key = cache["with"]["key"]
    restores = cache["with"]["restore-keys"].splitlines()
    assert "${{ env.REPO_HASH }}" in key
    assert all("${{ env.REPO_HASH }}" in item for item in restores)
    model_key = "${{ inputs.model }}" if workflow.name == "release_wrt.yml" else "${{ matrix.model }}"
    if workflow.name == "release_wrt.yml":
        deletion = step_named(steps, "Delete Old Cache")["run"]
        assert "${{ env.REPO_HASH }}" in deletion
    else:
        assert all("gh cache delete" not in step.get("run", "") for step in steps), (
            "Build WRT must be able to upload firmware with a read-only workflow token"
        )
        upload = step_named(steps, "Upload Firmware")
        verify = step_named(steps, "Verify Firmware")
        assert steps.index(upload) == steps.index(verify) + 1
        assert steps.index(step_named(steps, "Build Firmware")) < steps.index(verify)
        assert "${{ steps.verified.outputs.directory }}" in upload["with"]["path"]
        assert upload["with"]["if-no-files-found"] == "error"
    logs = step_named(steps, "Upload Build Logs")
    assert logs["if"] == "${{ !cancelled() }}"
    assert logs["with"]["path"] == "./action_build/logs/"
    assert model_key in logs["with"]["name"]
    assert steps.index(logs) > steps.index(step_named(steps, "Build Firmware"))
    assert step_named(steps, "Machine Information (Post-build)")["if"] == "${{ !cancelled() }}"
    for dimension in [
        "${{ matrix.os }}",
        model_key,
        "${{ env.ADD_CONFIG_FRAGMENTS_KEY }}",
        "${{ env.REMOVE_CONFIG_FRAGMENTS_KEY }}",
        "${{ env.BUILD_DATE }}",
    ]:
        assert dimension in key, f"{workflow.name} cache key lost {dimension}"

release_steps = workflow_steps(WORKFLOWS[0])
release_events = yaml.safe_load(WORKFLOWS[0].read_text(encoding="utf-8"))[True]
for event in ("workflow_dispatch", "workflow_call"):
    assert release_events[event]["inputs"].get("skip_cleanup") == {
        "description": "Preserve existing releases, workflow runs and caches",
        "type": "boolean",
        "required": False,
        "default": False,
    }, f"{event} must expose the optional release cleanup switch"
for name in ("Delete Old Cache", "Cleanup Old Releases", "Cleanup Old Workflow Runs"):
    assert step_named(release_steps, name).get("if") == "${{ !inputs.skip_cleanup }}"
release_inputs = step_named(release_steps, "Release Firmware")["with"]
assert release_inputs.get("target_commitish") == "${{ github.sha }}"
assert release_inputs["tag_name"] == "${{ inputs.model }}_${{ env.BUILD_DATE }}"
assert release_inputs.get("name") == "${{ env.RELEASE_TITLE }}", "Release must have a human-readable title"

metadata = step_named(release_steps, "Prepare Release Body")
assert metadata["env"]["MODEL"] == "${{ inputs.model }}"
models = release_events["workflow_dispatch"]["inputs"]["model"]["options"]
with tempfile.TemporaryDirectory() as work:
    directory = Path(work)
    firmware = directory / "firmware"
    firmware.mkdir()
    (firmware / "target.manifest").write_text("kernel - 6.18.41~abc-r1\nluci-app-adguardhome - 1.0-r9\n")
    (directory / "openwrt_s905d_n1_R26.11.18_k6.6.120-flippy-94+.img.gz").touch()
    env_file = directory / "github_env"
    env = dict(os.environ, GITHUB_ENV=bash_path(env_file), PACKAGED_OUTPUTPATH=bash_path(directory),
               BUILD_DATE="26.12.13_04.05.06")
    shell = [bash_executable(), "-eo", "pipefail", "-c"]
    subprocess.run([*shell, step_named(release_steps, "Get Kernel Version")["run"]],
                   cwd=directory, env=env, check=True)
    assert env_file.read_text().strip() == "KVER=6.18.41"
    env["KVER"] = "6.18.41"
    titles = {}
    for model in models:
        env_file.write_text("")
        subprocess.run([*shell, metadata["run"]], cwd=directory, env=dict(env, MODEL=model), check=True)
        values = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines())
        title = titles[model] = values["RELEASE_TITLE"]
        branch = "LiBwrt" if model.endswith("_libwrt") else "ImmortalWrt"
        kernel = "6.6.120" if model == "n1_immwrt" else "6.18.41"
        assert title.endswith(f" · {branch} · 内核 {kernel} · 2026-12-13"), title
        body = (directory / "release_body.txt").read_text(encoding="utf-8")
        assert kernel in body and "luci-app-adguardhome" in body
        if model.startswith("jdcloud_ipq60xx_"):
            assert title.startswith("京东云 AX6600 · ")
            assert all(name in body for name in ("雅典娜", "亚瑟", "太乙", "AX5"))
    assert len(set(titles.values())) == len(models)

select_index = next(
    index for index, step in enumerate(release_steps) if step.get("name") == "Select Packit Rootfs"
)
packit_index = next(
    index
    for index, step in enumerate(release_steps)
    if step.get("uses") == "unifreq/openwrt_packit@8007d3efd49bb42aa20c5755a50af21dc7a438e1"
)
select_step = release_steps[select_index]
packit_step = release_steps[packit_index]
assert select_index < packit_index
assert select_step["if"] == packit_step["if"]
assert select_step["run"] == "bash ./wrt_core/ci/select_packit_rootfs.sh"
assert packit_step["env"]["OPENWRT_ARMVIRT"] == "${{ env.OPENWRT_ARMVIRT }}"
assert packit_step["env"]["PACKAGE_SOC"] == "s905d"
assert packit_step["env"]["KERNEL_VERSION_NAME"] == "6.6.y"

print(f"Workflow cache, Packit inputs and {len(titles)} release titles: PASS")
