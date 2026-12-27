# 2026-12-27 固件更新与全量编译

本轮保留 18 份设备配置、现有插件选择和局域网设置。使用 [Build WRT](../../.github/workflows/build_wrt.yml) 构建时，选 `all` 和 `firmware` 会编译全部配置。固件保存在该次运行的 Artifacts，工作流没有发布步骤。

## 固件底座和软件源

| 配置 | 采用的变更 |
| --- | --- |
| 4 份 LiBwrt | [25.12-nss 对比](https://github.com/LiBwrt/openwrt-6.x/compare/0baf5db...9a3d1a9)包含内核 6.12.122、无线关联和 WDS 修正、dnsmasq 与 nat46 补丁更新，以及移除失效的内核下载镜像。 |
| 4 份 ImmortalWrt 主线 | [主线对比](https://github.com/immortalwrt/immortalwrt/compare/78eb1c4...b84931d)包含内核 6.18.68、启动阶段 DNS 服务调整、无线和构建工具修复。这个内核版本指源码，N1 最终镜像由 Packit 配套内核。 |
| 其余 10 份 | 两组 VIKINGYFY、W1701K 和 S20M 的固件提交保持不变。按[来源锁](../../wrt_core/feeds.lock.json)更新适用的管理界面、维护分支软件包和路由软件源。 |

[主线 packages 已移除旧 Rust 工具链](https://github.com/immortalwrt/packages/commit/3a9f8b5d422b2f1f9913b1f4411b22cb9fd12cb4)。QuickFile、SmartDNS 和 shadowsocks-rust 的构建配方仍需旧路径。保留原有两组主线 packages 锁，更新 [Bandix](https://github.com/timsaya/openwrt-bandix/commit/03fb19ca9794b664523977b0121573a813666913) 对新旧路径的兼容。升级主线 packages 前需同时迁移依赖并跑真实索引。

## 插件

- [Argon 3.2.3](https://github.com/jerrykuku/luci-theme-argon/compare/435760b...2480bac)包含稳定版之后的 apk 下载器修复，另有更新检查、界面缓存、长主机名和手机显示修复。按 [受管来源锁](../../wrt_core/managed/sources.lock.json)核对 257 个文件和许可。
- [SSR Plus 和 Xray](../fw876-upstream-backports.md)只在构建时移植订阅计划布局和 Go 源码暂存修复。
- [sing-box 1.14.10 配方](https://github.com/immortalwrt/packages/commit/2ae29a3b91592a597af54299b48e99dd47d888fd)采用实际 Makefile 的版本号和哈希。保留本项目编译选项。
- [small-package](https://github.com/kenzok8/small-package/tree/02f442c8167f8cb1ef994c2c7e3d1f3639362d10) 固定到已审查的提交，使这一批配置使用相同的外部包。AdGuard Home 1.0.3 核心和前端归档均已按配方校验。OpenClash 0.48.002 子目录的 Git 标识仍为 `d544bd03cdaae26d19836bd911875458ba9cae76`，保留[现有移植](../../wrt_core/compat/openclash-runtime/sources.json)。开发分支新的 oixCloud 检查、资源迁移函数与稳定版实现不同。
- [SmartDNS](../../tests/fixtures/smartdns-download/README.md)更新别名循环处理、空闲唤醒、启动期间停止和退出日志。保留核心 47，固定上次构建时的 LuCI 版本，避免显示当前启动脚本尚不能应用的分组和列表选项。

[项目上游本期 6 个提交](https://github.com/ZqinKing/wrt_release/compare/8df5dc9...c9596d2)中，NetWiz、Passwall、usteer-plus 和针对另一份无线脚本的补丁没有对应入口。本仓库的应用过滤组件已有固定来源、默认关闭及兼容处理，保留这组配套。切换到含内核改造的 OpenAppFilter 需单独验证。

## 验收

[构建校验](../../wrt_core/ci/firmware_outputs.py)从设备配置读取目标。每个路由器目标都要有升级镜像，京东云 IPQ60xx 每份配置需覆盖四个目标。x64 需有 ext4 和 squashfs 两份 EFI 镜像。N1 仅上传 Packit 打包的单个镜像和校验清单，避免混入原始内核模块。所有 gzip 镜像都会检查到文件尾。

每份固件压缩包内有 `sha256sums.txt`。解压后可用 `sha256sum -c sha256sums.txt` 核对。构建和文件校验通过只能确认生成结果，实际刷机、无线和保留配置升级仍需对应硬件验证。
