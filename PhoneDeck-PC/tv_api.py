"""Google TV / Android TV remote (official remote protocol, same as the Google TV app).
pip install androidtvremote2   |  PC and TV must be on the same network."""
import asyncio, json, threading, urllib.parse
from pathlib import Path

from paths import ROOT, DATA
D = DATA / "tv"; D.mkdir(exist_ok=True)
CERT, KEY, CFG = str(D / "cert.pem"), str(D / "key.pem"), D / "tv.json"
APPS = [["YouTube", "https://www.youtube.com"], ["Netflix", "https://www.netflix.com/title"],
        ["Disney+", "https://www.disneyplus.com"], ["Prime Video", "https://app.primevideo.com"]]  # edit in tv/tv.json
LOOP = asyncio.new_event_loop(); threading.Thread(target=LOOP.run_forever, daemon=True).start()
R = {"remote": None, "pairing": False}

def run(coro, t=20): return asyncio.run_coroutine_threadsafe(coro, LOOP).result(t)
def cfg():
    try: return json.loads(CFG.read_text())
    except Exception: return {}
def save(**kw): CFG.write_text(json.dumps({**cfg(), **kw}))

async def _new(host):
    from androidtvremote2 import AndroidTVRemote
    r = AndroidTVRemote("PhoneDeck", CERT, KEY, host)
    await r.async_generate_cert_if_missing()
    return r

async def _pair_start(host):
    r = await _new(host); await r.async_start_pairing()
    R.update(remote=r, pairing=True); save(host=host, paired=False)

async def _pair_finish(code):
    r = R["remote"]; await r.async_finish_pairing(code)
    save(paired=True); R["pairing"] = False
    await r.async_connect(); r.keep_reconnecting()

async def _ensure():
    c = cfg()
    if not c.get("paired"): raise RuntimeError("TV not paired yet")
    if R["remote"] is None or R["pairing"]:
        r = await _new(c["host"]); await r.async_connect(); r.keep_reconnecting(); R["remote"] = r
    return R["remote"]

async def _status():
    c = cfg(); s = {"host": c.get("host", ""), "paired": bool(c.get("paired")), "apps": c.get("apps", APPS)}
    if s["paired"]:
        try:
            r = await _ensure()
            s.update(connected=True, is_on=r.is_on, app=r.current_app, volume=r.volume_info)
        except Exception as e:
            s.update(connected=False, error=f"TV unreachable ({e}). Is it on and on the same Wi-Fi?")
    return s

async def _ctl(d):
    r = await _ensure(); c = d["cmd"]
    if c == "key":
        err = None
        for k in (d["key"], "KEYCODE_" + d["key"]):
            try: return r.send_key_command(k)
            except Exception as e: err = e
        raise err
    if c == "app": r.send_launch_app_command(d["app"])
    elif c == "text": r.send_text(d["text"])

def handle(h, method):
    p = urllib.parse.urlparse(h.path).path.rsplit("/", 1)[-1]
    try:
        if method == "GET":
            return h.send(json.dumps(run(_status()), default=str))
        d = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
        if p == "pair_start": run(_pair_start(d["host"].strip()))
        elif p == "pair_finish": run(_pair_finish(d["code"].strip()))
        else: run(_ctl(d))
        h.send('{"ok":true}')
    except ImportError:
        h.send('{"error":"pip install androidtvremote2"}', code=500)
    except Exception as e:
        h.send(json.dumps({"error": str(e) or e.__class__.__name__}), code=500)
