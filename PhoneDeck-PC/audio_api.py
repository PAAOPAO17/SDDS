"""Stream the PC's audio (WASAPI loopback) to the phone's speaker. pip install pyaudiowpatch"""
import array, json, struct, threading, time, urllib.parse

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

def stream(h):
    import pyaudiowpatch as pa
    S["tok"] += 1
    tok = S["tok"]            # a newer stream replaces this one
    p, st, sent = pa.PyAudio(), None, False
    try:
        d = _device(p, pa)
        ch, rate, frame = int(d["maxInputChannels"]), int(d["defaultSampleRate"]), 1024
        st = p.open(format=pa.paInt16, channels=ch, rate=rate, frames_per_buffer=frame,
                    input=True, input_device_index=d["index"])
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        sent = True
        h.wfile.write(struct.pack(">ii", rate, 1 if ch == 1 else 2))   # header: sample rate, channels
        while S["tok"] == tok:
            data = st.read(frame, exception_on_overflow=False)
            if ch > 2:   # 5.1 etc: keep front left/right
                data = b"".join(data[i:i + 4] for i in range(0, len(data), ch * 2))
            h.wfile.write(data)
    except (BrokenPipeError, ConnectionError):
        pass
    except Exception as e:
        if not sent:
            h.send(json.dumps({"error": str(e)}), code=500)
    finally:
        try:
            if st: st.close()
        finally:
            p.terminate()

def handle(h, method):
    r = urllib.parse.urlparse(h.path).path.rsplit("/", 1)[-1]
    if r == "stream":
        return stream(h)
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
