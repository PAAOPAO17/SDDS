"""Smoothness of the animations of the DECK window (its own copy, almost see-through and behind everything, closed again), to check a design on this PC. Captures only that window, presses nothing, saves nothing but the pictures.
GET /api/x/studiomotion?f=name.py   cache/name.py, or studio.py without f. """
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
T = time.perf_counter; rec = {}
an = studio.anim
def anim2(w, key, ms, step, done=None):
    L = []
    def st(p): t = T(); step(p); L.append((t, T() - t))
    rec[key] = L; an(w, key, ms, st, done)
studio.anim = anim2
studio.Shell.focus_displayof = lambda s: s
def ml(root, n=0):
    import psutil; me = psutil.Process()
    def wait(s):
        e = T()
        while T() - e < s: root.update(); time.sleep(.004)
    root.geometry("1280x800+20+20"); sh = [w for w in root.winfo_children() if isinstance(w, studio.Shell)][0]; wait(7); out = {}
    def rep(n):
        o = {}
        for k, L in rec.items():
            g = [round((b[0] - a[0]) * 1000) for a, b in zip(L, L[1:])]
            if g: o[k] = [len(g), "fps", round(1000 * len(g) / max(1, sum(g))), "max gap", max(g), "max step", round(max(x[1] for x in L) * 1000, 1)]
        out[n] = o
    for k in ("idle", "files", "conv", "feat", "logos", "look", "deck"): rec.clear(); sh.go(k); wait(1.1); rep(k)
    p = sh.pages["deck"]
    for n in (1, 2, 5): rec.clear(); p.hover(p.rects[n][4]); wait(.3); rep("hover%d" % n)
    rec.clear(); p.select(p.rects[2][4]); wait(.5); rep("select")
    root.after(0, lambda: None); c0 = me.cpu_times(); t0 = T()
    root.after(6000, root.quit); root.tk.mainloop(0); c1 = me.cpu_times(); out["cpu% with light"] = round((c1.user + c1.system - c0.user - c0.system) / (T() - t0) * 100, 1)
    studio.MOVE[0] = False; wait(.2); c0 = me.cpu_times(); t0 = T(); root.after(6000, root.quit); root.tk.mainloop(0); c1 = me.cpu_times(); out["cpu% without"] = round((c1.user + c1.system - c0.user - c0.system) / (T() - t0) * 100, 1)
    print(json.dumps(out)); sys.stdout.flush(); os._exit(0)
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
