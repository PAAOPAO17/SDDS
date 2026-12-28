"""DECK guard: watches this PC for signs of malware, next to Windows Defender and never instead of it.
It looks at what starts with Windows, what is running, what lands in the usual download places, what Defender writes in its log, and whether your documents are being scrambled.
It only READS. It never deletes, moves, blocks or uploads anything and changes no Windows setting. A file that looks odd is shown to the Defender on this PC with "take no action".
Runs as one quiet thread inside the PhoneDeck tray app (server.start). Results: cache/guard.json (stays on this PC). Web side: ext/guard.py -> handle()
GET /api/x/guard   POST (header X-PhoneDeck) act=ok {id} | show {id} | check {paths} | pause {on}"""
import base64, csv, io, json, os, re, struct, subprocess, sys, threading, time, traceback, urllib.parse
from pathlib import Path
from paths import ROOT, DATA

STATE = DATA / "cache" / "guard.json"
NT = os.name == "nt"
NOWIN, IDLE = getattr(subprocess, "CREATE_NO_WINDOW", 0), 0x40 if NT else 0      # helpers run at the lowest priority
AWAY = 0x1000 | 0x40000 | 0x400000        # content is not on this PC (OneDrive online-only, a linked phone): opening it would download it
POP = None                                # tray.py puts the tray icon's notify() here
TICK, SLOW, DEEP = 15, 60, 300            # seconds between looks: programs and new files / Defender's log and startup places / services and tasks
VER = 2                                   # raise it when the rules change so much that the notes must start afresh
BAD, WARN = 70, 40                        # points from which something is an alert / worth a look
WIN = os.environ.get("SystemRoot", r"C:\Windows")

def low(p): return str(p).replace("/", "\\").lower()
def away(p): return "crossdevice" in low(p).split("\\")        # a linked phone's files: never touched
def ours(p): return low(ROOT) in low(p)

# ---------------------------------------------------------------- judging (no Windows needed, so it can be tested anywhere)
RUNS = (".exe", ".scr", ".com", ".pif", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta", ".lnk", ".jar", ".dll")
SYSTEM = {"svchost.exe", "lsass.exe", "csrss.exe", "winlogon.exe", "services.exe", "smss.exe", "wininit.exe", "explorer.exe", "dwm.exe", "taskhostw.exe", "runtimebroker.exe", "spoolsv.exe", "sihost.exe", "fontdrvhost.exe", "audiodg.exe", "ctfmon.exe", "lsm.exe"}
HOSTS = {"powershell.exe", "pwsh.exe", "cmd.exe", "mshta.exe", "rundll32.exe", "regsvr32.exe", "wscript.exe", "cscript.exe", "certutil.exe", "bitsadmin.exe", "vssadmin.exe", "wmic.exe", "bcdedit.exe", "wbadmin.exe"}      # Windows' own tools that malware borrows
DOUBLE = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|jpe?g|png|gif|mp[34]|avi|txt|zip|rar)[\s_]*\.(exe|scr|com|pif|bat|cmd|js|jse|vbs|vbe|hta|lnk|wsf)$", re.I)

def place(p):
    """(points, words) for where a file lies. Programs normally live in Program Files or Windows."""
    q = low(p)
    if "\\$recycle.bin\\" in q: return 50, "in the Recycle Bin"
    if "\\users\\public\\" in q: return 30, "in the Public folder, where programs do not belong"
    if "\\appdata\\local\\temp\\" in q or "\\windows\\temp\\" in q: return 25, "in a temp folder"
    if "\\downloads\\" in q: return 15, "in Downloads"
    if re.search(r"\\programdata\\[^\\]+$", q) or re.search(r"\\appdata\\(roaming|local)\\[^\\]+$", q): return 25, "loose in a settings folder, where programs do not belong"
    if "\\appdata\\" in q: return 10, "in your own settings folder"
    return 0, ""

def judge_file(p, sig=None):
    """p: a program or script; sig: (status, signer) from Windows, or None when not asked -> (points, [reasons])"""
    n, q, s, why = str(p).replace("/", "\\").rsplit("\\", 1)[-1], low(p), 0, []
    def add(a, t): nonlocal s; s += a; why.append(t)
    if n.lower() in SYSTEM and not q.startswith(low(WIN) + "\\"): add(75, f"It has the name of a Windows program ({n}) but is not in the Windows folder")
    if DOUBLE.search(n): add(70, "Its name pretends to be a document, but it is a program")
    if "\u202e" in n: add(90, "Its name has a hidden character that turns the ending around")
    a, t = place(p)
    if a: add(a, "It is " + t)
    if n.lower().endswith((".scr", ".pif", ".com", ".hta")) and a: add(20, "This file type is hardly used for anything but malware these days")
    if sig:
        st, who = sig
        if st == "Valid": s -= 60; why.append(f"Signed by {who or 'a known maker'}")
        elif st == "HashMismatch": add(45, "It was changed after its maker signed it")
        elif st in ("NotTrusted",): add(25, "Windows does not trust its signature")
        elif st == "NotSigned" and n.lower().endswith((".exe", ".dll", ".scr", ".msi", ".com")): add(20, "Nobody signed it, so its maker is unknown")
    return max(0, s), why

def decoded(cmd):
    """The hidden text of a PowerShell -EncodedCommand, or ''. Many normal programs use it too, so what counts is what is inside."""
    m = re.search(r"(?i)\s-e[a-z]*\s+[\"']?([A-Za-z0-9+/=]{24,})", cmd)
    if not m: return ""
    try: return base64.b64decode(m[1] + "=" * (-len(m[1]) % 4)).decode("utf-16-le", "replace")
    except Exception: return ""

def judge_cmd(cmd, deep=0):
    """A command line -> (points, [reasons])"""
    c, s, why = str(cmd).lower(), 0, []
    def add(a, t): nonlocal s; s += a; why.append(t)
    ps = bool(re.search(r"\b(powershell|pwsh)(\.exe)?\b", c)) or deep
    if ps:
        gets = re.search(r"downloadstring|downloadfile|downloaddata|invoke-webrequest|invoke-restmethod|start-bitstransfer|\biwr\b|\birm\b|net\.webclient", c); runs = re.search(r"\biex\b|invoke-expression|\bstart-process\b|reflection\.assembly", c)
        if gets and runs: add(75, "It downloads something and runs it straight away")
        if re.search(r"(set|add)-mppreference", c) and re.search(r"disable|exclusion", c): add(75, "It tells Windows Defender to look away")
        inner = "" if deep else decoded(str(cmd))
        if inner:
            a, w = judge_cmd(inner, 1); add(a + 20 if a else 15, "Its command is scrambled so that nobody can read it"); why += w
        if re.search(r"-w[a-z]*\s+(hidden|1)\b", c): add(10, "It hides its window")
    if re.search(r"\b(mshta|regsvr32|rundll32)(\.exe)?\b", c) and re.search(r"https?:|javascript:|vbscript:", c): add(75, "A Windows tool is used to run something from the internet")
    if re.search(r"certutil.*-urlcache|bitsadmin.*/transfer", c): add(50, "A Windows tool is used to download a file in secret")
    if re.search(r"vssadmin.*delete.*shadows|shadowcopy.*delete|wbadmin.*delete.*catalog|bcdedit.*recoveryenabled.*no", c): add(95, "It deletes the copies Windows needs to restore your files. Ransomware does this first")
    m = re.search(r"\b(?:wscript|cscript|cmd|powershell|pwsh|mshta)(?:\.exe)?\b.*?([a-z]:\\[^\"*?<>|]+?\.(?:vbs|vbe|js|jse|wsf|bat|cmd|ps1|hta))\b", c)
    if m and not ours(m[1]):
        a, t = place(m[1])
        if a: add(a + 10, "It starts a script that is " + t)
    return s, why

def program(cmd):
    """The program inside a startup command."""
    c = os.path.expandvars(str(cmd)).strip()
    m = re.match(r'"([^"]+)"', c)
    if m: return m[1]
    m = re.match(r"(?i)(.+?\.(?:exe|com|scr|bat|cmd|vbs|vbe|js|ps1|hta|dll|lnk|pif))(?=[\s,]|$)", c)
    p = m[1] if m else c.split(" ")[0]
    if p.lower().startswith("\\systemroot"): p = WIN + p[11:]
    if p.lower().startswith("system32"): p = WIN + "\\" + p
    return p[4:] if p.startswith("\\??\\") else p

def judge_start(e, sig=None):
    """e: {where, name, cmd}: something Windows starts by itself -> (points, [reasons])"""
    w, cmd = e["where"], e["cmd"]
    if w == "ifeo":
        door = e["name"].lower() in ("sethc.exe", "utilman.exe", "osk.exe", "narrator.exe", "magnify.exe", "displayswitch.exe")
        return (95, ["It replaces a Windows accessibility tool, a known way to get in without a password"]) if door else (45, [f"It runs in place of {e['name']} each time you open that"])
    if w == "winlogon":
        std = {"shell": ("explorer.exe",), "userinit": (low(WIN) + "\\system32\\userinit.exe", "userinit.exe")}.get(e["name"].lower(), ())
        return (0, []) if all(x.strip() in std for x in cmd.lower().split(",") if x.strip()) else (90, ["It changed what Windows runs when you sign in"])
    if w == "appinit": return 60, ["It loads itself into every program you open"]
    if w == "proxy": return 45, ["Your web traffic now goes through this address. Fine if you set it yourself, for example for a VPN or a testing tool"]
    if w == "hosts":
        if re.search(r"windowsupdate|update\.microsoft|\bwdcp|smartscreen|defender|avast\.|\bavg\.|kaspersky|bitdefender|\beset\.|malwarebytes|virustotal", cmd.lower()): return 85, ["It stops this PC from reaching updates or virus protection"]
        near = re.match(r"(0|10|127|192\.168|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.|::|f[cde]", cmd.lower())      # blocked, this PC, your own network or a VPN such as Tailscale
        return (0, ["It leads to your own network or nowhere"]) if near else (45, ["It sends a website name to another computer. Malware does this to show you a fake site"])
    p = program(cmd); a, r1 = judge_cmd(cmd); b, r2 = judge_file(p, sig)
    if ours(cmd): return 0, ["It belongs to PhoneDeck"]
    if b >= 20 and not (sig and sig[0] == "Valid"): b += 15; r2.append("It starts by itself with Windows")
    return a + b, r1 + r2

def level(s): return "bad" if s >= BAD else "warn" if s >= WARN else "info"

MAGIC = {".pdf": b"%PDF", ".docx": b"PK", ".xlsx": b"PK", ".pptx": b"PK", ".zip": b"PK", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".png": b"\x89PNG", ".doc": b"\xd0\xcf", ".xls": b"\xd0\xcf"}
def scrambled(sample):
    """sample: {path: modified time} of some of your own documents. How many no longer hold what their name says, or got another ending. Files that did not change are not opened."""
    hit = []
    for p, m in sample.items():
        try:
            st = os.stat(p)
            if st.st_mtime == m or getattr(st, "st_file_attributes", 0) & AWAY: continue
            with open(p, "rb") as f: h = f.read(8)
            if h and not h.startswith(MAGIC[Path(p).suffix.lower()]) and b"%PDF" not in h: hit.append(p)
        except FileNotFoundError:
            try:
                n = os.path.basename(p) + "."
                if any(x.startswith(n) for x in os.listdir(os.path.dirname(p))): hit.append(p)
            except OSError: pass
        except OSError: pass
    return hit

def task_action(b):
    """The command of a scheduled task out of the bytes Windows keeps in its registry, '' when it is not a plain command."""
    try:
        o = 0
        def num(f): nonlocal o; v = struct.unpack_from("<" + f, b, o)[0]; o += struct.calcsize(f); return v
        def text(): nonlocal o; n = num("I"); v = b[o:o + n].decode("utf-16-le"); o += n; return v
        v = num("H")
        if v > 1: text()
        out = []
        while o + 2 <= len(b):
            k = num("H"); text()
            if k != 0x6666: break
            cmd, args, _ = text(), text(), text()
            if v > 2: num("H")
            out.append((f'"{cmd}"' if " " in cmd and not cmd.startswith('"') else cmd) + (" " + args if args else ""))
        return " & ".join(out)
    except Exception: return ""

def defender_events(xml):
    """Windows Defender's own log lines -> [{id, rec, data}]"""
    out = []
    for m in re.finditer(r"(?s)<Event .*?</Event>", xml):
        e = m[0]; i, r = re.search(r"<EventID[^>]*>(\d+)", e), re.search(r"<EventRecordID>(\d+)", e)
        if i and r:
            import html
            out.append({"id": int(i[1]), "rec": int(r[1]), "data": {k: html.unescape(v) for k, v in re.findall(r"(?s)<Data Name=['\"]([^'\"]+)['\"]>(.*?)</Data>", e)}})
    return out

# ---------------------------------------------------------------- asking Windows (all of it read-only)
def run(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NOWIN | IDLE)

def signatures(files):
    """Who signed these files, according to Windows: {path: (status, signer)}. One helper for the whole batch."""
    files = [f for f in files if os.path.isfile(f) and not away(f) and os.path.getsize(f) < 400 << 20]
    if not files or not NT: return {}
    lst = STATE.with_name("guard-files.txt"); lst.write_text("\n".join(files), encoding="utf-8-sig"); out = {}
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;Get-Content -LiteralPath '%s' -Encoding UTF8|ForEach-Object{$s=Get-AuthenticodeSignature -LiteralPath $_;$n='';if($s.SignerCertificate){$n=$s.SignerCertificate.GetNameInfo('SimpleName',$false)};\"$($s.Status)|$n|$_\"}" % str(lst).replace("'", "''")], 240)
        for l in r.stdout.decode("utf-8", "replace").splitlines():
            v = l.strip().split("|", 2)
            if len(v) == 3: out[v[2]] = (v[0], v[1])
    finally: lst.unlink(missing_ok=True)
    return out

def mpcmd():
    base = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows Defender/Platform"
    try: v = sorted((d for d in base.iterdir() if (d / "MpCmdRun.exe").is_file()), key=lambda d: [int(x) for x in re.findall(r"\d+", d.name)])
    except OSError: v = []
    f = v[-1] / "MpCmdRun.exe" if v else Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender/MpCmdRun.exe"
    return str(f) if f.is_file() else ""

def ask_defender(path, timeout=300):
    """Lets the Defender on this PC look at one file or folder. -DisableRemediation = it reports and touches nothing. -> ("clean" | "threat" | "unknown", words)"""
    exe = mpcmd()
    if not exe or away(path): return "unknown", "Windows Defender did not answer"
    try: r = run([exe, "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"], timeout)
    except subprocess.TimeoutExpired: return "unknown", "The check took too long"
    t = (r.stdout + r.stderr).decode("utf-8", "replace"); m = re.search(r"Threat\s*:\s*(.+)", t)
    if r.returncode == 2 and (m or re.search(r"found \d+ threat", t)): return "threat", m[1].strip() if m else "a threat"
    if r.returncode == 0 and t.strip(): return "clean", t.strip().splitlines()[-1][:200]
    return "unknown", (t.strip().splitlines() or ["no answer"])[-1][:160]

def wsc():
    """What Windows Security says about virus protection, whichever program provides it: True good, False not good, None no answer."""
    try:
        import ctypes; v = ctypes.c_int(-1); f = ctypes.WinDLL("wscapi").WscGetSecurityProviderHealth; f.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]; f.restype = ctypes.c_long
        return v.value in (0, 3) if f(4, ctypes.byref(v)) == 0 else None
    except Exception: return None

def _values(hive, key, flag=0):
    import winreg as W
    try:
        with W.OpenKey(hive, key, 0, W.KEY_READ | flag) as k: return {n: v for n, v, _ in (W.EnumValue(k, i) for i in range(W.QueryInfoKey(k)[1]))}
    except OSError: return {}
def _keys(hive, key, flag=0):
    import winreg as W
    try:
        with W.OpenKey(hive, key, 0, W.KEY_READ | flag) as k: return [W.EnumKey(k, i) for i in range(W.QueryInfoKey(k)[0])]
    except OSError: return []

def folder(name, default):
    if not NT: return Path.home() / default
    import winreg as W
    v = _values(W.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders").get(name)
    return Path(os.path.expandvars(v)) if v else Path.home() / default

def link_target(f):
    try: b = Path(f).read_bytes()[:65536]
    except OSError: return str(f)
    m = re.search(rb"[A-Za-z]:\\[^\x00\r\n\"*?<>|]{3,250}?\.(?:exe|bat|cmd|vbs|js|ps1|hta|scr)", b, re.I) or re.search(rb"[A-Za-z]:\\[^\r\n\"*?<>|]{3,500}?\.(?:exe|bat|cmd|vbs|js|ps1|hta|scr)", b.replace(b"\0", b""), re.I)
    return m[0].decode("mbcs" if NT else "latin-1", "replace") if m else str(f)

def startup_quick():
    """The places a program uses to start by itself, plus the two settings that can bend your web traffic: {id: {where, name, cmd}}"""
    import winreg as W
    out = {}; cv = r"Software\Microsoft\Windows\CurrentVersion"; U, M = W.HKEY_CURRENT_USER, W.HKEY_LOCAL_MACHINE
    def put(w, tag, n, c): out[f"{w}|{tag}|{n}"] = {"where": w, "name": str(n), "cmd": str(c)}
    for tag, h, fl in (("U", U, 0), ("M", M, W.KEY_WOW64_64KEY), ("W", M, W.KEY_WOW64_32KEY)):
        for k in ("Run", "RunOnce", r"Policies\Explorer\Run"):
            for n, v in _values(h, cv + "\\" + k, fl).items():
                if v and not (k == "RunOnce" and str(v).lower().startswith(low(WIN))): put("run", tag + k, n, v)
    for tag, d in (("U", Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"), ("M", Path(os.environ.get("ProgramData", "")) / "Microsoft/Windows/Start Menu/Programs/StartUp")):
        try:
            for f in d.iterdir():
                if f.name.lower() != "desktop.ini": put("folder", tag, f.name, '"' + (link_target(f) if f.suffix.lower() == ".lnk" else str(f)) + '"')
        except OSError: pass
    nt = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    for tag, h in (("U", U), ("M", M)):
        for n, v in _values(h, nt + r"\Winlogon").items():
            if n.lower() in ("shell", "userinit") and v: put("winlogon", tag, n, v)
    for n in _keys(M, nt + r"\Image File Execution Options"):
        v = _values(M, nt + r"\Image File Execution Options" + "\\" + n).get("Debugger")
        if v: put("ifeo", "M", n, v)
    a = _values(M, nt + r"\Windows")
    if a.get("AppInit_DLLs") and a.get("LoadAppInit_DLLs"): put("appinit", "M", "AppInit_DLLs", a["AppInit_DLLs"])
    p = _values(U, cv + r"\Internet Settings")
    if p.get("ProxyEnable") and p.get("ProxyServer"): put("proxy", "U", "Proxy", p["ProxyServer"])
    if p.get("AutoConfigURL"): put("proxy", "U", "Proxy script", p["AutoConfigURL"])
    try:
        for l in (Path(WIN) / "System32/drivers/etc/hosts").read_text("utf-8-sig", "replace").splitlines():
            l = " ".join(l.split("#")[0].split())
            if l and not l.endswith((" localhost", " kubernetes.docker.internal", " host.docker.internal", " gateway.docker.internal")): put("hosts", "M", l[:120], l[:200])
    except OSError: pass
    return out

def startup_deep():
    """Services and scheduled tasks (Windows' own left out)."""
    import winreg as W
    out, M = {}, W.HKEY_LOCAL_MACHINE; S = r"SYSTEM\CurrentControlSet\Services"
    for n in _keys(M, S):
        try:
            with W.OpenKey(M, S + "\\" + n) as k:
                img = W.QueryValueEx(k, "ImagePath")[0]
                if W.QueryValueEx(k, "Type")[0] & 0x30 and not low(program(img)).startswith((low(WIN) + "\\", "%systemroot%", "\\systemroot", low(os.environ.get("ProgramData", "")) + "\\microsoft\\windows defender")): out["service||" + n] = {"where": "service", "name": n, "cmd": img}
        except OSError: pass
    C = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Schedule\TaskCache"
    def walk(p):
        for n in _keys(M, C + "\\Tree" + p):
            q = p + "\\" + n
            if q.lower() == "\\microsoft": continue
            i = _values(M, C + "\\Tree" + q).get("Id")
            if i: out["task||" + q] = {"where": "task", "name": q[1:], "cmd": task_action(_values(M, C + "\\Tasks\\" + i).get("Actions") or b"")}
            walk(q)
    walk("")
    if not any(k.startswith("task") for k in out):        # this Windows does not let a normal user read that: ask its own tool
        for r in csv.reader(io.StringIO(run(["schtasks", "/query", "/fo", "csv", "/nh"]).stdout.decode("mbcs", "replace"))):
            if len(r) > 1 and r[0].startswith("\\") and not r[0].lower().startswith("\\microsoft\\"): out["task||" + r[0]] = {"where": "task", "name": r[0][1:], "cmd": ""}
    return out

def task_command(name):
    """The command of one task that the registry would not show."""
    try: t = run(["schtasks", "/query", "/tn", "\\" + name, "/xml"], 20).stdout; t = t.decode("utf-16" if t[:2] in (b"\xff\xfe", b"\xfe\xff") else "mbcs", "replace")
    except Exception: return ""
    import html; g = lambda k: html.unescape((re.search(f"(?s)<{k}>(.*?)</{k}>", t) or ["", ""])[1])
    return (f'"{g("Command")}" ' + g("Arguments")).strip() if g("Command") else ""

LOG = "Microsoft-Windows-Windows Defender/Operational"
def defender_log(after, n=60):
    q = "*[System[(EventID=1116 or EventID=1117 or EventID=1118 or EventID=1119 or EventID=5000 or EventID=5001 or EventID=5007) and EventRecordID>%d]]" % after
    return defender_events(run(["wevtutil", "qe", LOG, "/q:" + q, f"/c:{n}", "/rd:true", "/f:xml", "/uni:true"], 30).stdout.decode("utf-16-le", "replace"))[::-1]

# ---------------------------------------------------------------- the watcher
WORD = {"run": "Starts with Windows", "folder": "Startup folder", "service": "Service", "task": "Scheduled task", "ifeo": "Takes the place of a program", "winlogon": "Sign-in", "appinit": "Loads into every program", "proxy": "Web traffic", "hosts": "Website names"}

class Guard:
    def __init__(self):
        self.lock = threading.RLock(); self.S = {"v": VER, "since": time.time(), "known": {}, "files": {}, "events": [], "ok": [], "rec": -1, "paused": False, "n": 0}
        try:
            j = json.loads(STATE.read_text(encoding="utf-8"))
            if j.get("v") == VER: self.S.update(j)
        except Exception: pass
        self.seen, self.dirs, self.queue, self.sample, self.err = set(), {}, {}, {}, {}
        self.beat = self.busy = self.took = 0; self.prot = None; self.checking = ""; self.dirty = False; self.counts = {}; self.jobs = []; self.first = not self.S["known"]; self.wake = threading.Event()

    def save(self):
        with self.lock: self.S["events"] = self.S["events"][-300:]; self.S["ok"] = self.S["ok"][-500:]; t = json.dumps(self.S); self.dirty = False
        STATE.parent.mkdir(exist_ok=True); tmp = STATE.with_suffix(".tmp"); tmp.write_text(t, encoding="utf-8"); os.replace(tmp, STATE)

    def event(self, key, lvl, title, why=(), path="", quiet=False):
        """Notes something once. Only a real alert pops up, everything else waits on the page."""
        with self.lock:
            if key in self.S["ok"] or any(e["key"] == key and not e.get("done") for e in self.S["events"]): return
            self.S["n"] += 1; self.S["events"].append({"id": self.S["n"], "key": key, "t": time.time(), "level": lvl, "title": title, "why": list(why)[:8], "path": str(path)}); self.dirty = True
        if lvl == "bad" and not quiet and POP:
            try: POP(title[:200], "DECK guard: please look at this")
            except Exception: pass

    def close(self, test, note):
        with self.lock:
            for e in self.S["events"]:
                if not e.get("done") and test(e): e["done"] = note; self.dirty = True

    def key(self, p):
        try: st = os.stat(p); return None if getattr(st, "st_file_attributes", 0) & AWAY else f"{low(p)}|{st.st_mtime_ns}|{st.st_size}"
        except OSError: return None

    # -- one kind of look each
    def programs(self):
        """Programs that started since the last look. Each file is judged once, until it changes."""
        import psutil
        pids = set(psutil.pids()); new = pids - self.seen; self.seen = pids; me = os.getpid()
        for pid in new:
            try:
                p = psutil.Process(pid); exe = p.exe()
                if not exe or away(exe): continue
                n = os.path.basename(exe).lower()
                if n in HOSTS and pid != me and p.ppid() != me:
                    c = p.cmdline(); cmd = " ".join(c); s, why = judge_cmd(cmd)
                    if s >= WARN and not ours(cmd):
                        try: par = p.parent().name()
                        except Exception: par = ""
                        self.event("cmd|" + cmd[:400], level(s), f"{os.path.basename(exe)} ran a suspicious command", why + ([f"Started by {par}"] if par else []) + ["Command: " + cmd[:300]], exe)
                if low(exe).startswith((low(WIN) + "\\", low(os.environ.get("ProgramFiles", "?")), low(os.environ.get("ProgramFiles(x86)", "?")))) or ours(exe): continue
                k = self.key(exe)
                if k and k not in self.S["files"]: self.queue.setdefault(exe, "running")
            except (psutil.Error, OSError): pass
        self.counts["programs"] = len(pids)

    def newfiles(self):
        """New programs in the folders where downloads and droppers land. A folder is only read again when Windows says it changed."""
        for d, tell in self.places():
            try: m = os.stat(d).st_mtime_ns
            except OSError: continue
            old = self.dirs.get(d)
            if old and old[0] == m: continue
            try: now = {e.name for e in os.scandir(d) if e.name.lower().endswith(RUNS) and not e.is_dir(follow_symlinks=False)}
            except OSError: continue
            self.dirs[d] = (m, now)
            for n in (now - old[1] if old else ()):
                if not away(p := os.path.join(d, n)) and not (tell == "quiet" and n.lower().endswith((".lnk", ".dll"))): self.queue.setdefault(p, tell)

    def places(self):
        if not hasattr(self, "_pl"):
            E = os.environ.get; self._pl = [(str(p), t) for p, t in ((folder("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"), "new"), (folder("Desktop", "Desktop"), "new"), (Path(E("TEMP", "/tmp")), "quiet"), (Path(E("APPDATA", "?")), "quiet"),
                                              (Path(E("LOCALAPPDATA", "?")), "quiet"), (Path(E("ProgramData", "?")), "quiet"), (Path(E("PUBLIC", "?")), "quiet"), (Path(E("PUBLIC", "?")) / "Downloads", "quiet")) if p.is_dir() and not away(p)]
        return self._pl

    def judge_queue(self, busy=False):
        """Looks at the waiting files: signature first, then Defender for the ones that still look odd. Waits while the PC is busy, unless the name alone is an alarm."""
        q = {p: w for p, w in self.queue.items() if not busy or judge_file(p)[0] >= BAD}
        if not q: return
        q = dict(list(q.items())[:60]); [self.queue.pop(p) for p in q]; sig = signatures(list(q))
        for p, how in q.items():
            k = self.key(p)
            if not k or k in self.S["files"]: continue
            sg = sig.get(p); s, why = judge_file(p, sg); n = os.path.basename(p)
            if s >= WARN:
                r, t = ask_defender(p)
                if r == "threat": s = 100; why.insert(0, f"Windows Defender calls it {t}")
                elif r == "clean": s -= 15 if s < BAD else 0; why.append("Windows Defender looked at it and found nothing")
            self.S["files"][k] = s; self.dirty = True
            if s >= WARN: self.event("file|" + k, level(s), f"{n} looks suspicious" + (" and is running" if how == "running" else ""), why, p)
            elif how == "new" and n.lower().endswith((".exe", ".msi", ".scr", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".hta", ".jar")): self.event("file|" + k, "info", f"New program: {n}", why, p)
        if len(self.S["files"]) > 4000: self.S["files"] = dict(list(self.S["files"].items())[-3000:])

    def startup(self, deep=False):
        """What starts by itself, compared with last time."""
        now = startup_deep() if deep else startup_quick(); kinds = ("service", "task") if deep else ("run", "folder", "ifeo", "winlogon", "appinit", "proxy", "hosts"); K = self.S["known"]; base = "deep" if deep else "quick"; first = base not in self.S.setdefault("based", [])
        old = {i: c for i, c in K.items() if i.split("|")[0] in kinds}; new = {i: e for i, e in now.items() if i not in old or (e["cmd"] and old[i] != e["cmd"])}
        for i, e in new.items():
            if e["where"] == "task" and not e["cmd"] and not first: e["cmd"] = task_command(e["name"])
        if deep: new = {i: e for i, e in new.items() if first or i not in old or e["cmd"]}
        files = {program(e["cmd"]) for e in new.values() if e["cmd"] and e["where"] in ("run", "folder", "service", "task")}; sig = signatures(sorted(files)) if files else {}
        for i, e in new.items():
            s, why = judge_start(e, sig.get(program(e["cmd"]))); w = WORD[e["where"]]; p = program(e["cmd"])
            if s >= WARN and e["where"] in ("run", "folder", "service", "task") and os.path.isfile(p) and not low(p).startswith(low(WIN) + "\\"):
                r, t = ask_defender(p)
                if r == "threat": s = 100; why.insert(0, f"Windows Defender calls it {t}")
                elif r == "clean": s -= 15 if s < BAD else 0; why.append("Windows Defender looked at it and found nothing")
            if not first or s >= WARN: self.event(f"start|{i}|{e['cmd']}", level(s), ("Already there: " if first else "Changed: " if i in old else "New: ") + e["name"], [w] + why + [e["cmd"][:300]], p if os.path.isfile(p) else "", quiet=first)
            K[i] = e["cmd"]
        for i in set(old) - set(now): K.pop(i)
        if new or set(old) - set(now) or first: self.dirty = True
        self.close(lambda e: e["key"].startswith("start|") and e["key"].split("|")[1] in kinds and not any(e["key"] == f"start|{i}|{x['cmd'] or K.get(i, '')}" for i, x in now.items()), "It is gone")
        if first: self.S["based"].append(base)
        self.counts["deep" if deep else "quick"] = len(now); self.counts["startup"] = self.counts.get("deep", 0) + self.counts.get("quick", 0)

    def defender(self):
        """New lines in Windows Defender's log: threats, protection switched off, folders it was told to skip."""
        first = self.S["rec"] < 0; ev = defender_log(max(0, self.S["rec"]))
        for e in ev:
            d = e["data"]; self.S["rec"] = max(self.S["rec"], e["rec"]); self.dirty = True
            if first: continue                     # what happened before the guard existed is listed in Fix PC problems
            n = d.get("Threat Name", "?"); path = re.sub(r"^\w{2,}:_?", "", d.get("Path", "").split(";")[0]).split("->")[0]; k = "threat|" + n + "|" + low(path)
            if e["id"] == 1116: self.event(k, "bad", "Windows found " + n, ["It is in " + path if path else "Windows did not say where"] + (["This is your own deck software, so it may be a false alarm"] if ours(path) or low(path).startswith("c:\\pc-remote") else []) + ["Fix PC problems on the Diagnose page shows what you can do"], path)
            elif e["id"] == 1117: self.close(lambda x: x["key"] == k, "Windows took care of it: " + d.get("Action Name", "handled"))
            elif e["id"] == 5007:
                v = d.get("New Value", ""); m = re.search(r"\\Exclusions\\(\w+)\\(.+?)(?:\s*=\s*0x0)?$", v)
                if m: self.event("excl|" + low(m[2]), "warn" if ours(m[2]) or low(m[2]).startswith("c:\\pc-remote") else "bad", "Defender was told to skip " + m[2], ["Something added this to the list of things Windows Defender does not check. Malware does that to hide", "If you did it yourself, or an installer you trust did, press It's fine", "You can remove it in Windows Security, under Virus and threat protection settings, Exclusions"])
        if first and self.S["rec"] < 0: self.S["rec"] = 0; self.dirty = True

    def protection(self):
        was, self.prot = self.prot, wsc()
        if self.prot is False and was is not None: self.off = getattr(self, "off", 0) + 1
        elif self.prot: self.off = 0; self.close(lambda e: e["key"] == "off", "It is on again")
        if getattr(self, "off", 0) == 2: self.event("off", "bad", "Virus protection is off", ["Windows says nothing is protecting this PC right now", "Turn on Real-time protection in Windows Security"])      # two looks in a row: an update can switch it off for a moment

    def documents(self):
        if time.time() - getattr(self, "picked", 0) > 6 * 3600:
            self.picked = time.time(); self.sample = {}
            for d in {str(folder("Personal", "Documents")), str(folder("My Pictures", "Pictures")), str(folder("Desktop", "Desktop"))}:
                seen = got = 0
                for r, ds, fs in os.walk(d):
                    ds[:] = [x for x in ds if x.lower() != "crossdevice" and not x.startswith(".") and x != "node_modules"] if r.count(os.sep) - d.count(os.sep) < 3 else []
                    if away(r): break
                    for f in fs:
                        seen += 1
                        if os.path.splitext(f)[1].lower() in MAGIC:
                            try: st = os.stat(os.path.join(r, f))
                            except OSError: continue
                            if not getattr(st, "st_file_attributes", 0) & AWAY: self.sample[os.path.join(r, f)] = st.st_mtime; got += 1
                        if got >= 20 or seen > 2000: break
                    if got >= 20 or seen > 2000: break
            self.counts["documents"] = len(self.sample); return
        hit = scrambled(self.sample)
        if len(hit) >= 4: self.event("scrambled|" + time.strftime("%Y-%m-%d"), "bad", "Your documents may be getting scrambled", [f"{len(hit)} of {len(self.sample)} documents I keep an eye on no longer hold what their name says. Ransomware does this", "Switch the PC off now if you did not do this yourself, and do not pay anyone", "For example " + hit[0]], hit[0])

    def check(self, path):
        """You asked for this one."""
        self.checking = path; n = os.path.basename(path.rstrip("\\/")) or path
        try:
            isf = os.path.isfile(path); r, t = ask_defender(path, 1800); s, why = judge_file(path, signatures([path]).get(path)) if isf and path.lower().endswith(RUNS) else (0, [])
            res = {"clean": "Windows Defender says: " + t, "threat": f"Windows Defender calls it {t}", "unknown": "Windows Defender could not check it: " + t}[r]
            self.event(f"check|{path}|{time.time()}", "bad" if r == "threat" else "warn" if r == "unknown" or s >= WARN else "info", f"Checked {n}: " + ("threat found" if r == "threat" else "not checked" if r == "unknown" else "looks suspicious" if s >= WARN else "nothing found"), [res] + why, path, quiet=True)
        finally: self.checking = ""

    def step(self, name, fn, *a):
        try: fn(*a); self.err.pop(name, None)
        except Exception as e:
            if name not in self.err:
                try: STATE.with_name("guard-error.log").write_text(time.strftime("%Y-%m-%d %H:%M:%S ") + name + "\n" + traceback.format_exc(), encoding="utf-8")
                except OSError: pass
            self.err[name] = f"{type(e).__name__}: {e}"[:200]

    def loop(self):
        import psutil
        time.sleep(0 if self.first else 20)             # let the PC finish starting first
        slow = deep = 0; waited = 0
        while True:
            if self.S["paused"]: self.beat = 0; self.wake.wait(5); self.wake.clear(); continue
            t0, c0 = time.time(), time.thread_time(); busy = psutil.cpu_percent(None) > 70 and waited < 40; waited = waited + 1 if busy else 0      # a busy PC postpones the heavier looks, for 10 minutes at most
            self.step("programs", self.programs); self.step("files", self.newfiles)
            if t0 - slow >= SLOW: slow = t0; self.step("protection", self.protection); self.step("defender", self.defender); self.step("startup", self.startup); self.step("documents", self.documents); self.close(lambda e: e["key"].startswith("file|") and e["level"] != "info" and not os.path.exists(e["path"]), "The file is gone")
            if t0 - deep >= DEEP and not busy: deep = t0; self.step("services", self.startup, True)
            self.step("judge", self.judge_queue, busy)
            if self.dirty: self.step("save", self.save)
            self.took = self.took * .9 + (time.thread_time() - c0) * .1 if self.took else time.thread_time() - c0
            self.beat = time.time(); self.wake.wait(TICK); self.wake.clear()

    def worker(self):
        while self.jobs:
            p = self.jobs[0]; self.step("check", self.check, p); self.jobs.pop(0); self.save()

    # -- what the page asks for
    def status(self):
        with self.lock: E = [dict(e) for e in self.S["events"][-120:]][::-1]
        for e in E: e.pop("key"); e["here"] = bool(e["path"]) and os.path.exists(e["path"])
        op = [e for e in E if not e.get("done") and e["level"] != "info"]; lvl = "bad" if any(e["level"] == "bad" for e in op) else "warn" if op else "ok"
        on = not self.S["paused"] and time.time() - self.beat < 600; n = len(op)
        text = "The guard is paused" if self.S["paused"] else "Starting to watch" if not self.beat else f"{n} thing{'s' * (n > 1)} to look at" if op else "Nothing suspicious"
        return {"on": on, "paused": self.S["paused"], "level": lvl, "text": text, "protected": self.prot, "since": self.S["since"], "beat": self.beat, "counts": self.counts, "waiting": len(self.queue), "checking": self.checking, "ms": round(self.took * 1000, 1), "errors": self.err, "events": E}

    def act(self, a, b):
        if a == "pause": self.S["paused"] = bool(b.get("on")); self.save(); self.wake.set(); return {"ok": True, "msg": "The guard is paused. Windows Defender keeps working." if self.S["paused"] else "The guard is watching again."}
        if a == "check":
            P = [str(p) for p in b.get("paths", []) if os.path.exists(str(p)) and not away(p)][:20]
            if not P: return {"ok": False, "msg": "I can't find that on this PC, or it belongs to the linked phone"}
            start = not self.jobs; self.jobs += P
            if start: threading.Thread(target=self.worker, daemon=True).start()
            return {"ok": True, "msg": f"Checking {len(P)} item{'s' * (len(P) > 1)} with Windows Defender…"}
        with self.lock: e = next((e for e in self.S["events"] if e["id"] == b.get("id")), None)
        if not e: return {"ok": False, "msg": "That is not in the list any more"}
        if a == "ok":
            with self.lock: e["done"] = "You said it's fine"; self.S["ok"].append(e["key"])
            self.save(); return {"ok": True, "msg": "Noted. It won't come up again unless the file or command changes."}
        if a == "show":
            if not os.path.exists(e["path"]) or away(e["path"]): return {"ok": False, "msg": "The file is not there any more"}
            subprocess.Popen(f'explorer /select,"{e["path"]}"'); return {"ok": True, "msg": "Its folder is open. Do not open the file itself."}
        return {"ok": False, "msg": "Unknown action"}

G = None
def start():
    """Called by server.start. Safe to call twice."""
    global G
    if G or not NT: return G
    G = Guard(); threading.Thread(target=G.loop, daemon=True, name="guard").start(); return G

def handle(h, method):
    if not start(): return h.send(json.dumps({"error": "The guard needs Windows"}), code=500)
    if method != "POST": return h.send(json.dumps(G.status()))
    try: b = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))) or b"{}")
    except Exception: b = {}
    if not h.headers.get("X-PhoneDeck"): return h.send('{"ok":false,"msg":"Refused"}', code=403)      # a custom header: a web page elsewhere can not call this
    a = (urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("act") or [""])[0]
    h.send(json.dumps(G.act(a, b)))
