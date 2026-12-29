#!/usr/bin/env bash

error_handler() {
    echo "Error occurred in script at line: ${BASH_LINENO[0]}, command: '${BASH_COMMAND}'"
}

FEEDS_CONF="feeds.conf.default"
GOLANG_REPO="https://github.com/sbwml/packages_lang_golang"
GOLANG_COMMIT="f6dc3b9748b0ed1ed38933f913e1516e187868d2"  # 27.x, Go 1.27.5
THEME_SET="argon"
LAN_ADDR="10.0.0.1"

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
BASE_PATH=${BASE_PATH:-$SCRIPT_DIR}

# 按静态职责加载模块，执行顺序仍由本脚本统一控制。
source "$SCRIPT_DIR/modules/network.sh"
source "$SCRIPT_DIR/modules/repo.sh"
source "$SCRIPT_DIR/modules/feeds.sh"
source "$SCRIPT_DIR/modules/managed_plugins.sh"
source "$SCRIPT_DIR/modules/custom_feed.sh"
source "$SCRIPT_DIR/modules/verify.sh"
source "$SCRIPT_DIR/modules/docker.sh"
source "$SCRIPT_DIR/modules/feed_source_fixes.sh"
source "$SCRIPT_DIR/modules/package_source_updates.sh"
source "$SCRIPT_DIR/modules/target_fixes.sh"
source "$SCRIPT_DIR/modules/luci_fixes.sh"
source "$SCRIPT_DIR/modules/service_fixes.sh"
source "$SCRIPT_DIR/modules/plugin_compat.sh"
source "$SCRIPT_DIR/modules/xray_core_compat.sh"


# 阶段顺序不可随意调整：feeds install 前后依赖的目录不同。
stage_repo_checkout() {
    # 从干净的上游源码树开始，保证后续修正基线一致。
    local reused_checkout=0
    if [[ -e "$BUILD_DIR" ]]; then
        python3 "$BASE_PATH/feeds_lock.py" preflight "$BUILD_DIR" --repo-url "$REPO_URL" --commit "$COMMIT_HASH" || return 1
        reused_checkout=1
    fi
    clone_repo || return 1
    # Existing reviewed trees contain generated LAN/package changes. Clean with
    # their known core and reset those changes before switching device commits.
    # Fresh clones must select their reviewed core before running native code.
    if [[ $reused_checkout == 0 ]]; then
        checkout_repo_ref || return 1
    fi
    clean_up || return 1
    reset_feeds_conf
}

stage_upstream_feeds_update() {
    # 先生成上游 feeds/* 工作树。
    update_feeds
}

stage_feed_source_cleanup() {
    # 清理会与 custom_feed 替换包冲突的上游 feed 包。
    remove_unwanted_packages
    remove_tweaked_packages
}

stage_custom_feed_prepare() {
    # custom_feed 以 src-link 加入 feeds，仍属于 install 前阶段。
    install_custom_feed
}

stage_pre_install_source_fixes() {
    # 这里仅修改源码树与 feeds/*，不能依赖 package/feeds/*。
    ensure_libffi_source || return 1
    fix_fortify_stdio || return 1
    update_homeproxy || return 1
    fix_ssrplus_compat "$(get_custom_feed_worktree_dir)/luci-app-ssr-plus" || return 1
    fix_openclash_compat "$(get_custom_feed_worktree_dir)/luci-app-openclash" || return 1
    fix_default_set
    fix_miniupnpd || return 1
    update_golang || return 1
    fix_sing_box_compat "$(get_custom_feed_worktree_dir)/sing-box" || return 1
    fix_xray_core_compat "$(get_custom_feed_worktree_dir)/xray-core" || return 1
    python3 "$BASE_PATH/simple_obfs_compat.py" "$(get_custom_feed_worktree_dir)/simple-obfs" || return 1
    change_dnsmasq2full
    fix_mk_def_depends

    update_default_lan_addr
    remove_something_nss_kmod
    update_ath11k_fw || return 1
    # fix_mkpkg_format_invalid
    change_cpuusage
    update_tcping
    add_ax6600_led
    set_custom_task
    update_nss_pbuf_performance
    set_build_signature
    update_nss_diag
    update_menu_location
    fix_compile_coremark
    update_dnsmasq_conf
    add_backup_info_to_sysupgrade
    update_mosdns_deconfig
    fix_quickstart || return 1
    update_oaf_deconfig || return 1
    add_timecontrol
    add_quickfile || return 1
    update_lucky || return 1
    fix_rust_compile_error
    update_smartdns || return 1
    update_mwan3_fw4
    update_diskman
    update_dockerman
    set_nginx_default_config
    update_uwsgi_limit_as
    update_argon || return 1
    update_argon_config || return 1
    update_aurora || return 1
    update_aurora_config || return 1
    update_nginx_ubus_module
    # 软件源和签名策略由各自的固件底座生成，首次启动时保留原配。
    check_default_settings
    fix_easytier_mk
    remove_attendedsysupgrade
    fix_kconfig_recursive_dependency || return 1
}

stage_feeds_install() {
    # install 后才会生成 package/feeds/*。
    install_feeds
}

stage_post_install_package_fixes() {
    # 这里处理已安装到 package/feeds/* 的包和最终一致性检查。
    verify_custom_feed_installed_paths
    docker_stack_sync_nftables_compat_if_selected "$DOCKER_STACK_SELECTED" "$BUILD_DIR" "0"
    fix_easytier_lua
    update_adguardhome || return 1
    update_script_priority
    update_geoip || return 1
    fix_openssl_ktls
    fix_opkg_check
    fix_netfilter_kmod_clash
    fix_quectel_cm
    install_pbr_cmcc
    fix_pbr_ip_forward
    # apply_hash_fixes
}

initialize_update_arguments() {
    REPO_URL=${1:-}
    REPO_BRANCH=${2:-}
    BUILD_DIR=${3:-}
    COMMIT_HASH=${4:-}
    DOCKER_STACK_SELECTED=${5:-}

    case "$DOCKER_STACK_SELECTED" in
        0|1) ;;
        *)
            echo "Error: Docker stack selection fifth parameter must be 0 or 1." >&2
            return 2
            ;;
    esac

    # 转换为绝对路径，避免后续 cd 后路径失效。
    if [[ "$BUILD_DIR" != /* ]]; then
        BUILD_DIR="$(pwd)/$BUILD_DIR"
    fi
    # OpenWrt's native scripts honor inherited TOPDIR before their own location.
    # Bind it here for clean, custom feed update, install and child Make calls.
    export TOPDIR="$BUILD_DIR"
}

main() {
    initialize_update_arguments "$@"
    trap 'error_handler' ERR
    stage_repo_checkout
    stage_upstream_feeds_update
    stage_feed_source_cleanup
    stage_custom_feed_prepare
    stage_pre_install_source_fixes
    stage_feeds_install
    stage_post_install_package_fixes
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -eE
    main "$@"
fi
