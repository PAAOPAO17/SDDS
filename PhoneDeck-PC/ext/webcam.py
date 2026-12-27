"""Phone as a PC webcam. Uses scrcpy's camera mode (Android 12+) and OBS Virtual Camera, so no phone app update is needed.
GET  /api/x/webcam                   -> {scrcpy, obs, running, log}
GET  /api/x/webcam?act=cam           -> {hold}: the PC wants the phone camera, pages on the phone must let go of it
POST /api/x/webcam?act=start         {facing:back|front, size:"1920x1080", fps:30, mic:bool}
POST /api/x/webcam?act=stop | obs | install&id=scrcpy|obs"""
import glob, json, os, re, shutil, subprocess, sys, threading, time, types, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "cache" / "webcam.log"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TITLE = "PhoneDeck webcam"
PKG = "com.phonedeck.app"
S = sys.modules.setdefault("pd_webcam_state", types.ModuleType("pd_webcam_state"))   # this file is re-read on every request, so what must be remembered lives here
if not hasattr(S, "lock"): S.lock, S.hold = threading.Lock(), 0.0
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

def _adb(*a, dev="", t=10):
    try: return subprocess.run([os.environ.get("ADB", "adb"), *(["-s", dev] if dev else []), *a], capture_output=True, timeout=t, creationflags=NOWIN).stdout.decode("utf-8", "replace")
    except Exception: return ""

def _dev():
    """The phone that runs PhoneDeck: scrcpy refuses to choose when a second phone is plugged in."""
    ds = re.findall(r"^(\S+)\tdevice\b", _adb("devices"), re.M)
    return next((d for d in ds if len(ds) > 1 and PKG in _adb("shell", "pm", "path", PKG, dev=d)), ds[0] if ds else "")

def _wait(test, secs):
    end = time.time() + secs
    while not test():
        if time.time() > end: return False
        time.sleep(0.4)
    return True

def _gone(dev):
    """An earlier scrcpy tidies up on the phone for some seconds and deletes its helper file: a new start in that time loses the file and dies with "Aborted"."""
    return _wait(lambda: not _adb("shell", "pgrep -f 'com.genymobile.scrcp[y]'", dev=dev).strip(), 10)

def _users(dev):
    """The apps that have a camera open right now."""
    m = re.search(r"Active Camera Clients:\s*\[(.*?)^\s*\]", _adb("shell", "dumpsys", "media.camera", dev=dev), re.S | re.M)
    return re.findall(r"Client Package Name: ([\w.]+)", m.group(1)) if m else []

def _start(b):
    exe = _scrcpy()
    if not exe: return {"error": "scrcpy is not installed. Tap Install on step 1."}
    if _running(): return {"error": "Already running. Stop it first."}
    if not S.lock.acquire(blocking=False): return {"error": "The camera is already starting."}
    dev, shut = "", False
    try:
        S.hold = time.time() + 60            # hand control and the preview on the phone see this and let go of the camera
        dev = _dev()
        if not dev: return {"error": "The phone is not connected. Plug in the USB cable and allow USB debugging."}
        for n in range(2):
            _gone(dev)
            if not _wait(lambda: PKG not in _users(dev), 6):      # it did not let go: close the app, that always frees the camera, and open it again below
                shut = True; _adb("shell", "am", "force-stop", PKG, dev=dev); _wait(lambda: PKG not in _users(dev), 4)
            r = _launch(exe, dev, b)
            if "error" not in r: return r
        u = _users(dev)
        if u: r["error"] = "The phone camera is in use by " + ("PhoneDeck" if PKG in u else u[0]) + ". Close it and try again."
        elif "Aborted" in _all(): r["error"] = "scrcpy crashed on the phone. Wait a few seconds and try again."
        return r
    finally:
        S.hold = 0.0
        if shut: _adb("shell", "am", "start", "-n", PKG + "/.DeckActivity", "--es", "url", "http://localhost:" + os.environ.get("PHONEDECK_PORT", "38765"), dev=dev)
        S.lock.release()

def _all():
    try: return LOG.read_text(errors="replace")
    except Exception: return ""

def _up(alive):
    """Wait until the picture is there or scrcpy has quit."""
    _wait(lambda: not alive() or "Texture:" in _all(), 8)
    return alive()

def _launch(exe, dev, b):
    facing = b.get("facing") if b.get("facing") in ("back", "front") else "back"
    size = b.get("size") if b.get("size") in ("1920x1080", "1280x720", "640x480") else "1280x720"
    fps = int(b.get("fps") or 30) if str(b.get("fps") or 30) in ("15", "30", "60") else 30
    rot = b.get("rot") if str(b.get("rot")) in ("0", "90", "180", "270") else "0"
    ori = ("flip" if b.get("mirror") else "") + str(rot)   # rotate/mirror in the scrcpy window (client side): safe, the camera itself is never flipped
    cmd = [exe, "-s", dev, "--video-source=camera", f"--camera-facing={facing}", f"--camera-size={size}", f"--camera-fps={fps}", "--no-control", f"--window-title={TITLE}",
           "--audio-source=mic" if b.get("mic") else "--no-audio"]
    if b.get("compat"): cmd.append("--render-driver=software")   # helps OBS when its window capture shows black
    LOG.parent.mkdir(exist_ok=True)
    # option names differ between scrcpy versions: try the newest first, last try has no orientation at all
    tries = [[f"--display-orientation={ori}"], [f"--orientation={ori}"], []] if ori != "0" else [[]]
    for n, extra in enumerate(tries):
        if n: _gone(dev)
        a = cmd + extra
        try: LOG.unlink()
        except OSError: pass
        if _admin():   # a window started with admin rights is invisible to a normal OBS: start it through a limited-rights task, hidden
            full = 'cmd /c "' + subprocess.list2cmdline(a) + f' > "{LOG}" 2>&1"'
            vbs = ROOT / "cache" / "webcam_run.vbs"
            vbs.write_text('CreateObject("WScript.Shell").Run "' + full.replace('"', '""') + '", 0, False\r\n', encoding="ascii", errors="replace")
            nw = dict(capture_output=True, creationflags=NOWIN)
            subprocess.run(f'schtasks /create /tn PhoneDeckWebcam /tr "wscript.exe //B \\"{vbs}\\"" /sc once /st 23:59 /rl limited /f', **nw)
            subprocess.run("schtasks /run /tn PhoneDeckWebcam", **nw)
            _wait(lambda: _running() or "ERROR" in _all(), 12)
            if _up(_running): return {"ok": True}
        else:
            with open(LOG, "wb") as lf:
                pr = subprocess.Popen(a, stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN, env={**os.environ})
            if _up(lambda: pr.poll() is None): return {"ok": True}
        if "orientation" not in _log().lower() and "unknown" not in _log().lower(): break   # a real failure, not just an unknown option
    return {"error": _log() or "scrcpy did not start"}

def _stop():
    subprocess.run(["taskkill", "/IM", "scrcpy.exe", "/F"], capture_output=True, creationflags=NOWIN)
    _wait(lambda: not _running(), 3)

def _restart(b):
    _stop()
    return _start(b)       # waits until the phone has let go of the camera and tries twice

def _act(act, q, b):
    if act == "cam": return {"hold": time.time() < S.hold}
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
    return {"scrcpy": bool(_scrcpy()), "obs": bool(_obs()), "running": _running(), "hold": time.time() < S.hold, "log": _log(), "admin": _admin()}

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
