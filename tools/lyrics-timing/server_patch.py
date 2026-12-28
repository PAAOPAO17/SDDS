"""Lyrics timing fix. python server_patch.py <PhoneDeck-PC folder>: changes listen_sync.py and music_api.py.
On the PC, the places that delete <key>.curve.json also delete <key>.heard.json. Stops without writing if anything is unexpected."""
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
"start": '''def start(key, get_lines, get_pos, apply):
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
''',
}

MUSIC = {
"_curve": '''def _heard(key):
    try: return json.loads((LY / f"{key}.heard.json").read_text(encoding="utf-8"))
    except Exception: return []

def _fit(obs, usual=0.0):
    """Readings [time, offset, confidence] -> the timing curve. One reading can be wrong by seconds, so a reading only counts when another agrees
    with it, or when it is very clear and close to what this player usually needs. A later part of the song may have its own offset."""
    obs = sorted(obs); near = lambda a, b: abs(a[1] - b[1]) <= .3
    ok = [a for a in obs if any(b is not a and near(a, b) for b in obs)] or [a for a in obs if a[2] >= 4.5 and abs(a[1] - usual) <= .6][:1]
    if not ok: return []
    parts = []
    for a in ok:
        if parts and abs(a[1] - sorted(x[1] for x in parts[-1])[len(parts[-1]) // 2]) <= .4: parts[-1].append(a)
        else: parts.append([a])
    solid = [p for p in parts if len(p) >= 2] or [max(parts, key=lambda p: max(x[2] for x in p))]
    if len(solid) > 1 and solid[1][0][0] - solid[0][-1][0] < 0: solid = solid[:1]
    out = []
    for p in solid:
        m = round(sorted(x[1] for x in p)[len(p) // 2], 2); out.append([p[0][0], m])
        if p[-1][0] != p[0][0]: out.append([p[-1][0], m])
    return out

def _curve(key): return _fit(_heard(key), (sync_api.read().get("appOff") or {}).get(S.get("app", ""), 0))
''',
"_add_points": '''def _add_points(key, pts):
    lead = sync_api.read().get("lyricLead", 0.1)       # the normal small lead is added on top by the phone
    new = [[p[0], round(p[1] - lead, 2), p[2] if len(p) > 2 else 0] for p in pts]
    obs = sorted([c for c in _heard(key) if all(abs(c[0] - n[0]) > 5 for n in new)] + new)[-16:]
    (LY / f"{key}.heard.json").write_text(json.dumps(obs), encoding="utf-8")
    cur = _curve(key)
    if S.get("key") == key: S["curve"] = (key, cur)
    if cur: _learn(S.get("app", ""), key, cur[0][1])
''',
"_learn": '''def _learn(app, key, val):
    """What this player usually needs: the middle of the last songs, one value per song."""
    if not app or abs(val) > 1.5: return
    f = LY / "usual.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except Exception: d = {}
    l = [x for x in d.get(app, []) if x[0] != key][-20:] + [[key, val]]; d[app] = l; f.write_text(json.dumps(d), encoding="utf-8")
    v = sorted(x[1] for x in l)
    if len(v) >= 3: sync_api.update({"appOff": {app: round(v[len(v) // 2], 2)}})
''',
"_listen": '''def _listen(key):
    S["curve"] = (key, _curve(key))
    if len(_heard(key)) >= 6 or not sync_api.read().get("listenSync", True): return
    if not (LY / "usual.json").exists():          # the first version's values were read too early: begin again
        try: (LY / "usual.json").write_text("{}", encoding="utf-8"); sync_api.update({"appOff": {a: 0 for a in sync_api.read().get("appOff") or {}}})
        except Exception: pass
    try: import listen_sync; listen_sync.start(key, lambda: _lines(key), _pos, lambda pts: _add_points(key, pts))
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

def patch(path, new, texts=()):
    raw = path.read_bytes(); s = raw.decode("utf-8"); crlf = "\r\n" in s; s = s.replace("\r\n", "\n")
    lines = s.split("\n")
    at = {n.name: n for n in ast.parse(s).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    miss = [k for k in new if k not in at]
    if miss: raise SystemExit(f"{path.name}: not found: {miss}")
    for k in sorted(new, key=lambda k: -at[k].lineno):
        n = at[k]; first = min([n.lineno] + [d.lineno for d in n.decorator_list]) - 1
        lines[first:n.end_lineno] = new[k].rstrip("\n").split("\n")
    s = "\n".join(lines)
    for a, b in texts:
        if s.count(a) != 1: raise SystemExit(f"{path.name}: {s.count(a)} times: {a}")
        s = s.replace(a, b)
    compile(s, str(path), "exec")
    return path, (s.replace("\n", "\r\n") if crlf else s).encode("utf-8")

if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1])
    out = [patch(root / "listen_sync.py", LISTEN), patch(root / "music_api.py", MUSIC, [('d["dev"] = _dev()', 'd["dev"] = _dev(); d["bt"] = DEV.get("bt")')])]
    for p, b in out: p.write_bytes(b); print("changed", p.name)
