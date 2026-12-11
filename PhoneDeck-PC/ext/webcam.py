"""Phone as a PC webcam. Uses scrcpy's camera mode (Android 12+) and OBS Virtual Camera, so no phone app update is needed.
GET  /api/x/webcam                   -> {scrcpy, obs, running, log}
POST /api/x/webcam?act=start         {facing:back|front, size:"1920x1080", fps:30, mic:bool}
POST /api/x/webcam?act=stop | obs | install&id=scrcpy|obs"""
import glob, json, os, shutil, subprocess, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "cache" / "webcam.log"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TITLE = "PhoneDeck webcam"
IDS = {"scrcpy": "Genymobile.scrcpy", "obs": "OBSProject.OBSStudio"}

def _scrcpy():
    p = shutil.which("scrcpy")
    if p: return p
    la, pf = os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")
    for pat in (str(ROOT / "scrcpy" / "scrcpy.exe"), la + r"\Microsoft\WinGet\Links\scrcpy.exe", la + r"\Microsoft\WinGet\Packages\Genymobile.scrcpy*\**\scrcpy.exe", pf + r"\scrcpy*\scrcpy.exe"):
        f = glob.glob(pat, recursive=True)
        if f: return f[0]

def _obs():
    for d in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
        p = Path(d) / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        if p.exists(): return str(p)

def _running():
    try: return "scrcpy.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq scrcpy.exe"], capture_output=True, text=True, creationflags=NOWIN).stdout
    except Exception: return False

def _admin():
    try:
        import ctypes; return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def _log():
    try: return (LOG.read_text(errors="replace").strip().splitlines() or [""])[-1][:200]
    except Exception: return ""

def _start(b):
    exe = _scrcpy()
    if not exe: return {"error": "scrcpy is not installed. Tap Install on step 1."}
    if _running(): return {"error": "Already running. Stop it first."}
    facing = b.get("facing") if b.get("facing") in ("back", "front") else "back"
    size = b.get("size") if b.get("size") in ("1920x1080", "1280x720", "640x480") else "1280x720"
    fps = int(b.get("fps") or 30) if str(b.get("fps") or 30) in ("15", "30", "60") else 30
    rot = b.get("rot") if str(b.get("rot")) in ("0", "90", "180", "270") else "0"
    ori = str(rot)   # no flip here: cameras crash on flipped capture, so mirror in OBS instead
    cmd = [exe, "--video-source=camera", f"--camera-facing={facing}", f"--camera-size={size}", f"--camera-fps={fps}", "--no-control", f"--window-title={TITLE}",
           "--audio-source=mic" if b.get("mic") else "--no-audio"]
    if b.get("compat"): cmd.append("--render-driver=software")   # helps OBS when its window capture shows black
    LOG.parent.mkdir(exist_ok=True)
    flags = ["--capture-orientation", "--display-orientation", "--orientation"]   # name differs between scrcpy versions
    if _admin():   # an elevated scrcpy window is invisible to a normal OBS, so start it with normal rights, hidden, through a tiny script
        full = 'cmd /c "' + subprocess.list2cmdline(cmd + [f"--capture-orientation=@{ori}"]) + f' > "{LOG}" 2>&1"'
        vbs = ROOT / "cache" / "webcam_run.vbs"
        vbs.write_text('CreateObject("WScript.Shell").Run "' + full.replace('"', '""') + '", 0, False\r\n', encoding="ascii", errors="replace")
        subprocess.Popen(f'runas /trustlevel:0x20000 "wscript.exe //B \\"{vbs}\\""', creationflags=NOWIN)
        import time
        for _ in range(20):
            time.sleep(0.5)
            if _running(): break
        time.sleep(2)
        return {"ok": True} if _running() else {"error": _log() or "scrcpy did not start"}
    for fl in flags:
        with open(LOG, "wb") as lf:
            pr = subprocess.Popen(cmd + ([f"{fl}={'@' if fl == '--capture-orientation' else ''}{ori}"] if fl else []), stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN, env={**os.environ})
            try: pr.wait(3)        # still running after 3 s = started
            except subprocess.TimeoutExpired: return {"ok": True}
        if fl and "orientation" not in LOG.read_text(errors="replace").lower(): break   # a real failure, not just an unknown option
    return {"error": (LOG.read_text(errors="replace").strip().splitlines() or ["scrcpy stopped"])[-1][:200]}

def _act(act, q, b):
    if act == "start": return _start(b)
    if act == "stop":
        subprocess.run(["taskkill", "/IM", "scrcpy.exe", "/F"], capture_output=True, creationflags=NOWIN)
        import time
        for _ in range(10):
            if not _running(): break
            time.sleep(0.3)
        return {"ok": True}
    if act == "obs":
        o = _obs()
        if not o: return {"error": "OBS Studio is not installed. Tap Install on step 2."}
        subprocess.Popen([o, "--startvirtualcam"], cwd=str(Path(o).parent)); return {"ok": True}
    if act == "install":
        i = IDS.get(q.get("id", [""])[0])
        if not i: return {"error": "unknown"}
        subprocess.Popen(["cmd", "/c", "start", "cmd", "/k", "winget", "install", "-e", "--id", i]); return {"ok": True}
    return {"scrcpy": bool(_scrcpy()), "obs": bool(_obs()), "running": _running(), "log": _log(), "admin": _admin()}

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    try:
        b = {}
        if method == "POST":
            n = int(h.headers.get("Content-Length") or 0)
            b = json.loads(h.rfile.read(n) or b"{}") if n else {}
        h.send(json.dumps(_act(q.get("act", [""])[0], q, b)))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
