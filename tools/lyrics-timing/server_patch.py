"""Lyrics timing fix. python server_patch.py <PhoneDeck-PC folder>: changes listen_sync.py and music_api.py.
On the PC, the places that delete <key>.curve.json or change the lyrics version also delete <key>.heard.json, and diagnose() in listen_sync.py
uses line_offsets(): apply takes [line time, offset, words]. Stops without writing if anything is unexpected."""
import ast, pathlib, sys

LISTEN = {
"_record": '''def _record(secs):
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
''',
"start": '''def start(key, get_lines, get_pos, apply, heard=lambda: set()):
    """Line the words of this song up by listening to it. One worker; a new song takes over from the last one instead of being skipped."""
    ST["next"] = None if key in ST["done"] else (key, get_lines, get_pos, apply, heard)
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

def _follow(key, get_lines, get_pos, apply, heard):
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
        tries += 1; ws = _words(audio); got = line_offsets(ws, lines, p0)
        ST["msg"] = f"heard {len(ws)} words and the beginning of {len(got)} lines at {p0:.0f}s"
        apply(got)
    return True
''',
}

MUSIC = {
"_curve": '''def _heard(key):
    """{line time: [offsets]}: how far each line's time is from the moment it is really sung. Readings of the first versions (a list) don't count."""
    try: d = json.loads((LY / f"{key}.heard.json").read_text(encoding="utf-8")); return {float(k): v for k, v in d["lines"].items()} if isinstance(d, dict) else {}
    except Exception: return {}

def _mid(x): x = sorted(x); n = len(x); return (x[n // 2] + x[(n - 1) // 2]) / 2

def _fit(heard):
    """Offsets per line -> the song's own offset, as a curve [[time, offset], ..]. Lines that don't agree with the rest were misheard. When the
    lyrics belong to another cut of the song, a later part can have another offset."""
    obs = sorted((t, _mid(v)) for t, v in heard.items() if v)
    def one(o):
        if len(o) < 2: return None
        c = max((x for _, x in o), key=lambda c: (sum(abs(x - c) < .4 for _, x in o), -abs(c))); g = [x for _, x in o if abs(x - c) < .4]
        if len(o) == 2: return (_mid(g), len(g)) if len(g) == 2 and abs(g[0] - g[1]) <= .25 and abs(g[0]) < 3 else None
        return (_mid(g), len(g)) if len(g) >= max(3 if len(o) > 3 else 2, len(o) * .5) else None
    whole = one(obs); best = None
    for i in range(4, len(obs) - 3):
        a, b = one(obs[:i]), one(obs[i:])
        if a and b and a[1] >= 4 and b[1] >= 4 and abs(a[0] - b[0]) > .45 and (not best or a[1] + b[1] > best[0]): best = (a[1] + b[1], obs[i - 1][0], a[0], obs[i][0], b[0])
    if best and best[0] >= .75 * len(obs) and best[0] >= (whole[1] if whole else 0) + 4: return [[best[1], round(best[2], 2)], [best[3], round(best[4], 2)]]
    return [[0, round(whole[0], 2)]] if whole else []

def _curve(key): return _fit(_heard(key))

def _exact(key, lines):
    """The lines, each moved to where it was heard. Lyrics from the internet are often a few tenths off from line to line."""
    h, c = _heard(key), _curve(key)
    if not c or not lines: return lines
    out = [list(l) for l in lines]
    for l in out:
        v = h.get(float(l[0]))
        if not v: continue
        d = _mid(v) - (c[0] if l[0] <= c[0][0] else c[-1])[1]
        if .06 < abs(d) <= .9: l[0] = max(0.0, round(l[0] - d * (.75 if len(v) == 1 else .9), 2))
    for i in range(1, len(out)):
        if out[i][0] < out[i - 1][0] + .1: return lines if out[i][0] < out[i - 1][0] - .5 else _apart(out)
    return out

def _apart(out):
    for i in range(1, len(out)): out[i][0] = max(out[i][0], round(out[i - 1][0] + .1, 2))
    return out

def lyrics(pick=None):
    d = _lyrics(pick)
    if d.get("synced"): d["synced"] = _exact(d.get("key") or S.get("key"), d["synced"])
    return d
''',
"_add_points": '''def _add_points(key, got):
    h = _heard(key)
    for t, off, n in got: h[float(t)] = (h.get(float(t), []) + [off])[-5:]
    (LY / f"{key}.heard.json").write_text(json.dumps({"v": 2, "lines": {str(t): v for t, v in sorted(h.items())}}), encoding="utf-8")
    cur, was = _fit(h), (S.get("curve") or (None, []))[1]
    if S.get("key") == key and not (len(cur) == len(was) and all(abs(a[1] - b[1]) < .04 for a, b in zip(cur, was))): S["curve"] = (key, cur)
    if cur: _learn(S.get("app", ""), key, cur[0][1])
''',
"_learn": '''def _learn(app, key, val):
    """What this player usually needs, for the first seconds of a new song: the middle of the last songs, one value per song."""
    if not app or abs(val) > 1.5: return
    f = LY / "usual2.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except Exception: d = {}
    l = [x for x in d.get(app, []) if x[0] != key][-20:] + [[key, val]]; d[app] = l; f.write_text(json.dumps(d), encoding="utf-8")
    v = [x[1] for x in l]
    if len(v) >= 3: sync_api.update({"appOff": {app: round(_mid(v), 2)}})
''',
"_listen": '''def _listen(key):
    S["curve"] = (key, _curve(key))
    if not sync_api.read().get("listenSync", True): return
    if not (LY / "usual2.json").exists():          # the first versions heard every word too early: begin again
        try: (LY / "usual2.json").write_text("{}", encoding="utf-8"); sync_api.update({"appOff": {a: 0 for a in sync_api.read().get("appOff") or {}}})
        except Exception: pass
    try: import listen_sync; listen_sync.start(key, lambda: _lines(key), _pos, lambda got: _add_points(key, got), lambda: set(_heard(key)))
    except Exception: pass
''',
"_dev": '''def _bluetooth(name):
    """Is this output a Bluetooth one? Windows notes for every output what it hangs on. None: not found."""
    try:
        import re, winreg as w
        plain = lambda n: re.sub(r"\\(\\d+- ", "(", n)      # Windows numbers a device it has seen on several ports
        root = w.OpenKey(w.HKEY_LOCAL_MACHINE, r"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\MMDevices\\Audio\\Render", 0, w.KEY_READ | w.KEY_WOW64_64KEY)
        for i in range(w.QueryInfoKey(root)[0]):
            try:
                with w.OpenKey(root, w.EnumKey(root, i), 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                    if w.QueryValueEx(k, "DeviceState")[0] & 0xF != 1: continue      # not connected now
                with w.OpenKey(root, w.EnumKey(root, i) + r"\\Properties", 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                    card = w.QueryValueEx(k, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")[0]; kind = w.QueryValueEx(k, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")[0]
                    if plain(name) == plain(f"{kind} ({card})"): return str(w.QueryValueEx(k, "{a45c254e-df1c-4efd-8020-67d146a850e0},24")[0]).upper().startswith("BTH")
            except OSError: pass
    except Exception: pass
    return None

def _dev():
    def look():
        try:
            import pyaudiowpatch as pa
            p = pa.PyAudio()
            try: n = p.get_device_info_by_index(p.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"])["name"]
            finally: p.terminate()
            if n != DEV["n"] or "bt" not in DEV: DEV["bt"] = _bluetooth(n)
            DEV["n"] = n
        except Exception: pass
        DEV["t"], DEV["busy"] = time.time(), False
    if time.time() - DEV["t"] > 4 and not DEV["busy"]:
        DEV["busy"] = True; threading.Thread(target=look, daemon=True).start()
    return DEV["n"]
''',
}

OWN = {"_heard", "_fit", "_curve", "_mid", "_exact", "_apart", "_follow", "line_offsets"}      # also ours in a file that was changed before

def patch(path, new, texts=(), keep=()):
    raw = path.read_bytes(); s = raw.decode("utf-8"); crlf = "\r\n" in s; s = s.replace("\r\n", "\n")
    funcs = lambda x: {n.name: n for n in ast.parse(x).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if path.name == "music_api.py" and "_lyrics" not in funcs(s): 
        if s.count("\ndef lyrics(pick=None):") != 1: raise SystemExit("music_api.py: another lyrics()")
        s = s.replace("\ndef lyrics(pick=None):", "\ndef _lyrics(pick=None):")
    if (i := s.find("\n# The speech model puts the start")) >= 0: s = s[:i] + s[s.index("\n", s.index("\nGAP, EARLY =", i) + 1):]      # ours from before
    lines, at = s.split("\n"), funcs(s)
    new = {k: v for k, v in new.items() if k not in keep}
    miss = [k for k in new if k not in at]
    if miss: raise SystemExit(f"{path.name}: not found: {miss}")
    made = {f for v in new.values() for f in funcs(v)} - set(new)
    clash = (made & set(at)) - OWN - {"lyrics"}
    if clash: raise SystemExit(f"{path.name}: names already used: {clash}")
    for k in sorted(set(new) | (made & set(at)), key=lambda k: -at[k].lineno):
        n = at[k]; first = min([n.lineno] + [d.lineno for d in n.decorator_list]) - 1
        lines[first:n.end_lineno] = new[k].rstrip("\n").split("\n") if k in new else []
    s = "\n".join(lines)
    for a, b in texts:
        if b in s: continue
        if s.count(a) != 1: raise SystemExit(f"{path.name}: {s.count(a)} times: {a}")
        s = s.replace(a, b)
    compile(s, str(path), "exec")
    return path, (s.replace("\n", "\r\n") if crlf else s).encode("utf-8")

if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1]); has = "def _bluetooth(" in (root / "music_api.py").read_text(encoding="utf-8")
    out = [patch(root / "listen_sync.py", LISTEN), patch(root / "music_api.py", MUSIC, [('d["dev"] = _dev()', 'd["dev"] = _dev(); d["bt"] = DEV.get("bt")')], ["_dev"] if has else [])]
    for p, b in out: p.write_bytes(b); print("changed", p.name)
