# 插件源码维护区

这里保存插件原始参考快照（Passwall1、Passwall2 均已按用户要求删除）与 SSR 的历史评估输入。
本目录不作为固件软件包的安装来源；SmartDNS 兼容脚本会读取这里的原始配方，核对构建副本的完整基线。SSR `v198.2` 已成为生产来源：其中实际选择的 15 个配方
以原始字节镜像到独立的 [受管目录](../../wrt_core/managed/README.md)，完整维护快照仍保留不变。
`190-r11`、`190-r12` 都是历史派生副本，不是当前生产修复版。

当前实际接入固件准备流程的 **30 个顶层受管源码单元**由
[生产来源锁](../../wrt_core/managed/sources.lock.json) 和 loader 管理。
本维护区的锁记录参考快照身份，并注明 SSR 哪些配方已镜像到生产；仅修改维护快照
不会自动更新受管副本，也不能把第一批参考版本表当作当前固件版本表。SmartDNS 包装来源现已固定到下表已有审核提交；其快照、pin 与兼容基线需要一起审核更新。
当前迁移范围与验证边界见 [fw876 集成说明](../../docs/fw876-core-migration.md)。

第一批获取日期为 2026-10-22（Asia/Shanghai），AdGuard Home LuCI 快照于 2026-12-12 更新。项目基线为`6d76ce124426086bbc5f90a9fcb9fcc0ba3b0a41`。完整来源、提交、Git tree、版本原始字段和内容清单入口见 [sources.lock.json](sources.lock.json)。

## 第一批来源与版本

| 对象及本地目录 | 快照来源（采集时的构建来源） | 本次解析分支 | 上游提交 | 软件包版本字段 |
| --- | --- | --- | --- | --- |
| [SmartDNS 软件包](smartdns/package) | [ZqinKing/openwrt-smartdns](https://github.com/ZqinKing/openwrt-smartdns) | 默认分支 `master` | `cdf0de1d3e64` | `1.2025.47-1` |
| [SmartDNS LuCI](smartdns/luci-app-smartdns) | [pymumu/luci-app-smartdns](https://github.com/pymumu/luci-app-smartdns) | 默认分支 `master` | `581e5e816d92` | `1.2026.48.2-2` |
| [OpenClash](openclash/luci-app-openclash) | [kenzok8/small-package](https://github.com/kenzok8/small-package)，仅 `luci-app-openclash/` | 默认分支 `main` | `3d5609257639` | `0.48.002`，未显式声明 release |
| [AdGuard Home LuCI](adguardhome/luci-app-adguardhome) | [ZqinKing/luci-app-adguardhome](https://github.com/ZqinKing/luci-app-adguardhome) | 固定 `main` 提交 | `e36758719e64` | `1.0-9` |

移除 Passwall2 后，五份原始快照清单合计 1262 个文件、38,441,741 字节（含 SSR v198.2 完整快照，不含历史派生副本、本目录说明和补充许可证）。文件数与字节数已按各快照清单核对；具体文件集合和原始 mode 以清单为准。OpenClash 包内跟踪的数据和资源文件也保留原样，没有额外下载代理核心。

## SSR Plus+ 固定来源与历史评估

[SSR Plus+ 维护目录](ssrplus/README.md) 保存 `fw876/helloworld@v198.2` 完整仓库快照
（962 文件）以及 `190-r11`、`190-r12` 历史还原副本。锁文件中的 `ssrplus-v198.2`
现已注明 15 个生产镜像配方，构建读取的是 `wrt_core/managed/`，不读取维护目录。
[旧迁移评估](../../docs/ssrplus-v198.2-migration-assessment.md) 的比较事实保留；
其中旧启动/DNS 补丁迁移建议已被本次明确要求替代，当前方案以
[fw876 集成说明](../../docs/fw876-core-migration.md) 为准。

这里的版本是 Makefile 中的软件包字段，不等于路由器上实际运行的核心版本。SmartDNS 软件包仍由 recipe 指向 `pymumu/smartdns@136c0c2690138d6dedd8b520281aafe49112643f`；本目录没有另行导入其 C 核心仓库。AdGuard Home 保存的是 LuCI 插件，未导入 Go 核心。OpenClash 同样不包含所有代理核心的源码。

## 文件记录与存储方式

- `sources.lock.json` 记录来源 URL、采集时的引用策略、实际分支、完整 commit/tree、原始子目录、本地目录、提交时间、版本表达式及清单哈希。`HEAD` 表示采集时解析上游默认分支，不保证当前构建仍跟随该分支；SmartDNS 软件包和 AdGuard Home LuCI 的生产入口固定到各自的审核提交。
- `manifests/<id>.json` 为每个原始文件记录相对路径、Git blob、Git mode、字节数和 SHA-256。清单与源码一同更新，单独改写清单不能作为修复通过的证据。
- `licenses/<id>/` 保存从源仓库根额外带入的许可证，并在锁文件中注明原路径和 blob。它们不混入原始包子树。
- 源码按 Git blob 直接导出，保留原始字节；未使用可能应用 `export-ignore` / `export-subst` 的默认 archive 结果。目录内没有嵌套 `.git`、子模块或 LFS 指针。
- 当前 Windows 无法创建符号链接，参考快照的 `120000` 文件以 Git 链接目标文本保存；各清单记录 `symlink_target` 和 `storage: git-link-text`。它们不是正常的翻译文件，也不是已经创建的目录链接。SSR 追加快照的链接与权限数量单独记录在其维护说明中。
- 参考快照的原始 `100755` 文件的可执行属性保存在清单中。维护快照的普通检出不保证恢复 POSIX 执行位。需要运行或移植源码时，优先按锁定提交重新 Git checkout；若从本目录复制，则应按清单恢复执行位和相对符号链接后再使用。
- 本目录 `.gitattributes` 禁止源码换行、编码及内容过滤转换；`.gitignore` 放行被父仓库 `test.sh` 规则忽略的两份原始脚本，以及 SSR 快照中的测试目录。SSR 上游自带忽略规则的额外提交要求见其维护说明。

## 与现有补丁和测试的关系

| 维护对象 | 当前生效逻辑 | 已有测试基线 |
| --- | --- | --- |
| SmartDNS | [update_smartdns](../../wrt_core/modules/package_source_updates.sh) 从原仓库获取并核对固定提交 `cdf0de1d3e64984ea2c56ec873f233495ddb1de0`，再执行 WebUI 提交字段/按需下载适配、[优化补丁](../../wrt_core/patches/100-smartdns-optimize.patch) 和 CC 修正；核心仍为 `1.2025.47-r1`，LuCI 来源不变 | [SmartDNS 下载 fixture](../../tests/fixtures/smartdns-download/README.md) 与真实 Make/下载回归；本快照本身不是已完成的兼容验证，执行边界见 [下载兼容说明](../../docs/source-download-compat.md) |
| OpenClash | [fix_openclash_compat](../../wrt_core/modules/plugin_compat.sh) 应用六份补丁：原有 WAN 子网、checksum，以及 Ruby AST、dashboard 状态、文件名/目录校验，以及 TUN 栈兼容保护 | [plugin-runtime](../../tests/fixtures/plugin-runtime/README.md) 的下载函数与 [0.48.002 完整文件](../../tests/fixtures/openclash/0.48.002/README.md)；真实 Ruby、JavaScript、Lua 入口回归 |
| AdGuard Home | [update_adguardhome](../../wrt_core/modules/service_fixes.sh) 获取固定提交后调用 `fix_adguardhome_compat`，按[文件基线](../../wrt_core/compat/adguardhome/source-files.tsv) 校验后应用稳定更新及 LuCI 兼容补丁 | 当前参考快照及 [plugin-runtime](../../tests/fixtures/plugin-runtime/README.md) 中的旧版下载链接；固定来源、重复执行和源码漂移回归 |

SSR 190 系列旧补丁与运行辅助代码仅保留在 `tests/fixtures/ssrplus-legacy/`，用于历史回归；当前 v198 测试独立执行。SSR 与 HomeProxy 的实际构建输入均固定在 `wrt_core/managed/`。原始维护快照与已应用补丁的构建源码可能存在预期差异。源码获取成功和校验一致只说明快照完整，不代表新上游已通过固件构建或路由器运行验收。

当前补丁行为与验证边界见 [插件兼容性说明](../../docs/plugin-compatibility.md)。Xray 完整 fw 配方、定制补丁和测试产物身份单独记录在 [共享核心版本记录](../../wrt_core/compat/proxy-cores/xray-26.10.21.json)，不改写本维护区的原始源码。

OpenClash 的 Ruby AST、dashboard 和文件名修复分别适配上游 `ac3c7bf`、`4983173`、`75d34d0`；AdGuard Home 无更新时跳过 UPX 的行为已由当前上游更新器提供。OpenClash WAN #5359 / `a4b7073` 暂缓，因自定义 WAN 与默认链共存时可能选错区域，且 fw3 仅枚举 IPv4 区域。维护快照和现有 WAN 子网补丁不代表已修复该问题；来源链接和具体行为见上述兼容性说明。

## 后续更新流程

1. 从锁文件选定一个来源，按 `repository` 和 `requested_ref` 在独立临时目录获取新提交。默认分支必须重新解析，显式 `main` 继续使用 `main`；固定 tag（如 SSR `v198.2`）必须解析并核对对应完整提交，不混入滚动分支内容。不运行下载源码中的脚本。
2. 记录新旧完整 commit、实际分支和目标子树 tree，检查版本字段、许可证、依赖及目录变化。先做差异审查，再决定是否替换本地快照。
3. 按 `upstream_path` 导出完整目标子树的原始 Git blobs，不能只复制改过的文件，否则上游已删除文件会残留。根许可证单独保留，已有本地补丁不混入原始文件。
4. 对所有文件重新记录 mode、blob、大小和 SHA-256，再更新对应 manifest 及其锁文件摘要；同时更新本页版本表。新出现的 Git 链接、子模块或 LFS 指针需要明确处理，不能当作普通内容跳过。
5. 比较导入目录与 Git 文件清单，检查是否被忽略规则漏掉，并验证进入 Git 后仍保持原始字节。新上游如增加 `.gitattributes`，需要重新检查它是否覆盖本维护区的保护规则。
6. 后续若要修复插件，单独更新 `wrt_core/patches/`、相应模块及必要 fixture/回归；维护快照更新本身不改变软件包选择。SmartDNS 升级还须联动审核生产 pin、完整原始配方基线、核心/WebUI 归档身份及已有补丁，不能只刷新快照或绕过校验。

例如，下面的命令可在新临时目录中重新获取当前 OpenClash 基线（只获取源码，不执行源码；其他来源使用锁文件对应值）：

```powershell
$sourceReviewPath = Join-Path ([System.IO.Path]::GetTempPath()) ('openclash-review-' + [guid]::NewGuid())
git clone --filter=blob:none --no-checkout --branch main https://github.com/kenzok8/small-package.git $sourceReviewPath
git -C $sourceReviewPath config core.autocrlf false
git -C $sourceReviewPath sparse-checkout set luci-app-openclash
git -C $sourceReviewPath checkout --detach 3d5609257639ed76aaacdeffe242343d51265fea
```

这是审查工作树，不应直接替换 `<BUILD_DIR>` 中已有源码；构建准备阶段可能清理该目录。

## 许可证与来源说明

原文件中的版权和许可声明保持不变；这些第三方源码不能统一解释为适用主项目根目录的 LICENSE。

- SmartDNS 两个包装仓库：当前没有独立 LICENSE/COPYING 文件，Makefile 声明 `GPL-3.0-or-later`；后端 recipe 中的 `PKG_LICENSE_FILES:=LICENSE` 指向后续下载的核心源码文件，并不表示本包装仓库已包含它。
- AdGuard Home LuCI：当前仓库没有独立许可证文件，Makefile 文件头声明 Apache-2.0。现有 [COPYING.AdGuardHome](../../tests/fixtures/plugin-runtime/COPYING.AdGuardHome) 随固定测试文件保留。
- OpenClash：本次选取的聚合源包目录没有独立许可证文件；`licenses/openclash/LICENSE` 是 **small-package 聚合仓库的 Apache-2.0 文件**，不能据此给 OpenClash 重新许可。现有测试基线记录 OpenClash 的 MIT 来源，见 [fixture 说明](../../tests/fixtures/plugin-runtime/README.md) 和 [COPYING.OpenClash](../../tests/fixtures/plugin-runtime/COPYING.OpenClash)。

整个项目的目录职责见 [项目文件布局](../../docs/project-layout.md)。
