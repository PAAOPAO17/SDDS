"""YT Music (any Windows media app via SMTC): control, validated album art, synced lyrics (LRCLIB)."""
import asyncio, hashlib, json, re, threading, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from paths import ROOT
import sync_api

LY = ROOT / "cache" / "lyrics"; LY.mkdir(parents=True, exist_ok=True)
S = {"id": "", "key": "", "art": b"", "artv": 0, "meta": {}, "prev_hash": "", "since": 0.0, "pending": False}
LOOP = asyncio.new_event_loop()                      # one long-lived loop: no per-request setup delay
threading.Thread(target=LOOP.run_forever, daemon=True).start()
_M = {}

def run(coro, t=15): return asyncio.run_coroutine_threadsafe(coro, LOOP).result(t)

async def _session():
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    if "m" not in _M: _M["m"] = await M.request_async()
    return _M["m"].get_current_session()

def clean_title(t):
    return re.sub(r"\s*[\(\[](official|lyrics?|audio|video|visuali[sz]er|hd|4k|mv)[^\)\]]*[\)\]]", "", t or "", flags=re.I).strip()

def clean_artist(a): return re.sub(r"\s*-\s*Topic$", "", a or "").strip()

def _get(u, binary=False, timeout=8):
    d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "PhoneDeck/1.0"}), timeout=timeout).read()
    return d if binary else json.loads(d)

def _norm(t): return re.sub(r"[^a-z0-9]+", "", re.sub(r"[\(\[].*?[\)\]]", "", (t or "").lower()))

async def _art(p):
    try:
        from winsdk.windows.storage.streams import DataReader
        st = await p.thumbnail.open_read_async()
        r = DataReader(st); await r.load_async(st.size)
        b = bytearray(st.size); r.read_bytes(b); return bytes(b)
    except Exception:
        return b""

def lookup_art(m):
    """Only used when the player gives NO artwork. Accepts a result only if title, artist and length all match."""
    try:
        q = f'artist:"{m["artist"]}" track:"{m["title"]}"'
        for x in _get("https://api.deezer.com/search?" + urllib.parse.urlencode({"q": q, "limit": 6})).get("data", []):
            tn, an = _norm(x["title"]), _norm(x["artist"]["name"])
            if (_norm(m["title"]) in tn or tn in _norm(m["title"])) and an and (an in _norm(m["artist"]) or _norm(m["artist"]) in an) \
               and abs(x.get("duration", 0) - m["dur"]) <= 5:
                return _get(x["album"]["cover_big"], True)
    except Exception:
        pass
    return b""

async def _now():
    s = await _session()
    if not s: return {"active": False}
    p = await s.try_get_media_properties_async()
    tl0 = s.get_timeline_properties()
    title, artist = clean_title(p.title), clean_artist(p.artist)
    dur = (tl0.end_time - tl0.start_time).total_seconds()
    key = hashlib.md5(f"{artist}|{title}".lower().encode()).hexdigest()[:12]
    tid = hashlib.md5(f"{artist}|{title}|{int(dur)}".encode()).hexdigest()[:12]
    if tid != S["id"]:   # new song: forget the old cover straight away
        S.update(id=tid, key=key, meta={"title": title, "artist": artist, "album": p.album_title or "", "dur": dur},
                 prev_hash=hashlib.md5(S["art"]).hexdigest() if S["art"] else S["prev_hash"],
                 art=b"", pending=True, since=time.time(), artv=S["artv"] + 1)
    if S["pending"]:     # players update the thumbnail a moment after the title: only accept a NEW image
        b, age = await _art(p), time.time() - S["since"]
        if b and (hashlib.md5(b).hexdigest() != S["prev_hash"] or age > 1.8):
            S.update(art=b, pending=False, artv=S["artv"] + 1)
        elif not b and age > 2.5:
            c = await asyncio.get_running_loop().run_in_executor(None, lookup_art, S["meta"])
            S.update(art=c, pending=False, artv=S["artv"] + 1)
    tl, pb = s.get_timeline_properties(), s.get_playback_info()   # read the clock LAST so it is as fresh as possible
    playing = int(pb.playback_status) == 4
    pos = tl.position.total_seconds()
    if playing:
        try: pos += (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
        except Exception: pass
    pos = max(0.0, min(pos, dur) if dur else pos)
    return {"active": True, "id": tid, "key": key, "title": title, "artist": artist, "pos": pos, "dur": dur,
            "playing": playing, "art": bool(S["art"]) and not S["pending"], "artv": S["artv"]}

async def _ctl(cmd, val):
    if cmd in ("vol_up", "vol_down", "mute"):
        import pyautogui
        pyautogui.press({"vol_up": "volumeup", "vol_down": "volumedown", "mute": "volumemute"}[cmd], presses=1 if cmd == "mute" else 5)
        return
    s = await _session()
    if not s: return
    if cmd == "toggle": await s.try_toggle_play_pause_async()
    elif cmd == "next": await s.try_skip_next_async()
    elif cmd == "prev": await s.try_skip_previous_async()
    elif cmd == "seek": await s.try_change_playback_position_async(int(float(val) * 10_000_000))

def parse(s):
    off, out = 0.0, []
    for ln in (s or "").splitlines():
        mo = re.match(r"\s*\[offset:\s*([+-]?\d+)\]", ln, re.I)
        if mo: off = int(mo.group(1)) / 1000.0; continue
        tx = re.sub(r"<[^>]*>", "", re.sub(r"\[[^\]]*\]", "", ln)).strip()
        out += [[int(m) * 60 + float(x), tx] for m, x in re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", ln)]
    return sorted([max(0.0, t - off), x] for t, x in out)

def fetch_lyrics(m):
    base, dur, cands = "https://lrclib.net/api/", m["dur"], []
    try:
        qs = {"artist_name": m["artist"], "track_name": m["title"], "album_name": m["album"], "duration": int(dur)}
        d = _get(base + "get?" + urllib.parse.urlencode({k: v for k, v in qs.items() if v}))
        if isinstance(d, dict): cands.append(d)
    except Exception: pass
    if not any(c.get("syncedLyrics") for c in cands):
        try:
            r = _get(base + "search?" + urllib.parse.urlencode({"track_name": m["title"], "artist_name": m["artist"]}))
            cands += [x for x in r if isinstance(x, dict)]
        except Exception: pass
    syn = [c for c in cands if c.get("syncedLyrics")]
    best = min(syn, key=lambda c: abs((c.get("duration") or 0) - dur)) if syn else (cands[0] if cands else {})
    diff = abs((best.get("duration") or 0) - dur) if best else 0     # closest-length version = best timing match
    return {"synced": parse(best.get("syncedLyrics")), "plain": best.get("plainLyrics") or "", "approx": bool(best) and diff > 3}

def lyrics():
    m = S["meta"]
    if not m: return {"synced": [], "plain": "", "key": "", "offset": 0, "lead": 0.1, "approx": False}
    key, f = S["key"], LY / f"{S['key']}.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if data is None:
        data = fetch_lyrics(m)
        if data["synced"] or data["plain"]: f.write_text(json.dumps(data), encoding="utf-8")
    cfg = sync_api.read()
    return {**data, "key": key, "offset": cfg["lyricOffsets"].get(key, 0), "lead": cfg.get("lyricLead", 0.1)}

def handle(h, method):
    r = urllib.parse.urlparse(h.path).path.rsplit("/", 1)[-1]
    try:
        if method == "GET":
            if r == "now": return h.send(json.dumps(run(_now())))
            if r == "lyrics": return h.send(json.dumps(lyrics()))
            if r == "art":
                b = S["art"]
                q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query); same = b and q.get("k") == [S["id"]] and q.get("v") == [str(S["artv"])]      # the cover of the song that was asked for: the phone may keep it for a while
                return h.send(b, "image/png" if b[:4] == b"\x89PNG" else "image/jpeg", cache="private, max-age=600" if same else "no-store")
            if r == "level":
                import audio_api
                return h.send(json.dumps(audio_api.level()))
            return h.send('{"error":"not found"}', code=404)
        d = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
        run(_ctl(d["cmd"], d.get("value")))
        h.send('{"ok":true}')
    except Exception as e:
        h.send(json.dumps({"error": f"{e} (pip install winsdk pyautogui)"}), code=500)
