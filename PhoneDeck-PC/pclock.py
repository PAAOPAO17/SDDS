"""PhoneDeck lock screen. "Lock PC" from the phone covers the PC with this screen; it opens only with the phone's
fingerprint / face (the phone shows an Unlock button) or the PC lock password set in Studio > Features.
Locking any other way (Win+L, sleep) is plain Windows and needs no PhoneDeck password.
While locked: Windows key, Alt+Tab, Alt+F4, Ctrl+Esc and Ctrl+Shift+Esc are swallowed, and Task Manager is disabled (even from Ctrl+Alt+Del).
shortcut: still a soft lock: Ctrl+Alt+Del's sign-out / restart and the power button work (they only end the lock, never reveal the desktop); use Windows' own lock for true security."""
import hashlib, hmac, json, os, subprocess, sys, time
from pathlib import Path
from paths import ROOT, DATA

ST, PW = DATA / "cache" / "pclock.json", DATA / "cache" / "lockpw.json"

def _read(p):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}

def _write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def locked():
    """On, and the lock screen is alive (it writes a heartbeat; a crashed screen or a reboot never leaves the phone stuck)."""
    s = _read(ST)
    on = bool(s.get("on")) and time.time() - max(s.get("hb", 0), s.get("t", 0)) < (6 if s.get("hb") else 12)
    if not on: _taskmgr(False)      # a crashed lock screen must never leave Task Manager disabled
    return on

TM = DATA / "cache" / "tmlock"      # marker: Task Manager was disabled by us (never undo the user's own policy)

def _taskmgr(off):
    if os.name != "nt" or (not off and not TM.exists()): return
    import winreg
    k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Policies\System")
    try:
        if off:
            try: mine = winreg.QueryValueEx(k, "DisableTaskMgr")[0] != 1
            except OSError: mine = True
            if mine: TM.parent.mkdir(parents=True, exist_ok=True); TM.write_text("1"); winreg.SetValueEx(k, "DisableTaskMgr", 0, winreg.REG_DWORD, 1)
        else:
            try: winreg.DeleteValue(k, "DisableTaskMgr")
            except OSError: pass
            TM.unlink(missing_ok=True)
    finally: winreg.CloseKey(k)

def _blocked(vk, alt, ctrl):
    """Keys that would leave the lock screen: Win keys, Alt+Tab / Alt+Esc / Alt+F4, Ctrl+Esc (Start) and Ctrl+Shift+Esc (Task Manager)."""
    return vk in (0x5B, 0x5C) or (alt and vk in (0x09, 0x1B, 0x73)) or (ctrl and vk == 0x1B)

def _keys(u):
    """Low-level keyboard hook; the Tk loop of this process pumps it. Returns the callback, which must stay referenced."""
    import ctypes
    from ctypes import wintypes
    H = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]; u.CallNextHookEx.restype = ctypes.c_ssize_t
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, H, ctypes.c_void_p, wintypes.DWORD]; u.SetWindowsHookExW.restype = ctypes.c_void_p
    def proc(n, w, l):
        if n == 0 and w in (0x100, 0x101, 0x104, 0x105):
            k = ctypes.cast(l, ctypes.POINTER(wintypes.DWORD * 3))[0]      # vkCode, scanCode, flags
            if _blocked(k[0], bool(k[2] & 0x20), u.GetAsyncKeyState(0x11) < 0): return 1
        return u.CallNextHookEx(None, n, w, l)
    cb = H(proc); u.SetWindowsHookExW(13, cb, ctypes.windll.kernel32.GetModuleHandleW(None), 0)
    return cb

def unlock(): _write(ST, {"on": False})

def _hash(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 120000).hex()

def has_password(): return bool(_read(PW).get("hash"))

def set_password(pw):
    if not pw: PW.unlink(missing_ok=True); return
    salt = os.urandom(16).hex(); _write(PW, {"salt": salt, "hash": _hash(pw, salt)})

def check_password(pw):
    d = _read(PW)
    return bool(d.get("hash")) and hmac.compare_digest(_hash(pw, d["salt"]), d["hash"])

def lock():
    if os.name != "nt": raise RuntimeError("Lock only works on Windows")
    if locked(): return
    _spawn()

def _spawn():
    _write(ST, {"on": True, "t": time.time()})
    exe = sys.executable.replace("python.exe", "pythonw.exe")
    subprocess.Popen([exe, str(ROOT / "pclock.py"), "--screen"], cwd=ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

def resume():
    """PhoneDeck just started: a PC that was locked comes back locked after a restart or a power-off.
    shortcut: the screen appears when PhoneDeck starts, a few seconds after the desktop; with no PC password only the phone opens it (a dead phone = delete cache/pclock.json from safe mode)."""
    if os.name == "nt" and _read(ST).get("on") and not locked(): _spawn()

def monitors(u):
    """[(x, y, w, h)] of every monitor, primary first; the lock box is centred on the primary one."""
    import ctypes
    from ctypes import wintypes
    out = []
    cb = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), ctypes.c_void_p)
    def f(m, d, rc, l): r = rc[0]; out.append((r.left, r.top, r.right - r.left, r.bottom - r.top)); return 1
    try: u.EnumDisplayMonitors(None, None, cb(f), 0)
    except Exception: pass
    if not out: return [tuple(u.GetSystemMetrics(i) for i in (76, 77, 78, 79))]
    out.sort(key=lambda m: (m[0], m[1]) != (0, 0))     # primary monitor sits at 0,0
    return out
def screen():
    import ctypes, tkinter as tk
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)     # real pixels, so centring is exact
    except Exception: pass
    u = ctypes.windll.user32
    mons = monitors(u); guard = _keys(u); _taskmgr(True)
    x, y, w, h = mons[0]
    r = tk.Tk(); r.overrideredirect(True); r.configure(bg="#05070b"); r.geometry(f"{w}x{h}{x:+d}{y:+d}"); r.attributes("-topmost", True)
    for mx, my, mw, mh in mons[1:]:      # other monitors: plain black cover
        t = tk.Toplevel(r); t.overrideredirect(True); t.configure(bg="#05070b"); t.geometry(f"{mw}x{mh}{mx:+d}{my:+d}"); t.attributes("-topmost", True)
    box = tk.Frame(r, bg="#05070b"); box.place(relx=.5, rely=.5, anchor="center")
    tk.Label(box, text="🔒", font=("Segoe UI Emoji", 54), bg="#05070b", fg="#e8ecf4").pack()
    tk.Label(box, text="PC locked", font=("Segoe UI", 26, "bold"), bg="#05070b", fg="#e8ecf4").pack(pady=(6, 4))
    tk.Label(box, text="Unlock with the fingerprint or face on your phone", font=("Segoe UI", 13), bg="#05070b", fg="#8b95a8").pack()
    msg = tk.StringVar()
    if has_password():
        e = tk.Entry(box, show="•", font=("Segoe UI", 15), width=22, justify="center", bg="#0f131b", fg="#e8ecf4", insertbackground="#e8ecf4", relief="flat")
        e.pack(pady=(26, 6), ipady=6)
        def go(_=None):
            if check_password(e.get()): unlock()
            else: e.delete(0, "end"); msg.set("Wrong password")
        e.bind("<Return>", go); e.focus_force()
    else:
        tk.Label(box, text="No password set: add one in PhoneDeck Studio > Features to unlock without the phone.", font=("Segoe UI", 10), bg="#05070b", fg="#566074").pack(pady=(26, 0))
    tk.Label(box, textvariable=msg, font=("Segoe UI", 11), bg="#05070b", fg="#f87171").pack()
    def tick():
        s = _read(ST)
        if not s.get("on"): return r.destroy()
        s["hb"] = time.time(); _write(ST, s)
        r.attributes("-topmost", True); r.lift()
        r.after(700, tick)
    tick()
    try: r.mainloop()
    finally: _taskmgr(False)
    unlock()

if __name__ == "__main__" and "--screen" in sys.argv: screen()
