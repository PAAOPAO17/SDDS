"""Real-time lyric sync by listening: for ~20 s of a new song the PC's own sound is recorded (WASAPI loopback), a small speech model
(faster-whisper "base") writes down the sung words, and they are matched to the lyric lines to find how far the timing is off.
The result is remembered per song and applied live. Runs once per song, in the background, at low priority, and waits while the PC is busy (games).
shortcut: needs clear vocals; heavily processed / non-English singing may not match, then the normal timing stays."""
import difflib, statistics, subprocess, sys, threading, time

ST = sys.__dict__.setdefault("_pd_listen", {"busy": False, "done": set(), "model": None, "pip": 0, "msg": "", "diag": {"state": "idle", "msg": "", "find": [], "facts": []}})
SECS, TRIES = 20, 5

def norm(t): return "".join(c if c.isalnum() or c == " " else " " for c in t.lower()).split()

def offsets(words, lines, p0):
    """words: [(start_s, word)] heard from p0 (song position at the start of the recording); lines: [(time_s, text)].
    -> list of (line time - real time it was sung): how late the lyrics are.
    A line is only searched for near where it is expected (+-10 s): a repeated hook can no longer match its other repetition."""
    out = []
    hw = [(t, x[0]) for t, w in words if (x := norm(w))]
    for lt, tx in lines:
        lw = norm(tx)
        if len(lw) < 3 or not (p0 - 12 <= lt <= p0 + SECS + 12): continue
        e, best, at = lt - p0, 0, None
        for n in (len(lw) - 1, len(lw), len(lw) + 1):
            for i in range(0, len(hw) - n + 1):
                if abs(hw[i][0] - e) > 10: continue
                r = difflib.SequenceMatcher(None, " ".join(lw), " ".join(w for _, w in hw[i:i + n])).ratio() - abs(hw[i][0] - e) * .004
                if r > best: best, at = r, hw[i][0]
        if best >= .66: out.append(lt - (p0 + at))
    return out

ZMIN, RATIO, TOL = 3.2, 1.2, 5
def onset_offset(audio, lines, p0, rng=6.0):
    """No speech model needed: the sung lines mostly start with a burst of voice after a short silence. The sound's 'onset strength' (how fast the
    200 Hz-4 kHz energy rises) is compared with the lyric line start times shifted by every offset in +-rng s; the offset where the line starts and the
    sound's onsets line up best wins. Returns (offset, confidence) or None when no offset stands out clearly (instrumental, noise, a game on top).
    offset = how much LATER the lyric time is than the real singing (same meaning as offsets())."""
    import numpy as np
    sr, hop = 16000, 160
    if len(audio) < sr * 8 or float(np.abs(audio).mean()) < 1e-4: return None
    fr = np.lib.stride_tricks.sliding_window_view(audio, 512)[::hop]
    mag = np.log1p(np.abs(np.fft.rfft(fr * np.hanning(512), axis=1)) * 20)
    up = lambda m: np.maximum(0, m[1:] - m[:-1]).sum(1)
    mid, hi = up(mag[:, 6:80]), up(mag[:, 128:224])                              # voice band (190 Hz-2.5 kHz) and the hiss band (4-7 kHz: hi-hats, snares)
    sm = lambda x: np.convolve(x, np.ones(5) / 5, "same")
    fx = np.maximum(0, mid - hi * (mid.mean() / (hi.mean() + 1e-9)) * .8)         # a drum hit is loud in both bands, a voice mostly in the first
    fx = np.maximum(0, fx - np.convolve(fx, np.ones(100) / 100, "same")); fx = sm(fx)
    ac = np.array([float(np.dot(fx[:-k], fx[k:])) for k in range(30, 160)])         # the beat: onsets that repeat every P frames are the drums, not a line start
    P = 30 + int(ac.argmax())
    nb = lambda k: np.maximum.reduce([np.roll(fx, k + j) for j in (-2, -1, 0, 1, 2)])
    fx = np.maximum(0, fx - .9 * np.minimum(nb(P), nb(-P)))
    fx = np.convolve(fx, np.ones(TOL) / TOL, "same"); fx = fx / (fx.std() + 1e-9)       # TOL: each onset is spread a little (50 ms)
    ev = [(lt, 1.0 if lt - (lines[i - 1][0] if i else -99) >= 1.5 else .35) for i, (lt, tx) in enumerate(lines) if len(norm(tx)) >= 1]
    T = len(fx); ds = np.arange(-rng, rng + 1e-6, .02); sc = np.zeros(len(ds))
    ix = lambda lt, d: int(round((lt - d - p0) * 100))
    inside = [(lt, w) for lt, w in ev if any(3 <= ix(lt, d) < T - 3 for d in (-rng, 0, rng))]
    if sum(1 for lt, w in inside if w >= 1) < 2 or len(inside) < 4: return None
    for j, d in enumerate(ds):
        for lt, w in inside:
            i = ix(lt, d)
            if 3 <= i < T - 3: sc[j] += w * fx[i - 2:i + 3].max()
    b = int(sc.argmax()); far = np.abs(ds - ds[b]) > .4
    sec, z = float(sc[far].max()), (sc[b] - sc.mean()) / (sc.std() + 1e-9)
    if sc[b] <= 0 or z < ZMIN or sc[b] < sec * RATIO: return None
    return round(float(ds[b]), 2), round(float(z), 1)

def decide(offs):
    """Median of the matches if they agree with each other (repeated choruses can match the wrong line)."""
    if len(offs) < 2: return None
    m = statistics.median(offs); ok = [o for o in offs if abs(o - m) < 1.0]
    return round(statistics.median(ok), 2) if len(ok) >= 2 and abs(m) <= 12 else None

def _model():
    """True when faster-whisper is installed (the model itself loads in the worker process, never inside PhoneDeck)."""
    import importlib.util
    if importlib.util.find_spec("faster_whisper"): ST["model"] = True; return True
    if not ST["pip"]:      # first time: install it quietly in the background; the next song uses it
        ST["pip"] = 1; exe = sys.executable.replace("pythonw.exe", "python.exe")
        subprocess.Popen([exe, "-m", "pip", "install", "faster-whisper"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return False

def _record(secs):
    """What the PC plays for `secs`, 16 kHz mono. It begins when this is called: opening the device takes a moment, and that moment is filled in
    with silence, or every reading would come out too early by it."""
    import numpy as np, pyaudiowpatch as pa, audio_api
    t0 = time.perf_counter(); p = pa.PyAudio(); buf, first = [], []
    def got(data, n, *a):
        if not first: first.append(time.perf_counter() - n / sr - t0)
        buf.append(data); return None, pa.paContinue
    try:
        d = audio_api._device(p, pa); ch, sr = int(d["maxInputChannels"]), int(d["defaultSampleRate"])
        s = p.open(format=pa.paInt16, channels=ch, rate=sr, input=True, input_device_index=d["index"], frames_per_buffer=2048, stream_callback=got)
        time.sleep(secs); s.stop_stream(); s.close()
    finally: p.terminate()
    if not buf: return np.zeros(0, dtype=np.float32)
    x = np.frombuffer(b"".join(buf), dtype=np.int16).astype(np.float32).reshape(-1, ch).mean(axis=1) / 32768
    x = np.interp(np.arange(0, len(x) / sr, 1 / 16000), np.arange(len(x)) / sr, x)
    return np.concatenate([np.zeros(int(max(0.0, first[0]) * 16000)), x]).astype(np.float32)

def _words(audio):
    """Speech -> words runs in its own process at the lowest priority on ONE core: PhoneDeck itself (lyrics, buttons) never waits for it."""
    import json, os, tempfile, numpy as np
    d = tempfile.mkdtemp(); f = os.path.join(d, "a.npy"); np.save(f, audio)
    exe = sys.executable.replace("pythonw.exe", "python.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | (0x40 if os.name == "nt" else 0)        # 0x40 = IDLE priority
    try:
        subprocess.run([exe, os.path.abspath(__file__), "--worker", f], creationflags=flags, timeout=900, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return [tuple(w) for w in json.load(open(f + ".json", encoding="utf-8"))]
    finally:
        for x in (f, f + ".json"):
            try: os.unlink(x)
            except OSError: pass
        try: os.rmdir(d)
        except OSError: pass

def _worker(f):
    import json, numpy as np
    from faster_whisper import WhisperModel
    m = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=1)
    segs, _ = m.transcribe(np.load(f), word_timestamps=True, vad_filter=False, beam_size=1, condition_on_previous_text=False)
    json.dump([(w.start, w.word) for s in segs for w in (s.words or [])], open(f + ".json", "w", encoding="utf-8"))

def _calm(limit=85):
    import psutil; return psutil.cpu_percent(1) < limit

def start(key, get_lines, get_pos, apply):
    """Line the words of this song up by listening to it. One worker; a new song takes over from the last one instead of being skipped."""
    ST["next"] = None if key in ST["done"] else (key, get_lines, get_pos, apply)
    if ST["busy"] or not ST["next"]: return
    ST["busy"] = True
    def work():
        try:
            while ST.get("next"):
                job, ST["next"] = ST["next"], None
                try:
                    if _follow(*job): ST["done"].add(job[0])
                except Exception as e: ST["msg"] = f"listen sync: {e}"
        finally: ST["busy"] = False
    threading.Thread(target=work, daemon=True).start()

def _follow(key, get_lines, get_pos, apply):
    """True when this song needs no more listening, False when another song took its place."""
    nxt, tries, found = 4, 0, 0
    while tries < 16 and found < 8:
        while True:
            k, pos, pl = get_pos()
            if k != key or ST.get("next"): return False
            if pl and get_lines() and pos >= nxt and _calm(): break
            if pos < nxt - 60: nxt = 4            # the song started again
            time.sleep(1.5)
        lines = get_lines(); k, p0, _ = get_pos(); ST["msg"] = f"listening from {p0:.0f}s"; audio = _record(SECS)
        k, p1, pl = get_pos()
        if k != key: return False
        tries += 1
        if not pl or abs(p1 - p0 - SECS) > 1.5: nxt = p1; continue       # paused or moved while listening: this one says nothing
        off, sure = None, 0
        try: r = onset_offset(audio, lines, p0)
        except Exception: r = None
        if r: off, sure = r; ST["msg"] = f"heard the line starts at {p0:.0f}s (confidence {sure})"
        elif _model():
            ST["msg"] = "reading the words (background, lowest priority)"
            ws = _words(audio); offs = offsets(ws, lines, p0); off = decide(offs)
            ST["msg"] = f"heard {len(ws)} words, {len(offs)} line matches" + ("" if off is not None else ": no clear match here")
        else: ST["msg"] = "no clear match here"
        if off is not None: found += 1; apply([(round(p0 + SECS / 2, 1), off, sure)])
        nxt = p0 + 25
    return True

def selftest():
    try: import numpy, pyaudiowpatch, psutil
    except ImportError as e: return ("warn", f"{e.name} missing: it installs itself while a song plays (needs internet)")
    return ("ok", "ready (it listens to the line starts; the speech model is only a backup)")


def _mm(t): return f"{int(t // 60)}:{int(t % 60):02d}"

def diagnose(info, get_lines, get_pos, apply=None, get_all=None, set_pick=None):
    """Lyric doctor: listen to the song for SECS seconds and say what is wrong with its lyrics (shown on the phone page, computed here on the PC)."""
    d = ST["diag"]
    if d["state"] == "listening" or ST["busy"]: return
    d.update(state="listening", msg="starting", find=[], facts=[])
    def work():
        find, facts = [], []
        def say(level, t): find.append([level, t])
        try:
            lines = get_lines(); k0, p0, pl = get_pos()
            if not lines: say("bad", "There are no synced (timed) lyrics for this song, so there is nothing to line up. Try another version or a different lyrics source.")
            elif not pl: say("bad", "No music is playing (or the Music page is not open on the phone). Play the song, keep the Music page open and check again.")
            else:
                for _ in range(60):
                    d["msg"] = "getting the speech model ready (first time: install + download)"
                    if _model(): break
                    time.sleep(5)
                else: say("bad", "The speech model is not installed yet. Keep PhoneDeck running with internet for a few minutes, then check again."); return
                k0, p0, _ = get_pos(); d["msg"] = f"listening for {SECS} s from {_mm(p0)}"
                audio = _record(SECS); d["msg"] = "reading the words (background, lowest priority)"; ws = _words(audio)
                offs = offsets(ws, lines, p0); off = decide(offs); win = [l for l in lines if p0 - 12 <= l[0] <= p0 + SECS + 12]
                if get_all and set_pick and len(ws) >= 5:       # the other lyric versions are tried on the same recording; the best match wins
                    allv = get_all(); cur = info.get("ver", 1) - 1; res = [(i, offsets(ws, ln, p0)) for i, ln in enumerate(allv)]
                    best = max(res, key=lambda r: (len(r[1]), -abs(decide(r[1]) or 0)))
                    facts.append("Versions tried: " + ", ".join(f"v{i + 1}: {len(o)} lines matched" for i, o in res))
                    if best[0] != cur and len(best[1]) >= len(offs) + 2:
                        set_pick(best[0]); lines = allv[best[0]]; offs = best[1]; off = decide(offs); info["ver"] = best[0] + 1
                        say("ok", f"Switched to lyrics version {best[0] + 1}: it matches the singing better ({len(offs)} lines matched, the old one {len(res[cur][1])}).")
                said = " ".join(w.strip() for _, w in ws[:14])
                facts += [f"Song: {info.get('title', '')} - {info.get('artist', '')}  ({_mm(info.get('dur', 0))})",
                          f"Lyrics version {info.get('ver', 1)} of {info.get('vers', 1)}, {len(lines)} timed lines",
                          f"Listened {_mm(p0)}-{_mm(p0 + SECS)}: heard {len(ws)} words" + (f", starting “{said}”" if said else ""),
                          f"Lyric lines in that window: {len(win)}, matched to the singing: {len(offs)}"]
                if info.get("diff", 0) > 2: say("warn", f"These lyrics were made for a version of the song {info['diff']:.0f} s different in length, so the timing can be off. Try another version.")
                first = lines[0]
                if len(ws) < 5: say("warn", "Hardly any singing heard in this part (intro, beat or quiet). Check again while the vocals are playing.")
                elif not offs: say("bad", "Singing was heard but it does not match any lyric line: the lyrics may be for another song, language or arrangement.")
                elif off is None: say("warn", "Some lines matched but disagree with each other, so the timing is unclear (repeated chorus?). Check again at another part of the song.")
                elif abs(off) < .5: say("ok", f"Timing is right: the lyrics are within {abs(off):.1f} s of the singing.")
                else:
                    say("bad", f"The lyrics are {abs(off):.1f} s {'late (shown after it is sung)' if off > 0 else 'early (shown before it is sung)'}.")
                    if apply: apply([(round(p0 + SECS / 2, 1), off)]); say("ok", "Corrected for this part of the song (check again later in the song to cover the rest).")
                if p0 < 25 and ws and lines[0][0] < p0 + ws[0][0] - 3 and len(norm(first[1])) > 6:
                    say("warn", f"The first lyric line is timed {_mm(first[0])} but singing is first heard at about {_mm(p0 + ws[0][0])}: the opening shows too early.")
        except Exception as e: say("bad", f"The check failed: {e}")
        finally: d.update(state="done", msg="", find=find, facts=facts)
    threading.Thread(target=work, daemon=True).start()

if __name__ == "__main__" and "--worker" in sys.argv: _worker(sys.argv[sys.argv.index("--worker") + 1])
