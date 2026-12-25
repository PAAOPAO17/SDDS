"""Hand control: serves the hand-tracking engine to the phone and does the PC side of copy / paste.
The camera picture never leaves the phone: only a copied picture and the key presses below reach the PC.
GET  /api/x/gesture                    -> {ready, busy, pct, error}
GET  /api/x/gesture/lib/<ver>/<file>   -> engine files (cached by the phone)
POST /api/x/gesture?act=setup          -> add the loader line to theme.js if missing, download the engine once (about 27 MB, checked against a fixed fingerprint)
POST /api/x/gesture?act=copy           body = picture  -> Windows clipboard
POST /api/x/gesture?act=keys           {k: copy|paste|left|right}"""
import hashlib, io, json, os, sys, tarfile, threading, time, types, urllib.parse, urllib.request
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
S = sys.modules.setdefault("_pd_gesture_state", types.SimpleNamespace(lock=threading.Lock(), busy=False, done=0, error=""))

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
// Hand control (pages/gesture.js): loaded on every page while it is switched on in Hand control. Its own page loads it by itself.
(function(){try{if(location.pathname!=="/x/gesture"&&JSON.parse(localStorage.pdHand||"{}").on){var s=document.createElement("script");s.src="/x/gesture.js";document.head.append(s)}}catch(e){}})();
"""
def _hook():
    """Every page loads theme.js, so hand control starts from there. Adds that one line to the theme.js already on this PC (never replaces it), after a backup."""
    f = ROOT / "theme.js"
    old = f.read_bytes()
    if b"/x/gesture.js" in old: return
    bk = ROOT / "backup"; bk.mkdir(exist_ok=True)
    (bk / f"theme.js.{int(time.time())}").write_bytes(old)
    tmp = ROOT / "theme.js.part"; tmp.write_bytes(old.rstrip() + b"\n" + HOOK.encode("utf-8")); os.replace(tmp, f)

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
        h.send('{"error":"unknown"}', code=400)
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
