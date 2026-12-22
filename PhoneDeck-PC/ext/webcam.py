"""Phone as a PC webcam. Uses scrcpy's camera mode (Android 12+) and OBS Virtual Camera, so no phone app update is needed.
GET  /api/x/webcam                   -> {scrcpy, obs, running, log}
POST /api/x/webcam?act=start         {facing:back|front, size:"1920x1080", fps:30, mic:bool}
POST /api/x/webcam?act=stop | obs | install&id=scrcpy|obs
POST /api/x/webcam?act=pstart {facing,size,fps} / pstop      -> test picture before starting: opens the camera in a small window
GET  /api/x/webcam?act=snap&w=480                            -> JPEG of that window (raw, as the phone sends it; the page rotates it)"""
import glob, json, os, shutil, subprocess, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "cache" / "webcam.log"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TITLE = "PhoneDeck webcam"
PV = "PhoneDeck camera preview"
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

def _pv_hwnd():
    """The preview window, if open (0 = none). Found by its title, so it also works after Studio restarts."""
    try:
        import ctypes
        f = ctypes.WinDLL("user32").FindWindowW; f.restype = ctypes.c_void_p
        return f(None, PV) or 0
    except Exception: return 0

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
    if _running():
        if not _pv_hwnd(): return {"error": "Already running. Stop it first."}
        _stop()   # only the preview is open: close it, the camera is needed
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

def _pstart(b):
    """Raw camera picture in a small always-on-top window (no rotation), so the page can show it and try rotations without restarting."""
    import time
    exe = _scrcpy()
    if not exe: return {"error": "scrcpy is not installed. Tap Install on step 1."}
    if _running(): _stop()
    facing = b.get("facing") if b.get("facing") in ("back", "front") else "back"
    size = b.get("size") if b.get("size") in ("1920x1080", "1280x720", "640x480") else "1280x720"
    fps = min(30, int(b.get("fps") or 30)) if str(b.get("fps") or 30) in ("15", "30", "60") else 30
    cmd = [exe, "--video-source=camera", f"--camera-facing={facing}", f"--camera-size={size}", f"--camera-fps={fps}", "--no-control", "--no-audio",
           "--always-on-top", f"--window-title={PV}"]
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "wb") as lf:
        pr = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN, env={**os.environ})
    for _ in range(60):   # up to 15 s for the window to open
        time.sleep(0.25)
        if _pv_hwnd(): return {"ok": True}
        if pr.poll() is not None: break
    _stop()
    return {"error": _log() or "The camera did not open. Close any app using the phone camera."}

def _pv_rect():
    """Screen rectangle of the preview window's picture (client area). Raises RuntimeError with a message for the page."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32")
    for n, a in (("IsIconic", [ctypes.c_void_p]), ("GetClientRect", [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]), ("ClientToScreen", [ctypes.c_void_p, ctypes.POINTER(wintypes.POINT)])):
        getattr(u, n).argtypes = a
    hw = _pv_hwnd()
    if not hw: raise RuntimeError("Opening the camera…")
    if u.IsIconic(hw): raise RuntimeError("The preview window is minimized on the PC")
    rc, pt = wintypes.RECT(), wintypes.POINT()
    u.GetClientRect(hw, ctypes.byref(rc)); u.ClientToScreen(hw, ctypes.byref(pt))
    if rc.right < 20 or rc.bottom < 20: raise RuntimeError("Opening the camera…")
    return pt.x, pt.y, pt.x + rc.right, pt.y + rc.bottom

def _grab(bb):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=bb, all_screens=True).convert("RGB")

def _snap(h, q):
    """One JPEG of the preview window. The screen is read, so the window must be visible: it is always on top."""
    import ctypes, io
    prev = sd = None
    try:   # real pixels for this request only, the rest of the program keeps its scaling
        sd = ctypes.WinDLL("user32").SetThreadDpiAwarenessContext
        sd.restype, sd.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        prev = sd(ctypes.c_void_p(-4))
    except Exception: pass
    try:
        try: bb = _pv_rect()
        except RuntimeError as e: return h.send(json.dumps({"error": str(e)}))
        im = _grab(bb)
        w = max(160, min(960, int(q.get("w", ["480"])[0])))
        if im.width > w: im = im.resize((w, round(im.height * w / im.width)))
        b = io.BytesIO(); im.save(b, "JPEG", quality=60)
        h.send(b.getvalue(), "image/jpeg")
    finally:
        if prev:
            try: sd(prev)
            except Exception: pass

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
    if act == "pstart": return _pstart(b)
    if act == "pstop":
        if _pv_hwnd(): _stop()
        return {"ok": True}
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
    pv = bool(_pv_hwnd())   # the preview is a scrcpy too, but not "the camera is on"
    return {"scrcpy": bool(_scrcpy()), "obs": bool(_obs()), "running": _running() and not pv, "preview": pv, "log": _log(), "admin": _admin()}

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    try:
        b = {}
        if method == "POST":
            n = int(h.headers.get("Content-Length") or 0)
            b = json.loads(h.rfile.read(n) or b"{}") if n else {}
        act = q.get("act", [""])[0]
        if act == "snap": return _snap(h, q)
        h.send(json.dumps(_act(act, q, b)))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
