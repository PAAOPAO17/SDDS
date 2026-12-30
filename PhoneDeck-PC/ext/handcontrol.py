"""Eye + hand control: serves the eye and hand tracking engine to the phone and does the PC side of copy / paste.
The camera picture never leaves the phone: only a copied picture and the key presses below reach the PC.
GET  /api/x/handcontrol                    -> {ready, busy, pct, error}
GET  /api/x/handcontrol/lib/<ver>/<file>   -> engine files (cached by the phone)
GET  /api/x/handcontrol?act=eyes           -> newest eye measurements from the PC webcam (starts it; it stops by itself 8 s after the last call)
POST /api/x/handcontrol?act=webcam         -> one-time pip install of the webcam part
POST /api/x/handcontrol?act=setup          -> add the loader line to theme.js if missing, download the engine once (about 31 MB, checked against a fixed fingerprint)
POST /api/x/handcontrol?act=copy           body = picture  -> Windows clipboard
POST /api/x/handcontrol?act=keys           {k: copy|paste|left|right}
GET  /api/x/handcontrol?act=past           -> what the last calibrations taught (numbers, no pictures); POST the same to keep it
POST /api/x/handcontrol?act=pc             what the hand does, for the PC: {s: light, k: pointer look, p: [x,y] 0..1, ev: [...], msg, vol, cal: {x, y, msg, dark} | null}
Run directly (python handcontrol.py --overlay) it draws the light, the pointer ring and messages on the PC screen; it reads one JSON line per change."""
import hashlib, importlib, importlib.util, io, json, math, os, re, subprocess, sys, tarfile, threading, time, types, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VER = "1.5.0"
LIB = ROOT / "cache" / "gesture" / VER
ENGINE = ("https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-1.5.0.tgz", 19119284,
          "a7c5ae711487d0d68b30d8d725d8fd468f89b3573a80d37d22879cab57db1350")
MODEL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task", 7819105,
         "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1")
FACE = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task", 3758596,
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff")
# MobileGaze (ResNet-34, MIT licence, github.com/yakhyo/gaze-estimation): only for the webcam, and everything works without it, so it comes by itself in the background
GAZE = ("https://github.com/yakhyo/gaze-estimation/releases/download/weights/resnet34_gaze.onnx", 85491644,
        "c8e6b14f6095d2425241b9302aa663d9a23b7dfb9d43941352b718c91dc7f2cf")
FILES = {"vision.js": ("package/vision_bundle.cjs", "text/javascript"),
         "wasm.js": ("package/wasm/vision_wasm_internal.js", "text/javascript"),
         "wasm.wasm": ("package/wasm/vision_wasm_internal.wasm", "application/wasm"),
         "hand.task": (None, "application/octet-stream"),
         "face.task": (None, "application/octet-stream")}
MAX = 60 * 1024 * 1024
# this file is re-read on every call, so the download state lives outside it
S = sys.modules.setdefault("_pd_handcontrol_state", types.SimpleNamespace(lock=threading.Lock(), pc=threading.Lock()))
for _k, _v in dict(busy=False, done=0, error="", ov=None, ov_t=0.0, tap=(0.0, 0, 0), put=None, rest=0.0, cam=None, cam_t=0.0, cam_no=0.0, eyes={}, n=0, cam_msg="", pip="", src=None, dot=None, info=None, tgt=None, face=True, finder="", big="", big_t=0.0, fx=None).items():
    if not hasattr(S, _k): setattr(S, _k, _v)

def _fresh():
    """After an update the drawing and webcam programs of the old version may still run: they do not know the new messages, so replace them."""
    src = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if S.src == src: return
    with S.lock:
        if S.src == src: return
        for k in ("ov", "cam"):
            p = getattr(S, k); setattr(S, k, None)
            if p is not None and p.poll() is None:
                try: p.stdin.close()
                except OSError: pass
                try: p.wait(1)
                except subprocess.TimeoutExpired: p.kill()
        S.ov_t = S.cam_no = 0.0; S.src = src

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
        if not all((LIB / n).is_file() for n, (member, _) in FILES.items() if member):      # an update only fetches what is missing
            with tarfile.open(fileobj=io.BytesIO(_get(ENGINE)), mode="r:gz") as t:
                for name, (member, _) in FILES.items():
                    if member: _put(name, t.extractfile(member).read())
        for name, src in (("hand.task", MODEL), ("face.task", FACE)):
            if not (LIB / name).is_file(): _put(name, _get(src))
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

def _big():
    """The second gaze network, once, in the background."""
    if (LIB / "gaze.onnx").is_file(): S.big = ""; return
    if S.big or time.time() < S.big_t: return
    S.big = "Getting a second eye tracking network (82 MB), once"
    def run():
        try: _put("gaze.onnx", _get(GAZE))
        except Exception: S.big_t = time.time() + 600
        S.big = ""
    threading.Thread(target=run, daemon=True).start()

def _setup():
    with S.lock: _hook()
    with S.lock:
        if _ready() or S.busy: return
        S.busy, S.done, S.error = True, 0, ""
        threading.Thread(target=_download, daemon=True).start()

def _status():
    return {"ready": _ready(), "busy": S.busy, "pct": min(99, S.done * 100 // (ENGINE[1] + MODEL[1] + FACE[1])), "error": S.error, "ver": VER, "finder": S.finder, "target": S.tgt and [S.tgt[0], round(time.time() - S.tgt[1], 1)], "drawing": S.ov is not None and S.ov.poll() is None}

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

# ---------------------------------------------------------------- eyes + hand -> PC mouse and keyboard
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
    def move(self, x, y): self.u.SetCursorPos(x, y); S.put = self.pos()
    def pos(self):
        p = self.w.POINT(); self.u.GetCursorPos(self.c.byref(p)); return p.x, p.y
    def spot(self):
        x, y = self.pos(); W, H = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        return [x / W, y / H] if 0 <= x < W and 0 <= y < H else None
    def pressed(self): return bool(self.u.GetAsyncKeyState(1) & 1)      # left button pressed since the last call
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
    x, y = w.px(e["p"]) if e.get("p") and not _mouse_in_use(w) else w.pos()      # no eyes in view, or the real mouse just moved: act where the mouse pointer is
    if e.get("p") and e.get("eye") and not time.time() < S.rest: x, y = _snap(x, y)
    if t == "rtap": w.move(x, y); w.click(right=True); return None
    if t == "tap":
        t0, lx, ly = S.tap; now = time.time()
        if now - t0 < 0.9 and abs(x - lx) + abs(y - ly) < 160:      # a second tap on the same spot = double click, even if it came a little late
            w.move(lx, ly); w.click()
            if now - t0 > w.dbl_s(): w.click()
            S.tap = (0.0, 0, 0)
        else: w.move(x, y); w.click(); S.tap = (now, x, y)
        return None
    if t == "copy": return {"copied": _pc_copy(w, x, y)}
    if t == "paste": w.move(x, y); w.click(); time.sleep(0.2); w.key(0x11, 0x56); return {"pasted": True}

def _pc(b):
    if b.get("v") != 2: b = {"s": b.get("s", ""), "msg": "Hand control was updated. Close and reopen its page on the phone, then calibrate."}      # a page from before the update must not steer the mouse
    out = {"ok": True}
    with S.pc:
        if b.get("cal"): S.dot = None
        _overlay({k: b[k] for k in ("s", "k", "msg", "vol", "cal", "hint") if k in b} | ({"at": b["p"]} if b.get("fix") and b.get("p") else {}) | ({"tap": 1} if any(e.get("t") in ("tap", "rtap") for e in b.get("ev", [])) else {}))
        if b.get("fix"): out.update(_held(Win()))      # correcting with the mouse: the eyes only move the ring, the mouse stays yours
        elif S.fx: S.fx = None; w = Win(); w.pressed(); S.put = w.pos()
        if not b.get("fix") and (b.get("p") or b.get("ev")):
            w = Win(); mine = w.pressed()
            for e in b.get("ev", [])[:20]: out.update(_pc_event(w, e) or {})
            if b.get("p") and not b.get("ev") and not _mouse_in_use(w): w.move(*w.px(b["p"]))
            if mine and time.time() < S.rest and not b.get("ev"): out["click"] = w.spot()      # a click with the real mouse: the eyes were almost surely on that spot
            if b.get("ev"): w.pressed()
        if b.get("cal"): out["shown"] = _dot_shown(b["cal"])
    return out

def _held(w):
    """{spot: [x, y]} once, when the mouse was moved and then held still for 0.9 s."""
    p, now = w.pos(), time.time()
    if not S.fx: S.fx = [p, now, False]
    elif abs(p[0] - S.fx[0][0]) + abs(p[1] - S.fx[0][1]) > 6: S.fx = [p, now, True]
    elif S.fx[2] and now - S.fx[1] > 0.9: S.fx[2] = False; q = w.spot(); return {"spot": q} if q else {}
    return {}

def _mouse_in_use(w):
    """The real mouse always wins: when it moved by itself, the eyes let go of the pointer for a moment."""
    x, y = w.pos(); now = time.time()
    if S.put and abs(x - S.put[0]) + abs(y - S.put[1]) > 8: S.rest = now + 1.5; S.put = (x, y)
    return now < S.rest

def _overlay_read(p, S):
    for line in p.stdout:
        try: m = json.loads(line)
        except ValueError: continue
        if "finder" in m: S.finder = m["finder"]
        elif "tgt" in m:
            S.tgt = (m["tgt"], time.time())
            if "at" in m: S.finder = "ready, last looked at " + str(m["at"])
        else: S.dot = m

def _snap(x, y):
    """The eyes are a few centimetres off: act on the button or link that has the frame around it, when it is the one for this spot."""
    g = S.tgt
    if not g or not g[0] or time.time() - g[1] > 3: return x, y
    l, t, r, b, px, py = g[0]
    if abs(px - x) + abs(py - y) > 60: return x, y
    near = lambda v, a, c: (a + c) // 2 if c - a < 220 else int(max(a + 12, min(c - 12, v)))      # small things in the middle, big ones where you look
    return near(x, l, r), near(y, t, b)

def _dot_shown(c):
    """True once the drawing program has seen its own dot on the screen: a calibration without visible dots would teach nonsense."""
    end = time.time() + 1.2
    while time.time() < end:
        d = S.dot
        if d and d.get("x") == c.get("x") and d.get("y") == c.get("y"): return bool(d.get("ok"))
        time.sleep(0.02)
    return False

def _overlay(m):
    """Send one change to the drawing process; start it when it is not there. Without it everything else still works."""
    if getattr(sys, "frozen", False): return
    p = S.ov
    if p is None or p.poll() is not None:
        if not m.get("s") or time.time() - S.ov_t < 5: return
        S.ov_t = time.time()
        exe = sys.executable
        try: p = S.ov = subprocess.Popen([exe, str(Path(__file__).resolve()), "--overlay"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(ROOT / "cache" / "handcontrol-overlay.log", "wb"),
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError: S.ov = None; return
        threading.Thread(target=_overlay_read, args=(p, S), daemon=True).start()
    try: p.stdin.write((json.dumps(m) + "\n").encode()); p.stdin.flush()
    except OSError: S.ov = None

CLICKABLE = {50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50024, 50029, 50031, 50035}      # button, check box, combo box, text box, link, list / menu / tab / tree item, radio button, data item, split button, header item
PICTURE = 50006

def _nearest(ua, el, walker, req, x, y, z):
    """The button, link, item or picture closest to a point, up to about 2.5 cm away: [left, top, right, bottom] or None. Asks Windows (UI Automation) at rings around the point."""
    from ctypes.wintypes import POINT
    best, seen, end = None, set(), time.time() + 0.35
    for d in (0, 28, 56, 90):
        for i in range(1 if not d else 8):
            a = i * math.pi / 4 + (d == 56) * math.pi / 8
            if time.time() > end: return best and best[1]
            try: e = ua.ElementFromPointBuildCache(POINT(int(x + d * z * math.cos(a)), int(y + d * z * math.sin(a))), req)
            except Exception: continue
            if d == 0: _nearest.kind = getattr(e, "CachedControlType", 0) if e else -1
            for _ in range(4):
                if not e: break
                try: k, q, on = e.CachedControlType, e.CachedBoundingRectangle, e.CachedIsEnabled
                except Exception: break
                t = (q.left, q.top, q.right, q.bottom)
                if (k, t) in seen: break
                seen.add((k, t)); w, h = q.right - q.left, q.bottom - q.top
                if on and w > 3 and h > 3 and (k in CLICKABLE and w * h < 500000 * z * z or k == PICTURE and w > 60 and h > 60):
                    dx, dy = max(q.left - x, 0, x - q.right), max(q.top - y, 0, y - q.bottom); far = math.hypot(dx, dy)
                    if far <= 95 * z:
                        c = (far + (30 * z if k == PICTURE else 0), w * h)
                        if best is None or c < best[0]: best = (c, t)
                    if k in CLICKABLE: break
                try: e = walker.GetParentElementBuildCache(e, req)
                except Exception: break
        if best and best[0][0] <= d * z: break
    return best and best[1]

def _finder(ask, found, z):
    """Runs beside the drawing: ask() gives a point to look at or None, found(rect, x, y) takes the answer."""
    try:
        import comtypes, comtypes.client
        comtypes.CoInitialize(); comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        ua = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=U.IUIAutomation)
        req = ua.CreateCacheRequest()
        for p in (30001, 30003, 30010): req.AddProperty(p)              # place, kind, enabled
        walker = ua.ControlViewWalker; print('{"finder": "ready"}', flush=True)
    except Exception as e: print(json.dumps({"finder": str(e)[:200]}), flush=True); return
    while True:
        q = ask()
        if q:
            try: found(_nearest(ua, U, walker, req, *q, z), *q)
            except Exception as e: print(json.dumps({"finder": str(e)[:200]}), flush=True); time.sleep(1)
        time.sleep(0.03)

def _draw():
    import faulthandler; faulthandler.enable()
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
    look_at = {"now": None, "since": 0.0, "done": None, "t": 0.0, "rect": None, "at": None}      # where the pointer rests, and what is there
    def ask():
        p = look_at["now"]
        if p and time.time() - look_at["since"] > 0.12 and (look_at["done"] != p or time.time() - look_at["t"] > 1): look_at["done"], look_at["t"] = p, time.time(); return p
    def found(q, x, y):
        look_at["rect"], look_at["at"] = q, (x, y); print(json.dumps({"tgt": [*q, x, y] if q else None, "at": [x, y, getattr(_nearest, "kind", None)]}), flush=True)
    if win: threading.Thread(target=_finder, args=(ask, found, z), daemon=True).start()
    edge = [pane(4, 4) for _ in range(4)]                  # a blue frame around what a click will hit
    for _, c in edge: c.config(bg="#2f8bff")
    def frame(q):
        if not q or q[2] - q[0] < 4 or q[3] - q[1] < 4:
            for t, _ in edge: show(t, False)
            return
        l, t0, r0, b0 = max(0, q[0] - 5), max(0, q[1] - 5), min(W, q[2] + 5), min(H, q[3] + 5)
        for (t, c), (x, y, w, h) in zip(edge, ((l, t0, r0 - l, 4), (l, b0 - 4, r0 - l, 4), (l, t0, 4, b0 - t0), (r0 - 4, t0, 4, b0 - t0))):
            c.config(width=max(1, w), height=max(1, h)); t.geometry(f"{max(1, w)}x{max(1, h)}+{x}+{y}"); show(t, True)
    st = {"s": "", "k": "", "seen": time.time(), "msg": 0.0, "tap": 0.0, "cal": None, "at": None, "at_t": 0.0, "hint": None}
    ct = tk.Toplevel(root); ct.withdraw(); ct.overrideredirect(True); ct.attributes("-topmost", True); ct.geometry(f"{W}x{H}+0+0")
    if win: ct.attributes("-transparentcolor", KEY)
    cc = tk.Canvas(ct, width=W, height=H, bg=KEY, highlightthickness=0, bd=0); cc.pack()
    def seen(c, x, y, i):
        """Look at the real screen: is the dot there?"""
        if st["cal"] is not c: return
        try:
            from PIL import ImageGrab
            q = ImageGrab.grab(bbox=(x, y, x + 1, y + 1)).convert("RGB").getpixel((0, 0)); ok = sum(abs(a - b) for a, b in zip(q, (47, 139, 255))) < 120
        except Exception: ok = True      # the screen can't be read here
        if not ok and i < 5: ct.lift(); return root.after(120, seen, c, x, y, i + 1)
        try: print(json.dumps({"x": c["x"], "y": c["y"], "ok": ok}), flush=True)
        except OSError: pass
    def target(c):
        """Eye calibration: a dot to look at, on a dark screen or straight over the desktop."""
        st["cal"] = c; cc.delete("all")
        if not c: return show(ct, False)
        cc.config(bg="#0b0d14" if c.get("dark") else KEY)
        x, y = c["x"] * W, c["y"] * H
        big = cc.create_oval(0, 0, 1, 1, fill="#2f8bff", outline="#ffffff", width=3); cc.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#ffffff", outline="")
        def shrink(i=0):                 # it lands big and closes in on its middle: that pulls the eyes to the exact spot
            if st["cal"] is not c: return
            n = (42 - 26 * i / 14) * z; cc.coords(big, x - n, y - n, x + n, y + n)
            if i < 14: root.after(40, shrink, i + 1)
        shrink(); root.after(150, seen, c, int(x) + 9, int(y), 0)
        if c.get("msg"):
            ty = H * .62 if c["y"] < .6 else H * .36
            if not c.get("dark"): cc.create_rectangle(W / 2 - 330 * z, ty - 34 * z, W / 2 + 330 * z, ty + 34 * z, fill="#10131c", outline="#2f8bff", width=2)
            cc.create_text(W / 2, ty, text=str(c["msg"])[:200], width=620 * z, justify="center", fill="#ffffff", font=("Segoe UI", 15, "bold"))
        show(ct, True); ct.lift()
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
    hinted = [False]
    def step():
        now = time.time()
        try:
            while True:
                line = q.get_nowait()
                if line is None: return root.destroy()
                m = json.loads(line); st["seen"] = now
                for k in ("s", "k"):
                    if k in m: st[k] = str(m[k])
                if "cal" in m: target(m["cal"])
                if "at" in m: st["at"], st["at_t"] = m["at"], now
                if m.get("hint") != st["hint"] and ("hint" in m or st["hint"]): st["hint"] = m.get("hint"); st["msg"] = 0.0; hinted[0] = False
                if m.get("tap"): st["tap"] = now + 0.18
                if m.get("vol") is not None: say(vol=max(0, min(100, int(m["vol"]))))
                elif m.get("msg"): say(str(m["msg"])[:160])
        except queue.Empty: pass
        quiet = now - st["seen"]
        if quiet > 20: return root.destroy()        # hand control is off or the phone is gone
        if quiet > 4 and st["cal"]: target(None)
        look = LOOK.get(st["s"]) if quiet < 4 else None
        if look: lc.itemconfig(dot, outline=look[0], fill=look[1])
        show(lt, bool(look))
        on = bool(look) and not st["cal"] and (st["k"] == "eye" or st["s"] == "hand" and st["k"] in ("point", "pinch", "two"))
        if on:
            rc.itemconfig(ring, fill="#ffffff" if now < st["tap"] else "#2f8bff" if st["k"] == "pinch" else KEY, dash=(6, 4) if st["k"] == "two" else ())
            x, y = (int(max(0, min(1, st["at"][0])) * W), int(max(0, min(1, st["at"][1])) * H)) if st["hint"] and st["at"] else root.winfo_pointerxy(); rt.geometry(f"+{x - r // 2}+{y - r // 2}")
        show(rt, on)
        if on and st["k"] in ("eye", "pinch") and not st["hint"]:
            p, o = (x, y), look_at["now"]
            if not o or abs(o[0] - x) + abs(o[1] - y) > 14: look_at["now"], look_at["since"] = p, now
            box, a = look_at["rect"], look_at["at"]
            frame(box if box and a and abs(a[0] - x) + abs(a[1] - y) < 60 else None)
        elif look_at["now"]: look_at.update(now=None, rect=None, done=None); frame(None); print('{"tgt": null}', flush=True)
        if now > st["msg"]:
            if st["hint"] and quiet < 4:
                if not hinted[0]: say(st["hint"][:160]); st["msg"] = 0.0; hinted[0] = True
            else: show(bt, False)
        elif st["hint"]: hinted[0] = False
        root.after(16 if on else 60, step)
    step(); root.mainloop()

# ---------------------------------------------------------------- eyes through the PC webcam (its own process, so the server stays quick)
VIRTUAL = re.compile(r"obs|virtual|droidcam|iriun|camo|epoccam|ivcam", re.I)      # these carry the phone's or OBS's picture, not a webcam's

def _python():
    p = sys.executable
    return p[:-5] + ".exe" if p.lower().endswith("pythonw.exe") and os.path.exists(p[:-5] + ".exe") else p

def _eyes(face=True):
    now = time.time(); S.cam_t = now
    if face != S.face and S.cam is not None:
        S.face = face
        try: S.cam.stdin.write(b"1\n" if face else b"0\n"); S.cam.stdin.flush()
        except (OSError, ValueError): pass
    if S.pip: return {"on": False, "n": S.n, "msg": S.pip, "need": not S.pip.startswith("Installing")}
    if getattr(sys, "frozen", False): return {"on": False, "n": S.n, "msg": "The webcam needs the Python version of PhoneDeck."}
    p = S.cam
    if (p is None or p.poll() is not None) and now > S.cam_no:
        with S.lock:
            if S.cam is None or S.cam.poll() is not None:
                S.cam_no = now + 8
                importlib.invalidate_caches()
                if not all(importlib.util.find_spec(n) for n in ("mediapipe", "cv2")): return {"on": False, "n": S.n, "need": True, "msg": "The webcam part is not installed yet."}
                if not (LIB / "face.task").is_file(): return {"on": False, "n": S.n, "msg": "Getting the eye tracking files."}
                _big()
                S.cam_msg = "Opening the webcam"; S.face = True
                flags = (subprocess.CREATE_NO_WINDOW | 0x4000) if os.name == "nt" else 0       # no window, below normal priority
                S.cam = subprocess.Popen([_python(), str(Path(__file__).resolve()), "--eyes", str(LIB / "face.task")] + ([os.environ["PD_EYES_SOURCE"]] if os.environ.get("PD_EYES_SOURCE") else []),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
                threading.Thread(target=_eyes_read, args=(S.cam, S), daemon=True).start()
    e = S.eyes if now - S.eyes.get("t", 0) < 0.5 else {}
    return {"on": S.cam is not None and S.cam.poll() is None, "n": S.n, "f": e.get("f"), "h": e.get("h"), "hn": e.get("hn"), "msg": S.cam_msg, "info": S.info, "big": S.big}

def _eyes_read(p, S):
    threading.Thread(target=_eyes_stop, args=(p, S), daemon=True).start()
    for line in p.stdout:
        try: m = json.loads(line)
        except ValueError: continue
        if "msg" in m: S.cam_msg = m["msg"]
        elif "info" in m: S.info = m["info"]
        else: S.n += 1; S.eyes = {"f": m.get("f"), "h": m["h"] if "h" in m else S.eyes.get("h"), "hn": S.eyes.get("hn", 0) + ("h" in m), "t": time.time()}

def _eyes_stop(p, S):
    while p.poll() is None:
        time.sleep(1)
        if time.time() - S.cam_t > 8:
            try: p.stdin.close()
            except OSError: pass
            try: p.wait(3)
            except subprocess.TimeoutExpired: p.kill()

def _webcam_install():
    if S.pip.startswith("Installing"): return
    S.pip = "Installing the webcam part, this takes a few minutes"
    def run():
        try: r = subprocess.run([_python(), "-m", "pip", "install", "--disable-pip-version-check", "mediapipe", "pygrabber", "onnxruntime"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); err = "" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["unknown"])[-1][:160]
        except Exception as e: err = str(e)[:160]
        S.pip = "The install failed: " + err if err else ""; S.cam_no = 0.0
    threading.Thread(target=run, daemon=True).start()

def _measure(l, b, m, W, H):
    """The same 13 numbers as Gaze.features in handcontrol.js. l: landmarks, b: {name: score}, m: 4x4 head matrix (rows)"""
    def eye(a, c, i, u, d):
        q = lambda k: (l[k].x * W, l[k].y * H)
        (ax, ay), (cx, cy), (ix, iy), (ux, uy), (dx_, dy_) = q(a), q(c), q(i), q(u), q(d)
        dx, dy = cx - ax, cy - ay; w2 = dx * dx + dy * dy or 1e-9; px, py = ix - (ax + cx) / 2, iy - (ay + cy) / 2
        return (px * dx + py * dy) / w2, (py * dx - px * dy) / w2, math.hypot(ux - dx_, uy - dy_) / math.sqrt(w2)
    A, B = eye(33, 133, 468, 159, 145), eye(362, 263, 473, 386, 374); z = abs(m[2][3]) or 1.0
    return [A[0], B[0], A[1], B[1], (A[2] + B[2]) / 2, (b["eyeLookOutLeft"] - b["eyeLookInLeft"] + b["eyeLookInRight"] - b["eyeLookOutRight"]) / 2,
            (b["eyeLookUpLeft"] + b["eyeLookUpRight"] - b["eyeLookDownLeft"] - b["eyeLookDownRight"]) / 2,
            math.atan2(m[0][2], m[2][2]), math.asin(max(-1.0, min(1.0, -m[1][2]))), math.atan2(m[1][0], m[1][1]), m[0][3] / z, m[1][3] / z, math.log(z)]

def _watch_eyes(model, source=None):
    say = lambda **o: print(json.dumps(o), flush=True)
    import cv2, numpy as np, mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision
    cv2.setNumThreads(1)
    if source is None:
        names = []
        try:
            from pygrabber.dshow_graph import FilterGraph
            names = FilterGraph().get_input_devices()
        except Exception: pass
        idx = next((i for i, n in enumerate(names) if not VIRTUAL.search(n)), None if names else 0)
        if idx is None: say(msg="No webcam found."); return
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
    else: cap = cv2.VideoCapture(source)
    if not cap.isOpened(): say(msg="The webcam is missing or another program uses it (Gesture volume, a call)."); return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720); cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))      # last: Windows forgets it when the size changes, and without it many webcams give 10 pictures a second
    fmt = "".join(chr(int(cap.get(cv2.CAP_PROP_FOURCC)) >> 8 * i & 255) for i in range(4)); rd = 0.0
    lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(base_options=mpp.BaseOptions(model_asset_buffer=Path(model).read_bytes()), running_mode=vision.RunningMode.VIDEO,
         num_faces=1, output_face_blendshapes=True, output_facial_transformation_matrixes=True))
    hl = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(base_options=mpp.BaseOptions(model_asset_buffer=(Path(model).parent / "hand.task").read_bytes()), running_mode=vision.RunningMode.VIDEO,
         num_hands=2, min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.5))
    try: net, net2 = [cv2.dnn.readNetFromONNX(str(ROOT / "pages" / "handcontrol-gaze.onnx")) for _ in (0, 1)]
    except Exception: net = None
    big = Big(Path(model).parent / "gaze.onnx")
    want = [True]
    def orders():
        for l in sys.stdin.buffer: want[0] = l.strip() != b"0"
        os._exit(0)                      # nobody asks any more: free the camera
    threading.Thread(target=orders, daemon=True).start()
    say(msg=""); t0, ms, blink, bad, nxt = time.time(), 0, 0.0, 0, 0.0; gm = 1.0; cnt = turn = 0; since = t0; hand_t = 0.0; job = None
    from concurrent.futures import ThreadPoolExecutor
    pool, pool2 = ThreadPoolExecutor(1), ThreadPoolExecutor(1)
    while True:
        ok, f = cap.read()
        if not ok:
            if source is not None: cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            bad += 1
            if bad > 60: say(msg="The webcam was disconnected."); return
            time.sleep(0.03); continue
        bad, now = 0, time.time()
        if now < nxt: continue
        nxt = now + (0.03 if want[0] or now - hand_t < 2 else 0.12); H, W = f.shape[:2]; ms = max(ms + 1, int((now - t0) * 1000))
        light = float(f[::16, ::16].mean()); cnt += 1
        if light < 95:                   # dim room: brighten the shadows so the eyes stand out
            gm = 0.8 * gm + 0.2 * max(0.4, min(1.0, math.log(0.42) / math.log(max(light, 8.0) / 255)))
            f = cv2.LUT(f, (((np.arange(256) / 255.0) ** round(gm, 2)) * 255).astype("uint8"))
        else: gm = 1.0
        rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB); im = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb); out = {"f": None}; turn += 1
        if job is not None and job.done():
            q, job = job.result(), None
            if q.hand_landmarks:
                hand_t = now
                out["h"] = [[round(v, 4) for p in a for v in (p.x, p.y)] + [round(v, 4) for p in b for v in (p.x, p.y, p.z)] for a, b in zip(q.hand_landmarks, q.hand_world_landmarks)]
            else: out["h"] = []
        if job is None and (now - hand_t < 1.5 or turn % 3 == 0 or not want[0]): job = pool.submit(hl.detect_for_video, im, ms)      # beside the eyes, so both stay quick
        if want[0]:
            r = lm.detect_for_video(im, ms)
            if r.face_landmarks:
                b = {c.category_name: c.score for c in r.face_blendshapes[0]}
                if b["eyeBlinkLeft"] > 0.5 or b["eyeBlinkRight"] > 0.5: blink = now
                if now - blink >= 0.12:
                    l, m = r.face_landmarks[0], r.facial_transformation_matrixes[0]; v = _measure(l, b, m, W, H)
                    if net is not None:
                        side = pool2.submit(_mirror, cv2, np, net2, rgb, l, m, W, H); v += _network(cv2, np, net, rgb, l, m, W, H) + side.result(); v += big.see(rgb, l, W, H)
                    out["f"] = [round(float(x), 5) for x in v]
        if now - since > 2: say(info={"fps": round(cnt / (now - since), 1), "w": W, "h": H, "light": round(light), "ai": net is not None, "big": big.ms, "ms": round(1000 * (time.time() - now))}); cnt = 0; since = now
        say(**out)

def _network(cv2, np, net, rgb, l, m, W, H):
    """WebEyeTrack's gaze network (see README, MIT licence): a straightened strip with both eyes, the head direction and the head position go in; two guesses of the point on the screen and what led to them come out."""
    P = lambda i: np.array([l[i].x * W, l[i].y * H]); c = P(4)
    src = np.float32([q + np.array([0.4, 0.2]) * (q - c) for q in (P(103), P(150), P(379), P(332))])
    A = cv2.getPerspectiveTransform(src, np.float32([[0, 0], [0, 512], [512, 512], [512, 0]]))
    y = [float((A[1] @ [*P(i), 1]) / (A[2] @ [*P(i), 1])) for i in (151, 195)]
    k = 128 / max(8.0, y[1] - y[0]); strip = cv2.warpPerspective(rgb, np.array([[1, 0, 0], [0, k, -k * y[0]], [0, 0, 1.0]]) @ A, (512, 128), flags=cv2.INTER_LINEAR)
    a, b, g = math.asin(max(-1.0, min(1.0, -m[2][0]))), math.atan2(m[2][1], m[2][2]), math.atan2(m[1][0], m[0][0])
    hp, hy = -b, a; x0, y0, z0 = math.cos(hp) * math.sin(hy), math.sin(hp), -math.cos(hp) * math.cos(hy)
    e = m[:3, :3] @ np.array([0.0, 2.7, 3.7]) + m[:3, 3]           # between the eyes, in cm
    head = [math.cos(g) * x0 - math.sin(g) * y0, math.sin(g) * x0 + math.cos(g) * y0, z0, e[0], -e[1], -e[2] * W / (0.816 * H)]
    net.setInput(strip.astype(np.float32).transpose(2, 0, 1)[None] / 255, "image"); net.setInput(np.float32([head]), "head")
    return net.forward()[0].tolist()

def _mirror(cv2, np, net, rgb, l, m, W, H):
    """The same for the mirror image: what the network gets wrong to one side it then gets wrong to the other."""
    swap = {103: 332, 332: 103, 150: 379, 379: 150}; fl = {i: types.SimpleNamespace(x=1 - l[swap.get(i, i)].x, y=l[swap.get(i, i)].y) for i in (4, 103, 150, 379, 332, 151, 195)}
    J = np.diag([-1.0, 1, 1, 1]); return _network(cv2, np, net, np.ascontiguousarray(rgb[:, ::-1]), fl, J @ m @ J, W, H)

class Big:
    """MobileGaze: the direction of the gaze from the whole face. Slow, so it runs beside the rest and takes the picture and its mirror image in turn; the mean of the two cancels what it gets wrong to one side."""
    def __init__(self, path):
        self.path, self.run, self.busy, self.last, self.ms, self.turn, self.err = path, None, False, [None, None], None, 0, 0
        threading.Thread(target=self._load, daemon=True).start()
    def _load(self):
        while not self.path.is_file(): time.sleep(3)
        try:
            import onnxruntime as ort          # twice as quick, when it is there
            o = ort.SessionOptions(); o.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2)); s = ort.InferenceSession(str(self.path), o, providers=["CPUExecutionProvider"])
            self.run = lambda x: s.run(["yaw", "pitch"], {"input": x})
        except Exception:
            try:
                import cv2
                cv2.setNumThreads(max(1, min(4, (os.cpu_count() or 2) // 2))); n = cv2.dnn.readNetFromONNX(str(self.path))
                def go(x): n.setInput(x); return n.forward(["yaw", "pitch"])
                self.run = go
            except Exception: self.run = None
    def _job(self, face, mirror, t):
        try:
            import cv2, numpy as np
            t0 = time.time(); r = []
            x = ((cv2.resize(face[:, ::-1] if mirror else face, (448, 448)).astype(np.float32) / 255 - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)).astype(np.float32).transpose(2, 0, 1)[None]
            for o in self.run(x):
                e = np.exp(o[0] - o[0].max()); r.append(math.radians(float((e / e.sum() * np.arange(90)).sum()) * 4 - 180))
            if mirror: r[0] = -r[0]
            self.last[mirror] = (t, r); self.ms = round(1000 * (time.time() - t0)); self.err = 0
        except Exception:
            self.err += 1
            if self.err > 5: self.run = None
        self.busy = False
    def see(self, rgb, l, W, H):
        """[sideways, up and down] or [] when there is nothing fresh"""
        now = time.time()
        if self.run and not self.busy:
            X = [p.x * W for p in l]; Y = [p.y * H for p in l]; f = rgb[int(max(0, min(Y))):int(max(Y)), int(max(0, min(X))):int(max(X))]
            if f.size: self.busy = True; self.turn ^= 1; threading.Thread(target=self._job, args=(f.copy(), self.turn, now), daemon=True).start()
        a, b = self.last; keep = max(0.7, 3.5 * (self.ms or 0) / 1000)
        if not a or not b or now - min(a[0], b[0]) > keep: return []
        return [(p + q) / 2 for p, q in zip(a[1], b[1])]

def _own(h):
    """Only PhoneDeck's own pages may press keys or fill the clipboard, not any website open on this PC."""
    o = h.headers.get("Origin")
    return not o or urllib.parse.urlparse(o).netloc == h.headers.get("Host")

def handle(h, method):
    u = urllib.parse.urlparse(h.path)
    parts = u.path.split("/")
    try:
        _fresh()
        if method == "GET":
            if len(parts) == 7 and parts[4] == "lib": return _file(h, parts[6])
            if urllib.parse.parse_qs(u.query).get("act") == ["eyes"]:
                if not _own(h) or h.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"): return h.send('{"error":"not allowed"}', code=403)      # another website must not start the webcam
                return h.send(json.dumps(_eyes("face=0" not in u.query)))
            if urllib.parse.parse_qs(u.query).get("act") == ["past"]:
                if not _own(h) or h.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"): return h.send('{"error":"not allowed"}', code=403)
                a, b = ROOT / "cache" / "handcontrol-past.json", ROOT / "cache" / "handcontrol-calibration.json"
                return h.send(a.read_text("utf-8") if a.is_file() else '{"last":' + b.read_text("utf-8") + "}" if b.is_file() else '{"list":[]}')
            return h.send(json.dumps(_status()))
        if not _own(h): return h.send('{"error":"not allowed"}', code=403)
        act = urllib.parse.parse_qs(u.query).get("act", [""])[0]
        n = int(h.headers.get("Content-Length") or 0)
        if n > MAX: return h.send('{"error":"That picture is too big"}', code=413)
        body = h.rfile.read(n) if n else b""
        if act == "setup": _setup(); return h.send(json.dumps(_status()))
        if act == "cal":                 # the numbers of the last calibration (no pictures), to see how exact it is and to tune it
            json.loads(body); (ROOT / "cache" / "handcontrol-calibration.json").write_bytes(body); return h.send('{"ok":true}')
        if act == "past":                # the numbers of the last calibrations: each new one builds on them
            json.loads(body); t = ROOT / "cache" / "handcontrol-past.part"; t.write_bytes(body); os.replace(t, ROOT / "cache" / "handcontrol-past.json"); return h.send('{"ok":true}')
        if act == "webcam": _webcam_install(); return h.send('{"ok":true}')
        if act == "copy": _clipboard(body); return h.send('{"ok":true}')
        if act == "keys":
            k = json.loads(body or b"{}").get("k")
            if k not in KEYS: return h.send('{"error":"unknown key"}', code=400)
            _keys(k); return h.send('{"ok":true}')
        if act == "pc": return h.send(json.dumps(_pc(json.loads(body or b"{}"))))
        h.send('{"error":"unknown"}', code=400)
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)

if __name__ == "__main__":
    if "--overlay" in sys.argv:
        try: _draw()
        except Exception: import traceback; traceback.print_exc(); sys.stderr.flush()
        os._exit(0)                      # leave at once: a normal end waits for the thread that still reads stdin, and Python crashes on that
    elif "--eyes" in sys.argv:
        try: _watch_eyes(*sys.argv[sys.argv.index("--eyes") + 1:][:2])
        except Exception as e: print(json.dumps({"msg": "The webcam part stopped: " + str(e)[:120]}), flush=True)
