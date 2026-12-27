"""Stream the PC's audio (WASAPI loopback) to the phones' speakers. pip install pyaudiowpatch"""
import array, collections, json, socket, struct, threading, time, urllib.parse

S = {"tok": 0}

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

# ---- one capture for every phone, so two phones can be speakers together.
# The PhoneDeck app (USB) plays whatever arrives, as before. Master Control asks for "?sync=1": it gets the capture time with every
# piece and plays each one at a set moment. While it listens, the USB phone's sound is held back by HOLD ms, which gives the
# wireless phone time to receive the same piece.
FRAME = 1024
now = lambda: time.perf_counter() * 1000      # ms, the clock both phones are timed against

class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.blocks = collections.deque(maxlen=200)      # (number, first sample, capture time in ms, sound), about 4 s
        self.users, self.synced, self.usb, self.gen = 0, 0, 0, 0
        self.rate, self.ch, self.err, self.running = 0, 2, None, False
        self.hold, self.left = 250.0, -1e9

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
            k, n, base, low, idle = 0, 0, None, None, None
            while True:
                data = st.read(FRAME, exception_on_overflow=False); t = now()
                if ch > 2:   # 5.1 etc: keep front left/right
                    data = b"".join(data[i:i + 4] for i in range(0, len(data), ch * 2))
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

def _silent(data):
    a = array.array("h", data)
    return not a or (max(a) < 40 and min(a) > -40)

def _usb_blocks(q, want, st, reset):
    """What the USB phone gets for one piece of time. q: held pieces, newest last. Its own buffer slowly fills or empties because its
    clock differs a little from the PC's, so during a silence it is emptied and filled again to the usual 1/8 s."""
    if len(q) - 1 < want: return [bytes(len(q[-1]))]
    while len(q) - 1 > want: q.popleft()
    data = q.popleft()
    if st["skip"]:
        st["skip"] -= 1
        return [] if st["skip"] else [bytes(st["fill"])]
    if reset and time.time() - st["at"] > 180 and want >= 8 and _silent(data) and all(map(_silent, q)):
        st.update(skip=min(want, 14), at=time.time()); return []
    return [data]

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
        counted = "synced" if sync else "usb"
        with HUB.cv: setattr(HUB, counted, getattr(HUB, counted) + 1)
        q, st = collections.deque(), {"skip": 0, "at": time.time(), "fill": HUB.rate // 8 * HUB.ch * 2}
        while sync or S["tok"] == tok:
            new = HUB.after(gen, last)
            if new is None: break
            for k, n, t, data in new:
                last = k
                if sync: h.wfile.write(struct.pack(">ddI", n, t, len(data)) + data); continue
                q.append(data)
                on = HUB.synced > 0 or now() - HUB.left < 6000      # not at once: the wireless phone may only be changing pages
                for part in _usb_blocks(q, round(HUB.held() * HUB.rate / 1000 / FRAME) if on else 0, st, on):
                    h.wfile.write(part)
    except (BrokenPipeError, ConnectionError, TimeoutError):
        pass
    except Exception as e:
        if not sent:
            h.send(json.dumps({"error": str(e)}), code=500)
    finally:
        if counted:
            with HUB.cv:
                setattr(HUB, counted, getattr(HUB, counted) - 1)
                if sync: HUB.left = now()
        if joined: HUB.leave()
        h.close_connection = True

def clock(h):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    try: HUB.hold = max(100.0, min(1500.0, float(q["hold"][0])))
    except (KeyError, ValueError): pass
    held, usb = HUB.held(), HUB.usb
    h.send(json.dumps({"t": now(), "hold": held, "usb": usb}))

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
