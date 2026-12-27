#!/usr/bin/env python3
"""Exercise the real Xray recipe gate without downloads or firmware builds."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "wrt_core/modules/xray_core_compat.sh"
FIXTURE = ROOT / "maintenance/plugins/ssrplus/upstream-v198.2/xray-core"
BASH = os.environ.get("BASH") or shutil.which("bash")
if os.name == "nt" and not BASH:
    BASH = "C:/Program Files/Git/bin/bash.exe"


class XrayRecipeCompatibility(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xray-core-compat-")
        self.addCleanup(self.temp.cleanup)
        self.build = Path(self.temp.name)
        self.feed = self.build / "feeds/custom_feed"
        self.package = self.feed / "xray-core"
        shutil.copytree(FIXTURE, self.package)
        self.recipe = self.package / "Makefile"
        self.go_recipe = self.build / "feeds/packages/lang/golang/golang/Makefile"
        self.go_recipe.parent.mkdir(parents=True)
        self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_PATCH:=3\n", encoding="utf-8")
        self.env = os.environ.copy()
        # Exercise the helper's own no-write guarantee even when the test
        # environment wrapper disables bytecode globally for other suites.
        self.env.pop("PYTHONDONTWRITEBYTECODE", None)
        self.env.update(BASE_PATH=(ROOT / "wrt_core").as_posix(),
                        BUILD_DIR=self.build.as_posix(),
                        XRAY_PACKAGE=self.package.as_posix(), TEST_PYTHON=Path(sys.executable).as_posix())

    def apply(self):
        command = ('python3() { "$TEST_PYTHON" "$@"; }; if [ -f "$BASE_PATH/modules/xray_core_compat.sh" ]; then '
                   '. "$BASE_PATH/modules/xray_core_compat.sh" || exit; '
                   'fix_xray_core_compat "$XRAY_PACKAGE"; fi')
        return subprocess.run([BASH, "--noprofile", "--norc", "-c", command],
                              env=self.env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)

    def snapshot(self):
        return {p.relative_to(self.build).as_posix(): p.read_bytes()
                for p in self.build.rglob("*") if p.is_file()}

    def assert_rejected_without_changes(self, expected):
        before = self.snapshot()
        result = self.apply()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(expected, result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_reviewed_fw_recipe_is_derived_without_changing_private_protocol_patches(self):
        before = self.snapshot()
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(list((self.package / "patches").glob("*.patch"))), 10)
        after = self.snapshot()
        recipe_path = self.recipe.relative_to(self.build).as_posix()
        self.assertNotEqual(after.pop(recipe_path), before.pop(recipe_path))
        self.assertEqual(after, before)
        self.assertIn(b"PKG_RELEASE:=5\n", self.recipe.read_bytes())
        self.assertIn(b"\nBuild/InstallDev:=\n", self.recipe.read_bytes())
        self.assertIn(b"PKG_RELEASE:=2\n", (FIXTURE / "Makefile").read_bytes())

    def test_every_private_protocol_patch_is_required_and_verified(self):
        for patch in sorted((self.package / "patches").glob("*.patch")):
            original = patch.read_bytes()
            for mutation in ("missing", "modified"):
                with self.subTest(patch=patch.name, mutation=mutation):
                    if mutation == "missing":
                        patch.unlink()
                    else:
                        patch.write_bytes(original + b"\n# unreviewed patch\n")
                    self.assert_rejected_without_changes(patch.name)
                    patch.write_bytes(original)

    def test_extra_patch_is_rejected_before_build(self):
        (self.package / "patches/999-unreviewed.patch").write_bytes(b"unreviewed")
        self.assert_rejected_without_changes("999-unreviewed.patch")

    def test_official_recipe_without_fw_patches_is_rejected(self):
        shutil.rmtree(self.package / "patches")
        official = ROOT / "tests/fixtures/proxy-cores/small-package-3d560925/xray-core/Makefile"
        self.recipe.write_bytes(official.read_bytes())
        self.assert_rejected_without_changes("xray-core")

    def test_recipe_gate_needs_no_removed_proxy_generator(self):
        for plugin in ("passwall", "passwall2"):
            self.assertFalse((self.feed / ("luci-app-" + plugin)).exists())
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_repeat_is_idempotent_and_does_not_rewrite_recipe(self):
        first = self.apply()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        before = self.snapshot()
        stamp = self.recipe.stat().st_mtime_ns
        second = self.apply()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.recipe.stat().st_mtime_ns, stamp)

    def test_recipe_drift_outside_patch_hunks_fails_before_any_write(self):
        self.recipe.write_bytes(self.recipe.read_bytes() + b"\n# unreviewed dependency change\n")
        self.assert_rejected_without_changes("Makefile")

    def test_changed_recipe_version_with_stale_hash_is_rejected(self):
        self.recipe.write_bytes(self.recipe.read_bytes().replace(b"26.10.21", b"26.10.22"))
        self.assert_rejected_without_changes("Makefile")

    def test_old_or_missing_go_toolchain_is_rejected_without_write(self):
        self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.26\n", encoding="utf-8")
        self.assert_rejected_without_changes("Go")
        self.go_recipe.unlink()
        self.assert_rejected_without_changes("Go")

    def test_changed_go_declaration_cannot_hide_behind_a_valid_one(self):
        self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_MAJOR_MINOR:=$(NEXT_GO)\n", encoding="utf-8")
        self.assert_rejected_without_changes("Go")

    def test_go_1272_is_rejected_for_security_floor(self):
        self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_PATCH:=2\n", encoding="utf-8")
        self.assert_rejected_without_changes("Go")

    def test_go_patch_must_be_unique_literal_and_is_rechecked_on_cached_recipe(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for patch in ("", "GO_VERSION_PATCH:=3\nGO_VERSION_PATCH:=4\n", "GO_VERSION_PATCH:=$(NEXT_PATCH)\n"):
            with self.subTest(patch=patch):
                self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.27\n" + patch, encoding="utf-8")
                self.assert_rejected_without_changes("Go")

    def test_newer_go_is_allowed_without_a_proxy_generator(self):
        self.go_recipe.write_text("GO_VERSION_MAJOR_MINOR:=1.28\nGO_VERSION_PATCH:=0\n", encoding="utf-8")
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(b"PKG_VERSION:=26.10.21\n", self.recipe.read_bytes())

    def test_package_nested_in_git_repository_validates_the_actual_recipe(self):
        result = subprocess.run(["git", "init", "-q", str(self.build)], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(b"PKG_VERSION:=26.10.21\n", self.recipe.read_bytes())

    def test_missing_source_lock_is_rejected_without_publishing_any_change(self):
        base = self.build / "compat"
        (base / "modules").mkdir(parents=True)
        shutil.copyfile(MODULE, base / "modules/xray_core_compat.sh")
        for helper in ("xray_core_compat.py", "managed_plugins.py"):
            shutil.copyfile(ROOT / "wrt_core" / helper, base / helper)
        self.env["BASE_PATH"] = base.as_posix()
        self.assert_rejected_without_changes("Xray")

    def test_managed_original_and_capture_cannot_be_prepared_in_place(self):
        for original in (ROOT / "wrt_core/managed/packages/xray-core", FIXTURE):
            with self.subTest(original=original):
                before = {p.relative_to(original): p.read_bytes()
                          for p in original.rglob("*") if p.is_file()}
                self.env["XRAY_PACKAGE"] = original.as_posix()
                result = self.apply()
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(before, {p.relative_to(original): p.read_bytes()
                                         for p in original.rglob("*") if p.is_file()})

    def test_raw_source_and_lock_drift_are_rejected_before_build_copy_is_changed(self):
        base = self.build / "compat"
        (base / "modules").mkdir(parents=True)
        for helper in ("xray_core_compat.py", "managed_plugins.py"):
            shutil.copyfile(ROOT / "wrt_core" / helper, base / helper)
        shutil.copyfile(MODULE, base / "modules/xray_core_compat.sh")
        shutil.copytree(ROOT / "wrt_core/managed/packages/xray-core", base / "managed/packages/xray-core")
        source_lock = base / "managed/sources.lock.json"
        shutil.copyfile(ROOT / "wrt_core/managed/sources.lock.json", source_lock)
        self.env["BASE_PATH"] = base.as_posix()
        patch = next((base / "managed/packages/xray-core/patches").glob("*.patch"))
        content = patch.read_bytes()
        patch.write_bytes(content + b"\n# unreviewed\n")
        self.assert_rejected_without_changes(patch.name)
        patch.write_bytes(content)
        lock = json.loads(source_lock.read_text(encoding="utf-8"))
        lock["packages"]["xray-core"]["commit"] = "0" * 40
        source_lock.write_text(json.dumps(lock), encoding="utf-8")
        self.assert_rejected_without_changes("source lock")

    def test_partial_backport_and_prepared_recipe_drift_are_rejected(self):
        original = self.recipe.read_bytes()
        self.recipe.write_bytes(original.replace(b"PKG_RELEASE:=2", b"PKG_RELEASE:=3"))
        self.assert_rejected_without_changes("Makefile")
        self.recipe.write_bytes(original)
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        prepared = self.recipe.read_bytes()
        for changed in (prepared.replace(b"PKG_RELEASE:=5", b"PKG_RELEASE:=3"),
                        prepared.replace(b"-l:libcronet[.]a", b".*"),
                        prepared + b"\n# unreviewed dependency\n"):
            with self.subTest(recipe=changed[-80:]):
                self.recipe.write_bytes(changed)
                self.assert_rejected_without_changes("Makefile")

    def test_only_complete_prior_preparation_can_be_upgraded(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = self.recipe.read_bytes()
        cronet = expected.replace(b"PKG_RELEASE:=5\n", b"PKG_RELEASE:=4\n").replace(
            b"\n# Xray is a standalone executable. Staging its Go sources can copy stale\n"
            b"# dependency symlinks back into the same import path on incremental builds.\n"
            b"Build/InstallDev:=\n", b"")
        self.assertEqual(hashlib.sha256(cronet).hexdigest(),
                         "5fad25b15d48821960d87c689c08390ec3b19c3dc68efca80d61b38267b03d0c")
        self.recipe.write_bytes(cronet)
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.recipe.read_bytes(), expected)
        prior = cronet.replace(b"PKG_RELEASE:=4\n", b"PKG_RELEASE:=3\n").replace(
            b"  # Cronet selects its static archive by filename, which cgo rejects by default.\n"
            b"  GO_PKG_VARS+=CGO_LDFLAGS_ALLOW='-l:libcronet[.]a'\n", b"")
        blob = b"blob " + str(len(prior)).encode() + b"\0" + prior
        self.assertEqual(hashlib.sha1(blob).hexdigest(), "98f541c95e36200441a08374b9e06507e57cf64d")
        self.recipe.write_bytes(prior)
        patch = next((self.package / "patches").glob("*.patch"))
        original = patch.read_bytes()
        patch.write_bytes(original + b"\n# stale patch\n")
        self.assert_rejected_without_changes(patch.name)
        patch.write_bytes(original)
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.recipe.read_bytes(), expected)

    def test_prepared_package_still_checks_all_files_and_patches(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path in sorted(p for p in self.package.rglob("*") if p.is_file() and p != self.recipe):
            content = path.read_bytes()
            path.write_bytes(content + b"\n# unreviewed\n")
            self.assert_rejected_without_changes(path.name)
            path.write_bytes(content)
        extra = self.package / "patches/999-unreviewed.patch"
        extra.write_bytes(b"unreviewed")
        self.assert_rejected_without_changes(extra.name)


class XrayPackingRecipeCompatibility(unittest.TestCase):
    """Run the production Make macros; only compilation and UPX are stand-ins."""

    apply = XrayRecipeCompatibility.apply

    def setUp(self):
        XrayRecipeCompatibility.setUp(self)
        self.make = os.environ.get("MAKE") or shutil.which("make")
        self.assertTrue(self.make, "GNU Make is required; use the repository test environment")
        (self.build / "rules.mk").write_bytes(b"")
        (self.build / "include").mkdir()
        (self.build / "include/package.mk").write_bytes(b"")
        (self.go_recipe.parent.parent / "golang-package.mk").write_text('''define GoPackage/Build/Compile
	$(INSTALL_DIR) $(GO_PKG_BUILD_BIN_DIR)
	cp source.bin $(GO_PKG_BUILD_BIN_DIR)/main
endef
define Build/Compile
	$(call GoPackage/Build/Compile)
endef
define GoPackage/Package/Install/Bin
	$(INSTALL_DIR) $(1)/usr/bin
	cp $(GO_PKG_BUILD_BIN_DIR)/main $(1)/usr/bin/main
endef
''', encoding="utf-8")
        (self.build / "host/bin").mkdir(parents=True)
        upx = self.build / "host/bin/upx"
        upx.write_text('''#!/bin/sh
set -eu
[ "$1" = --lzma ] && [ "$2" = --best ] && [ "$#" = 3 ]
printf '%s\\n' "$3" >> upx.calls
if [ -f fail-upx ]; then
    printf 'partial' > "$3"
    exit 23
fi
printf ':packed' >> "$3"
''', encoding="utf-8")
        upx.chmod(0o755)
        (self.build / "source.bin").write_bytes(b"compiled-generation-one")
        (self.build / "harness.mk").write_text('''TOPDIR := .
INCLUDE_DIR := include
BUILD_DIR := build
STAGING_DIR_HOST := host
INSTALL_DIR := mkdir -p
INSTALL_BIN := cp
GO_PKG_BUILD_BIN_DIR = $(PKG_BUILD_DIR)/go/bin
PKG_INSTALL_DIR = $(PKG_BUILD_DIR)/ipkg-install
include feeds/custom_feed/xray-core/Makefile
.PHONY: pack-one pack-two linker-allowance
linker-allowance:
	@$(GO_PKG_VARS) sh -c 'printf "%s\\n" "$$CGO_LDFLAGS_ALLOW"'
$(PKG_BUILD_DIR)/.built: source.bin
	$(call Build/Compile)
	$(call Build/Install)
	touch $@
pack-one: $(PKG_BUILD_DIR)/.built
	$(call Package/xray-core/install,device-one)
pack-two: $(PKG_BUILD_DIR)/.built
	$(call Package/xray-core/install,device-two)
''', encoding="utf-8")

    def make_packages(self, *targets):
        env = self.env.copy()
        env.pop("CGO_LDFLAGS_ALLOW", None)
        return subprocess.run([self.make, "--no-print-directory", "-f", "harness.mk", *targets],
                              cwd=self.build, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)

    def assert_make_succeeds(self, *targets):
        result = self.make_packages(*targets)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def upx_calls(self):
        path = self.build / "upx.calls"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def prepare(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_original_recipe_recompresses_for_each_device_and_forced_repackage(self):
        self.assert_make_succeeds("pack-one", "pack-two")
        self.assert_make_succeeds("pack-one")
        self.assertEqual(len(self.upx_calls()), 3)

    def test_two_devices_and_forced_repackage_share_one_packed_build(self):
        self.prepare()
        self.assert_make_succeeds("pack-one", "pack-two")
        self.assert_make_succeeds("pack-one")
        self.assertEqual(len(self.upx_calls()), 1)
        binary = self.build / "build/Xray-core-26.10.21/go/bin/main"
        self.assertEqual(binary.read_bytes(), b"compiled-generation-one")
        for device in ("device-one", "device-two"):
            self.assertEqual((self.build / device / "usr/bin/xray").read_bytes(),
                             b"compiled-generation-one:packed")

    def test_only_naive_builds_pass_the_cronet_archive_allowance_to_go(self):
        self.prepare()
        for naive, expected in (("y", "-l:libcronet[.]a"), ("n", ""), ("", "")):
            with self.subTest(naive=naive):
                result = self.make_packages("CONFIG_XRAY_CORE_NAIVE=" + naive, "linker-allowance")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    def test_rebuild_replaces_packed_copy_and_compresses_the_new_binary_once(self):
        self.prepare()
        self.assert_make_succeeds("pack-one", "pack-two")
        (self.build / "source.bin").write_bytes(b"compiled-generation-two")
        (self.build / "build/Xray-core-26.10.21/.built").unlink()
        self.assert_make_succeeds("pack-one", "pack-two")
        self.assertEqual(len(self.upx_calls()), 2)
        self.assertEqual((self.build / "build/Xray-core-26.10.21/go/bin/main").read_bytes(),
                         b"compiled-generation-two")
        for device in ("device-one", "device-two"):
            self.assertEqual((self.build / device / "usr/bin/xray").read_bytes(),
                             b"compiled-generation-two:packed")

    def test_upx_failure_aborts_build_and_retry_does_not_publish_partial_binary(self):
        self.prepare()
        (self.build / "fail-upx").touch()
        result = self.make_packages("pack-one", "pack-two")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Error 23", result.stdout + result.stderr)
        self.assertFalse((self.build / "build/Xray-core-26.10.21/.built").exists())
        self.assertFalse((self.build / "device-one/usr/bin/xray").exists())
        self.assertFalse((self.build / "device-two/usr/bin/xray").exists())
        self.assertEqual((self.build / "build/Xray-core-26.10.21/go/bin/main").read_bytes(),
                         b"compiled-generation-one")
        (self.build / "fail-upx").unlink()
        self.assert_make_succeeds("pack-one", "pack-two")
        self.assertEqual(len(self.upx_calls()), 2)
        self.assertEqual((self.build / "device-one/usr/bin/xray").read_bytes(),
                         b"compiled-generation-one:packed")


class GoToolchainSourceUpdate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="go-toolchain-update-")
        self.addCleanup(self.temp.cleanup)
        self.build = Path(self.temp.name)
        self.target = self.build / "feeds/packages/lang/golang"
        self.fixture = self.build / "downloaded-Makefile"
        self.fixture.write_text("GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_PATCH:=3\n", encoding="utf-8")
        self.env = dict(os.environ, BASE_PATH=(ROOT / "wrt_core").as_posix(),
                        BUILD_DIR=self.build.as_posix(), GO_FIXTURE=self.fixture.as_posix(),
                        CLONE_FAIL="0")

    def apply(self):
        command = r'''
cd "$BUILD_DIR" || exit
. "$BASE_PATH/update.sh" || exit
git_retry() {
    [[ "$CLONE_FAIL" == 0 ]] || return 1
    [[ "$1" == clone && "$2" == --depth && "$3" == 1 && "$4" == -b && "$5" == 27.x && "$6" == https://github.com/sbwml/packages_lang_golang ]] || return 2
    mkdir -p "$7/golang" || return
    cp "$GO_FIXTURE" "$7/golang/Makefile"
}
mv() {
    if [[ "${PUBLISH_FAIL:-0}" == 1 && "$2" == */source ]]; then return 1; fi
    if [[ "${ROLLBACK_FAIL:-0}" == 1 && "$2" == */previous ]]; then return 1; fi
    command mv "$@"
}
update_golang
'''
        return subprocess.run([BASH, "--noprofile", "--norc", "-c", command], env=self.env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)

    def seed_old_source(self):
        self.target.mkdir(parents=True)
        (self.target / "previous").write_bytes(b"old source must survive failed replacement")

    def test_missing_source_is_installed_from_required_branch(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.target / "golang/Makefile").is_file())
        self.assertEqual((self.target / "golang/Makefile").read_bytes(), self.fixture.read_bytes())

    def test_existing_source_is_refreshed_only_after_verified_clone(self):
        self.seed_old_source()
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "golang/Makefile").read_bytes(), self.fixture.read_bytes())
        self.assertFalse((self.target / "previous").exists())

    def test_failed_clone_preserves_previous_source(self):
        self.seed_old_source()
        self.env["CLONE_FAIL"] = "1"
        result = self.apply()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "previous").read_bytes(), b"old source must survive failed replacement")

    def test_publication_failure_restores_previous_source(self):
        self.seed_old_source()
        self.env["PUBLISH_FAIL"] = "1"
        result = self.apply()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "previous").read_bytes(), b"old source must survive failed replacement")

    def test_failed_rollback_keeps_previous_source_recoverable(self):
        self.seed_old_source()
        self.env.update(PUBLISH_FAIL="1", ROLLBACK_FAIL="1")
        result = self.apply()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        backups = list(self.target.parent.glob(".golang-update.*/previous/previous"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b"old source must survive failed replacement")

    def test_old_or_ambiguous_toolchain_cannot_replace_previous_source(self):
        self.seed_old_source()
        for recipe in ("GO_VERSION_MAJOR_MINOR:=1.26\nGO_VERSION_PATCH:=10\n",
                       "GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_PATCH:=2\n",
                       "GO_VERSION_MAJOR_MINOR:=1.27\nGO_VERSION_PATCH:=3\nGO_VERSION_PATCH:=4\n"):
            with self.subTest(recipe=recipe):
                self.fixture.write_text(recipe, encoding="utf-8")
                result = self.apply()
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((self.target / "previous").read_bytes(), b"old source must survive failed replacement")


if __name__ == "__main__":
    unittest.main()
