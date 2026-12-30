"""Beat: listens to what the PC plays (same loopback as the level meter), finds the drum hits and the tempo. Runs only while the music page asks. Nothing is recorded or saved.
GET /api/x/beat -> {v: loudness 0..1, on: [seconds since each recent hit], per: seconds per beat (0 = not sure), ph: seconds since the last beat of that tempo, c: how sure 0..1}"""
import array, json, threading, time

def tempo(flux, dt):
    """flux: how much louder each block got. Finds the beat length whose hits repeat best, and where the beats fall."""
    n = len(flux); m = sum(flux) / n; f = [x - m for x in flux]; e = sum(x * x for x in f)
    if e <= 1e-9: return 0, 0, 0
    lo, hi = int(.30 / dt), min(int(1.02 / dt) + 1, n // 3)
    ac = {k: sum(a * b for a, b in zip(f, f[k:])) / e for k in range(lo - 1, 2 * hi + 3)}
    best, bk = 0, 0
    for k in range(lo, hi + 1):
        s = max(ac[k - 1], ac[k], ac[k + 1]) + .5 * max(ac.get(2 * k + j, 0) for j in (-1, 0, 1)); s *= 1 - .22 * abs((k * dt) / .55 - 1)      # around 110 beats a minute is what people tap to
        if s > best and ac[k] >= max(ac[k - 1], ac[k + 1]): best, bk = s, k
    if not bk: return 0, 0, 0
    # sharpen the length on far repeats, then try every start for the one the hits agree with
    per, top = bk, -1
    for i in range(-10, 11):
        q = bk + i / 10; r = 0; c = 0
        for t in range(1, 9):
            x = q * t; a = int(x)
            if a + 1 < n * .7: r += sum(p * s for p, s in zip(f, f[a:])) * (1 - x + a) + sum(p * s for p, s in zip(f, f[a + 1:])) * (x - a); c += 1
        r = r / max(c, 1)
        if r > top: top, per = r, q
    pt, ph = -1e9, 0
    for j in range(int(per * 2)):
        b = n - 1 - j / 2; s = 0; w = 1.0
        while b > 0: a = int(b); s += w * max(flux[a], flux[a + 1] * .9 if a + 1 < n else 0, flux[a - 1] * .7); b -= per; w *= .93
        if s > pt: pt, ph = s, j / 2
    return per * dt, ph * dt, max(0, min(1, best / 1.1))

def _run(S):
    p = st = None
    try:
        import audio_api, pyaudiowpatch as pa
        p = pa.PyAudio(); d = audio_api._device(p, pa); ch, rate = max(1, int(d["maxInputChannels"])), int(d["defaultSampleRate"]); N = 1024; dt = N / rate
        st = p.open(format=pa.paInt16, channels=ch, rate=rate, frames_per_buffer=N, input=True, input_device_index=d["index"])
        lo = 0.0; pl = pv = 0.0; flux = []; avg = 0.0; last = 0; k = 0; step = 8; al = min(1, 6.2832 * 130 * step / rate); L = int(9 / dt)
        while time.time() - S["ask"] < 8:
            a = array.array("h", st.read(N, exception_on_overflow=False)); now = time.time(); mono = a[::ch * step]
            e = b = 0.0
            for x in mono: lo += (x - lo) * al; b += lo * lo; e += x * x
            n = max(1, len(mono)); v = (e / n) ** .5 / 32768; l = (b / n) ** .5 / 32768
            fx = max(0.0, l - pl) * 1.6 + max(0.0, v - pv) * .7; pl, pv = l, v; flux.append(fx); del flux[:-L]
            S["v"], S["at"], k = v, now, k + 1
            if fx > .03 and fx > avg * 3 and now - last > .16: last = now; S["on"].append(now); del S["on"][:-12]
            avg = avg * .97 + fx * .03
            if k % 47 == 0 and len(flux) > 4 / dt:
                per, ph, c = tempo(flux, dt); S["per"], S["beat"], S["c"] = per, time.time() - ph - (time.time() - now), c
    except Exception as e: S["err"] = repr(e)[:200]
    finally:
        try:
            if st: st.close()
            if p: p.terminate()
        finally: S["run"] = False

def handle(h, method):
    s = h.server; S = getattr(s, "_pd_beat", None)
    if S is None: S = s._pd_beat = {"ask": 0, "run": False, "v": 0, "at": 0, "on": [], "per": 0, "beat": 0, "c": 0}
    now = time.time(); S["ask"] = now
    if not S["run"] and now - S.get("t0", 0) > 2: S.update(run=True, t0=now, on=[], per=0, c=0); threading.Thread(target=_run, args=(S,), daemon=True).start()
    ok = now - S["at"] < .5
    h.send(json.dumps({"v": round(S["v"], 4) if ok else 0, "on": [round(now - t, 3) for t in S["on"] if now - t < 1.5], "per": round(S["per"], 4) if ok else 0,
                       "ph": round((now - S["beat"]) % S["per"], 3) if S["per"] else 0, "c": round(S["c"], 2), "err": S.get("err")}))
