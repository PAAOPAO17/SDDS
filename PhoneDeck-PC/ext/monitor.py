"""Second monitor: streams one Windows display to the phone (MJPEG over the USB link) and turns phone touch into mouse input.
GET  ?act=list            -> monitors
GET  ?act=stream&m=1&w=720&q=65&fps=30
POST ?act=in  {k:"move|down|up|click|rclick|wheel", x:0..1, y:0..1, d:int}"""
import ctypes, io, json, time, urllib.parse

try: ctypes.windll.user32.SetProcessDPIAware()   # real pixels, not scaled ones
except Exception: pass

def _mons():
    """[{i,l,t,r,b,primary}] in virtual-desktop pixels, primary first."""
    from ctypes import wintypes
    out = []
    P = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    class MI(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("rc", wintypes.RECT), ("wk", wintypes.RECT), ("fl", wintypes.DWORD)]
    def cb(hm, hdc, rc, lp):
        mi = MI(); mi.cb = ctypes.sizeof(MI); ctypes.windll.user32.GetMonitorInfoW(hm, ctypes.byref(mi))
        r = mi.rc; out.append({"l": r.left, "t": r.top, "r": r.right, "b": r.bottom, "primary": bool(mi.fl & 1)})
        return 1
    ctypes.windll.user32.EnumDisplayMonitors(None, None, P(cb), 0)
    out.sort(key=lambda m: (not m["primary"], m["l"], m["t"]))
    for i, m in enumerate(out): m["i"] = i
    return out

def _pick(q):
    ms = _mons()
    if not ms: raise RuntimeError("No monitors found (Windows only)")
    if "m" in q: return ms[min(int(q["m"][0]), len(ms) - 1)]
    return ms[-1]                       # last = the virtual display if present, else the main screen (mirror)

def _grab(m):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=(m["l"], m["t"], m["r"], m["b"]), all_screens=True)

def _stream(h, q):
    m, w = _pick(q), int(q.get("w", ["900"])[0])
    quality, fps = int(q.get("q", ["65"])[0]), max(1, min(60, int(q.get("fps", ["30"])[0])))
    h.send_response(200)
    h.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    try:
        while True:
            t0 = time.time()
            im = _grab(m).convert("RGB")
            if im.width > w: im = im.resize((w, round(im.height * w / im.width)))
            b = io.BytesIO(); im.save(b, "JPEG", quality=quality)
            d = b.getvalue()
            h.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(d) + d + b"\r\n")
            h.wfile.flush()
            time.sleep(max(0, 1 / fps - (time.time() - t0)))
    except (BrokenPipeError, ConnectionError, OSError):
        pass

def _mouse(flag, data=0):
    ctypes.windll.user32.mouse_event(flag, 0, 0, data, 0)

def _input(h, q):
    n = int(h.headers.get("Content-Length") or 0)
    e = json.loads(h.rfile.read(n) or b"{}") if n else {}
    m, k = _pick(q), e.get("k")
    if "x" in e:
        x = m["l"] + int(max(0, min(1, float(e["x"]))) * (m["r"] - m["l"] - 1))
        y = m["t"] + int(max(0, min(1, float(e["y"]))) * (m["b"] - m["t"] - 1))
        ctypes.windll.user32.SetCursorPos(x, y)
    if k == "down": _mouse(2)
    elif k == "up": _mouse(4)
    elif k == "click": _mouse(2); _mouse(4)
    elif k == "rclick": _mouse(8); _mouse(16)
    elif k == "wheel": _mouse(0x800, int(e.get("d", 0)) & 0xFFFFFFFF)
    h.send('{"ok":true}')

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    act = q.get("act", ["list"])[0]
    try:
        if act == "stream": return _stream(h, q)
        if act == "in" and method == "POST": return _input(h, q)
        h.send(json.dumps({"monitors": _mons()}))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
