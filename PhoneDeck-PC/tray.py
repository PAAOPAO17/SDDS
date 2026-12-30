"""PhoneDeck desktop app: runs the server in the background with a tray icon."""
import os, sys, threading
if getattr(sys, "frozen", False):   # packaged .exe: .py files dropped in the "code" folder next to it replace the built-in ones, so updates never need a rebuild
    from pathlib import Path as _P
    _code = _P(sys.executable).parent / "code"
    if _code.is_dir():
        import importlib.abc, importlib.util
        class _Over(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                f = _code / (name + ".py")
                return importlib.util.spec_from_file_location(name, f) if "." not in name and f.is_file() else None
        sys.meta_path.insert(0, _Over())
        if (_code / "tray.py").is_file() and not os.environ.get("PD_CODE"):   # even this file can be updated: run the newer copy instead
            os.environ["PD_CODE"] = "1"; import runpy; runpy.run_path(str(_code / "tray.py"), run_name="__main__"); sys.exit(0)
import pystray
from paths import ROOT, DATA, INSTALL
from make_icon import icon_img
import server

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
CMD = f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable.replace("python.exe", "pythonw.exe")}" "{os.path.abspath(__file__)}"'

def get_auto():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "PhoneDeck"); return True
    except OSError:
        return False

def set_auto(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on: winreg.SetValueEx(k, "PhoneDeck", 0, winreg.REG_SZ, CMD)
        else:
            try: winreg.DeleteValue(k, "PhoneDeck")
            except OSError: pass

def open_studio():
    from paths import start_studio
    start_studio()

def msg(text):
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, text, "PhoneDeck", 0x40)

_mutex = None
def already_running():
    """One PhoneDeck per user session: a named Windows mutex (held for the life of the process)."""
    import ctypes
    global _mutex
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "PhoneDeck-single-instance")
    return ctypes.windll.kernel32.GetLastError() == 183      # ERROR_ALREADY_EXISTS

def crash_log():
    """If the program ends with a memory error, cache/deck-crash.log says which code was running. The one before is kept."""
    global _crash
    try:
        import faulthandler, time
        f = DATA / "cache" / "deck-crash.log"; f.parent.mkdir(exist_ok=True)
        if f.exists() and "Fatal" in f.read_text(encoding="utf-8", errors="replace"): f.replace(f.with_name("deck-crash-before.log"))
        _crash = open(f, "w", encoding="utf-8"); _crash.write(time.strftime("PhoneDeck started %Y-%m-%d %H:%M:%S\n")); _crash.flush(); faulthandler.enable(_crash)
    except Exception: pass

def main():
    try:
        if already_running(): raise OSError
        crash_log()
        server.start(block=False)
    except OSError:
        msg("PhoneDeck is already running (look for its icon near the clock, click the ^ arrow).\n"
            "If it is stuck, end PhoneDeck / python / pythonw in Task Manager and start it again.")
        return
    try:
        import pclock; pclock.resume()      # locked before a restart / power-off: still locked
    except Exception: pass
    flag = DATA / ".first_run_done"
    if not flag.exists():            # start with Windows by default
        set_auto(True); flag.write_text("1")
        try:                         # a new PC: bring every feature in the features folder (buttons, pages, logos) in one go
            import features_api; features_api.install_all(ROOT / "features")
        except Exception: pass
    try:
        if get_auto(): set_auto(True)      # keep the startup entry pointing at the copy that is running now (not an old folder or old .exe)
    except Exception: pass
    menu = pystray.Menu(
        pystray.MenuItem("Open on phone", lambda i, it: threading.Thread(target=server.launch_phone, daemon=True).start()),
        pystray.MenuItem("Open DECK (layout && files)", lambda i, it: open_studio()),
        pystray.MenuItem("Open PhoneDeck folder", lambda i, it: os.startfile(INSTALL)),
        pystray.MenuItem("Restart PhoneDeck", lambda i, it: server.restart()),
        pystray.MenuItem("Start with Windows", lambda i, it: set_auto(not get_auto()), checked=lambda it: get_auto()),
        pystray.MenuItem("Quit (sleep phone)", lambda i, it: (server.sleep_phone(), i.stop())))
    icon = pystray.Icon("PhoneDeck", icon_img(64), "PhoneDeck", menu)
    try: import guard; guard.POP = icon.notify      # only real alerts pop up
    except Exception: pass
    icon.run()

if __name__ == "__main__":
    if "--diagnose" in sys.argv:
        import diagnose; diagnose.main(); sys.exit(0)
    if "--studio" in sys.argv:
        from paths import is_admin, studio_normal_rights
        if "--nolift" not in sys.argv and is_admin() and studio_normal_rights(): sys.exit(0)   # started as administrator (double-clicked exe...): reopen with normal rights so drag & drop works
        import studio
        studio.main()
        sys.exit(0)
    if "--after" in sys.argv:        # started by server.restart(): wait for the old copy to exit (it holds the single-instance lock)
        import time, psutil
        pid = int(sys.argv[sys.argv.index("--after") + 1])
        for _ in range(50):
            if not psutil.pid_exists(pid): break
            time.sleep(0.2)
    try:
        main()
    except Exception:
        import traceback
        log = traceback.format_exc()
        (DATA / "phonedeck.log").write_text(log, encoding="utf-8")
        msg("PhoneDeck crashed. Details saved to phonedeck.log in its folder:\n\n" + log[-600:])
