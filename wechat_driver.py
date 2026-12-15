# -*- coding: utf-8 -*-
"""Independent WeChat 4.x UI driver used only by WeChat Station."""
from __future__ import annotations

import ctypes
import subprocess
import time
from pathlib import Path


NAME_ALIASES = ({"微信", "WeChat", "Weixin"},)


class WeChatUnavailable(RuntimeError):
    """The logged-in chat window is absent; the helper must not launch WeChat."""


def has_logged_in_wechat_window():
    """Return True only when an existing logged-in WeChat main window is present.

    wxauto's constructor is deliberately not used for this check.  Reconstructing
    wxauto while WeChat is closed/login-only can repeatedly activate or open the
    client, which is never the station's job.
    """
    user32 = ctypes.windll.user32
    found = False
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.GetClassNameW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.EnumWindows.argtypes = (callback_type, ctypes.c_void_p)
    user32.EnumWindows.restype = ctypes.c_bool

    def inspect_window(hwnd, _):
        nonlocal found
        class_buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(ctypes.c_void_p(hwnd), class_buffer, len(class_buffer))
        class_name = class_buffer.value
        title_buffer = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(ctypes.c_void_p(hwnd), title_buffer, len(title_buffer))
        if class_name == "Qt51514QWindowIcon" and title_buffer.value == "WeChat":
            found = True
            return False
        if class_name == "mmui::MainWindow" or class_name.startswith("WeChatMainWnd"):
            found = True
            return False
        return True

    user32.EnumWindows(callback_type(inspect_window), 0)
    if found:
        return True

    # New WeChat 4.x may render its visible UI in a child/UIA process and
    # expose no top-level Win32 window at all.  In that case the old
    # EnumWindows-only check incorrectly reported "微信未打开" even while the
    # logged-in client was visibly open.  Do not launch anything here; just
    # accept an existing Weixin process as the operator's already-open client.
    # A short tasklist call keeps this fallback independent of wxauto/tkinter.
    try:
        import psutil
        if any((p.info.get("name") or "").casefold() in {"weixin.exe", "wechatappex.exe"}
               for p in psutil.process_iter(["name"])):
            return True
    except Exception:
        pass
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "if ((Get-Process -Name Weixin,WeChatAppEx -ErrorAction SilentlyContinue).Count -gt 0) { 'WECHAT_PRESENT' }"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if "WECHAT_PRESENT" in (result.stdout or ""):
            return True
    except Exception:
        pass
    return False


def _same_name(expected, actual):
    if expected == actual:
        return True
    return any(expected in group and actual in group for group in NAME_ALIASES)


def apply_compatibility_patch():
    # Use the station's tested dynamic 4.x compatibility layer as well.  It
    # writes the real UIA window name/class into wxauto4's main-window class;
    # the built-in comparison patch alone cannot do that.
    try:
        from reference_compat import apply as apply_reference_compat
        apply_reference_compat()
    except Exception:
        pass
    from wxauto4 import uia
    import wxauto4.uia.uiautomation as auto
    original = auto.Control._CompareFunction
    if getattr(original, "_station_patch", False):
        return

    def compare(self, control, depth):
        for key, value in self.searchProperties.items():
            if key == "Name":
                if not _same_name(value, control.Name): return False
            elif key == "ClassName":
                actual = control.ClassName
                if value == "mmui::MainWindow" and actual == "Qt51514QWindowIcon" and control.Name == "WeChat":
                    continue
                if value != actual and not ({value, actual} <= {"mmui::MainWindow", "mmui::LoginWindow"}) and not ("TabBar" in value and "TabBar" in actual):
                    return False
            elif key == "ControlType" and value != control.ControlType: return False
            elif key == "AutomationId" and value != control.AutomationId: return False
            elif key == "Depth" and value != depth: return False
            elif key == "SubName" and value not in control.Name: return False
            elif key == "RegexName" and not self.regexName.match(control.Name): return False
            elif key == "Compare" and not value(control, depth): return False
        return True
    compare._station_patch = True
    auto.Control._CompareFunction = compare

    try:
        from wxauto4.ui import main
        root = auto.GetRootControl()
        windows = [(w.Name, w.ClassName) for w in root.GetChildren() if (w.ClassName or "").startswith("mmui::") and w.Name]
        chosen = next((item for item in windows if item[1] == "mmui::MainWindow"), windows[0] if windows else None)
        if chosen:
            main.WeChatMainWnd._ui_name, main.WeChatMainWnd._ui_cls_name = chosen
            main.WeChatLoginWnd._ui_name, main.WeChatLoginWnd._ui_cls_name = chosen
    except Exception:
        pass


class WeChatDriver:
    def __init__(self, download_dir=None):
        if not has_logged_in_wechat_window():
            raise WeChatUnavailable(
                "微信未打开或尚未登录；助手只连接现有微信，不会自动打开微信"
            )
        apply_compatibility_patch()
        from wxauto4 import WeChat, WxParam
        self.download_dir = Path(download_dir or (Path.cwd() / "attachments")).resolve()
        self.download_dir.mkdir(parents=True, exist_ok=True)
        WxParam.DEFAULT_SAVE_PATH = str(self.download_dir)
        self.wx = WeChat(start_listener=False, resize=False, ads=False)

    def current_chat(self):
        try:
            info = self.wx.ChatInfo() or {}
            return info.get("chat_name") or info.get("name") or ""
        except Exception:
            return ""

    def select_chat(self, name, refresh=False):
        last_actual = ""
        for attempt in range(3):
            last_actual = self.current_chat()
            if last_actual == name and not refresh:
                return
            try:
                # Re-opening a chat with unread messages moves WeChat from an
                # old scroll position to the newest bubbles. Without this,
                # GetAllMessage keeps returning the stale visible window.
                self.wx.ChatWith(name, force=True, force_wait=1)
            except Exception:
                if attempt >= 2:
                    raise
            time.sleep(0.5 + attempt * 0.4)
            last_actual = self.current_chat()
            if last_actual == name:
                return
        raise RuntimeError(f"当前会话“{last_actual}”不是目标“{name}”")

    def my_names(self):
        names = {"我", "Self"}
        try:
            info = self.wx.ChatInfo() or {}
            for key in ("self_name", "nickname", "my_name"):
                if info.get(key): names.add(str(info[key]))
        except Exception:
            pass
        return names

    def sessions(self):
        result = []
        for item in self.wx.GetSession() or []:
            name = str(getattr(item, "name", "") or "").strip()
            if not name: continue
            result.append({
                "name": name,
                "content": str(getattr(item, "content", "") or ""),
                "time": str(getattr(item, "time", "") or ""),
                "isNew": bool(getattr(item, "isnew", False)),
                "newCount": int(getattr(item, "new_count", 0) or 0),
            })
        return result

    def fetch(self, limit=40):
        aliases = self.my_names()
        result = []
        for item in self.wx.GetAllMessage() or []:
            if isinstance(item, (tuple, list)):
                if len(item) < 2: continue
                sender, content, stamp = str(item[0]), str(item[1]), ""
                mine = sender in aliases or sender == "Self"
                kind = "Self" if mine else "Friend"
            else:
                kind = type(item).__name__
                sender = str(getattr(item, "sender", "") or "").strip()
                content = str(getattr(item, "content", "") or "")
                stamp = str(getattr(item, "time", "") or "")
                mine = kind.startswith("Self") or sender in aliases
            media_type = ""
            # wxauto4 has used both specialised classes (ImageMessage) and
            # generic Friend/Self message wrappers with a `type` attribute.
            # WeChat 4.x may also expose only the visible [图片] placeholder.
            # Accept all three representations so image bubbles are not
            # silently dropped before materialize() gets a chance to download.
            declared_type = str(getattr(item, "type", "") or "").strip().lower()
            visible_type = content.strip().lower().replace(" ", "")
            kind_lower = kind.lower()
            if (
                "imagemessage" in kind_lower
                or declared_type in {"image", "img", "picture", "photo"}
                or visible_type in {"[图片]", "图片", "[image]", "image"}
            ):
                media_type = "image"
            elif "videomessage" in kind_lower or declared_type in {"video", "movie"}:
                media_type = "video"
            elif "filemessage" in kind_lower or declared_type in {"file", "document", "attachment"}:
                media_type = "file"
            # wxauto may expose a file bubble as a generic message instead of
            # FileMessage.  The visible "未下载" marker is still enough to
            # identify it; keep the underlying message object so materialize()
            # can invoke its download method.
            if not media_type and ("未下载" in content or (content.startswith("文件") and "微信电脑版" in content)):
                media_type = "file"
            if not content and media_type:
                content = {"image": "[图片]", "video": "[视频]", "file": "[文件]"}[media_type]
            if not content or kind.startswith(("Sys", "Time", "Recall")): continue
            result.append({"direction": "out" if mine else "in", "sender": sender or ("我" if mine else "对方"),
                           "text": content, "wechatTime": stamp, "mediaType": media_type, "_message": item})
        return result[-max(1, int(limit)):]

    def materialize(self, row):
        """Download one newly detected media message into this app's private directory."""
        item = row.pop("_message", None)
        kind = row.get("mediaType") or ""
        if item is not None and kind == "image" and not hasattr(item, "download"):
            # Some WeChat message wrappers evaluate to False even while their
            # UI control is valid, so test explicitly against None.
            # Some WeChat 4.x builds expose an image bubble as a generic
            # FriendMessage. Re-wrap its UI control as ImageMessage so wxauto
            # can open and save the original picture.
            control = getattr(item, "control", None)
            parent = getattr(item, "parent", None)
            if control is not None and parent is not None:
                from wxauto4.msgs import FriendImageMessage, SelfImageMessage
                image_class = SelfImageMessage if row.get("direction") == "out" else FriendImageMessage
                item = image_class(control, parent)
        if not kind:
            return row
        if item is None:
            raise RuntimeError(f"{kind} message source object is missing")
        if not hasattr(item, "download"):
            details = f"type={type(item).__name__}, attrs={','.join(x for x in ('control','parent','content','type') if hasattr(item, x))}"
            raise RuntimeError(f"{kind} message has no download method: {details}")
        before = {
            p.resolve(): p.stat().st_mtime_ns
            for p in self.download_dir.rglob("*")
            if p.is_file()
        }
        if kind == "file":
            returned = item.download(dir_path=self.download_dir, timeout=45)
        else:
            returned = item.download()
        candidates = []
        if isinstance(returned, (str, Path)):
            candidates.append(Path(returned))
        elif isinstance(returned, dict):
            data = returned.get("data")
            if isinstance(data, (str, Path)): candidates.append(Path(data))
            elif isinstance(data, dict):
                candidates.extend(Path(v) for v in data.values() if isinstance(v, (str, Path)))
        else:
            # wxauto4's WxResponse is object-like in some releases.
            data = getattr(returned, "data", None)
            if isinstance(data, (str, Path)):
                candidates.append(Path(data))
            elif isinstance(data, dict):
                candidates.extend(Path(v) for v in data.values() if isinstance(v, (str, Path)))
        candidates.extend(
            p for p in self.download_dir.rglob("*")
            if p.is_file() and (
                p.resolve() not in before
                or p.stat().st_mtime_ns != before[p.resolve()]
            )
        )
        existing = [p.resolve() for p in candidates if p.exists() and p.is_file()]
        if not existing:
            raise RuntimeError(f"{kind} 下载后没有找到保存文件")
        saved = max(existing, key=lambda p: p.stat().st_mtime)
        row["mediaPath"] = str(saved)
        row["mediaName"] = saved.name
        return row

    def send(self, chat, text):
        self.select_chat(chat)
        before = self.fetch(100)
        count_before = sum(1 for row in before if row["direction"] == "out" and row["text"].strip() == text.strip())
        response = self.wx.SendMsg(text)
        # A focus change after SendMsg does not necessarily mean delivery
        # failed. Re-open the intended chat and verify there before retrying.
        last_error = None
        for attempt in range(3):
            time.sleep(0.8 + attempt * 0.7)
            try:
                self.select_chat(chat)
                after = self.fetch(100)
                count_after = sum(1 for row in after if row["direction"] == "out" and row["text"].strip() == text.strip())
                if count_after > count_before:
                    return True
            except Exception as exc:
                last_error = exc
        if bool(response):
            return True
        raise RuntimeError("微信记录中没有确认到完整的新回复" + (f"：{last_error}" if last_error else ""))

    def has_sent(self, chat, text, limit=100):
        self.select_chat(chat)
        wanted = text.strip()
        return any(row["direction"] == "out" and row["text"].strip() == wanted for row in self.fetch(limit))
