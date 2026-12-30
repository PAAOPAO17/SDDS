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

def _words(audio, lines=None, p0=0, usual=None):
    """Speech -> words runs in its own process at the lowest priority on ONE core: PhoneDeck itself (lyrics, buttons) never waits for it."""
    import json, os, tempfile, numpy as np
    d = tempfile.mkdtemp(); f = os.path.join(d, "a.npy"); np.save(f, audio)
    if lines: json.dump({"lines": lines, "p0": p0, "usual": usual}, open(f + ".in", "w", encoding="utf-8"))
    exe = sys.executable.replace("pythonw.exe", "python.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | (0x40 if os.name == "nt" else 0)        # 0x40 = IDLE priority
    try:
        subprocess.run([exe, os.path.abspath(__file__), "--worker", f], creationflags=flags, timeout=900, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        r = json.load(open(f + ".json", encoding="utf-8")); ws = [tuple(w) for w in r["words"]]
        return (ws, [tuple(x) for x in r["got"]]) if lines else ws
    finally:
        for x in (f, f + ".json", f + ".in"):
            try: os.unlink(x)
            except OSError: pass
        try: os.rmdir(d)
        except OSError: pass

def _worker(f):
    import json, os, numpy as np
    from faster_whisper import WhisperModel
    m = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=1)
    ws, got = [], []
    a = np.load(f); segs, info = m.transcribe(a, word_timestamps=True, vad_filter=False, beam_size=1, condition_on_previous_text=False)
    ws = [(float(w.start), w.word) for s in segs for w in (s.words or [])]
    if os.path.exists(f + ".in"):
        j = json.load(open(f + ".in", encoding="utf-8")); lines, p0 = [tuple(x) for x in j["lines"]], j["p0"]; free = line_offsets(ws, lines, p0)
        try: got = both(free, known_words(m, a, info.language, lines, p0, decide_near(free, j["usual"])))
        except Exception: got = free      # another version of the speech model: as before
    json.dump({"words": ws, "got": got}, open(f + ".json", "w", encoding="utf-8"))

def decide_near(free, usual):
    """How far the lyrics are off around here: what most lines just heard say, else what the song needed so far."""
    if len(free) >= 3:
        c = max((x[1] for x in free), key=lambda c: (sum(abs(x[1] - c) < .4 for x in free), -abs(c))); g = [x[1] for x in free if abs(x[1] - c) < .4]
        if len(g) >= 3: return statistics.median(g)
    return usual

def known_words(m, audio, lang, lines, p0, off):
    """The words are known, so the model only has to say when each of them is sung. This finds the beginning of nearly every line, also of those it would
    have written down wrong. Same result as line_offsets(), third value: how sure the model is of the words (0 to 1). off: what the lyrics are off by (None: not known)."""
    if off is None: return []
    from faster_whisper.tokenizer import Tokenizer
    import numpy as np
    dur = len(audio) / 16000; here = [(t, x) for t, x in lines if p0 + .2 < t - off < p0 + dur - 1.2 and norm(x)]
    if not here: return []
    mel = m.feature_extractor(audio); mel = mel[:, :3000] if mel.shape[1] >= 3000 else np.pad(mel, ((0, 0), (0, 3000 - mel.shape[1])))
    tk = Tokenizer(m.hf_tokenizer, True, task="transcribe", language=lang); toks = tk.encode(" " + " ".join(" ".join(x.split()) for _, x in here))[:220]
    al = [(float(w["start"]), w["word"], float(w["probability"])) for w in m.find_alignment(tk, [toks], m.encode(mel), int(dur * 100))[0]]; out, i = [], 0
    for t, x in here:
        ws = x.split(); s = al[i:i + len(ws)]; nx = al[i + 1][0] if i + 1 < len(al) else None; i += len(ws)
        if len(s) < len(ws) or norm(s[0][1]) != norm(ws[0]) or norm(s[-1][1]) != norm(ws[-1]): break      # the model cut the words up differently: the rest cannot be told apart
        if nx is None or len(ws) == 1 and nx - s[0][0] > 1.2: continue
        at = max(s[0][0], nx - .1 - .02 * len(ws[0]))      # the model lets a word begin right after the one before; a first word is about this long (measured on 40 songs)
        if at < dur - .3: out.append([t, round(t - (p0 + at), 2), sum(w[2] for w in s) / len(s)])
    return out

def both(free, known):
    """Two ways of hearing the same line. The known words are right more often, so their time is used; where the other way agrees it counts twice. Known
    words the model hardly recognised count for nothing. (40 songs with known times: lines more than 0.3 s off went from 15 to 6 in 100.)"""
    a, out = {x[0]: x for x in free}, []
    if not known: return free
    for y in known:
        x = a.get(y[0])
        if x and abs(x[1] - y[1]) < .25: out += [[y[0], y[1], 2]] * 2
        elif y[2] > .2: out.append([y[0], y[1], 1])
    return out

def _calm(limit=85):
    import psutil; return psutil.cpu_percent(1) < limit

def start(key, get_lines, get_pos, apply, heard=lambda: set(), usual=lambda: None):
    """Line the words of this song up by listening to it. One worker; a new song takes over from the last one instead of being skipped."""
    ST["next"] = None if key in ST["done"] else (key, get_lines, get_pos, apply, heard, usual)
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

# The speech model puts the start of a word right after the word before it, so the first word of a line is heard too early, and more so the longer
# it takes until the next word. Measured on 79 songs with known times (median, by seconds until the next heard word):
GAP, EARLY = (0, .1, .2, .32, .5, .8, 1.2), (0, .01, .07, .2, .35, .58, .8)

def line_offsets(words, lines, p0):
    """[line time, how much its time is after the moment it is really sung, words matched] for every line whose beginning was heard."""
    hw = [(t, x[0]) for t, w in words if (x := norm(w))]; a, ix = [], []
    for lt, tx in lines:
        if p0 - 15 < lt < p0 + SECS + 15:
            for k, w in enumerate(norm(tx)): a.append(w); ix.append((lt, k))
    m = {b.a + j: b.b + j for b in difflib.SequenceMatcher(None, a, [w for _, w in hw], autojunk=False).get_matching_blocks() for j in range(b.size)}
    out = []
    for i, (lt, k) in enumerate(ix):
        if k or i not in m or m[i] + 1 >= len(hw): continue
        size = sum(1 for q in range(i, len(ix)) if ix[q][0] == lt); n = 0
        while n < min(size, 6) and m.get(i + n) == m[i] + n: n += 1
        t, gap = hw[m[i]][0], hw[m[i] + 1][0] - hw[m[i]][0]
        if n < min(2, size) or gap > 1.2: continue
        g = next(j for j in range(1, len(GAP)) if gap <= GAP[j]); early = EARLY[g - 1] + (EARLY[g] - EARLY[g - 1]) * (gap - GAP[g - 1]) / (GAP[g] - GAP[g - 1])
        out.append([lt, round(lt - (p0 + t + early), 2), n])
    return out

def _follow(key, get_lines, get_pos, apply, heard, usual=lambda: None):
    """True when this song needs no more listening, False when another song took its place."""
    if not _model(): return True
    nxt, tries, last = 0, 0, 0
    while tries < 14:
        while True:
            k, pos, pl = get_pos()
            if k != key or ST.get("next"): return False
            lines, known = get_lines(), heard()
            if lines and pl:
                if pos < last - 30: nxt = 0           # the song started again
                last = pos; left = [t for t, x in lines if t not in known and norm(x) and t > max(pos, nxt) + 1]      # lines not heard yet, still to come
                if not left:
                    if len(known) >= .7 * len(lines): return True
                elif pos >= max(2, left[0] - 3): break
            time.sleep(1)
        while not _calm():
            time.sleep(1.5)
            if get_pos()[0] != key: return False
        k, p0, _ = get_pos()
        if k != key: return False
        ST["msg"] = f"listening from {p0:.0f}s"; audio = _record(SECS); k, p1, pl = get_pos()
        if k != key: return False
        nxt = max(p1 - 1, p0)
        if not pl or abs(p1 - p0 - SECS) > 1: continue        # paused or moved while listening: this one says nothing
        tries += 1; ws, got = _words(audio, lines, p0, usual())
        ST["msg"] = f"heard {len(ws)} words and the beginning of {len({g[0] for g in got})} lines at {p0:.0f}s"
        apply(got)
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
                    if apply and (got := line_offsets(ws, lines, p0)): apply(got); say("ok", "Corrected for this part of the song (check again later in the song to cover the rest).")
                if p0 < 25 and ws and lines[0][0] < p0 + ws[0][0] - 3 and len(norm(first[1])) > 6:
                    say("warn", f"The first lyric line is timed {_mm(first[0])} but singing is first heard at about {_mm(p0 + ws[0][0])}: the opening shows too early.")
        except Exception as e: say("bad", f"The check failed: {e}")
        finally: d.update(state="done", msg="", find=find, facts=facts)
    threading.Thread(target=work, daemon=True).start()

if __name__ == "__main__" and "--worker" in sys.argv: _worker(sys.argv[sys.argv.index("--worker") + 1])
