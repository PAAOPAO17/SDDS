"""Live FPS of the game on the PC, for the idle-screen widget and the page. GET /api/x/fps -> {"fps","app","ft","low1","apps":[...]} or {"error"}.
Uses Intel's free PresentMon console tool (put PresentMon*.exe in the PhoneDeck folder, its "tools" folder, or Downloads). PresentMon needs administrator
rights or membership of the Windows group "Performance Log Users". A small helper (this same file) runs only while the widget is on screen and stops by itself."""
import collections, csv, glob, json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "cache"
OUT, BEAT, PID = CACHE / "fps.json", CACHE / "fps.beat", CACHE / "fps.pid"
LOG, STARTED = CACHE / "fps.log", CACHE / "fps.start"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IGNORE = ("dwm", "explorer", "shellexperiencehost", "searchhost", "startmenuexperiencehost", "textinputhost", "pythonw", "python", "phonedeck", "applicationframehost", "systemsettings")
NEED_ADMIN = ("PresentMon needs administrator rights. Easiest: run PhoneDeck.bat > 5 once. Or, in an administrator Command Prompt: "
              "net localgroup \"Performance Log Users\" %username% /add  then sign out and in.")

def find_exe():
    here = Path(__file__).resolve().parent
    for d in (os.environ.get("PRESENTMON"), None):
        if d and Path(d).is_file(): return d
    roots = [here.parent, here.parent.parent, here.parent / "tools", here.parent.parent / "tools", here.parent.parent.parent / "tools", Path.home() / "Downloads"]
    for r in roots:
        for p in sorted(glob.glob(str(r / "PresentMon*.exe")), reverse=True): return p
    return shutil.which("PresentMon") or shutil.which("PresentMon.exe")

def foreground_pid():
    try:
        import ctypes; u = ctypes.windll.user32; pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid)); return pid.value
    except Exception: return 0

# ------------------------------------------------------------------ helper (runs while the widget is shown)
def run_helper(exe=None, args=None):
    CACHE.mkdir(exist_ok=True)
    try: _run_helper(exe, args)
    except Exception as e:                                            # never die silently: the page would say "Starting…" forever
        m = f"{type(e).__name__}: {e}"
        OUT.write_text(json.dumps({"error": NEED_ADMIN if ("740" in m or "elevat" in m.lower() or "denied" in m.lower()) else "Live FPS helper crashed - " + m[:200], "t": time.time()}))

def _run_helper(exe=None, args=None):
    exe = exe or find_exe(); PID.write_text(str(os.getpid()))
    def fail(m): OUT.write_text(json.dumps({"error": m, "t": time.time()}))
    if not exe: return fail("PresentMon not found. Download PresentMon (free, github.com/GameTechDev/PresentMon/releases), and put PresentMon*.exe in the PhoneDeck folder.")
    frames = collections.defaultdict(collections.deque)          # (app, pid) -> deque of (arrival time, frame ms)
    lock, state = threading.Lock(), {"cols": None, "err": []}
    tries = [args] if args else [["--output_stdout", "--stop_existing_session", "--no_console_stats"], ["-output_stdout", "-stop_existing_session", "-no_top"]]
    proc = None
    for a in tries:
        proc = subprocess.Popen([exe, *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, creationflags=NOWIN)
        time.sleep(1.2)
        if proc.poll() is None: break
        state["err"].append((proc.stdout.read() or "")[:300]); proc = None
    if not proc:
        t = " ".join(state["err"]).lower()
        return fail(NEED_ADMIN if ("access" in t or "denied" in t or "privilege" in t or "administrator" in t) else "PresentMon would not start: " + " ".join(state["err"])[:160])
    def reader():
        for line in proc.stdout:
            row = next(csv.reader([line.strip()]), [])
            if not row: continue
            if row[0] in ("Application", "ProcessName") or state["cols"] is None and "Application" in row:
                state["cols"] = {c: i for i, c in enumerate(row)}; continue
            c = state["cols"]
            if not c:
                state["err"].append(line.strip()[:120]); continue
            try:
                app = row[c.get("Application", 0)]; pid = int(row[c.get("ProcessID", 1)])
                ms = float(row[c["FrameTime"]] if "FrameTime" in c else row[c.get("msBetweenPresents", c.get("MsBetweenPresents"))])
            except Exception: continue
            with lock: frames[(app, pid)].append((time.monotonic(), ms))
    threading.Thread(target=reader, daemon=True).start()
    while True:
        time.sleep(.25); now = time.monotonic()
        if not BEAT.exists() or time.time() - BEAT.stat().st_mtime > 15: break          # nobody is looking: stop (and stop PresentMon)
        if proc.poll() is not None: return fail(NEED_ADMIN if state["err"] else "PresentMon stopped")
        apps = []
        with lock:
            for k, d in list(frames.items()):
                while d and now - d[0][0] > 5: d.popleft()
                if not d: del frames[k]; continue
                if now - d[-1][0] > 1.0: continue                                  # no frame for a second: not drawing any more
                acc, n = 0.0, 0
                for t, m in reversed(d):                                           # the newest frames that add up to ~0.5 s of frame time; arrival times are bursty, frame times are not
                    acc += m; n += 1
                    if acc >= 500 or n >= 600: break
                if n and acc > 0 and not k[0].lower().startswith(IGNORE) and not k[0].lower().replace(".exe", "") in IGNORE:
                    ms = sorted(m for _, m in d); worst = ms[max(0, int(len(ms) * .99) - 1):] or ms
                    apps.append({"app": k[0], "pid": k[1], "fps": round(1000 * n / acc, 1), "ft": round(acc / n, 1), "low1": round(1000 / (sum(worst) / len(worst)), 0) if worst and sum(worst) else 0})
        fg = foreground_pid(); pick = next((a for a in apps if a["pid"] == fg), None) or (max(apps, key=lambda a: a["fps"]) if apps else None)
        res = {"t": time.time(), "apps": sorted(({"app": a["app"], "fps": round(a["fps"])} for a in apps), key=lambda a: -a["fps"])[:5]}
        res.update({k: pick[k] for k in ("app", "fps", "ft", "low1")} if pick else {"idle": True})
        OUT.write_text(json.dumps(res))
    proc.terminate()
    try: PID.unlink()
    except OSError: pass

# ------------------------------------------------------------------ server side
_AL = [0.0, False]
def _alive():
    if time.time() - _AL[0] < 2: return _AL[1]                          # the page asks 4x a second: look at the process list only now and then
    try:
        import psutil; v = psutil.pid_exists(int(PID.read_text()))
    except Exception: v = False
    _AL[:] = [time.time(), v]; return v

def install():
    """Download Intel's official PresentMon console build from github.com/GameTechDev into <PhoneDeck>/tools. Only that repo's release URL is accepted."""
    import re, urllib.request
    dest = Path(__file__).resolve().parent.parent / "tools"; dest.mkdir(exist_ok=True)
    urls = []
    try:
        j = json.load(urllib.request.urlopen(urllib.request.Request("https://api.github.com/repos/GameTechDev/PresentMon/releases/latest", headers={"User-Agent": "PhoneDeck"}), timeout=15))
        urls += [a["browser_download_url"] for a in j.get("assets", []) if re.fullmatch(r"PresentMon-[\d.]+-x64\.exe", a.get("name", ""))]
    except Exception: pass
    urls.append("https://github.com/GameTechDev/PresentMon/releases/download/v2.3.1/PresentMon-2.3.1-x64.exe")     # known good fallback
    err = ""
    for u in urls:
        if not u.startswith("https://github.com/GameTechDev/PresentMon/releases/download/"): continue
        try:
            data = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "PhoneDeck"}), timeout=180).read()
            if data[:2] != b"MZ" or len(data) < 200_000: err = "the download was not a program"; continue
            tmp = dest / "PresentMon.part"; tmp.write_bytes(data); tmp.replace(dest / "PresentMon.exe")
            try: OUT.unlink()
            except OSError: pass
            return {"ok": True, "msg": "PresentMon downloaded (" + u.rsplit("/", 1)[-1] + ")"}
        except Exception as e: err = f"{type(e).__name__}: {e}"[:140]
    return {"ok": False, "msg": "Could not download PresentMon: " + (err or "no release found") + ". Download it by hand: github.com/GameTechDev/PresentMon/releases"}

def handle(h, method):
    if "act=install" in h.path:
        if method != "POST" or not h.headers.get("X-PhoneDeck"): return h.send(json.dumps({"ok": False, "msg": "Refused"}), code=403)
        return h.send(json.dumps(install()))
    CACHE.mkdir(exist_ok=True); BEAT.write_text(str(time.time()))
    if os.name != "nt": return h.send(json.dumps({"error": "Live FPS works on Windows only"}), code=500)
    try: fresh_err = "error" in json.loads(OUT.read_text()) and time.time() - OUT.stat().st_mtime < 10      # show a failure for 10 s before trying again (else the page only ever says "Starting…")
    except Exception: fresh_err = False
    if not _alive() and not fresh_err:
        try: OUT.unlink()
        except OSError: pass
        py = sys.executable.replace("pythonw.exe", "python.exe")
        if getattr(sys, "frozen", False): py = shutil.which("python") or shutil.which("py") or py
        subprocess.Popen([py, str(Path(__file__).resolve()), "--run"], stdout=open(LOG, "w"), stderr=subprocess.STDOUT, creationflags=(NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0) | 0x4000) if os.name == "nt" else 0, cwd=str(CACHE))
        STARTED.write_text(str(time.time())); _AL[:] = [time.time(), True]      # the helper needs a moment to write its pid: do not start a second one
    try: return h.send(OUT.read_text())
    except OSError: pass
    try: late = time.time() - float(STARTED.read_text()) > 6
    except Exception: late = False
    if late and not _alive():                                            # started, but nothing ever came out: show why
        try: why = LOG.read_text(errors="replace").strip().splitlines()[-1][:200]
        except Exception: why = "no details"
        return h.send(json.dumps({"error": "Live FPS helper did not start: " + why}))
    h.send(json.dumps({"starting": True}))

if __name__ == "__main__":
    if "--run" in sys.argv: run_helper()

def selftest():
    """Used by Studio > Diagnose > Test all features."""
    if os.name != "nt": return "warn", "Windows only"
    return ("ok", "PresentMon found") if find_exe() else ("warn", "PresentMon.exe not downloaded yet (see README)")
