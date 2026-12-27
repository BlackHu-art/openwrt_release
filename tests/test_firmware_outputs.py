#!/usr/bin/env python3
"""Exercise the same selection and artifact checks as Build WRT."""
import gzip
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wrt_core/ci"))
import firmware_outputs as outputs


class FirmwareOutputs(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name)
        self.firmware = self.workspace / "firmware"
        self.firmware.mkdir()

    def test_all_expands_to_every_configuration_and_matches_single_build_choices(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/build_wrt.yml").read_text())
        event = workflow.get("on", workflow.get(True))
        self.assertEqual(set(event), {"workflow_dispatch"})
        choices = event["workflow_dispatch"]["inputs"]["model"]["options"]
        models = outputs.select_models("all")
        self.assertCountEqual(choices, models + ["all"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        build = workflow["jobs"]["build"]
        self.assertFalse(build["strategy"]["fail-fast"])
        self.assertIn("devices", build["needs"])
        self.assertIn("ssrplus-gate", build["needs"])
        self.assertIn("needs.devices.outputs.models", build["strategy"]["matrix"]["model"])
        steps = {step["name"]: step for step in build["steps"]}
        self.assertEqual(steps["Build Firmware"]["env"]["BUILD_DEVICE"], "${{ matrix.model }}")
        for name in ("Select Packit Rootfs", "Package OpenWrt Firmware"):
            self.assertIn("matrix.model == 'n1_immwrt'", steps[name]["if"])
            self.assertIn("inputs.build_mode != 'config_only'", steps[name]["if"])
        for name in ("Verify Firmware", "Upload Firmware"):
            self.assertIn("inputs.build_mode != 'config_only'", steps[name]["if"])
        for model in models:
            self.assertEqual(outputs.select_models(model), [model])
        for invalid in ("", "../n1_immwrt", "unknown", "all,other"):
            with self.assertRaises(ValueError):
                outputs.select_models(invalid)

    def test_each_jdcloud_variant_is_required_and_the_checksums_match(self):
        model = "jdcloud_ipq60xx_libwrt"
        (self.firmware / "firmware.manifest").write_text("packages")
        for target in ("jdcloud_re-ss-01", "jdcloud_re-cs-02", "jdcloud_re-cs-07", "redmi_ax5-jdcloud"):
            with self.assertRaisesRegex(ValueError, "sysupgrade image"):
                outputs.collect(model, self.workspace, None)
            path = self.firmware / f"libwrt-qualcommax-ipq60xx-{target}-squashfs-sysupgrade.bin"
            path.write_bytes(target.encode())
        output = outputs.collect(model, self.workspace, None)
        self.assertEqual(output, self.firmware)
        sums = (output / "sha256sums.txt").read_text().splitlines()
        self.assertEqual(len(sums), 5)
        for line in sums:
            checksum, filename = line.split("  ")
            self.assertEqual(hashlib.sha256((output / filename).read_bytes()).hexdigest(), checksum)

    def test_x64_requires_both_efi_images_and_rejects_truncated_gzip(self):
        model = "x64_immwrt"
        for fs in ("ext4", "squashfs"):
            with self.assertRaisesRegex(ValueError, "EFI image"):
                outputs.verify_images(model, self.firmware)
            path = self.firmware / f"immortalwrt-x86-64-generic-{fs}-combined-efi.img.gz"
            path.write_bytes(gzip.compress(b"image"))
        self.assertEqual(len(outputs.verify_images(model, self.firmware)), 2)
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaises(EOFError):
            outputs.verify_images(model, self.firmware)

    def test_efi_accepts_only_intact_fwtool_signatures_and_preserves_signed_bytes(self):
        # x86/image/Makefile runs fwtool -S *after* libdeflate-gzip.
        # It stores the uncomplemented CRC over the stream plus the signature.
        def signed(stream, signature=b"\x01dtest certificate"):
            body = stream + signature
            return body + struct.pack(">4sI4sI", b"FWx0", zlib.crc32(body) ^ 0xffffffff,
                                      bytes(4), len(signature) + 16)

        raw = gzip.compress(b"complete image" * 5000)
        for fs in ("squashfs", "ext4"):
            path = self.firmware / f"immortalwrt-x86-64-generic-{fs}-combined-efi.img.gz"
            path.write_bytes(signed(raw))
        outputs.collect("x64_immwrt", self.workspace, None)
        self.assertEqual(path.read_bytes(), signed(raw))
        self.assertIn(hashlib.sha256(signed(raw)).hexdigest(), (self.firmware / "sha256sums.txt").read_text())
        wrong_crc = bytearray(signed(raw))
        wrong_crc[-17] ^= 1
        bad_stream = bytearray(raw)
        bad_stream[-8] ^= 1
        for malformed in (raw + b"unexpected", wrong_crc, signed(raw)[:-1], signed(raw[:-1]),
                          signed(bad_stream), signed(raw, b""), signed(raw, bytes(1025)),
                          signed(raw)[:-4] + bytes(4), signed(gzip.compress(b""))):
            with self.subTest(size=len(malformed)), self.assertRaises((ValueError, OSError, EOFError, zlib.error)):
                path.write_bytes(malformed)
                outputs.verify_images("x64_immwrt", self.firmware)

    def test_n1_upload_contains_only_the_packit_image_and_its_checksum(self):
        (self.firmware / "core.manifest").write_text("kernel - 6.18")
        (self.firmware / "rootfs.tar.gz").write_bytes(gzip.compress(b"rootfs"))
        with self.assertRaisesRegex(ValueError, "PACKAGED_OUTPUTPATH"):
            outputs.collect(outputs.N1, self.workspace, None)
        packit = self.workspace / "packaged"
        packit.mkdir()
        with self.assertRaisesRegex(ValueError, "Packit N1"):
            outputs.collect(outputs.N1, self.workspace, packit)
        path = packit / "openwrt_s905d_n1_R26.12.03_k6.6.120-flippy-94+.img.gz"
        path.write_bytes(gzip.compress(b"bootable"))
        folder = outputs.collect(outputs.N1, self.workspace, packit)
        self.assertEqual(set(p.name for p in folder.iterdir()), {path.name, "sha256sums.txt"})
        self.assertEqual(path.read_bytes(), (folder / path.name).read_bytes())


if __name__ == "__main__":
    unittest.main()
