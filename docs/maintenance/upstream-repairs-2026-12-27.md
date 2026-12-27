# 2026-12-27 固件更新与全量编译

本轮保留 18 份设备配置、现有插件选择和局域网设置。使用 [Build WRT](../../.github/workflows/build_wrt.yml) 构建时，选 `all` 和 `firmware` 会编译全部配置。固件保存在该次运行的 Artifacts，工作流没有发布步骤。

## 固件底座和软件源

| 配置 | 采用的变更 |
| --- | --- |
| 4 份 LiBwrt | [25.12-nss 对比](https://github.com/LiBwrt/openwrt-6.x/compare/0baf5db...9a3d1a9)包含内核 6.12.122、无线关联和 WDS 修正、dnsmasq 与 nat46 补丁更新，以及移除失效的内核下载镜像。 |
| 4 份 ImmortalWrt 主线 | [主线对比](https://github.com/immortalwrt/immortalwrt/compare/78eb1c4...b84931d)包含内核 6.18.68、启动阶段 DNS 服务调整、无线和构建工具修复。这个内核版本指源码，N1 最终镜像由 Packit 配套内核。 |
| 其余 10 份 | 两组 VIKINGYFY、W1701K 和 S20M 的固件提交保持不变。按[来源锁](../../wrt_core/feeds.lock.json)更新适用的管理界面、维护分支软件包和路由软件源。 |

[主线 packages 已移除旧 Rust 工具链](https://github.com/immortalwrt/packages/commit/3a9f8b5d422b2f1f9913b1f4411b22cb9fd12cb4)。旧平台的 QuickFile、SmartDNS 和 shadowsocks-rust 的构建配方仍需旧路径。保留原有两组主线 packages 锁，更新 [Bandix](https://github.com/timsaya/openwrt-bandix/commit/03fb19ca9794b664523977b0121573a813666913) 对新旧路径的兼容。升级主线 packages 前需同时迁移依赖并跑真实索引。

## 插件

- [Argon 3.2.3](https://github.com/jerrykuku/luci-theme-argon/compare/435760b...2480bac)包含稳定版之后的 apk 下载器修复，另有更新检查、界面缓存、长主机名和手机显示修复。按 [受管来源锁](../../wrt_core/managed/sources.lock.json)核对 257 个文件和许可。
- [SSR Plus 和 Xray](../fw876-upstream-backports.md)只在构建时移植订阅计划布局和 Go 源码暂存修复。
- [sing-box 1.14.10 配方](https://github.com/immortalwrt/packages/commit/2ae29a3b91592a597af54299b48e99dd47d888fd)采用实际 Makefile 的版本号和哈希。保留本项目编译选项。
- [small-package](https://github.com/kenzok8/small-package/tree/02f442c8167f8cb1ef994c2c7e3d1f3639362d10) 固定到已审查的提交，使这一批配置使用相同的外部包。AdGuard Home 1.0.3 核心和前端归档均已按配方校验。OpenClash 0.48.002 子目录的 Git 标识仍为 `d544bd03cdaae26d19836bd911875458ba9cae76`，保留[现有移植](../../wrt_core/compat/openclash-runtime/sources.json)。开发分支新的 oixCloud 检查、资源迁移函数与稳定版实现不同。
- [SmartDNS](../../tests/fixtures/smartdns-download/README.md)更新别名循环处理、空闲唤醒、启动期间停止和退出日志。保留核心 47，固定上次构建时的 LuCI 版本，避免显示当前启动脚本尚不能应用的分组和列表选项。

[项目上游本期 6 个提交](https://github.com/ZqinKing/wrt_release/compare/8df5dc9...c9596d2)中，NetWiz、Passwall、usteer-plus 和针对另一份无线脚本的补丁没有对应入口。本仓库的应用过滤组件已有固定来源、默认关闭及兼容处理，保留这组配套。切换到含内核改造的 OpenAppFilter 需单独验证。

## 全量编译发现的问题

- [首次检查](https://github.com/BlackHu-art/openwrt_release/actions/runs/52100082080)发现 SmartDNS 空闲唤醒补丁无法严格应用。按核心 47 重新生成 4 个补丁，全部 12 个补丁均通过 GNU patch 的零模糊匹配。Linux 检查会编译完整守护进程并核对版本。
- [AP8220](https://github.com/BlackHu-art/openwrt_release/actions/runs/52101365675/job/161104101849) 和 [红米 AX5](https://github.com/BlackHu-art/openwrt_release/actions/runs/52101365675/job/161104102229) 在环境安装脚本内部下载 padjffs2 时收到 HTTP 503。给子进程指定[临时 curl 配置](../../wrt_core/ci/bootstrap.curlrc)，最多重试 4 次，保留 HTTP 失败检查。回归测试的下载器单独处理临时故障，继续校验文件摘要。
- [x64 配置检查](https://github.com/BlackHu-art/openwrt_release/actions/runs/52101365675/job/161104102017)发现 QuickFile 被取消选择。新核心默认开启 Rust，旧软件源的编译规则却要求它关闭。对采用[新规则](https://github.com/immortalwrt/immortalwrt/commit/294c81dd9d5d8d43be5786efd70cd5f8e4a4cf1f)的核心，改用自带的 Rust 编译工具和运行库依赖。x64 和 N1 均选择此插件，详见 [QuickFile 适配说明](../plugin-compatibility.md#quickfile-外部源码检查)。

- [N1 补跑](https://github.com/BlackHu-art/openwrt_release/actions/runs/52103701054/job/161118989818)时，按架构取依赖缺少 `core_detect 1.0.0`。现在根据完整的 `Cargo.lock` 准备依赖，只在离线编译阶段指定目标架构。
- [x64 补跑](https://github.com/BlackHu-art/openwrt_release/actions/runs/52103610270/job/161115863760)中编译成功，普通 gzip 读取器将尾部签名误认成了第二段压缩数据。[上游构建顺序](https://github.com/immortalwrt/immortalwrt/blob/b84931d5b1951dbbf320bb0f5d0c0e8dfbba4948/target/linux/x86/image/Makefile#L141)是先压缩后附加签名。按 [fwtool 格式](https://github.com/openwrt/fwtool/blob/04cd252e4e9394ffacd51f56f1f124abc534f715/fwimage.h)分别校验 gzip 数据和可选的签名记录。保留上传原件，拒绝截断、未知尾部、长度或 CRC 不符的文件。此检查验证文件完整性，未验证签发者身份。

## 验收

[构建校验](../../wrt_core/ci/firmware_outputs.py)从设备配置读取目标。每个路由器目标都要有升级镜像，京东云 IPQ60xx 每份配置需覆盖四个目标。x64 需有 ext4 和 squashfs 两份 EFI 镜像。N1 仅上传 Packit 打包的单个镜像和校验清单，避免混入原始内核模块。所有 gzip 镜像都会检查到文件尾。

每份固件压缩包内有 `sha256sums.txt`。解压后可用 `sha256sum -c sha256sums.txt` 核对。构建和文件校验通过只能确认生成结果，实际刷机、无线和保留配置升级仍需对应硬件验证。
