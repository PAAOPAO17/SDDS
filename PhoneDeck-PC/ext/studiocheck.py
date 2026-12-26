"""Studio check: which PhoneDeck processes are running and since when (reads only). GET /api/x/studiocheck"""
import json, time, os
def handle(h, method):
    import psutil
    from paths import ROOT
    out = []
    for p in psutil.process_iter(["name", "cmdline", "create_time"]):
        try:
            c = " ".join(p.info["cmdline"] or [])
            if "tray.py" in c or "studio.py" in c: out.append([p.pid, p.info["name"], c[-60:], time.strftime("%m-%d %H:%M:%S", time.localtime(p.info["create_time"])), round(p.memory_info().rss / 1e6), str(p.nice()), p.cpu_percent(1)])
        except psutil.Error: pass
    try: scale = __import__("ctypes").windll.shcore.GetScaleFactorForDevice(0)
    except Exception: scale = None
    f = ROOT / "cache" / "studio-perf.log"
    h.send(json.dumps({"now": time.strftime("%m-%d %H:%M:%S"), "studio.py": time.strftime("%m-%d %H:%M:%S", time.localtime(os.path.getmtime(ROOT / "studio.py"))), "procs": out, "scale": scale, "cpu": psutil.cpu_percent(1), "ram": psutil.virtual_memory().percent, "log": f.read_text("utf-8", "replace")[-6000:] if f.exists() else None}), "application/json")
