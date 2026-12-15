# Codex WeChat Station for Windows x64

[简体中文](README.md) · [Releases](../../releases) · [Review](REVIEW.md)

Read selected conversations from a logged-in Windows WeChat window, send text, original images and office documents to Codex, and optionally return its answers to WeChat. Management binds to localhost by default.

## Download and install

Download **`codex-wechat-station-v1.1.0-windows-x64.zip`** from Releases. It bundles Python 3.12.10, Tkinter, installed Python dependencies, official Codex CLI 0.177.4, a local HTTP backend and launchers. No separate Python, Node.js or legacy port-3001 project is required.

GitHub's **Source code (zip)** and the Code menu provide source only. Source installation requires Python 3.12, the requirements, and the `runtime` directory from the full release.

1. Extract the full ZIP to a writable directory. Do not run it inside an archive viewer.
2. Run `install.cmd`. It checks the bundled environment, creates default settings and generates a local random integration token. It does not change system PATH or enable collection.
3. Run `login.cmd` and sign in to your own Codex account using its official login flow. Login and model requests require internet access and account entitlement, and may consume usage. Account state stays in `data\codex-home`. Publisher credentials are not included.
4. Open logged-in WeChat in the same interactive Windows desktop session. Run `start.cmd`, which starts the backend and bridge and opens `http://127.0.0.1:8793/settings`.
5. Add one test conversation and enable collection. Automatic replies are disabled initially. Verify behavior before enabling them.

Python dependencies are already included. Codex still needs internet access. wxauto4 licensing, activation and supported WeChat versions are controlled by its upstream project. No third-party activation credentials are included. Our MIT license does not license third-party components.

## Backend and conversation state

The included `local_backend.py` exposes a Bearer-token-protected SSE `/api/chat` endpoint on `127.0.0.1:3001`. The launcher connects the bridge automatically. It refuses to reuse an unrelated service occupying that port and does not terminate it.

The adapter calls the bundled official `codex exec --json` in a read-only sandbox with noninteractive approval behavior. It supports conversation, image and document analysis. It does not provide desktop control, plugin-installation dialogs or unrestricted system administration, and is not a full replacement for the desktop app.

The adapter keeps up to 20 user/assistant messages and sends the last approximately 24000 characters as context. Each request starts a new CLI execution rather than resuming native CLI threads or tasks. Earlier images are not reattached automatically. Errors stay visible, and a timeout stops the CLI process owned by that request.

If port 3001 is occupied, set `CODEX_BACKEND_PORT` to a free port in the PowerShell window running `start.ps1`. The management API has no login authentication. Keep its default loopback binding rather than exposing it with `CODEX_WECHAT_HOST`.

## Features and limits

- Stored conversations remain on the left and listeners on the right. Membership changes save immediately.
- Original images are attached to Codex requests. Saved files have download links in the message history.
- Extraction supports TXT, CSV, Markdown, JSON, LOG, DOCX, XLSX, PPTX, PDF, ODT, ODS and ODP. Files over 50MB are saved without extraction. Legacy DOC/XLS/PPT and scanned-PDF OCR are not supported by the current bridge path.
- Reply labels identify the sender and message excerpt, with numbered references for batches. These are text labels rather than native WeChat quote bubbles.
- A compatibility match is included for a specific `Qt51514QWindowIcon` main window. Compatibility across all WeChat 4.x releases is not established.
- Collection can be delayed while waiting for an answer. The backend handles one request at a time and explicitly rejects concurrent work as busy.

## Diagnose, stop and upgrade

Run `doctor.cmd` to inspect dependencies, Codex login status, backend availability and the WeChat window without printing tokens. A WeChat process alone does not prove that its main window is accessible. Run in the same interactive desktop session, not a logged-out Windows service session.

Press `Ctrl+C` in the bridge window to stop collection. The local backend can remain running. Use `stop.cmd` to stop the bridge and backend owned by this installation. It does not close WeChat, sign out of Codex or stop other installations.

Stop the installation and privately back up `config.json`, databases, `attachments`, `data` and the integration token before upgrading. Preserve your own files when extracting the new version, then run `install.cmd`. Never publish a used installation directory.

## Privacy, distribution and verification

Public packages must exclude chat data, databases, logs, attachments, tokens and login state. Runtime data is stored beside the extracted application. Messages and documents are sent to the signed-in Codex service. Automatic replies act as the logged-in WeChat account.

Python and Codex come from official releases. The Codex archive is checked against the upstream SHA-256 digest and the embedded Python archive against its official file listing. Bundled licenses and dependency metadata are retained. See [third-party components](THIRD_PARTY.md).

Runtime imports, installer parsing and backend protocol tests have been checked. Fresh-account login followed by real end-to-end WeChat interaction on a clean machine remains unverified. See [the review](REVIEW.md).

The MIT license applies to this repository's own code.
