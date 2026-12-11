"""Sound devices, like Windows' Sound settings: see every output (speakers, headphones) and input (microphone) device and make one the default.
GET ?act=list     POST ?act=set {id, flow: "out" | "in"}
The Windows calls run in a small helper process (this same file), so a COM problem can never take PhoneDeck down."""
import json, subprocess, sys, urllib.parse
from pathlib import Path

# ---------------------------------------------------------------- server side
def _helper(*args):
    if getattr(sys, "frozen", False): raise RuntimeError("This needs the source-code version of PhoneDeck (run install.bat once).")
    py = sys.executable.replace("pythonw.exe", "python.exe")
    r = subprocess.run([py, str(Path(__file__).resolve()), *args], capture_output=True, text=True, timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try: out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception: raise RuntimeError((r.stderr or r.stdout or "the audio helper failed").strip()[-220:])
    if out.get("error"): raise RuntimeError(out["error"])
    return out

def handle(h, method):
    act = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("act", ["list"])[0]
    try:
        if act == "set" and method == "POST":
            b = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)) or b"{}")
            if b.get("flow") not in ("out", "in") or not b.get("id"): return h.send('{"ok":false,"error":"bad request"}', code=400)
            _helper("set", b["flow"], b["id"])
        h.send(json.dumps({"ok": True, **_helper("list")}))
    except Exception as e:
        h.send(json.dumps({"ok": False, "error": str(e)}))

# ---------------------------------------------------------------- helper process (Windows only)
def _main(cmd, args):
    import ctypes
    from ctypes import POINTER, byref, c_long, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p, c_wchar_p
    class GUID(ctypes.Structure): _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]
    class KEY(ctypes.Structure): _fields_ = [("g", GUID), ("pid", c_ulong)]
    class PV(ctypes.Structure): _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("p", c_void_p), ("x", c_void_p)]
    ole = ctypes.windll.ole32; ole.CoInitializeEx(None, 0)
    def guid(s): g = GUID(); ole.IIDFromString(s, byref(g)); return g
    def fn(p, idx, *types):   # method `idx` of a COM object
        table = ctypes.cast(ctypes.cast(c_void_p(p), POINTER(c_void_p))[0], POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[idx])
    def ok(hr):
        if hr < 0: raise OSError("Windows audio error 0x%08X" % (hr & 0xFFFFFFFF))
    def create(clsid, iid):
        o = c_void_p(); ok(ole.CoCreateInstance(byref(guid(clsid)), None, 23, byref(guid(iid)), byref(o))); return o.value
    def dev_id(dev):
        p = c_void_p(); ok(fn(dev, 5, POINTER(c_void_p))(dev, byref(p))); s = c_wchar_p(p.value).value; ole.CoTaskMemFree(c_void_p(p.value)); return s
    def prop(store, fmt, pid):
        k = KEY(guid(fmt), pid); v = PV()
        if fn(store, 5, POINTER(KEY), POINTER(PV))(store, byref(k), byref(v)) < 0: return ""
        s = c_wchar_p(v.p).value if v.vt == 31 and v.p else ""; ole.PropVariantClear(byref(v)); return s or ""
    DEVICE = "{A45C254E-DF1C-4EFD-8020-67D146A850E0}"; IFACE = "{026E516E-B814-414B-83CD-856D6FEF4822}"
    if cmd == "list":
        enum = create("{BCDE0395-E52F-467C-8E3D-C4579291692E}", "{A95664D2-9614-4F35-A746-DE8DB63617E6}"); out = {"out": [], "in": []}
        for flow, name in ((0, "out"), (1, "in")):
            defs = set()
            for role in (0, 2):                       # console + communications defaults
                d = c_void_p()
                if fn(enum, 4, c_ulong, c_ulong, POINTER(c_void_p))(enum, flow, role, byref(d)) >= 0: defs.add(dev_id(d.value))
            coll = c_void_p(); ok(fn(enum, 3, c_ulong, c_ulong, POINTER(c_void_p))(enum, flow, 1, byref(coll)))     # 1 = active devices only
            n = c_uint(); ok(fn(coll.value, 3, POINTER(c_uint))(coll.value, byref(n)))
            for i in range(n.value):
                d = c_void_p(); ok(fn(coll.value, 4, c_uint, POINTER(c_void_p))(coll.value, i, byref(d)))
                st = c_void_p(); ok(fn(d.value, 4, c_ulong, POINTER(c_void_p))(d.value, 0, byref(st)))
                did = dev_id(d.value); full = prop(st.value, DEVICE, 14)
                out[name].append({"id": did, "name": prop(st.value, DEVICE, 2) or full, "sub": prop(st.value, IFACE, 2), "default": did in defs})
        print(json.dumps(out))
    elif cmd == "set":
        pc = create("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}", "{F8679F50-850A-41CF-9C72-430F290290C8}")      # IPolicyConfig (what Windows' own settings page uses)
        for role in (0, 1, 2): ok(fn(pc, 13, c_wchar_p, c_ulong)(pc, args[2], role))                           # SetDefaultEndpoint
        print(json.dumps({"ok": True}))

if __name__ == "__main__":
    try: _main(sys.argv[1], sys.argv[1:])
    except Exception as e: print(json.dumps({"error": str(e)}))
