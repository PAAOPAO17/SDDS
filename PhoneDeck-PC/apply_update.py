"""Swaps the DECK program for a new version. Runs from a copy outside the program folder: apply_update.py <DECK folder> <new version> <old version>
data/ (buttons, layouts, pictures, settings) stays. Only the features that come with DECK are renewed in it, and if the new version does not start, everything goes back as it was."""
import json, os, shutil, subprocess, sys, threading, time, urllib.request
from pathlib import Path
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0); QUIET = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PORT = os.environ.get("PHONEDECK_PORT", "38765")

def try_out(new):
    """Load every part of the new version once, from its own folder."""
    app = Path(new) / "app"; used = Path(sys.executable).parent.parent / "app"; os.chdir(app)
    sys.path[:] = [str(app)] + [p for p in sys.path if os.path.normcase(os.path.abspath(p)) != os.path.normcase(str(used))]      # never fall back on a file of the version in use
    for p in app.rglob("*.py"): compile(p.read_bytes(), str(p), "exec")
    import server, studio, tray, updates_tab, updater
    for m in (server, studio, tray, updates_tab, updater):
        if Path(m.__file__).parent != app: raise SystemExit(3)

def running(root):
    """The ids of what runs from this folder: the background program, the DECK window and its adb. Nothing else is looked at."""
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32"); k.OpenProcess.restype = w.HANDLE; k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]; k.CloseHandle.argtypes = [w.HANDLE]
    ids = (w.DWORD * 8192)(); n = w.DWORD(); ctypes.WinDLL("psapi").EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(n)); base = os.path.normcase(str(root)) + os.sep; out = []
    for pid in ids[:n.value // 4]:
        h = pid and pid != os.getpid() and k.OpenProcess(0x1000, False, pid)      # only allowed to read its name
        if not h: continue
        b = ctypes.create_unicode_buffer(1024); z = w.DWORD(1024); ok = k.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(z)); k.CloseHandle(h); f = os.path.normcase(b.value)
        if ok and f.startswith(base) and os.path.basename(f) in ("python.exe", "pythonw.exe", "adb.exe", "deck.exe", "deck-watch.exe"): out.append(pid)
    return out

def stop(root):
    """Close them, and make sure they are gone."""
    for n in range(20):
        left = running(root)
        if not left: return
        for pid in left if n % 5 == 0 else ():
            try: os.kill(pid, 9)
            except OSError: pass
        time.sleep(.5)
    raise RuntimeError("DECK could not be closed. If it runs as administrator, quit it from its icon near the clock and try again.")

def move(a, b):
    """Rename a folder. Windows can hold on to one for a moment (virus scan, a program that is just closing)."""
    for n in range(40):
        try: os.replace(a, b); return
        except OSError:
            if n == 39: raise
            time.sleep(.5)

def read(p, d):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d

class Undo:
    """Remembers every file it changes in data/, so it can be put back."""
    def __init__(self, folder): self.f, self.old, self.made = folder, [], []
    def before(self, p):
        if p.exists():
            c = self.f / str(len(self.old)); c.parent.mkdir(parents=True, exist_ok=True); c.write_bytes(p.read_bytes()); self.old.append((c, p))
        else: p.parent.mkdir(parents=True, exist_ok=True); self.made.append(p)
    def back(self):
        for p in self.made: p.unlink(missing_ok=True)
        for c, p in reversed(self.old): p.write_bytes(c.read_bytes())
        self.old, self.made = [], []

def features(old, new, data, undo):
    """Renew the features that come with DECK, and add new ones with their button. A feature the person removed stays removed; their own add-ons and buttons stay as they are."""
    was, now = ({f["id"]: f for f in read(a / "defaults" / "features.json", [])} for a in (old, new))
    if not (data / "features.json").exists(): return []       # never opened: the first start puts everything in place
    reg = read(data / "features.json", None)
    if not isinstance(reg, list): reg = None                  # unreadable: leave the list alone, renew the files only
    have = {f["id"] for f in reg} if reg is not None else set(now)
    gone = {f for i, x in now.items() if i in was and i not in have for f in x.get("files", [])} - {f for i, x in now.items() if i in have for f in x.get("files", [])}
    d = new / "defaults"
    for sub in ("ext", "pages", "plugins"):
        for p in sorted((d / sub).rglob("*")) if (d / sub).is_dir() else ():
            rel = p.relative_to(d).as_posix(); t = data / rel
            if not p.is_file() or rel in gone or (t.is_file() and t.read_bytes() == p.read_bytes()): continue
            undo.before(t); shutil.copy(p, t)
    if reg is None: return []
    fresh = [f for i, f in now.items() if i not in was and i not in have]
    reg2 = [{**f, "files": now[f["id"]].get("files", []), "path": now[f["id"]].get("path", "")} if f["id"] in now else f for f in reg] + fresh
    if reg2 != reg: undo.before(data / "features.json"); (data / "features.json").write_text(json.dumps(reg2, indent=1, ensure_ascii=False), encoding="utf-8")
    cfg = read(data / "buttons.json", None); ids = {f["id"] for f in fresh}
    if ids and isinstance(cfg, dict) and isinstance(cfg.get("buttons"), list):
        taken = {b.get("id") for b in cfg["buttons"]}; add = [b for b in read(new / "buttons.default.json", {}).get("buttons", []) if b.get("feature") in ids and b["id"] not in taken]
        for b in add:
            i = (b.get("img") or "").lstrip("/")
            if i and (d / i).is_file() and not (data / i).exists(): undo.before(data / i); shutil.copy(d / i, data / i)
        if add: undo.before(data / "buttons.json"); cfg["buttons"] += add; (data / "buttons.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return [f["label"] for f in fresh]

def start(root, *a):
    return subprocess.Popen([str(root / "python" / "pythonw.exe"), str(root / "app" / "tray.py"), *a], cwd=root / "app", creationflags=NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0), **QUIET)

def healthy(version, proc, secs=60):
    """The new background program answers with the new version number, shows the deck, and is still there a few seconds later."""
    end = time.time() + secs; good = 0
    get = lambda p: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{PORT}{p}", timeout=5).read()
    while time.time() < end:
        if proc.poll() is not None: return False
        try: good = good + 1 if json.loads(get("/api/version"))["version"] == version and "buttons" in json.loads(get("/api/config")) else 0
        except Exception: good = 0
        if good >= 4: return True
        time.sleep(1)
    return False

def windows_list(version):
    """The version shown in Windows Settings > Apps."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DECK", 0, winreg.KEY_SET_VALUE) as k: winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
    except Exception: pass

def swap(root, version, was):
    app, old, new, data = root / "app", root / "update" / "old", root / "update" / "new" / "app", root / "data"
    undo = Undo(root / "update" / "undo"); res = {"ok": False, "version": version, "from": was}; swapped = stopped = False
    try:
        stop(root); stopped = True; shutil.rmtree(old, ignore_errors=True); move(app, old); swapped = True; move(new, app)
        res["added"] = features(old, app, data, undo)
        if not healthy(version, start(root)): raise RuntimeError("The new version did not start.")
        res["ok"] = True; windows_list(version)
    except Exception as e:
        res["error"] = str(e)[:300]
        if swapped:
            stop(root); undo.back()
            if app.exists(): shutil.rmtree(root / "update" / "bad", ignore_errors=True); move(app, root / "update" / "bad")
            move(old, app)
        if stopped or not running(root): start(root)
    data.mkdir(exist_ok=True); (data / "update-result.json").write_text(json.dumps(res), encoding="utf-8")
    start(root, "--studio", "--nolift")
    for n in ("old", "new", "bad", "undo"): shutil.rmtree(root / "update" / n, ignore_errors=True)
    return res

def main():
    root, version, was = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    try:
        import tkinter as tk
        w = tk.Tk(); w.title("DECK"); w.configure(bg="#12131c"); w.resizable(False, False); w.protocol("WM_DELETE_WINDOW", lambda: None)
        W, H = 380, 130; w.geometry(f"{W}x{H}+{(w.winfo_screenwidth() - W) // 2}+{(w.winfo_screenheight() - H) // 2}")
        tk.Label(w, text=f"Updating DECK to {version}", font=("Segoe UI Semibold", 13), bg="#12131c", fg="#e8e9f3").pack(pady=(32, 6)); tk.Label(w, text="DECK opens again by itself in a moment.", font=("Segoe UI", 10), bg="#12131c", fg="#9c9fb4").pack()
        try: w.iconbitmap(str(root / "icon.ico"))
        except tk.TclError: pass
    except Exception: return swap(root, version, was)
    t = threading.Thread(target=swap, args=(root, version, was)); t.start()
    def tick(): w.after(200, tick) if t.is_alive() else w.destroy()
    tick(); w.mainloop(); t.join()

if __name__ == "__main__":
    if sys.argv[1] == "--try": try_out(sys.argv[2])
    else: main()
