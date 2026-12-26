"""Studio timing: opens a second, see-through copy of the Studio window behind everything, switches through its pages, measures how long each takes on this PC and closes it. Presses nothing and saves nothing.
GET /api/x/studiotime            measures studio.py        ?f=name.py  measures cache/name.py instead"""
import json, subprocess, sys, re
RUN = r'''
import sys, os, time, json, importlib.util
root_, file_ = sys.argv[1], sys.argv[2]; sys.path.insert(0, root_); os.chdir(root_)
T = time.perf_counter; t0 = T(); res = {}
import tkinter as tk
from tkinter import messagebox
for n in ("showerror", "showinfo", "showwarning", "askyesno"): setattr(messagebox, n, lambda *a, **k: False)
import paths; paths.studio_login_init = lambda: None
sp = importlib.util.spec_from_file_location("studio", file_); studio = importlib.util.module_from_spec(sp); sys.modules["studio"] = studio; sp.loader.exec_module(studio)

if len(sys.argv) > 4:      # what would the one-window rule do right now? (it only says so)
    import ctypes; u = ctypes.windll.user32; L = []
    for n in ("PostMessageW", "ShowWindow", "SetForegroundWindow"): setattr(u, n, (lambda n: lambda *a: L.append([n, getattr(a[0], "value", a[0])]))(n))
    print(json.dumps({"one": studio.one_window(), "did": L})); sys.stdout.flush(); os._exit(0)
studio.one_window = lambda: False; res["import"] = round((T() - t0) * 1000); slow = []
o = tk.CallWrapper.__call__
def cw(self, *a):
    t = T()
    try: return o(self, *a)
    finally:
        x = (T() - t) * 1000
        if x > 30: slow.append([round(x), getattr(self.func, "__qualname__", str(self.func))[:60]])
tk.CallWrapper.__call__ = cw
def see(root):
    root.attributes("-alpha", 0.0); root.lower()
def ml(root, n=0):
    res["window"] = round((T() - t0) * 1000); root.update(); res["shown"] = round((T() - t0) * 1000); sh = [w for w in root.winfo_children() if isinstance(w, studio.Shell)][0]
    def wait(s):
        e = T()
        while T() - e < s: root.update(); time.sleep(.005)
    def go(k):
        slow.clear(); t = T(); sh.go(k); a = T(); root.update_idletasks(); b = T(); root.update(); c = T(); wait(.6)
        return [round((a - t) * 1000), round((b - a) * 1000), round((c - b) * 1000), slow[:4]]
    if len(sys.argv) > 3: wait(float(sys.argv[3]))
    ks = list(sh.order); res["first"] = {k: go(k) for k in ks}; res["again"] = {k: go(k) for k in ks}; res["again2"] = {k: go(k) for k in ks}
    slow.clear(); wait(6); res["idle6s"] = slow[:12]
    def cnt(w): return 1 + sum(cnt(x) for x in w.winfo_children())
    res["widgets"] = {k: cnt(p) for k, p in sh.pages.items()}
    print(json.dumps(res)); sys.stdout.flush(); os._exit(0)
tk.Tk.mainloop = ml
g = tk.Tk.title
def title(self, *a):
    if a and not getattr(self, "_s", 0): self._s = 1; see(self)
    return g(self, *a)
tk.Tk.title = title; tk.Tk.wm_title = title
studio.main()
'''
def handle(h, method):
    from urllib.parse import urlparse, parse_qs
    from paths import ROOT
    q = parse_qs(urlparse(h.path).query); f = q.get("f", [""])[0]
    p = ROOT / "cache" / f if re.fullmatch(r"[\w-]+\.py", f) else ROOT / "studio.py"
    a = [sys.executable.replace("pythonw", "python"), "-c", RUN, str(ROOT), str(p)] + ([str(float(q["w"][0]))] if "w" in q else []) + (["0", "x"] if "one" in q else [])
    try:
        r = subprocess.run(a, capture_output=True, timeout=75, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); out = r.stdout.decode("utf-8", "replace").strip()
        h.send(out if out.startswith("{") else json.dumps({"out": out[-1500:], "err": r.stderr.decode("utf-8", "replace")[-2500:]}))
    except Exception as e: h.send(json.dumps({"err": repr(e)[-1500:]}))
