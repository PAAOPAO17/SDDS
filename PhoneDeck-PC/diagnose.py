"""PhoneDeck diagnosis: checks the install, the phone link and the logs, and writes PhoneDeck-diagnosis.txt to send for a look.
Run: python diagnose.py   (or PhoneDeck.exe --diagnose, or the Diagnose button in Studio). Secrets are never copied: only setting NAMES are listed."""
import json, os, platform, py_compile, re, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from paths import ROOT, DATA, INSTALL, NEW, where

PORT = int(os.environ.get("PHONEDECK_PORT", "38765"))
OUT = INSTALL / "PhoneDeck-diagnosis.txt"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SECRET = re.compile(r"(token|password|passwd|secret|key|cert)", re.I)

def _run(cmd, t=15):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=t, creationflags=NOWIN)
        return (r.stdout + r.stderr).strip()
    except Exception as e: return f"(could not run: {type(e).__name__}: {e})"

def _adb():
    for c in (os.environ.get("ADB"), str(INSTALL / "platform-tools" / "adb.exe"), str(ROOT / "platform-tools" / "adb.exe"), "adb"):
        if c and (c == "adb" or Path(c).exists()): return c
    return "adb"

def _scrub(s):
    s = s.replace(str(Path.home()), "~")
    return re.sub(r"(?i)((?:token|password|secret|key)\W{0,3})\S+", r"\1***", s)

def _sec(title, lines): return f"\n== {title} ==\n" + "\n".join(lines) + "\n"
def _safe(title, fn):
    try: return _sec(title, fn())
    except Exception as e: return _sec(title, [f"CHECK FAILED: {type(e).__name__}: {e}"])

def system():
    admin = False
    try:
        import ctypes; admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: pass
    try: free = f"{__import__('shutil').disk_usage(INSTALL).free / 2**30:.1f} GB free"
    except Exception: free = "?"
    return [f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}", f"windows/os: {platform.platform()}", f"python: {sys.version.split()[0]} ({'packaged .exe' if getattr(sys, 'frozen', False) else 'source'})",
            f"administrator: {admin}", f"folder: {_scrub(str(INSTALL))}  ({free}), layout: {'app/ + data/' if NEW else 'old flat folder'}"]

def data_files():
    out = []
    for n in ("buttons.json", "widgets.json", "settings.json", "features.json"):
        p = where(n)
        if not p.exists(): out.append(f"{n}: missing" + ("  (normal until first use)" if n != "buttons.json" else "  <-- PROBLEM")); continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            extra = ""
            if n == "buttons.json": extra = f", {len(d.get('buttons', []))} buttons, columns={d.get('columns')}"
            if n == "widgets.json": extra = f", {len(d.get('widgets', []))} widgets, stage={d.get('stage')}"
            if n == "settings.json": extra = ", keys: " + ", ".join(sorted(d)) if isinstance(d, dict) else ""
            out.append(f"{n}: ok ({p.stat().st_size} bytes){extra}")
        except Exception as e: out.append(f"{n}: BROKEN JSON <-- PROBLEM ({e})")
    try:
        imgs = sorted({b["img"] for b in json.loads((DATA / "buttons.json").read_text(encoding="utf-8")).get("buttons", []) if b.get("img")})
        miss = [i for i in imgs if not where(i.lstrip("/")).is_file()]
        out.append(f"button images: {len(imgs)} used, {len(miss)} missing" + (": " + ", ".join(miss[:8]) + " <-- PROBLEM (the phone shows a broken picture; is another PhoneDeck copy/folder running?)" if miss else ""))
    except Exception as e: out.append(f"button images: could not check ({e})")
    for d in ("pages", "ext", "plugins", "icons", "layouts", "backup"):
        p = where(d); out.append(f"{d}/: " + (f"{len(list(p.iterdir()))} item(s)" if p.is_dir() else "none"))
    return out

def program_files():
    if getattr(sys, "frozen", False): return ["packaged .exe: program files are inside it (skipped)"]
    out, bad = [], 0
    for p in sorted(ROOT.glob("*.py")) + sorted((DATA / "ext").glob("*.py")) + sorted((DATA / "plugins").glob("*.py")):
        try: py_compile.compile(str(p), cfile=os.path.join(tempfile.gettempdir(), "pd_chk.pyc"), doraise=True)
        except Exception as e: bad += 1; out.append(f"SYNTAX ERROR {p.name}: {str(e)[:200]} <-- PROBLEM")
    for n in ("index.html", "idle.html", "music.html", "edit.html", "theme.js", "server.py", "tray.py", "studio.py"):
        if not (ROOT / n).exists(): bad += 1; out.append(f"missing file: {n} <-- PROBLEM")
    return out or ["all program files present and readable"]

def modules():
    out = []
    for m in ("pyautogui", "PIL", "winsdk", "psutil", "androidtvremote2", "pystray", "pyaudiowpatch", "tkinterdnd2"):
        try:
            mod = __import__(m); out.append(f"{m}: ok {getattr(mod, '__version__', '')}".rstrip())
        except Exception as e: out.append(f"{m}: NOT AVAILABLE ({type(e).__name__}: {str(e)[:80]})")
    return out

def phone():
    a = _adb(); v = _run([a, "version"]); out = [f"adb: {a}", v.splitlines()[0] if v else "no output"]
    if v.startswith("(could not run"): return out + ["adb NOT FOUND (install Android platform-tools and add it to PATH, or put the platform-tools folder next to PhoneDeck) <-- PROBLEM"]
    devs = _run([a, "devices", "-l"]); out += devs.splitlines()
    if not re.search(r"\tdevice\b|\sdevice\s", devs): return out + ["NO PHONE CONNECTED over USB (check cable, USB debugging, 'Allow USB debugging' prompt) <-- PROBLEM"]
    for label, cmd in (("model", "getprop ro.product.model"), ("android", "getprop ro.build.version.release"), ("screen", "wm size"), ("battery", "dumpsys battery | grep level")):
        out.append(f"{label}: {_run([a, 'shell', cmd]).replace(chr(10), ' ')[:80]}")
    out.append(f"app installed: {'yes' if 'com.phonedeck.app' in _run([a, 'shell', 'pm list packages com.phonedeck.app']) else 'NO <-- PROBLEM'}")
    rev = _run([a, "reverse", "--list"]); out.append("port link (adb reverse): " + (rev or "none <-- PROBLEM (the phone cannot reach the PC)"))
    return out

def server():
    s = socket.socket(); s.settimeout(1.5)
    try: s.connect(("127.0.0.1", PORT)); s.close()
    except Exception: return [f"PhoneDeck server on port {PORT}: NOT RUNNING (start PhoneDeck first, or something else uses the port) <-- PROBLEM"]
    out = [f"PhoneDeck server on port {PORT}: running"]
    for path in ("/api/sync", "/api/widgets", "/api/features", "/api/settings"):
        t = time.time()
        try:
            r = urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=5); body = r.read()
            out.append(f"GET {path}: {r.status}, {len(body)} bytes, {int((time.time() - t) * 1000)} ms")
        except Exception as e: out.append(f"GET {path}: FAILED ({type(e).__name__}: {str(e)[:80]}) <-- PROBLEM")
    return out

def versions():
    """Are the program files the newest ones? (a file is 'old' when it lacks a marker that only the new version has). Also what the running server really serves."""
    marks = [("theme.js", ROOT / "theme.js", "setUiMode", "Glass / Classic / Minimal interface"), ("idle.html", ROOT / "idle.html", "dataset.sz", "Lego blocks widgets"),
             ("studio.py", ROOT / "studio.py", "go_pc", "DECK: Run diagnosis on PC"), ("health.py", DATA / "ext" / "health.py", "def dedupe", "PC health: duplicate cleaner")]
    out, old = [], 0
    for n, p, m, what in marks:
        try: ok = m in p.read_text(encoding="utf-8", errors="replace")
        except OSError: ok = False
        old += not ok; out.append(f"{n}: {'new' if ok else 'OLD <-- PROBLEM (' + what + ' missing)'}")
    try:
        served = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/theme.js", timeout=5).read().decode("utf-8", "replace")
        out.append("server is serving: " + ("new theme.js" if "setUiMode" in served else "OLD theme.js <-- PROBLEM (restart PhoneDeck, or the old version is still running)"))
    except Exception as e: out.append(f"server theme.js: could not read ({type(e).__name__})")
    if old: out.append("FIX: drop PhoneDeck-Final-update-flat-folder.zip on DECK (Features > Add file…), then restart PhoneDeck")
    return out

def audio():
    """Which playback device carries sound right now. Run it WHILE the game is playing."""
    try:
        import audio_api; r = audio_api.probe(2.0)
    except ImportError: return ["pyaudiowpatch is not installed (the phone-as-speaker feature needs it)"]
    except Exception as e: return [f"could not listen to the audio devices: {type(e).__name__}: {str(e)[:120]}"]
    out = ["(play the game or a video while this runs; for 2 seconds every playback device is listened to)"]
    for x in r: out.append(f"{x['name']}: {x['ch']} ch, {x['rate']} Hz, loudness {x['peak']}%" + ("  [Windows default - this is what phone-as-speaker streams]" if x["default"] else "") + (f"  (cannot open: {x['err']})" if x["err"] else ""))
    d = next((x for x in r if x["default"]), None); loud = [x for x in r if x["peak"] >= 3 and not x["default"]]
    if not any(x["peak"] >= 3 for x in r): out.append("NOTHING is audible on any device: the game is not playing, or it uses exclusive mode (Windows cannot record that)  <-- PROBLEM")
    elif d and d["peak"] < 3 and loud: out.append(f"The sound is on '{loud[0]['name']}', NOT on the Windows default '{d['name']}'  <-- PROBLEM (set the game's output to Default in Windows Settings > System > Sound > Volume mixer, or make that device the default)")
    else: out.append("The default device carries the sound: phone-as-speaker can hear it")
    return out

def performance():
    """How heavy is PhoneDeck? Samples every process for 3 seconds: PhoneDeck's own CPU / RAM, and what else is busy (for 'it lags my games')."""
    import psutil
    root, mine, allp = str(INSTALL).lower(), [], []
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            p.cpu_percent(None); allp.append(p)
            nm, cl = (p.info["name"] or "").lower(), " ".join(p.info["cmdline"] or []).lower()
            if nm.startswith("phonedeck") or (nm.startswith(("python", "pythonw")) and ("tray.py" in cl or "studio.py" in cl or root in cl)): mine.append((p, "DECK" if "studio" in cl else "PhoneDeck"))
        except psutil.Error: pass
    time.sleep(3); n = psutil.cpu_count() or 1
    out, cpu, ram = [f"sampled 3 s on {n} logical CPUs; CPU is % of ONE core"], 0.0, 0.0
    for p, kind in mine:
        try:
            c, m = p.cpu_percent(None), p.memory_info().rss / 1048576; cpu += c; ram += m
            out.append(f"{kind}: pid {p.pid}, {p.name()}, CPU {c:.1f}%, RAM {m:.0f} MB, {p.num_threads()} threads")
        except psutil.Error: pass
    if not mine: out.append("PhoneDeck is not running right now")
    out.append(f"TOTAL PhoneDeck: CPU {cpu:.1f}% of one core ({cpu / n:.1f}% of the whole PC), RAM {ram:.0f} MB, {len(mine)} process(es)")
    out.append("verdict: " + ("not measured (PhoneDeck is not running)" if not mine else "light - not what slows a game down" if cpu / n < 5 and ram < 500 else "HEAVY <-- PROBLEM (send this file)"))
    if sum(1 for p, _ in mine if (p.name() or "").lower().startswith("phonedeck")) > 1: out.append("several PhoneDeck.exe copies are running <-- PROBLEM (close them all, start with PhoneDeck.bat)")
    top = []
    for p in allp:                       # a fresh 0.5 s window for every process (calls made back to back gave fake 100 % readings)
        try: p.cpu_percent(None)
        except psutil.Error: pass
    time.sleep(.5)
    for p in allp:
        try: top += [(p.cpu_percent(None), p.name())] if p.pid else []      # process 0 is Windows' "idle", not load
        except psutil.Error: pass
    out.append("busiest now: " + ", ".join(f"{nm} {c:.0f}%" for c, nm in sorted(top, reverse=True)[:5] if c >= 1))
    out.append(f"whole PC: CPU {psutil.cpu_percent(.5):.0f}%, RAM {psutil.virtual_memory().percent:.0f}% used")
    return out

def features():
    out = []
    try:
        import features_api; out += [f"{f.get('id')}: {f.get('label') or f.get('name')}" for f in features_api.installed()] or ["none installed"]
    except Exception as e: out.append(f"cannot list features: {e}")
    for p in sorted((DATA / "ext").glob("*.py")) if (DATA / "ext").is_dir() else []:
        try: py_compile.compile(str(p), cfile=os.path.join(tempfile.gettempdir(), "pd_chk.pyc"), doraise=True)
        except Exception as e: out.append(f"feature api {p.name}: BROKEN ({str(e)[:120]}) <-- PROBLEM")
    return out

def autostart():
    out = [_scrub(l) for l in _run(["schtasks", "/query", "/fo", "csv", "/nh"], 30).splitlines() if "PhoneDeck" in l] or ["no PhoneDeck scheduled task found (autostart not set, or not Windows)"]
    try:                                    # what each start-up entry actually launches
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k: out.append("startup entry: " + _scrub(winreg.QueryValueEx(k, "PhoneDeck")[0]))
    except Exception: pass
    for n in ("PhoneDeck", "PhoneDeckStudio", "PhoneDeckWebcam"):
        x = _run(["schtasks", "/query", "/tn", n, "/xml"], 20)
        c, a = re.search(r"<Command>(.*?)</Command>", x, re.S), re.search(r"<Arguments>(.*?)</Arguments>", x, re.S)
        if c: out.append(f"task {n} runs: " + _scrub(c.group(1).strip() + " " + (a.group(1).strip() if a else "")))
    try:                                    # an old PhoneDeck.exe running next to the source version is the usual cause of broken pictures and "needs the source version"
        import psutil
        for p in psutil.process_iter(["name", "exe"]):
            if (p.info["name"] or "").lower().startswith("phonedeck") and p.info["exe"] and Path(p.info["exe"]).parent.resolve() != ROOT.resolve():
                out.append(f"PhoneDeck.exe is running from {_scrub(str(Path(p.info['exe']).parent))}, a different folder than this program <-- PROBLEM (close it in Task Manager; start PhoneDeck with PhoneDeck.bat)")
    except Exception: pass
    return out

def pc_problems():
    """The same check as DECK > Diagnose > Fix PC problems (viruses, full drive, crashes, drivers...)."""
    import importlib.util
    f = DATA / "ext" / "health.py"
    if not f.exists(): return ["PC health feature not installed"]
    sp = importlib.util.spec_from_file_location("health_diag", f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); out = []
    for p in m.problems()["problems"]:
        out.append(_scrub(p["title"]) + ("  <-- PROBLEM" if p["level"] == "bad" else "  (worth a look)")); out += ["   " + _scrub(x) for x in [p["why"]] + p["items"]]
    return out + ["Fix these in DECK > Diagnose > Fix PC problems"] if out else ["no problems found"]

def log():
    p = DATA / "phonedeck.log"
    out = []
    for f in sorted((DATA / "cache").glob("*.log")):        # the helper programs (hand control, webcam...) write their own logs
        try: bad = [l for l in f.read_text(encoding="utf-8", errors="replace").splitlines() if "Fatal Python error" in l or re.match(r"\w*(Error|Exception)\b.*:", l)]
        except OSError: continue
        if bad: out.append(f"{f.name} ({time.strftime('%Y-%m-%d %H:%M', time.localtime(f.stat().st_mtime))}): " + _scrub(bad[-1])[:300])
    if not p.exists(): return out + ["no phonedeck.log (the main program recorded no crash)"]
    return out + ["(last 60 lines)"] + [_scrub(l) for l in p.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]]

def linklog():
    p = DATA / "phonedeck-link.log"
    if not p.exists(): return ["no phonedeck-link.log yet (the phone has not been opened by PhoneDeck since this version)"]
    return ["(last 40 lines)"] + [_scrub(l) for l in p.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]]

def run():
    parts = ["PhoneDeck diagnosis (send this file; passwords/keys are not included)\n"]
    for title, fn in (("System", system), ("Data files", data_files), ("Program files", program_files), ("Python modules", modules), ("Phone / adb", phone),
                      ("Server", server), ("Versions", versions), ("Audio", audio), ("Performance", performance), ("PC problems", pc_problems), ("Features", features), ("Autostart", autostart), ("Phone link log", linklog), ("Crash log", log)):
        parts.append(_safe(title, fn))
    text = "".join(parts)
    problems = text.count("<-- PROBLEM") + text.count("CHECK FAILED")
    text += f"\nSUMMARY: {problems} problem(s) found." + (" Look for '<-- PROBLEM'." if problems else " Nothing obvious wrong.") + "\n"
    try: OUT.write_text(text, encoding="utf-8")
    except Exception as e: text += f"(could not save the file: {e})\n"
    return text

def main():
    text = run()
    try:
        if os.name == "nt": subprocess.Popen(["explorer", "/select,", str(OUT)])
        import tkinter as tk; from tkinter import messagebox
        r = tk.Tk(); r.withdraw()
        messagebox.showinfo("PhoneDeck diagnosis", f"{text.rsplit('SUMMARY:', 1)[-1].strip()}\n\nSaved to:\n{OUT}\n\nSend that file.")
    except Exception: print(text)

if __name__ == "__main__": main()
