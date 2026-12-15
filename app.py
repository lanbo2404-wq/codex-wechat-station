# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import base64
import mimetypes
import json
import os
import sqlite3
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
DB_PATH = ROOT / "wechat-station.db"
LOG_PATH = ROOT / "wechat-station.log"
ATTACH_DIR = ROOT / "attachments"
TOKEN_PATH = Path(os.environ.get("CODEX_WECHAT_TOKEN_PATH", str(ROOT / "codex-wechat-integration.token")))
CODEX_CHAT_URL = os.environ.get("CODEX_CHAT_URL", "http://127.0.0.1:3001/api/chat")
VISION_CONFIG_CANDIDATES = (
    Path(os.environ.get("LORA_CONFIG_PATH", "")) if os.environ.get("LORA_CONFIG_PATH") else None,
    ROOT / "vision-config.json",
)
STOP = threading.Event()
WORKER_LOCK = threading.Lock()
STATUS = {"state": "stopped", "message": "采集已关闭", "checkedAt": 0, "workerPid": os.getpid()}
DRIVER = None
RECONNECT = threading.Event()
SESSION_MARKERS = {}
LAST_WORKER_ERROR = None


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT, msg_key TEXT UNIQUE NOT NULL,
          conversation TEXT NOT NULL, direction TEXT NOT NULL, sender TEXT NOT NULL,
          text TEXT NOT NULL, created_at REAL NOT NULL, wechat_time TEXT DEFAULT '',
          status TEXT NOT NULL, error TEXT DEFAULT '', reply_to INTEGER DEFAULT NULL,
          media_type TEXT DEFAULT '', media_path TEXT DEFAULT '', media_name TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_messages_time ON messages(created_at);
        CREATE TABLE IF NOT EXISTS snapshots(
          conversation TEXT PRIMARY KEY, signatures TEXT NOT NULL, updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS private_messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          sender TEXT NOT NULL,
          direction TEXT NOT NULL,
          text TEXT NOT NULL,
          createdAt INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS codex_threads(
          scope TEXT PRIMARY KEY,
          thread_id TEXT NOT NULL,
          updated_at REAL NOT NULL
        );
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
        for name in ("media_type", "media_path", "media_name"):
            if name not in columns:
                conn.execute(f"ALTER TABLE messages ADD COLUMN {name} TEXT DEFAULT ''")
        # If the helper was interrupted while waiting for Codex, the message
        # used to remain in "thinking" forever and was never selected again.
        # Recover those interrupted incoming messages on every clean startup.
        conn.execute(
            "UPDATE messages SET status='retry', error='助手重启后自动恢复' "
            "WHERE direction='in' AND status='thinking'"
        )


def load_config():
    try: return json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except Exception: return {}


def save_config(value):
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, CONFIG)


def log(message):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
    try:
        with LOG_PATH.open("a", encoding="utf-8") as handle: handle.write(line + "\n")
    except Exception: pass


def set_status(state, message):
    STATUS.update(state=state, message=message, checkedAt=time.time(), workerPid=os.getpid())


def signature(row, occurrence):
    raw = json.dumps([row.get("direction"), row.get("sender"), row.get("text"), row.get("wechatTime"), row.get("mediaType"), occurrence], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def signed_rows(rows):
    counts, result = {}, []
    for row in rows:
        stem = json.dumps([row.get("direction"), row.get("sender"), row.get("text"), row.get("wechatTime"), row.get("mediaType")], ensure_ascii=False)
        counts[stem] = counts.get(stem, 0) + 1
        result.append((signature(row, counts[stem]), row))
    return result


def store_initial_history(chat, rows):
    """Only establish the initial read baseline; never import old history."""
    signed = signed_rows(rows)
    now = time.time()
    with db() as conn:
        conn.execute("INSERT OR REPLACE INTO snapshots(conversation,signatures,updated_at) VALUES(?,?,?)", (chat, json.dumps([key for key, _ in signed]), now))


def capture_new(chat, rows, driver, initial_new_count=0):
    signed = signed_rows(rows)
    keys = [key for key, _ in signed]
    with db() as conn:
        old = conn.execute("SELECT signatures FROM snapshots WHERE conversation=?", (chat,)).fetchone()
    if old is None and not initial_new_count:
        store_initial_history(chat, rows)
        return 0
    with db() as conn:
        previous = json.loads(old["signatures"] or "[]") if old is not None else []
        overlap = 0
        for size in range(min(len(previous), len(keys)), 0, -1):
            if previous[-size:] == keys[:size]: overlap = size; break
        # No overlap means the UI window changed too much to safely infer new
        # messages. Re-baseline rather than waking LORA with old history.
        additions = signed[overlap:] if overlap else (signed[-hint_count:] if (hint_count := max(0, int(initial_new_count))) else [])
        inserted = 0
        now = time.time()
        transition_seed = hashlib.sha256(
            json.dumps(previous, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        for offset, (key, row) in enumerate(additions):
            if row["direction"] != "in":
                # wxauto occasionally labels a group member's grey bubble as
                # Self. Only suppress it when it actually matches a reply the
                # station has recorded as its own; otherwise preserve it as an
                # incoming human message.
                known_reply = conn.execute(
                    "SELECT 1 FROM messages WHERE conversation=? AND direction='out' AND text=? LIMIT 1",
                    (chat, row["text"]),
                ).fetchone()
                if known_reply:
                    continue
                row["direction"] = "in"
            try:
                row = driver.materialize(row)
            except Exception as exc:
                row.pop("_message", None)
                row["mediaError"] = str(exc)
                log(f"附件下载失败 [{chat}]: {type(exc).__name__}: {exc}")
            # The same text/image may legitimately be sent again later.  A
            # content-only key would discard it, so bind the message to the
            # snapshot transition that introduced it. Re-reading the same UI
            # state still produces no additions and remains idempotent.
            event_key = hashlib.sha256(f"{transition_seed}|{offset}|{key}".encode("utf-8")).hexdigest()
            cursor = conn.execute("INSERT OR IGNORE INTO messages(msg_key,conversation,direction,sender,text,created_at,wechat_time,status,error,media_type,media_path,media_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                  ("live:" + chat + ":" + event_key, chat, "in", row["sender"], row["text"], now + offset/1000,
                                   row.get("wechatTime", ""), "queued", row.get("mediaError", ""), row.get("mediaType", ""),
                                   row.get("mediaPath", ""), row.get("mediaName", "")))
            inserted += cursor.rowcount
        conn.execute("INSERT OR REPLACE INTO snapshots(conversation,signatures,updated_at) VALUES(?,?,?)", (chat, json.dumps(keys), now))
    return inserted


def codex_server_reply(scope: str, sender: str, text: str, image_paths=None) -> str:
    """通过 73 本机 Codex Server 的流式接口生成回复。"""
    token = TOKEN_PATH.read_text(encoding="utf-8").strip()
    with db() as conn:
        saved = conn.execute("SELECT thread_id FROM codex_threads WHERE scope=?", (scope,)).fetchone()
    payload = {"message": text, "caller": sender}
    if image_paths:
        payload["images"] = [str(path) for path in image_paths if str(path).strip()][:8]
    if saved and str(saved["thread_id"] or "").strip():
        payload["threadId"] = str(saved["thread_id"]).strip()
    request = urllib.request.Request(
        CODEX_CHAT_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8", "Authorization": "Bearer " + token},
    )
    result = None
    with urllib.request.urlopen(request, timeout=950) as response:
        for raw in response:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            if event.get("error"):
                raise RuntimeError(str(event["error"]))
            if event.get("reply"):
                result = event
    if not result or not str(result.get("reply") or "").strip():
        raise RuntimeError("Codex Server 没有生成最终回复")
    thread_id = str(result.get("threadId") or "").strip()
    if thread_id:
        with db() as conn:
            conn.execute(
                "INSERT INTO codex_threads(scope,thread_id,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(scope) DO UPDATE SET thread_id=excluded.thread_id,updated_at=excluded.updated_at",
                (scope, thread_id, time.time()),
            )
    return str(result["reply"]).strip()


def codex_private_reply(sender: str, text: str) -> str:
    """私有通道使用独立的本机 Codex 对话。"""
    return codex_server_reply("private:" + sender, sender, text)


def codex_reply(row):
    cfg = load_config()
    text = row["text"]
    batch_attachments = row.get("_attachments")
    if batch_attachments is None:
        batch_attachments = [row] if str(row.get("media_path") or "") else []
    payload_attachments = []
    direct_images = []
    for attachment in batch_attachments:
        media_path = str(attachment.get("media_path") or "")
        if not media_path:
            continue
        media_type = str(attachment.get("media_type") or "file")
        media_name = str(attachment.get("media_name") or Path(media_path).name)
        payload_attachments.append({"type": media_type, "name": media_name, "path": media_path})
        text += f"\n\n【微信附件】类型：{media_type}；文件名：{media_name}；已保存到：{media_path}"
        path = Path(media_path)
        if media_type == "image" and path.is_file() and cfg.get("imageForwardEnabled", True):
            direct_images.append(str(path.resolve()))
            text += "\n\n【图片输入】原始图片已随本条消息直接发送，请结合图片画面和其中的文字回答。"
        elif media_type == "file" and path.is_file() and cfg.get("documentReadingEnabled", True):
            from document_reader import read_document
            vision_model = str(cfg.get("visionModel") or "deepseek-v4-flash-vision-exp")
            try:
                extracted = read_document(path, max_chars=int(cfg.get("documentMaxChars") or 30000))
            except Exception as exc:
                extracted = f"文件已保存，自动提取失败：{type(exc).__name__}: {exc}。可根据附件路径继续读取。"
            text += "\n\n【文件阅读器提取内容】\n" + extracted
    if payload_attachments:
        text += "\n\n这些附件已保存在本机，附件清单：" + json.dumps(payload_attachments, ensure_ascii=False)
    text += (
        "\n\n【微信桥安全边界】8793 端口和 codex-wechat-station 是当前消息通道本身。"
        "严禁停止、结束、重启或杀死其进程，也不要执行 Stop-Process/taskkill 来刷新它；"
        "如修改了桥接代码，只报告需要主人手动重启，继续完成其他不需要重启的工作。"
    )
    sender = str(row.get("sender") or row.get("conversation") or "微信")
    conversation = str(row.get("conversation") or sender)
    return codex_server_reply("wechat:" + conversation, sender, text, direct_images)


def analyze_image(path: Path, model_id: str) -> str:
    lora_cfg = {}
    for candidate in VISION_CONFIG_CANDIDATES:
        if candidate and candidate.is_file():
            try:
                loaded = json.loads(candidate.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if loaded.get("api_key") or loaded.get("models"):
                lora_cfg = loaded
                break
    entry = next((x for x in lora_cfg.get("models", []) if x.get("id") == model_id), None)
    if not entry or not entry.get("vision"):
        raise RuntimeError(f"视觉模型未配置：{model_id}")
    if not lora_cfg.get("api_key"):
        raise RuntimeError("视觉模型缺少 API Key")
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data_url = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    payload = {
        "model": entry.get("model_name") or entry["id"],
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "请准确描述这张微信图片。先说明主体和场景，再完整抄录能看清的文字、数字、日期和金额；不确定的内容要明确说不确定。"},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]}],
        "max_tokens": 900,
    }
    req = urllib.request.Request(
        str(entry.get("base_url") or "https://api.deepseek.com").rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + str(lora_cfg.get("api_key") or "")},
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.load(response)
    message = ((result.get("choices") or [{}])[0].get("message") or {})
    content = message.get("content") or ""
    if isinstance(content, list):
        answer = "".join(str(part.get("text") or "") if isinstance(part, dict) else str(part) for part in content).strip()
    else:
        answer = str(content).strip()
    if not answer:
        raise RuntimeError("视觉模型没有生成识图结果")
    return answer


def pending_messages():
    with db() as conn:
        first = conn.execute("SELECT * FROM messages WHERE direction='in' AND status IN ('queued','retry') ORDER BY id LIMIT 1").fetchone()
        if not first: return []
        return conn.execute(
            "SELECT * FROM messages WHERE direction='in' AND status IN ('queued','retry') AND conversation=? AND created_at<=? ORDER BY id LIMIT 8",
            (first["conversation"], float(first["created_at"]) + 2.0),
        ).fetchall()


def pending_outbound():
    with db() as conn:
        return conn.execute("SELECT * FROM messages WHERE direction='out' AND status='waiting-send' ORDER BY id LIMIT 1").fetchone()


def update_message(ident, status, error=""):
    with db() as conn:
        if error:
            conn.execute("UPDATE messages SET status=?,error=? WHERE id=?", (status, str(error)[:1000], ident))
        else:
            # Keep attachment/download diagnostics while status advances from
            # queued to thinking/completed.
            conn.execute("UPDATE messages SET status=? WHERE id=?", (status, ident))


def resume_one_outbound(driver):
    row = pending_outbound()
    if not row: return False
    try:
        with db() as conn:
            newer = conn.execute("SELECT 1 FROM messages WHERE direction='out' AND conversation=? AND id>? AND status='sent' LIMIT 1",
                                 (row["conversation"], row["id"])).fetchone()
        if newer:
            update_message(row["id"], "superseded", "已有较新的回复发出，本条不再补发")
            if row["reply_to"]: update_message(row["reply_to"], "superseded")
            log(f"中断回复 {row['id']} 已过期，不再补发")
            return True
        if not driver.has_sent(row["conversation"], row["text"]):
            driver.send(row["conversation"], row["text"])
        update_message(row["id"], "sent")
        if row["reply_to"]:
            update_message(row["reply_to"], "completed")
        log(f"中断回复 {row['id']} 已恢复发送")
    except Exception as exc:
        with db() as conn:
            conn.execute("UPDATE messages SET error=? WHERE id=?", (str(exc)[:1000], row["id"]))
        log(f"中断回复 {row['id']} 恢复失败：{exc}")
        return False
    return True


def reply_references(rows):
    references = []
    for source in rows:
        source = dict(source)
        sender = " ".join(str(source.get("sender") or "对方").split())[:40]
        summary = " ".join(str(source.get("text") or "").split())
        if source.get("media_type") in {"image", "file"}:
            label = "图片" if source["media_type"] == "image" else "文件"
            summary = f"[{label}] {source.get('media_name') or summary}".strip()
        summary = summary[:80] + ("…" if len(summary) > 80 else "")
        references.append(f"回复 {sender}「{summary or '消息'}」")
    return references


def process_one(driver):
    rows = pending_messages()
    if not rows: return False
    row = dict(rows[0])
    ids = [item["id"] for item in rows]
    if len(rows) > 1:
        row["msg_key"] = "batch:" + hashlib.sha256("|".join(item["msg_key"] for item in rows).encode()).hexdigest()
        row["sender"] = "、".join(dict.fromkeys(str(item["sender"]) for item in rows))
        row["text"] = "\n".join(f"【{item['sender']}】{item['text']}" for item in rows)
        row["_attachments"] = [dict(item) for item in rows if str(item["media_path"] or "")]
    cfg = load_config()
    for ident in ids: update_message(ident, "thinking")
    outbound = None
    try:
        for source in rows:
            source = dict(source)
            if source.get("media_type") != "image" or source.get("media_path"):
                continue
            driver.select_chat(source["conversation"])
            candidates = [item for item in driver.fetch(limit=200)
                          if item.get("mediaType") == "image"
                          and item.get("sender") == source["sender"]
                          and item.get("wechatTime", "") == source.get("wechat_time", "")]
            if len(candidates) != 1:
                raise RuntimeError("原图片无法唯一定位，请在微信重新发送图片，避免转发错误图片")
            recovered = driver.materialize(candidates[0])
            with db() as conn:
                conn.execute("UPDATE messages SET media_path=?,media_name=?,error='' WHERE id=?",
                             (recovered["mediaPath"], recovered["mediaName"], source["id"]))
        with db() as conn:
            attachments = [dict(conn.execute("SELECT * FROM messages WHERE id=?", (ident,)).fetchone()) for ident in ids]
        row["_attachments"] = [item for item in attachments if item.get("media_path")]
        if len(ids) == 1:
            row.update(attachments[0])
        references = reply_references(rows)
        if len(rows) > 1:
            row["text"] += "\n\n【回复格式】以下是本批消息的对应关系，请按编号逐项回答，在每项答案前写对应编号和提问人。\n" + "\n".join(
                f"{index}. {reference}" for index, reference in enumerate(references, 1)
            )
        answer = codex_reply(row)
        header = references[0] if len(references) == 1 else "本次回复对应消息：\n" + "\n".join(
            f"{index}. {reference}" for index, reference in enumerate(references, 1)
        )
        answer = header + "\n\n" + answer
        key = "reply:" + row["msg_key"]
        with db() as conn:
            cursor = conn.execute("INSERT OR IGNORE INTO messages(msg_key,conversation,direction,sender,text,created_at,status,reply_to) VALUES(?,?,?,?,?,?,?,?)",
                                  (key, row["conversation"], "out", "Codex", answer, time.time(), "waiting-send", ids[0]))
            outbound = conn.execute("SELECT * FROM messages WHERE msg_key=?", (key,)).fetchone()
        if cfg.get("autoReply", True):
            driver.send(row["conversation"], answer)
            update_message(outbound["id"], "sent")
            for ident in ids: update_message(ident, "completed")
        else:
            for ident in ids: update_message(ident, "answered")
        log(f"消息 {','.join(map(str, ids))} 已由 Codex 合并处理")
    except Exception as exc:
        if outbound is not None:
            update_message(outbound["id"], "send-failed", exc)
        for ident in ids: update_message(ident, "failed", exc)
        log(f"消息 {','.join(map(str, ids))} 失败：{exc}")
    return True


def worker_loop():
    global DRIVER, SESSION_MARKERS, LAST_WORKER_ERROR
    with WORKER_LOCK:
        while not STOP.is_set():
            if RECONNECT.is_set():
                RECONNECT.clear()
                DRIVER = None
            cfg = load_config()
            if not cfg.get("enabled"):
                DRIVER = None
                set_status("stopped", "采集已关闭")
                STOP.wait(1); continue
            contacts = [str(x).strip() for x in cfg.get("contacts") or [] if str(x).strip()]
            if not contacts:
                set_status("needs-settings", "请在设置页填写微信会话")
                STOP.wait(2); continue
            sleep_seconds = max(2, min(120, int(cfg.get("pollIntervalSeconds") or 8)))
            try:
                if DRIVER is None:
                    from wechat_driver import WeChatDriver
                    DRIVER = WeChatDriver(ATTACH_DIR)
                    SESSION_MARKERS = {}
                sessions = DRIVER.sessions()
                STATUS["visibleSessions"] = [item["name"] for item in sessions]
                by_name = {item["name"].casefold(): item for item in sessions}
                resolved = []
                for configured in contacts:
                    item = by_name.get(configured.casefold())
                    if item is None:
                        matches = [candidate for candidate in sessions
                                   if candidate["name"].casefold().startswith(configured.casefold())]
                        if len(matches) == 1: item = matches[0]
                    if item is not None: resolved.append(item)
                changed = []
                change_hints = {}
                for item in resolved:
                    marker = (item["content"], item["time"], item["newCount"])
                    previous = SESSION_MARKERS.get(item["name"])
                    change_hints[item["name"]] = max(
                        int(item["newCount"] or 0),
                        1 if previous is not None and marker != previous else 0,
                    )
                    SESSION_MARKERS[item["name"]] = marker
                    # Always reconcile each configured chat once after process/
                    # driver startup. wxauto may expose a visible unread badge
                    # while isnew is false; relying on that flag would lose
                    # messages that arrived during a restart.
                    if previous is None or item["isNew"] or marker != previous:
                        changed.append(item["name"])
                # WeChat's session preview/unread marker is not reliable for
                # active group chats. Always reconcile configured chats and
                # let the message-key database deduplicate what was seen.
                changed = [(item["name"], bool(item["isNew"] or item["newCount"])) for item in resolved]
                successes, chat_errors = 0, []
                for chat, has_unread in changed:
                    try:
                        DRIVER.select_chat(chat, refresh=has_unread)
                        rows = DRIVER.fetch(int(cfg.get("historyLimit") or 40))
                        if not rows: raise RuntimeError("没有读取到消息")
                        count = capture_new(chat, rows, DRIVER, initial_new_count=change_hints.get(chat, 0))
                        successes += 1
                        if count: log(f"“{chat}”新增 {count} 条消息")
                    except Exception as chat_exc:
                        chat_errors.append(f"{chat}：{chat_exc}")
                        log(f"会话“{chat}”本轮跳过：{chat_exc}")
                        # Empty reads are often transient. Recreating the
                        # entire driver for them causes ProfileWnd/topui churn.
                        if "没有读取到消息" not in str(chat_exc):
                            DRIVER = None
                            from wechat_driver import WeChatDriver
                            DRIVER = WeChatDriver(ATTACH_DIR)
                if successes:
                    set_status("running", f"发现 {len(changed)} 个变化，已读取 {successes} 个")
                elif chat_errors:
                    set_status("running", "个别新会话本轮读取失败，下轮重试")
                else:
                    set_status("running", f"安静监听中（已识别 {len(resolved)}/{len(contacts)} 个会话）")
                while resume_one_outbound(DRIVER): pass
                while process_one(DRIVER): pass
                LAST_WORKER_ERROR = None
            except Exception as exc:
                DRIVER = None
                message = str(exc)
                waiting_for_wechat = message.startswith("微信未打开或尚未登录")
                set_status("waiting-wechat" if waiting_for_wechat else "error", message)
                signature = f"{type(exc).__name__}:{message}"
                if signature != LAST_WORKER_ERROR:
                    log("采集等待：" + message if waiting_for_wechat else "采集异常：" + repr(exc))
                LAST_WORKER_ERROR = signature
                if waiting_for_wechat:
                    sleep_seconds = max(30, sleep_seconds)
            STOP.wait(sleep_seconds)


app = FastAPI(title="Codex微信助手")


@app.on_event("startup")
def startup():
    init_db()
    threading.Thread(target=worker_loop, daemon=True, name="wechat-station-worker").start()


@app.get("/", response_class=HTMLResponse)
def home(): return HTML


@app.get("/settings", response_class=HTMLResponse)
def settings_page(): return HTML.replace("data-page=\"chat\"", "data-page=\"settings\"")


@app.get("/api/status")
def api_status(): return {"ok": True, **STATUS, "config": {k:v for k,v in load_config().items() if k != "loraToken"}}


@app.get("/api/wechat-sessions")
def api_wechat_sessions():
    """Return only conversations that have real stored message records."""
    with db() as conn:
        names = [str(row[0] or "").strip() for row in conn.execute(
            "SELECT conversation FROM messages GROUP BY conversation ORDER BY MAX(created_at) DESC"
        ) if str(row[0] or "").strip()]
    return {"ok": True, "sessions": names, "error": ""}


@app.get("/api/conversations")
def api_conversations():
    with db() as conn:
        chats = [dict(row) for row in conn.execute("SELECT conversation,MAX(created_at) latest,COUNT(*) count FROM messages GROUP BY conversation ORDER BY latest DESC")]
    return {"conversations": chats}


@app.get("/api/messages")
def api_messages(conversation: str = ""):
    with db() as conn:
        if conversation:
            rows = conn.execute("SELECT * FROM messages WHERE conversation=? ORDER BY created_at DESC,id DESC", (conversation,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM messages ORDER BY created_at DESC,id DESC LIMIT 500").fetchall()
    return {"messages": [dict(row) for row in rows]}


@app.get("/attachment/{ident}")
def attachment(ident: int):
    with db() as conn:
        row = conn.execute("SELECT media_path,media_name,media_type FROM messages WHERE id=?", (ident,)).fetchone()
    if not row or not row["media_path"]:
        return JSONResponse({"error": "attachment not found"}, status_code=404)
    path = Path(row["media_path"]).resolve()
    try:
        path.relative_to(ATTACH_DIR.resolve())
    except ValueError:
        return JSONResponse({"error": "invalid attachment path"}, status_code=403)
    if not path.is_file():
        return JSONResponse({"error": "attachment file missing"}, status_code=404)
    if row["media_type"] in {"image", "video"}:
        return FileResponse(path)
    return FileResponse(path, filename=row["media_name"] or path.name)


@app.post("/api/settings")
async def api_settings(request: Request):
    body = await request.json()
    cfg = load_config()
    def names(value):
        source = value if isinstance(value, list) else str(value or "").replace(",", "\n").splitlines()
        result, seen = [], set()
        for item in source:
            name = str(item or "").strip(); key = name.casefold()
            if name and "?" not in name and key not in seen: seen.add(key); result.append(name)
        return result
    manual = names(body.get("manualContacts")); selected = names(body.get("selectedContacts"))
    contacts = names([*manual, *selected])
    if "manualContacts" not in body and "selectedContacts" not in body:
        contacts = names(body.get("contacts")); selected = contacts
    cfg.update(enabled=bool(body.get("enabled")), autoReply=bool(body.get("autoReply")),
               imageForwardEnabled=bool(body.get("imageForwardEnabled", True)),
               contacts=contacts, manualContacts=manual, selectedContacts=selected,
               pollIntervalSeconds=max(2, min(120, int(body.get("pollIntervalSeconds") or 8))),
               historyLimit=max(10, min(200, int(body.get("historyLimit") or 40))),
               visionEnabled=bool(body.get("visionEnabled", True)),
               visionModel=str(body.get("visionModel") or "deepseek-v4-flash-vision-exp"),
               documentReadingEnabled=bool(body.get("documentReadingEnabled", True)),
               documentMaxChars=max(1000, min(100000, int(body.get("documentMaxChars") or 30000))))
    # General settings never overwrite listener changes saved in another request.
    current = load_config()
    cfg.update(contacts=current.get("contacts", []), selectedContacts=current.get("contacts", []), manualContacts=[])
    save_config(cfg)
    return {"ok": True, "config": cfg}


@app.post("/api/listeners")
async def api_listeners(request: Request):
    body = await request.json()
    cfg = load_config()
    contacts = list(dict.fromkeys(str(n).strip() for n in cfg.get("contacts", []) if str(n).strip()))
    name = str(body.get("name") or "").strip()
    if not name or len(name) > 200:
        return JSONResponse({"error": "请输入有效会话名称"}, status_code=400)
    contacts = [n for n in contacts if n.casefold() != name.casefold()]
    if body.get("action") == "add":
        contacts.append(name)
    elif body.get("action") != "remove":
        return JSONResponse({"error": "无效操作"}, status_code=400)
    cfg.update(contacts=contacts, selectedContacts=contacts, manualContacts=[])
    save_config(cfg)
    return {"ok": True, "contacts": contacts}


@app.post("/api/retry/{ident}")
def api_retry(ident: int):
    with db() as conn:
        row = conn.execute("SELECT direction FROM messages WHERE id=?", (ident,)).fetchone()
    update_message(ident, "waiting-send" if row and row["direction"] == "out" else "retry")
    return {"ok": True}


@app.get("/api/private/inbox")
def api_private_inbox(since: int = 0):
    """LORA 私下拉取助理回复的入口（私有通道）。"""
    with db() as conn:
        rows = conn.execute(
            "SELECT id, sender, direction, text, createdAt FROM private_messages WHERE id > ? ORDER BY id ASC LIMIT 200",
            (int(since),),
        ).fetchall()
    return {"ok": True, "messages": [dict(r) for r in rows]}


@app.post("/api/private/send")
async def api_private_send(request: Request):
    """LORA 私下主动给助理发消息的入口（私有通道）。"""
    body = await request.json()
    text = str(body.get("text") or "").strip()
    sender = str(body.get("sender") or "LORA")
    if not text:
        return JSONResponse({"ok": False, "error": "text 不能为空"}, status_code=400)
    created = int(time.time())
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO private_messages(sender, direction, text, createdAt) VALUES(?,?,?,?)",
            (sender, "in", text, created),
        )
        conn.commit()
        msg_id = cur.lastrowid
    log(f"[私有通道] 收到 {sender} 的消息：{text[:60]}")
    reply = ""
    try:
        reply = codex_private_reply(sender, text)
    except Exception as exc:  # noqa: BLE001
        log(f"[私有通道] 回复失败：{exc!r}")
    if reply:
        with db() as conn:
            conn.execute(
                "INSERT INTO private_messages(sender, direction, text, createdAt) VALUES(?,?,?,?)",
                ("assistant", "out", reply, int(time.time())),
            )
            conn.commit()
    return {"ok": True, "id": msg_id, "reply": reply}


@app.post("/api/control/{action}")
def api_control(action: str):
    cfg = load_config()
    if action == "start":
        if not cfg.get("contacts"):
            return JSONResponse({"error": "请先在设置页填写微信会话"}, status_code=400)
        cfg["enabled"] = True
    elif action == "stop":
        cfg["enabled"] = False
    elif action == "restart":
        RECONNECT.set()
        cfg["enabled"] = True
    else:
        return JSONResponse({"error": "unknown action"}, status_code=404)
    save_config(cfg)
    return {"ok": True, "action": action}


HTML = r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Codex微信助手</title><style>
 :root{font-family:"Microsoft YaHei",sans-serif;color:#172033;background:#f4f7fb}*{box-sizing:border-box}body{margin:0}header{height:68px;background:#10233f;color:white;display:flex;align-items:center;padding:0 26px;gap:26px}header b{font-size:22px}nav a{color:#cbd8ea;text-decoration:none;margin-right:18px}nav a:hover{color:white}.status{margin-left:auto;padding:8px 13px;border-radius:18px;background:#213b60}.wrap{display:grid;grid-template-columns:260px 1fr;min-height:calc(100vh - 68px)}aside{background:white;border-right:1px solid #dfe6ef;padding:18px}.chat{padding:15px;border-radius:10px;cursor:pointer;margin-bottom:8px}.chat:hover,.chat.on{background:#e8f2ff}.main{padding:24px;max-width:1000px;width:100%;margin:auto}.card{background:white;border:1px solid #dfe6ef;border-radius:14px;padding:22px;box-shadow:0 6px 20px #1b355012}.message{max-width:74%;padding:12px 15px;border-radius:14px;margin:13px 0;background:white;border:1px solid #dce4ee}.message.out{margin-left:auto;background:#dff6d8}.meta{font-size:12px;color:#768397;margin-bottom:6px}.badge{display:inline-block;padding:2px 7px;border-radius:10px;background:#eef2f7}.media{display:block;max-width:100%;max-height:420px;border-radius:10px;margin-top:9px}.filelink{display:inline-block;margin-top:9px;padding:9px 12px;border-radius:8px;background:#eef5ff;color:#1769d2;text-decoration:none}.error{color:#c83232}button{border:0;background:#1769d2;color:white;padding:10px 18px;border-radius:9px;cursor:pointer}.secondary{background:#edf4ff;color:#1769d2;border:1px solid #c7d8ef}.session-board{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:12px 0 18px}.session-column{border:1px solid #dfe6ef;border-radius:10px;padding:12px;background:#fbfdff}.session-column h3{margin:0 0 4px;font-size:16px}.session-list{display:grid;gap:8px;margin-top:10px;overflow:visible}.session-item{display:flex;align-items:center;gap:8px;padding:9px 11px;border:1px solid #dfe6ef;border-radius:8px;background:white;font-weight:400;cursor:pointer}.session-item input{width:auto;margin:0}.session-hint{font-size:13px;color:#768397;margin:3px 0 12px}.empty-session{padding:12px;color:#8793a5;text-align:center}@media(max-width:700px){.session-board{grid-template-columns:1fr}}.settings-layout{display:grid;grid-template-columns:minmax(260px,.9fr) minmax(360px,1.4fr);gap:16px;align-items:start;margin-top:14px}.settings-panel{min-height:calc(100vh - 190px);border:1px solid #dfe6ef;border-radius:12px;padding:16px;background:#fbfdff}.settings-panel h3{margin:0 0 12px}.settings-panel input,.settings-panel textarea{background:white}@media(max-width:800px){.settings-layout{grid-template-columns:1fr}}body[data-page="settings"] .wrap{display:block}body[data-page="settings"] aside{display:none}body[data-page="settings"] .main{margin:0;max-width:1220px;padding-left:24px}.settings-panel input:not([type="checkbox"]),.settings-panel textarea{display:block;width:100%;padding:10px;border:1px solid #ccd5e2;border-radius:8px;margin:7px 0 16px}.settings-panel label{display:block;margin-top:8px}.settings{display:none}body[data-page="settings"] .settings{display:block}body[data-page="settings"] .conversation-ui{display:none}@media(max-width:700px){.wrap{grid-template-columns:1fr}aside{display:none}.main{padding:12px}.message{max-width:90%}}
 </style></head><body data-page="chat"><header><b>📮 Codex微信助手</b><nav><a href="/">对话</a><a href="/settings">设置</a></nav><span class="status" id="status">连接中…</span></header><div class="wrap"><aside id="chats"></aside><main><section class="conversation-ui"><div class="card"><h2 id="title">全部微信对话</h2><div id="messages"></div></div></section><section class="settings"><div class="card"><h2>Codex微信助手设置</h2><p>微信会话按名称匹配采集，不使用对话 ID。</p><div id="sessionList" class="settings-layout"><div class="settings-panel"><h3>选择与开关</h3><label><input class="switch" id="enabled" type="checkbox">开启微信采集</label><br><label><input class="switch" id="autoReply" type="checkbox">回答后自动发回微信</label><br><label><input class="switch" id="imageForwardEnabled" type="checkbox">传送微信图片给 Codex</label><div style="display:none"><input id="visionEnabled" type="checkbox"><input id="documentReadingEnabled" type="checkbox"><input id="visionModel" value=""><input id="documentMaxChars" value="30000"></div><hr style="border:0;border-top:1px solid #dfe6ef;margin:16px 0"><label>可选会话</label><div class="session-hint">勾选后移入右侧“已监听”</div><button class="secondary" type="button" onclick="loadSessions()">刷新会话</button><span id="sessionStatus" class="session-hint" style="margin-left:8px"></span><div id="availableSessions" class="session-list"></div></div><div class="settings-panel"><h3>开关细节</h3><div class="image-detail"><b>图片传送</b><div class="session-hint">收到微信图片后保存原图，再把图片文件直接传给 Codex 看图；不先转成文字。</div><div class="badge">保存目录：attachments</div></div><hr style="border:0;border-top:1px solid #dfe6ef;margin:16px 0"><label>已监听会话</label><div class="session-hint">取消勾选即可移回左侧</div><div id="monitoredSessions" class="session-list"></div><label>手动补充会话</label><div class="session-hint">每行一个，名称须与微信一致</div><textarea id="contacts" rows="3"></textarea><label>检查间隔（秒）</label><input id="interval" type="number" min="2" max="120"><label>网页保留的微信窗口条数</label><input id="limit" type="number" min="10" max="200"><button onclick="save()">保存设置</button><span id="saved" style="margin-left:12px"></span></div></div></div></section></main></div><script>
let selected='',settingsDirty=false; const esc=s=>(s??'').toString().replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
window.savedSelectedContacts=[];
 async function status(){let x=await fetch('/api/status').then(r=>r.json());document.querySelector('#status').textContent=x.state==='running'?'● 微信：运行中':x.state==='stopped'?'○ 微信：已关闭':'⚠ '+x.message;let c=x.config||{};if(!settingsDirty){for(let [id,v] of [['enabled',c.enabled],['autoReply',c.autoReply],['imageForwardEnabled',c.imageForwardEnabled!==false],['visionEnabled',c.visionEnabled],['documentReadingEnabled',c.documentReadingEnabled]]){let e=document.querySelector('#'+id);if(e)e.checked=!!v}}let e=document.querySelector('#contacts');if(e&&!e.dataset.loaded&&!settingsDirty){window.savedSelectedContacts=c.selectedContacts||c.contacts||[];e.value=(c.manualContacts||[]).join('\n');e.dataset.loaded=1;document.querySelector('#interval').value=c.pollIntervalSeconds||8;document.querySelector('#limit').value=c.historyLimit||40;document.querySelector('#visionModel').value=c.visionModel||'deepseek-v4-flash-vision-exp';document.querySelector('#documentMaxChars').value=c.documentMaxChars||30000;if(document.body.dataset.page==='settings')loadSessions()}}
 function renderSessions(){let out=document.querySelector('#sessionList'),available=document.querySelector('#availableSessions'),monitored=document.querySelector('#monitoredSessions');if(!out||!available||!monitored)return;let chosen=new Set((window.selectedSessionNames||[]).map(s=>s.toLocaleLowerCase())),names=[...new Map([...(window.sessionNames||[]),...(window.selectedSessionNames||[])].map(x=>[x.toLocaleLowerCase(),x])).values()];let item=(name,checked)=>`<label class="session-item"><input type="checkbox" data-session="${esc(name)}" ${checked?'checked':''} onchange="toggleSession(this)">${esc(name)}</label>`;available.innerHTML=names.filter(n=>!chosen.has(n.toLocaleLowerCase())).map(n=>item(n,false)).join('')||'<div class="empty-session">没有可选会话</div>';monitored.innerHTML=names.filter(n=>chosen.has(n.toLocaleLowerCase())).map(n=>item(n,true)).join('')||'<div class="empty-session">尚未监听会话</div>';out.dataset.loaded='1'}
function toggleSession(box){let key=box.dataset.session.toLocaleLowerCase(),map=new Map((window.selectedSessionNames||[]).map(x=>[x.toLocaleLowerCase(),x]));if(box.checked)map.set(key,box.dataset.session);else map.delete(key);window.selectedSessionNames=[...map.values()];settingsDirty=true;renderSessions()}
async function loadSessions(){let out=document.querySelector('#sessionList'),note=document.querySelector('#sessionStatus');if(!out)return;note.textContent='正在读取…';try{if(out.dataset.loaded!=='1')window.selectedSessionNames=[...(window.savedSelectedContacts||[])];let x=await fetch('/api/wechat-sessions').then(r=>r.json());if(!x.ok)throw new Error(x.error||'尚无已发现或已采集的微信会话');window.sessionNames=x.sessions||[];renderSessions();note.textContent=`发现 ${x.sessions.length} 个，监听 ${window.selectedSessionNames.length} 个`;}catch(e){note.textContent=e.message}}
 function getManualContacts(){return (document.querySelector('#contacts').value||'').split(/[\n,]/).map(s=>s.trim()).filter(Boolean)}
 function getSelectedContacts(){let out=document.querySelector('#sessionList');return !out||out.dataset.loaded!=='1'?(window.savedSelectedContacts||[]):[...(window.selectedSessionNames||[])]}
 function syncContacts(){let all=[...new Map([...getManualContacts(),...getSelectedContacts()].map(x=>[x.toLocaleLowerCase(),x])).values()];return all.join('\n')}
async function chats(){let x=await fetch('/api/conversations').then(r=>r.json());document.querySelector('#chats').innerHTML='<h3>微信会话</h3><div class="chat '+(!selected?'on':'')+'" onclick="pick(\'\')">全部</div>'+x.conversations.map(c=>`<div class="chat ${selected===c.conversation?'on':''}" onclick='pick(${JSON.stringify(c.conversation)})'><b>${esc(c.conversation)}</b><div class="meta">${c.count} 条记录</div></div>`).join('')}
function media(m){if(!m.media_path)return '';let u='/attachment/'+m.id,n=esc(m.media_name||'附件');if(m.media_type==='image')return `<a href="${u}" target="_blank"><img class="media" src="${u}" alt="${n}"></a>`;if(m.media_type==='video')return `<video class="media" src="${u}" controls></video><a class="filelink" href="${u}">下载 ${n}</a>`;return `<a class="filelink" href="${u}">📎 下载 ${n}</a>`}
async function messages(){let u='/api/messages'+(selected?'?conversation='+encodeURIComponent(selected):'');let x=await fetch(u).then(r=>r.json());document.querySelector('#title').textContent=selected||'全部微信对话';document.querySelector('#messages').innerHTML=x.messages.map(m=>`<div class="message ${m.direction}"><div class="meta">${esc(m.conversation)} · ${esc(m.sender)} · ${new Date(m.created_at*1000).toLocaleString()} · <span class="badge">${esc(m.status)}</span></div><div>${esc(m.text).replace(/\n/g,'<br>')}</div>${media(m)}${m.error?`<div class="error">${esc(m.error)} <button onclick="retry(${m.id})">重试</button></div>`:''}</div>`).join('')}
 function pick(x){selected=x;chats();messages()}async function retry(id){await fetch('/api/retry/'+id,{method:'POST'});messages()}async function save(){let body={enabled:enabled.checked,autoReply:autoReply.checked,imageForwardEnabled:imageForwardEnabled.checked,visionEnabled:visionEnabled.checked,visionModel:visionModel.value,documentReadingEnabled:documentReadingEnabled.checked,documentMaxChars:documentMaxChars.value,contacts:syncContacts(),manualContacts:getManualContacts(),selectedContacts:getSelectedContacts(),pollIntervalSeconds:interval.value,historyLimit:limit.value};let response=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!response.ok)throw new Error('保存设置失败');settingsDirty=false;saved.textContent='已保存，约 1–2 秒生效';setTimeout(()=>saved.textContent='',2500);status()}
// Listener membership is persisted independently of the general settings form.
// Office document controls share the existing persisted document reader settings.
let documentToggle=document.querySelector('#documentReadingEnabled');
documentToggle.parentElement.insertAdjacentHTML('afterend','<div class="image-detail"><h3>办公文件</h3><label id="officeToggle"></label><div class="session-hint">接收文件后保存原件，在对话记录显示文件名和下载入口。开启后提取内容交给 Codex。</div><div class="session-hint">自动读取 Word（docx）、Excel（xlsx）、PowerPoint（pptx）、PDF、TXT、CSV、Markdown、ODT、ODS、ODP。旧版 doc、xls、ppt 等文件可保存下载，暂不自动解析。扫描版 PDF 暂不自动识别。</div><label>最多提取字符数</label><div id="officeLimit"></div><div class="session-hint">单文件超过 50MB 时仅保存原件。</div></div>');
document.querySelector('#officeToggle').appendChild(documentToggle);
document.querySelector('#officeToggle').appendChild(document.createTextNode('读取办公文件并传给 Codex'));
document.querySelector('#officeLimit').appendChild(document.querySelector('#documentMaxChars'));
let listenerState={};
let listenerFormInitialized=false;
let originalStatus=status;
const loadGeneralStatus=originalStatus;
originalStatus=async function(){await loadGeneralStatus();if(!listenerFormInitialized){document.querySelector('#contacts').value='';listenerFormInitialized=true}};
status=async function(){await originalStatus();let x=await fetch('/api/status').then(r=>r.json());listenerState=x;window.selectedSessionNames=x.config.contacts||[];window.savedSelectedContacts=window.selectedSessionNames;renderSessions()};
getManualContacts=()=>[];
getSelectedContacts=()=>window.selectedSessionNames||[];
renderSessions=function(){let available=document.querySelector('#availableSessions'),monitored=document.querySelector('#monitoredSessions');if(!available)return;let chosen=window.selectedSessionNames||[],has=n=>chosen.some(c=>c.toLocaleLowerCase()===n.toLocaleLowerCase());available.innerHTML=(window.sessionNames||[]).map(n=>`<div class="session-item">${esc(n)} <button type="button" data-name="${esc(n)}" onclick="changeListener(this,'add')" ${has(n)?'disabled':''}>${has(n)?'已加入监听':'加入监听'}</button></div>`).join('')||'暂无聊天记录';monitored.innerHTML=chosen.map(n=>{let active=listenerState.state==='running'&&(listenerState.visibleSessions||[]).includes(n);let label=!listenerState.config?.enabled?'采集已暂停':active?'监听中':'等待微信中出现';return `<div class="session-item">${esc(n)} <span class="badge">${label}</span> <button type="button" data-name="${esc(n)}" onclick="changeListener(this,'remove')">移除监听</button></div>`}).join('')||'尚未添加监听';document.querySelector('#sessionList').dataset.loaded='1'};
async function changeListener(button,action){button.disabled=true;try{let response=await fetch('/api/listeners',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:button.dataset.name,action})});let x=await response.json();if(!response.ok)throw Error(x.error||'保存失败');window.selectedSessionNames=x.contacts;window.savedSelectedContacts=x.contacts;renderSessions();return true}catch(e){alert(e.message);return false}finally{button.disabled=false}}
async function addManual(){let input=document.querySelector('#contacts'),name=input.value.trim();if(!name)return;if((window.selectedSessionNames||[]).some(n=>n.toLocaleLowerCase()===name.toLocaleLowerCase())){document.querySelector('#manualResult').textContent='已在监听列表';return}let button=document.querySelector('#addManual');button.dataset.name=name;if(await changeListener(button,'add')){input.value='';document.querySelector('#manualResult').textContent='已添加并保存'}}
if(document.body.dataset.page==='settings'){let input=document.querySelector('#contacts');input.value='';input.dataset.loaded='';input.rows=1;input.placeholder='输入与微信一致的会话名称';input.insertAdjacentHTML('afterend','<button type="button" id="addManual" onclick="addManual()">添加监听</button><span id="manualResult"></span>');document.querySelectorAll('.settings-panel h3')[0].textContent='采集设置与已有会话';document.querySelectorAll('.settings-panel h3')[1].textContent='监听管理';document.querySelectorAll('.session-hint').forEach(e=>{if(e.textContent.includes('勾选后'))e.textContent='数据库中有聊天记录的会话，已监听会话也保留在这里';if(e.textContent.includes('取消勾选'))e.textContent='添加和移除即时保存，历史记录保留';if(e.textContent.includes('每行一个'))e.textContent='添加成功后清空输入，名称进入监听列表'});document.querySelectorAll('label').forEach(e=>{if(e.textContent==='可选会话')e.textContent='已有会话';if(e.textContent==='已监听会话')e.textContent='监听列表'})}
document.querySelector('.settings')?.addEventListener('input',e=>{if(e.target.id!=='contacts')settingsDirty=true});document.querySelector('.settings')?.addEventListener('change',e=>{if(e.target.id!=='contacts')settingsDirty=true});
async function refresh(){try{await status();if(document.body.dataset.page==='chat'){await chats();await messages()}}catch(e){document.querySelector('#status').textContent='服务连接失败'}}refresh();setInterval(refresh,2000);
</script></body></html>'''


if __name__ == "__main__":
    import uvicorn
    cfg = load_config()
    uvicorn.run(app, host=os.environ.get("CODEX_WECHAT_HOST", "127.0.0.1"), port=int(cfg.get("port") or 8793), log_level="warning")

