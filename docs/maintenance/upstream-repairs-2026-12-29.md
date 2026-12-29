# 2026-12-29 上游修复与正式发布流程

## 版本选择

本轮沿用[前次整理的底座和插件组合](upstream-repairs-2026-12-27.md)。主项目 [ZqinKing/wrt_release](https://github.com/ZqinKing/wrt_release/tree/c9596d2cdda5fa3f7d979886faee9c4697354cb4)与所用固件分支没有新的适用提交。保留 6 个底座锁定项、18 份编译配置和旧平台需要的 Rust 配套版本。具体提交见[来源锁](../../wrt_core/feeds.lock.json)。

| 组件 | 本次采用的改动 |
| --- | --- |
| LiBwrt 软件源 | [25.12 video](https://github.com/openwrt/video/compare/094bf58d...7a151c41) 修复 glslang、assimp 在部分编译器上的内联及链接错误。当前配置没有直接选择这两个包。 |
| sing-box | [稳定版 1.14.12](https://github.com/SagerNet/sing-box/releases/tag/v1.14.12)修复 URLTest 定时检测、域名匹配和 QUIC 传输问题。核对源码归档和标签提交，保留项目原有编译选项。 |
| 域名数据 | [small-package](https://github.com/kenzok8/small-package/tree/ceb943b263e5e5253ba4ca764ed793571faeb96e) 的 27 个候选导入目录中，只有 v2ray-geodata 变化。GeoSite 更新到 20261228130419，已按配方核验摘要。 |
| SmartDNS 47 | [下载代理隔离](https://github.com/smartdns/smartdns/commit/29493df3c62b15b88cee39a4da8716ea59fa2be7)防止后一个下载继承上一个地址的代理。[测速修复](https://github.com/smartdns/smartdns/commit/b1a42a01ebacbc0538d86e751fb9521ba5347511)按地址保留实际测得的最低时延。 |
| SmartDNS 管理页面 | 保留 b98e238，仅回移[使用 BusyBox 查询服务状态](https://github.com/smartdns/luci-app-smartdns/commit/fa9ea5296baa0e60febd184c821702f39cc06a00)的单行修复。锁定版已有 tcp-syn 校验，新面板的分组改动与当前启动脚本不配套。 |
| OpenClash | 保留稳定版 0.48.002，回移[首页站点检查修复 #5458](https://github.com/vernesong/OpenClash/commit/f393cedafad47249c919e30c2d229cfc8438bf58)。重复站点只排队一次，最多同时检查两个，超时后回收进程。 |

## 构建和发布

- 移除首次启动时强制改用 24.10 软件源和注释软件包签名检查的逻辑，同时移除 x64 的二次架构替换。各底座保留原配。若保留旧系统配置升级，设备上已有的设置仍需单独核对。
- [固定额外源码](../feed-source-lock.md)到本次核对的提交，避免编译期间分支变动造成版本差异。保留 Go 1.27.5、QuickFile 2.0.9 和原有插件选择。MosDNS 管理页面默认关闭，未额外引入 geo2txt。
- GeoIP 保持 202612050636。已核验完整包和 CN 精简包的 SHA-256。构建时按锁定的版本和摘要选用精简包，遇到未核对的配方就停止，避免在线查询失败导致不同机型装入不同数据。
- [正式发布](releases.md)与试编译共用镜像完整性检查。每份发布使用新标签和当前构建的校验清单。N1 只上传最终镜像与清单，不上传原始 ARM 内核的模块包或根文件系统。
- 发布不清理历史记录。构建工作机没有仓库写权限，发布工作机按产物编号取回文件，核验通过后才将本次草稿公开。完整发布还需核对实际公开版本和全部附件。

上次验证的 18 份产物来自多个项目提交，只作为回归参考。本轮必须从同一个最终项目提交重新构建。本文记录代码与验证要求，不代表已经发布或通过实机测试。
