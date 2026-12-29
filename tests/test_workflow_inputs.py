#!/usr/bin/env python3
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = [
    ROOT / ".github/workflows/release_device.yml",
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
    model_key = "${{ inputs.model }}" if workflow.name == "release_device.yml" else "${{ matrix.model }}"
    if workflow.name == "release_device.yml":
        assert all("gh cache delete" not in step.get("run", "") for step in steps)
        verify = step_named(steps, "Verify Firmware")
        upload = step_named(steps, "Stage Release Files")
        assert steps.index(upload) == steps.index(verify) + 1
        assert upload["with"]["if-no-files-found"] == "error"
        assert "steps.verified.outputs.directory" in upload["with"]["path"]
        assert "firmware_outputs.py verify" in verify["run"]
        assert "git -C action_build rev-parse HEAD" in verify["run"]
        assert "PRECLONE_COMMIT_HASH" in verify["run"]
        kmods = step_named(steps, "Package Kmods")
        assert "inputs.model != 'n1_immwrt'" in kmods["if"]
        assert steps.index(kmods) < steps.index(verify)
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
ci = ROOT / ".github/workflows"
sys.path.insert(0, str(ROOT / "wrt_core/ci"))
from firmware_outputs import select_models

def read(name):
    return yaml.safe_load((ci / name).read_text(encoding="utf-8"))

for workflow in ci.glob("*.yml"):
    raw = workflow.read_text()
    for forbidden in ("gh cache delete", "gh release delete", "gh run delete", "cleanup-tag", "KEEP_RUNS",
                      "KEEP_RELEASE", "skip_cleanup", "action-gh-release", " --clobber", "-X DELETE"):
        assert forbidden not in raw, (workflow.name, forbidden)
    if workflow.name != "cleanup_history.yml":
        assert "actions: write" not in raw and "cleanup_history.py" not in raw

cleanup = read("cleanup_history.yml")
events = cleanup.get("on", cleanup.get(True))
assert set(events) == {"workflow_dispatch", "workflow_run"}
assert events["workflow_run"] == {
    "types": ["completed"], "branches": ["master"],
    "workflows": [read(name + ".yml")["name"] for name in ("build_wrt", "release_wrt", "release_wrt_all")],
}
assert events["workflow_dispatch"]["inputs"]["mode"]["default"] == "preview"
assert cleanup["permissions"] == {} and cleanup["concurrency"]["cancel-in-progress"] is False
job = cleanup["jobs"]["cleanup"]
assert job["permissions"] == {"contents": "write", "actions": "write"}
for guard in ("refs/heads/master", "conclusion == 'success'", "head_repository.full_name == github.repository",
              "workflow_run.event == 'workflow_dispatch'", "head_branch == 'master'"):
    assert guard in job["if"]
checkout, clean = job["steps"]
assert checkout["uses"].startswith("actions/checkout@")
assert checkout["with"] == {"ref": "${{ github.sha }}", "persist-credentials": False}
assert clean["run"] == "python3 -u wrt_core/ci/cleanup_history.py"
assert "'Build WRT' && 'runs'" in clean["env"]["MODE"]

entry = read("release_wrt.yml")
triggers = entry.get("on", entry.get(True))
assert set(triggers) == {"workflow_dispatch", "workflow_call"}
models = triggers["workflow_dispatch"]["inputs"]["model"]["options"]
assert sorted(models) == select_models("all")
build = entry["jobs"]["build"]
assert set(build["needs"]) == {"ssrplus-gate", "devices"}
assert build["strategy"]["fail-fast"] is False
assert "needs.devices.outputs.models" in build["strategy"]["matrix"]["model"]
assert build["uses"] == "./.github/workflows/release_device.yml"
assert "firmware_outputs.py matrix" in entry["jobs"]["devices"]["steps"][-1]["run"]
batch = read("release_wrt_all.yml")["jobs"]["release"]
assert batch["uses"] == "./.github/workflows/release_wrt.yml"
assert batch["with"]["model"] == "all"
device = read("release_device.yml")
assert set(device.get("on", device.get(True))) == {"workflow_call"}
jobs = device["jobs"]
assert jobs["build"]["permissions"] == {"contents": "read"}
assert "artifact-id" in jobs["build"]["outputs"]["artifact"]
publish = jobs["publish"]
assert publish["permissions"] == {"contents": "write"} and publish["needs"] == "build"
assert "refs/heads/master" in publish["if"]
download = step_named(publish["steps"], "Retrieve Verified Files")
assert download["with"]["artifact-ids"] == "${{ needs.build.outputs.artifact }}"
assert download["with"]["digest-mismatch"] == "error"
publisher = step_named(publish["steps"], "Publish New Release")
assert publisher["run"] == "python3 wrt_core/ci/firmware_release.py publish"
for key in ["CHECKSUM_SHA", "CORE_SHA", "BUILD_ATTEMPT", "BUILD_DATE"]:
    assert "needs.build.outputs." in publisher["env"][key]
assert "GH_TOKEN" in publisher["env"]
assert "GITHUB_TOKEN" not in device.get("env", {})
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

print(f"Workflow cache, Packit inputs and {len(models)} release configurations: PASS")
