#!/usr/bin/env python3
"""Expand the selected build and reject incomplete firmware before artifact upload."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil


CORE = Path(__file__).resolve().parents[1]
N1 = "n1_immwrt"


def select_models(selection, core=CORE):
    available = sorted(p.stem for p in (core / "compilecfg").glob("*.ini"))
    if selection != "all" and selection not in available:
        raise ValueError(f"Unknown device {selection!r}")
    models = available if selection == "all" else [selection]
    if not models:
        raise ValueError("No firmware configurations found")
    for model in models:
        if not re.fullmatch(r"[a-z0-9_]+_(immwrt|libwrt)", model):
            raise ValueError(f"Invalid device name {model!r}")
        if not (core / "deconfig" / (model + ".config")).is_file():
            raise ValueError(f"Missing device configuration for {model}")
    return models


def verify_images(model, directory, core=CORE):
    if model == "all" or select_models(model, core) != [model]:
        raise ValueError("Expected a single build configuration")
    files = sorted(p for p in directory.glob("*.*") if not p.name.startswith("."))
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
        raise ValueError(f"{model}: invalid or empty artifact input")
    if model == N1:
        images = [p for p in files if p.name.endswith(".img.gz")]
        if len(images) != 1 or not re.search(r"_s905d_n1_.*_k\d+\.\d+\.\d+", images[0].name):
            raise ValueError("Expected one Packit N1 image with its own kernel version")
    elif model == "x64_immwrt":
        images = []
        for fs in ("ext4", "squashfs"):
            match = [p for p in files if p.name.endswith(f"-{fs}-combined-efi.img.gz")]
            if len(match) != 1:
                raise ValueError(f"Expected one {fs} EFI image")
            images.extend(match)
    else:
        config = (core / "deconfig" / (model + ".config")).read_text(encoding="utf-8")
        targets = re.findall(r"^CONFIG_TARGET_(?!PER_DEVICE_).+_DEVICE_([^=\s]+)=y$", config, re.M)
        if not targets:
            raise ValueError(f"No device target for {model}")
        images = []
        for target in targets:
            match = [p for p in files if p.name.endswith(
                (f"-{target}-squashfs-sysupgrade.itb", f"-{target}-squashfs-sysupgrade.bin"))]
            if len(match) != 1:
                raise ValueError(f"Expected one sysupgrade image for {target}, found {len(match)}")
            images.extend(match)
    for image in images:
        if image.name.endswith(".gz"):
            with gzip.open(image, "rb") as stream:
                if not stream.read(1):
                    raise ValueError(f"Empty image {image.name}")
                while stream.read(1024 * 1024):
                    pass  # Verify the complete compressed stream and its CRC.
    return images


def collect(model, workspace, packit):
    directory = workspace / "firmware"
    if model == N1:
        if not packit:
            raise ValueError("Packit did not export PACKAGED_OUTPUTPATH")
        # The original rootfs and module manifest describe a different kernel.
        source = verify_images(model, Path(packit))[0]
        directory = workspace / "firmware-n1"
        directory.mkdir()
        shutil.copyfile(source, directory / source.name)
        images = [directory / source.name]
    else:
        images = verify_images(model, directory)
    checksums = []
    for path in sorted(directory.glob("*.*")):
        if path.name == "sha256sums.txt" or path.name.startswith("."):
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        checksums.append(f"{digest}  {path.name}\n")
    (directory / "sha256sums.txt").write_text("".join(checksums), encoding="utf-8")
    print(f"{model}: verified {len(images)} firmware image(s)")
    print("".join(checksums), end="")
    return directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["matrix", "verify"])
    parser.add_argument("model")
    args = parser.parse_args()
    if args.command == "matrix":
        print("models=" + json.dumps(select_models(args.model), separators=(",", ":")))
    else:
        folder = collect(args.model, Path.cwd(), os.environ.get("PACKAGED_OUTPUTPATH"))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"directory=./{folder.name}", file=output)
