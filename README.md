# 微信助手（Windows）

[English](README.en.md) · [下载运行包](../../releases)

助手负责采集微信文字、图片和办公文件，交给已有 AI 后端，再按设置发送回答。**助手不需要模型 API key，不替换原来的 AI，不要求为了升级重新登录 Codex。**

## 安装或升级

1. 下载完整 Windows x64 运行包，解压到可写目录。运行包带 Python 和依赖；GitHub Source code 是源码，源码安装需要 Python 3.12。
2. 升级前停止旧助手并备份。保留自己的 `config.json`、数据库、附件、`data` 和本机接口令牌；不要用示例配置覆盖。
3. 运行 `install.cmd`。安装器保留已有配置，不启动模型，不生成模型密钥，不要求登录 Codex。
4. 保持原来的 AI 后端运行，打开并登录微信，在同一 Windows 桌面运行 `start.cmd`。
5. 打开 `http://127.0.0.1:8793/settings`，用测试会话验证文字、图片、文件和回复，再开启正式监听。

## 连接已有 AI

默认 `backendMode` 为 `external`，只启动微信助手。在已有 `config.json` 中设置：

```json
{
  "backendMode": "external",
  "backendUrl": "http://127.0.0.1:3001/api/chat",
  "backendTokenPath": ""
}
```

上面是需要合并到现有配置的字段，不是完整配置。接口地址沿用原来的后端。若后端需要本机访问令牌，`backendTokenPath` 填现有令牌文件路径；它与模型 API key 不同。也兼容 `CODEX_CHAT_URL`、`CODEX_WECHAT_TOKEN_PATH` 环境变量。

当前桥接协议是 Codex 风格 SSE：发送 `message`、`caller`、可选 `threadId` 和 `images`，从 `data:` 事件读取 `reply`。其他 bot 需要提供兼容适配接口，并非任意地址都能直接使用。本机图片路径要求后端与助手在同一电脑，或由适配层负责上传。

助手不再读取 DeepSeek 等模型配置、不直接调用模型服务、不在助手内保存模型 API key。图片原图和文件内容交给后端，提示词和自动回复保留。

## 可选：没有已有 AI 时才使用随包 Codex

只有明确想新建 Codex 后端时，才将 `backendMode` 改为 `bundled`，运行 `login.cmd` 自行完成官方账号登录，再运行 `start.cmd`。此功能需要随包 Codex CLI；普通升级不需要这一步，也不要把账号凭证或模型密钥发到聊天里。

可选后端使用只读、非交互式 `codex exec`，不是桌面 Codex 的完整替代。保留有限文字上下文，不恢复 CLI 原生任务；历史图片不会自动重新附加。

## 功能与运行边界

- 微信电脑版 4.x，Windows 10/11；必须处于已登录微信的交互桌面，不能在退出 Windows 登录后的服务会话中采集。
- 原图直接转交；文件支持 TXT、CSV、Markdown、DOCX、XLSX、PPTX、PDF、ODT、ODS、ODP 等。旧 DOC/XLS/PPT 不自动解析；扫描 PDF 不由助手自动调用识图模型。
- 自动回复代表当前微信账号发送。首次使用先测试；采集间隔由页面设置。当前桥接等待回答时采集可能延迟。
- `doctor.cmd` 检查依赖和微信窗口；默认不检查 Codex 登录。`stop.cmd` 仅停止本安装目录拥有的进程。
- 保持默认本机监听，管理页面没有登录鉴权。

运行包和源码不包含用户凭证、聊天数据库、附件或日志。升级不应更换 AI 后端；不同后端的真实收发仍需在目标电脑验收。

详见 [第三方许可](THIRD_PARTY.md)。自有代码使用 MIT 许可。
