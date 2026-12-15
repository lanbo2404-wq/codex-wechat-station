# Codex WeChat Station for Windows

[简体中文](README.md) · [Source review](REVIEW.md)

This bridge reads selected conversations from a logged-in Windows WeChat window, forwards text, images and documents to a separately running Codex HTTP backend, and optionally sends its answers back to WeChat.

**This repository distributes source code.** Installation downloads dependencies into a local `.venv`. Python, WeChat, the Codex HTTP backend and its token are not bundled. There is no standalone, offline-ready executable.

## Requirements

- Windows 10/11 and 64-bit Python 3.12 with the `py` launcher.
- A logged-in WeChat 4.x desktop client with an available main window. Run the bridge in the same interactive desktop session. A background service session cannot directly access that desktop.
- Internet access during dependency installation. wxauto4 availability and compatibility depend on its release and the installed WeChat version.
- A separate backend implementing the HTTP contract below.

## Prepare the backend first

The default endpoint is `http://127.0.0.1:3001/api/chat`. **Cloning this repository does not install or start that service.** Backend source, an installer and a verified standalone backend distribution are currently absent, so this is not yet a complete one-click deployment.

The backend must accept authenticated POST requests with `Authorization: Bearer <token>`. JSON fields include `message`, `caller`, optional `threadId`, and optional `images`. Images are absolute local paths, so the backend must be able to read those files on the same computer. The response uses SSE, with a final `data: {"reply":"answer","threadId":"thread identifier"}`, optional errors using `data: {"error":"reason"}`, and `data: [DONE]` to finish.

This is a custom protocol, not the generic OpenAI API. A Codex desktop installation cannot be assumed to expose it. Without a compatible backend, the settings page can open but answers cannot be generated.

## Install and run

1. Download or clone into a writable folder, for example `D:\Apps\codex-wechat-station`.
2. Open PowerShell in that folder and run the following. The execution-policy change applies only to this window.

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass
   .\install.ps1
   ```

3. Obtain the real integration token from your compatible backend. Save it as `codex-wechat-integration.token` in the project folder, or set its existing location before starting.

   ```powershell
   $env:CODEX_CHAT_URL = 'http://127.0.0.1:3001/api/chat'
   $env:CODEX_WECHAT_TOKEN_PATH = 'D:\Private\codex-wechat-integration.token'
   .\start.ps1
   ```

4. Open the logged-in WeChat main window and visit `http://127.0.0.1:8793/settings`. Add one test conversation and enable collection. Collection and automatic replies are disabled on first installation. Verify text, images and files before enabling automatic replies.
5. Keep the process window open. Press `Ctrl+C` there to stop. The bridge does not log in to WeChat or install a startup task.

## Features and limitations

- Stored conversations remain on the left, while the right side manages listeners. Listener changes save immediately. Successful manual additions clear the input.
- Replies include the sender and a message excerpt. These are textual labels, not native WeChat quote bubbles.
- Original images are forwarded as local image inputs. Saved files have download links in the message history.
- Text extraction supports TXT, CSV, Markdown, JSON, LOG, DOCX, XLSX, PPTX, PDF, ODT, ODS and ODP. Files above 50MB are saved without extraction. Legacy DOC/XLS/PPT files are not automatically parsed. The current call path does not OCR scanned PDFs.
- Matching uses conversation names. WeChat UI changes can break collection. This source does not yet include compatibility for certain Qt top-level windows and is not verified across all WeChat 4.x builds.
- Collection can wait while a reply is being generated. New messages may be delayed during long tasks. Connection keep-alives do not establish actual execution progress.

## Configuration and privacy

The installer creates `config.json` from `config.example.json` only when missing. Reinstalling preserves it. Settings, the database, logs and attachments stay in the project directory. The virtual environment depends on the operating system and Python version. Recreate it with the installer when moving to another computer.

`CODEX_CHAT_URL` changes the backend endpoint. `CODEX_WECHAT_TOKEN_PATH` changes the token location. `LORA_CONFIG_PATH` is an optional vision-service configuration and is normally unnecessary. Set environment variables in the same PowerShell window used to start the bridge.

The management page has no login authentication. This revision binds to `127.0.0.1` by default. `CODEX_WECHAT_HOST` can override it, but exposing the page without access controls can let other users read messages, download attachments and change settings. Keep it local unless you implement access controls.

`.gitignore` excludes runtime data and common credential files. It does not remove previously committed data or replace a publication review. Never publish `config.json`, `vision-config.json`, tokens, databases, logs, attachments or virtual environments. Message and attachment content goes to the configured backend, which may call external models. Automatic replies send messages as the logged-in WeChat account. Start with a test conversation.

## Troubleshooting

- If `py` or Python 3.12 is missing, install the matching 64-bit Python release and launcher, then reopen PowerShell.
- If dependency installation fails, inspect the original pip error and wxauto4 compatibility requirements. Do not continue as though installation succeeded.
- If the WeChat window is missing, check login, main-window availability and desktop session. Some window types require driver changes.
- If messages arrive without answers, check the separate backend, token, SSE contract and access to attachment paths.
- Back up configuration, database files and attachments privately before upgrading. Stop the bridge before copying its live data, and exclude those backups from public packages.

Python syntax and PowerShell parsing were checked during this review. A clean Windows/Python 3.12 installation and end-to-end WeChat test remain unverified. See [the review](REVIEW.md).

The MIT license covers this repository's code. Dependencies and third-party software have their own licenses.
