"""Pictures of the DECK window itself (its own copy, almost see-through and behind everything, closed again), to check a design on this PC. Captures only that window, presses nothing, saves nothing but the pictures.
GET /api/x/studioshot?f=name.py   cache/name.py, or studio.py without f. Pictures go to cache/shot-<page>.png"""
import json, subprocess, sys, re
RUN = r'''
import sys, os, time, json, importlib.util, ctypes
from ctypes import wintypes as wt
root_, file_ = sys.argv[1], sys.argv[2]; sys.path.insert(0, root_); os.chdir(root_)
import tkinter as tk
from tkinter import messagebox
for n in ("showerror", "showinfo", "showwarning", "askyesno"): setattr(messagebox, n, lambda *a, **k: False)
import paths; paths.studio_login_init = lambda: None
sp = importlib.util.spec_from_file_location("studio", file_); studio = importlib.util.module_from_spec(sp); sys.modules["studio"] = studio; sp.loader.exec_module(studio)
studio.one_window = lambda: False
def shot(root, name):
    from PIL import Image
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    for f, r, a in ((u.GetParent, wt.HWND, [wt.HWND]), (u.GetDC, wt.HDC, [wt.HWND]), (u.PrintWindow, wt.BOOL, [wt.HWND, wt.HDC, wt.UINT]), (u.ReleaseDC, ctypes.c_int, [wt.HWND, wt.HDC]), (g.CreateCompatibleDC, wt.HDC, [wt.HDC]), (g.CreateCompatibleBitmap, wt.HBITMAP, [wt.HDC, ctypes.c_int, ctypes.c_int]),
                    (g.SelectObject, wt.HGDIOBJ, [wt.HDC, wt.HGDIOBJ]), (g.GetDIBits, ctypes.c_int, [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]), (g.DeleteObject, wt.BOOL, [wt.HGDIOBJ]), (g.DeleteDC, wt.BOOL, [wt.HDC])): f.restype = r; f.argtypes = a
    h = u.GetParent(root.winfo_id()); r = wt.RECT(); u.GetWindowRect(wt.HWND(h), ctypes.byref(r)); w, H = r.right - r.left, r.bottom - r.top
    d = u.GetDC(h); m = g.CreateCompatibleDC(d); b = g.CreateCompatibleBitmap(d, w, H); g.SelectObject(m, b); u.PrintWindow(h, m, 2)
    import struct; bi = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -H, 1, 32, 0, 0, 0, 0, 0, 0) + b"\0" * 16); px = ctypes.create_string_buffer(w * H * 4); g.GetDIBits(m, b, 0, H, px, bi, 0)
    g.DeleteObject(b); g.DeleteDC(m); u.ReleaseDC(h, d); Image.frombuffer("RGB", (w, H), px.raw, "raw", "BGRX", 0, 1).save(os.path.join(root_, "cache", "shot-" + name + ".png"))
def ml(root, n=0):
    def wait(s):
        e = time.time()
        while time.time() - e < s: root.update(); time.sleep(.01)
    root.geometry("1280x800+20+20"); sh = [w for w in root.winfo_children() if isinstance(w, studio.Shell)][0]; wait(.8); out = []
    for k in sh.order:
        if k == "look": continue      # shows the wallpaper: private
        sh.go(k); wait(1.6 if k == "files" else .7); shot(root, k); out.append(k)
    p = sh.go("deck"); it = [b for b in p.cfg["buttons"] if (b.get("page") or "Main") == p.page]
    if it: p.select(it[0]); wait(.5); shot(root, "edit")
    try:
        import tempfile; d = tempfile.mkdtemp(); f = os.path.join(d, "Holiday video.mp4"); open(f, "wb").write(b"0" * 4820000); p = sh.go("conv"); p.add([f]); wait(.8); shot(root, "conv1")
        C = studio.converter(); w = studio.Wheel(root, 700, 400, "MP4", C.common(["a.mp4"]), lambda t: None, lambda: None); w.left = lambda: None; wait(.4); q = root.winfo_id
        class V: winfo_id = lambda s: w.winfo_id()
        w.attributes("-alpha", 0.01); wait(.3); out.append("wheel " + str(w.winfo_exists()))
    except Exception as e: out.append(repr(e))
    print(json.dumps({"ok": out, "scale": root.winfo_fpixels("1i") / 96, "fonts": "Segoe UI Semibold" in tk.font.families()})); sys.stdout.flush(); os._exit(0)
import tkinter.font
tk.Tk.mainloop = ml
g_ = tk.Tk.geometry
def geo(self, s=None): return g_(self, s if s is None or "+20+20" in s else "1280x800+20+20")
tk.Tk.geometry = geo
o_ = tk.Tk.title
def title(self, *a):
    if a and not getattr(self, "_s", 0): self._s = 1; self.attributes("-alpha", 0.01); self.lower()
    return o_(self, *a)
tk.Tk.title = title
studio.main()
'''
def handle(h, method):
    from urllib.parse import urlparse, parse_qs
    from paths import ROOT
    f = parse_qs(urlparse(h.path).query).get("f", [""])[0]; p = ROOT / "cache" / f if re.fullmatch(r"[\w-]+\.py", f) else ROOT / "studio.py"
    try:
        r = subprocess.run([sys.executable.replace("pythonw", "python"), "-c", RUN, str(ROOT), str(p)], capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); out = r.stdout.decode("utf-8", "replace").strip()
        h.send(out if out.startswith("{") else json.dumps({"out": out[-1500:], "err": r.stderr.decode("utf-8", "replace")[-2500:]}))
    except Exception as e: h.send(json.dumps({"err": repr(e)[-1500:]}))
