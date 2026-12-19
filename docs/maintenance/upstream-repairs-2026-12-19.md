# 2026-12-19 固件与插件更新

从 [ZqinKing/wrt_release](https://github.com/ZqinKing/wrt_release/compare/b3074c6...8df5dc9) 的 30 个提交中选取适用修复。
18 个机型配置沿用原有分支、插件选择、双主题、LAN 地址和京东云 Docker 排除设置。

## 构建与底座

- [构建路径和配置边界](https://github.com/ZqinKing/wrt_release/commit/03d3ae94a1ae5dc65acf6a17ca7e55257d6f36c4)及 [dnsmasq](https://github.com/ZqinKing/wrt_release/commit/e53c67566c640515aa8ec53caf0be257c58fec01)。
  从脚本位置解析仓库，每份配置之间补换行，只在当前构建目录替换默认包。ath11k 固件配方按已核对的 VIKINGYFY 提交下载，临时文件各自独立。
- [保留高通原生中断分配](https://github.com/ZqinKing/wrt_release/commit/959822742d58e6bd44f144e370184c771e6b7809)，停止删除上游启动脚本或统一指定 NSS 队列使用的 CPU。
  [存储挂载](https://github.com/ZqinKing/wrt_release/commit/9704e3d21e0099fc37cb9906d4d889175f2bc003)在 12 个已有 USB 存储配置中显式启用 block-mount，保留原有 automount 选择。
- [底座与软件包来源](../feed-source-lock.md)同步更新 4 个 LiBwrt、4 个 ImmortalWrt 主线配置、W1701K 和 S20M。
  LiBwrt 维持 25.12-nss，使用内核 6.12.121。W1701K 上游改写过历史，已核对设备定义、DTS、定制 LuCI 包与 Rust 接口。
  S20M 引入上游无线、以太网及硬件转发修复，配套 24.10 已包含 Rust 1.94.1，保留原有 fortify 修复和 Netcontrol 适配。
  旧 VIKINGYFY 的 8 个配置继续使用已验证的两份源码和旧工具链配套。未切换 PPE 分支或添加新设备。

## 插件

| 组件 | 此次变更 |
| --- | --- |
| SmartDNS | [三项修复与真实归档测试](../../tests/fixtures/smartdns-download/README.md)覆盖域名压缩、局域网查询完成时机、重复加载插件。保留 47 核心。 |
| OpenClash | 在 0.48.002 上按[来源清单](../../wrt_core/compat/openclash-runtime/sources.json)回移路由恢复、DNS 恢复顺序、定时任务默认值、覆写文本中的双美元符、面板有效性检查。 |
| SSR Plus | [198-r4](../fw876-upstream-backports.md)修复组件更新页、连通检测、依赖、启停锁和防火墙地址表刷新。 |
| sing-box | 从 [ImmortalWrt](https://github.com/immortalwrt/packages/commit/1b1c520da8b5249c6c902e42bf6685c21c5e4d55) 取 1.14.9 版本与校验值，核对实际归档。保留原有 Go 构建路径与功能选项，未引入测试版或额外的 libcronet 依赖。 |
| 应用过滤 OAF | [记录开关](https://github.com/kenzok8/small-package/commit/425d6a9299f17389f2939b269a39c8c9b332198e)同步控制 URL、活跃主机和应用记录，保留过滤规则。 |
| 主题 | [Argon 3.2.2](https://github.com/jerrykuku/luci-theme-argon/tree/435760b1b4ae223a56acb6814718271e82d12964)含窄屏 NSS 显示、表单及壁纸配置修复。[Aurora 1.4.4](https://github.com/eamonxg/luci-theme-aurora/commit/1e0488f3e521e965a18e6ee7735085f01dd07019)恢复页面初始化所需的脚本加载。 |

AdGuard Home 界面、HomeProxy 和 Aurora 配置插件的上游提交未变。Bandix 新提交仅调整上游发版脚本，NPU 更新仅涉及翻译。
Quickstart 0.18 的前后端替换及用户权限变化、OAF 7.0.3 的跨文件内核改造仍需专项验证，本次保留现有版本。

## 验证范围

按 [维护流程](maintenance-workflow.md) 验证锁定来源、配置预览、补丁和保留配置行为。
macOS 缺少 Linux 的进程信息和网络命名空间。完整回归以本次提交的 Linux 工作流为准。
固件及配套内核模块按各配置的 Release WRT 结果验收，不能据此推断实机网络和升级结果。
