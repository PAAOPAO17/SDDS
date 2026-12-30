"""Which functions are switched on right now, so their buttons can light up. GET /api/x/onstate -> {voicemod, webcam, gesture, rgbsync, lockpc}
Asked every few seconds while the deck is on the screen, so it stays cheap: what PhoneDeck already knows, one look at the program names every 6 s, and Voicemod only while it runs."""
import json, sys, threading, time

M = sys.__dict__.setdefault("_pd_onstate", {"at": 0.0, "names": set(), "vm": False, "vmt": 0.0, "busy": False})      # this file is read again on every call

def _names():
    if time.time() - M["at"] > 6:
        import psutil
        M["at"] = time.time(); M["names"] = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    return M["names"]

def _voicemod():
    """The voice changer's own switch, asked in the background so a slow Voicemod never holds up the deck."""
    if not any(n.startswith("voicemod") for n in _names()): M["vm"] = False; return False
    if time.time() - M["vmt"] > 8 and not M["busy"]:
        M["busy"] = True
        def ask():
            try:
                import importlib.util, pathlib
                s = importlib.util.spec_from_file_location("ext_voicemod_on", pathlib.Path(__file__).with_name("voicemod.py")); v = importlib.util.module_from_spec(s); s.loader.exec_module(v)
                v.PORTS = v.PORTS[:1]
                with v.Session() as q: x = v._obj(q.call("getVoiceChangerStatus")); M["vm"] = bool(x.get("value") if isinstance(x, dict) else x)
            except BaseException: M["vm"] = False
            finally: M["vmt"] = time.time(); M["busy"] = False
        threading.Thread(target=ask, daemon=True).start()
    return M["vm"]

def _gesture():
    g = getattr(sys.modules.get("pd_gesture_state"), "G", None)
    return bool(g and (g.get("cfg") or {}).get("on") and g.get("proc"))

def handle(h, method):
    def ok(f):
        try: return bool(f())
        except Exception: return False
    import pclock
    h.send(json.dumps({"voicemod": ok(_voicemod), "webcam": ok(lambda: "scrcpy.exe" in _names()), "gesture": ok(_gesture),
                       "rgbsync": ok(lambda: sys.__dict__.get("_pd_rgb", {}).get("run")), "lockpc": ok(pclock.locked)}))
