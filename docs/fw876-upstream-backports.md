# fw876 必要修复移植记录

本页记录当前固定输入之上的生产修改，供其他电脑复现和继续维护。原始输入仍为
`fw876/helloworld@45893d778767f3bdb2fcb6e873cf8f9a667d94d4`（v198.2），
来源锁、维护区快照和插件选择不随本次补丁改变。

## 2026-12-27 补充修复

- [SSR Plus 订阅计划布局](https://github.com/fw876/helloworld/commit/ddb4fcc6b02d8436d07b627796721a4541828651)移除重复样式，修正 Argon 下的下拉框宽度、窄屏排列和深色模式。构建副本为 `198-r5`，支持从已核对的 r2、r3 和 r4 重新准备。
- [Xray 独立程序构建](https://github.com/fw876/helloworld/commit/4d3607141e80b3f49714e7776ea29180664bf8df)停止把 Go 源码复制回开发目录，避免增量构建复用过期链接。构建配方派生为 `26.10.21-r5`，保留当前核心和十份补丁。

## 2026-12-19 补充修复

核对到 [fw876/helloworld 的 32847d94](https://github.com/fw876/helloworld/commit/32847d941487b482b1a540d1a57a51e9b2ac94e4)。
在 [SSR 构建副本补丁](../wrt_core/patches/ssrplus-v198-fw4-luci.patch) 中回移以下适用改动，派生版本为 `198-r4`。
兼容脚本对完整、已审核的 r2、r3 构建目录支持原地准备；不涉及路由器上的软件包升级。

| 上游提交 | 本项目处理 |
| --- | --- |
| [260ff84a](https://github.com/fw876/helloworld/commit/260ff84a431f3b6eb917eb2f44717e2e83208544) | 补齐 Xray、GeoData 等可选组件的条件依赖与构建配置追踪，保留 flock、dns2socks 及现有核心选择。 |
| [e2cfe66d](https://github.com/fw876/helloworld/commit/e2cfe66d6914b986ecd1c4f86327a68f2af39c7c) | 组件更新页按 SimpleForm 加载，保留主程序在线更新限制。 |
| [4b5fbf08](https://github.com/fw876/helloworld/commit/4b5fbf087ae9ec2b7aeaefe530f89eba59bfe856) | 连通检测只接受页面提供的两个目标，Google 检测要求 HTTPS 返回 204，避免重定向页面被误判为成功。 |
| [ed07002a](https://github.com/fw876/helloworld/commit/ed07002aba0e9ddbc7f89a32425fc55576351cf7) | 启动、停止、重置在取得文件锁后才修改服务状态。锁文件保留，释放时显式解锁；启动失败先清理再解锁。按当前构建要求回移 fw4 路径，刷新国内 IPv4 地址时一次更新已存在的两个 nft 集合。空列表保留原集合，IPv6 仍按原调用约定单独更新。 |

保留 Xray `26.10.21-r4`。本仓库没有 LoongArch64 目标，未引入对应的 UPX 例外；
没有切换新版 Xray 的配置格式、未选的 iptables 后端或其他可选核心。

[主机回归](../tests/test_ssrplus_v198.py) 检查条件依赖、排他锁、地址列表和构建副本升级，
[LuCI 测试](../tests/test_ssrplus_v198_updates.py) 在隔离环境中模拟外部请求。
[Linux 入口](../tests/test_ssrplus_v198_linux.sh) 在独立网络命名空间中用 BusyBox 和 nft 检查实际集合替换。
各项结果还需结合当次 Linux CI、固件编译和实机记录判断。

## 2026-11-21 补充修复

当时构建副本派生为 SSR `198-r3` 和 Xray `26.10.21-r4`。SSR 修正父包未选时的
运行依赖选择，并补齐通用 `coreutils/timeout`；Xray 仅在 Naive 开启时允许 Cronet
静态库链接参数，保留下述 UPX 复用修复。SSR 准备发生文件写入错误时会恢复原内容与权限，
首次准备和上一版升级均可重试。具体来源与验证结果见
[本轮上游修复记录](maintenance/upstream-repairs-2026-11-21.md)。

下述 10 月记录中的派生 `r3` 是当时版本；原始来源和认证测试核心仍是 `r2`。

## 2026-10-25 采用的修复

| 修复 | 上游依据 | 本项目处理 |
| --- | --- | --- |
| Xray mKCP 伪装层顺序 | [31b180d](https://github.com/fw876/helloworld/commit/31b180df838e456bb36036bb8791f569af0fd661) | 合并至现有 [SSR Xray transport 补丁](../wrt_core/patches/ssrplus-v198-xray-transports.patch)，先生成 security/seed 条目，再生成伪装 header 条目 |
| Xray 打包复用 UPX 产物 | [20756ea](https://github.com/fw876/helloworld/commit/20756eaad8aa61ce7168dad90b56db2d7c81063c) 的 Xray 部分 | 在构建副本移植 `Build/Install` 压缩与 `Package/install` 复制；生产配方派生为 `26.10.21-r3`，保留十份核心补丁及 Go 门槛 |

KCP 新格式转换在本地已有，因此没有重复引入上游整个 `652714b`。
当前固定 Xray 为 26.10.21；自定义 `finalmask` 仍按原行为覆盖自动生成结果。
只使用 `none` 伪装时只有一个 security 条目；非空伪装与空 seed 的组合仍有两层，
同样需要正确顺序。

Xray 的原始配方和认证测试产物仍是 `26.10.21-r2`，由
[原始来源记录](../wrt_core/compat/proxy-cores/xray-26.10.21.json) 定义。
派生 r3 只改变打包压缩阶段，未更换核心源码、私有协议补丁或下载归档。
测试用 r2 核心可以验证未改变的协议配置行为，不能据此声称已经交叉编译或验收了 r3 固件。

## 本次未移植

- `69840fb`：Mihomo 内置 DNS 的进程识别修复。京东云当前选择 Xray，未选 SSR Mihomo；
  该修复按配置偏好识别后端，后续引入时还需覆盖实际核心回退路径。
- `652714b` 中的 Hysteria2 realm UPnP：属于新增功能，且审查的
  [上游代码](https://github.com/fw876/helloworld/blob/31b180df838e456bb36036bb8791f569af0fd661/luci-app-ssr-plus/root/usr/share/shadowsocksr/gen_config.lua#L791)
  引用了未定义的 `node`，不能原样整体同步。
- Mihomo AN7581 EIP93 加速与格式整理：不属于京东云 IPQ60xx 当前所需的修复。

这些取舍针对上述固定提交，不代表未来上游仍存在同样问题；再次同步时应重新比较提交。

## 验证入口与边界

- [Xray 配方回归](../tests/test_xray_core_compat.py)：完整原始/派生输入检查、十份补丁、Go 门槛、重复准备及实际 GNU Make 打包行为。
- [SSR transport 回归](../tests/test_ssrplus_core_transports.py)：当前 v198.2 KCP 生成顺序、自定义配置和真实核心本地互通；其他历史用例仍有独立说明。
- [完整回归](../tests/run_all.sh)；Windows 使用 [专用入口](windows-testing.md)，Linux 原生检查由 [CI 工作流](../.github/workflows/test_ssrplus.yml) 定义。
- 文档路径校验：`python tests/check_doc_links.py`。它检查维护文档的本地文件链接，不请求远端 URL，也不校验标题锚点。

真实 KCP 互通使用本机回环地址上的测试客户端、服务端和回显端点，不连接实际代理节点。
该结果不能代替京东云固件交叉编译、真实网络条件或路由器验收。
本次不改变 ChinaDNS-NG 的国内/可信双路查询策略；国内 DNS 延迟仍需独立检查运行参数和实际响应。

完整测试结果在实施计划的执行记录中保存：
[2026-10-25 实施计划](superpowers/plans/2026-10-25-upstream-fixes-and-maintenance.md)。
