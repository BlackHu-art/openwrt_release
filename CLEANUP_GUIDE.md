# 固件历史清理

[Cleanup Firmware History](https://github.com/BlackHu-art/openwrt_release/actions/workflows/cleanup_history.yml) 独立于编译和发布任务。仅本仓库 `master` 上手动发起的固件工作流成功后自动运行。失败、取消、其他分支和回归测试均不会触发删除。全量发布等所有机型完成后再清理一次。

| 触发来源 | 自动执行内容 |
| --- | --- |
| Build WRT | 清理已完成的编译和发布运行 |
| Release WRT、Release Wrt - All Models | 清理旧版、附件及标签，随后清理已完成的编译和发布运行 |

## 保留范围

- 每个编译配置按正式发布时间保留最近 **2** 份，ImmortalWrt 和 LiBwrt 分开计算。只识别当前配置、两种完整固件标签格式和 GitHub Actions 发布的正式版本。早期版本的 Release、附件及标签会永久删除，旧链接随后失效。没有关联 Release 的固件标签须早于同配置保留的两个构建日期才会清理。
- 手工发布、草稿、预发布、不可变版本、注释标签、无法识别的标签和上传不完整的版本均保留。标签只删除，不移动、不复用。
- 三个固件入口跨分支合计按创建时间保留最近 **10** 条已完成的手动运行，额外保护本次触发的任务和保留版新标签引用的运行。删除运行会一并清除其日志和 Actions 产物。运行中、排队中、回归测试及清理任务不参与计数。
- 清理不操作 Actions 缓存、开发机上的文件或本地标签。GitHub 的日志和产物到期规则仍然有效。

## 手动预览和执行

在工作流页面点 **Run workflow**，选择 `master`。默认 `preview` 仅读取元数据。在 **Apply firmware retention policy** 步骤中查看标签、提交、附件数、运行编号和 `Tag plan SHA256`。

| mode | 操作 |
| --- | --- |
| `preview` | 预览标签和运行清单 |
| `tags` | 删除达到清理条件的旧 Release、附件及标签，保留编译记录 |
| `runs` | 仅清理编译和发布运行，保留所有 Release 与标签 |
| `all` | 先执行 `tags`，再清理运行 |

执行 `tags` 或 `all` 时可以把预览的摘要填入 `expected_plan`。它只约束标签和关联发布清单，清单变化时会在删除前停止。各次清理串行执行。脚本会在删除前复查版本、附件、标签指向及运行状态。若遇冲突或请求失败，先检查实际保留内容，再重新预览剩余候选。已删除的内容不会回滚。

参见[工作流](.github/workflows/cleanup_history.yml)、[清理脚本](wrt_core/ci/cleanup_history.py)和[正式发布规则](docs/maintenance/releases.md)。
