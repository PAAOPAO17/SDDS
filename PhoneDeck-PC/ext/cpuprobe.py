"""Which programs use the processor (names and numbers only, nothing is changed). GET ?s=8 : the average over that many seconds; % is of the WHOLE processor."""
import json, time, urllib.parse, os

def rust():
    """deckfast.dll against the Python version, on made-up sound: same samples, and how long each takes."""
    import array, importlib.util, math, random, warnings; warnings.simplefilter("ignore"); f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audio_api.py"); sp = importlib.util.spec_from_file_location("audio_try", f); A = importlib.util.module_from_spec(sp); sp.loader.exec_module(A)
    if not A.FAST: return {"rust": False}
    r, P, R, worst, tp, tr = random.Random(1), A.Booster(), A.Booster(), 0, 0, 0
    for k in range(150):
        d = array.array("h", [int(r.choice((900, 9000, 30000)) * math.sin(i * .05)) for i in range(2048)]).tobytes(); v, b = r.choice((.3, .8, 1)), r.choice((1, 2, 3)); t0 = time.perf_counter(); x = P.run(A.scaled(d, v), 2, b); t1 = time.perf_counter(); y = R.play(d, 2, v, b); t2 = time.perf_counter(); tp += t1 - t0; tr += t2 - t1
        worst = max(worst, max(abs(i - j) for i, j in zip(array.array("h", x), array.array("h", y))))
    return {"rust": True, "difference": worst, "python_ms": round(tp * 1000, 1), "rust_ms": round(tr * 1000, 2)}

def link():
    """The new phone check of server.py, asked once: counts, yes or no, and milliseconds only."""
    import importlib.util; f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py"); sp = importlib.util.spec_from_file_location("server_try", f); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V); out = {}
    def do(n, fn): t = time.perf_counter(); r = fn(); out[n] = [r, round((time.perf_counter() - t) * 1000, 1)]
    do("devices", lambda: (V.adb_ask("host:devices") or "none").count("\tdevice")); s = V.only(); do("list", lambda: str(V.PORT) in (V.adb_ask("reverse:list-forward", s) or "")); do("again", lambda: V.adb_ask(f"reverse:forward:tcp:{V.PORT};tcp:{V.PORT}", s) == ""); do("list2", lambda: V.tunnel_ok()); do("app_missing", V.app_missing); return out

def scan():
    """What Windows Security says about its own scans. Read only."""
    import subprocess
    c = "Get-MpComputerStatus|select FullScanStartTime,FullScanEndTime,QuickScanStartTime,QuickScanEndTime,FullScanAge,QuickScanAge,RealTimeProtectionEnabled,AMServiceEnabled|fl; Get-MpPreference|select ScanAvgCPULoadFactor,EnableLowCpuPriority,DisableCpuThrottleOnIdleScans,ScanOnlyIfIdleEnabled,ScanParameters,ScanScheduleDay,ScanScheduleTime|fl; Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Windows Defender/Operational';Id=1000,1001,1002,1005} -MaxEvents 4|%{$_.TimeCreated.ToString('s')+' '+$_.Id+' '+(($_.Message -split \"`n\"|sls 'Scan Type|Scan Parameters|Scan Time') -join ' ')}"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", c.replace('\\"', '"')], capture_output=True, text=True, errors="replace", timeout=100, creationflags=0x08000000); return r.stdout + r.stderr[:400]

def log():
    """When the last virus scans started and stopped, their kind, and how far the memory and discs are used. Read only."""
    import subprocess, psutil
    q = subprocess.run(["wevtutil", "qe", "Microsoft-Windows-Windows Defender/Operational", "/c:6", "/rd:true", "/f:text", "/q:*[System[(EventID=1000 or EventID=1001 or EventID=1002 or EventID=1005 or EventID=5007)]]"], capture_output=True, text=True, errors="replace", timeout=60, creationflags=0x08000000)
    keep = [l.strip() for l in q.stdout.splitlines() if any(w in l for w in ("Date:", "Event ID:", "Scan Type", "Scan Parameters", "Scan Resources", "Scan Time", "Old value", "New value"))]
    return {"log": keep, "err": q.stderr[:200], "ram": psutil.virtual_memory().percent, "discs": [[d.device, d.opts[:12], round(psutil.disk_usage(d.mountpoint).used / 1e9)] for d in psutil.disk_partitions()]}

def usb():
    """How adb and Windows see the phone (states and driver names, no serial numbers). Read only."""
    import importlib.util, subprocess, psutil; f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py"); sp = importlib.util.spec_from_file_location("server_try", f); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V)
    st = [l.split("\t")[-1] for l in (V.adb_ask("host:devices") or "none").splitlines()]
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "Get-PnpDevice -PresentOnly | ? { $_.InstanceId -match 'VID_0E8D|VID_2A45|VID_18D1|VID_2717|VID_22B8|VID_2D95|VID_1782' -or $_.Class -in 'WPD','AndroidUsbDeviceClass' } | % { $_.Class+' | '+$_.FriendlyName+' | '+$_.Status+' | '+($_.InstanceId -replace '\\\\[^\\\\]*$','') }"], capture_output=True, text=True, timeout=60, creationflags=0x08000000)
    ps = [[p.info["name"], p.info["nice"], (p.info["cmdline"] or [])[1:4]] for p in psutil.process_iter(["name", "nice", "cmdline"]) if (p.info["name"] or "").lower() in ("adb.exe", "scrcpy.exe")]
    return {"adb": st, "win": r.stdout.splitlines(), "err": r.stderr[:300], "adbs": ps, "me": psutil.Process().nice()}

def guardstate():
    """Is the virus protection on, and did it find something? Read only, nothing is changed."""
    import subprocess
    c = """Get-MpComputerStatus | select AMRunningMode,AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,BehaviorMonitorEnabled,IoavProtectionEnabled,OnAccessProtectionEnabled,NISEnabled,IsTamperProtected,AntivirusSignatureLastUpdated,AntivirusSignatureAge,DefenderSignaturesOutOfDate,QuickScanEndTime,FullScanStartTime,FullScanEndTime | fl
'AV: ' + ((Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | % { $_.displayName + ' ' + ('{0:X}' -f $_.productState) }) -join ', ')
'THREATS: ' + @(Get-MpThreat).Count
Get-MpThreat | select -First 10 ThreatName,IsActive,SeverityID,DidThreatExecute | fl
Get-MpThreatDetection | sort InitialDetectionTime -desc | select -First 10 InitialDetectionTime,ThreatID,ActionSuccess,CurrentThreatExecutionStatusID,ThreatStatusID | fl
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Windows Defender/Operational';Id=1000,1001,1002,1005,1006,1007,1008,1015,1116,1117,1118,1119,5001,5010,5012} -MaxEvents 10 | % { $_.TimeCreated.ToString('s') + ' ' + $_.Id }
Get-Service WinDefend,WdNisSvc,mpssvc,wscsvc | % { $_.Name + ' ' + $_.Status }"""
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", c], capture_output=True, text=True, errors="replace", timeout=120, creationflags=0x08000000); return r.stdout + r.stderr[:500]

def found():
    """Where the virus protection found something, and what is left out of its checks. Read only."""
    import subprocess
    c = """$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8
Get-MpThreatDetection | sort InitialDetectionTime -desc | select -First 8 | % { '--- ' + $_.InitialDetectionTime + ' id ' + $_.ThreatID + ' status ' + $_.ThreatStatusID + ' error ' + $_.ThreatStatusErrorCode + ' proc ' + $_.ProcessName; $_.Resources | % { '   ' + $_ } }
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Windows Defender/Operational';Id=1116,1117,1118,1119,5001,5004,5010,5012,5013} -MaxEvents 8 | % { '=== ' + $_.TimeCreated.ToString('s') + ' ' + $_.Id; $_.Message }
$p = Get-MpPreference
'EXCL path: ' + ($p.ExclusionPath -join ' ; '); 'EXCL proc: ' + ($p.ExclusionProcess -join ' ; '); 'EXCL ext: ' + ($p.ExclusionExtension -join ' ; ')
'off switches: ' + $p.DisableRealtimeMonitoring + $p.DisableBehaviorMonitoring + $p.DisableScriptScanning + $p.DisableIOAVProtection + ' cloud ' + $p.MAPSReporting"""
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", c], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000); return r.stdout + r.stderr[:500]

def uses(words=("pc-remote", "pcremote", "pc-remote-trigger")):
    """Does anything on this PC still use the old PC-Remote? Running programs, scheduled tasks, services, things that open with Windows, shortcuts there, and DECK's own files. Names only, read only."""
    import subprocess, psutil; out = {"running": [], "deck": []}
    for p in psutil.process_iter(["pid", "name", "cmdline", "exe"]):
        c = " ".join(p.info["cmdline"] or []) + " " + (p.info["exe"] or "")
        if any(w in c.lower() for w in words): out["running"].append([p.info["pid"], p.info["name"], c[:220]])
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x not in ("backup", "cache", "__pycache__", "build", "dist_old_you_can_delete", "wallpapers", ".git")]
        for f in fs:
            if f == "cpuprobe.py" or not f.lower().endswith((".py", ".json", ".js", ".html", ".bat", ".ps1", ".txt", ".vbs", ".cmd")): continue
            q = os.path.join(d, f)
            try:
                if os.path.getsize(q) < 3e6:
                    for i, l in enumerate(open(q, encoding="utf-8", errors="replace"), 1):
                        if any(w in l.lower() for w in words): out["deck"].append([os.path.relpath(q, root), i, l.strip()[:200]])
            except OSError: pass
    c = r"""$w='pc-?remote'
'TASKS'; Get-ScheduledTask | % { $t=$_; $t.Actions | ? { ($_.Execute+' '+$_.Arguments+' '+$_.WorkingDirectory) -match $w -or $t.TaskName -match $w } | % { $t.TaskPath+$t.TaskName+' | '+$t.State+' | '+$_.Execute+' '+$_.Arguments } }
'SERVICES'; Get-CimInstance Win32_Service | ? { $_.PathName -match $w } | % { $_.Name+' | '+$_.State+' | '+$_.PathName }
'STARTUP'; Get-CimInstance Win32_StartupCommand | ? { $_.Command -match $w -or $_.Name -match $w } | % { $_.Name+' | '+$_.Command }
'SHORTCUTS'; $s=New-Object -ComObject WScript.Shell; Get-ChildItem ([Environment]::GetFolderPath('Startup')),([Environment]::GetFolderPath('CommonStartup')),([Environment]::GetFolderPath('Desktop')) -Filter *.lnk -ea 0 | % { $k=$s.CreateShortcut($_.FullName); if (($k.TargetPath+' '+$k.Arguments) -match $w) { $_.FullName+' | '+$k.TargetPath+' '+$k.Arguments } }
'FIREWALL'; Get-NetFirewallRule -ea 0 | ? { $_.DisplayName -match $w } | % { $_.DisplayName+' | '+$_.Enabled }
'FOLDERS'; Get-ChildItem C:\ -Directory -ea 0 | ? { $_.Name -match $w } | % { $_.FullName }"""
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", c], capture_output=True, text=True, errors="replace", timeout=120, creationflags=0x08000000); out["win"] = r.stdout.splitlines(); out["err"] = r.stderr[:300]; return out

def boxes():
    """Which folder each Docker program on this PC was built from, and what it shares with Windows. Read only."""
    import subprocess
    r = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}} | {{.Status}} | {{.Label \"com.docker.compose.project.working_dir\"}} | {{.Mounts}}"], capture_output=True, text=True, errors="replace", timeout=60, creationflags=0x08000000); return r.stdout.splitlines() + [r.stderr[:300]]

def nets():
    """Network adapters and what netsh says. Read only."""
    import subprocess
    def r(a):
        q = subprocess.run(a, capture_output=True, text=True, errors="replace", timeout=60, creationflags=0x08000000); return (q.stdout + q.stderr)[:2500]
    a = r(["netsh", "wlan", "show", "interfaces"])
    b = r(["powershell", "-NoProfile", "-NonInteractive", "-Command", "Get-NetAdapter -IncludeHidden | ? { $_.HardwareInterface -or $_.Status -eq 'Up' } | % { $_.Name+' | '+$_.InterfaceDescription+' | '+$_.Status+' | '+$_.PhysicalMediaType+' | '+$_.NdisPhysicalMedium+' | '+$_.LinkSpeed+' | '+$_.PnPDeviceID.Substring(0,[Math]::Min(28,$_.PnPDeviceID.Length)) }; 'SVC '+(Get-Service WlanSvc).Status; Get-PnpDevice -Class Net -PresentOnly | % { 'PNP '+$_.FriendlyName+' | '+$_.Status }; Get-NetConnectionProfile | % { 'PROFILE '+$_.InterfaceAlias+' | '+$_.IPv4Connectivity }"])
    import re; return [re.sub(r"((?:SSID|address)\s*:\s*)\S.*", r"\1(hidden)", a), b]

def app():
    """The DECK app on the phone: its version, who signed it, when it was installed, whether it is on screen, and its last crashes. Read only."""
    import importlib.util, re; f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py"); sp = importlib.util.spec_from_file_location("server_try", f); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V)
    import subprocess
    def sh(*c): r = subprocess.run([V.ADB, "-d", "shell", *c], capture_output=True, text=True, errors="replace", timeout=25, creationflags=0x08000000); return r.stdout + r.stderr[:300]
    p = sh("dumpsys", "package", "com.phonedeck.app"); keep = [l.strip()[:200] for l in p.splitlines() if re.search(r"versionCode|versionName|signatures|Signing|InstallTime|lastUpdate|installerPackage", l)]
    x = sh("dumpsys", "activity", "exit-info", "com.phonedeck.app"); ex = [l.strip()[:200] for l in x.splitlines() if re.search(r"timestamp|reason|description", l)][:24]
    return {"pkg": keep, "exits": ex, "top": [l.strip()[:160] for l in sh("dumpsys", "activity", "activities").splitlines() if "ResumedActivity" in l][:3], "webview": [l.strip()[:120] for l in sh("dumpsys", "webviewupdate").splitlines() if "Current WebView" in l], "sha": sh("sh", "-c", "sha256sum $(pm path com.phonedeck.app | cut -d: -f2)")[:120]}

def handle(h, method):
    if "act=app" in h.path: return h.send(json.dumps(app()))
    if "act=nets" in h.path: return h.send(json.dumps(nets()))
    if "act=boxes" in h.path: return h.send(json.dumps(boxes()))
    if "act=uses" in h.path: return h.send(json.dumps(uses()))
    if "act=found" in h.path: return h.send(json.dumps({"t": found()}))
    if "act=state" in h.path: return h.send(json.dumps({"t": guardstate()}))
    if "act=again" in h.path:      # asks the running adb to greet an "offline" phone again, then watches for 30 s
        import importlib.util; f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py"); sp = importlib.util.spec_from_file_location("server_try", f); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V); r = [str(V.adb_ask("host:reconnect-offline"))[:80]]
        for _ in range(15): time.sleep(2); r.append([l.split("\t")[-1] for l in (V.adb_ask("host:devices") or "none").splitlines()])
        return h.send(json.dumps(r))
    if "act=usb" in h.path: return h.send(json.dumps(usb(), default=str))
    if "act=log" in h.path: return h.send(json.dumps(log()))
    import psutil
    if "act=scan" in h.path: return h.send(json.dumps({"t": scan()}))
    if "act=link" in h.path: return h.send(json.dumps(link()))
    if "act=rust" in h.path: return h.send(json.dumps(rust()))
    s = min(20, max(2, float(urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("s", ["8"])[0]))); n = psutil.cpu_count() or 1; root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).lower()
    def snap():
        r = {}
        for p in psutil.process_iter():
            try: t = p.cpu_times(); r[(p.pid, p.create_time())] = (t.user, t.system, p.name(), p)
            except psutil.Error: pass
        return r
    def io(p):
        try: i = p.io_counters(); return i.read_count + i.write_count + getattr(i, "other_count", 0), i.read_bytes + i.write_bytes
        except Exception: return 0, 0
    def ours(p, name):
        if name.lower() in ("deck.exe", "deck-watch.exe", "adb.exe"): return name
        if name.lower().startswith("python"):
            try: c = " ".join(p.cmdline()).lower()
            except psutil.Error: return None
            return "DECK window" if "studio" in c else "PhoneDeck" if "tray.py" in c or root in c else "python other"
    def th(p):
        try: return {t.id: t.user_time + t.system_time for t in p.threads()}
        except psutil.Error: return {}
    t0 = time.monotonic(); a = snap(); psutil.cpu_times_percent(None); mine = {k: (ours(v[3], v[2]), th(v[3]), io(v[3])) for k, v in a.items() if ours(v[3], v[2])}
    time.sleep(s); b = snap(); d = time.monotonic() - t0; tot = psutil.cpu_times_percent(None); g, new = {}, 0
    for k, (u, y, name, p) in b.items():
        if k in a: c = u + y - a[k][0] - a[k][1]
        else: c = u + y; new += 1
        if p.pid and c > 0: x = g.setdefault(name, [0, 0]); x[0] += c / d / n * 100; x[1] += 1
    out = []
    for k, (label, t1, i1) in mine.items():
        if k not in b: continue
        p = b[k][3]; t2 = th(p); i2 = io(p)
        try: ram, nt = round(p.memory_info().rss / 1048576), p.num_threads()
        except psutil.Error: ram = nt = 0
        busy = sorted((round((v - t1.get(i, 0)) / d * 100, 1) for i, v in t2.items()), reverse=True)[:6]
        out.append({"what": label, "pid": p.pid, "core%": round((b[k][0] + b[k][1] - a[k][0] - a[k][1]) / d * 100, 1), "ramMB": ram, "threads": nt, "busyThreads": busy, "ioPerSec": round((i2[0] - i1[0]) / d), "KBperSec": round((i2[1] - i1[1]) / d / 1024)})
    h.send(json.dumps({"secs": round(d, 1), "cpus": n, "whole": round(100 - tot.idle, 1), "started": new, "top": [[k, round(v[0], 2), v[1]] for k, v in sorted(g.items(), key=lambda q: -q[1][0])[:14]], "ours": out}))
