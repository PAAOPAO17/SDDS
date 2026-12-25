"""Gesture volume: pinch to grab, then lean your hand about 30 degrees right (louder) or left (quieter) and the volume glides; level again and it stops. Hand tracking (MediaPipe) runs in its own process, only while switched on.
GET  /api/x/gesture                     -> status: setup, cameras, live volume / hand / direction
POST /api/x/gesture?act=cfg             {on, cam, sens, reverse, fps}
POST /api/x/gesture?act=install         one-time: pip install + the hand model download (in the background)
GET  /api/x/gesture?act=cams            -> refresh the camera list
Run directly it is the camera + tracking process:  python gesture.py --worker --index N --fps F --model FILE   (and --list prints the camera names)."""
import importlib, importlib.util, json, math, os, queue, re, subprocess, sys, threading, time, types, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent   # the data folder, like the other features
CFGF, LOG, WLOG, MODEL = ROOT / "gesture.json", ROOT / "cache" / "gesture-install.log", ROOT / "cache" / "gesture-worker.log", ROOT / "cache" / "hand_landmarker.task"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FLAGS = (NOWIN | 0x4000) if os.name == "nt" else 0       # no console window; below-normal priority so a game always wins the CPU
PHONE = re.compile(r"obs|droidcam|iriun|camo|epoccam|ivcam", re.I)      # virtual cameras that carry the phone's picture

# ---------------------------------------------------------------- hand maths (pure, no camera)
def wrap(d): return (d + math.pi) % (2 * math.pi) - math.pi

def metrics(pts):
    """pts: the 21 hand landmarks as (x, y) in PIXELS. -> pinch ratio (thumb-index gap / hand width) and the angle + length of two lines that turn with the hand:
    wrist -> middle knuckle, and index knuckle -> pinky knuckle."""
    d = lambda i, j: math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1])
    size = max(d(5, 17), 0.7 * d(0, 9)) or 1e-6      # knuckle width, or the palm if the hand is turned edge-on
    seg = ((0, 9), (5, 17))
    return {"p": d(4, 8) / size, "a": [math.atan2(pts[j][1] - pts[i][1], pts[j][0] - pts[i][0]) for i, j in seg], "l": [d(i, j) for i, j in seg], "c": pts[0], "s": size}

class Knob:
    """Pinch = grab, tilt = glide. feed() takes one tracking frame and returns how many percent to change the volume (0 when level).
    The tilt is measured from where your hand was when you grabbed: lean it about 30 degrees right and the volume keeps rising slowly, lean left and it keeps falling, back to level and it stops.
    Angles in the picture grow clockwise (y points down); a camera facing you sees your twist mirrored, so camera-counter-clockwise = you turning right = louder.
    A hand that swings or falls as a whole (dropping your arm) is not a lean: those frames are ignored, and if the hand then vanishes while still pinched `dropped` is set so the caller can take back the last moments."""
    ON, OFF = 0.55, 0.85                  # pinch ratio to grab / to let go (two values = no flicker)
    GRAB_FRAMES, OPEN_FRAMES, LOST_S = 3, 2, 0.2
    DZ = math.radians(7)                  # lean less than this and nothing moves (hand wobble, closing the fingers)
    REF = math.radians(30)                # at this lean the volume glides at RATE
    RATE = 12.0                           # percent per second at REF and sensitivity 1 (0 -> 100 in about 8 s)
    TOP = 1.8                             # leaning further never glides faster than TOP x RATE
    SMOOTH = 0.4                          # how fast the lean follows the hand (0..1 per frame): steadies tracking jitter
    MAX_STEP = math.radians(35)           # a bigger jump in one frame is a tracking glitch, ignored
    MAX_DV = 3.0                          # percent per frame at the very most: no sudden jumps
    FAST_ROT = math.radians(160)          # degrees per second: a hand swinging faster than this is dropping, not leaning
    FAST_MOVE = 2.2                       # hand sizes per second: moving the whole hand (arm falling), not leaning it
    HOLD_S = 0.35                         # after a swing, wait this long before gliding again
    SLEW_UP, SLEW_DN = 50.0, 150.0        # percent per second, per second: eases the glide in and out

    def __init__(self, sens=1.0, reverse=False):
        self.sens, self.reverse = sens, reverse
        self.on = False; self.dir = 0; self.dir_t = -9.0; self.dropped = None; self.reset()

    def reset(self):
        self.on = False; self.n = self.open = 0; self.last = None; self.tilt = self.ts = self.rate = 0.0; self.pt = None; self.seen = 0.0; self.hold = 0.0

    def direction(self, t): return self.dir if t - self.dir_t < 0.4 else 0

    def feed(self, m, t):
        if m is None:                                   # no hand in the picture
            if self.on and t - self.seen > self.LOST_S: seen = self.seen; self.reset(); self.dropped = seen     # it vanished while pinched: probably dropped
            self.n = 0; self.last = None; self.pt = None; self.rate = 0.0
            return 0.0
        self.seen = t
        prev, self.last = self.last, m
        if not self.on:
            self.n = self.n + 1 if m["p"] < self.ON else 0
            if self.n >= self.GRAB_FRAMES: self.on = True; self.tilt = self.ts = self.rate = 0.0; self.open = 0; self.pt = t; self.hold = 0.0
            return 0.0
        self.open = self.open + 1 if m["p"] > self.OFF else 0
        if self.open >= self.OPEN_FRAMES: self.reset(); self.seen = t; return 0.0
        dt, self.pt = (min(t - self.pt, 0.25) if self.pt is not None else 0.0), t
        if prev is None or dt <= 0: return 0.0
        num = den = 0.0
        for k in (0, 1):                                # average how far each line turned; skip a line that is nearly end-on
            w = min(prev["l"][k], m["l"][k])
            if w >= 0.35 * max(m["l"]): num += w * wrap(m["a"][k] - prev["a"][k]); den += w
        d = num / den if den else 0.0
        if abs(d) > self.MAX_STEP: d = 0.0
        mv = math.hypot(m["c"][0] - prev["c"][0], m["c"][1] - prev["c"][1]) / max(m["s"], 1e-6) / dt if "c" in m and "c" in prev else 0.0
        if abs(d) / dt > self.FAST_ROT or mv > self.FAST_MOVE: self.hold = t + self.HOLD_S      # the hand is swinging or falling
        swing = t < self.hold
        if not swing:
            self.tilt += d if self.reverse else -d      # + = you lean right
            self.ts += self.SMOOTH * (self.tilt - self.ts)
        a = abs(self.ts); sgn = 1 if self.ts > 0 else -1
        target = 0.0 if swing or a <= self.DZ else sgn * min(self.TOP, (a - self.DZ) / (self.REF - self.DZ)) * self.RATE * self.sens
        up = target * self.rate >= 0 and abs(target) > abs(self.rate)
        lim = (self.SLEW_UP if up else self.SLEW_DN) * max(1.0, self.sens) * dt
        self.rate += max(-lim, min(lim, target - self.rate))
        if abs(self.rate) < 0.05: return 0.0
        self.dir, self.dir_t = (1 if self.rate > 0 else -1), t
        cap = self.MAX_DV * max(1.0, self.sens)
        return max(-cap, min(cap, self.rate * dt))

# ---------------------------------------------------------------- persistent state (the server re-reads this file on every request, so state lives in a shared module)
_NS = sys.modules.setdefault("pd_gesture_state", types.ModuleType("pd_gesture_state"))
if not hasattr(_NS, "G"):
    _NS.G = {"lock": threading.RLock(), "gen": 0, "proc": None, "th": None, "cfg": None, "knob": Knob(), "vol": None, "vf": 50.0, "w": None, "cams": [], "cams_t": 0.0, "nophone": 0.0,
             "job": {"running": False, "step": "", "err": ""}, "st": {"state": "off", "msg": "", "cam": "", "hand": False, "grab": False, "dir": 0, "vol": None, "mute": False, "fps": 0.0}}
G = _NS.G
DEF = {"cam": "auto", "sens": 1.0, "reverse": False, "fps": 12}

def cfg():
    if G["cfg"] is None:
        try: saved = json.loads(CFGF.read_text(encoding="utf-8"))
        except Exception: saved = {}
        G["cfg"] = {**DEF, **{k: v for k, v in saved.items() if k in DEF}, "on": False}   # "on" is never remembered: the camera never starts by itself
    return G["cfg"]

class Vol:
    """The same Windows master volume the PhoneDeck knob and slider use, so both always agree."""
    def get(self):
        import winvol
        with winvol.Endpoint() as e: return e.level(), e.muted()
    def set(self, v, unmute=False):
        import winvol
        with winvol.Endpoint() as e:
            e.set_level(v)
            if unmute and e.muted(): e.set_muted(False)

def _vol():
    if G["vol"] is None: G["vol"] = Vol()
    return G["vol"]

def _apply(dv):
    vol, st = _vol(), G["st"]
    cur, mute = vol.get()
    if G["w"] is None or abs(cur - G["w"]) >= 2: G["vf"] = float(cur)   # someone else moved it (phone knob, keyboard): follow, never fight
    G["vf"] = max(0.0, min(100.0, G["vf"] + dv)); nv = round(G["vf"])
    if nv != cur or (mute and dv > 0): vol.set(nv, unmute=dv > 0)
    G["w"] = nv; st["vol"] = nv; st["mute"] = mute and dv <= 0
    if nv != cur: G.setdefault("hist", []).append((time.time(), nv - cur)); del G["hist"][:-60]

UNDO_S = 0.5     # the hand vanished while pinched: take back this much of the last tilting
def _undo(seen):
    """Dropping your arm must never move the volume: give back what the last half second of leaning did (never when someone else has touched the volume since)."""
    h, G["hist"] = G.get("hist", []), []
    vol, st = _vol(), G["st"]
    cur, mute = vol.get()
    back = sum(d for t0, d in h if t0 >= seen - UNDO_S)
    if G["w"] is None or abs(cur - G["w"]) >= 2 or abs(back) < 1: return
    nv = max(0, min(100, cur - back)); vol.set(nv); G["w"] = nv; G["vf"] = float(nv); st["vol"] = nv

def _frame(msg, t):
    st, kn, c = G["st"], G["knob"], cfg()
    kn.sens, kn.reverse = c["sens"], c["reverse"]
    was = kn.on
    dv = kn.feed({k: msg[k] for k in ("p", "a", "l", "c", "s") if k in msg} if msg.get("h") else None, t)
    try:
        if kn.on and not was:
            cur, mute = _vol().get(); G["vf"], G["w"] = float(cur), cur; st["vol"], st["mute"] = cur, mute; G["hist"] = []
        if dv: _apply(dv)
        if kn.dropped is not None: seen, kn.dropped = kn.dropped, None; _undo(seen)
        st["err"] = ""
    except Exception as e: st["err"] = "Can't reach the Windows volume: " + str(e)[:80]
    st.update(hand=bool(msg.get("h")), grab=kn.on, dir=kn.direction(t), state="grabbed" if kn.on else "hand" if msg.get("h") else "searching")
    if msg.get("h"): st["black"] = False
    st["dark"] = bool(msg.get("dk"))
    st["msg"] = "The camera picture is black. Start Phone webcam and OBS Virtual Camera." if st.get("black") else {"grabbed": "Lean your hand: right = louder, left = quieter. Level = stop", "hand": "Pinch your thumb and finger to start", "searching": "Keep your whole hand inside the picture" if msg.get("edge") else "Show your hand to the camera"}[st["state"]]

# ---------------------------------------------------------------- cameras + the tracking process
def _py():
    p = sys.executable
    if p.lower().endswith("pythonw.exe") and os.path.exists(p[:-5] + ".exe"): p = p[:-5] + ".exe"   # python.exe + no window = reliable pipes
    return p

def _cams(force=False):
    if (force or time.time() - G["cams_t"] > 15) and not G.get("listing"):
        G["listing"] = True
        try:
            r = subprocess.run([_py(), str(Path(__file__).resolve()), "--list"], capture_output=True, text=True, timeout=25, creationflags=NOWIN)
            G["cams"] = [{"i": i, "name": n, "phone": bool(PHONE.search(n))} for i, n in enumerate(json.loads(r.stdout.strip().splitlines()[-1]))]
        except Exception: pass                      # keep the last list
        G["cams_t"] = time.time(); G["listing"] = False
    return G["cams"]

def _phone_on():
    """Is the Phone webcam feature running (scrcpy -> OBS Virtual Camera)?"""
    try:
        f = Path(__file__).with_name("webcam.py")
        if not f.exists(): return False
        spec = importlib.util.spec_from_file_location("ext_webcam_probe", f); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return bool(m._running())
    except Exception: return False

def _pick():
    """(camera, why not). Auto = the phone camera when it is on and shows a picture, otherwise the first webcam."""
    cams, want = _cams(), cfg()["cam"]
    phone, web = [c for c in cams if c["phone"]], [c for c in cams if not c["phone"]]
    if not cams: return None, "No camera found. Plug in a webcam, or start Phone webcam and OBS Virtual Camera."
    if want == "auto":
        if phone and time.time() > G["nophone"] and _phone_on(): return phone[0], ""
        c = (web or phone or [None])[0]; return c, ""
    if want == "phone": return (phone[0], "") if phone else (None, "No phone camera yet. Start Phone webcam, then OBS Virtual Camera.")
    if want == "webcam": return (web[0], "") if web else (None, "No webcam found.")
    return next((c for c in cams if c["name"] == want), None) or (phone or web)[0], ""    # a chosen camera that is unplugged: use another

def _kill(p):
    try:
        p.stdin.close()
    except Exception: pass
    try: p.wait(1.5)
    except Exception:
        try: p.kill(); p.wait(2)
        except Exception: pass

def _say(state, msg):
    G["st"].update(state=state, msg=msg, hand=False, grab=False, dir=0, black=False)

def _nap(my, s):
    end = time.time() + s
    while time.time() < end and G["gen"] == my and cfg()["on"]: time.sleep(0.2)

def _wcmd(cam): return [_py(), str(Path(__file__).resolve()), "--worker", "--index", str(cam["i"]), "--fps", str(cfg()["fps"]), "--model", str(MODEL)]

def _session(my, cam):
    """One tracking process on one camera, until it ends. -> 'stop' | 'fatal' | 'retry' | 'switch'."""
    st, kn = G["st"], G["knob"]
    st.update(state="starting", msg="Opening " + cam["name"] + "…", cam=cam["name"], fps=0.0, black=False)
    WLOG.parent.mkdir(parents=True, exist_ok=True)
    cmd = _wcmd(cam)
    try:
        with open(WLOG, "wb") as wl: p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=wl, creationflags=FLAGS, cwd=str(ROOT))
    except OSError as e: _say("error", "Can't start hand tracking: " + str(e)[:100]); return "retry"
    G["proc"] = p; q = queue.Queue()
    threading.Thread(target=lambda: (list(map(q.put, p.stdout)), q.put(None)), daemon=True).start()
    last = chk = fr_t = time.time(); fr = 0; end = "retry"
    try:
        while cfg()["on"] and G["gen"] == my:
            try: line = q.get(timeout=1)
            except queue.Empty:
                if time.time() - last > 10: _say("error", "The camera stopped answering. Trying again…"); break
                continue
            if line is None: break
            try: m = json.loads(line)
            except ValueError: continue
            now = time.time(); last = now
            if m.get("e") == "f":
                _frame(m, now); fr += 1
                if now - fr_t >= 2: st["fps"] = round(fr / (now - fr_t), 1); fr, fr_t = 0, now
            elif m.get("e") == "black":
                if cfg()["cam"] == "auto" and cam["phone"] and any(not c["phone"] for c in G["cams"]): G["nophone"] = now + 30; end = "switch"; break    # no picture from the phone camera: use the webcam for now
                st["black"] = True
            elif m.get("e") == "err":
                _say("error", m["msg"]); end = "fatal" if m.get("k") in ("deps", "model") else "retry"; break
            if now - chk > 10:                          # Auto follows the phone camera when it starts or stops
                chk = now; c2, _ = _pick()
                if c2 and c2["name"] != cam["name"]: end = "switch"; break
        else: end = "stop"
    finally:
        _kill(p); G["proc"] = None; kn.reset()
    return end

def _loop(my):
    while cfg()["on"] and G["gen"] == my:
        cam, why = _pick()
        if not cam: _say("error", why); _nap(my, 3); continue
        end = _session(my, cam)
        if end == "fatal": cfg()["on"] = False; break
        if end == "retry": _nap(my, 3)
    if G["gen"] == my: _say("off", "")

def _deps():
    importlib.invalidate_caches()   # a pip install that just finished must show up
    ok = lambda n: importlib.util.find_spec(n) is not None
    return {"mp": ok("mediapipe"), "grab": ok("pygrabber"), "model": MODEL.exists() and MODEL.stat().st_size > 1_000_000}

def _start():
    with G["lock"]:
        d = _deps()
        if not all(d.values()): raise RuntimeError("Install hand tracking first (one time).")
        if getattr(sys, "frozen", False): raise RuntimeError("Needs the Python version of PhoneDeck.")
        _stop(keep_cfg=True)
        cfg()["on"] = True; G["gen"] += 1; my = G["gen"]
        G["st"].update(state="starting", msg="Starting…")
        G["th"] = threading.Thread(target=_loop, args=(my,), daemon=True); G["th"].start()

def _stop(keep_cfg=False):
    with G["lock"]:
        if not keep_cfg: cfg()["on"] = False
        G["gen"] += 1
        p = G["proc"]
        if p: _kill(p)
        G["knob"].reset(); G["st"].update(state="off", msg="", hand=False, grab=False, dir=0, fps=0.0)

def _set(b):
    c = cfg()
    if "cam" in b and isinstance(b["cam"], str): c["cam"] = b["cam"][:80]
    if "sens" in b: c["sens"] = max(0.3, min(3.0, float(b["sens"])))
    if "reverse" in b: c["reverse"] = bool(b["reverse"])
    if "fps" in b: c["fps"] = max(5, min(20, int(b["fps"])))
    try: CFGF.write_text(json.dumps({k: c[k] for k in DEF}), encoding="utf-8")
    except OSError: pass
    if "on" in b:
        if b["on"]: _start()
        else: _stop()
    elif "cam" in b and c["on"]: _start()           # another camera: reopen

# ---------------------------------------------------------------- one-time setup
def _install():
    with G["lock"]:
        if G["job"]["running"]: return
        G["job"] = {"running": True, "step": "Installing hand tracking (a few minutes)…", "err": ""}
    def run():
        try:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG, "wb") as lf:
                r = subprocess.run([_py(), "-m", "pip", "install", "--disable-pip-version-check", "mediapipe", "pygrabber"], stdout=lf, stderr=subprocess.STDOUT, creationflags=NOWIN)
            if r.returncode: raise RuntimeError("The install did not finish (see the last line below).")
            if not _deps()["model"]:
                G["job"]["step"] = "Downloading the hand model (8 MB)…"
                import urllib.request
                tmp = MODEL.with_suffix(".part")
                with urllib.request.urlopen(MODEL_URL, timeout=30) as r, open(tmp, "wb") as f:
                    while True:
                        b = r.read(1 << 16)
                        if not b: break
                        f.write(b)
                if tmp.stat().st_size < 1_000_000: raise RuntimeError("The model download was incomplete.")
                os.replace(tmp, MODEL)
        except Exception as e: G["job"]["err"] = str(e)[:200]
        G["job"]["running"], G["job"]["step"] = False, ""
    threading.Thread(target=run, daemon=True).start()

def _status():
    c, st = cfg(), dict(G["st"])
    if not c["on"] or st["vol"] is None or not st["grab"]:     # not turning it right now: show the real volume
        try: v, m = _vol().get(); st["vol"], st["mute"] = v, m
        except Exception: pass
    try: tail = LOG.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1][:160] if G["job"]["running"] or G["job"]["err"] else ""
    except Exception: tail = ""
    return {**st, "cfg": c, "deps": _deps(), "job": {**G["job"], "log": tail}, "cams": G["cams"], "alive": bool(G["proc"])}

def _body(h):
    n = int(h.headers.get("Content-Length") or 0)
    return json.loads(h.rfile.read(n) or b"{}") if n else {}

def handle(h, method):
    act = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("act", ["get"])[0]
    err = ""
    try:
        if method == "POST" and act == "cfg": _set(_body(h))
        elif method == "POST" and act == "install": _install()
        elif act == "cams": _cams(True)
        elif time.time() - G["cams_t"] > 15 and not G.get("listing"): threading.Thread(target=_cams, args=(True,), daemon=True).start()   # find the cameras in the background
    except Exception as e: err = str(e)
    h.send(json.dumps({**_status(), "error": err}))

# ---------------------------------------------------------------- the tracking process (python gesture.py --worker ...)
def _worker(a):
    def say(o): print(json.dumps(o), flush=True)
    try:
        import cv2, numpy as np, mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
    except ImportError: say({"e": "err", "k": "deps", "msg": "Hand tracking isn't installed. Tap Install."}); return 1
    if not Path(a.model).exists(): say({"e": "err", "k": "model", "msg": "The hand model is missing. Tap Install."}); return 1
    cv2.setNumThreads(1)
    cap = cv2.VideoCapture(int(a.index), cv2.CAP_DSHOW) if a.index.isdigit() else cv2.VideoCapture(a.index)
    if not cap.isOpened(): say({"e": "err", "msg": "The camera is busy or unavailable. Close other apps using it."}); return 2
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    try:
        lm = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(base_options=mpp.BaseOptions(model_asset_path=a.model), running_mode=vision.RunningMode.VIDEO,
             num_hands=1, min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5, min_tracking_confidence=0.5))
    except Exception as e: say({"e": "err", "k": "model", "msg": "Can't load the hand model: " + str(e)[:100]}); return 1
    threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()     # the server closed the pipe (or died): stop and free the camera
    t0 = last_hand = time.time(); nxt = 0.0; black = fails = ms = 0; gm = 1.0; luts = {}
    while True:
        if not cap.grab():
            fails += 1
            if fails > 40: say({"e": "err", "msg": "The camera was disconnected."}); return 3
            time.sleep(0.05); continue
        fails = 0; now = time.time()
        if now < nxt: continue                      # skipped frames are only grabbed, not decoded
        ok, f = cap.retrieve()
        if not ok: continue
        h, w = f.shape[:2]; sw = 320; sh = max(1, round(h * sw / w))
        small = cv2.resize(f, (sw, sh))
        mean = float(small.mean())
        black = black + 1 if mean < 4 else 0
        dark = mean < 95                            # dim room: brighten the shadows (gamma) so the hand still stands out; the hand model struggles in the dark
        if dark:
            tg = max(0.35, min(1.0, math.log(0.42) / math.log(max(mean, 8.0) / 255)))
            gm = tg if gm == 1.0 else 0.8 * gm + 0.2 * tg      # jump to it when the light drops, then follow gently (no flicker)
            k = round(gm, 2)
            if k not in luts: luts[k] = (((np.arange(256) / 255.0) ** k) * 255).astype("uint8")
            small = cv2.LUT(small, luts[k])
        else: gm = 1.0
        if black == 30: say({"e": "black"})
        ms = max(ms + 1, int((now - t0) * 1000))
        res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(small, cv2.COLOR_BGR2RGB)), ms)
        if res.hand_landmarks:
            lms = res.hand_landmarks[0]
            if min(p.x for p in lms) < 0.01 or max(p.x for p in lms) > 0.99 or min(p.y for p in lms) < 0.01 or max(p.y for p in lms) > 0.99:
                say({"e": "f", "h": 0, "edge": 1, "dk": int(dark)})      # a hand leaving the picture (or dropped out of it) reads badly: treat it as gone
            else:
                last_hand = now
                m = metrics([(p.x * sw, p.y * sh) for p in lms])
                say({"e": "f", "h": 1, "p": round(m["p"], 3), "a": [round(x, 4) for x in m["a"]], "l": [round(x, 1) for x in m["l"]], "c": [round(m["c"][0], 1), round(m["c"][1], 1)], "s": round(m["s"], 1), "dk": int(dark)})
        else: say({"e": "f", "h": 0, "dk": int(dark)})
        nxt = now + (1.0 / a.fps if now - last_hand < 3 else 0.25)     # nobody there for a while: look only 4 times a second

def _list():
    try:
        from pygrabber.dshow_graph import FilterGraph
        print(json.dumps(FilterGraph().get_input_devices()))
    except Exception: print("[]")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--worker", action="store_true"); ap.add_argument("--list", action="store_true")
    ap.add_argument("--index", default="0"); ap.add_argument("--fps", type=int, default=12); ap.add_argument("--model", default=str(MODEL))
    a = ap.parse_args()
    if a.list: _list()
    elif a.worker: sys.exit(_worker(a))
