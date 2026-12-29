#!/usr/bin/env bash
set -euo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo_root"

python tests/check_doc_links.py
python tests/verify_upstream_sync.py
python wrt_core/managed_plugins.py check
python tests/test_managed_plugins.py
python tests/test_managed_build.py
python tests/test_feeds_lock.py
python tests/test_upstream_build_fixes.py
python tests/test_netcontrol_compat.py
python tests/test_ci_build_modes.py
python tests/test_firmware_outputs.py
python tests/test_fw876_sources.py
python tests/test_simple_obfs_compat.py
python tests/test_simple_obfs_download.py
python tests/test_smartdns_compat.py
python tests/test_smartdns_runtime.py
python tests/test_smartdns_init.py
python tests/test_smartdns_download.py
python tests/test_kconfig_compat.py
python tests/test_istorex_selection.py
bash tests/test_kconfig_linux.sh
python tests/test_download_compat.py
python tests/test_host_unpack_tools.py
python tests/test_quickfile_source.py
python tests/test_quickstart_runtime.py
python tests/test_oaf_compat.py
python tests/test_oaf_runtime.py
python tests/test_oaf_lifecycle.py
python tests/test_theme_preservation.py
python tests/test_theme_upstream.py
python tests/test_windows_test_env.py
python tests/test_validation_gates.py
python tests/test_plugin_selection.py
python tests/test_xray_core_compat.py
python tests/test_removed_proxy_plugins.py
python tests/test_proxy_compat_pipeline.py
python tests/test_shared_xray_compat.py
python tests/test_fetch_fw876_xray.py
python tests/test_fw876_xray_compat.py
python tests/test_ssrplus_v198.py
bash tests/test_custom_feed_plugins.sh
bash tests/test_plugin_runtime.sh
bash tests/test_openclash_checksum.sh
bash tests/test_adguard_channel.sh
python tests/test_adguard_compat.py
python tests/test_openclash_backports.py
python tests/test_openclash_filename.py
python tests/test_openclash_tun_stack.py
python tests/test_openclash_updates.py
python tests/test_openclash_20261121.py
bash tests/test_banner.sh
bash tests/test_repo_checkout.sh
python tests/test_homeproxy_dns_expire.py
bash tests/test_homeproxy_compat.sh
bash tests/test_homeproxy_routing.sh
# Historical 190-r12 fixture coverage; current firmware is tested above.
bash tests/test_ssrplus_compat.sh
python tests/test_ssrplus_runtime_regressions.py
python tests/test_ssrplus_updater_regressions.py
python tests/test_ssrplus_runtime.py
python tests/test_ssrplus_followup_fixes.py
python tests/test_ssrplus_firstboot.py
python tests/test_ssrplus_persistence.py
python tests/test_ssrplus_persistence_lifecycle.py
python tests/test_ssrplus_subscription.py
python tests/test_ssrplus_core_config.py
# Contains current v198 KCP generation/loopback coverage and explicitly labelled
# historical 190-r12 cases for the remaining transports.
python tests/test_ssrplus_core_transports.py
python tests/test_ssrplus_monitor_scheduler.py
python tests/test_ssrplus_availability.py
python tests/test_ssrplus_artifacts.py
python tests/test_ssrplus_build_gate.py
python tests/test_ssrplus_v198_updates.py
bash tests/test_argon_compat.sh
bash tests/test_miniupnpd_compat.sh
bash tests/test_libffi_compat.sh
bash tests/test_build_steps.sh
bash tests/test_docker_stack_gate.sh
bash tests/test_packit_rootfs.sh
python tests/test_workflow_inputs.py
python tests/test_firmware_release.py
python tests/test_cleanup_history.py
