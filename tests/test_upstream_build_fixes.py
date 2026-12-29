#!/usr/bin/env python3
"""Exercise upstream build repairs at their real shell/Git boundaries."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("BASH") or shutil.which("bash")
GEOIP_ORIGINAL = (
    b"GEOIP_VER:=202612050636\n"
    b"GEOIP_FILE:=geoip.dat.$(GEOIP_VER)\r\n"
    b"define Download/geoip\r\n"
    b"  URL:=https://github.com/v2fly/geoip/releases/download/$(GEOIP_VER)/\r\n"
    b"  URL_FILE:=geoip.dat\r\n"
    b"  FILE:=$(GEOIP_FILE)\r\n"
    b"  HASH:=abfb82e23d03573848fd58c2504813a95ad409abec6e2b234f287a69bae54579\n"
    b"endef\r\n"
)
GEOIP_CN = (GEOIP_ORIGINAL.replace(b":=geoip.dat", b":=geoip-only-cn-private.dat")
            .replace(b"abfb82e23d03573848fd58c2504813a95ad409abec6e2b234f287a69bae54579",
                     b"8d7156bb28f76e26eed184e39cf3f87e27300f0844086e998f448bb681ed62ba"))
GEOIP_STAGE = r'''
source "$BASE_PATH/update.sh"
wget_retry() { touch "$BUILD_DIR/network"; return 71; }
curl_retry() { touch "$BUILD_DIR/network"; return 72; }
update_geoip
'''
NETCONTROL_FIXTURE = ROOT / "tests/fixtures/netcontrol/61364846"
S20M_CORE = "c377f2a9263b499a6656a290481e19a9824629ea"
FORTIFY_PATCH = "003-stdio.h-ignore-Wformat-nonliteral-in-snprintf-and-sp.patch"


class UpstreamBuildFixes(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="upstream-build-fixes-")
        self.addCleanup(temporary.cleanup)
        self.build = Path(temporary.name)

    def shell(self, source, *arguments):
        environment = dict(os.environ, BUILD_DIR=self.build.as_posix(),
                           BASE_PATH=(ROOT / "wrt_core").as_posix(), LC_ALL="C")
        return subprocess.run([BASH, "--noprofile", "--norc", "-c", source, "upstream-fix", *map(str, arguments)],
                              cwd=ROOT, env=environment, capture_output=True, text=True, timeout=30)

    def test_geoip_uses_pinned_cn_private_data_offline_without_reformatting_the_recipe(self):
        path = self.build / "package/feeds/custom_feed/v2ray-geodata/Makefile"
        path.parent.mkdir(parents=True)
        other = b"GEOSITE_VER:=20261228130419\n\t$(INSTALL_DATA) $(DL_DIR)/$(GEOIP_FILE) $(1)/geoip.dat\r\n"
        for original, expected in ((GEOIP_ORIGINAL, GEOIP_CN),
                                   (GEOIP_ORIGINAL.replace(b"\r\n", b"\n"), GEOIP_CN.replace(b"\r\n", b"\n"))):
            path.write_bytes(original + other)
            for attempt in range(2):
                before = path.stat()
                result = self.shell(GEOIP_STAGE)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse((self.build / "network").exists())
                self.assertEqual(path.read_bytes(), expected + other)
                self.assertEqual(path.stat().st_mode, before.st_mode)
                if attempt:
                    self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)

    def test_geoip_rejects_drift_and_partial_changes_without_writes(self):
        path = self.build / "package/feeds/custom_feed/v2ray-geodata/Makefile"
        path.parent.mkdir(parents=True)
        self.assertNotEqual(self.shell(GEOIP_STAGE).returncode, 0)
        for original in (GEOIP_ORIGINAL, GEOIP_CN):
            for before, wrong in ((b"202612050636", b"202612050637"), (b"github.com", b"other.example"),
                                  (b"URL_FILE:=", b"URL_FILE:=other-"), (b"GEOIP_FILE:=", b"GEOIP_FILE:=wrong-"),
                                  (b"FILE:=$(GEOIP_FILE)", b"FILE:=unknown"), (b"HASH:=", b"HASH:=0")):
                with self.subTest(field=before, converted=original == GEOIP_CN):
                    data = original.replace(before, wrong)
                    path.write_bytes(data)
                    self.assertNotEqual(self.shell(GEOIP_STAGE).returncode, 0)
                    self.assertEqual(path.read_bytes(), data)
            for data in (original * 2, original + b"override GEOIP_VER:=1\n"):
                path.write_bytes(data)
                self.assertNotEqual(self.shell(GEOIP_STAGE).returncode, 0)
                self.assertEqual(path.read_bytes(), data)
        for data in (GEOIP_ORIGINAL.replace(b"geoip.dat", b"geoip-only-cn-private.dat", 1),
                     GEOIP_ORIGINAL.replace(b"geoip.dat", b"geoip-only-cn-private.dat")):
            path.write_bytes(data)
            self.assertNotEqual(self.shell(GEOIP_STAGE).returncode, 0)
            self.assertEqual(path.read_bytes(), data)
        self.assertFalse((self.build / "network").exists())
        self.assertEqual(list(path.parent.iterdir()), [path])

    @unittest.skipIf(os.name == "nt", "OpenWrt package links are created on Linux")
    def test_geoip_follows_feed_links_only_within_this_build(self):
        package = self.build / "package/feeds/custom_feed/v2ray-geodata"
        package.parent.mkdir(parents=True)
        with tempfile.TemporaryDirectory() as external:
            target = Path(external) / "Makefile"
            target.write_bytes(GEOIP_ORIGINAL)
            package.symlink_to(target.parent, target_is_directory=True)
            self.assertNotEqual(self.shell(GEOIP_STAGE).returncode, 0)
            self.assertEqual(target.read_bytes(), GEOIP_ORIGINAL)
        package.unlink()
        target = self.build / "custom_feed/v2ray-geodata/Makefile"
        target.parent.mkdir(parents=True)
        target.write_bytes(GEOIP_ORIGINAL)
        package.symlink_to(target.parent, target_is_directory=True)
        result = self.shell(GEOIP_STAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(package.is_symlink())
        self.assertEqual(target.read_bytes(), GEOIP_CN)

    def test_geoip_failure_stops_post_install_even_without_errexit(self):
        result = self.shell(r'''
source "$BASE_PATH/update.sh"
DOCKER_STACK_SELECTED=0
for helper in verify_custom_feed_installed_paths docker_stack_sync_nftables_compat_if_selected \
    fix_easytier_lua update_adguardhome update_script_priority fix_opkg_check fix_netfilter_kmod_clash \
    fix_quectel_cm install_pbr_cmcc fix_pbr_ip_forward; do
    eval "$helper() { :; }"
done
update_geoip() { return 42; }
fix_openssl_ktls() { touch "$BUILD_DIR/continued"; }
stage_post_install_package_fixes
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.build / "continued").exists())

    def test_preview_from_unrelated_directory_uses_script_repository(self):
        result = self.shell('cd "$BUILD_DIR" && bash "$BASE_PATH/../build.sh" x64_immwrt config_preview')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Device: x64_immwrt", result.stdout)
        self.assertEqual(list(self.build.iterdir()), [])

    def test_dnsmasq_conversion_is_build_local_and_repeatable(self):
        target = self.build / "include/target.mk"
        target.parent.mkdir()
        target.write_text("DEFAULT_PACKAGES := dnsmasq dnsmasq-full dnsmasq-extra\n")
        other = self.build / "other/include/target.mk"
        other.parent.mkdir(parents=True)
        other.write_text("DEFAULT_PACKAGES := dnsmasq\n")
        result = self.shell('source "$BASE_PATH/modules/target_fixes.sh"; cd "$BUILD_DIR/other"; '
                            'change_dnsmasq2full && change_dnsmasq2full')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(target.read_text(), "DEFAULT_PACKAGES := dnsmasq-full dnsmasq-full dnsmasq-extra\n")
        self.assertEqual(other.read_text(), "DEFAULT_PACKAGES := dnsmasq\n")

    def test_ath11k_partial_download_is_not_installed(self):
        target = self.build / "package/firmware/ath11k-firmware/Makefile"
        target.parent.mkdir(parents=True)
        target.write_text("existing\n")
        script = r'''
source "$BASE_PATH/modules/target_fixes.sh"
BASE_PATH="$BUILD_DIR/private"
mkdir -p "$BASE_PATH/patches"
status=$1
curl_retry() { printf 'replacement\n' > "$3"; return "$status"; }
update_ath11k_fw
'''
        for status in (1, 0):
            result = self.shell(script, str(status))
            self.assertEqual(result.returncode, status, result.stdout + result.stderr)
            self.assertEqual(target.read_text(), "existing\n" if status else "replacement\n")
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.assertEqual(list((self.build / "private/patches").iterdir()), [])

    def test_use_native_irq_scripts_and_require_mount_tools_on_storage_profiles(self):
        self.assertNotIn("update_affinity_script", (ROOT / "wrt_core/update.sh").read_text())
        for ini in (ROOT / "wrt_core/compilecfg").glob("*.ini"):
            lines = (ROOT / "wrt_core/deconfig" / (ini.stem + ".config")).read_text().splitlines()
            if "CONFIG_PACKAGE_kmod-usb-storage=y" in lines or "CONFIG_PACKAGE_luci-app-emmc-health=y" in lines:
                self.assertIn("CONFIG_PACKAGE_block-mount=y", lines, ini.stem)

    def test_s20m_fortify_backport_preserves_existing_toolchain_patches(self):
        patches = self.build / "toolchain/fortify-headers/patches"
        patches.mkdir(parents=True)
        existing = patches / "001-upstream.patch"
        existing.write_bytes(b"existing toolchain patch\n")
        installed = patches / FORTIFY_PATCH
        script = 'source "$BASE_PATH/modules/target_fixes.sh"; COMMIT_HASH=$1; fix_fortify_stdio'

        result = self.shell(script, "0" * 40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(installed.exists())

        result = self.shell(script, S20M_CORE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installed.read_bytes(), (ROOT / "wrt_core/patches" / FORTIFY_PATCH).read_bytes())
        self.assertEqual(existing.read_bytes(), b"existing toolchain patch\n")

        original_stat = installed.stat()
        result = self.shell(script, S20M_CORE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installed.stat().st_mtime_ns, original_stat.st_mtime_ns)

        installed.write_bytes(b"a different patch at the same path\n")
        result = self.shell(script, S20M_CORE)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(installed.read_bytes(), b"a different patch at the same path\n")

    def netcontrol_donor(self, *, with_second_package=False):
        """Create a real Git donor whose default branch has newer, wrong bytes."""
        writer = self.build / "netcontrol-donor"
        shutil.copytree(NETCONTROL_FIXTURE, writer)
        if with_second_package:
            (writer / "second-package").mkdir()
            (writer / "second-package/Makefile").write_text("PKG_NAME:=second-package\n")
        def git(*arguments):
            return subprocess.run(["git", "-C", str(writer), "-c", "core.autocrlf=false",
                                   "-c", "commit.gpgsign=false", *arguments],
                                  capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Source fixture")
        git("config", "user.email", "source-fixture@example.invalid")
        git("add", ".")
        git("commit", "-qm", "reviewed source fixture")
        reviewed = git("rev-parse", "HEAD")
        (writer / "luci-app-netcontrol/Makefile").write_text("PKG_NAME:=unreviewed-newer-package\n")
        git("commit", "-qam", "unreviewed newer default branch")
        return writer, reviewed

    def test_package_checkout_uses_reviewed_revision_in_full_and_sparse_trees(self):
        donor, reviewed = self.netcontrol_donor(with_second_package=True)
        script = '''set -euo pipefail
source "$BASE_PATH/modules/network.sh"
NETWORK_RETRY_MAX=1
checkout_package_source "$@"
'''
        for name, selection in (("full", []), ("sparse", ["luci-app-netcontrol"])):
            target = self.build / name
            result = self.shell(script, donor.as_uri(), reviewed, target, *selection)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((target / "luci-app-netcontrol/Makefile").read_bytes(),
                             (NETCONTROL_FIXTURE / "luci-app-netcontrol/Makefile").read_bytes())
            self.assertEqual((target / "second-package/Makefile").is_file(), not selection)
            head = subprocess.check_output(["git", "-C", target, "rev-parse", "HEAD"], text=True)
            self.assertEqual(head.strip(), reviewed)

    def test_package_checkout_cannot_use_branch_or_fall_back_or_overwrite(self):
        donor, reviewed = self.netcontrol_donor()
        script = '''set -euo pipefail
source "$BASE_PATH/modules/network.sh"
NETWORK_RETRY_MAX=1
checkout_package_source "$@"
'''
        for revision in ("main", "0" * 40, reviewed):
            target = self.build / revision
            if revision == reviewed:
                target.mkdir()
                (target / "keep").write_text("original")
            result = self.shell(script, donor.as_uri(), revision, target)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((target / "luci-app-netcontrol").exists())
        self.assertEqual((target / "keep").read_text(), "original")

    def test_pinned_sparse_package_copies_reviewed_recipe_helpers_and_modes(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        target.mkdir()
        result = self.shell('source "$BASE_PATH/modules/custom_feed.sh"; '
                            'git_retry() { git -c core.autocrlf=false "$@"; }; '
                            'sync_sparse_packages_to_feed_dir "$1" "$3" "$2" fixture luci-app-netcontrol',
                            donor.as_uri(), target, reviewed)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        package = target / "luci-app-netcontrol"
        expected = NETCONTROL_FIXTURE / "luci-app-netcontrol"
        self.assertEqual(sorted(p.relative_to(package) for p in package.rglob("*") if p.is_file()),
                         sorted(p.relative_to(expected) for p in expected.rglob("*") if p.is_file()))
        for source in expected.rglob("*"):
            if source.is_file():
                actual = package / source.relative_to(expected)
                self.assertEqual(actual.read_bytes(), source.read_bytes())
                if os.name != "nt":
                    self.assertEqual(actual.stat().st_mode & 0o777, source.stat().st_mode & 0o777)
        self.assertFalse((package / ".git").exists())

    def test_missing_sparse_pin_keeps_old_package_and_never_publishes_head(self):
        donor, _ = self.netcontrol_donor()
        target = self.build / "imported"
        package = target / "luci-app-netcontrol"
        package.mkdir(parents=True)
        (package / "Makefile").write_text("existing reviewed package\n")
        result = self.shell('source "$BASE_PATH/modules/custom_feed.sh"; '
                            'git_retry() { git -c core.autocrlf=false "$@"; }; '
                            'sync_sparse_packages_to_feed_dir "$1" "$3" "$2" fixture luci-app-netcontrol',
                            donor.as_uri(), target, "0" * 40)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((package / "Makefile").read_text(), "existing reviewed package\n")
        self.assertEqual([p.name for p in package.iterdir()], ["Makefile"])

    def sparse_with_injection(self, donor, reviewed, target, injection="", *packages):
        script = r'''source "${SPARSE_IMPORT_MODULE:-$BASE_PATH/modules/custom_feed.sh}"
git_retry() {
    if [[ "$1" == clone ]]; then
        CLONE_DEST=${@: -1}
        printf '%s\n' "$CLONE_DEST" > "$BUILD_DIR/clone-destination"
    fi
    git -c core.autocrlf=false "$@"
}
TARGET=$2
''' + injection + r'''
if sync_sparse_packages_to_feed_dir "$1" "$3" "$2" fixture "${@:4}"; then
    touch "$BUILD_DIR/indexed"
else
    exit $?
fi
'''
        return self.shell(script, donor.as_uri(), target, reviewed,
                          *(packages or ("luci-app-netcontrol",)))

    def test_sparse_publication_failure_removes_partial_new_files_and_restores_old_package(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        package = target / "luci-app-netcontrol"
        package.mkdir(parents=True)
        (package / "Makefile").write_text("old reviewed recipe\n")
        (package / "old-runtime").write_text("keep existing complete runtime\n")
        injection = r'''
mv() {
    local args=("$@") src=${@: -2:1} dst=${@: -1}
    if [[ "$src" == */luci-app-netcontrol && "$src" != */previous/* &&
          ( "$dst" == "$TARGET/" || "$dst" == "$TARGET/luci-app-netcontrol" ) ]]; then
        mkdir -p "$TARGET/luci-app-netcontrol"
        cp "$src/Makefile" "$TARGET/luci-app-netcontrol/Makefile"
        return 79
    fi
    command mv "${args[@]}"
}
'''
        result = self.sparse_with_injection(donor, reviewed, target, injection)
        self.assertNotEqual(result.returncode, 0, "partial move was accepted for feed indexing")
        self.assertFalse((self.build / "indexed").exists())
        self.assertEqual((package / "Makefile").read_text(), "old reviewed recipe\n")
        self.assertEqual((package / "old-runtime").read_text(), "keep existing complete runtime\n")
        self.assertEqual(sorted(p.name for p in package.iterdir()), ["Makefile", "old-runtime"])

    def test_sparse_publication_prevalidates_every_requested_directory(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        package = target / "luci-app-netcontrol"
        package.mkdir(parents=True)
        (package / "Makefile").write_text("old reviewed recipe\n")
        result = self.sparse_with_injection(donor, reviewed, target, "",
                                            "luci-app-netcontrol", "missing-package")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.build / "indexed").exists())
        self.assertEqual((package / "Makefile").read_text(), "old reviewed recipe\n")

    def test_sparse_clone_is_staged_below_target_filesystem(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        target.mkdir()
        result = self.sparse_with_injection(donor, reviewed, target)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        clone = Path((self.build / "clone-destination").read_text().strip())
        self.assertTrue(clone.is_relative_to(target), "clone was staged in a different temporary filesystem")

    def test_sparse_cleanup_failure_is_not_reported_as_indexable_success(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        target.mkdir()
        injection = r'''
rm() {
    local path=${@: -1}
    if [[ -n ${CLONE_DEST:-} && ( "$CLONE_DEST" == "$path" || "$CLONE_DEST" == "$path/"* ) ]]; then
        return 78
    fi
    command rm "$@"
}
'''
        result = self.sparse_with_injection(donor, reviewed, target, injection)
        # The old global-TMPDIR implementation needs this fixture-only cleanup.
        clone = Path((self.build / "clone-destination").read_text().strip())
        if clone.exists() and not clone.is_relative_to(self.build):
            shutil.rmtree(clone)
        self.assertNotEqual(result.returncode, 0, "failed staging cleanup was accepted for indexing")
        self.assertFalse((self.build / "indexed").exists())

    def test_sparse_failed_target_removal_cannot_publish_or_reach_index(self):
        donor, reviewed = self.netcontrol_donor()
        target = self.build / "imported"
        package = target / "luci-app-netcontrol"
        package.mkdir(parents=True)
        (package / "Makefile").write_text("old reviewed recipe\n")
        injection = r'''
REMOVAL_FAILED=0
rm() {
    if [[ ${@: -1} == "$TARGET/luci-app-netcontrol" && "$REMOVAL_FAILED" == 0 ]]; then
        REMOVAL_FAILED=1
        return 75
    fi
    command rm "$@"
}
'''
        result = self.sparse_with_injection(donor, reviewed, target, injection)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.build / "indexed").exists())
        self.assertEqual((package / "Makefile").read_text(), "old reviewed recipe\n")

    def test_sparse_later_publication_failure_rolls_back_all_prior_replacements(self):
        donor, reviewed = self.netcontrol_donor(with_second_package=True)
        target = self.build / "imported"
        for package, content in (("luci-app-netcontrol", "old first package\n"),
                                 ("second-package", "old second package\n")):
            (target / package).mkdir(parents=True)
            (target / package / "Makefile").write_text(content)
        injection = r'''
mv() {
    local src=${@: -2:1} dst=${@: -1}
    if [[ "$src" == */second-package && "$src" != */previous/* &&
          ( "$dst" == "$TARGET/" || "$dst" == "$TARGET/second-package" ) ]]; then
        mkdir -p "$TARGET/second-package"
        cp "$src/Makefile" "$TARGET/second-package/Makefile"
        return 79
    fi
    command mv "$@"
}
'''
        result = self.sparse_with_injection(donor, reviewed, target, injection,
                                            "luci-app-netcontrol", "second-package")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.build / "indexed").exists())
        self.assertEqual((target / "luci-app-netcontrol/Makefile").read_text(), "old first package\n")
        self.assertEqual((target / "second-package/Makefile").read_text(), "old second package\n")

    @unittest.skipIf(os.name == "nt", "complete managed feed materialization restores POSIX symlinks")
    def test_s20m_installs_netcontrol_before_index_and_others_do_not_fetch_it(self):
        donor, reviewed = self.netcontrol_donor()
        script = r'''set -euo pipefail
source "$BASE_PATH/modules/custom_feed.sh"
source "$BASE_PATH/modules/feeds.sh"
eval "$(declare -f sync_sparse_packages_to_feed_dir | sed '1s/sync_sparse_packages_to_feed_dir/real_sparse_import/')"
sync_sparse_packages_to_feed_dir() {
    case "$1" in
        https://github.com/rule2c/luci-app-netcontrol.git)
            local ref=$2
            [[ "$ref" != 61364846e1188d87801f778749efc4f2a4deac43 ]] || ref=$REVIEWED
            real_sparse_import "$DONOR" "$ref" "$3" "$4" "${@:5}" ;;
        https://github.com/kenzok8/small-package.git|https://github.com/sbwml/luci-app-mosdns.git|https://github.com/sirpdboy/luci-app-partexp.git|https://github.com/nikkinikki-org/OpenWrt-nikki.git)
            local target=$3 package
            shift 4
            for package in "$@"; do mkdir -p "$target/$package"; done ;;
        *) echo "unexpected donor: $1" >&2; return 91 ;;
    esac
}
sync_repo_root_package_to_feed_dir() {
    [[ "$1" == https://github.com/adminchenyu/eMMC-Health.git ]]
    mkdir -p "$3/$5"
    printf 'DEPENDS:=+luci-base\n' > "$3/$5/Makefile"
}
git_retry() { git -c core.autocrlf=false "$@"; }
run_feed_index() { printf 'indexed\n' > "$BUILD_DIR/indexed"; }
source "$BASE_PATH/modules/managed_plugins.sh"
FEEDS_CONF=feeds.conf.default
DONOR=$1 REVIEWED=$2 REPO_URL=$3 COMMIT_HASH=$4
: > "$BUILD_DIR/$FEEDS_CONF"
install_custom_feed
'''
        for suffix in (".git", ".git///", "/"):
            with self.subTest(alias=suffix):
                result = self.shell(script, donor.as_uri(), reviewed,
                                    "https://github.com/padavanonly/immortalwrt-mt798x-6.6" + suffix,
                                    "c377f2a9263b499a6656a290481e19a9824629ea")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                package = self.build / "feeds/custom_feed/luci-app-netcontrol"
                self.assertTrue((package / "Makefile").is_file(),
                                "selected S20M Netcontrol recipe is absent before feed indexing")
                self.assertEqual((package / "Makefile").read_bytes(),
                                 (NETCONTROL_FIXTURE / "luci-app-netcontrol/Makefile").read_bytes())
                self.assertTrue((self.build / "indexed").exists())
                if suffix == ".git":
                    from test_netcontrol_compat import run_firstboot
                    runtime = self.build / "installed-firstboot"
                    boot = run_firstboot((package / "root/etc/uci-defaults/luci-netcontrol").read_text(), runtime)
                    self.assertEqual(boot.returncode, 0, boot.stdout + boot.stderr)
                    self.assertFalse(any(line.startswith("timecontrol ")
                                         for line in (runtime / "events").read_text().splitlines()),
                                     "the actual custom feed path published the unsafe raw initializer")
        result = self.shell(script, donor.as_uri(), reviewed,
                            "https://github.com/VIKINGYFY/immortalwrt.git",
                            "3fd1e27a511851b41cf082b067b60099e8e026c4")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.build / "feeds/custom_feed/luci-app-netcontrol").exists())
        (self.build / "indexed").unlink()
        result = self.shell(script, donor.as_uri(), "0" * 40,
                            "https://github.com/padavanonly/immortalwrt-mt798x-6.6.git",
                            "c377f2a9263b499a6656a290481e19a9824629ea")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.build / "indexed").exists(), "a missing pin reached feed indexing")
        self.assertFalse((self.build / "custom_feed/luci-app-netcontrol").exists())

    def test_direct_iptables_dependency_is_gated_for_new_kernels_and_repeat_is_stable(self):
        include = self.build / "include/netfilter.mk"
        include.parent.mkdir()
        include.write_text("\n".join((
            "CONFIG_IP_NF_IPTABLES_LEGACY, $(P_V4)ip_tables, ge 6.12",
            "CONFIG_IP6_NF_IPTABLES_LEGACY, $(P_V6)ip6_tables, ge 6.12",
            "CONFIG_IP_NF_IPTABLES_LEGACY, xt_standard ipt_icmp xt_tcp xt_udp xt_comment xt_set xt_SET, ge 6.12",
            "CONFIG_IP6_NF_IPTABLES_LEGACY, ip6t_icmp6, ge 6.12",
        )) + "\n")
        recipe = self.build / "package/kernel/linux/modules/netfilter.mk"
        recipe.parent.mkdir(parents=True)
        recipe.write_text("define KernelPackage/ipt-nat\n  DEPENDS:=+kmod-iptables +kmod-nf-nat\nendef\n")
        script = 'source "$BASE_PATH/modules/service_fixes.sh"; fix_netfilter_kmod_clash'
        result = self.shell(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DEPENDS:=+(!(LINUX_6_12||LINUX_6_18)):kmod-iptables +kmod-nf-nat", recipe.read_text())
        before = recipe.read_bytes()
        result = self.shell(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(before, recipe.read_bytes())

    def test_airoha_root_recipe_is_unique_and_uses_the_installed_luci_feed(self):
        package = self.build / "luci-app-airoha-npu"
        nested = package / "luci-app-airoha-npu"
        nested.mkdir(parents=True)
        (package / "Makefile").write_text("LUCI_TITLE:=Airoha NPU\ninclude ../../luci.mk\n")
        (nested / "Makefile").write_text("LUCI_TITLE:=Duplicate Airoha NPU\ninclude ../../luci.mk\n")
        script = ('source "$BASE_PATH/modules/custom_feed.sh"; '
                  'remove_nested_airoha_npu_package "$1" && fix_airoha_npu_luci_mk "$1"')
        result = self.shell(script, package)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([p.relative_to(package).as_posix() for p in package.rglob("Makefile")], ["Makefile"])
        self.assertEqual((package / "Makefile").read_text(),
                         "LUCI_TITLE:=Airoha NPU\ninclude $(TOPDIR)/feeds/luci/luci.mk\n")
        before = (package / "Makefile").read_bytes()
        result = self.shell(script, package)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(before, (package / "Makefile").read_bytes())

    def test_pinned_root_package_fetch_uses_reviewed_commit_after_remote_advances(self):
        writer = self.build / "writer"
        writer.mkdir()
        def git(*arguments):
            return subprocess.run(["git", "-C", str(writer), *arguments], capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Source fixture")
        git("config", "user.email", "source-fixture@example.invalid")
        (writer / "Makefile").write_text("LUCI_TITLE:=Reviewed package\n")
        git("add", ".")
        git("commit", "-qm", "reviewed")
        reviewed = git("rev-parse", "HEAD")
        (writer / "Makefile").write_text("LUCI_TITLE:=Unreviewed newer package\n")
        git("commit", "-qam", "newer")
        target = self.build / "custom_feed"
        target.mkdir()
        script = ('source "$BASE_PATH/modules/custom_feed.sh"; git_retry() { git "$@"; }; '
                  'sync_repo_root_package_to_feed_dir "$1" main "$2" fixture luci-app-airoha-npu "$3"')
        result = self.shell(script, writer.as_uri(), target, reviewed)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((target / "luci-app-airoha-npu/Makefile").read_text(), "LUCI_TITLE:=Reviewed package\n")
        self.assertFalse((target / "luci-app-airoha-npu/.git").exists())

    def test_local_feed_registration_creates_link_before_index_only_update(self):
        custom = self.build / 'custom_feed'
        custom.mkdir()
        conf = self.build / 'feeds.conf.default'
        conf.write_text('')
        script = ('source "$BASE_PATH/modules/custom_feed.sh"; '
                  'register_local_feed_source "$1" "$2"')
        result = self.shell(script, custom, conf)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        link = self.build / 'feeds/custom_feed'
        self.assertTrue(link.is_symlink(), 'index-only updates do not create src-link checkouts')
        self.assertEqual(link.resolve(), custom.resolve())
        result = self.shell(script, custom, conf)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(conf.read_text().count('src-link custom_feed '), 1)


if __name__ == "__main__":
    unittest.main()
