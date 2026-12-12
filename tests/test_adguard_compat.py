#!/usr/bin/env python3
"""Exercise ordered ADG source preparation, with no installed service access."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAINTENANCE = ROOT / "maintenance/plugins"
UPSTREAM = MAINTENANCE / "adguardhome/luci-app-adguardhome"
FILES = (
    "root/usr/share/AdGuardHome/update_core.sh",
    "root/usr/share/AdGuardHome/links.txt",
    "luasrc/controller/AdGuardHome.lua",
    "luasrc/model/cbi/AdGuardHome/base.lua",
    "Makefile",
)
PATCH = "adguardhome-update-safety.patch"
BASH = shutil.which("bash") or r"C:\Program Files\Git\bin\bash.exe"


def snapshot(package):
    return {str(path.relative_to(package)): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in package.rglob("*") if path.is_file() and ".git" not in path.relative_to(package).parts}


class AdguardSourcePreparation(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="adg-source-compat-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.package = self.directory / "source/luci-app-adguardhome"
        self.make_package(self.package)

    def make_package(self, package):
        for target in FILES:
            path = package / target
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(UPSTREAM / target, path)
        # Deliberately retained, mutable user content outside the program guards.
        config = package / "root/etc/config/AdGuardHome"
        config.parent.mkdir(parents=True)
        config.write_bytes(b"config AdGuardHome 'AdGuardHome'\n option enabled '1'\n option port '5553'\n")
        (package / "unrelated.txt").write_bytes(b"preserve upstream other content\n")
        subprocess.run(["git", "-C", str(package), "init", "-q"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(package), "config", "core.autocrlf", "false"], check=True)

    def apply(self, package, patch):
        result = subprocess.run(["git", "-C", str(package), "apply", str(ROOT / "wrt_core/patches" / patch)],
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def prepare(self, package=None, base=None):
        env = os.environ.copy()
        env["BASE_PATH"] = (base or ROOT / "wrt_core").as_posix()
        env["ADG_SOURCE_PACKAGE"] = (package or self.package).as_posix()
        return subprocess.run([BASH, "--noprofile", "--norc", "-c",
                               '. "$1"; fix_adguardhome_compat "$ADG_SOURCE_PACKAGE"',
                               "adg-source-test", (ROOT / "wrt_core/modules/plugin_compat.sh").as_posix()],
                              env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)

    def test_raw_and_patched_source_converge_without_touching_user_config(self):
        reference = self.directory / "expected"
        self.make_package(reference)
        self.apply(reference, PATCH)
        for package in (self.package, reference):
            with self.subTest(package=package):
                retained = package / "root/etc/config/AdGuardHome"
                before = retained.read_bytes(), retained.stat().st_mtime_ns
                result = self.prepare(package)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                for target in FILES:
                    self.assertEqual((package / target).read_bytes(), (reference / target).read_bytes(), target)
                self.assertEqual((retained.read_bytes(), retained.stat().st_mtime_ns), before)
                first = snapshot(package)
                result = self.prepare(package)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(snapshot(package), first, "repeat changed program or user content")

    def test_build_fetches_the_reviewed_commit_and_keeps_package_on_fetch_failure(self):
        lock = json.loads((MAINTENANCE / "sources.lock.json").read_text(encoding="utf-8"))
        source = next(item for item in lock["sources"] if item["id"] == "adguardhome")
        env = dict(os.environ, BASE_PATH=(ROOT / "wrt_core").as_posix(),
                   ADG_TEST_FEED=self.package.parent.as_posix(),
                   ADG_TEST_REPO=source["repository"], ADG_TEST_PIN=source["commit"],
                   ADG_TEST_FETCH=(self.directory / "fetch").as_posix())
        result = subprocess.run([BASH, "--noprofile", "--norc", "-c", """
            . "$BASE_PATH/modules/service_fixes.sh"
            get_custom_feed_package_dir() { printf '%s\n' "$ADG_TEST_FEED"; }
            git_retry() {
                [[ $1 == -C && $3 == fetch && $4 == --depth=1 &&
                   $5 == "$ADG_TEST_REPO" && $6 == "$ADG_TEST_PIN" ]] || exit 91
                touch "$ADG_TEST_FETCH"
                return 1
            }
            fix_adguardhome_compat() { exit 92; }
            if update_adguardhome; then exit 93; fi
            """, "adg-build-test"], env=env, capture_output=True, text=True, encoding="utf-8", errors="backslashreplace", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.directory / "fetch").is_file(), result.stdout + result.stderr)
        self.assertTrue((self.package / "unrelated.txt").is_file())
        self.assertEqual(list(self.package.parent.iterdir()), [self.package])

    def test_unreviewed_source_drift_rejects_before_any_real_write(self):
        for index, target in enumerate(FILES):
            with self.subTest(target=target):
                package = self.directory / ("drift-" + str(index))
                self.make_package(package)
                with (package / target).open("ab") as stream:
                    stream.write(b"\n# unreviewed addition outside patch context\n")
                before = snapshot(package)
                result = self.prepare(package)
                self.assertNotEqual(result.returncode, 0, "unreviewed source was accepted")
                self.assertEqual(snapshot(package), before, "rejection partially changed package")

    def test_prepared_recipe_is_discoverable_by_openwrt_package_scan(self):
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        recipe = (self.package / "Makefile").read_text(encoding="utf-8")
        # include/scan.mk tests the leaf Makefile before make reads luci.mk.
        self.assertRegex(recipe, r"call (Build/DefaultTargets|BuildPackage|KernelPackage)")
        self.assertNotRegex(recipe, r"(?m)^\s*\$\(eval \$\(call BuildPackage,")

    def test_incomplete_patch_rejects_without_publishing_other_program_changes(self):
        self.apply(self.package, PATCH)
        target = "root/usr/share/AdGuardHome/links.txt"
        shutil.copy2(UPSTREAM / target, self.package / target)
        before = snapshot(self.package)
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(snapshot(self.package), before)

    def test_missing_patch_or_table_rejects_before_any_write(self):
        for missing in ("patches/adguardhome-update-safety.patch", "compat/adguardhome/source-files.tsv"):
            with self.subTest(missing=missing):
                tools = self.directory / ("tools-" + Path(missing).name)
                path = tools / "patches" / PATCH
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / "wrt_core/patches" / PATCH, path)
                table = tools / "compat/adguardhome/source-files.tsv"
                table.parent.mkdir(parents=True)
                shutil.copyfile(ROOT / "wrt_core/compat/adguardhome/source-files.tsv", table)
                (tools / missing).unlink()
                before = snapshot(self.package)
                result = self.prepare(base=tools)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(snapshot(self.package), before)


if __name__ == "__main__":
    unittest.main()
