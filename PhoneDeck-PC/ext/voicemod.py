"""Voicemod on the deck: voices, soundboard and toggles as buttons, through Voicemod's Control API (local websocket, ws://localhost:59129/v1/),
plus a button that opens the Voicemod app itself. Needs Voicemod running (2.21.0.43+) and a free client key from Voicemod (paste it once on the page; kept in voicemod.json).
Plain-stdlib websocket client, so nothing to pip install.
GET  ?act=state | ?act=sounds | ?act=open     POST ?act=key {key} | ?act=do {a, p} | ?act=path {path}"""
import base64, ctypes, glob, json, os, socket, struct, time, urllib.parse, uuid
from pathlib import Path

CFG = Path(__file__).resolve().parent.parent / "voicemod.json"
PORTS = (59129, 20000, 39273, 42152, 43782, 46667, 35679, 37170, 38501, 33952, 30546)
DO = {"loadVoice", "selectRandomVoice", "toggleVoiceChanger", "toggleMuteMic", "toggleHearMyVoice", "toggleBackground", "playMeme", "stopAllMemeSounds"}

def _cfg():
    try: return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception: return {}

def _key(): return _cfg().get("key", "")

def _need(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: raise ConnectionError("closed")
        b += c
    return b

def _send(s, text, op=1):
    d = text.encode(); n = len(d); m = os.urandom(4)
    h = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
    s.sendall(h + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))

def _recv(s):
    msg = b""
    while True:
        b1, b2 = _need(s, 2); n = b2 & 127
        if n == 126: n = struct.unpack(">H", _need(s, 2))[0]
        elif n == 127: n = struct.unpack(">Q", _need(s, 8))[0]
        d = _need(s, n)
        op = b1 & 15
        if op == 8: raise ConnectionError("closed")
        if op == 9: _send(s, d.decode("latin1"), 10); continue
        msg += d
        if b1 & 0x80 and op != 9: return msg.decode("utf-8", "replace")

class Session:
    def __enter__(self):
        for p in PORTS:
            try:
                s = socket.create_connection(("127.0.0.1", p), timeout=1.5)
                s.settimeout(4)
                s.sendall(("GET /v1/ HTTP/1.1\r\nHost: localhost:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (p, base64.b64encode(os.urandom(16)).decode())).encode())
                buf = b""
                while b"\r\n\r\n" not in buf: buf += _need(s, 1)
                if b" 101 " not in buf.split(b"\r\n")[0]: s.close(); continue
                self.s = s; break
            except OSError: continue
        else: raise RuntimeError("Voicemod isn't running (or its Control API is off). Open the Voicemod app.")
        k = _key()
        if not k: raise PermissionError("need-key")
        r = self.call("registerClient", {"clientKey": k})
        st = (r.get("payload") or {}).get("status") or r.get("status") or {}
        if isinstance(st, dict) and st.get("code") not in (None, 200): raise PermissionError("bad-key")
        return self

    def __exit__(self, *a):
        try: self.s.close()
        except Exception: pass

    def call(self, action, payload=None):
        i = str(uuid.uuid4()); _send(self.s, json.dumps({"action": action, "id": i, "payload": payload or {}}))
        end = time.time() + 4
        while time.time() < end:                     # skip Voicemod's unrelated push events
            m = json.loads(_recv(self.s))
            if i in (m.get("id"), m.get("actionID")) or m.get("actionType") == action: return m
        raise TimeoutError(action)

def _obj(m): return m.get("actionObject") or m.get("payload") or {}

def _state():
    with Session() as v:
        o = _obj(v.call("getVoices"))
        st = {}
        for k, a in (("changer", "getVoiceChangerStatus"), ("mute", "getMuteMicStatus"), ("hear", "getHearMyselfStatus"), ("bg", "getBackgroundEffectStatus")):
            try: x = _obj(v.call(a)); st[k] = x.get("value") if isinstance(x, dict) else x
            except Exception: st[k] = None
        return {"voices": [{"id": x.get("id"), "name": x.get("friendlyName") or x.get("id"), "on": x.get("enabled", True)} for x in o.get("voices", [])],
                "current": o.get("currentVoice"), "favs": _favs(), **st}

def _favs():
    f = _cfg().get("favs") or {}
    return {"voices": [str(x) for x in f.get("voices", [])], "sounds": [str(x) for x in f.get("sounds", [])]}

def _body(h):
    n = int(h.headers.get("Content-Length") or 0)
    return json.loads(h.rfile.read(n) or b"{}") if n else {}

def _find():
    """Saved path > usual install folders > a Start-menu shortcut. Returns something os.startfile can open."""
    p = _cfg().get("path")
    if p and os.path.exists(p): return p
    roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for r in filter(None, roots):
        for pat in ("Voicemod*/*.exe", "Programs/Voicemod*/*.exe", "Voicemod*/*/*.exe"):
            for f in sorted(glob.glob(os.path.join(r, pat))):
                n = os.path.basename(f).lower()
                if "voicemod" in n and "unins" not in n and "update" not in n: return f
    for r in filter(None, [os.environ.get("ProgramData"), os.environ.get("APPDATA")]):
        for f in glob.glob(os.path.join(r, r"Microsoft\Windows\Start Menu\Programs\**\*Voicemod*.lnk"), recursive=True):
            if "uninstall" not in f.lower(): return f
    return None

def _focus():
    """Bring a visible Voicemod window to the front. True if there was one."""
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32; found = []
    def exe(hw):
        pid = wintypes.DWORD(); u.GetWindowThreadProcessId(hw, ctypes.byref(pid))
        h = k.OpenProcess(0x1000, False, pid.value)
        if not h: return ""
        buf, n = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)); k.CloseHandle(h); return buf.value.lower()
    P = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hw, lp):
        if u.IsWindowVisible(hw) and u.GetWindowTextLengthW(hw) and "voicemod" in os.path.basename(exe(hw)): found.append(hw)
        return True
    u.EnumWindows(P(cb), 0)
    for hw in found:
        u.ShowWindow(hw, 9); u.SetForegroundWindow(hw)      # 9 = restore
    return bool(found)

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query); act = q.get("act", ["state"])[0]
    try:
        if act == "key" and method == "POST":
            c = _cfg(); c["key"] = str(_body(h).get("key", "")).strip(); CFG.write_text(json.dumps(c), encoding="utf-8"); return h.send('{"ok":true}')
        if act == "favs" and method == "POST":      # the starred voices / sounds, kept on the PC so every device shows the same ones
            b = _body(h); c = _cfg(); c["favs"] = {k: [str(x) for x in (b.get(k) or [])][:200] for k in ("voices", "sounds")}
            CFG.write_text(json.dumps(c), encoding="utf-8"); return h.send('{"ok":true}')
        if act == "path" and method == "POST":
            p = str(_body(h).get("path", "")).strip().strip('"')
            if not os.path.exists(p): return h.send(json.dumps({"ok": False, "error": "That file does not exist."}))
            c = _cfg(); c["path"] = p; CFG.write_text(json.dumps(c), encoding="utf-8"); return h.send('{"ok":true}')
        if act == "open":
            if _focus(): return h.send('{"ok":true,"how":"focused"}')
            t = _find()
            if not t: return h.send(json.dumps({"ok": False, "need_path": True, "error": "Voicemod was not found. Paste the full path of VoicemodDesktop.exe."}))
            os.startfile(t); return h.send('{"ok":true,"how":"started"}')
        if act == "state": return h.send(json.dumps(_state()))
        if act == "sounds":
            with Session() as v:
                return h.send(json.dumps({"sounds": [{"name": x.get("Name"), "file": x.get("FileName")} for x in _obj(v.call("getMemes")).get("listOfMemes", [])]}))
        if act == "do" and method == "POST":
            b = _body(h)
            if b.get("a") not in DO: return h.send('{"error":"not allowed"}', code=400)
            p = b.get("p") or {}
            if b["a"] == "playMeme": p = {"FileName": str(p.get("FileName", "")), "IsKeyDown": True}
            with Session() as v: return h.send(json.dumps({"ok": True, "r": _obj(v.call(b["a"], p))}))
        h.send('{"error":"unknown"}', code=400)
    except PermissionError as e:
        h.send(json.dumps({"error": str(e)}), code=401)
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
