"""Release behavior with local fixtures. Never calls GitHub."""
import copy
import gzip
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wrt_core/ci"))
import firmware_release as release
import firmware_outputs as images

SHA = "a" * 40


class FakeGitHub:
    def __init__(self):
        self.calls = []
        self.saved = {}
        self.tag_sha = SHA
        self.moved_tag = False
        self.corrupt = False
        self.collision = False

    def __call__(self, method, path, data=None):
        self.calls.append((method, path))
        if method == "POST" and path == "git/refs":
            if self.collision:
                raise RuntimeError("Reference already exists")
            assert data["sha"] == SHA
            self.ref = data["ref"]
            return {"ref": self.ref, "object": {"sha": self.tag_sha, "type": "commit"}}
        if method == "GET" and path.startswith("git/ref/tags/"):
            assert path == "git/ref/" + self.ref.removeprefix("refs/")
            return {"ref": self.ref, "object": {"sha": "b" * 40 if self.moved_tag else self.tag_sha, "type": "commit"}}
        if method == "POST" and path == "releases":
            assert data["target_commitish"] == SHA and data["draft"] is True
            assert self.ref == "refs/tags/" + data["tag_name"]
            self.saved = dict(data, id=71, assets=[], target_commitish="master",
                              html_url="https://github.com/owner/repo/releases/tag/" + data["tag_name"])
        elif method == "POST" and path.startswith("releases/71/assets?name="):
            assert self.saved["draft"]
            self.saved["assets"].append(dict(name=data.name, state="uploaded", size=data.stat().st_size,
                                             digest="sha256:" + ("0" * 64 if self.corrupt else release.digest(data))))
            return self.saved["assets"][-1]
        elif method == "PATCH" and path == "releases/71":
            assert self.saved["draft"] and not data["draft"]
            self.saved.update(data)
        elif not (method == "GET" and path == "releases/71"):
            raise AssertionError((method, path))
        return copy.deepcopy(self.saved)


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.model = "n1_immwrt"
        self.src = self.work / "packit"
        self.src.mkdir()
        (self.src / "openwrt_s905d_n1_R26.12.26_k6.6.120-flippy-94+.img.gz").write_bytes(gzip.compress(b"disk"))
        (self.src / "old.manifest").write_text("kernel - 6.18.68\n")
        self.folder = images.collect(self.model, self.work, str(self.src))
        self.env = dict(GITHUB_REPOSITORY="owner/repo", GITHUB_REF="refs/heads/master", GITHUB_SHA=SHA,
                        GITHUB_RUN_ID="98765", GITHUB_RUN_ATTEMPT="2", BUILD_ATTEMPT="1",
                        BUILD_DATE="26.12.29_23.20.10", CORE_SHA=release.core_commit(self.model),
                        CHECKSUM_SHA=release.digest(self.folder/"sha256sums.txt"))
        self.fake = FakeGitHub()

    def publish(self):
        with patch.dict(os.environ, self.env):
            return release.publish(self.folder, self.model, self.fake)

    def test_fresh_draft_checked_before_publication_and_unique_on_retry(self):
        self.publish()
        a = self.fake.saved
        self.assertEqual(a["target_commitish"], "master")
        self.assertEqual(self.fake.calls.count(("GET", "git/ref/tags/" + a["tag_name"])), 2)
        self.assertFalse(a["draft"])
        self.assertEqual(a["name"], "斐讯 N1 · ImmortalWrt · 内核 6.6.120 · 2026-12-29")
        for field in (self.model, "6.6.120", "20261229", "98765", SHA[:12]):
            self.assertIn(field, a["tag_name"])
        for field in (SHA, self.env["CORE_SHA"], self.env["CHECKSUM_SHA"]):
            self.assertIn(field, a["body"])
        self.assertEqual({f["name"] for f in a["assets"]}, {p.name for p in self.folder.iterdir()})
        self.assertEqual(len(a["assets"]), 2)
        front, marker, details = a["body"].partition("<details>")
        self.assertTrue(marker)
        self.assertIn("📦 内核版本：`6.6.120`", front)
        self.assertIn("🔧 默认 LAN 地址：`10.0.0.1`", front)
        self.assertNotIn("Wi-Fi", front)
        self.assertNotIn("Installed Plugins", front)
        self.assertIn("Packit", front)
        self.assertIn("flippy-94+.img.gz", details)
        self.assertTrue(details.endswith("</details>"))
        self.assertEqual(self.fake.calls.count(("PATCH","releases/71")), 1)
        self.env["GITHUB_RUN_ATTEMPT"] = "3"
        self.fake = FakeGitHub()
        self.publish()
        self.assertNotEqual(a["tag_name"], self.fake.saved["tag_name"])

    def test_existing_ref_and_wrong_sha_stop_before_creating_release(self):
        for setting in ("collision", "tag_sha"):
            self.fake = FakeGitHub()
            setattr(self.fake, setting, True if setting == "collision" else "b"*40)
            with self.assertRaises((ValueError, RuntimeError)):
                self.publish()
            self.assertFalse(self.fake.saved)

    def test_tag_moved_during_upload_never_publishes(self):
        self.fake.moved_tag = True
        with self.assertRaisesRegex(ValueError, "Tag is not bound"):
            self.publish()
        self.assertTrue(self.fake.saved["draft"])
        self.assertNotIn(("PATCH", "releases/71"), self.fake.calls)

    def test_wrong_asset_digest_never_publishes(self):
        self.fake.corrupt = True
        with self.assertRaises((ValueError, RuntimeError)):
            self.publish()
        self.assertTrue(self.fake.saved["draft"])
        self.assertNotIn(("PATCH", "releases/71"), self.fake.calls)

    def test_upload_backoff_only_on_explicit_refusal(self):
        path = "releases/71/assets?name=image%2B.img.gz"
        asset = next(self.folder.glob("*.img.gz"))
        received = []

        def receive(method, url, stream, headers):
            self.assertEqual((method, url), ("POST", "/repos/owner/repo/" + path))
            self.assertEqual(int(headers["Content-Length"]), asset.stat().st_size)
            received.append(stream.read())

        def response(status):
            value = Mock(status=status)
            value.read.return_value = b'{"id": 91}'
            value.getheader.return_value = "10"
            return value

        with patch.dict(os.environ, self.env, GH_TOKEN="fixture"), patch.object(
                release.http.client, "HTTPSConnection") as connection, patch.object(release.time, "sleep") as sleep:
            client = connection.return_value
            client.request.side_effect = receive
            client.getresponse.side_effect = [response(429), response(201), response(502), TimeoutError()]
            self.assertEqual(release.github("POST", path, asset), {"id": 91})
            connection.assert_called_with("uploads.github.com", timeout=300)
            self.assertEqual(received, [asset.read_bytes()] * 2)
            with self.assertRaisesRegex(RuntimeError, "502"):
                release.github("POST", path, asset)
            with self.assertRaises(TimeoutError):
                release.github("POST", path, asset)
            self.assertEqual(len(received), 4)
            sleep.assert_called_once_with(10)

    def test_fail_closed_before_any_write(self):
        for key, invalid in (("GITHUB_REF","refs/heads/test"),("GITHUB_SHA","master"),
                             ("CORE_SHA","c"*40),("CHECKSUM_SHA","e"*64),("BUILD_ATTEMPT","99"),
                             ("BUILD_DATE", "26.02.30_00.00.00")):
            old = self.env[key]
            self.env[key] = invalid
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.publish()
            self.env[key] = old
        extra = self.folder/"kmods_n1_6.18.tar.gz"
        extra.write_bytes(b"foreign modules")
        with self.assertRaises(ValueError):
            self.publish()
        self.env["CHECKSUM_SHA"] = release.write_checksums(self.folder)
        with self.assertRaises(ValueError):
            self.publish()
        extra.unlink()
        self.env["CHECKSUM_SHA"] = release.write_checksums(self.folder)
        next(self.folder.glob("*.img.gz")).write_bytes(gzip.compress(b"different disk"))
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.fake.calls, [])

    def test_device_lookup_by_publication_date_across_old_and_new_tags(self):
        from latest_release import newest
        def item(tag, time, **kwargs):
            return dict(tag_name=tag, published_at=time, html_url=tag, **kwargs)
        old = item("n1_immwrt_26.12.19_11.22.33", "2026-12-19T12:01:01Z")
        new = item("n1_immwrt_k6.6.120_20261229_r11.2_000000000000", "2026-12-29T12:01:01Z")
        releases = [old, item("n1_immwrt_k-other", None, draft=True),
                    item("n1_immwrt_test", "2026-12-31T00:00:00Z", prerelease=True),
                    item("x64_immwrt_26.12.30", "2026-12-30T00:00:00Z")]
        self.assertEqual(newest(releases, self.model), old)
        self.assertEqual(newest(releases + [new, old], self.model), new)
        with self.assertRaises(ValueError):
            newest(releases, "n1")

    def test_all_titles_and_real_manifest_kernel(self):
        titles = set()
        for model in images.select_models("all"):
            title = release.title(model, "6.12.122", "2026-12-29")
            titles.add(title)
            distro = "LiBwrt" if model.endswith("_libwrt") else "ImmortalWrt"
            self.assertTrue(title.endswith(f" · {distro} · 内核 6.12.122 · 2026-12-29"))
            if model.startswith("jdcloud_ipq60xx_"):
                self.assertTrue(title.startswith("京东云 AX6600 · "))
        self.assertEqual(len(titles), 18)
        (self.work/"sample.manifest").write_text("kernel - 6.12.122~abc-r1\n")
        self.assertEqual(release.kernel_version(self.work, "redmi_ax6_libwrt"), "6.12.122")
        (self.work/"bad.manifest").write_text("kernel - 6.12.123\n")
        with self.assertRaises(ValueError):
            release.kernel_version(self.work, "redmi_ax6_libwrt")

    def test_x64_requires_both_images_and_matching_kmods(self):
        self.model = "x64_immwrt"
        self.env["CORE_SHA"] = release.core_commit(self.model)
        self.folder = self.work/"firmware"
        self.folder.mkdir()
        for fs in ("ext4","squashfs"):
            (self.folder/f"test-{fs}-combined-efi.img.gz").write_bytes(gzip.compress(fs.encode()))
        (self.folder/"boot.manifest").write_text("kernel - 6.18.68~abc\nluci-app-openclash - 1\n")
        self.env["CHECKSUM_SHA"] = release.write_checksums(self.folder)
        with self.assertRaises(ValueError):
            self.publish()
        kmods = self.work/"action_build/bin/targets/arch/packages"
        kmods.mkdir(parents=True)
        (kmods/"kmod-driver_6.18.68.ipk").write_bytes(b"module")
        release.package_kmods(self.work, self.model)
        self.env["CHECKSUM_SHA"] = release.write_checksums(self.folder)
        self.publish()
        self.assertIn("luci-app-openclash", self.fake.saved["body"])
        self.assertIn("6.18.68",self.fake.saved["name"])
        self.assertEqual(len(self.fake.saved["assets"]),5)
        self.assertNotIn("Wi-Fi", self.fake.saved["body"])

    def test_release_summary_keeps_device_defaults_and_three_column_plugin_list(self):
        self.model = "jdcloud_ipq60xx_libwrt"
        self.env["CORE_SHA"] = release.core_commit(self.model)
        self.folder = self.work / "firmware"
        self.folder.mkdir()
        for board in ("jdcloud_re-ss-01", "jdcloud_re-cs-02", "jdcloud_re-cs-07", "redmi_ax5-jdcloud"):
            (self.folder / f"libwrt-{board}-squashfs-sysupgrade.bin").write_bytes(board.encode())
        for board, apps in (("a", ["store", "oaf", "homeproxy"]), ("b", ["store", "argon-config"])):
            (self.folder / f"{board}.manifest").write_text(
                "kernel - 6.12.122~abc\n" + "".join(f"luci-app-{app} - 1\n" for app in apps))
        kmods = self.work / "action_build/bin/targets/arch/packages"
        kmods.mkdir(parents=True)
        (kmods / "kmod-driver_6.12.122.ipk").write_bytes(b"module")
        release.package_kmods(self.work, self.model)
        self.env["CHECKSUM_SHA"] = release.write_checksums(self.folder)
        self.publish()
        front, marker, details = self.fake.saved["body"].partition("<details>")
        self.assertTrue(marker)
        self.assertIn("**适用机型**：京东云雅典娜", front)
        self.assertIn("太乙（RE-CS-07）", front)
        self.assertIn("初始 Wi-Fi 密码：`12345678`", front)
        self.assertIn("不含太乙", front)
        self.assertIn("🧩 Installed Plugins", front)
        rows = front.split("```")[1].strip().splitlines()
        self.assertEqual([line.split() for line in rows], [
            ["luci-app-argon-config", "luci-app-homeproxy", "luci-app-oaf"], ["luci-app-store"]])
        for value in (SHA, self.env["CORE_SHA"], self.env["CHECKSUM_SHA"],
                      "/actions/runs/98765/attempts/1", "sha256sum --ignore-missing", "sysupgrade.bin"):
            self.assertNotIn(value, front)
            self.assertIn(value, details)
        self.assertEqual(details.count("sysupgrade.bin"), 4)

    def test_plugin_name_cannot_break_out_of_the_plugin_list(self):
        with self.assertRaisesRegex(ValueError, "Invalid LuCI plugin"):
            release.release_body("redmi_ax5_immwrt", "6.18.41", ["luci-app-oaf\n```"], ["image.bin"],
                                 root="https://github.com/owner/repo", sha=SHA, source="b" * 40,
                                 run="123", build_attempt="1", attempt="1", checksum="c" * 64)


if __name__ == "__main__":
    unittest.main()
