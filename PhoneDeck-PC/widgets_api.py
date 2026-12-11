"""Idle-mode widgets config, PC stats, and deck button editor saving."""
import json, os, shutil, time, urllib.parse
from pathlib import Path

from paths import ROOT
W = ROOT / "widgets.json"
DEFAULT = {"idle_seconds": 60, "drift": True, "widgets": [
    {"id": "clock", "type": "clock", "size": "l", "on": True, "opts": {}},
    {"id": "date", "type": "date", "size": "l", "on": True, "opts": {}},
    {"id": "stats", "type": "stats", "size": "m", "on": True, "opts": {}},
    {"id": "music", "type": "music", "size": "m", "on": True, "opts": {}}]}

def stats():
    import psutil
    b = psutil.sensors_battery()
    return {"cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent,
            "disk": psutil.disk_usage(os.path.abspath(os.sep)).percent,
            "battery": {"pct": round(b.percent), "plugged": b.power_plugged} if b else None,
            "uptime": int(time.time() - psutil.boot_time())}

def handle(h, method):
    p = urllib.parse.urlparse(h.path).path
    try:
        if method == "GET":
            if p == "/api/stats": return h.send(json.dumps(stats()))
            return h.send(W.read_text(encoding="utf-8") if W.exists() else json.dumps(DEFAULT))
        body = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
        if p.endswith("/save") and "widgets" in body:
            W.write_text(json.dumps(body, indent=1), encoding="utf-8")
        elif p.endswith("/config") and isinstance(body.get("buttons"), list):
            shutil.copy(ROOT / "buttons.json", ROOT / "buttons.json.bak")   # one-step undo
            (ROOT / "buttons.json").write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
        else:
            return h.send('{"error":"bad request"}', code=400)
        h.send('{"ok":true}')
    except Exception as e:
        h.send(json.dumps({"error": f"{e} (pip install psutil)"}), code=500)

try:
    import psutil; psutil.cpu_percent()
except Exception:
    pass
