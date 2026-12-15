# 源码检查 / Source review

检查基准为提交 `9e6fc7d`。本次为源码与脚本检查，不代表完整安全审计或所有微信版本的兼容性认证。

Reviewed baseline commit `9e6fc7d`. This is a source and script review, not a full security audit or certification across WeChat versions.

| 项目 / Finding | 结果 / Outcome |
| --- | --- |
| README 编码损坏 / Corrupted README encoding | 重写 UTF-8 中文说明并增加英文说明 / Rewritten Chinese UTF-8 documentation and added English documentation |
| install.ps1 引号未闭合 / Unterminated installer string | 修复脚本，增加 Python 启动器与原生命令退出码检查 / Repaired, with launcher and native exit-code checks |
| 管理页面无鉴权却监听所有接口 / Unauthenticated management page on all interfaces | 默认改为 127.0.0.1，显式环境变量可覆盖 / Default changed to loopback, with an explicit environment override |
| 未说明后端缺失 / Missing backend distribution | 两种语言明确说明 3001 必须独立部署及其 SSE 协议 / Both languages document the separate backend and SSE contract |
| 运行数据泄露风险 / Runtime-data publication risk | 扩充忽略规则，涵盖视觉配置、令牌和备份 / Expanded exclusions for vision configuration, tokens and backups |
| Python 源码语法 / Python syntax | 三个源码文件通过编译检查 / All three Python source files compile |
| PowerShell 语法 / PowerShell syntax | 两个脚本通过解析 / Both scripts parse |

## 尚未解决 / Remaining work

- 3001 后端源码与可复现安装方案尚未在此仓库提供。用户必须自备兼容后端。 / Backend source and reproducible installation are still absent from this repository.
- 微信 Qt 顶层窗口兼容修复未合入此公开源码。版本兼容性需要另行验证。 / Compatibility for certain Qt top-level windows is not yet included.
- 采集等待模型回答的串行流程会延迟新消息处理。 / Serial collection and generation can delay incoming messages.
- 根目录 `.gitignore` 无法覆盖所有人为命名的密钥，也不能从 Git 历史删除泄露数据。当前追踪文件列表没有数据库、附件、运行日志或令牌文件，检查未发现原机器的绝对私人目录；这不构成“历史中绝无秘密”的证明。 / The tracked-file list contains no runtime databases, attachments, logs or token files, and the source scan found no original-machine private absolute paths. This does not establish that all Git history is free of secrets.
- 管理 API 仍没有登录鉴权，仅靠本机绑定限制网络访问。同机其他程序仍可访问。 / Management APIs still have no login authentication. Loopback restricts network reachability, not access by local processes.
- 未在干净的 Windows/Python 3.12 环境运行完整安装，未执行真实微信收发或原生引用测试。 / Clean installation and real WeChat send/receive testing remain unverified.

本次文档和脚本更改不包含聊天数据、账户令牌或机器登录凭据。后续若提供下载 ZIP，应从干净源码重新打包，并明确对应提交。仓库更新不会自动替换旧 ZIP 或已安装副本。

These documentation and script changes include no chat data, account tokens or machine credentials. Build any future ZIP from clean source and identify its commit. Updating the repository does not update old ZIP archives or installed copies.
