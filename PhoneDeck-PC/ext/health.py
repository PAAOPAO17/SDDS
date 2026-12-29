"""PC health: is Windows Defender protecting this PC (and did it find anything), what is slowing it down right now, what takes the space, and which files are duplicated.
GET ?act=quick (fast, cached)   GET ?act=scan_status   POST ?act=scan | stop | av (Defender quick scan) | open {path}
GET ?act=problems[&fresh=1] (every problem found, with its fixes)
POST (header X-PhoneDeck) act=dedupe {plan:[{keep,remove}]} | clean_temp | empty_bin | startup | fix {id} (one of the fixes that act=problems offered)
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
    act = [t for t in threats if t.get("active") and not t.get("gone")]; gone = [t for t in threats if t.get("active") and t.get("gone")]
    if gone: d.append("Its file is gone, but Windows still lists it: " + ", ".join(sorted({t["name"] for t in gone}))[:120])
    if act: d.clear(); bad("bad", "Threat found and still active: " + ", ".join(sorted({t["name"] for t in act}))[:120])
    elif len(threats) > len(gone): done = [t for t in threats if t not in gone]; d.append(f"{len(done)} threat(s) found earlier and handled: " + ", ".join(sorted({t['name'] for t in done}))[:120])
    if not st: bad("warn", "Could not read Windows Defender (another antivirus may be in charge)"); return {"level": lvl, "text": d[0], "details": d}
    if st.get("AntivirusEnabled") is False or st.get("RealTimeProtectionEnabled") is False: bad("warn", "Real-time protection is OFF")
    age = st.get("AntivirusSignatureAge")
    if isinstance(age, int) and age > 7: bad("warn", f"Virus definitions are {age} days old")
    qa = st.get("QuickScanAge")
    if isinstance(qa, int) and 14 < qa < 3000: d.append(f"Last quick scan {qa} days ago")
    text = d[0] if lvl != "ok" else "Protected: Windows Defender is on and definitions are up to date" + ("" if gone else ", nothing found")
    return {"level": lvl, "text": text, "details": d or [text]}

def defender():
    none = {"threats": []}
    try: out, err, rc = _ps("$s=Get-MpComputerStatus|Select AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureAge,QuickScanAge,FullScanAge;"
                      "$t=@(Get-MpThreat -ErrorAction SilentlyContinue|Select ThreatID,ThreatName,IsActive,Resources);"
                      "$d=@(Get-MpThreatDetection -ErrorAction SilentlyContinue|Sort-Object InitialDetectionTime -Descending|Select -First 40 ThreatID,Resources,ProcessName,@{n='When';e={'{0:s}' -f $_.InitialDetectionTime}});"
                      "@{s=$s;t=$t;d=$d}|ConvertTo-Json -Depth 4 -Compress")
    except Exception: return defender_verdict(None, []) | none
    try: j = json.loads(out)
    except Exception: return defender_verdict(None, []) | none
    T = threat_list(_list(j.get("t")), _list(j.get("d"))); return defender_verdict(j.get("s"), T) | {"threats": T}

# ---------------------------------------------------------------- why is it slow
def slow_reasons(procs, ram_pct, free, uptime_d, startup_n, cpus):
    """procs: [(name, cpu% of one core, ram MB)] -> [{level, text}] in order of importance"""
    r = []
    for n, c, m in sorted(procs, key=lambda p: -p[1])[:3]:
        c /= cpus or 1                        # share of the whole processor: one busy core does not slow a PC down
        if c >= 25: r.append({"level": "warn" if c < 60 else "bad", "text": f"{n} is using {c:.0f}% of the processor" + (f" - {KNOWN[n.lower()]}" if n.lower() in KNOWN else "")})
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

def startup_count(): return sum(i["on"] for i in startup_items())      # the ones switched off in Task Manager do not count

def quick(force=False):
    import psutil
    old = {}
    try: old = json.loads(QUICK.read_text())
    except Exception: pass
    if not force and time.time() - old.get("at", 0) < 20 and "big" in old: return old
    if time.time() - old.get("defender_at", 0) > 300 or force or "threats" not in old["defender"]: av, av_at = defender(), time.time()       # Defender is slow to ask: every 5 min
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
           "cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent, "uptime": round((time.time() - psutil.boot_time()) / 86400, 1), "big": [{"name": n, "mb": round(m)} for n, c, m in sorted(procs, key=lambda p: -p[2])[:4]],
           "top": [{"name": n, "cpu": round(c), "share": round(c / (psutil.cpu_count() or 1)), "mb": round(m)} for n, c, m in sorted(procs, key=lambda p: -p[1])[:5]]}
    CACHE.mkdir(exist_ok=True); QUICK.write_text(json.dumps(res)); return res

# ---------------------------------------------------------------- storage + duplicates (helper process, read-only)
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "$windows.~bt", "recovery", "config.msi", "msocache"}   # system folders, only when directly under a drive
STOP = CACHE / "health_scan.stop"
AWAY = 0x1000 | 0x40000 | 0x400000                       # Windows marks: the content is not on this PC (OneDrive online-only, a linked phone). Opening such a file downloads it or asks for the phone
def elsewhere(p):
    """Inside Windows' CrossDevice folder: files of a linked phone. Never touch them: every read makes Windows ask for the phone, and removing one removes it from the phone."""
    return "crossdevice" in re.split(r"[\\/]", str(p).lower())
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
                    if e.name.lower() in SKIP_DIRS and str(d) in top or e.name.lower() == "crossdevice": continue
                    stack.append(Path(e.path))
                elif e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False); s = st.st_size; nfiles += 1
                    if getattr(st, "st_file_attributes", 0) & AWAY: continue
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
    q = quick(); L = [("PC DIAGNOSIS", ""), ("", "")]
    try: P = json.loads(PROBS.read_text(encoding="utf-8"))["problems"]
    except Exception: P = []
    for p in P: L += [(p["title"], p["level"]), ("   " + p["why"], "")] + [("   - " + i, "") for i in p["items"]] + [("", "")]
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
        if not grp or elsewhere(keep) or not os.path.isfile(keep): skipped += rm; continue
        for p in rm:
            if p == keep or p not in grp or elsewhere(p) or elsewhere(keep) or not os.path.isfile(p): skipped.append(p); continue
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

# ---------------------------------------------------------------- problems: what is wrong, in plain words, and what can be done about it
PROBS, DEEP = CACHE / "health_problems.json", CACHE / "health_deep.json"
HOME_DIRS = [str(CACHE.parent), r"C:\PC-Remote"]          # our own software: a hit in here may be a false alarm
OPEN = {"open_security": "windowsdefender://threat", "open_protection": "windowsdefender://threatsettings", "open_firewall": "windowsdefender://network", "open_storage": "ms-settings:storagesense",
        "open_update": "ms-settings:windowsupdate", "open_net": "ms-settings:network-status", "open_devices": "devmgmt.msc"}
NEVER_CLOSE = {"system", "registry", "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "python.exe", "pythonw.exe", "phonedeck.exe", "deck.exe", "?"}
KEEP_STARTUP = ("securityhealth", "phonedeck", "deck", "pc-remote", "pcremote", "rtkaud", "realtek")

def is_admin():
    try:
        import ctypes; return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def parse_resource(r):
    """One 'resource' as Windows Defender writes it (file:_C:\\x.ps1, containerfile:_C:\\a.zip->b.ps1, CmdLine:_powershell ..., amsi:_...) -> {kind: file|command|other, text}"""
    m = re.match(r"(?s)([A-Za-z]+):_?(.*)", str(r)); k, v = (m.group(1).lower(), m.group(2)) if m and len(m.group(1)) > 1 else ("file", str(r))
    if k in ("file", "containerfile", "webfile"): return {"kind": "file", "text": v.split("->")[0].split("|")[0]}
    if k == "amsi" and re.fullmatch(r"(?i)[a-z]:\\[^|<>\"]+\.(ps1|psm1|bat|cmd|vbs|js|py)", v): return {"kind": "script", "text": v}      # a script Windows stopped while it ran
    return {"kind": "command" if k in ("cmdline", "amsi", "process") else "other", "text": v}

def threat_list(threats, detections):
    """Joins Get-MpThreat with Get-MpThreatDetection -> [{name, active, when, where: [{kind, text, exists, ours}]}]"""
    out = []
    for t in threats:
        det = [d for d in detections if d.get("ThreatID") == t.get("ThreatID")]; seen, where = set(), []
        for r in [x for d in det for x in _list(d.get("Resources"))] + _list(t.get("Resources")):
            p = parse_resource(r)
            if p["text"].lower() in seen: continue
            seen.add(p["text"].lower()); p["exists"] = p["kind"] in ("file", "script") and os.path.exists(p["text"])
            p["ours"] = any(h.lower() in p["text"].lower() for h in HOME_DIRS); where.append(p)
        by = sorted({d["ProcessName"] for d in det if d.get("ProcessName") and d["ProcessName"].lower() != "unknown"})
        when = max([d.get("When") or "" for d in det], default="")
        # Windows keeps a case open when it could not clean the file up itself, even after the file was deleted. Closed for us: every file is gone and nothing was seen for a day
        gone = bool(where) and all(w["kind"] in ("file", "script") and not w["exists"] for w in where) and "" < when < time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 86400))
        out.append({"name": t.get("ThreatName", "?"), "active": bool(t.get("IsActive")), "gone": gone, "when": when, "by": by[:3], "count": len(det), "where": where[:12]})
    return out

def startup_items():
    """Programs that start with Windows, with their on/off state (the same switch Task Manager uses): [{id, name, on, admin}]"""
    out = []
    try: import winreg as W
    except ImportError: return out
    run, ap = r"Software\Microsoft\Windows\CurrentVersion\Run", r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
    def is_on(hive, sub, name):
        try:
            with W.OpenKey(hive, ap + "\\" + sub) as k: return not (W.QueryValueEx(k, name)[0] or b"\2")[0] & 1
        except OSError: return True
    for tag, hive, key, sub in (("U", W.HKEY_CURRENT_USER, run, "Run"), ("M", W.HKEY_LOCAL_MACHINE, run, "Run"), ("W", W.HKEY_LOCAL_MACHINE, run.replace("Software", r"Software\WOW6432Node", 1), "Run32")):
        try:
            with W.OpenKey(hive, key) as k: names = [W.EnumValue(k, i)[0] for i in range(W.QueryInfoKey(k)[1])]
        except OSError: continue
        out += [{"id": f"{tag}|{n}", "name": n, "on": is_on(hive, sub, n), "admin": tag != "U"} for n in names if n]
    try: out += [{"id": f"F|{f.name}", "name": f.stem, "on": is_on(W.HKEY_CURRENT_USER, "StartupFolder", f.name), "admin": False}
                 for f in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup").glob("*") if f.name.lower() != "desktop.ini"]
    except OSError: pass
    return out

def startup_off(sid):
    import struct, winreg as W
    tag, name = sid.split("|", 1); hive = W.HKEY_CURRENT_USER if tag in "UF" else W.HKEY_LOCAL_MACHINE
    if not any(i["id"] == sid for i in startup_items()): return {"ok": False, "msg": "That program is no longer in the list"}
    try:
        with W.CreateKeyEx(hive, r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved" + "\\" + {"U": "Run", "F": "StartupFolder", "M": "Run", "W": "Run32"}[tag], 0, W.KEY_SET_VALUE) as k:
            W.SetValueEx(k, name, 0, W.REG_BINARY, struct.pack("<IQ", 3, int((time.time() + 11644473600) * 10 ** 7)))
    except PermissionError: return {"ok": False, "msg": "Windows wants administrator rights for this one. Use Startup apps in Task Manager."}
    return {"ok": True, "msg": f"{name} no longer starts with Windows. You can turn it back on in Task Manager > Startup apps."}

def bin_size():
    try:
        import ctypes
        class I(ctypes.Structure): _fields_ = [("cb", ctypes.c_ulong), ("size", ctypes.c_longlong), ("n", ctypes.c_longlong)]
        i = I(); i.cb = ctypes.sizeof(i); return i.size if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(i)) == 0 else 0
    except Exception: return 0

def temp_size():
    import tempfile
    tot, cut, t0 = 0, time.time() - 86400, time.time()
    for root in {tempfile.gettempdir(), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp")}:
        for r, _, fs in os.walk(root):
            if time.time() - t0 > 8: return tot
            for f in fs:
                try: s = os.stat(os.path.join(r, f)); tot += s.st_size if s.st_mtime < cut else 0
                except OSError: pass
    return tot

def network():
    import socket
    def ok(fn):
        try: fn(); return True
        except OSError: return False
    return {"net": any(ok(lambda a=a: socket.create_connection((a, 443), 3).close()) for a in ("1.1.1.1", "8.8.8.8")), "dns": ok(lambda: socket.getaddrinfo("www.microsoft.com", 443))}

DEEP_PS = r"""$ErrorActionPreference='SilentlyContinue';$o=@{}
$o.reboot=(Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
$o.disks=@(Get-PhysicalDisk|ForEach-Object{@{name="$($_.FriendlyName)";health="$($_.HealthStatus)"}})
$o.devices=@(Get-PnpDevice -PresentOnly -Status ERROR|Where-Object{[int]$_.Problem -ne 22}|ForEach-Object{@{name="$($_.FriendlyName)";code=[int]$_.Problem}})
$o.firewall=@(Get-NetFirewallProfile|Where-Object{"$($_.Enabled)" -eq 'False'}|ForEach-Object{"$($_.Name)"})
$o.bsod=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-WER-SystemErrorReporting';Id=1001;StartTime=(Get-Date).AddDays(-14)}|ForEach-Object{'{0:s}' -f $_.TimeCreated})
$o.power=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=(Get-Date).AddDays(-14)}|ForEach-Object{'{0:s}' -f $_.TimeCreated})
$o.crashes=@(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error';Id=1000;StartTime=(Get-Date).AddDays(-7)} -MaxEvents 200|Group-Object {"$($_.Properties[0].Value), in $($_.Properties[3].Value)"}|Sort-Object Count -Descending|Select-Object -First 5|ForEach-Object{@{name=$_.Name;n=$_.Count;last='{0:s}' -f ($_.Group|Sort-Object TimeCreated|Select-Object -Last 1).TimeCreated}})
$o|ConvertTo-Json -Depth 4 -Compress"""

def deep(force=False):
    """The slower checks (10 to 20 s): only when someone asks, kept for 10 minutes."""
    if not force:
        try:
            j = json.loads(DEEP.read_text(encoding="utf-8"))
            if time.time() - j["at"] < 600: return j
        except Exception: pass
    try: j = json.loads(_ps(DEEP_PS, 60)[0])
    except Exception as e: j = {"error": f"{type(e).__name__}"}
    j.update(network()); j.update({"at": time.time(), "bin": bin_size(), "temp": temp_size(), "startup": startup_items()})
    CACHE.mkdir(exist_ok=True); DEEP.write_text(json.dumps(j), encoding="utf-8"); return j

def find_problems(q, d, scan=None, admin=False):
    """q: quick(), d: deep(), scan: the last storage scan -> [{id, level, title, why, items, fixes: [{id, label, ask}], rows: [{id, name, label}]}], worst first. Only reads."""
    P = []
    F = lambda i, label, ask="": {"id": i, "label": label, "ask": ask}
    def add(i, level, title, why, items=(), fixes=(), rows=()): P.append({"id": i, "level": level, "title": title, "why": why, "items": list(items), "fixes": list(fixes), "rows": list(rows)})
    av = q["defender"]; sec = F("open_security", "Open Windows Security")
    act = [t for t in av.get("threats", []) if t["active"]]
    for n, t in enumerate(act):
        W, files = t["where"], [w for w in t["where"] if w["kind"] in ("file", "script")]; ran = any(w["kind"] == "script" for w in files); here = [w for w in files if w["exists"]]; ours = any(w["ours"] for w in W)
        why = ("Windows stopped this script when it ran. The script is still on the PC." if here and ran else "Windows found this in a file that is still on the PC." if here else "The file it was found in is gone or blocked, but Windows has not closed the case. Removing it or running a full scan clears that." if files
               else "Windows flagged a command that was run, not a file. A full scan looks for the program that ran it." if any(w["kind"] == "command" for w in W) else "Windows did not say which file it is. Windows Security shows more.")
        if "killav" in t["name"].lower(): why += " This name is used for scripts that try to switch off virus protection."
        if ours: why += " It is in the folder of your own deck software, so it may be a false alarm. Have it checked before you remove it."
        it = [("Command: " if w["kind"] == "command" else "") + w["text"][:300] + (" (gone)" if w["kind"] in ("file", "script") and not w["exists"] else "") for w in W[:6]]
        if t["when"]: it.append("Last seen " + t["when"].replace("T", " ")[:16] + (f", {t['count']} times" if t["count"] > 1 else ""))
        if t["by"]: it.append("Started by " + ", ".join(t["by"]))
        rm = F("threat_remove", "Remove it", ("One of these files belongs to your deck software, which may stop working without it. " if any(w["ours"] for a in act for w in a["where"]) else "") + "Windows Defender will clean up everything it lists as active (" + ", ".join(sorted({a["name"] for a in act}))[:160] + "). A removed file may not come back.")
        show = [F(f"threat_show:{n}", "Show the file")] if here else []
        if t.get("gone"): add(f"threat{n}", "warn", "Old threat, file already gone: " + t["name"], "The file is not on the PC any more and it has not been seen again, but Windows has not closed the case. You can leave it. A full scan makes sure nothing else is left.", it, [F("scan_full", "Full scan"), sec]); continue
        add(f"threat{n}", "bad", "Threat found: " + t["name"], why, it, show + [sec, rm] if ours else [rm] + show + [F("scan_full", "Full scan"), sec])
    if av["level"] == "bad" and not act: add("threat", "bad", av["text"], "Windows Security shows where it is.", (), [sec])
    for x in av["details"]:
        if x.startswith("Real-time protection"): add("rtp", "bad", "Virus protection is off", "New files are not being checked. Turn on Real-time protection in Windows Security.", (), [F("open_protection", "Open that setting")])
        elif x.startswith("Virus definitions"): add("defs", "warn", x, "Windows cannot recognise new viruses until these are updated.", (), [F("update_defs", "Update them now")])
        elif x.startswith("Last quick scan"): add("oldscan", "warn", x, "A quick scan checks the usual hiding places in a few minutes.", (), [F("scan_quick", "Quick scan")])
        elif x.startswith("Could not read"): add("av", "warn", "Could not read Windows Defender", "Another antivirus may be in charge, or the Defender service is not running.", (), [sec])
    for x in d.get("disks", []):
        if x["health"] not in ("", "Healthy", "Unknown"): add("disk:" + x["name"], "bad", f"The disk {x['name']} reports a fault", f"Windows calls it {x['health']}. Copy your important files to another disk first. Nothing here can repair it.")
    if d.get("firewall"): add("firewall", "bad", "The firewall is off", "Off for these networks: " + ", ".join(d["firewall"]) + ".", (), [F("open_firewall", "Open that setting")])
    for x in q["drives"]:
        fr = 100 - x["used_pct"]
        if fr >= 10: continue
        it, sysd = [], x["drive"][:1].upper() == (os.environ.get("SystemDrive", "C:")[:1]).upper()
        if sysd: it = [f"{_sz(d.get('temp', 0))} of old temp files", f"{_sz(d.get('bin', 0))} in the Recycle Bin"]
        if scan and scan.get("state") == "done":
            it += [f"{_sz(f['size'])} in {f['path']}" for f in scan.get("folders", []) if f["path"][:1].upper() == x["drive"][:1].upper()][:5]
            if scan.get("reclaim"): it.append(f"{_sz(scan['reclaim'])} of duplicate files")
        fx = [F("clean_temp", "Clean temp files", "This deletes temp files that nothing touched for a day.")] if sysd and d.get("temp", 0) > 50 << 20 else []
        if d.get("bin", 0) > 50 << 20: fx.append(F("empty_bin", "Empty Recycle Bin", f"This deletes everything in the Recycle Bin for good ({_sz(d['bin'])}, all drives)."))
        fx.append(F("scan_storage", "Find what takes the space")); fx.append(F("open_storage", "Windows storage settings"))
        add("space:" + x["drive"], "bad" if fr < 5 else "warn", f"Drive {x['drive']} is almost full", f"{x['free_gb']} GB of {x['total_gb']} GB is free. Windows needs room to update and run well.", it, fx)
    if d and d.get("net") is False: add("net", "bad", "No internet connection", "The PC could not reach the internet.", (), [F("open_net", "Open network settings")])
    elif d and d.get("dns") is False: add("dns", "bad", "Website names do not work", "The connection works but names cannot be looked up. Clearing the saved names often fixes it.", (), [F("flush_dns", "Clear saved names"), F("open_net", "Open network settings")])
    if q["ram"] >= 85: add("ram", "bad" if q["ram"] >= 92 else "warn", f"Memory is {q['ram']:.0f}% full", "Close what you do not need.", [f"{b['name']}  {b['mb'] / 1024:.1f} GB" for b in q.get("big", [])], [F("open_tasks", "Open Task Manager")])
    for t in q["top"]:
        if t.get("share", 0) < 25: continue
        n = t["name"]; known = KNOWN.get(n.lower())
        add("cpu:" + n, "warn", f"{n} keeps the processor busy", f"It uses {t['share']}% of the whole processor right now" + (f", because {known}. That passes by itself." if known else "."), (),
            ([] if known or n.lower() in NEVER_CLOSE else [F("close:" + n, "Close " + n, f"This asks every {n} window to close. Save your work there first.")]) + [F("open_tasks", "Open Task Manager")])
    if d.get("bsod"): add("bsod", "bad", f"Windows crashed {len(d['bsod'])} time(s) in the last 14 days", "Usually a driver, or faulty memory. Install the waiting updates first.", ["Crashed " + x.replace("T", " ")[:16] for x in d["bsod"][:4]], [F("open_update", "Windows Update"), F("open_reliability", "Crash history")])
    elif len(d.get("power", [])) >= 2: add("power", "warn", f"The PC went off without shutting down {len(d['power'])} times in 14 days", "A power cut, a held power button, overheating or a weak power supply.", [x.replace("T", " ")[:16] for x in d["power"][:4]], [F("open_reliability", "Crash history")])
    cr = [x for x in d.get("crashes", []) if x["n"] >= 3 and x.get("last", "9") > time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() - 2 * 86400))]      # quiet for two days = solved
    if cr: add("crash", "warn", "Some programs keep crashing", "Updating or reinstalling them usually helps.", [f"{x['name']}  {x['n']} times in 7 days, last on {x.get('last', '?').replace('T', ' ')[:16]}" for x in cr], [F("open_reliability", "Crash history")])
    if d.get("devices"): add("devices", "warn", f"{len(d['devices'])} device(s) do not work properly", "Their driver is missing or broken. Windows Update often has it.", [f"{x['name'] or 'Unknown device'} (code {x['code']})" for x in d["devices"][:8]], [F("open_devices", "Device Manager"), F("open_update", "Windows Update")])
    if d.get("reboot"): add("reboot", "warn", "Windows is waiting for a restart", "Updates finish when you restart the PC from the Start menu.")
    elif q.get("uptime", 0) >= 7: add("uptime", "warn", f"Not restarted for {q['uptime']:.0f} days", "Choose Restart in the Start menu. Shut down does not clear everything.")
    on = [s for s in d.get("startup", []) if s["on"]]
    if len(on) >= 15:
        rows = [{"id": "startup_off:" + s["id"], "name": s["name"], "label": "Turn off"} for s in on if (admin or not s["admin"]) and not any(k in s["name"].lower() for k in KEEP_STARTUP)]
        add("startup", "warn", f"{len(on)} programs start with Windows", "Turn off the ones you do not need right away. They still work when you open them." + ("" if len(rows) == len(on) else " The others can be changed in Task Manager."), (), [F("startup", "Open Startup apps")], rows)
    return sorted(P, key=lambda p: p["level"] != "bad")

def problems(force=False):
    q, d = quick(force), deep(force)
    try: s = json.loads(SCAN.read_text())
    except Exception: s = None
    res = {"at": time.time(), "problems": find_problems(q, d, s, is_admin()), "partial": bool(d.get("error")), "admin": is_admin()}
    CACHE.mkdir(exist_ok=True); PROBS.write_text(json.dumps(res), encoding="utf-8"); return res

def _elevated(script, timeout=300):
    """Runs one fixed command with administrator rights: directly when we have them, else Windows asks on the PC. -> (ok, message when not)"""
    try: out, err, rc = _ps(script if is_admin() else "try{Start-Process powershell -Verb RunAs -Wait -ErrorAction Stop -ArgumentList '-NoProfile','-Command','%s'}catch{[Console]::Error.Write($_.Exception.Message);exit 1}" % script.replace("'", "''"), timeout)
    except subprocess.TimeoutExpired: return False, "Nobody answered the Windows question on the PC, or it takes very long. Check again in a few minutes."
    return rc == 0, "" if rc == 0 else "Windows did not do it: " + (err or "you chose No on the PC")[:200]

def _mp_scan(kind):
    p = subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-MpScan -ScanType " + kind], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    try: _, err = p.communicate(timeout=8)
    except subprocess.TimeoutExpired: return {"ok": True, "msg": "Full scan started. It can take an hour or more, and you can keep using the PC." if kind == "FullScan" else "Quick scan started. Check again in a few minutes."}
    return {"ok": False, "msg": "Windows would not start the scan: " + (err.decode("utf-8", "replace").strip() or "?")[:200]} if p.returncode else {"ok": True, "msg": "Scan finished."}

def fix(fid):
    """Does one fix. Only something the last check really offered is accepted, so nothing else can be asked for."""
    try: P = json.loads(PROBS.read_text(encoding="utf-8"))["problems"]
    except Exception: P = []
    if fid not in {f["id"] for p in P for f in p["fixes"] + p["rows"]}: return {"ok": False, "msg": "That is not in the last check. Check again first."}
    name, _, arg = fid.partition(":")
    if name in OPEN: os.startfile(OPEN[name]); return {"ok": True, "msg": "Opened on the PC"}
    if name in ("open_tasks", "startup"): subprocess.Popen(["taskmgr.exe"] + (["/0", "/startup"] if name == "startup" else []), creationflags=NOWIN) if is_admin() else os.startfile("taskmgr.exe", "open", "/0 /startup" if name == "startup" else ""); return {"ok": True, "msg": "Task Manager opened on the PC"}
    if name == "open_reliability": subprocess.Popen(["perfmon.exe", "/rel"], creationflags=NOWIN) if is_admin() else os.startfile("perfmon.exe", "open", "/rel"); return {"ok": True, "msg": "Crash history opened on the PC"}
    if name == "scan_storage": start_scan(); return {"ok": True, "msg": "Looking for what takes the space. This takes a few minutes."}
    if name in ("scan_quick", "scan_full"): return _mp_scan("FullScan" if name == "scan_full" else "QuickScan")
    if name == "startup_off": r = startup_off(arg); DEEP.unlink(missing_ok=True); return r
    if name in ("clean_temp", "empty_bin"): r = clean_temp() if name == "clean_temp" else empty_bin(); DEEP.unlink(missing_ok=True); QUICK.unlink(missing_ok=True); return r
    if name == "flush_dns":
        rc = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, creationflags=NOWIN).returncode; DEEP.unlink(missing_ok=True)
        return {"ok": rc == 0, "msg": "Saved names cleared. Try a website now." if rc == 0 else "Windows could not clear them"}
    if name == "close":
        import psutil
        if arg.lower() in NEVER_CLOSE or arg.lower() in KNOWN: return {"ok": False, "msg": "That one belongs to Windows or to the deck"}
        subprocess.run(["taskkill", "/IM", arg], capture_output=True, creationflags=NOWIN); time.sleep(3); QUICK.unlink(missing_ok=True)      # no /F: the program may still ask to save
        left = any((p.info["name"] or "").lower() == arg.lower() for p in psutil.process_iter(["name"]))
        return {"ok": not left, "msg": f"{arg} is still open. It may be asking you to save." if left else f"{arg} closed"}
    if name == "update_defs":
        out, err, rc = _ps("try{Update-MpSignature -ErrorAction Stop}catch{[Console]::Error.Write($_.Exception.Message);exit 1}", 240); QUICK.unlink(missing_ok=True)
        return {"ok": rc == 0, "msg": "Virus definitions updated" if rc == 0 else "Windows could not update them: " + err[:200]}
    act = [t for t in defender().get("threats", []) if t["active"]]
    if name == "threat_show":
        f = next((w["text"] for t in act[int(arg):int(arg) + 1] for w in t["where"] if w["kind"] in ("file", "script") and w["exists"]), None)
        if not f: return {"ok": False, "msg": "The file is not there any more"}
        subprocess.Popen(f'explorer /select,"{f}"'); return {"ok": True, "msg": "Its folder is open on the PC. Do not open the file itself."}
    if name == "threat_remove":
        ok, why = _elevated("Remove-MpThreat"); QUICK.unlink(missing_ok=True)
        if not ok: return {"ok": False, "msg": why}
        left = [t["name"] for t in defender().get("threats", []) if t["active"]]
        return {"ok": not left, "msg": "Windows still lists " + ", ".join(left)[:120] + ". Run a full scan, then restart the PC." if left else "Removed. Windows lists no active threat now."}
    return {"ok": False, "msg": "Unknown fix"}

# ---------------------------------------------------------------- web handler
def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query); act = (q.get("act") or ["quick"])[0]
    body = {}
    if method == "POST":
        try: body = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))) or b"{}")
        except Exception: body = {}
    try:
        if act == "quick": return h.send(json.dumps(quick()))
        if act == "problems": return h.send(json.dumps(problems((q.get("fresh") or [""])[0] == "1")))
        if act == "scan_status":
            try: return h.send(SCAN.read_text())
            except OSError: return h.send(json.dumps({"state": "none"}))
        if act == "scan":
            start_scan(); return h.send('{"ok":true}')
        if act in ("dedupe", "clean_temp", "empty_bin", "startup", "fix"):
            if method != "POST" or not h.headers.get("X-PhoneDeck"): return h.send(json.dumps({"ok": False, "msg": "Refused"}), code=403)   # a custom header makes a web page elsewhere unable to call this
            if act == "fix": return h.send(json.dumps(fix(str(body.get("id", "")))))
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
            if path not in known or elsewhere(path): return h.send(json.dumps({"ok": False, "msg": "That path is not from the last scan"}), code=400)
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
        r = slow_reasons([("MsMpEng.exe", 1200, 300), ("game.exe", 5, 9000)], 93, {"C:\\": 4}, 9, 20, 16)
        assert r[0]["level"] == "bad" and "Defender" in r[0]["text"] and any("almost full" in x["text"] for x in r) and any("restart" in x["text"].lower() or "restarted" in x["text"] for x in r), r
        assert slow_reasons([("claude.exe", 83, 589)], 50, {}, 1, 2, 16)[0]["level"] == "ok"
        assert parse_resource(r"file:_C:\a\b.ps1") == {"kind": "file", "text": r"C:\a\b.ps1"} and parse_resource(r"containerfile:_C:\a.zip->x/b.ps1")["text"] == r"C:\a.zip" and parse_resource("CmdLine:_C:\\x.exe -a")["kind"] == "command" and parse_resource(r"C:\a.ps1")["text"] == r"C:\a.ps1"
        assert parse_resource(r"amsi:_C:\PC-Remote\setup.ps1")["kind"] == "script" and parse_resource(r"amsi:_\Device\x\powershell.exe")["kind"] == "command"
        T = threat_list([{"ThreatID": 1, "ThreatName": "Trojan:PowerShell/Killav", "IsActive": True}], [{"ThreatID": 1, "Resources": [r"file:_C:\PC-Remote\a.ps1"], "ProcessName": "Unknown", "When": time.strftime("%Y-%m-%dT%H:%M:%S")}])
        det = lambda when, res: threat_list([{"ThreatID": 1, "ThreatName": "Trojan:X", "IsActive": True}], [{"ThreatID": 1, "Resources": res, "When": when}]); fine = {"AntivirusEnabled": True, "RealTimeProtectionEnabled": True}
        assert defender_verdict(fine, det("2026-01-01T10:00:00", [r"file:_C:\no\a.ps1"]))["level"] == "ok"                                            # deleted long ago
        assert defender_verdict(fine, det(time.strftime("%Y-%m-%dT%H:%M:%S"), [r"file:_C:\no\a.ps1"]))["level"] == "bad"                             # seen just now
        assert defender_verdict(fine, det("2026-01-01T10:00:00", [r"file:_C:\no\a.ps1", r"CmdLine:_C:\x.exe -a"]))["level"] == "bad"                 # a command, not only a file
        assert defender_verdict(fine, det("2026-01-01T10:00:00", ["file:_" + __file__.replace("/", os.sep)]))["level"] == "bad" and defender_verdict(fine, det("2026-01-01T10:00:00", []))["level"] == "bad"
        q = {"defender": defender_verdict({}, T) | {"threats": T}, "drives": [{"drive": "C:\\", "free_gb": 40, "total_gb": 465, "used_pct": 91}], "ram": 50, "top": [], "uptime": 1}
        P = find_problems(q, {"temp": 1 << 30, "bin": 1 << 30, "net": True, "dns": True}); ids = [f["id"] for p in P for f in p["fixes"]]
        assert P[0]["level"] == "bad" and "false alarm" in P[0]["why"] and "deck software" in P[0]["fixes"][-1]["ask"] and {"threat_remove", "clean_temp", "empty_bin"} <= set(ids), P
        assert all(f["ask"] for p in P for f in p["fixes"] if f["id"] in ("threat_remove", "clean_temp", "empty_bin"))
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            for f in ("a/1.bin", "a/2.bin", "CrossDevice/Phone/3.bin"): (Path(t) / f).parent.mkdir(parents=True, exist_ok=True); (Path(t) / f).write_bytes(b"x" * (2 << 20))
            j = _scan_helper([t], t, write=lambda: None); assert j["files_seen"] == 2 and "CrossDevice" not in json.dumps(j) and len(j["dups"]) == 1 and len(j["dups"][0]["files"]) == 2, j
        assert elsewhere(r"C:\Users\x\CrossDevice\Phone\a.mp3") and not elsewhere(r"C:\Users\x\a.mp3")
        print("ok")

def selftest():
    q = quick(); return "ok", f"quick check works, {len(q['reasons'])} finding(s)"
