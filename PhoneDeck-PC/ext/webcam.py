"""Phone as a PC webcam. Uses scrcpy's camera mode (Android 12+) and OBS Virtual Camera, so no phone app update is needed.
GET  /api/x/webcam                   -> {scrcpy, obs, running, log}
GET  /api/x/webcam?act=cam           -> {hold}: the PC wants the phone camera, pages on the phone must let go of it
POST /api/x/webcam?act=start         {facing:back|front, size:"1920x1080", fps:30, mic:bool}
Another phone (Master Control, no USB) can be the camera too: its page sends pictures, a window on the PC shows them.
POST /api/x/webcam?act=here          -> {id}: that phone starts sending; opens the window on the PC
POST /api/x/webcam?act=frame&id=&n=  one JPEG picture (n = its number)      POST ?act=hereoff&id=  that phone stops
GET  /api/x/webcam?act=window        the window's page (also works as an OBS Browser source)      GET ?act=view  its live picture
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
if not hasattr(S, "cv"): S.cv, S.pic, S.num, S.id, S.pic_t, S.views, S.opened = threading.Condition(), None, 0, "", 0.0, 0, 0.0     # the phone without USB: newest picture, its number, who sends, when, windows open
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

def _limited(full, name, task, show):
    """Run a command without admin rights although PhoneDeck has them."""
    vbs = ROOT / "cache" / name
    vbs.write_text('CreateObject("WScript.Shell").Run "' + full.replace('"', '""') + f'", {show}, False\r\n', encoding="ascii", errors="replace")
    nw = dict(capture_output=True, creationflags=NOWIN)
    subprocess.run(f'schtasks /create /tn {task} /tr "wscript.exe //B \\"{vbs}\\"" /sc once /st 23:59 /rl limited /f', **nw)
    subprocess.run(f"schtasks /run /tn {task}", **nw)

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
            _limited('cmd /c "' + subprocess.list2cmdline(a) + f' > "{LOG}" 2>&1"', "webcam_run.vbs", "PhoneDeckWebcam", 0)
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

# ---- a phone without USB as the camera
VIEW = """<!doctype html><meta charset="utf-8"><title>PhoneDeck webcam (wireless)</title><style>html,body{margin:0;height:100%;background:#000;overflow:hidden}img{width:100%;height:100%;object-fit:contain;display:block}
p{position:fixed;inset:0;margin:auto;height:1.4em;text-align:center;color:#aaa;font:15px system-ui}</style><img hidden><p>Waiting for the phone's camera</p><script>
const i=document.querySelector("img"),p=document.querySelector("p"),W=new URLSearchParams(location.search).has("w");let on="",off=0;i.onerror=()=>{on=""};
async function t(){let s={};try{s=await(await fetch("/api/x/webcam?act=here")).json()}catch(e){}
 const k=s.on?s.key:"";if(k&&k!==on)i.src="/api/x/webcam?act=view&t="+Date.now();if(!k&&on)i.removeAttribute("src");
 on=k;i.hidden=!on;p.hidden=on;off=s.id?0:off+1;if(W&&off>5)close();setTimeout(t,1000)}t()</script>"""

def _here_on(): return bool(S.id) and time.time() - S.pic_t < 5

def _browser():
    for d in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
        for n in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"):
            if d and (Path(d) / n).exists(): return str(Path(d) / n)

def _window():
    """The window on the PC that OBS can capture. It has its own browser profile: only so it keeps drawing while other windows cover it."""
    if S.views or time.time() - S.opened < 8: return True
    exe = _browser()
    if not exe: return False
    S.opened = time.time()
    a = [exe, f"--app=http://localhost:{os.environ.get('PHONEDECK_PORT', '38765')}/api/x/webcam?act=window&w=1", f"--user-data-dir={ROOT / 'cache' / 'webcam-window'}", "--window-size=976,580", "--no-first-run", "--no-default-browser-check",
         "--disable-sync", "--disable-extensions", "--disable-background-mode", "--disable-features=CalculateNativeWinOcclusion", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]
    if _admin(): _limited(subprocess.list2cmdline(a), "webcam_window.vbs", "PhoneDeckWebcamWindow", 1)
    else: subprocess.Popen(a)
    return True

def _here(b):
    (ROOT / "cache").mkdir(exist_ok=True)
    with S.cv: S.id, S.num, S.pic, S.pic_t = os.urandom(6).hex(), 0, None, time.time()
    return {"id": S.id, "window": _window()}

def _frame(h, q):
    n = int(h.headers.get("Content-Length") or 0)
    if not 0 < n <= 4_000_000: return {"error": "bad picture"}
    d, num = h.rfile.read(n), int(q.get("n", ["0"])[0])
    with S.cv:
        if q.get("id", [""])[0] != S.id: return {"gone": True}       # stopped, or another phone took over
        if d[:2] != b"\xff\xd8": return {"error": "bad picture"}
        S.pic_t = time.time()
        if num > S.num: S.pic, S.num = d, num; S.cv.notify_all()       # pictures can overtake each other on the way: never step back
    return {"ok": True, "views": S.views}

def _view(h):
    h.send_response(200); h.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f"); h.send_header("Cache-Control", "no-store"); h.end_headers()
    S.views += 1; me, last = S.id, -1
    try:
        while True:
            with S.cv:
                S.cv.wait_for(lambda: S.id != me or (S.pic and S.num != last), 5)
                if S.id != me: return
                if not S.pic: continue
                d, last = S.pic, S.num          # after 5 quiet seconds the same picture goes out again: that is how a closed window is noticed
            # a browser shows a picture only when the next one begins: end each one with the boundary
            h.wfile.write((b"--f\r\n" if not getattr(h, "_pd", 0) else b"") + b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(d) + d + b"\r\n--f\r\n"); h.wfile.flush(); h._pd = 1
    except OSError: pass
    finally: S.views -= 1

def _hereoff(q):
    with S.cv:
        if q.get("id", [""])[0] == S.id: S.id, S.pic, S.num = "", None, 0; S.cv.notify_all()
    return {"ok": True}

def _act(act, q, b):
    if act == "cam": return {"hold": time.time() < S.hold}
    if act == "start": return _start(b)
    if act == "here": return _here(b) if b is not None else {"on": _here_on() and S.pic is not None, "key": S.id[-4:], "id": bool(S.id) and time.time() - S.pic_t < 60}
    if act == "hereoff": return _hereoff(q)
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
    act = q.get("act", [""])[0]
    try:
        if h.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"): return h.send('{"error":"not allowed"}', code=403)      # another website must not watch or start a camera
        if act == "window": return h.send(VIEW, "text/html; charset=utf-8")
        if act == "view": return _view(h)
        if act == "frame" and method == "POST": return h.send(json.dumps(_frame(h, q)))
        b = None if act == "here" else {}
        if method == "POST":
            n = int(h.headers.get("Content-Length") or 0)
            b = json.loads(h.rfile.read(n) or b"{}") if n else {}
        h.send(json.dumps(_act(act, q, b)))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
