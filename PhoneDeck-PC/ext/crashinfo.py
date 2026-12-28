"""Read-only: details of recent Python crashes, and what is running now. GET /api/x/crashinfo"""
import json, subprocess, time
PS = r"""[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference='SilentlyContinue';$o=@{}
$o.ev=@(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error';Id=1000;StartTime=(Get-Date).AddDays(-7)}|Where-Object{"$($_.Properties[0].Value)" -like 'python*'}|ForEach-Object{$p=$_.Properties;@{t='{0:s}' -f $_.TimeCreated;app="$($p[0].Value)";mod="$($p[3].Value)";code="$($p[6].Value)";off="$($p[7].Value)";pid="$($p[8].Value)";start="$($p[9].Value)"}})
$o.hang=@(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Hang';StartTime=(Get-Date).AddDays(-7)}|Select-Object -First 10|ForEach-Object{'{0:s} {1}' -f $_.TimeCreated,$_.Properties[0].Value})
$o|ConvertTo-Json -Depth 4 -Compress"""
def handle(h, method):
    import psutil
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True, timeout=60, creationflags=0x08000000)
    try: j = json.loads(r.stdout.decode("utf-8", "replace"))
    except Exception: j = {"err": r.stderr.decode("utf-8", "replace")[-500:]}
    ps = []
    for p in psutil.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        if n.startswith(("python", "crossdevice", "phoneexperience")):
            try: p.cpu_percent(None); ps.append(p)
            except psutil.Error: pass
    time.sleep(4); j["procs"] = []
    for p in ps:
        try:
            of = []
            if p.name().lower().startswith("python"):
                try: of = [f.path for f in p.open_files() if "crossdevice" in f.path.lower()][:5]
                except psutil.Error: pass
            j["procs"].append({"pid": p.pid, "name": p.name(), "cpu": p.cpu_percent(None), "cmd": " ".join(p.cmdline())[:160], "start": time.strftime("%m-%d %H:%M:%S", time.localtime(p.create_time())), "thr": p.num_threads(), "cross": of})
        except psutil.Error: pass
    h.send(json.dumps(j))
