"""System (master) volume for the phone: GET ?act=get  ·  POST ?act=set {v:0-100} | ?act=mute {mute:true/false/null=toggle} | ?act=step {n:±presses}
Talks to Windows' own audio endpoint (no extra packages). If that ever fails it falls back to the keyboard volume keys."""
import ctypes, json, urllib.parse
from ctypes import POINTER, byref, c_float, c_int, c_long, c_ubyte, c_ulong, c_ushort, c_void_p

class GUID(ctypes.Structure):
    _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]

def _guid(s):
    g = GUID(); ctypes.windll.ole32.IIDFromString(s, byref(g)); return g

def _fn(p, idx, *types):   # call slot `idx` of a COM object's method table
    table = ctypes.cast(ctypes.cast(c_void_p(p), POINTER(c_void_p))[0], POINTER(c_void_p))
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[idx])

def _ok(hr):
    if hr < 0: raise OSError("audio endpoint error 0x%08X" % (hr & 0xFFFFFFFF))

class Endpoint:
    def __enter__(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        self.refs = []
        enum = c_void_p()
        _ok(ctypes.windll.ole32.CoCreateInstance(byref(_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 23,
                                                 byref(_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), byref(enum)))
        self.refs.append(enum.value); dev = c_void_p()
        _ok(_fn(enum.value, 4, c_ulong, c_ulong, POINTER(c_void_p))(enum.value, 0, 1, byref(dev)))      # default speakers
        self.refs.append(dev.value); ep = c_void_p()
        _ok(_fn(dev.value, 3, POINTER(GUID), c_ulong, c_void_p, POINTER(c_void_p))(dev.value, byref(_guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")), 23, None, byref(ep)))
        self.ep = ep.value; self.refs.append(self.ep)
        return self

    def __exit__(self, *a):
        for r in reversed(self.refs):
            try: _fn(r, 2)(r)          # Release
            except Exception: pass
        ctypes.windll.ole32.CoUninitialize()

    def level(self):
        x = c_float(); _ok(_fn(self.ep, 9, POINTER(c_float))(self.ep, byref(x))); return round(x.value * 100)
    def set_level(self, v): _ok(_fn(self.ep, 7, c_float, c_void_p)(self.ep, c_float(max(0, min(100, v)) / 100), None))
    def muted(self):
        x = c_int(); _ok(_fn(self.ep, 15, POINTER(c_int))(self.ep, byref(x))); return bool(x.value)
    def set_muted(self, m): _ok(_fn(self.ep, 14, c_int, c_void_p)(self.ep, int(bool(m)), None))

def _keys(vk, n):
    for _ in range(abs(n)):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0); ctypes.windll.user32.keybd_event(vk, 0, 2, 0)

def _body(h):
    n = int(h.headers.get("Content-Length") or 0)
    return json.loads(h.rfile.read(n) or b"{}") if n else {}

def handle(h, method):
    act = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("act", ["get"])[0]
    try:
        if act == "step":   # fallback: each key press is 2%
            n = int(_body(h).get("n", 0))
            if n == 0: _keys(0xAD, 1)          # n = 0 means "toggle mute"
            else: _keys(0xAF if n > 0 else 0xAE, min(abs(n), 50))
            return h.send('{"ok":true}')
        with Endpoint() as e:
            if method == "POST":
                b = _body(h)
                if act == "set": e.set_level(float(b.get("v", 0)))
                elif act == "mute": m = b.get("mute"); e.set_muted((not e.muted()) if m is None else bool(m))
            h.send(json.dumps({"ok": True, "v": e.level(), "mute": e.muted()}))
    except Exception as ex:   # no Windows audio API (or it failed): the page switches to key presses
        h.send(json.dumps({"ok": False, "error": str(ex)}))
