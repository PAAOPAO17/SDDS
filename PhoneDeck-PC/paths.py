import os, sys
from pathlib import Path
# next to the .exe when packaged, otherwise next to the source files
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent   # the program (app/)
# Folder layout:  PhoneDeck/  PhoneDeck.bat, app/ (program), data/ (your buttons, layouts, icons, settings...), features/, phone/, backups/.
# An old flat folder (no "app" folder) keeps working as it is: the data simply stays next to the program.
NEW = ROOT.name.lower() == "app"
INSTALL = ROOT.parent if NEW else ROOT
DATA = INSTALL / "data" if NEW else ROOT
PHONE = INSTALL / "phone" if NEW else ROOT
BACKUPS = INSTALL / "backups" if NEW else ROOT / "backups"
DATA_NAMES = {"buttons.json", "buttons.json.bak", "widgets.json", "settings.json", "features.json", "logos.json", "trash_buttons.json", "tags.json", "voicemod.json",
              "studio_ui.txt", "phonedeck.log", "phonedeck-link.log", ".first_run_done", ".mute_to_knob", "icons", "wallpapers", "layouts", "backup", "cache", "tv", "pages", "ext", "plugins", "scrcpy"}

def where(rel):
    """Where a file that is named relative to the PhoneDeck folder lives: your data in data/, program files in app/."""
    return (DATA if str(rel).replace("\\", "/").split("/")[0] in DATA_NAMES else ROOT) / rel

def _first_run_files():
    if NEW:
        for d in (DATA, PHONE, BACKUPS): d.mkdir(parents=True, exist_ok=True)
        if not (DATA / "buttons.json").exists() and (ROOT / "buttons.default.json").exists():
            import shutil; shutil.copy(ROOT / "buttons.default.json", DATA / "buttons.json")
        d = ROOT / "defaults"                      # starter plugins shipped with the program
        if d.is_dir():
            import shutil
            for p in d.rglob("*"):
                t = DATA / p.relative_to(d)
                if p.is_file() and not t.exists(): t.parent.mkdir(parents=True, exist_ok=True); shutil.copy(p, t)
_first_run_files()

def is_admin():
    try:
        import ctypes; return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def studio_cmd():
    if getattr(sys, "frozen", False): return [sys.executable, "--studio"]
    return [sys.executable.replace("python.exe", "pythonw.exe"), str(Path(__file__).parent / "tray.py"), "--studio"]

def studio_normal_rights():
    """Windows blocks drag & drop into an administrator window, so from an administrator PhoneDeck, Studio is started with normal rights through a
    scheduled task made here for this exact .exe / script. True when that worked."""
    import subprocess
    run = lambda c: subprocess.run(c, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    try:
        tr = subprocess.list2cmdline(studio_cmd()).replace('"', '\\"')
        return run(f'schtasks /create /tn PhoneDeckStudio /tr "{tr}" /sc once /st 23:59 /rl limited /f') == 0 and run("schtasks /run /tn PhoneDeckStudio") == 0
    except Exception: return False

def start_studio():
    import subprocess
    if is_admin() and studio_normal_rights(): return
    subprocess.Popen(studio_cmd() + ["--nolift"], cwd=ROOT)

_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"

def studio_login(on=None):
    """Open Studio (normal rights) every time Windows starts. on=None just reports; True/False sets it. Per-user Run key: no admin needed."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN, 0, winreg.KEY_ALL_ACCESS) as k:
        if on is True: winreg.SetValueEx(k, "PhoneDeckStudio", 0, winreg.REG_SZ, " ".join(f'"{c}"' for c in studio_cmd() + ["--nolift"]))
        elif on is False:
            try: winreg.DeleteValue(k, "PhoneDeckStudio")
            except OSError: pass
        try: winreg.QueryValueEx(k, "PhoneDeckStudio"); return True
        except OSError: return False

def studio_login_init():
    """First run of this version: switch it on once. The Appearance tab can switch it off, and that choice is kept."""
    import sync_api
    if os.name == "nt" and "studioLogin" not in sync_api.read():
        studio_login(True); sync_api.update({"studioLogin": True})
