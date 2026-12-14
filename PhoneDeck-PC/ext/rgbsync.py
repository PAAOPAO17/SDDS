"""Keyboard lights that follow the music. Talks to OpenRGB (free, openrgb.org), which drives the keyboard itself.
The loudness of what the PC plays sets how bright / how fast the lights are: quiet song = calm, loud = lively."""
import json, os, subprocess, sys, threading, time
from pathlib import Path
try:
    from paths import DATA
except Exception:
    DATA = Path(__file__).resolve().parent
CFG = Path(DATA) / "cache" / "rgbsync.json"
ST = sys.__dict__.setdefault("_pd_rgb", {"run": False, "gen": 0, "lv": 0.0, "msg": "", "client": None})   # survives the per-request reload of this file
DEFAULT = {"style": "pulse", "color": "#8b5cf6", "sens": 1.0, "floor": 0.08, "devices": []}

def cfg():
    try: return {**DEFAULT, **json.loads(CFG.read_text(encoding="utf-8"))}
    except Exception: return dict(DEFAULT)

def save(c):
    CFG.parent.mkdir(exist_ok=True); CFG.write_text(json.dumps(c), encoding="utf-8")

def level_to_power(v, sens):
    """loudness (0..1, as read from the PC's output) -> 0..1 'how much light'. Music sits around 0.03-0.3."""
    return max(0.0, min(1.0, (v * sens * 3.5) ** 0.8))

def _connect():
    from openrgb import OpenRGBClient        # pip install openrgb-python
    return OpenRGBClient(address="127.0.0.1", port=6742, name="PhoneDeck")

def client():
    c = ST.get("client")
    if c is not None:
        try: c.devices; return c               # still alive
        except Exception: ST["client"] = None
    ST["client"] = _connect(); return ST["client"]

def devices():
    out = []
    for i, d in enumerate(client().devices):
        out.append({"i": i, "name": d.name, "type": str(getattr(d.type, "name", d.type)), "modes": [m.name for m in d.modes]})
    return out

def _rgb(hexc, k):
    from openrgb.utils import RGBColor
    h = hexc.lstrip("#"); r, g, b = (int(h[j:j + 2], 16) for j in (0, 2, 4))
    return RGBColor(int(r * k), int(g * k), int(b * k))

def _mode_named(dev, *names):
    for n in names:
        for m in dev.modes:
            if m.name.lower() == n: return m
    return None

def _loop(gen):
    try:
        import audio_api
        c, cf = client(), cfg()
        devs = [c.devices[i] for i in cf["devices"] if 0 <= i < len(c.devices)] or list(c.devices)
        saved = [(d, d.active_mode) for d in devs]
        for d in devs:
            if cf["style"] == "pulse":
                m = _mode_named(d, "direct", "static", "custom")
                if m: d.set_mode(m)
        sm, last = 0.0, {}
        while ST["run"] and ST["gen"] == gen:
            p = level_to_power(audio_api.level()["v"], cf["sens"])
            sm = p if p > sm else sm * 0.82 + p * 0.18          # quick to rise, slow to fall
            ST["lv"] = sm
            k = cf["floor"] + (1 - cf["floor"]) * sm
            for d in devs:
                if cf["style"] == "pulse":
                    d.set_color(_rgb(cf["color"], k))
                else:                                           # keep the keyboard's own effect, change its brightness / speed
                    m = d.modes[d.active_mode]
                    key = (round(k * 12), d.name)
                    if last.get(d.name) == key: continue
                    last[d.name] = key
                    if getattr(m, "brightness_min", None) is not None and m.brightness_max is not None:
                        m.brightness = int(m.brightness_min + (m.brightness_max - m.brightness_min) * k)
                    if getattr(m, "speed_min", None) is not None and m.speed_max is not None:
                        m.speed = int(m.speed_min + (m.speed_max - m.speed_min) * k)
                    d.set_mode(m)
            time.sleep(0.07)
        for d, a in saved:                                      # put the keyboard back how it was
            try: d.set_mode(a)
            except Exception: pass
    except Exception as e:
        ST["msg"] = "Stopped: " + str(e)[:160]
    finally:
        if ST["gen"] == gen: ST["run"] = False

def start():
    ST["gen"] += 1; ST["run"] = True; ST["msg"] = ""
    threading.Thread(target=_loop, args=(ST["gen"],), daemon=True).start()

def stop():
    ST["run"] = False; ST["gen"] += 1

def install():
    py = sys.executable.replace("pythonw.exe", "python.exe")
    r = subprocess.run([py, "-m", "pip", "install", "openrgb-python"], capture_output=True, text=True, timeout=240,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"ok": r.returncode == 0, "msg": "Installed." if r.returncode == 0 else (r.stderr or r.stdout)[-300:]}

def status():
    s = {"running": ST["run"], "level": round(ST["lv"], 3), "msg": ST["msg"], "cfg": cfg(), "lib": True, "server": False, "devices": []}
    try: import openrgb  # noqa
    except ImportError: s["lib"] = False; return s
    try: s["devices"] = devices(); s["server"] = True
    except Exception as e: s["err"] = str(e)[:140]
    return s

def handle(h, method):
    from urllib.parse import urlparse, parse_qs
    q = parse_qs(urlparse(h.path).query); act = (q.get("act") or [""])[0]
    if act:
        if method != "POST" or not h.headers.get("X-PhoneDeck"): return h.send(json.dumps({"ok": False, "msg": "Refused"}), code=403)
        if act == "install": return h.send(json.dumps(install()))
        if act == "start": start()
        elif act == "stop": stop()
        elif act == "set":
            n = int(h.headers.get("Content-Length") or 0); d = json.loads(h.rfile.read(n) or b"{}"); c = cfg()
            if d.get("style") in ("pulse", "effect"): c["style"] = d["style"]
            if isinstance(d.get("color"), str) and len(d["color"]) == 7: int(d["color"][1:], 16); c["color"] = d["color"]
            if "sens" in d: c["sens"] = max(0.2, min(4.0, float(d["sens"])))
            if isinstance(d.get("devices"), list): c["devices"] = [int(x) for x in d["devices"]]
            save(c)
            if ST["run"]: stop(); time.sleep(0.2); start()    # apply the new settings right away
        return h.send(json.dumps(status()))
    h.send(json.dumps(status()))

def selftest():
    try: import openrgb  # noqa
    except ImportError: return "warn", "optional: install the helper on its page (needs OpenRGB)"
    return "ok", "ready"
