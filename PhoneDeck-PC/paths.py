import sys
from pathlib import Path
# next to the .exe when packaged, otherwise next to the source files
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

def start_studio():
    """Open Studio. Windows blocks drag & drop into an administrator window, so when PhoneDeck runs as administrator Studio is started through
    the normal-rights task that "Run as administrator.bat" creates."""
    import os, subprocess
    nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        import ctypes
        if os.name == "nt" and ctypes.windll.shell32.IsUserAnAdmin() and subprocess.run(["schtasks", "/run", "/tn", "PhoneDeckStudio"], capture_output=True, creationflags=nw).returncode == 0: return
    except Exception: pass
    if getattr(sys, "frozen", False): cmd = [sys.executable, "--studio"]
    else: cmd = [sys.executable.replace("python.exe", "pythonw.exe"), str(Path(__file__).parent / "tray.py"), "--studio"]
    subprocess.Popen(cmd, cwd=ROOT)
