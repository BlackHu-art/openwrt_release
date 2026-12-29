#!/usr/bin/env python3
"""Prevent reintroducing the obsolete prebuilt QuickFile install rewrite."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import shell_test_helpers as shell

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "tests/fixtures/quickfile/13f1a61/quickfile/Makefile"
VERIFIER = ROOT / "wrt_core/quickfile_verify.py"


class QuickFileSource(unittest.TestCase):
    def test_native_rust_core_fetches_locked_crates_before_the_offline_build(self):
        with tempfile.TemporaryDirectory(prefix="quickfile-core-") as tmp:
            root = Path(tmp)
            src = root / "source/quickfile"
            src.mkdir(parents=True)
            shutil.copyfile(ORIGINAL, src / "Makefile")
            core = root / "core"
            include = core / "include"
            include.mkdir(parents=True)
            (core / "rules.mk").write_text("INCLUDE_DIR:=$(TOPDIR)/include\n")
            (include / "package.mk").touch()
            (include / "rust-values.mk").write_text(
                "RUST_ARCH_DEPENDS:=@(aarch64||x86_64) @USE_RUST_TOOLCHAIN\n"
                "RUST_PKG_DEPENDS = $(RUST_ARCH_DEPENDS) +RUST_PREFER_DYNAMIC:libstd-rust\n")
            (include / "rust-package.mk").write_text(
                "include $(INCLUDE_DIR)/rust-values.mk\n"
                "PKG_BUILD_DEPENDS += libstd-rust\n"
                "CARGO:=echo cargo\nCARGO_HOME:=$(TOPDIR)/cargo\n"
                "CARGO_HOST_CONFIG_VARS=CARGO_HOME=$(CARGO_HOME)\n"
                "CARGO_PKG_VARS=CARGO_BUILD_TARGET=$(RUSTC_TARGET_ARCH) CARGO_HOME=$(CARGO_HOME)\n"
                "Build/Compile/Cargo=echo cargo install --target $(RUSTC_TARGET_ARCH) --offline --locked\n")
            env = dict(os.environ, BASE_PATH=shell.bash_path(ROOT / "wrt_core"),
                       BUILD_DIR=shell.bash_path(core), TEST_SOURCE=shell.bash_path(src.parent),
                       TEST_PYTHON=Path(sys.executable).as_posix())
            script = '''set -euo pipefail
source "$BASE_PATH/modules/package_source_updates.sh"
python3() { "$TEST_PYTHON" "$@"; }
checkout_package_source() { [[ "$2" == ef2ca5d16ad1156539930d8763c3069f6ac4eb12 ]] || return 1; mkdir -p "$3"; cp -R "$TEST_SOURCE/." "$3/"; }
add_quickfile
'''
            def prepare():
                return subprocess.run([shell.bash_executable(), "-c", script], env=env, text=True,
                                      capture_output=True, timeout=20)

            result = prepare()
            self.assertEqual(result.returncode, 0, result.stderr)
            recipe = core / "package/emortal/quickfile/quickfile/Makefile"
            content = recipe.read_text()
            self.assertNotIn("rust/host", content)
            # A target-only fetch misses QuickFile's core_detect dependency on arm64.
            self.assertIn("$(CARGO_HOST_CONFIG_VARS) $(CARGO) fetch --locked\n", content)
            self.assertIn("include $(INCLUDE_DIR)/rust-package.mk", content)
            self.assertIn("$(RUST_PKG_DEPENDS) +liblzma", content)
            self.assertEqual(content.split("define Package/quickfile/install")[1],
                             ORIGINAL.read_text().split("define Package/quickfile/install")[1])
            (core / "probe.mk").write_text(
                "TOPDIR:=$(CURDIR)\ninclude package/emortal/quickfile/quickfile/Makefile\n"
                "PKG_BUILD_DIR:=$(CURDIR)\nprobe:\n\t@echo $(PKG_BUILD_DEPENDS)\n\t$(Build/Compile)\n")
            for arch in ("x86_64-unknown-linux-musl", "aarch64-unknown-linux-musl"):
                probe = subprocess.run([shell.bash_executable(), "-c",
                                        'make -s -f probe.mk probe RUSTC_TARGET_ARCH="$1"', "probe", arch],
                                       cwd=core, capture_output=True, text=True, timeout=15)
                self.assertEqual(probe.returncode, 0, probe.stderr)
                self.assertEqual(probe.stdout.strip().splitlines(), [
                    "libstd-rust", "cargo fetch --locked", f"cargo install --target {arch} --offline --locked"])
            # A new upstream build hook requires review, not a silent override.
            (src / "Makefile").write_text(ORIGINAL.read_text() + "\ndefine Build/Compile\n\tfalse\nendef\n")
            self.assertNotEqual(prepare().returncode, 0)
            self.assertEqual(recipe.read_text(), content)
            # An older core can expose both headers while still defaulting to the feed toolchain.
            shutil.copyfile(ORIGINAL, src / "Makefile")
            (include / "rust-values.mk").write_text("RUST_ARCH_DEPENDS:=@(aarch64||x86_64)\n")
            self.assertEqual(prepare().returncode, 0)
            self.assertEqual(recipe.read_bytes(), ORIGINAL.read_bytes())

    def test_modern_recipe_accepts_target_rust_output_and_preserves_bytes(self):
        spec = importlib.util.spec_from_file_location("quickfile_verify", VERIFIER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        recipe = ORIGINAL.read_bytes()
        module.verify_recipe(recipe.decode("utf-8"))
        self.assertEqual(recipe, ORIGINAL.read_bytes())
        for bad in (
            recipe.replace(b"$(PKG_INSTALL_DIR)/bin/quickfile", b"$(PKG_BUILD_DIR)/quickfile-$(ARCH_PACKAGES)"),
            recipe.replace(b"PKG_BUILD_DEPENDS:=rust/host", b"PKG_BUILD_DEPENDS:="),
            recipe.replace(b"PKG_HASH:=055966", b"PKG_HASH:=unknown055966"),
        ):
            with self.subTest(recipe=bad), self.assertRaises(ValueError):
                module.verify_recipe(bad.decode("utf-8"))

    def test_real_updater_preserves_target_recipe_on_x86_and_arm64_and_rejects_old_source(self):
        for architecture in ("x86_64", "aarch64_cortex-a53"):
            with self.subTest(architecture=architecture), tempfile.TemporaryDirectory(prefix="quickfile-source-") as tmp:
                root = Path(tmp)
                source = root / "upstream/quickfile"
                source.mkdir(parents=True)
                (source / "Makefile").write_bytes(ORIGINAL.read_bytes())
                env = dict(os.environ, BASE_PATH=shell.bash_path(ROOT / "wrt_core"),
                           BUILD_DIR=shell.bash_path(root / "build"),
                           TEST_SOURCE=shell.bash_path(source.parent),
                           TEST_PYTHON=Path(sys.executable).as_posix(), ARCH_PACKAGES=architecture)
                script = '''set -euo pipefail
source "$BASE_PATH/modules/package_source_updates.sh"
python3() { "$TEST_PYTHON" "$@"; }
checkout_package_source() { [[ "$2" == ef2ca5d16ad1156539930d8763c3069f6ac4eb12 ]] || return 1; mkdir -p "$3"; cp -R "$TEST_SOURCE/." "$3/"; }
mkdir -p "$BUILD_DIR/package/emortal/quickfile"
add_quickfile
cmp "$TEST_SOURCE/quickfile/Makefile" "$BUILD_DIR/package/emortal/quickfile/quickfile/Makefile"
printf 'existing source' > "$BUILD_DIR/package/emortal/quickfile/keep"
printf 'prebuilt unreviewed recipe' > "$TEST_SOURCE/quickfile/Makefile"
if add_quickfile; then echo 'unrecognized recipe accepted' >&2; exit 11; fi
test "$(cat "$BUILD_DIR/package/emortal/quickfile/keep")" = 'existing source'
'''
                result = subprocess.run([shell.bash_executable(), "--noprofile", "--norc", "-c", script],
                                        env=env, capture_output=True, text=True, encoding="utf-8", timeout=45)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_pre_install_stage_propagates_quickfile_failure(self):
        import re
        source = (ROOT / "wrt_core/update.sh").read_text(encoding="utf-8")
        stage = re.search(r"(?ms)^stage_pre_install_source_fixes\(\) \{\n(.*?)^\}", source).group(1)
        names = set(re.findall(r"^    ([a-z_][a-z_0-9]*)\b", stage, re.M))
        script = 'source "$BASE_PATH/update.sh"\n'
        script += "\n".join(name + "() { :; }" for name in names if name != "add_quickfile")
        script += "\nadd_quickfile() { return 29; }\nstage_pre_install_source_fixes\n"
        result = subprocess.run([shell.bash_executable(), "--noprofile", "--norc", "-c", script],
                                env=dict(os.environ, BASE_PATH=shell.bash_path(ROOT / "wrt_core")),
                                capture_output=True, text=True, timeout=20)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
