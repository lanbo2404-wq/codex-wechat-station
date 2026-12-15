# 源码检查 / Source review

## v1.1.1：助手与模型认证分开 / Separate bridge and model authentication

默认保留已有 AI 后端，安装、启动和诊断不再强制初始化随包 Codex 或要求重新登录。删除助手中直接读取模型 API key、调用 DeepSeek 识图的未用分支。原图、提示词转交和自动回复保留。随包 Codex 仅在明确选择 bundled 时启用。其他 bot 仍需兼容当前 SSE 适配协议。

Existing-backend mode is now the default. The installer, launcher and diagnostics do not require bundled Codex initialization or sign-in. Unused direct model-provider calls were removed; original-image forwarding, prompts and automatic replies remain. Eight bridge/backend checks passed; target-machine WeChat delivery remains unverified.

## v1.1.0 完整运行包更新 / Full runtime update

本节取代下方早期检查中关于“缺少后端”的结论。新增 `local_backend.py`，使用官方 Codex CLI 的 JSONL 输出和最终回答文件实现本机 SSE 接口，使用独立账号目录、随机令牌、附件路径限制、只读沙箱和明确的错误收尾。历史上下文由适配器保存，CLI 原生任务不恢复。

This revision includes a local backend adapter using official Codex CLI JSONL output and a final-answer file. It adds an isolated account directory, random token, attachment-path validation, read-only sandbox and explicit failures. Conversation context belongs to the adapter, not a resumed native CLI task.

完整运行包附带 Python 3.12.10、官方 Tcl/Tk 文件、Codex CLI 0.177.4 和安装好的依赖。已验证全部依赖导入、pip 依赖一致性、安装入口、本机 HTTP 页面、未授权请求拒绝，以及 5 项后端测试。Tcl/Tk 通过读取官方 MSI 档案并解压 CAB 获得，没有运行 Windows Installer。修复了特定 Qt 微信窗口识别，并为本目录提供停止入口。

The full package includes Python 3.12.10, official Tcl/Tk files, Codex CLI 0.177.4 and installed dependencies. Dependency imports, pip consistency, installer entry point, local HTTP services, unauthorized-request rejection and five backend tests were checked. Tcl/Tk was extracted from the official MSI as archive data, without running Windows Installer. A specific Qt-window compatibility match and an installation-scoped stop command were added.

Codex 隔离账号检查结果为未登录，符合新包预期。没有使用、复制或分发发布者的登录凭据。完整包仍需用户自己的 Codex 登录、联网和已登录的微信，wxauto4 上游许可或激活要求仍适用。未完成全新账号的模型回答与微信端到端测试，不能据此宣称全面兼容或保证无风控风险。

The isolated Codex account is not logged in, as expected for a clean package. No publisher credentials were copied or used. Users must sign in to Codex and WeChat themselves, and wxauto4 terms and activation requirements still apply. Fresh-account model replies and real WeChat end-to-end operation remain unverified.

## 早期源码检查 / Earlier source review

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
