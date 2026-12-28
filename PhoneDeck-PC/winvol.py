"""Windows master volume / mute of the default speakers (no extra packages). Used so the phone speaker follows the PC volume."""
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


def level():
    """(0..1 audio-taper scalar, muted) of the default output, or (1.0, False) if Windows won't say."""
    try:
        with Endpoint() as e: return e.level() / 100, e.muted()
    except Exception: return 1.0, False
