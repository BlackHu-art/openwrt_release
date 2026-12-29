#!/usr/bin/env bash
set -euo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
BASE_PATH="$repo_root/wrt_core"
source "$repo_root/wrt_core/modules/custom_feed.sh"
source "$repo_root/wrt_core/modules/feeds.sh"
temp_base=$(cd "${TMPDIR:-/tmp}" && pwd -P)
test_root=$(mktemp -d "$temp_base/custom-feed-plugins.XXXXXX")
cleanup() {
    case "$test_root" in
        "$temp_base"/custom-feed-plugins.*) rm -rf -- "$test_root" ;;
        *) echo "Unexpected test path: $test_root" >&2 ;;
    esac
}
trap cleanup EXIT
BUILD_DIR="$test_root/build"
FEEDS_CONF=feeds.conf.default
mkdir -p "$BUILD_DIR"
: > "$BUILD_DIR/$FEEDS_CONF"

# Source transfer is replaced here; full local payloads and POSIX symlinks are
# checked by test_managed_build.py on Linux. Feed registration,
# missing-directory validation and install_custom_feed orchestration run as-is.
python3() { :; }
install_managed_custom_feed() {
    local package
    for package in luci-app-ssr-plus chinadns-ng dns2socks dns2tcp lua-neturl microsocks mosdns shadowsocks-rust shadowsocksr-libev simple-obfs tcping v2ray-plugin ipt2socks upx xray-core sing-box luci-app-homeproxy oaf open-app-filter luci-app-oaf \
        luci-app-istorex quickstart luci-app-quickstart luci-app-store taskd luci-lib-taskd luci-lib-xterm; do
        mkdir -p "$1/$package"
        printf 'PKG_NAME:=%s\n' "$package" > "$1/$package/Makefile"
    done
}
sync_sparse_packages_to_feed_dir() {
    local url=$1 branch=$2 target=$3 label=$4 package
    shift 4
    printf '%s|%s|%s\n' "$url" "$branch" "$*" >> "$test_root/sources"
    for package in "$@"; do
        case "$package" in
            luci-app-ssr-plus|xray-core|chinadns-ng|dns2socks|dns2tcp|lua-neturl|microsocks|mosdns|shadowsocks-rust|shadowsocksr-libev|simple-obfs|tcping|v2ray-plugin|ipt2socks|upx)
                echo "FAIL: managed fw876 package requested remotely: $package" >&2; return 1 ;;
        esac
        mkdir -p "$target/$package"
        printf 'PKG_NAME:=%s\n' "$package" > "$target/$package/Makefile"
    done
}
sync_repo_root_package_to_feed_dir() {
    printf '%s|%s|%s|%s\n' "$1" "$2" "${6:-}" "$5" >> "$test_root/sources"
    if [[ $5 == luci-app-airoha-npu && ${AIROHA_FETCH_FAIL:-0} == 1 ]]; then
        echo 'simulated Airoha donor outage' >&2
        return 1
    fi
    mkdir -p "$3/$5"
    printf 'DEPENDS:=+luci-base +luci-js-deps +rpcd\n' > "$3/$5/Makefile"
}
run_feed_index() {
    [[ "$*" == "custom custom_feed" ]]
    [[ -L "$BUILD_DIR/feeds/custom_feed" ]]
}

REPO_URL=https://github.com/VIKINGYFY/immortalwrt.git
COMMIT_HASH=3fd1e27a511851b41cf082b067b60099e8e026c4
AIROHA_FETCH_FAIL=1
install_custom_feed
[[ ! -e "$BUILD_DIR/custom_feed/luci-app-airoha-npu" ]]
for package in luci-app-ssr-plus luci-app-partexp; do
    [[ -s "$BUILD_DIR/feeds/custom_feed/$package/Makefile" ]] || {
        echo "FAIL: requested plugin has no feed source: $package" >&2
        exit 1
    }
done
# Check the actual sync arguments, including the selected subdirectories.
# Root packages take their commit separately from the initial clone branch.
while IFS= read -r expected; do
    grep -Fxq "https://github.com/$expected" "$test_root/sources" || {
        echo "FAIL: missing reviewed feed source or package selection: $expected" >&2
        exit 1
    }
done <<'PINS'
sbwml/luci-app-mosdns.git|a8a6caffe04167dbb17407a63463eb4ce7243873|luci-app-mosdns
sirpdboy/luci-app-partexp.git|ef79d6b8c7f1e4d476be55dabb4c34d5b7f334c5|luci-app-partexp
nikkinikki-org/OpenWrt-nikki.git|2f47af550bc2562f103b4966f494e456b0e0b931|nikki luci-app-nikki mihomo-meta
adminchenyu/eMMC-Health.git|main|f17cbea85ebcb9071b659ac7bafd2c56a9de7b3c|luci-app-emmc-health
PINS
grep -Fxq 'DEPENDS:=+luci-base +rpcd' "$BUILD_DIR/custom_feed/luci-app-emmc-health/Makefile"
if grep -Fq 'https://github.com/fw876/helloworld.git|' "$test_root/sources"; then
    echo 'FAIL: pinned fw876 sources were requested from rolling upstream' >&2
    exit 1
fi
for plugin in passwall passwall2; do
    [[ ! -e "$BUILD_DIR/feeds/custom_feed/luci-app-$plugin" ]]
    if grep -Fq "https://github.com/Openwrt-Passwall/openwrt-$plugin.git|" "$test_root/sources"; then
        echo "FAIL: removed $plugin repository was imported" >&2
        exit 1
    fi
done
grep -Fq "src-link custom_feed $BUILD_DIR/custom_feed" "$BUILD_DIR/$FEEDS_CONF"
echo "custom feed selected plugins: PASS"

# W1701K must require the pinned NPU package, while unrelated targets must not
# depend on that donor being available.
REPO_URL=https://github.com/ZqinKing/immortalwrt.git
COMMIT_HASH=f3c2e62e436b999aa1b732199fabd4eeffd8dca6
if install_custom_feed; then
    echo 'FAIL: W1701K accepted a missing NPU package' >&2
    exit 1
fi
AIROHA_FETCH_FAIL=0
for REPO_URL in https://github.com/ZqinKing/immortalwrt.git https://github.com/ZqinKing/immortalwrt.git/ https://github.com/ZqinKing/immortalwrt/; do
    install_custom_feed
    [[ -s "$BUILD_DIR/custom_feed/luci-app-airoha-npu/Makefile" ]]
done
echo "custom feed Airoha source selection: PASS"

# Exercise an unmanaged sparse import locally. Managed fw876 packages are
# covered by the production loader and the overwrite rejection Python tests.
source "$repo_root/wrt_core/modules/custom_feed.sh"
source_repo="$test_root/local-upstream"
receipt_target="$test_root/imported"
mkdir -p "$source_repo/external-example" "$receipt_target"
git -C "$source_repo" init -q
git -C "$source_repo" config user.name 'Feed regression'
git -C "$source_repo" config user.email 'feed-regression@example.invalid'
git -C "$source_repo" config core.autocrlf false
printf 'PKG_NAME:=external-example\n' > "$source_repo/external-example/Makefile"
git -C "$source_repo" add .
git -C "$source_repo" -c commit.gpgsign=false commit -qm 'Local import fixture'
git_retry() { git -c core.autocrlf=false "$@"; }
sync_sparse_packages_to_feed_dir "$source_repo" '' "$receipt_target" 'local regression' external-example
cmp "$source_repo/external-example/Makefile" "$receipt_target/external-example/Makefile"
[[ ! -e "$receipt_target/external-example/.git" ]]
echo "custom feed external package import: PASS"
