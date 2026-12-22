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
    ori = ("flip" if b.get("mirror") else "") + str(rot)   # rotate/mirror in the scrcpy window (client side): safe, the camera itself is never flipped
    cmd = [exe, "--video-source=camera", f"--camera-facing={facing}", f"--camera-size={size}", f"--camera-fps={fps}", "--no-control", f"--window-title={TITLE}",
           "--audio-source=mic" if b.get("mic") else "--no-audio"]
    if b.get("compat"): cmd.append("--render-driver=software")   # helps OBS when its window capture shows black
    LOG.parent.mkdir(exist_ok=True)
    # option names differ between scrcpy versions: try the newest first, last try has no orientation at all
    tries = [[f"--display-orientation={ori}"], [f"--orientation={ori}"], []] if ori != "0" else [[]]
    for extra in tries:
        a = cmd + extra
        if _admin():   # a window started with admin rights is invisible to a normal OBS: start it through a limited-rights task, hidden
            full = 'cmd /c "' + subprocess.list2cmdline(a) + f' > "{LOG}" 2>&1"'
            vbs = ROOT / "cache" / "webcam_run.vbs"
            vbs.write_text('CreateObject("WScript.Shell").Run "' + full.replace('"', '""') + '", 0, False\r\n', encoding="ascii", errors="replace")
            nw = dict(capture_output=True, creationflags=NOWIN)
            subprocess.run(f'schtasks /create /tn PhoneDeckWebcam /tr "wscript.exe //B \\"{vbs}\\"" /sc once /st 23:59 /rl limited /f', **nw)
            subprocess.run("schtasks /run /tn PhoneDeckWebcam", **nw)
            import time
            for _ in range(24):
                time.sleep(0.5)
                if _running(): break
            time.sleep(2)
            if _running(): return {"ok": True}
        else:
            with open(LOG, "wb") as lf:
                pr = subprocess.Popen(a, stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN, env={**os.environ})
                try: pr.wait(3)        # still running after 3 s = started
                except subprocess.TimeoutExpired: return {"ok": True}
        if "orientation" not in _log().lower() and "unknown" not in _log().lower(): break   # a real failure, not just an unknown option
    return {"error": _log() or "scrcpy did not start"}

def _stop():
    subprocess.run(["taskkill", "/IM", "scrcpy.exe", "/F"], capture_output=True, creationflags=NOWIN)
    import time
    for _ in range(10):
        if not _running(): break
        time.sleep(0.3)
    time.sleep(1.2)   # the phone needs a moment to release the camera, starting at once is what crashed

def _restart(b):
    import time
    _stop()
    r = _start(b)
    for _ in range(2):   # camera still busy: wait and try again
        if "error" not in r: break
        _stop(); time.sleep(1.5); r = _start(b)
    return r

def _act(act, q, b):
    if act == "start": return _start(b)
    if act == "restart": return _restart(b)
    if act == "stop":
        _stop(); return {"ok": True}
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
