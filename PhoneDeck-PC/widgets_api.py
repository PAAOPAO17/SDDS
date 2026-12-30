"""Idle-mode widgets config, PC stats, and deck button editor saving."""
import json, os, shutil, time, urllib.parse
import btn_trash
from pathlib import Path

from paths import ROOT, DATA
W = DATA / "widgets.json"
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

def rescale(cfg, w, h):
    """Move/scale the free-layout widgets of cfg from the stage it was made for (default 937x411) to a w x h stage."""
    ow, oh = (cfg.get("stage") or {}).get("w", 937), (cfg.get("stage") or {}).get("h", 411)
    if abs(ow - w) > 3 or abs(oh - h) > 3:
        rx, ry = w / ow, h / oh
        for x in cfg.get("widgets", []):
            if "fx" in x: x["fx"] = round(x["fx"] * rx)
            if "fy" in x: x["fy"] = round(x["fy"] * ry)
            if "fk" in x: x["fk"] = round(x["fk"] * min(rx, ry), 3)
    cfg["stage"] = {"w": w, "h": h}
    return cfg

# ---- Blocks ("Lego") layout: the stage is an 8 x 4 board; each widget owns a box of cells: gx,gy (corner) and gw,gh (size). Boxes never overlap.
COLS, ROWS = 8, 4
DEFBOX = {"clock": (4, 2), "date": (4, 1), "weather": (3, 2), "crypto": (4, 3), "notif": (3, 3), "music": (3, 1), "stats": (3, 2), "volume": (3, 1), "text": (3, 1),
          "phonebat": (2, 1), "worldclock": (3, 2), "countdown": (2, 2), "calendar": (3, 2), "analog": (2, 2), "timer": (3, 1), "progress": (3, 2), "gauge": (2, 2), "ticker": (4, 1), "fps": (2, 1), "health": (3, 2), "gif": (2, 2)}

def free_spot(cfg, w, gw, gh, skip=None):
    """First place (left to right, top to bottom) where a gw x gh box fits among the other widgets' boxes, or None."""
    used = {(x["gx"] + i, x["gy"] + j) for x in cfg["widgets"] if x is not w and x is not skip and x.get("on", True) and "gx" in x for i in range(x["gw"]) for j in range(x["gh"])}
    for y in range(ROWS - gh + 1):
        for x in range(COLS - gw + 1):
            if all((x + i, y + j) not in used for i in range(gw) for j in range(gh)): return x, y
    return None

def fits(cfg, w, gx, gy, gw, gh):
    """May widget w sit at this box? Inside the board and not on top of another widget."""
    if gw < 1 or gh < 1 or gx < 0 or gy < 0 or gx + gw > COLS or gy + gh > ROWS: return False
    return not any(x is not w and x.get("on", True) and "gx" in x and gx < x["gx"] + x["gw"] and x["gx"] < gx + gw and gy < x["gy"] + x["gh"] and x["gy"] < gy + gh for x in cfg["widgets"])

def pack_blocks(cfg):
    """Give every visible widget without a valid box one (its default size, shrunk if the board is full). Existing boxes stay."""
    ws = [w for w in cfg["widgets"] if w.get("on", True)]
    for w in ws:
        if all(isinstance(w.get(k), int) for k in ("gx", "gy", "gw", "gh")) and fits(cfg, w, w["gx"], w["gy"], w["gw"], w["gh"]): continue
        w.pop("gx", None)
    for w in ws:
        if "gx" in w: continue
        gw, gh = DEFBOX.get(w["type"], (2, 1))
        if w["type"] == "weather" and (w.get("opts") or {}).get("style") == "compact": gw, gh = 2, 1
        while True:
            p = free_spot(cfg, w, gw, gh)
            if p: w["gx"], w["gy"], w["gw"], w["gh"] = p[0], p[1], gw, gh; break
            if gw == 1 and gh == 1: break
            gw, gh = (gw - 1, gh) if gw >= gh else (gw, gh - 1)
    return cfg

def blocks(on=True):
    cfg = json.loads(W.read_text(encoding="utf-8")) if W.exists() else json.loads(json.dumps(DEFAULT))
    cfg["blocks"] = bool(on)
    if on: cfg["free"] = True; pack_blocks(cfg)
    W.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return cfg

def set_stage(w, h):
    """The phone reports its landscape screen size (CSS px); the layout follows so nothing lands off screen on a different model."""
    w, h = int(w), int(h)
    if not (300 <= h < w <= 4000): raise ValueError("bad stage size")
    cfg = json.loads(W.read_text(encoding="utf-8")) if W.exists() else json.loads(json.dumps(DEFAULT))
    old = cfg.get("stage") or {}
    if abs(old.get("w", 937) - w) <= 3 and abs(old.get("h", 411) - h) <= 3 and old: return
    W.write_text(json.dumps(rescale(cfg, w, h), indent=1), encoding="utf-8")

def handle(h, method):
    p = urllib.parse.urlparse(h.path).path
    try:
        if method == "GET":
            if p == "/api/stats": return h.send(json.dumps(stats()))
            if p == "/api/widgets/trash": return h.send(json.dumps(btn_trash.listing()))
            return h.send(W.read_text(encoding="utf-8") if W.exists() else json.dumps(DEFAULT))
        body = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
        if p.endswith("/save") and "widgets" in body:
            W.write_text(json.dumps(body, indent=1), encoding="utf-8")
        elif p.endswith("/config") and isinstance(body.get("buttons"), list):
            try: old = json.loads((DATA / "buttons.json").read_text(encoding="utf-8"))["buttons"]
            except Exception: old = []
            shutil.copy(DATA / "buttons.json", DATA / "buttons.json.bak")   # one-step undo
            (DATA / "buttons.json").write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
            btn_trash.sync(old, body["buttons"])   # deleted buttons wait 30 days in Recently deleted
        elif p.endswith("/stage"): set_stage(body.get("w"), body.get("h"))
        elif p.endswith("/blocks"): return h.send(json.dumps(blocks(body.get("on", True))))
        elif p.endswith("/restore"): return h.send(json.dumps({"ok": btn_trash.restore(body.get("id"))}))
        elif p.endswith("/forget"): btn_trash.forget(body.get("id"))
        else:
            return h.send('{"error":"bad request"}', code=400)
        h.send('{"ok":true}')
    except Exception as e:
        h.send(json.dumps({"error": f"{e} (pip install psutil)"}), code=500)

try:
    import psutil; psutil.cpu_percent()
except Exception:
    pass
