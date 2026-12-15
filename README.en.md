# WeChat Station for Windows

[中文](README.md)

The bridge collects WeChat messages, original images and office documents, forwards them to your existing AI backend, and sends replies according to your settings. **No model API key belongs in the bridge. Upgrading the bridge does not require a new Codex login or replacing your AI.**

## Install or upgrade

1. Download the full Windows x64 package and extract it to a writable directory. It includes Python and dependencies. Source-only installation requires Python 3.12.
2. Stop the old bridge and back up your installation. Preserve your own config.json, database, attachments, data folder and local integration tokens.
3. Run install.cmd. It preserves configuration and does not initialize a model backend or request model credentials.
4. Keep your existing AI backend running. Open logged-in WeChat in the same interactive desktop and run start.cmd.
5. Open http://127.0.0.1:8793/settings and validate text, images, documents and replies with a test conversation.

## Existing backend

Default backendMode is external. Merge backendUrl and, if needed, backendTokenPath into your existing config.json. The default URL is http://127.0.0.1:3001/api/chat. The optional token file authenticates the local bridge connection; it is not a model API key. Existing CODEX_CHAT_URL and CODEX_WECHAT_TOKEN_PATH environment variables remain supported.

The current adapter uses Codex-style SSE: send message, caller, optional threadId and images; read reply from data events. Other bots need a compatible adapter. Arbitrary AI endpoints are not interchangeable. Local image paths require a same-machine backend or an adapter that uploads files.

Direct model-provider calls and DeepSeek credential loading have been removed. The bridge still forwards message prompts and supports automatic replies.

## Optional bundled Codex

Only if you want to create a new Codex backend, explicitly set backendMode to bundled, run login.cmd to sign in yourself, and then run start.cmd. This requires the bundled CLI and account entitlement. It is not an upgrade prerequisite.

The optional backend uses read-only, noninteractive codex exec. It is not the desktop application and does not restore native CLI tasks. It retains bounded text context; historical images are not automatically reattached.

## Limits and privacy

Windows 10/11 and an accessible logged-in WeChat 4.x desktop are required. A signed-out Windows service cannot automate WeChat. Original images and extracted office documents are forwarded to your backend. Legacy DOC/XLS/PPT and scanned PDF OCR are not handled by a model inside the bridge.

Automatic replies act as your WeChat account. Test first. Collection intervals remain user-controlled; collection can be delayed during processing. Keep the unauthenticated management UI on loopback.

doctor.cmd does not require Codex sign-in in existing-backend mode. stop.cmd stops only processes owned by this installation.

Public packages exclude account credentials, databases, messages, attachments and logs. Target-machine end-to-end validation is still required. See [third-party licenses](THIRD_PARTY.md). Project code is MIT licensed.
