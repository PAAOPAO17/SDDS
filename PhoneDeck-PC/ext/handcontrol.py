"""Hand control: serves the hand-tracking engine to the phone and does the PC side of copy / paste.
The camera picture never leaves the phone: only a copied picture and the key presses below reach the PC.
GET  /api/x/handcontrol                    -> {ready, busy, pct, error}
GET  /api/x/handcontrol/lib/<ver>/<file>   -> engine files (cached by the phone)
POST /api/x/handcontrol?act=setup          -> add the loader line to theme.js if missing, download the engine once (about 27 MB, checked against a fixed fingerprint)
POST /api/x/handcontrol?act=copy           body = picture  -> Windows clipboard
POST /api/x/handcontrol?act=keys           {k: copy|paste|left|right}
POST /api/x/handcontrol?act=pc             what the hand does, for the PC: {s: light, k: hand shape, p: [x,y] 0..1, ev: [...], msg, vol}
Run directly (python handcontrol.py --overlay) it draws the light, the pointer ring and messages on the PC screen; it reads one JSON line per change."""
import hashlib, io, json, os, subprocess, sys, tarfile, threading, time, types, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VER = "1.5.0"
LIB = ROOT / "cache" / "gesture" / VER
ENGINE = ("https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-1.5.0.tgz", 19119284,
          "a7c5ae711487d0d68b30d8d725d8fd468f89b3573a80d37d22879cab57db1350")
MODEL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task", 7819105,
         "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1")
FILES = {"vision.js": ("package/vision_bundle.cjs", "text/javascript"),
         "wasm.js": ("package/wasm/vision_wasm_internal.js", "text/javascript"),
         "wasm.wasm": ("package/wasm/vision_wasm_internal.wasm", "application/wasm"),
         "hand.task": (None, "application/octet-stream")}
MAX = 60 * 1024 * 1024
# this file is re-read on every call, so the download state lives outside it
S = sys.modules.setdefault("_pd_handcontrol_state", types.SimpleNamespace(lock=threading.Lock(), busy=False, done=0, error="", pc=threading.Lock(), ov=None, ov_t=0.0, tap=(0.0, 0, 0)))

def _ready(): return all((LIB / n).is_file() for n in FILES)

def _get(src):
    url, size, sha = src
    buf = io.BytesIO()
    with urllib.request.urlopen(url, timeout=30) as r:
        while True:
            d = r.read(1 << 16)
            if not d: break
            buf.write(d); S.done += len(d)
            if buf.tell() > size: break
    data = buf.getvalue()
    if hashlib.sha256(data).hexdigest() != sha: raise RuntimeError("the download was damaged, try again")
    return data

def _put(name, data):
    tmp = LIB / (name + ".part"); tmp.write_bytes(data); os.replace(tmp, LIB / name)

def _download():
    try:
        LIB.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(_get(ENGINE)), mode="r:gz") as t:
            for name, (member, _) in FILES.items():
                if member: _put(name, t.extractfile(member).read())
        _put("hand.task", _get(MODEL))
    except Exception as e:
        S.error = f"Could not download the hand tracking files: {e}"
    finally:
        S.busy = False

HOOK = """
// Hand control (pages/handcontrol.js): loaded on every page while it is switched on in Hand control. Its own page loads it by itself.
(function(){try{if(location.pathname!=="/x/handcontrol"&&JSON.parse(localStorage.pdHand||"{}").on){var s=document.createElement("script");s.src="/x/handcontrol.js";document.head.append(s)}}catch(e){}})();
"""
def _hook():
    """Every page loads theme.js, so hand control starts from there. Adds that one line to the theme.js already on this PC (never replaces it), after a backup.
    The first version of hand control was called "gesture" and took the place of the Gesture volume feature: its line is swapped for the new one and its script removed."""
    f = ROOT / "theme.js"
    old = f.read_bytes()
    new = b"\n".join(l.replace(b"/x/gesture", b"/x/handcontrol").replace(b"pages/gesture.js", b"pages/handcontrol.js")
                     if b"/x/gesture.js" in l or b"(pages/gesture.js)" in l else l for l in old.split(b"\n"))
    if b"/x/handcontrol.js" not in new: new = new.rstrip() + b"\n" + HOOK.encode("utf-8")
    if new != old:
        bk = ROOT / "backup"; bk.mkdir(exist_ok=True)
        (bk / f"theme.js.{int(time.time())}").write_bytes(old)
        tmp = ROOT / "theme.js.part"; tmp.write_bytes(new); os.replace(tmp, f)
    left = ROOT / "pages" / "gesture.js"
    if left.is_file() and b"window.PDHand" in left.read_bytes(): left.unlink()

def _setup():
    with S.lock: _hook()
    with S.lock:
        if _ready() or S.busy: return
        S.busy, S.done, S.error = True, 0, ""
        threading.Thread(target=_download, daemon=True).start()

def _status():
    return {"ready": _ready(), "busy": S.busy, "pct": min(99, S.done * 100 // (ENGINE[1] + MODEL[1])), "error": S.error, "ver": VER}

def _file(h, name):
    if name not in FILES or not (LIB / name).is_file(): return h.send('{"error":"not found"}', code=404)
    data = (LIB / name).read_bytes()
    h.send_response(200)
    h.send_header("Content-Type", FILES[name][1])
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "public, max-age=31536000, immutable")   # the version is part of the address
    h.end_headers()
    h.wfile.write(data)

def _clipboard(data):
    """Put a picture on the Windows clipboard, as a bitmap (every program) and as PNG (keeps transparency)."""
    import ctypes
    from ctypes import wintypes as w
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    rgba = im.convert("RGBA")
    flat = Image.new("RGB", im.size, "white"); flat.paste(rgba, mask=rgba.getchannel("A"))
    bmp, png = io.BytesIO(), io.BytesIO()
    flat.save(bmp, "BMP"); rgba.save(png, "PNG")
    k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32", use_last_error=True)
    k.GlobalAlloc.argtypes, k.GlobalAlloc.restype = [w.UINT, ctypes.c_size_t], w.HGLOBAL
    k.GlobalLock.argtypes, k.GlobalLock.restype = [w.HGLOBAL], w.LPVOID
    k.GlobalUnlock.argtypes = k.GlobalFree.argtypes = [w.HGLOBAL]
    u.OpenClipboard.argtypes = [w.HWND]
    u.SetClipboardData.argtypes, u.SetClipboardData.restype = [w.UINT, w.HANDLE], w.HANDLE
    u.RegisterClipboardFormatW.argtypes, u.RegisterClipboardFormatW.restype = [w.LPCWSTR], w.UINT
    u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    u.CreateWindowExW.restype, u.DestroyWindow.argtypes = w.HWND, [w.HWND]
    own = u.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)   # Windows wants the clipboard to have an owner window
    for _ in range(20):                       # another program may be holding it for a moment
        if u.OpenClipboard(own): break
        time.sleep(0.05)
    else:
        u.DestroyWindow(own); raise RuntimeError("the PC clipboard is busy")
    try:
        u.EmptyClipboard()
        for fmt, d in ((8, bmp.getvalue()[14:]), (u.RegisterClipboardFormatW("PNG"), png.getvalue())):   # 8 = CF_DIB
            m = k.GlobalAlloc(2, len(d))
            if not m: raise RuntimeError("the picture is too big for the clipboard")
            ctypes.memmove(k.GlobalLock(m), d, len(d)); k.GlobalUnlock(m)
            if not u.SetClipboardData(fmt, m):
                k.GlobalFree(m); raise RuntimeError("Windows refused the picture")
    finally:
        u.CloseClipboard(); u.DestroyWindow(own)

KEYS = {"copy": (0x11, 0x43), "paste": (0x11, 0x56), "left": (0x25,), "right": (0x27,)}
def _keys(name):
    import ctypes
    ks, ev = KEYS[name], ctypes.windll.user32.keybd_event
    ext = lambda c: 1 if c in (0x25, 0x27) else 0
    for c in ks: ev(c, 0, ext(c), 0)
    for c in reversed(ks): ev(c, 0, ext(c) | 2, 0)

# ---------------------------------------------------------------- hand -> PC mouse and keyboard
BROWSERS = {"chrome.exe", "brave.exe", "msedge.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
FOLDERS = {"CabinetWClass", "Progman", "WorkerW"}
CONSOLES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "mintty"}      # Ctrl+C would stop what runs there

class Win:
    """The few Windows calls the gestures need."""
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w, self.u, self.k = ctypes, w, ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        u, k = self.u, self.k
        try: u.SetProcessDPIAware()
        except Exception: pass
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], w.HWND
        u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        u.GetForegroundWindow.restype = w.HWND
        u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.mouse_event.argtypes = [w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
        k.OpenProcess.argtypes, k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.CloseHandle.argtypes = [w.HANDLE]
    def px(self, p):                       # main screen
        W, H = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        return int(max(0.0, min(1.0, float(p[0]))) * (W - 1)), int(max(0.0, min(1.0, float(p[1]))) * (H - 1))
    def move(self, x, y): self.u.SetCursorPos(x, y)
    def click(self, right=False):
        for f in ((8, 16) if right else (2, 4)): self.u.mouse_event(f, 0, 0, 0, 0)
    def wheel(self, d): self.u.mouse_event(0x800, 0, 0, int(d) & 0xFFFFFFFF, 0)
    def key(self, *ks):
        for c in ks: self.u.keybd_event(c, 0, 1 if c in (0x25, 0x27) else 0, 0)
        for c in reversed(ks): self.u.keybd_event(c, 0, (1 if c in (0x25, 0x27) else 0) | 2, 0)
    def clip_no(self): return self.u.GetClipboardSequenceNumber()
    def dbl_s(self): return self.u.GetDoubleClickTime() / 1000
    def at(self, x, y):
        """(window class, program, is it in front) of the window at a point"""
        h = self.u.GetAncestor(self.u.WindowFromPoint(self.w.POINT(x, y)), 2)
        cls = self.c.create_unicode_buffer(128); self.u.GetClassNameW(h, cls, 128)
        pid, exe = self.w.DWORD(), ""
        self.u.GetWindowThreadProcessId(h, self.c.byref(pid))
        ph = self.k.OpenProcess(0x1000, False, pid.value)
        if ph:
            n, b = self.w.DWORD(1024), self.c.create_unicode_buffer(1024)
            if self.k.QueryFullProcessImageNameW(ph, 0, b, self.c.byref(n)): exe = os.path.basename(b.value).lower()
            self.k.CloseHandle(ph)
        return cls.value, exe, h == self.u.GetForegroundWindow()

def _changed(w, no, secs):
    end = time.time() + secs
    while time.time() < end:
        if w.clip_no() != no: return True
        time.sleep(0.03)
    return False

def _pc_copy(w, x, y):
    """Copy what the hand pinches. The clipboard counter says whether anything really was copied."""
    cls, exe, front = w.at(x, y); w.move(x, y); no = w.clip_no()
    if cls in CONSOLES: return False
    if exe in BROWSERS:                   # the picture under the pointer: right-click menu > Copy image (Y)
        w.click(right=True); time.sleep(0.35); w.key(0x59)
        if _changed(w, no, 0.9): return True
        w.key(0x1B); time.sleep(0.1)      # no picture there: close the menu, then try the selected text
    elif cls in FOLDERS or not front:
        w.click(); time.sleep(0.15)
    w.key(0x11, 0x43)
    return _changed(w, no, 0.6)

def _pc_event(w, e):
    t = e.get("t")
    if t == "wheel": w.wheel(max(-2400, min(2400, int(e.get("d", 0))))); return None
    if t == "key" and e.get("k") in ("left", "right"): w.key(*KEYS[e["k"]]); return None
    x, y = w.px(e["p"])
    if t == "tap":
        t0, lx, ly = S.tap; now = time.time()
        if now - t0 < 0.9 and abs(x - lx) + abs(y - ly) < 90:      # a second tap on the same spot = double click, even if it came a little late
            w.move(lx, ly); w.click()
            if now - t0 > w.dbl_s(): w.click()
            S.tap = (0.0, 0, 0)
        else: w.move(x, y); w.click(); S.tap = (now, x, y)
        return None
    if t == "copy": return {"copied": _pc_copy(w, x, y)}
    if t == "paste": w.move(x, y); w.click(); time.sleep(0.2); w.key(0x11, 0x56); return {"pasted": True}

def _pc(b):
    out = {"ok": True}
    with S.pc:
        _overlay({k: b[k] for k in ("s", "k", "msg", "vol") if k in b} | ({"tap": 1} if any(e.get("t") == "tap" for e in b.get("ev", [])) else {}))
        if b.get("p") or b.get("ev"):
            w = Win()
            for e in b.get("ev", [])[:20]: out.update(_pc_event(w, e) or {})
            if b.get("p") and not any(e.get("t") in ("tap", "copy", "paste") for e in b.get("ev", [])): w.move(*w.px(b["p"]))
    return out

def _overlay(m):
    """Send one change to the drawing process; start it when it is not there. Without it everything else still works."""
    if getattr(sys, "frozen", False): return
    p = S.ov
    if p is None or p.poll() is not None:
        if not m.get("s") or time.time() - S.ov_t < 5: return
        S.ov_t = time.time()
        exe = sys.executable
        try: p = S.ov = subprocess.Popen([exe, str(Path(__file__).resolve()), "--overlay"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError: S.ov = None; return
    try: p.stdin.write((json.dumps(m) + "\n").encode()); p.stdin.flush()
    except OSError: S.ov = None

def _draw():
    """The light in the top right corner, a ring around the mouse pointer while the hand points, and short messages. Clicks go straight through all of it."""
    import queue, tkinter as tk
    win = os.name == "nt"
    if win:
        import ctypes
        try: ctypes.windll.user32.SetProcessDPIAware()
        except Exception: pass
    KEY = "#010203"
    root = tk.Tk(); root.withdraw()
    W, H = root.winfo_screenwidth(), root.winfo_screenheight(); z = max(1.0, H / 1080)
    def pane(w, h):
        t = tk.Toplevel(root); t.withdraw(); t.overrideredirect(True); t.attributes("-topmost", True)
        if win: t.attributes("-transparentcolor", KEY)
        c = tk.Canvas(t, width=w, height=h, bg=KEY, highlightthickness=0, bd=0); c.pack(); t.update_idletasks()
        if win:
            u = ctypes.windll.user32; u.GetParent.restype = ctypes.c_void_p; u.GetParent.argtypes = [ctypes.c_void_p]
            u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]; u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
            hw = u.GetParent(t.winfo_id()) or t.winfo_id()
            u.SetWindowLongW(hw, -20, u.GetWindowLongW(hw, -20) | 0x80000 | 0x20 | 0x80 | 0x8000000)   # layered, click-through, no taskbar button, never takes focus
        return t, c
    d, r, bw, bh = int(16 * z), int(46 * z), int(420 * z), int(64 * z)
    lt, lc = pane(d + 8, d + 8); rt, rc = pane(r, r); bt, bc = pane(bw, bh)
    dot = lc.create_oval(4, 4, 4 + d, 4 + d, width=3)
    ring = rc.create_oval(4, 4, r - 4, r - 4, width=max(3, int(4 * z)), outline="#2f8bff")
    lt.geometry(f"+{W - d - int(20 * z)}+{int(10 * z)}"); bt.geometry(f"+{(W - bw) // 2}+{int(H * .82)}")
    q = queue.Queue()
    def read():
        for line in sys.stdin.buffer: q.put(line)
        q.put(None)
    threading.Thread(target=read, daemon=True).start()
    st = {"s": "", "k": "", "seen": time.time(), "msg": 0.0, "tap": 0.0}
    LOOK = {"on": ("#ffd21f", "#ffd21f"), "hand": ("#2f8bff", "#2f8bff"), "offhand": ("#2f8bff", KEY), "err": ("#e5484d", "#e5484d"), "watch": ("#8a8f9c", KEY)}
    show = lambda t, on: (t.deiconify(), t.lift()) if on and t.state() == "withdrawn" else t.withdraw() if not on and t.state() != "withdrawn" else None
    def say(text=None, vol=None):
        bc.delete("all"); bc.create_rectangle(0, 0, bw, bh, fill="#10131c", outline="#2f8bff", width=2)
        if vol is not None:
            bc.create_text(int(20 * z), bh // 2, text=f"Volume {vol}%", anchor="w", fill="#ffffff", font=("Segoe UI", 13, "bold"))
            a, b = int(170 * z), bw - int(20 * z)
            bc.create_rectangle(a, bh // 2 - 5, b, bh // 2 + 5, fill="#3a3f4d", outline=""); bc.create_rectangle(a, bh // 2 - 5, a + (b - a) * vol / 100, bh // 2 + 5, fill="#2f8bff", outline="")
        else: bc.create_text(bw // 2, bh // 2, text=text, width=bw - 30, justify="center", fill="#ffffff", font=("Segoe UI", 11, "bold"))
        st["msg"] = time.time() + (1.2 if vol is not None else 2.6); show(bt, True)
    def step():
        now = time.time()
        try:
            while True:
                line = q.get_nowait()
                if line is None: return root.destroy()
                m = json.loads(line); st["seen"] = now
                for k in ("s", "k"):
                    if k in m: st[k] = str(m[k])
                if m.get("tap"): st["tap"] = now + 0.18
                if m.get("vol") is not None: say(vol=max(0, min(100, int(m["vol"]))))
                elif m.get("msg"): say(str(m["msg"])[:160])
        except queue.Empty: pass
        quiet = now - st["seen"]
        if quiet > 20: return root.destroy()        # hand control is off or the phone is gone
        look = LOOK.get(st["s"]) if quiet < 4 else None
        if look: lc.itemconfig(dot, outline=look[0], fill=look[1])
        show(lt, bool(look))
        on = bool(look) and st["s"] == "hand" and st["k"] in ("point", "pinch", "two")
        if on:
            rc.itemconfig(ring, fill="#ffffff" if now < st["tap"] else "#2f8bff" if st["k"] == "pinch" else KEY, dash=(6, 4) if st["k"] == "two" else ())
            x, y = root.winfo_pointerxy(); rt.geometry(f"+{x - r // 2}+{y - r // 2}")
        show(rt, on)
        if now > st["msg"]: show(bt, False)
        root.after(16 if on else 60, step)
    step(); root.mainloop()

def _own(h):
    """Only PhoneDeck's own pages may press keys or fill the clipboard, not any website open on this PC."""
    o = h.headers.get("Origin")
    return not o or urllib.parse.urlparse(o).netloc == h.headers.get("Host")

def handle(h, method):
    u = urllib.parse.urlparse(h.path)
    parts = u.path.split("/")
    try:
        if method == "GET":
            if len(parts) == 7 and parts[4] == "lib": return _file(h, parts[6])
            return h.send(json.dumps(_status()))
        if not _own(h): return h.send('{"error":"not allowed"}', code=403)
        act = urllib.parse.parse_qs(u.query).get("act", [""])[0]
        n = int(h.headers.get("Content-Length") or 0)
        if n > MAX: return h.send('{"error":"That picture is too big"}', code=413)
        body = h.rfile.read(n) if n else b""
        if act == "setup": _setup(); return h.send(json.dumps(_status()))
        if act == "copy": _clipboard(body); return h.send('{"ok":true}')
        if act == "keys":
            k = json.loads(body or b"{}").get("k")
            if k not in KEYS: return h.send('{"error":"unknown key"}', code=400)
            _keys(k); return h.send('{"ok":true}')
        if act == "pc": return h.send(json.dumps(_pc(json.loads(body or b"{}"))))
        h.send('{"error":"unknown"}', code=400)
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)

if __name__ == "__main__" and "--overlay" in sys.argv: _draw()
