"""The PC screen for Master Control on the other phone, also over slow mobile data. Only looks; the mouse goes through monitor.py.
GET /api/x/mcscreen                                     {"monitors": [...]}
GET /api/x/mcscreen?act=next&id=..&m=0&w=1600&bw=..     the next change of the picture. Waits up to 2 seconds for one
     id = one viewer: what it was sent is remembered, so that only the parts of the screen that changed are sent. After any answer that got
     lost the phone starts again with a new id. bw = how much arrives there, in bytes per second. floor=.. = never lower the quality below this step
The answer: 4 bytes length, JSON {"n", "w", "h", "wait", "r": [[x, y, w, h, bytes], ...], "why"}, then the pictures one after the other.
The phone asks for the next one when an answer has arrived, so pictures never queue up on the way: what comes is always the screen as it is now.
On a slow connection a change is first sent coarse and small, and made sharp as soon as the screen is still."""
import ctypes, io, json, struct, sys, threading, time, types
from urllib.parse import parse_qs, urlsplit
import cv2, numpy as np

ST = sys.modules.get("_mcscreen")                    # this file is read again for every call
if not ST:
    ST = types.ModuleType("_mcscreen"); ST.lock, ST.grab, ST.v, ST.last, ST.mons = threading.Lock(), threading.Lock(), {}, {}, (0, [])
    try: ctypes.windll.user32.SetProcessDPIAware()
    except Exception: pass
    sys.modules["_mcscreen"] = ST
T = 16                                               # the screen is compared in squares of this size
STEPS = ((1, 72), (1, 50), (.75, 45), (.5, 45), (.34, 40), (.25, 34))       # size and JPEG quality, from sharp to coarse
BPP = (.20, .13, .12, .13, .15, .15)                 # bytes for each pixel of the small picture, to begin with

class Dark(Exception): pass

def mons():
    if time.monotonic() - ST.mons[0] < 1 and ST.mons[1]: return ST.mons[1]
    from ctypes import wintypes as W
    out = []; P = ctypes.WINFUNCTYPE(ctypes.c_int, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)
    class MI(ctypes.Structure): _fields_ = [("cb", W.DWORD), ("rc", W.RECT), ("wk", W.RECT), ("fl", W.DWORD)]
    def cb(hm, hdc, rc, lp):
        i = MI(); i.cb = ctypes.sizeof(MI); ctypes.windll.user32.GetMonitorInfoW(W.HMONITOR(hm), ctypes.byref(i)); r = i.rc
        out.append({"l": r.left, "t": r.top, "r": r.right, "b": r.bottom, "primary": bool(i.fl & 1)}); return 1
    ctypes.windll.user32.EnumDisplayMonitors(None, None, P(cb), 0)
    out.sort(key=lambda m: (not m["primary"], m["l"], m["t"]))           # the same order as monitor.py
    for i, m in enumerate(out): m["i"] = i
    ST.mons = (time.monotonic(), out); return out

def shot(m):
    """That monitor as an array (blue, green, red). Only this one is read, not the whole desktop."""
    from ctypes import wintypes as W
    u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True); w, h = m["r"] - m["l"], m["b"] - m["t"]
    H = ctypes.c_void_p; I = ctypes.c_int
    u.GetDC.argtypes, u.GetDC.restype, u.ReleaseDC.argtypes = [H], H, [H, H]
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
    g.CreateDIBSection.argtypes, g.CreateDIBSection.restype = [H, H, W.UINT, ctypes.POINTER(H), H, W.DWORD], H
    g.SelectObject.argtypes, g.SelectObject.restype = [H, H], H; g.DeleteObject.argtypes = g.DeleteDC.argtypes = [H]
    g.BitBlt.argtypes, g.BitBlt.restype = [H, I, I, I, I, H, I, I, W.DWORD], W.BOOL
    dc = u.GetDC(None)
    if not dc: raise Dark
    mem = bmp = old = None
    try:
        mem = g.CreateCompatibleDC(dc); bits = H(); head = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0))
        bmp = g.CreateDIBSection(dc, head, 0, ctypes.byref(bits), None, 0)
        if not mem or not bmp: raise Dark
        old = g.SelectObject(mem, bmp)
        if not g.BitBlt(mem, 0, 0, w, h, dc, m["l"], m["t"], 0x40CC0020): raise Dark        # SRCCOPY | CAPTUREBLT. Refused while Windows is locked or asks for permission
        g.GdiFlush()
        return cv2.cvtColor(np.frombuffer((ctypes.c_char * (w * h * 4)).from_address(bits.value), np.uint8).reshape(h, w, 4), cv2.COLOR_BGRA2BGR)
    finally:
        if old: g.SelectObject(mem, old)
        if bmp: g.DeleteObject(bmp)
        if mem: g.DeleteDC(mem)
        u.ReleaseDC(None, dc)

def now(i, w):
    """The screen at that width, at most 25 ms old: two phones looking don't make twice the work."""
    with ST.grab:
        t, im = ST.last.get((i, w), (0, None))
        if im is None or time.monotonic() - t > .025:
            l = mons()
            if not l: raise Dark
            m = l[min(i, len(l) - 1)]; im = shot(m); W = min(w, im.shape[1]) // T * T; h = round(im.shape[0] * W / im.shape[1])
            if im.shape[1] != W: im = cv2.resize(im, (W, h), interpolation=cv2.INTER_AREA)
            if len(ST.last) > 4: ST.last.clear()
            ST.last[i, w] = (time.monotonic(), im)
        return im

def tiles(a, b):
    """Which squares differ."""
    h, w = a.shape[:2]; d = cv2.absdiff(a, b).reshape(h, w * 3); d = cv2.threshold(d, 6, 1, cv2.THRESH_BINARY)[1]
    d = np.maximum.reduceat(d, np.arange(0, h, T), axis=0); return np.maximum.reduceat(d, np.arange(0, w * 3, T * 3), axis=1)

def boxes(mask, most=6):
    """A few rectangles around the squares that are set: [x, y, w, h] in squares."""
    k = cv2.dilate(mask, np.ones((3, 5), np.uint8)); n, _, st, _ = cv2.connectedComponentsWithStats(k, connectivity=8); out = []
    for x, y, w, h, _ in st[1:]:
        ys, xs = np.nonzero(mask[y:y + h, x:x + w]); out.append([int(x + xs.min()), int(y + ys.min()), int(x + xs.max() + 1), int(y + ys.max() + 1)])
    while len(out) > 1:                    # join what overlaps, and the nearest ones when there are too many
        best = None
        for i in range(len(out)):
            for j in range(i):
                a, b = out[i], out[j]; u = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]; area = lambda r: (r[2] - r[0]) * (r[3] - r[1]); c = area(u) - area(a) - area(b)
                if best is None or c < best[0]: best = (c, i, j, u)
        if best[0] > 0 and len(out) <= most: break
        _, i, j, u = best; out = [r for k, r in enumerate(out) if k not in (i, j)] + [u]
    return [[a, b, c - a, d - b] for a, b, c, d in out]

def pack(im, rs, step):
    s, q = STEPS[step]; h, w = im.shape[:2]; r, data = [], []
    for x, y, a, b in rs:
        x0, y0, x1, y1 = x * T, y * T, min(w, (x + a) * T), min(h, (y + b) * T); p = im[y0:y1, x0:x1]
        if s < 1: p = cv2.resize(p, (max(8, round((x1 - x0) * s)), max(8, round((y1 - y0) * s))), interpolation=cv2.INTER_AREA)
        d = cv2.imencode(".jpg", p, [cv2.IMWRITE_JPEG_QUALITY, q, cv2.IMWRITE_JPEG_OPTIMIZE, 1])[1].tobytes(); r.append([x0, y0, x1 - x0, y1 - y0, len(d)]); data.append(d)
    return r, data

class Viewer:
    def __init__(s): s.lock, s.used, s.key, s.ref, s.low, s.hot, s.n, s.bpp, s.busy, s.why, s.still, s.gone = threading.Lock(), 0, None, None, None, None, 0, list(BPP), 0, "", 0, False

def viewer(k):
    with ST.lock:
        t = time.monotonic()
        for i in [i for i, v in ST.v.items() if t - v.used > 20]: del ST.v[i]
        v = ST.v.setdefault(k, Viewer()); v.used = t; return v

def area(rs): return sum(a * b for _, _, a, b in rs) * T * T

def fit(v, px, budget, floor):
    """The sharpest step that fits."""
    for k, (s, _) in enumerate(STEPS[:floor + 1]):
        if px * s * s * v.bpp[k] <= budget: return k
    return floor

def change(v, im, bw, floor):
    """What to send now, or None."""
    t = time.monotonic(); room = max(6000, bw * .16); th, tw = -(-im.shape[0] // T), im.shape[1] // T
    if v.ref is None or v.ref.shape != im.shape: v.ref = None; mask = np.ones((th, tw), np.uint8); v.low = np.zeros((th, tw), np.uint8); v.hot = np.zeros((th, tw)); room *= 2.5
    else: mask = tiles(im, v.ref)
    r, d, size, sent = [], [], 0, []
    def cost(rs, step): return area(rs) * STEPS[step][0] ** 2
    def send(rs, step):
        nonlocal size
        a, b = pack(im, rs, step); n = sum(map(len, b)); px = cost(rs, step)
        if px > 20000: v.bpp[step] = v.bpp[step] * .5 + .5 * n / px
        return a, b, n
    soft = v.low.astype(bool) & (t - v.hot > .3) & (mask == 0)         # coarse, and not moving anymore
    if mask.any():
        rs = boxes(mask); mine = room * .7 if soft.any() else room; step = fit(v, area(rs), mine, floor); r, d, size = send(rs, step)
        while size > mine * 1.7 and step < floor: v.bpp[step] = size / max(1, cost(rs, step)); step = max(step + 1, fit(v, area(rs), mine, floor)); r, d, size = send(rs, step)
        sent = [(rs, step)]; v.still = t; v.hot[mask > 0] = t
    if soft.any() and room - size > 3000:                    # those again, sharp, a piece at a time
        most = max(8, int((room - size if size else max(12000, bw * .3)) / v.bpp[0] / T / T)); ys, xs = np.nonzero(soft); y = ys[0]; x = xs[0]; row = soft[y, x:]; w = int(np.argmin(row)) if not row.all() else len(row)
        w = min(w, max(8, int(most ** .5 * 2))); n = 1
        while n * w < most and y + n < th and soft[y + n, x:x + w].any(): n += 1
        rs = [[int(x), int(y), int(w), int(n)]]; a, b, k = send(rs, 0); r += a; d += b; size += k; sent.append((rs, 0))
    if not r: return None
    if v.ref is None: v.ref = im.copy()
    for rs, step in sent:
        for x, y, a, b in rs: v.ref[y * T:(y + b) * T, x * T:(x + a) * T] = im[y * T:(y + b) * T, x * T:(x + a) * T]; v.low[y:y + b, x:x + a] = step > 0
    v.busy = max(t, v.busy) + size / bw                     # the connection is full until then
    return r, d

def nxt(h, q):
    old = ST.v.get(q.get("was", ""))
    if old: old.gone = True                                 # the phone has given up on that one
    v = viewer(q.get("id", "")[:40]); bw = max(4000, min(5e7, float(q.get("bw", 125000)))); w = max(320, min(1920, int(q.get("w", 1600)))); i = max(0, int(q.get("m", 0))); floor = max(0, min(len(STEPS) - 1, int(q.get("floor", len(STEPS) - 1)))); gap = max(.02, min(1, float(q.get("gap", .033))))
    t0 = time.monotonic(); out, why, im = None, "", None
    with v.lock:                                            # the answers of one viewer go out in order
        if v.key != (i, w): v.key, v.ref = (i, w), None
        while not v.gone:
            t = time.monotonic()
            if v.busy - t > .02: time.sleep(min(v.busy - t, .5)); v.used = time.monotonic()
            try:
                im = now(i, w); why = "dark" if im[::24, ::24].max() < 4 else ""
                out = change(v, im, bw, floor)
            except Dark: why = "blocked"
            if out or why != v.why or v.gone or time.monotonic() - t0 > 2: break
            time.sleep(gap if time.monotonic() - v.still < 5 else max(gap, .08))
        v.why = why; v.busy = max(v.busy, time.monotonic() + gap); v.used = time.monotonic()
        r, d = out or ([], []); n = v.n; v.n += 1; shape = im.shape if im is not None else (0, 0)
    j = json.dumps({"n": n, "w": shape[1], "h": shape[0], "wait": round((time.monotonic() - t0) * 1000), "r": r, "why": why}).encode(); b = struct.pack("<I", len(j)) + j + b"".join(d)
    h.send_response(200); h.send_header("Content-Type", "application/octet-stream"); h.send_header("Content-Length", str(len(b))); h.send_header("Cache-Control", "no-store"); h.end_headers(); h.wfile.write(b)

def handle(h, method):
    host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
    if method != "GET" or host not in ("localhost", "127.0.0.1") or h.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"): return h.send('{"error":"refused"}', code=403)
    q = {k: v[0] for k, v in parse_qs(urlsplit(h.path).query).items()}
    try:
        if q.get("act") == "next": return nxt(h, q)
        h.send(json.dumps({"monitors": mons()}))
    except (ConnectionError, TimeoutError): h.close_connection = True
