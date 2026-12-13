"""PC health: is Windows Defender protecting this PC (and did it find anything), what is slowing it down right now, what takes the space, and which files are duplicated.
GET ?act=quick (fast, cached)   GET ?act=scan_status   POST ?act=scan | stop | av (Defender quick scan) | open {path}
POST (header X-PhoneDeck) act=dedupe {plan:[{keep,remove}]} | clean_temp | empty_bin | startup
The storage/duplicate scan runs in a helper process (this same file) at low priority and writes cache/health_scan.json. The scan only READS. Deleting happens only on a button press: duplicates go to the Recycle Bin after a byte-for-byte check; temp cleaning removes files untouched for a day."""
import hashlib, heapq, json, os, re, shutil, subprocess, sys, time, urllib.parse
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "cache"
SCAN, QUICK = CACHE / "health_scan.json", CACHE / "health_quick.json"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GB = 1 << 30
KNOWN = {"msmpeng.exe": "Windows Defender is scanning files", "searchindexer.exe": "Windows Search is indexing your files", "tiworker.exe": "Windows Update is installing",
         "trustedinstaller.exe": "Windows Update is installing", "mrt.exe": "the Windows malware removal tool is running", "compattelrunner.exe": "Windows telemetry is running",
         "onedrive.exe": "OneDrive is syncing", "vmmem": "a virtual machine / WSL is using memory"}

def _ps(script, timeout=25):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script],
                       capture_output=True, timeout=timeout, creationflags=NOWIN)
    return r.stdout.decode("utf-8", "replace").strip(), r.stderr.decode("utf-8", "replace").strip(), r.returncode

def _list(j): return j if isinstance(j, list) else [j] if j else []

# ---------------------------------------------------------------- Windows Defender
def defender_verdict(st, threats):
    """st: Get-MpComputerStatus as a dict; threats: [{name, active}] -> {level, text, details}"""
    d, lvl = [], "ok"
    def bad(l, t):
        nonlocal lvl
        d.append(t); lvl = l if (l == "bad" or lvl == "ok") else lvl
    act = [t for t in threats if t.get("active")]
    if act: bad("bad", "Threat found and still active: " + ", ".join(sorted({t["name"] for t in act}))[:120])
    elif threats: d.append(f"{len(threats)} threat(s) found earlier and handled: " + ", ".join(sorted({t['name'] for t in threats}))[:120])
    if not st: bad("warn", "Could not read Windows Defender (another antivirus may be in charge)"); return {"level": lvl, "text": d[0], "details": d}
    if st.get("AntivirusEnabled") is False or st.get("RealTimeProtectionEnabled") is False: bad("warn", "Real-time protection is OFF")
    age = st.get("AntivirusSignatureAge")
    if isinstance(age, int) and age > 7: bad("warn", f"Virus definitions are {age} days old")
    qa = st.get("QuickScanAge")
    if isinstance(qa, int) and 14 < qa < 3000: d.append(f"Last quick scan {qa} days ago")
    text = d[0] if lvl != "ok" else "Protected: Windows Defender is on, definitions are up to date, nothing found"
    return {"level": lvl, "text": text, "details": d or [text]}

def defender():
    try: out, err, rc = _ps("$s=Get-MpComputerStatus|Select AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureAge,QuickScanAge,FullScanAge;"
                      "$t=@(Get-MpThreat -ErrorAction SilentlyContinue|Select ThreatName,IsActive);"
                      "@{s=$s;t=$t}|ConvertTo-Json -Depth 4 -Compress")
    except Exception: return defender_verdict(None, [])
    try: j = json.loads(out)
    except Exception: return defender_verdict(None, [])
    return defender_verdict(j.get("s"), [{"name": t.get("ThreatName", "?"), "active": bool(t.get("IsActive"))} for t in _list(j.get("t"))])

# ---------------------------------------------------------------- why is it slow
def slow_reasons(procs, ram_pct, free, uptime_d, startup_n, cpus):
    """procs: [(name, cpu%, ram MB)] -> [{level, text}] in order of importance"""
    r = []
    for n, c, m in sorted(procs, key=lambda p: -p[1])[:3]:
        if c >= 25: r.append({"level": "warn" if c < 60 else "bad", "text": f"{n} is using {c:.0f}% of a CPU core" + (f" - {KNOWN[n.lower()]}" if n.lower() in KNOWN else "")})
    if ram_pct >= 85:
        top = sorted(procs, key=lambda p: -p[2])[:3]
        r.append({"level": "bad" if ram_pct >= 92 else "warn", "text": f"Memory is {ram_pct:.0f}% full - biggest: " + ", ".join(f"{n} {m / 1024:.1f} GB" for n, _, m in top)})
    for n, c, m in procs:
        if n.lower() in KNOWN and m > 1500 and n.lower() != "vmmem": r.append({"level": "warn", "text": f"{n} holds {m / 1024:.1f} GB of memory"})
    for dr, fr in free.items():
        if fr < 10: r.append({"level": "bad" if fr < 5 else "warn", "text": f"Drive {dr} is almost full ({fr:.0f}% free) - Windows slows down when the system drive is full"})
    if startup_n >= 15: r.append({"level": "warn", "text": f"{startup_n} programs start with Windows (disable what you do not need in Task Manager > Startup)"})
    if uptime_d >= 7: r.append({"level": "warn", "text": f"Not restarted for {uptime_d:.0f} days - a restart clears memory leaks"})
    return r or [{"level": "ok", "text": "Nothing obvious is slowing the PC down right now"}]

def startup_count():
    n = 0
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Run") as k: n += winreg.QueryInfoKey(k)[1]
    except Exception: pass
    try: n += len(list((Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup").glob("*")))
    except Exception: pass
    return n

def quick(force=False):
    import psutil
    old = {}
    try: old = json.loads(QUICK.read_text())
    except Exception: pass
    if not force and time.time() - old.get("at", 0) < 20: return old
    if time.time() - old.get("defender_at", 0) > 300 or force: av, av_at = defender(), time.time()       # Defender is slow to ask: every 5 min
    else: av, av_at = old["defender"], old["defender_at"]
    ps = list(psutil.process_iter(["name"]));
    for p in ps:
        try: p.cpu_percent(None)
        except psutil.Error: pass
    time.sleep(1); procs = []
    for p in ps:
        try:
            if (p.info["name"] or "").lower() != "system idle process": procs.append((p.info["name"] or "?", p.cpu_percent(None), p.memory_info().rss / 1048576))   # idle is not load
        except psutil.Error: pass
    free = {}
    for d in psutil.disk_partitions():
        try:
            if "fixed" in d.opts or os.name != "nt": u = psutil.disk_usage(d.mountpoint); free[d.mountpoint] = 100 - u.percent
        except Exception: pass
    drives = []
    for d in free:
        u = psutil.disk_usage(d); drives.append({"drive": d, "free_gb": round(u.free / GB, 1), "total_gb": round(u.total / GB, 1), "used_pct": round(u.percent)})
    reasons = slow_reasons(procs, psutil.virtual_memory().percent, free, (time.time() - psutil.boot_time()) / 86400, startup_count(), psutil.cpu_count() or 1)
    worst = "bad" if av["level"] == "bad" or any(r["level"] == "bad" for r in reasons) else "warn" if av["level"] == "warn" or any(r["level"] == "warn" for r in reasons) else "ok"
    res = {"at": time.time(), "defender": av, "defender_at": av_at, "reasons": reasons, "drives": drives, "level": worst,
           "cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent, "top": [{"name": n, "cpu": round(c), "mb": round(m)} for n, c, m in sorted(procs, key=lambda p: -p[1])[:5]]}
    CACHE.mkdir(exist_ok=True); QUICK.write_text(json.dumps(res)); return res

# ---------------------------------------------------------------- storage + duplicates (helper process, read-only)
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "$windows.~bt", "recovery", "config.msi", "msocache"}   # system folders, only when directly under a drive
STOP = CACHE / "health_scan.stop"
def _scan_helper(roots, home, budget=720, write=None):
    t0, last = time.time(), [0]
    res = {"state": "running", "started": t0, "folders": [], "files": [], "dups": [], "reclaim": 0, "clean": [], "note": "", "progress": "Starting…"}
    write = write or (lambda: (CACHE.mkdir(exist_ok=True), SCAN.write_text(json.dumps(res))))
    def tick(msg):
        res["progress"] = msg
        if time.time() - last[0] > 2: last[0] = time.time(); write()
    sizes, big, bysize = {}, [], {}
    nfiles = 0; home = Path(home) if home else None
    top = {str(Path(r)) for r in roots}
    stack = [Path(r) for r in roots]; stopped = False
    while stack:
        if time.time() - t0 > budget or STOP.exists(): stopped = True; break
        d = stack.pop()
        try: it = list(os.scandir(d))
        except OSError: continue
        for e in it:
            try:
                if e.is_symlink(): continue
                if e.is_dir(follow_symlinks=False):
                    if e.name.lower() in SKIP_DIRS and str(d) in top: continue
                    stack.append(Path(e.path))
                elif e.is_file(follow_symlinks=False):
                    s = e.stat(follow_symlinks=False).st_size; nfiles += 1
                    p = Path(e.path)
                    for anc in list(p.parents)[:-1][-3:]:                    # size for the top three levels above the file
                        sizes[str(anc)] = sizes.get(str(anc), 0) + s
                    if len(big) < 25: heapq.heappush(big, (s, e.path))
                    elif s > big[0][0]: heapq.heapreplace(big, (s, e.path))
                    if s >= (1 << 20) and home and str(p).startswith(str(home)) and "AppData" not in p.parts and not any(x.startswith(".") for x in p.relative_to(home).parts[:-1]): bysize.setdefault(s, []).append(e.path)
            except OSError: pass
        tick(f"Reading folders… {nfiles:,} files, now in {d}")
    depth = lambda k: len(Path(k).parts)
    folders = sorted(((k, v) for k, v in sizes.items() if depth(k) >= 2), key=lambda kv: -kv[1])
    out = []
    for k, v in folders:                                                       # biggest first, skip a parent whose child already shows the same space
        if len(out) >= 15: break
        if any(o[0].startswith(k + os.sep) and o[1] >= v * .9 for o in out): continue
        out.append((k, v))
    res["folders"] = [{"path": k, "size": v} for k, v in out]; res["files"] = [{"path": p, "size": s} for s, p in sorted(big, reverse=True)]
    # duplicates: same size -> same first 64 KB -> same full hash
    cand = [(s, ps) for s, ps in bysize.items() if len(ps) > 1]; hashed = 0; groups = []
    for n, (s, ps) in enumerate(sorted(cand, reverse=True)):
        if time.time() - t0 > budget * 1.6 or hashed > 8 * GB or STOP.exists(): stopped = True; break
        tick(f"Looking for duplicates… {n + 1}/{len(cand)}")
        by = {}
        for p in ps:
            try:
                with open(p, "rb") as f: by.setdefault(hashlib.sha1(f.read(65536)).hexdigest(), []).append(p)
            except OSError: pass
        for ps2 in by.values():
            if len(ps2) < 2: continue
            full = {}
            for p in ps2:
                try:
                    h = hashlib.sha1()
                    with open(p, "rb") as f:
                        for ch in iter(lambda: f.read(1 << 20), b""): h.update(ch)
                    hashed += s; full.setdefault(h.hexdigest(), []).append(p)
                except OSError: pass
            groups += [{"size": s, "files": g} for g in full.values() if len(g) > 1]
    groups.sort(key=lambda g: -g["size"] * (len(g["files"]) - 1)); res["dups"] = groups[:40]
    res["reclaim"] = sum(g["size"] * (len(g["files"]) - 1) for g in groups)
    for name, p in (("Temp files", os.environ.get("TEMP")), ("Windows temp", r"C:\Windows\Temp"), ("Downloads", str(home / "Downloads") if home else "")):
        if p and Path(p).is_dir():
            tot = 0
            for r, _, fs in os.walk(p):
                for f in fs:
                    try: tot += os.path.getsize(os.path.join(r, f))
                    except OSError: pass
            res["clean"].append({"name": name, "path": p, "size": tot})
    res["note"] = "Stopped early (time limit): the numbers are partial." if stopped else ""
    res.update({"state": "done", "finished": time.time(), "files_seen": nfiles, "progress": f"Done - {nfiles:,} files read"}); write(); return res

def scan_helper():
    roots = [d.mountpoint for d in __import__("psutil").disk_partitions() if "fixed" in d.opts] if os.name == "nt" else [str(Path.home())]
    _scan_helper(roots, Path.home())

# ---------------------------------------------------------------- server side
def _py():
    py = sys.executable.replace("pythonw.exe", "python.exe")
    return (shutil.which("python") or shutil.which("py") or py) if getattr(sys, "frozen", False) else py

def _scanning():
    try:
        j = json.loads(SCAN.read_text()); return j.get("state") == "running" and time.time() - SCAN.stat().st_mtime < 30
    except Exception: return False

def start_scan():
    if _scanning(): return
    CACHE.mkdir(exist_ok=True); STOP.unlink(missing_ok=True); SCAN.write_text(json.dumps({"state": "running", "progress": "Starting…", "folders": [], "files": [], "dups": []}))
    subprocess.Popen([_py(), str(Path(__file__).resolve()), "--scan"], creationflags=(NOWIN | 0x4000 | getattr(subprocess, "DETACHED_PROCESS", 0)) if os.name == "nt" else 0, cwd=str(CACHE))

def _sz(b): return f"{b / GB:.1f} GB" if b >= GB else f"{b / 1048576:.0f} MB"

def report():
    """Plain-text PC diagnosis for Studio: quick checks now + whatever the storage scan has found so far. [(line, level)]"""
    q = quick(True); L = [("PC DIAGNOSIS", ""), ("", "")]
    av = q["defender"]; L.append(("Viruses: " + av["text"], av["level"]))
    L += [("   " + d, "") for d in av.get("details", [])]
    L += [("", ""), ("Why it may be slow:", "")] + [("  - " + r["text"], r["level"]) for r in q["reasons"]]
    L += [("", ""), (f"CPU {q['cpu']:.0f}%   RAM {q['ram']:.0f}%", "")] + [(f"  {d['drive']}  {d['free_gb']} GB free of {d['total_gb']} GB ({d['used_pct']}% used)", "warn" if d["used_pct"] > 90 else "") for d in q["drives"]]
    try: j = json.loads(SCAN.read_text())
    except Exception: j = {"state": "none"}
    L += [("", ""), ("Storage scan: " + (j.get("progress") or j["state"]), "")]
    if j["state"] in ("running", "done"):
        L += [("  Biggest folders:", "")] + [(f"    {_sz(f['size'])}  {f['path']}", "") for f in j.get("folders", [])[:10]]
        L += [("  Biggest files:", "")] + [(f"    {_sz(f['size'])}  {f['path']}", "") for f in j.get("files", [])[:10]]
        L += [("  Temp / cleanable:", "")] + [(f"    {_sz(f['size'])}  {f['name']}", "") for f in j.get("clean", [])]
        L += [(f"  Duplicate files: {len(j.get('dups', []))} groups, {_sz(j.get('reclaim', 0))} could be freed (remove them on the phone: PC health > Duplicates)", "")]
        L += [(f"    {_sz(g['size'])} x {len(g['files'])}: {g['files'][0]}", "") for g in j.get("dups", [])[:8]]
    return L

# ---------------------------------------------------------------- fixes (the only code here that removes anything)
def _recycle(paths):
    """Send files to the Recycle Bin (Windows). Returns (done, failed)."""
    if os.name != "nt":                                                  # dev/test machines: move aside instead
        trash = CACHE / "trash"; trash.mkdir(parents=True, exist_ok=True); done = []
        for i, p in enumerate(paths): shutil.move(p, trash / f"{i}-{Path(p).name}"); done.append(p)
        return done, []
    lst = CACHE / "recycle_list.txt"; lst.write_text("\n".join(paths), encoding="utf-8")
    out, err, rc = _ps("Add-Type -AssemblyName Microsoft.VisualBasic;foreach($p in Get-Content -LiteralPath '%s' -Encoding UTF8){try{[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p,'OnlyErrorDialogs','SendToRecycleBin');'OK|'+$p}catch{'ERR|'+$p}}" % str(lst).replace("'", "''"), timeout=300)
    lst.unlink(missing_ok=True)
    ok = {l[3:] for l in out.splitlines() if l.startswith("OK|")}
    return [p for p in paths if p in ok], [p for p in paths if p not in ok]

def dedupe(plan):
    """plan: [{keep, remove:[...]}]. Only files from the last scan's duplicate groups, only if the bytes are really identical to the kept copy."""
    import filecmp
    try: j = json.loads(SCAN.read_text())
    except Exception: return {"ok": False, "msg": "Scan first"}
    groups = [set(g["files"]) for g in j.get("dups", [])]
    todo, skipped, freed = [], [], 0
    for it in plan:
        keep, rm = str(it.get("keep", "")), [str(x) for x in it.get("remove", [])]
        grp = next((g for g in groups if keep in g), None)
        if not grp or not os.path.isfile(keep): skipped += rm; continue
        for p in rm:
            if p == keep or p not in grp or not os.path.isfile(p): skipped.append(p); continue
            try:
                if os.path.getsize(p) == os.path.getsize(keep) and filecmp.cmp(keep, p, shallow=False): todo.append((p, os.path.getsize(p)))   # full byte compare, every time
                else: skipped.append(p)
            except OSError: skipped.append(p)
    done, failed = _recycle([p for p, _ in todo]) if todo else ([], [])
    sizes = dict(todo); freed = sum(sizes[p] for p in done)
    gone = set(done)
    for g in j.get("dups", []): g["files"] = [f for f in g["files"] if f not in gone]
    j["dups"] = [g for g in j.get("dups", []) if len(g["files"]) > 1]; j["reclaim"] = sum(g["size"] * (len(g["files"]) - 1) for g in j["dups"])
    if j.get("state") != "running": SCAN.write_text(json.dumps(j))
    return {"ok": True, "removed": len(done), "freed": freed, "skipped": len(skipped) + len(failed), "msg": f"Moved {len(done)} duplicate file(s) to the Recycle Bin ({_sz(freed)})" + (f"; {len(skipped) + len(failed)} left alone (changed, locked or not identical)" if skipped or failed else "")}

def clean_temp():
    """Delete temp files not touched for a day (user Temp, Windows Temp). Locked/in-use files are skipped by Windows."""
    import tempfile
    n = freed = 0; cut = time.time() - 86400
    for root in {tempfile.gettempdir(), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp")}:
        for r, ds, fs in os.walk(root, topdown=False):
            for f in fs:
                p = os.path.join(r, f)
                try:
                    st = os.stat(p)
                    if st.st_mtime < cut: os.remove(p); n += 1; freed += st.st_size
                except OSError: pass
            for d in ds:
                try: os.rmdir(os.path.join(r, d))              # only succeeds when empty
                except OSError: pass
    return {"ok": True, "msg": f"Removed {n} old temp file(s), freed {_sz(freed)}"}

def empty_bin():
    out, err, rc = _ps("Clear-RecycleBin -Force -ErrorAction SilentlyContinue", timeout=120)
    return {"ok": rc == 0, "msg": "Recycle Bin emptied" if rc == 0 else "Could not empty it: " + (err or "?")[:150]}

# ---------------------------------------------------------------- web handler
def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query); act = (q.get("act") or ["quick"])[0]
    body = {}
    if method == "POST":
        try: body = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))) or b"{}")
        except Exception: body = {}
    try:
        if act == "quick": return h.send(json.dumps(quick()))
        if act == "scan_status":
            try: return h.send(SCAN.read_text())
            except OSError: return h.send(json.dumps({"state": "none"}))
        if act == "scan":
            start_scan(); return h.send('{"ok":true}')
        if act in ("dedupe", "clean_temp", "empty_bin", "startup"):
            if method != "POST" or not h.headers.get("X-PhoneDeck"): return h.send(json.dumps({"ok": False, "msg": "Refused"}), code=403)   # a custom header makes a web page elsewhere unable to call this
            if act == "startup":
                subprocess.Popen(["taskmgr.exe", "/0", "/startup"], creationflags=NOWIN); return h.send('{"ok":true,"msg":"Task Manager opened: Startup apps tab"}')
            return h.send(json.dumps(dedupe(body.get("plan", [])) if act == "dedupe" else clean_temp() if act == "clean_temp" else empty_bin()))
        if act == "stop":
            CACHE.mkdir(exist_ok=True); STOP.write_text("1")           # the helper looks for this file
            return h.send('{"ok":true}')
        if act == "av":
            p = subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-MpScan -ScanType QuickScan"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
            try: out, err = p.communicate(timeout=8)
            except subprocess.TimeoutExpired: return h.send(json.dumps({"ok": True, "msg": "Windows Defender quick scan started. It runs in the background; check again in a few minutes."}))
            if p.returncode: return h.send(json.dumps({"ok": False, "msg": "Windows would not start the scan: " + (err.decode("utf-8", "replace") or "needs administrator rights (PhoneDeck.bat > 5)")[:200]}))
            return h.send(json.dumps({"ok": True, "msg": "Quick scan finished."}))
        if act == "open":
            path = str(body.get("path", "")); known = set()
            try:
                j = json.loads(SCAN.read_text()); known = {f["path"] for f in j.get("files", [])} | {f["path"] for g in j.get("dups", []) for f in [{"path": x} for x in g["files"]]} | {f["path"] for f in j.get("folders", [])} | {f["path"] for f in j.get("clean", [])}
            except Exception: pass
            if path not in known: return h.send(json.dumps({"ok": False, "msg": "That path is not from the last scan"}), code=400)
            subprocess.Popen(["explorer", "/select,", path] if Path(path).is_file() else ["explorer", path], creationflags=NOWIN)
            return h.send('{"ok":true}')
        h.send(json.dumps({"error": "unknown action"}), code=400)
    except Exception as e:
        h.send(json.dumps({"error": f"{type(e).__name__}: {e}"}), code=500)

if __name__ == "__main__":
    if "--scan" in sys.argv: scan_helper()
    else:                                                       # self-check
        v = defender_verdict({"AntivirusEnabled": True, "RealTimeProtectionEnabled": True, "AntivirusSignatureAge": 1, "QuickScanAge": 2}, []); assert v["level"] == "ok", v
        v = defender_verdict({"AntivirusEnabled": True, "RealTimeProtectionEnabled": False, "AntivirusSignatureAge": 30}, [{"name": "Trojan:Win32/X", "active": True}]); assert v["level"] == "bad" and "Trojan" in v["text"], v
        r = slow_reasons([("MsMpEng.exe", 70, 300), ("game.exe", 5, 9000)], 93, {"C:\\": 4}, 9, 20, 16)
        assert r[0]["level"] == "bad" and "Defender" in r[0]["text"] and any("almost full" in x["text"] for x in r) and any("restart" in x["text"].lower() or "restarted" in x["text"] for x in r), r
        print("ok")

def selftest():
    q = quick(); return "ok", f"quick check works, {len(q['reasons'])} finding(s)"
