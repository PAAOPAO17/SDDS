"""Stream the PC's audio (WASAPI loopback) to the phones' speakers. pip install pyaudiowpatch"""
import array, collections, json, math, socket, struct, threading, time, urllib.parse

S = {"tok": 0}

def _one_at_a_time():
    """Windows' sound library may not be started, stopped, or have a stream opened or closed by two threads at the same moment: that can end the whole program with a memory error.
    A phone that reconnects does exactly that (the old capture closes while the new one opens and the page asks for the status), so these four calls now wait for each other, wherever in PhoneDeck they are made."""
    try: import pyaudiowpatch, _portaudiowpatch as c
    except ImportError: return
    if getattr(c, "_pd_lock", None): return
    lock = c._pd_lock = threading.RLock()
    def wait(f):
        def g(*a, **k):
            with lock: return f(*a, **k)
        return g
    for n in ("initialize", "terminate", "open", "close"): setattr(c, n, wait(getattr(c, n)))
_one_at_a_time()

def _device(p, pa):
    w = p.get_host_api_info_by_type(pa.paWASAPI)
    dev = p.get_device_info_by_index(w["defaultOutputDevice"])
    if dev.get("isLoopbackDevice"):
        return dev
    for lb in p.get_loopback_device_info_generator():
        if dev["name"] in lb["name"]:
            return lb
    raise RuntimeError("no loopback device for " + dev["name"])

def status():
    try:
        import pyaudiowpatch as pa
    except ImportError:
        return {"ok": False, "error": "On the PC run: pip install pyaudiowpatch"}
    p = pa.PyAudio()
    try:
        d = _device(p, pa)
        return {"ok": True, "device": d["name"], "rate": int(d["defaultSampleRate"]), "channels": int(d["maxInputChannels"])}
    except Exception as e:
        return {"ok": False, "error": f"No audio device ({e})"}
    finally:
        p.terminate()

def scaled(data, g):
    """16-bit samples * gain. WASAPI loopback hears the sound BEFORE Windows' volume slider, so without this the phone ignores the PC volume."""
    if g >= .995: return data
    if g <= .004: return bytes(len(data))
    return array.array("h", [int(x * g) for x in array.array("h", data)]).tobytes()

# Games play surround (5.1/7.1): voices in the centre, ambience and positional sound in the rear/side speakers. Keeping only front left/right (what this did before) lost most of a game;
# videos and music are stereo, so they were fine. Index of each speaker in the interleaved frame (Windows order: FL FR C LFE BL BR SL SR) -> (left gain, right gain)
_MIX = {3: {2: (.5, .5)}, 4: {2: (.45, 0), 3: (0, .45)},
        5: {2: (.5, .5), 3: (.45, 0), 4: (0, .45)},
        6: {2: (.5, .5), 3: (.25, .25), 4: (.45, 0), 5: (0, .45)},
        7: {2: (.5, .5), 3: (.25, .25), 4: (.3, .3), 5: (.45, 0), 6: (0, .45)},
        8: {2: (.5, .5), 3: (.25, .25), 4: (.4, 0), 5: (0, .4), 6: (.4, 0), 7: (0, .4)}}

def downmix(data, ch):
    """Interleaved 16-bit n-channel -> interleaved stereo, all speakers kept (C-speed: slicing + audioop, no per-sample Python)."""
    try: import audioop
    except ImportError:   # Python 3.13+: no audioop; fall back to the front pair
        return b"".join(data[i:i + 4] for i in range(0, len(data), ch * 2))
    a = array.array("h", data); L = a[0::ch].tobytes(); R = a[1::ch].tobytes()
    for i, (gl, gr) in _MIX.get(min(ch, 8), _MIX[8]).items():
        if i >= ch: continue
        c = a[i::ch].tobytes()
        if gl: L = audioop.add(L, audioop.mul(c, 2, gl), 2)
        if gr: R = audioop.add(R, audioop.mul(c, 2, gr), 2)
    out = array.array("h", bytes(len(L) * 2)); out[0::2] = array.array("h", L); out[1::2] = array.array("h", R)
    return out.tobytes()

def probe(secs=2.0):
    """Listen on EVERY playback device for a moment and report how loud each is: shows which device the game is really playing on."""
    import pyaudiowpatch as pa
    p = pa.PyAudio(); res = []
    try:
        w = p.get_host_api_info_by_type(pa.paWASAPI); dflt = p.get_device_info_by_index(w["defaultOutputDevice"])["name"]
        devs, streams = list(p.get_loopback_device_info_generator()), []
        for d in devs:
            r = {"name": d["name"], "ch": int(d["maxInputChannels"]), "rate": int(d["defaultSampleRate"]), "peak": 0, "default": dflt in d["name"], "err": ""}
            def cb(data, n, t, status, r=r):
                m = max((abs(x) for x in array.array("h", data)), default=0); r["peak"] = max(r["peak"], m); return (None, pa.paContinue)
            try: streams.append(p.open(format=pa.paInt16, channels=r["ch"], rate=r["rate"], frames_per_buffer=1024, input=True, input_device_index=d["index"], stream_callback=cb))
            except Exception as e: r["err"] = str(e)[:80]
            res.append(r)
        time.sleep(secs)
        for st in streams:
            try: st.close()
            except Exception: pass
        for r in res: r["peak"] = round(r["peak"] * 100 / 32767)
    finally:
        p.terminate()
    return res

def _gain():
    """The Windows volume slider and mute, so the phones follow them."""
    try:
        import winvol
        v, m = winvol.level(); return 0.0 if m else v
    except Exception: return 1.0

def _fast():
    """deckfast.dll (Rust, source in SDDS): the per-sample work of this file. None without it, then the Python below does the same."""
    try:
        import ctypes, os
        from paths import ROOT
        L = ctypes.CDLL(str(ROOT / ("deckfast.dll" if os.name == "nt" else "libdeckfast.so")))
        if L.df_version() != 1: return None
        L.df_boost.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_double, ctypes.c_double, ctypes.c_double]; L.df_boost.restype = ctypes.c_double
        L.df_stereo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p]; L.df_stereo.restype = None
        return L
    except Exception: return None
FAST = _fast()
_gains = {}
def fast_stereo(data, ch):
    if ch not in _gains:
        m = _MIX.get(min(ch, 8), _MIX[8]); _gains[ch] = array.array("d", [g for i in range(ch) for g in ((1, 0) if i == 0 else (0, 1) if i == 1 else m.get(i, (0, 0)))])
    n = len(data) // (2 * ch); a, out = array.array("h", data), array.array("h", bytes(n * 4)); FAST.df_stereo(a.buffer_info()[0], out.buffer_info()[0], n, ch, _gains[ch].buffer_info()[0]); return out.tobytes()

class Booster:
    """Volume boost for the phones (setting audioBoost, 1 = off): quiet sound gets the whole boost. Loud peaks are turned down for a moment and rounded off, so they don't crackle.
    Works inside each piece, so it adds no delay."""
    TOP, KNEE, STEP = 1.5, .6, 128      # how far a peak may go into the rounding, where that begins, and frames per gain step
    table = None
    def __init__(self): self.g = 1.0

    @classmethod
    def _table(cls):
        """Rounded value for every sample * gain up to MAX_BOOST. A negative number counts from the end, so one lookup does both signs."""
        n, k = int(32768 * MAX_BOOST) + 2, cls.KNEE
        up = [int(32767 * (u if u <= k else k + (1 - k) * math.tanh((u - k) / (1 - k)))) for u in (i / 32768 for i in range(n))]
        cls.table = array.array("h", up + [-v for v in reversed(up[1:])])

    def play(self, data, ch, vol, boost):
        """The PC's volume and the boost, in one go."""
        if not FAST: return self.run(scaled(data, vol), ch, boost)
        if vol >= .995 and boost <= 1 and self.g <= 1.001: self.g = 1.0; return data
        a = array.array("h", data); self.g = FAST.df_boost(a.buffer_info()[0], len(a), ch, vol, boost, self.g); return a.tobytes()

    def run(self, data, ch, boost):
        if boost <= 1 and self.g <= 1.001: self.g = 1.0; return data
        if self.table is None: self._table()
        a, n, tab, out, g = array.array("h", data), self.STEP * ch, self.table, array.array("h"), self.g
        parts = [a[i:i + n] for i in range(0, len(a), n)]
        need = [min(boost, self.TOP * 32768 / max(max(p), -min(p), 1)) for p in parts]
        for i, p in enumerate(parts):
            to = min(need[i], need[min(i + 1, len(need) - 1)], g + max(0.0, boost - g) * .035)      # down at once, back up in about 0.1 s
            d = (to - g) / len(p)
            out.extend([tab[int(x * (g + d * j))] for j, x in enumerate(p)]); g = to
        self.g = g
        return out.tobytes()

MAX_BOOST = 4.0
_bst = [None, 1.0]
def _boost():
    """The setting, read again only when settings.json has changed (this is asked 4 times a second)."""
    try:
        import sync_api
        m = sync_api.SET.stat().st_mtime_ns
        if m != _bst[0]: _bst[:] = [m, max(1.0, min(MAX_BOOST, float(sync_api.read().get("audioBoost") or 1)))]
        return _bst[1]
    except Exception: return 1.0

# ---- one capture for every phone, so two phones can be speakers together.
# The PhoneDeck app's own player plays whatever arrives, as before. speaker.js asks for "?sync=1": it gets the capture time with every
# piece and plays each one at a set moment, HOLD ms and a bit later, so a phone on Wi-Fi has it in time. Master Control uses it, and the
# deck's pages on the USB phone switch to it while Master Control plays too ("from=usb"), so both follow the same clock.
FRAME = 1024
now = lambda: time.perf_counter() * 1000      # ms, the clock both phones are timed against

def _beat(rate, ch):
    """One "tug" and the silence after it, 0.7 s: played on both phones in place of the PC's sound, to line them up by ear."""
    out, ph = array.array("h", bytes(int(rate * .7) * ch * 2)), 0.0
    for i in range(int(rate * .16)):
        t = i / rate; ph += (55 + 260 * math.exp(-t * 45)) / rate
        v = int(26000 * min(1, t * 1500) * math.exp(-t * 22) * math.sin(2 * math.pi * ph))
        for c in range(ch): out[i * ch + c] = v
    return out.tobytes()

class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.blocks = collections.deque(maxlen=200)      # (number, first sample, capture time in ms, sound), about 4 s
        self.users, self.synced, self.usb, self.web, self.gen = 0, 0, 0, 0, 0
        self.rate, self.ch, self.err, self.running = 0, 2, None, False
        self.hold, self.left, self.beat = 250.0, -1e9, -1e9

    def held(self):
        """The delay the USB phone really gets: whole pieces."""
        return round(self.hold * self.rate / 1000 / FRAME) * FRAME * 1000 / self.rate if self.rate else self.hold

    def join(self):
        with self.cv:
            self.users += 1
            if not self.running:
                self.running, self.rate, self.err = True, 0, None
                self.blocks.clear(); self.gen += 1
                threading.Thread(target=self._capture, args=(self.gen,), daemon=True).start()
            self.cv.wait_for(lambda: self.rate or self.err, 10)
            if not self.rate:
                self.users -= 1
                raise RuntimeError(self.err or "The PC's sound could not be opened")
            return self.gen, (self.blocks[-1][0] if self.blocks else 0)

    def leave(self):
        with self.cv: self.users -= 1

    def after(self, gen, last):
        """New pieces since number `last`; None when the capture ended."""
        with self.cv:
            self.cv.wait_for(lambda: self.gen != gen or not self.running or (self.blocks and self.blocks[-1][0] > last), 2)
            if self.gen != gen or not self.running: return None
            return [b for b in self.blocks if b[0] > last]

    def _capture(self, gen):
        p = st = quiet = None
        try:
            import pyaudiowpatch as pa
            p = pa.PyAudio(); d = _device(p, pa)
            ch, rate = int(d["maxInputChannels"]), int(d["defaultSampleRate"])
            try:     # Windows sends nothing while the PC is silent, which would upset the timing: playing silence keeps it coming
                w = p.get_device_info_by_index(p.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"])
                if not w.get("isLoopbackDevice"):
                    oc = int(w["maxOutputChannels"])
                    quiet = p.open(format=pa.paInt16, channels=oc, rate=int(w["defaultSampleRate"]), output=True, output_device_index=w["index"],
                                   frames_per_buffer=FRAME, stream_callback=lambda a, n, t, f: (bytes(n * oc * 2), pa.paContinue))
            except Exception: quiet = None
            st = p.open(format=pa.paInt16, channels=ch, rate=rate, frames_per_buffer=FRAME, input=True, input_device_index=d["index"])
            with self.cv: self.rate, self.ch = rate, 1 if ch == 1 else 2; self.cv.notify_all()
            k, n, base, low, idle, g, tg, tug = 0, 0, None, None, None, 1.0, -1e9, None
            boost, booster = 1.0, Booster()
            while True:
                data = st.read(FRAME, exception_on_overflow=False); t = now()
                if t - tg > 250: g, boost, tg = _gain(), _boost(), t
                if ch > 2: data = fast_stereo(data, ch) if FAST else downmix(data, ch)
                if t < self.beat:
                    if tug is None: tug = _beat(rate, self.ch)
                    o = (n - FRAME) * self.ch * 2 % len(tug); data = (tug + tug)[o:o + FRAME * self.ch * 2]
                data = booster.play(data, self.ch, g, boost)
                k += 1; n += FRAME
                e = t - (base + n * 1000 / rate) if base is not None else 1e9      # how late this piece is, compared to a steady clock
                if abs(e) > 200: base, low = t - n * 1000 / rate, None             # first piece, or a gap
                else:
                    low = e if low is None else min(low, e)
                    if k % 50 == 0: base += max(-3.0, min(3.0, low)); low = None   # follow the sound card's clock, slowly
                with self.cv:
                    self.blocks.append((k, n - FRAME, base + (n - FRAME) * 1000 / rate, data)); self.cv.notify_all()
                    if self.users: idle = None
                    elif idle is None: idle = t
                    elif t - idle > 3000: self.running = False; return
        except ImportError: self.err = "On the PC run: pip install pyaudiowpatch"
        except Exception as e: self.err = f"No audio device ({e})"
        finally:
            with self.cv:
                if self.gen == gen: self.running = False
                self.cv.notify_all()
            for x in (st, quiet):
                try: x and x.close()
                except Exception: pass
            if p: p.terminate()

HUB = Hub()

def _usb_piece(q, want):
    """The next piece for the PhoneDeck app's own player, `want` pieces behind. q: held pieces, newest last."""
    if len(q) - 1 < want: return bytes(len(q[-1]))
    while len(q) - 1 > want: q.popleft()
    return q.popleft()

def stream(h):
    sync = "sync=1" in h.path
    sent, joined, counted, tok = False, False, None, 0
    try:
        gen, last = HUB.join(); joined = True
        if not sync:
            S["tok"] += 1
            tok = S["tok"]            # a newer USB stream replaces this one
        h.connection.settimeout(15)
        h.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        sent = True
        h.wfile.write(struct.pack(">ii", HUB.rate, HUB.ch))   # header: sample rate, channels
        counted = "usb" if not sync else "web" if "from=usb" in h.path else "synced"
        with HUB.cv: setattr(HUB, counted, getattr(HUB, counted) + 1)
        q = collections.deque()
        while sync or S["tok"] == tok:
            new = HUB.after(gen, last)
            if new is None: break
            for k, n, t, data in new:
                last = k
                if sync: h.wfile.write(struct.pack(">ddI", n, t, len(data)) + data); continue
                q.append(data)
                on = HUB.synced > 0 or now() - HUB.left < 6000      # not at once: the wireless phone may only be changing pages
                h.wfile.write(_usb_piece(q, round(HUB.held() * HUB.rate / 1000 / FRAME) if on else 0))
    except (BrokenPipeError, ConnectionError, TimeoutError):
        pass
    except Exception as e:
        if not sent:
            h.send(json.dumps({"error": str(e)}), code=500)
    finally:
        if counted:
            with HUB.cv:
                setattr(HUB, counted, getattr(HUB, counted) - 1)
                if counted == "synced": HUB.left = now()
        if joined: HUB.leave()
        h.close_connection = True

def clock(h):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    try: HUB.hold = max(100.0, min(1500.0, float(q["hold"][0])))
    except (KeyError, ValueError): pass
    if "beat" in q: HUB.beat = now() + 5000 if q["beat"][0] == "1" else -1e9      # asked for again every 2 s while it should go on
    h.send(json.dumps({"t": now(), "hold": HUB.held(), "usb": HUB.usb + HUB.web, "web": HUB.web, "air": HUB.synced}))

def handle(h, method):
    r = urllib.parse.urlparse(h.path).path.rsplit("/", 1)[-1]
    if r == "stream":
        return stream(h)
    if r == "clock":
        return clock(h)
    h.send(json.dumps(status()))


# ---- level meter: tiny loudness reading used by the lyric visuals (runs only while the music page asks for it)
LV = {"v": 0.0, "at": 0.0, "ask": 0.0, "run": False}

def _meter():
    try:
        import pyaudiowpatch as pa
    except ImportError:
        LV["run"] = False; return
    p, st = pa.PyAudio(), None
    try:
        d = _device(p, pa)
        ch = int(d["maxInputChannels"])
        st = p.open(format=pa.paInt16, channels=ch, rate=int(d["defaultSampleRate"]), frames_per_buffer=1024,
                    input=True, input_device_index=d["index"])
        while time.time() - LV["ask"] < 10:
            a = array.array("h", st.read(1024, exception_on_overflow=False))[::max(ch, 1) * 2]
            LV["v"] = (sum(x * x for x in a) / max(len(a), 1)) ** 0.5 / 32768.0
            LV["at"] = time.time()
    except Exception:
        pass
    finally:
        try:
            if st: st.close()
        finally:
            p.terminate(); LV["run"] = False

def level():
    LV["ask"] = time.time()
    if not LV["run"]:
        LV["run"] = True
        threading.Thread(target=_meter, daemon=True).start()
    return {"v": round(LV["v"], 4) if time.time() - LV["at"] < 0.4 else 0.0}
