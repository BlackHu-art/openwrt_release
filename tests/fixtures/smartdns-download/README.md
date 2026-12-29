# SmartDNS 下载边界

`3fd1e27a/download.mk` 是旧 IPQ60xx 固件下载框架的原始文件，没有修改：

- 仓库：`https://github.com/VIKINGYFY/immortalwrt`
- 提交：`3fd1e27a511851b41cf082b067b60099e8e026c4`
- 原路径：`include/download.mk`
- SHA-256：`d3ab6d3764a1e521998418588cfc76e0108fc8064f11dcd18e1b080ca1191d57`

`tests/test_smartdns_download.py` 默认用 GNU Make 展开这份真实下载规则，
验证原始 SmartDNS recipe 丢失提交参数的原因，并检查 WebUI 的 unset/n/y/m
选择行为。只替代 `rules.mk` 的构建变量、`package.mk` 的编译边界和 Rust
include；默认 SmartDNS 主程序下载仍由原始 `Download/default` 注册。

`REQUIRE_SMARTDNS_DOWNLOAD=1 python tests/test_smartdns_download.py` 必须在
Linux 上执行，并且需要 Bash、GNU Make、Git、Perl、curl、flock、GNU tar 和
gzip。这个门禁会下载并验证与既有 simple-obfs 回归相同的固定框架文件，
清空临时镜像清单，然后分别在 WebUI 选择为 y/m 时执行真实 WebUI 归档目标。
它不会构建 Rust/Node/WebUI；新增核心检查会实际获取主程序固定归档。缺少平台或工具时
必需门禁直接失败；未启用时网络测试明确跳过。

预期 WebUI 内容直接读取 `pymumu/smartdns-webui.git` 的固定 Git 对象：

- 提交：`3261c18b1b93d841e86d9e727557109ae71d71cd`
- tree：`190f76f34cfda865389b27e8f69887aa6a64edc3`
- 提交时间戳：`1766583635`
- 文件：109 个普通文件，无子模块、符号链接或可执行文件
- `.gitattributes`：`* text=lf`，没有 `export-ignore` 或 `export-subst`
- 最终 tar：151 个条目（109 文件 + 42 目录）
- tar SHA-256：`a203faeeb55271853270e0e84907d29d4e32043cf1bc86f4e45a4e78ff92816f`
- gzip SHA-256：`4401734712dd034eb1088ce440d1bc64d053dfcd6f63f66c08cd48ab68593042`

独立审计使用 Git blob 对象的内容、权限和固定时间戳重建 GNU tar/gzip，
与真实下载产物逐字节比较；错误哈希另行执行一次全新下载，要求实际下载器拒绝。

## 核心 canonical 归档及双框架门禁

`000a4e74/download.mk` 是 LiBwrt 的另一份原始下载规则，没有修改：

- 仓库：`https://github.com/LiBwrt/openwrt-6.x`
- 提交：`000a4e74b17edfdc296f9eaa674344fc0adaaf95`
- 原路径：`include/download.mk`
- SHA-256：`d06a7ba7746d65121bd6d374dcad1e4fca359b675f23fe5b89522849fe99077f`

本轮回归使用 LiBwrt `9a3d1a960d4bf751933c377cf7f2197e4f060a30`。下载脚本未变，镜像清单移除失效的内核镜像，已经重新核对该文件校验值。
测试中 `MODERN_FILES` 同时固定此底座的 `scripts/download.pl`、`dl_github_archive.py` 和
`projectsmirrors.json` 的完整 SHA-256；真实网络门禁获取这些文件并校验后使用。

两套框架均先从 GitHub 原始文件地址下载。连续两次临时故障后，最后一次通过 GitHub Contents API 读取相同仓库、提交和文件路径。返回内容必须通过相同的 SHA-256 校验。404 或校验失败会直接中止。
下载程序仍是上游实现，仅在临时镜像清单中清空公共镜像，避免命中旧缓存遮蔽实际来源。

核心采用 [上游已合并的 codeload 获取方式](https://github.com/pymumu/openwrt-smartdns/commit/1db3543cfaa397cd1115b0479416f73062711a63)，
保留当前 `136c0c2690138d6dedd8b520281aafe49112643f` 源码，不采用上游版本升级。
归档 SHA-256 为 `fd7bfb126ba15764d89a3a57efbea67602105a7bf394f81b7b5dd81693ddc5cb`，
859558 字节；Git tree `4f7381b2b6778f5f6b96d7e2dbdf7167753d2b52`，时间戳 `1769178721`。
实际包内 445 个文件 / 546 个条目全部与独立读取的 Git blob 比对，包括可执行模式，
归档根目录为 `smartdns-136c0c2690138d6dedd8b520281aafe49112643f`。
GitHub tar 的 owner/group 为 0/root，普通文件 0664，可执行文件 / 目录 0775，
对应 `git archive` 默认 `tar.umask=0002`；全局 PAX comment 标识完整固定提交。

核心真实下载在上述两个框架下均执行，校验实际 `PKG_BUILD_DIR`、真实解包与优化补丁路径，
再用错误哈希要求实际下载器拒绝字节并删除临时下载。此核心检查与原 WebUI 真下载共用
`REQUIRE_SMARTDNS_DOWNLOAD=1`，Linux 必需门禁不能跳过，还需要 `patch` 和 `cc`。
默认离线检查展开两个框架的核心命令和构建路径，保留 WebUI unset/n/y/m 选择测试。

解包后，[C 测试](../smartdns-runtime/queries.c) 直接编译已校验归档中的 DNS 编解码文件，
并提取两个原始函数，用模拟的请求与插件状态验证行为。测试先在原版本复现问题，
再按编号应用 100 至 113 全部补丁，复查以下修复。测试没有启动完整服务或实机联网。

- [105 域名压缩](https://github.com/pymumu/smartdns/commit/deb4840d3cc7cfc87435b5607556d4a99c935ba8) 在哈希相同的情况下仍区分两个域名，重复的相同名称继续压缩。
- [106 局域网 mDNS 查询](https://github.com/pymumu/smartdns/commit/4b962d9a71b3b5af6e8a1c2b8dc4017cd5242040) 等并行查询都结束后再判断超时，避免提前返回空答案。
- [107 重复插件配置](https://github.com/pymumu/smartdns/commit/7cd21bb45404646bf807f97153e030501f328a6f) 保留第一次配置，文件不存在时仍报错。

Linux 检查还会编译应用全部补丁后的完整守护进程，检查版本命令。该测试需要 OpenSSL 开发头文件。

- [108 别名循环](https://github.com/smartdns/smartdns/commit/9d9d8db3daf801a841897bf14f0cea0c75a2a9a6)遇到多层循环时结束查询，避免缓存错误结果。
- [109 空闲唤醒](https://github.com/smartdns/smartdns/commit/e42a44a83cb96f46abbcaeed17d93aed353f3cf1)在新查询到达后恢复 100 毫秒检查间隔。
- [110 启动期间停止](https://github.com/smartdns/smartdns/commit/30f65fe5a5645b10d8fb75f4993e39a3b64dd0a7)保留提前收到的停止信号。
- [111 退出日志](https://github.com/smartdns/smartdns/commit/d23cc930c663b345ffa37ca5805e1c960715edfd)将日志写入移出信号处理函数。
- [112 下载代理](https://github.com/smartdns/smartdns/commit/29493df3c62b15b88cee39a4da8716ea59fa2be7)将每个文件的代理设置限制在本次下载中。[启动脚本测试](../../test_smartdns_init.py)检查下载成功和失败后，下一个文件都能按原设置直连。
- [113 最佳测速结果](https://github.com/smartdns/smartdns/commit/b1a42a01ebacbc0538d86e751fb9521ba5347511)分别适配核心 47 的 IPv4、IPv4 映射地址和 IPv6 分支。[测速测试](../smartdns-runtime/speed.c)执行原有探测回调，验证首次实测替换缓存估值，后到的慢速结果不能覆盖较快的实测值。

SmartDNS 界面继续固定在 [b98e238](https://github.com/smartdns/luci-app-smartdns/tree/b98e23898f0d8b4432ae6a0a79e26ecc9b3ed555)。仅回移 [fa9ea52 的状态查询修改](https://github.com/smartdns/luci-app-smartdns/commit/fa9ea5296baa0e60febd184c821702f39cc06a00)，显式用 BusyBox 的 nslookup 查询原有端口，避免其他版本输出不同导致误判。[适配测试](../../test_smartdns_compat.py)检查查询参数及原脚本变化时中止构建的行为。

原 `.tar.zst` 的 `d7e149…` 已由固定 Git blob + GNU tar 1.35 / zstd 1.5.7 独立重现，
原配方的 `5ef82e…` 生产环境无法从已过期日志恢复；没有把未证明的工具版本解释当成事实。
修复使用直接校验 canonical 字节的上游方案，避免本机重新压缩的字节差异，不放宽完整性检查。
