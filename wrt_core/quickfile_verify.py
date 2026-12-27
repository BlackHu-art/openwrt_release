#!/usr/bin/env python3
"""Require QuickFile's target Rust installation contract before using its source."""
from pathlib import Path
import re
import sys


def verify_recipe(text):
    def field(name):
        values = re.findall(r"^" + name + r"\s*:=\s*(.*?)\s*$", text, re.M)
        if len(values) != 1:
            raise ValueError(f"QuickFile requires one {name} declaration")
        return values[0]

    if field("PKG_NAME") != "quickfile":
        raise ValueError("unexpected QuickFile package name")
    if field("PKG_SOURCE") != "quickfile-src-$(PKG_VERSION).tar.xz":
        raise ValueError("QuickFile must use the reviewed source archive format")
    if not re.fullmatch(r"[0-9a-f]{64}", field("PKG_HASH")):
        raise ValueError("QuickFile source archive requires a SHA-256 hash")
    if "rust/host" not in field("PKG_BUILD_DEPENDS").split():
        raise ValueError("QuickFile requires the target Rust build dependency")
    if "feeds/packages/lang/rust/rust-package.mk" not in text or "$(RUST_ARCH_DEPENDS)" not in text:
        raise ValueError("QuickFile target Rust architecture rules are missing")
    blocks = re.findall(r"^define Package/quickfile/install\n(.*?)^endef\s*$", text, re.M | re.S)
    if len(blocks) != 1:
        raise ValueError("QuickFile installation block changed; review its source recipe")
    installs = re.findall(r"^\s*\$\(INSTALL_BIN\)\s+(.+)$", blocks[0], re.M)
    core = "$(PKG_INSTALL_DIR)/bin/quickfile $(1)/usr/bin/"
    if installs.count(core) != 1 or any("ARCH_PACKAGES" in line or "quickfile-" in line for line in installs):
        raise ValueError("QuickFile must install the target Rust output; prebuilt architecture rewrites are unsupported")


def prepare_for_core(text, core):
    """Only the new native-only Rust rules conflict with the legacy package."""
    values = core / "include/rust-values.mk"
    if not values.is_file():
        return text
    rules = values.read_text(encoding="utf-8")
    if not re.search(r"^RUST_ARCH_DEPENDS\s*:=.*\s@USE_RUST_TOOLCHAIN\b", rules, re.M):
        return text
    if not (core / "include/rust-package.mk").is_file() or not re.search(
            r"^RUST_PKG_DEPENDS\s*[:+]?=", rules, re.M):
        raise ValueError("Incomplete native Rust support in the selected core")
    if re.search(r"^\s*(?:define\s+)?Build/Compile\b", text, re.M):
        raise ValueError("Review QuickFile's new compile hook before adapting Rust")
    # QuickFile ships Cargo.lock without vendor/. A target-filtered fetch
    # misses core_detect on arm64. Fetch the full lockfile in the same Cargo
    # home, then let the core compile only the requested target offline.
    replacements = (
        ("PKG_BUILD_DEPENDS:=rust/host\n", ""),
        ("include $(TOPDIR)/feeds/packages/lang/rust/rust-package.mk\n",
         "include $(INCLUDE_DIR)/rust-package.mk\n\n"
         "define Build/Compile\n"
         '\t+cd "$(PKG_BUILD_DIR)" && $(CARGO_HOST_CONFIG_VARS) $(CARGO) fetch --locked\n'
         "\t$(call Build/Compile/Cargo)\n"
         "endef\n"),
        ("DEPENDS:=$(RUST_ARCH_DEPENDS) +liblzma\n", "DEPENDS:=$(RUST_PKG_DEPENDS) +liblzma\n"),
    )
    for before, after in replacements:
        if text.count(before) != 1:
            raise ValueError(f"Unexpected QuickFile Rust recipe, expected {before.strip()}")
        text = text.replace(before, after)
    return text


def main():
    try:
        path = Path(sys.argv[1])
        text = path.read_text(encoding="utf-8")
        verify_recipe(text)
        if len(sys.argv) == 3:
            adapted = prepare_for_core(text, Path(sys.argv[2]))
            if adapted != text:
                path.write_text(adapted, encoding="utf-8", newline="\n")
                print("QuickFile: using native core Rust with locked Cargo dependencies")
    except (OSError, ValueError, IndexError) as error:
        print(f"QuickFile source error: {error}", file=sys.stderr)
        return 1
    print("QuickFile target Rust recipe verified; original install rule retained")
    return 0


if __name__ == "__main__":
    sys.exit(main())
