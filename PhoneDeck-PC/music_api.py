"""YT Music (any Windows media app via SMTC): control, validated album art, synced lyrics (LRCLIB)."""
import asyncio, base64, hashlib, json, re, subprocess, threading, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from paths import ROOT, DATA
import sync_api

LY = DATA / "cache" / "lyrics"; LY.mkdir(parents=True, exist_ok=True)
S = {"sure": False, "look": 0.0, "cand": "", "id": "", "key": "", "art": b"", "artv": 0, "meta": {}, "prev_hash": "", "since": 0.0, "pending": False}
LOOP = asyncio.new_event_loop()                      # one long-lived loop: no per-request setup delay
threading.Thread(target=LOOP.run_forever, daemon=True).start()
_M = {}

def run(coro, t=15): return asyncio.run_coroutine_threadsafe(coro, LOOP).result(t)

async def _session():
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    if "m" not in _M: _M["m"] = await M.request_async()
    mgr = _M["m"]; cur = mgr.get_current_session(); cands = [x for x in mgr.get_sessions() if await _is_music(x)]
    if not cands: return None
    playing = [x for x in cands if int(x.get_playback_info().playback_status) == 4]
    cur_id = cur.source_app_user_model_id if cur else ""
    return next((x for x in playing if x.source_app_user_model_id == cur_id), None) or (playing or [next((x for x in cands if x.source_app_user_model_id == cur_id), cands[0])])[0]

# Only real music players: videos, meetings and games also publish media info and must not take over the Music page.
MUSIC_APPS = re.compile(r"spotify|apple|itunes|zunemusic|groove|amazon|tidal|deezer|youtube.?music|ytmusic|pear|foobar|musicbee|aimp|winamp|soundcloud|qobuz|napster|plexamp|tubeaudio|music", re.I)
BROWSERS = re.compile(r"chrome|msedge|edge|brave|firefox|opera|vivaldi|zen", re.I)
async def _is_music(s):
    app = s.source_app_user_model_id or ""
    if BROWSERS.search(app):   # a browser could be playing a video: shortcut: music = has an album, or a "- Topic" artist (YouTube Music); a video with an album tag would pass too
        p = await s.try_get_media_properties_async()
        return bool(p.album_title) or (p.artist or "").rstrip().endswith("- Topic") or _ytm_video(app, p.title or "")
    return bool(MUSIC_APPS.search(app))

# YouTube Music videos have no album, so they look like any other video. The names of the open browser tabs tell them apart:
# a normal video has its title at the start of its own tab's name ("Title - YouTube"), a YouTube Music tab says "YouTube Music".
TABS_PS = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[Windows.Automation.AutomationElement]; $T=[Windows.Automation.ControlType]; $nav=[Windows.Automation.TreeWalker]::ControlViewWalker
function Walk($e,$d){ if($d -gt 16){return}; $c=$nav.GetFirstChild($e)
  while($c){ $k=$c.Current.ControlType
    if($k -eq $T::TabItem){ 'TAB '+$c.Current.Name } elseif($k -ne $T::Document){ Walk $c ($d+1) }
    $c=$nav.GetNextSibling($c) } }
$win=$nav.GetFirstChild($A::RootElement)
while($win){ if($win.Current.ClassName -match '^(Chrome_WidgetWin_1|MozillaWindowClass)$'){ 'WIN '+$win.Current.Name; Walk $win 0 }; $win=$nav.GetNextSibling($win) }
"""
VID = {}   # browser -> the title it plays now and what the tabs said about it (looked up in the background, a few tries per title)

def _tab_names():
    enc = base64.b64encode(TABS_PS.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], capture_output=True, timeout=20,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [x[4:] for x in r.stdout.decode("utf-8", "replace").splitlines() if x[:4] in ("TAB ", "WIN ")]

def tabs_say_music(title, names):
    """True / False when a tab carries the title; None = only a YouTube Music tab is open (its name does not show the song)."""
    flat = lambda x: " ".join(re.sub(r"^\s*\(\d+\+?\)\s*", "", x or "").casefold().split())
    t = flat(title)
    if not t: return False
    ytm = [n for n in map(flat, names) if "youtube music" in n and not re.search(r"- youtube( - |$)", n)]
    if any(n.startswith(t) for n in ytm): return True
    if any(n.startswith(t) for n in map(flat, names) if n not in ytm): return False   # it plays in its own, normal tab
    return None if ytm else False

def _ytm_video(app, title):
    v = VID.get(app)
    if not v or v["title"] != title: v = VID[app] = {"title": title, "ok": False, "tries": 0, "at": 0.0, "busy": False, "tabs": 0, "err": ""}
    if not v["ok"] and not v["busy"] and v["tries"] < 4 and time.time() - v["at"] > 3 * v["tries"]:
        v["busy"] = True
        def look():
            try:
                n = _tab_names(); v["tabs"] = len(n); r = tabs_say_music(title, n)
                v["ok"] = r is True or (r is None and v["tries"] > 0)   # unsure: look again 3 s later first, a tab's name can lag behind its video
            except Exception as e: v["err"] = type(e).__name__
            v.update(busy=False, tries=v["tries"] + 1, at=time.time())
        threading.Thread(target=look, daemon=True).start()
    return v["ok"]

def clean_title(t):
    return re.sub(r"\s*[\(\[](official|lyrics?|audio|video|visuali[sz]er|hd|4k|mv)[^\)\]]*[\)\]]", "", t or "", flags=re.I).strip()

def clean_artist(a): return re.sub(r"\s*-\s*Topic$", "", a or "").strip()

def _get(u, binary=False, timeout=8, headers=None):
    d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "PhoneDeck/1.0", **(headers or {})}), timeout=timeout).read()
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

def _queue_art(key):
    """(cover, known): the cover YouTube Music itself has for this song, sent by the browser extension (ext/upnext.py). It names the song it belongs to, so a video in another tab can't get in between.
    known: the extension knows this song, so its cover is on its way."""
    b = getattr(S.get("srv"), "upnext", None)
    if not b or time.time() - b["at"] > 90: return b"", False      # a tab in the background only reports about once a minute
    i = b.get("keys", {}).get(key)
    return (b["art"].get(i) or b"", True) if i else (b"", False)

def _cover(key, b, now=None):
    """Takes over the player's picture b, at the right moment. A browser hands out a picture that belongs to another tab, or to the song before, until it has fetched the right one,
    so the first new picture is shown but looked at again for as long as the song plays. Returns when to read the player's picture next."""
    now = now or time.time(); age = now - S["since"]; h = hashlib.md5(b).hexdigest() if b else ""
    if S["pending"]:
        if b and (h != S["prev_hash"] or age > 1.8): S.update(art=b, pending=False, artv=S["artv"] + 1, cand="")
    elif b and h != hashlib.md5(S["art"]).hexdigest():
        if S.get("cand") == h: S.update(art=b, artv=S["artv"] + 1, cand="")      # seen twice, so it is not the next song's picture arriving a moment early
        else: S["cand"] = h; return now + 1
    else: S["cand"] = ""
    return now + (0 if S["pending"] else 2 if age < 12 else 5 if age < 40 else 20)

TR = {"id": "", "o": [], "bad": 0}
def _track(tid, raw, playing, rate=1.0, now=None):
    """Players republish their position in small, uneven steps (and a browser tab does it late), so one raw reading can be 0.2-0.5 s off.
    The position is kept as 'offset against our own steady clock' and the median of the last readings is used. A real seek or a long
    stall shows up as two readings in a row that disagree with that median, and then the new reading is taken at once."""
    now = time.perf_counter() if now is None else now
    if not playing or TR["id"] != tid:
        TR.update(id=tid, o=[], bad=0)
        if not playing: return raw
    o = raw - now * rate
    if TR["o"]:
        med = sorted(TR["o"])[len(TR["o"]) // 2]
        if abs(o - med) > 0.4:
            TR["bad"] += 1
            if TR["bad"] < 2: return med + now * rate        # one odd reading: ignore it
            TR.update(o=[], bad=0)                           # two in a row: a seek or a stall, follow the player
        else: TR["bad"] = 0
    TR["o"] = (TR["o"] + [o])[-7:]
    return sorted(TR["o"])[len(TR["o"]) // 2] + now * rate

async def _now():
    t_in = time.perf_counter()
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
                 art=b"", pending=True, sure=False, cand="", look=0.0, since=time.time(), artv=S["artv"] + 1)
        prefetch(key, S["meta"])
        threading.Thread(target=lambda m=dict(S["meta"]), k=key: genre(m, k), daemon=True).start()   # look the genre up now, so the style is known before the first line
        _listen(key)
    age = time.time() - S["since"]; own, known = _queue_art(key)
    if own:
        if not S["sure"]: S.update(art=own, pending=False, sure=True, artv=S["artv"] + 1)
    elif not S["sure"] and time.time() >= S["look"] and not (known and age < 2.5):     # players update the thumbnail a moment after the title: only accept a NEW image
        b = await _art(p); S["look"] = _cover(key, b)
        if not b and S["pending"] and age > 2.5:
            c = await asyncio.get_running_loop().run_in_executor(None, lookup_art, S["meta"])
            S.update(art=c, pending=False, artv=S["artv"] + 1)
    S["app"] = s.source_app_user_model_id or ""
    tl, pb = s.get_timeline_properties(), s.get_playback_info()   # read the clock LAST so it is as fresh as possible
    playing = int(pb.playback_status) == 4
    pos = tl.position.total_seconds()
    try: rate = float(pb.playback_rate or 1.0)
    except Exception: rate = 1.0
    if playing:
        try: pos += (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds() * rate
        except Exception: pass
    sk = S.get("seek")      # just seeked by the phone: players (a browser tab above all) report the new position late, so until they catch up we answer with the position we asked for
    if sk and time.time() - sk["t"] < 3 and abs(pos - (sk["p"] + (time.time() - sk["t"]) * rate * playing)) > 0.6:
        pos = sk["p"] + (time.time() - sk["t"]) * rate * playing; TR.update(id=tid, o=[], bad=0)
    else:
        S["seek"] = None; pos = _track(tid, pos, playing, rate)
    pos = max(0.0, min(pos, dur) if dur else pos)
    S.update(pos=pos, pat=time.time(), pl=playing)
    return {"active": True, "app": S["app"], "id": tid, "key": key, "title": title, "artist": artist, "pos": pos, "dur": dur,
            "playing": playing, "art": bool(S["art"]) and not S["pending"], "artv": S["artv"],
            "w": round((time.perf_counter() - t_in) * 1000),
            "curve": S["curve"][1] if S.get("curve") and S["curve"][0] == key else None, "lyv": S.get("lyv", 0)}    # ms the PC spent before reading the clock: the phone subtracts it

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
    elif cmd == "seek": S["seek"] = {"p": float(val), "t": time.time()}; TR.update(o=[], bad=0); await s.try_change_playback_position_async(int(float(val) * 10_000_000))

def parse(s):
    off, out = 0.0, []
    for ln in (s or "").splitlines():
        mo = re.match(r"\s*\[offset:\s*([+-]?\d+)\]", ln, re.I)
        if mo: off = int(mo.group(1)) / 1000.0; continue
        tx = re.sub(r"<[^>]*>", "", re.sub(r"\[[^\]]*\]", "", ln)).strip()
        out += [[int(m) * 60 + float(x), tx] for m, x in re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", ln)]
    return sorted([max(0.0, t - off), x] for t, x in out)

CREDIT = re.compile(r"^\s*(作词|作曲|编曲|制作人?|混音|母带|监制|录音|词|曲|lyrics?|music|compos(?:ed|er)|written|arranged|produced|producer|mix(?:ed)?|mastering|vocals?)\s*(?:by)?\s*[:：]", re.I)
def _ts(t): return f"[{int(t // 60):02d}:{t % 60:06.3f}]"
def parse_words(s):
    """Enhanced LRC ('[00:12.00]<00:12.00>Hello <00:12.50>world'): {line start in ms: [[word start, word end] relative to the line]}."""
    out = {}
    for ln in (s or "").splitlines():
        mo = re.match(r"\s*\[(\d+):(\d+(?:\.\d+)?)\](.*)", ln)
        if not mo or "<" not in mo.group(3): continue
        t0 = int(mo.group(1)) * 60 + float(mo.group(2))
        fr = [(int(a) * 60 + float(b), x) for a, b, x in re.findall(r"<(\d+):(\d+(?:\.\d+)?)>([^<]*)", mo.group(3))]
        ws, cur = [], None
        for i, (t, x) in enumerate(fr):
            e = fr[i + 1][0] if i + 1 < len(fr) else t + 0.5
            if cur is None and x.strip(): cur = [t, e, ""]
            if cur is not None:
                cur[1] = e; cur[2] += x
                if x.endswith(" ") or x == "": ws.append(cur); cur = None
        if cur: ws.append(cur)
        wt = [[round(a - t0, 3), round(max(b, a + .05) - t0, 3)] for a, b, _ in ws if _.strip()]
        if wt and len(wt) == len(re.sub(r"<[^>]*>", "", mo.group(3)).split()): out[round(t0 * 1000)] = wt
    return out

def parse_yrc(s):
    """NetEase word-by-word lyrics: '[lineStartMs,lineMs](wordStartMs,wordMs,0)word ...'. Returns (LRC text, {ms: word times})."""
    lrc, wm = [], {}
    for ln in (s or "").splitlines():
        mo = re.match(r"\[(\d+),(\d+)\](.*)", ln)
        if not mo: continue
        st, parts, ws, cur = int(mo.group(1)) / 1000, re.split(r"\((\d+),(\d+),-?\d+\)", mo.group(3)), [], None
        for i in range(1, len(parts) - 2, 3):
            a, d, x = int(parts[i]) / 1000, int(parts[i + 1]) / 1000, parts[i + 2]
            if cur is None and x.strip(): cur = [a, a + d, ""]
            elif cur is not None and not x.strip(): cur[1] = max(cur[1], a + d)
            if cur is None: continue
            cur[1] = a + d; cur[2] += x
            if x != x.rstrip() or i + 3 >= len(parts) - 2: ws.append(cur); cur = None
        if cur: ws.append(cur)
        ws = [w for w in ws if w[2].strip()]
        text = " ".join(w[2].strip() for w in ws)
        if not text or CREDIT.match(text): continue
        lrc.append(_ts(st) + text)
        wm[round(st * 1000)] = [[round(w[0] - st, 3), round(max(w[1], w[0] + .05) - st, 3)] for w in ws]
    return "\n".join(lrc), wm

NE_H = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0"}
def netease(m):
    """NetEase Cloud Music: a second, independent set of timings (often word-by-word). Only songs whose title, artist and length match."""
    out, t, a = [], _norm(m["title"]), _norm(m["artist"])
    r = _get("https://music.163.com/api/search/get/web?" + urllib.parse.urlencode({"s": f'{m["title"]} {m["artist"]}', "type": 1, "limit": 6, "offset": 0}), headers=NE_H, timeout=5)
    for x in (r.get("result") or {}).get("songs", []):
        tn, dur = _norm(x.get("name")), (x.get("duration") or 0) / 1000
        if not (tn and (t in tn or tn in t)) or not any(n and (n in a or a in n) for n in (_norm(y.get("name")) for y in x.get("artists", []))): continue
        if m["dur"] and dur and abs(dur - m["dur"]) > 5: continue
        d = _get(f'https://music.163.com/api/song/lyric?id={x["id"]}&lv=-1&kv=-1&tv=-1&yv=-1', headers=NE_H, timeout=5)
        syn, wm = parse_yrc((d.get("yrc") or {}).get("lyric", ""))
        if not syn:
            syn = "\n".join(l for l in ((d.get("lrc") or {}).get("lyric", "")).splitlines() if not CREDIT.match(re.sub(r"\[[^\]]*\]", "", l)))
        if not re.search(r"\[\d+:\d+", syn): continue
        out.append({"id": f'ne{x["id"]}', "duration": dur, "albumName": (x.get("album") or {}).get("name", ""), "trackName": x.get("name"),
                    "artistName": (x.get("artists") or [{}])[0].get("name", ""), "syncedLyrics": syn, "plainLyrics": "", "wm": wm})
        if len(out) >= 2: break
    return out

def _syn(c, m):
    """Timed lines of a lyrics candidate; a first line at 0:00 that only repeats the title / artist (a credit, not a lyric) is dropped."""
    out = parse(c.get("syn"))
    if out and out[0][0] <= 3 and m:
        w = re.findall(r"\w+", out[0][1].lower())
        if w and set(w) <= set(re.findall(r"\w+", f"{m['title']} {m['artist']} by lyrics feat ft".lower())): out = out[1:]
    return out

def _score(c, m):    # lower = better match: length first (a different cut of the song is what makes lyrics drift), then names
    d = abs((c.get("duration") or 0) - m["dur"])
    sc = d + (0 if _norm(c.get("trackName")) == _norm(m["title"]) else 8)
    an, ar = _norm(c.get("artistName")), _norm(m["artist"])
    sc += 0 if an and (an in ar or ar in an) else 8
    return sc - (0.5 if m["album"] and _norm(c.get("albumName")) == _norm(m["album"]) else 0)

def fetch_lyrics(m):
    """All lookups run at once (they used to run one after another, 3 x slow). If the exact lookup already
    returns a synced version whose length matches the song, we answer right away without waiting for the search."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    base, got = "https://lrclib.net/api/", {}
    qs = {"artist_name": m["artist"], "track_name": m["title"], "album_name": m["album"], "duration": int(m["dur"])}
    urls = [base + "get?" + urllib.parse.urlencode({k: v for k, v in qs.items() if v}),
            base + "search?" + urllib.parse.urlencode({"track_name": m["title"], "artist_name": m["artist"]}),
            base + "search?" + urllib.parse.urlencode({"q": f'{m["artist"]} {m["title"]}'})]
    def one(u):
        try: return _get(u, timeout=5)
        except Exception: return None
    def add(r):
        for x in (r if isinstance(r, list) else [r]):
            if isinstance(x, dict) and x.get("id") is not None: got[x["id"]] = x
    def ne():
        try: return netease(m)
        except Exception: return None
    def good():
        return any(c.get("syncedLyrics") and abs((c.get("duration") or 0) - m["dur"]) <= 1.5 for c in got.values())
    ex = ThreadPoolExecutor(3)
    try:
        pend, t0, tg = {ex.submit(one, u) for u in urls} | {ex.submit(ne)}, time.time(), None
        while pend and time.time() - t0 < 7:
            done, pend = wait(pend, timeout=.5, return_when=FIRST_COMPLETED)
            for f in done: add(f.result())
            if good() and tg is None: tg = time.time()
            if tg and time.time() - tg > 1.2: break      # a good version is in; give the second source a moment to confirm its timing, then answer
    finally: ex.shutdown(wait=False)
    return {"cands": rank(list(got.values()), m), "pick": 0}

def _first_times(c, m):
    """{normalised line text + occurrence: start} of a candidate, to compare timings between sources."""
    seen, out = {}, {}
    for t, x in _syn({"syn": c.get("syncedLyrics") or c.get("syn") or ""}, m):
        n = _norm(x)
        if len(n) < 4: continue
        seen[n] = seen.get(n, 0) + 1; out[(n, seen[n])] = t
    return out

def rank(cs, m):
    """Order the versions: synced first, then the ones whose length matches the song, then the one most other sources AGREE with
    (two independent sites timing the same line within half a second is the best proof it is the right cut), then word-by-word, then name match."""
    tm = {c["id"]: _first_times(c, m) for c in cs}
    def agree(c):
        n = 0
        for o in cs:
            if o is c or not o.get("syncedLyrics"): continue
            a, b = tm[c["id"]], tm[o["id"]]; d = sorted(abs(a[k] - b[k]) for k in a if k in b)
            if len(d) >= 3 and d[len(d) // 2] < 0.5: n += 1
        return n
    def dur(c):
        d = abs((c.get("duration") or 0) - m["dur"]); return 0 if d <= 1.5 else 1 if d <= 4 else 2
    cs = sorted(cs, key=lambda c: (not c.get("syncedLyrics"), dur(c), -agree(c), not c.get("wm") and "<" not in (c.get("syncedLyrics") or ""), _score(c, m)))
    out = []
    for c in cs[:8]:
        wm = c.get("wm") or parse_words(c.get("syncedLyrics"))
        out.append({"id": c["id"], "dur": c.get("duration") or 0, "album": c.get("albumName") or "", "syn": c.get("syncedLyrics") or "",
                    "plain": c.get("plainLyrics") or "", "diff": round(abs((c.get("duration") or 0) - m["dur"]), 1),
                    "src": "netease" if str(c["id"]).startswith("ne") else "lrclib", "wm": {str(k): v for k, v in wm.items()}})
    return out

JOB = {}   # song key -> Event while its lyrics are being fetched in the background
def _ly_file(key): return LY / f"{key}.v3.json"
def _ly_load(key, m):
    ev = JOB.setdefault(key, threading.Event())
    try:
        if not _ly_file(key).exists():
            d = fetch_lyrics(m)
            if d["cands"]: (LY / f"{key}.curve.json").unlink(missing_ok=True); (LY / f"{key}.heard.json").unlink(missing_ok=True); _ly_file(key).write_text(json.dumps(d), encoding="utf-8")   # timing points of the old lyric list no longer apply
    finally: ev.set(); JOB.pop(key, None)
def prefetch(key, m):     # started the moment a new song is detected, so the lyrics are usually ready before the phone asks
    if key not in JOB and not _ly_file(key).exists():
        JOB[key] = threading.Event(); threading.Thread(target=_ly_load, args=(key, m), daemon=True).start()

def _lines(key):
    try:
        d = json.loads(_ly_file(key).read_text(encoding="utf-8")); return [tuple(x) for x in _syn(d["cands"][d["pick"]], S["meta"])]
    except Exception: return []

def _pos():
    t = S.get("pos", 0) + (time.time() - S.get("pat", 0) if S.get("pl") else 0)
    return S.get("key"), t, bool(S.get("pl")) and time.time() - S.get("pat", 0) < 8      # the phone polls every 0.7 s; no polls = not listening

def doctor():
    """Lyric doctor (see listen_sync.diagnose): listens to the song now and reports what is wrong with its lyrics."""
    import listen_sync
    m, key = S.get("meta") or {}, S.get("key")
    try: d = json.loads(_ly_file(key).read_text(encoding="utf-8")); c = d["cands"][d["pick"]]; ver, vers, diff = d["pick"] + 1, len(d["cands"]), c.get("diff", 0)
    except Exception: ver, vers, diff = 1, 0, 0
    def all_versions():
        d = json.loads(_ly_file(key).read_text(encoding="utf-8")); return [[tuple(x) for x in _syn(c, m)] for c in d["cands"]]
    def set_pick(i):
        f = _ly_file(key); d = json.loads(f.read_text(encoding="utf-8")); d["pick"] = i; f.write_text(json.dumps(d), encoding="utf-8"); S["lyv"] = S.get("lyv", 0) + 1
        (LY / f"{key}.curve.json").unlink(missing_ok=True); (LY / f"{key}.heard.json").unlink(missing_ok=True); S["curve"] = (key, [])      # timing points belonged to the old version
    listen_sync.diagnose({"title": m.get("title", ""), "artist": m.get("artist", ""), "dur": m.get("dur", 0), "ver": ver, "vers": vers, "diff": diff},
                         lambda: _lines(key), _pos, lambda pts: _add_points(key, pts), all_versions, set_pick)



def _heard(key):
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
        if len(v) == 1 and abs(d) > .4 or len(v) == 2 and abs(v[0] - v[1]) > .4: continue      # far from the rest and heard only once, or two answers: more likely misheard than a line that is so far off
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

def _add_points(key, got):
    h = _heard(key)
    for t, off, n in got: h[float(t)] = (h.get(float(t), []) + [off])[-5:]
    (LY / f"{key}.heard.json").write_text(json.dumps({"v": 2, "lines": {str(t): v for t, v in sorted(h.items())}}), encoding="utf-8")
    cur, was = _fit(h), (S.get("curve") or (None, []))[1]
    if S.get("key") == key and not (len(cur) == len(was) and all(abs(a[1] - b[1]) < .04 for a, b in zip(cur, was))): S["curve"] = (key, cur)
    if cur: _learn(S.get("app", ""), key, cur[0][1])

def _learn(app, key, val):
    """What this player usually needs, for the first seconds of a new song: the middle of the last songs, one value per song."""
    if not app or abs(val) > 1.5: return
    f = LY / "usual2.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except Exception: d = {}
    l = [x for x in d.get(app, []) if x[0] != key][-20:] + [[key, val]]; d[app] = l; f.write_text(json.dumps(d), encoding="utf-8")
    v = [x[1] for x in l]
    if len(v) >= 3: sync_api.update({"appOff": {app: round(_mid(v), 2)}})

def _usual(key):
    """What the lyrics of this song are off by, as far as known: from this song, else from the last songs in this player."""
    c = _curve(key); return c[-1][1] if c else (sync_api.read().get("appOff") or {}).get(S.get("app", ""), 0)

def _listen(key):
    S["curve"] = (key, _curve(key))
    if not sync_api.read().get("listenSync", True): return
    if not (LY / "usual2.json").exists():          # the first versions heard every word too early: begin again
        try: (LY / "usual2.json").write_text("{}", encoding="utf-8"); sync_api.update({"appOff": {a: 0 for a in sync_api.read().get("appOff") or {}}})
        except Exception: pass
    try: import listen_sync; listen_sync.start(key, lambda: _lines(key), _pos, lambda got: _add_points(key, got), lambda: set(_heard(key)), lambda: _usual(key))
    except Exception: pass

_FEAT = re.compile(r"\s*[\(\[].*?[\)\]]|\s+(feat\.?|ft\.?|featuring|with|prod\.?)\s.*|\s+[-|–]\s+(official|lyric|audio|video|remaster|topic|visuali).*", re.I)
def _clean_t(t): return _FEAT.sub("", t or "").strip()
def _first_artist(a): return re.split(r"\s*(?:,|&|;|/|\bfeat\.?\b|\bft\.?\b|\bx\b|\band\b|\bwith\b)\s*", re.sub(r"\s*-\s*topic$|vevo$", "", (a or "").strip(), flags=re.I), 1, flags=re.I)[0].strip()

_FINE = re.compile(r"drill|trap|grime|boom ?bap|melodic|cloud rap|phonk|road rap|plugg|rage|conscious|old.?school|east coast|jazz rap|pinoy|opm|uk hip|uk rap|emo rap", re.I)

_GW = ["drill", "trap", "hip hop", "rap", "r&b", "reggaeton", "reggae", "k-pop", "j-pop", "opm", "pinoy", "ballad", "heavy metal", "metal", "punk", "rock", "country", "folk", "jazz", "blues", "soul", "funk", "disco", "house", "techno", "edm", "electronic", "synth-pop", "synthpop", "pop", "indie", "classical", "lo-fi", "ambient", "gospel", "latin", "christmas"]
_IBOX = re.compile(r"\{\{\s*infobox\s+(song|single|album|musical artist)", re.I)

def _wk_clean(tx):
    """Wikitext -> plain text: templates, refs and link markup removed."""
    tx = re.sub(r"<ref[^>]*?/>|<ref[^>]*?>.*?</ref>|<!--.*?-->", "", tx or "", flags=re.S)
    for _ in range(12):
        n = re.sub(r"\{\{[^{}]*\}\}", "", tx)
        if n == tx: break
        tx = n
    tx = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", tx)
    return re.sub(r"\s+", " ", re.sub(r"'{2,}|<[^>]+>", "", tx)).strip()

def _wk_genres(tx):
    """Genre names from an infobox's 'genre =' field ([[Drill music|UK drill]], {{hlist|..}}, {{flatlist|* ..}} or plain text)."""
    m = re.search(r"\|\s*genre\s*=\s*(.*?)(?=\n\s*\|\s*\w[\w ]*=|\n\}\})", tx or "", re.I | re.S)
    if not m: return []
    v = re.sub(r"<ref[^>]*?/>|<ref[^>]*?>.*?</ref>|<!--.*?-->|\{\{\s*(?:cite|efn)[^{}]*\}\}", "", m.group(1), flags=re.S | re.I)
    names = [(b or a).strip() for a, b in re.findall(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]", v)]
    if not names: names = [x.strip() for x in re.split(r"[,\n*•|]|\{\{[a-z]+\||\}\}", v) if x.strip() and "{{" not in x]
    return [re.sub(r"\s+music$", "", x, flags=re.I) for x in names if 2 < len(x) < 40][:8]

def _wiki(q, need):
    """The best-matching Wikipedia page for a query, whose lead section is an infobox of the right kind and whose title contains `need`:
    -> (genre names from the infobox, plain-text lead of the article) or ([], '')."""
    d = _get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q, "srlimit": 3, "format": "json"}), timeout=5)
    ts = [x["title"] for x in d.get("query", {}).get("search", []) if need and need in _norm(x["title"])]
    if not ts: return [], ""
    d = _get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "titles": "|".join(ts[:2]), "prop": "revisions", "rvprop": "content", "rvslots": "main", "rvsection": 0, "format": "json", "formatversion": 2}), timeout=5)
    pg = sorted(d.get("query", {}).get("pages", []), key=lambda x: ts.index(x["title"]) if x.get("title") in ts else 9)
    for x in pg:
        tx = (((x.get("revisions") or [{}])[0].get("slots") or {}).get("main") or {}).get("content", "")
        if _IBOX.search(tx): return _wk_genres(tx), _wk_clean(tx)[:500]
    return [], ""

def _adb(ti, ar):
    """TheAudioDB (free key): genre / style / mood of the song, else of the artist."""
    tags, mood, t = [], "", _norm(ti)
    for u, k, ok in (("https://www.theaudiodb.com/api/v1/json/2/searchtrack.php?" + urllib.parse.urlencode({"s": ar, "t": ti}), "track", lambda x: _norm(x.get("strTrack")) == t),
                     ("https://www.theaudiodb.com/api/v1/json/2/search.php?" + urllib.parse.urlencode({"s": ar}), "artists", lambda x: True)):
        try:
            x = next((y for y in (_get(u, timeout=4).get(k) or []) if ok(y)), None)
            if x:
                tags += [x.get(f) for f in ("strGenre", "strStyle") if x.get(f)]; mood = mood or x.get("strMood") or ""
                if k == "track" and tags: break
        except Exception: pass
    return tags, mood

def _mb(ti, ar):
    """MusicBrainz community tags: the recording's, then the artist's (one request per second at most)."""
    h, a, t, out = {"User-Agent": "PhoneDeck/1.0 (local lyrics display)"}, _norm(ar), _norm(ti), ([], [])
    def tg(x): return [y["name"] for y in sorted((x.get("tags") or []) + (x.get("genres") or []), key=lambda y: -y.get("count", 0))[:10]]
    try:
        r = _get("https://musicbrainz.org/ws/2/recording/?" + urllib.parse.urlencode({"query": f'recording:"{ti}" AND artist:"{ar}"', "fmt": "json", "limit": 3}), headers=h, timeout=5).get("recordings", [])
        out[0].extend(next((tg(x) for x in r if _norm(x.get("title", "")) == t and tg(x)), []))
    except Exception: pass
    time.sleep(1.1)
    try:
        r = [x for x in _get("https://musicbrainz.org/ws/2/artist/?" + urllib.parse.urlencode({"query": f'artist:"{ar}"', "fmt": "json", "limit": 3}), headers=h, timeout=5).get("artists", []) if _norm(x.get("name", "")) == a and x.get("tags")][:1]
        out[1].extend(tg(r[0]) if r else [])
    except Exception: pass
    return out

def _deezer(ti, ar):
    t, a, tags, yr = _norm(ti), _norm(ar), [], 0
    for x in _get("https://api.deezer.com/search?" + urllib.parse.urlencode({"q": f"{ar} {ti}", "limit": 10}), timeout=5).get("data", []):
        tn, an = _norm(x["title"]), _norm(x["artist"]["name"])
        if t and (t in tn or tn in t) and an and (a in an or an in a):
            al = _get(f'https://api.deezer.com/album/{x["album"]["id"]}', timeout=5)
            tags = [y["name"] for y in al.get("genres", {}).get("data", [])]
            yr = int((al.get("release_date") or "0")[:4] or 0)
            if tags: break
    return tags, yr

def _itunes(ti, ar):
    t, a = _norm(ti), _norm(ar)
    res = _get("https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": f"{ar} {ti}", "entity": "song", "limit": 25}), timeout=5).get("results", [])
    mine = [x for x in res if x.get("primaryGenreName") and a and (a in _norm(x.get("artistName", "")) or _norm(x.get("artistName", "")) in a)]
    hit = next((x for x in mine if t and (t in _norm(x.get("trackName", "")) or _norm(x.get("trackName", "")) in t)), None)
    if hit: return [hit["primaryGenreName"]], int((hit.get("releaseDate") or "0")[:4] or 0)
    if mine:
        from collections import Counter
        return [Counter(x["primaryGenreName"] for x in mine).most_common(1)[0][0]], 0
    return [], 0

_GJ, _GL = {}, threading.Lock()
def genre(m, key=None):
    """Searches the song up on every source at once (Deezer, iTunes, Wikipedia's song and artist pages, MusicBrainz, TheAudioDB) and answers
    {genre: the song's own tags, artist: the artist's sub-genre tags (drill, boom bap, melodic...), year, about: the first lines of the song's
    Wikipedia article, mood: TheAudioDB's}. An artist's other tags are used only when nothing about the song was found. Cached per song once every source has answered."""
    key = key or S["key"]; f = LY / f"{key}.genre5.json"
    with _GL: ev = _GJ.get(key); mine = ev is None
    if mine:
        with _GL: ev = _GJ.setdefault(key, threading.Event())
    def cached():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            return c if c.get("genre") or c.get("about") else None      # an empty answer from an earlier failed lookup is asked again
        except Exception: return None
    c = cached()
    if c: return c
    if not mine: ev.wait(12); return cached() or getattr(ev, "out", None) or {"genre": "", "artist": "", "year": 0, "about": "", "mood": ""}
    try:
        from concurrent.futures import ThreadPoolExecutor, wait
        ti, ar = _clean_t(m["title"]), _first_artist(m["artist"]); t, a = _norm(ti), _norm(ar)
        ex = ThreadPoolExecutor(7)
        fut = {"dz": ex.submit(_deezer, ti, ar), "it": ex.submit(_itunes, ti, ar), "ws": ex.submit(_wiki, f'"{ti}" {ar} song', t), "wa": ex.submit(_wiki, f"{ar} musician", a),
               "ad": ex.submit(_adb, ti, ar), "mb": ex.submit(_mb, ti, ar)}
        done, late = wait(fut.values(), timeout=9); ex.shutdown(wait=False)
        R = {}
        for k, x in fut.items():
            try: R[k] = x.result(0) if x in done else None
            except Exception: R[k] = None
        got, yr = [], 0
        def add(x):
            for y in x or []:
                for z in re.split(r"\s*,\s*", y or ""):
                    if z and z.lower() not in [q.lower() for q in got]: got.append(z)
        for k in ("dz", "it"):
            if R[k]: add(R[k][0]); yr = yr or R[k][1]
        song_wiki, art_wiki = R["ws"] or ([], ""), R["wa"] or ([], "")
        add(song_wiki[0]); add((R["ad"] or ([], ""))[0]); mood = (R["ad"] or ([], ""))[1]
        add((R["mb"] or ([], []))[0])
        art = (R["mb"] or ([], []))[1] + art_wiki[0]
        fine = []
        for x in art:
            if _FINE.search(x) and x.lower() not in [z.lower() for z in fine]: fine.append(x)
        if not got: add(art[:5])
        if not got:      # last resort: genre words in the Wikipedia leads
            tx = (song_wiki[1] + " " + art_wiki[1]).lower()
            add([w for _, w in sorted((tx.find(w), w) for w in _GW if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", tx))[:3]])
        out = {"genre": ", ".join(got), "artist": ", ".join(fine), "year": yr, "about": song_wiki[1][:400], "mood": mood}
        if (out["genre"] or out["about"]) and not late: f.write_text(json.dumps(out), encoding="utf-8")
        ev.out = out
        return out
    finally:
        ev.set()
        with _GL: _GJ.pop(key, None)

def _lyrics(pick=None):
    m = S["meta"]
    if not m: return {"synced": [], "plain": "", "key": "", "offset": 0, "lead": 0.1, "approx": False}
    key = S["key"]; f = _ly_file(key)
    ev = JOB.get(key)
    if ev and not f.exists(): ev.wait(9)             # already being fetched: just wait for that one
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if data is None:
        data = fetch_lyrics(m)
        if data["cands"]: (LY / f"{key}.curve.json").unlink(missing_ok=True); (LY / f"{key}.heard.json").unlink(missing_ok=True); f.write_text(json.dumps(data), encoding="utf-8")
    cs = data["cands"]
    if cs and pick is not None:                         # "other version" button: next synced version, remembered for this song
        data["pick"] = int(pick) % len(cs); f.write_text(json.dumps(data), encoding="utf-8")
        (LY / f"{key}.heard.json").unlink(missing_ok=True); S["curve"] = (key, [])      # the readings belonged to the lines of the other version
    c = cs[data["pick"]] if cs else {}
    cfg = sync_api.read()
    wm = c.get("wm") or {}
    sy = []
    for t, x in _syn(c, m):
        w = wm.get(str(round(t * 1000)))
        sy.append([t, x, w] if w and len(w) == len(x.split()) else [t, x])
    return {"synced": sy, "src": c.get("src", ""), "words": bool(wm), "plain": c.get("plain", ""), "approx": bool(c) and c["diff"] > 2, "diff": c.get("diff", 0),
            "ver": data["pick"] + 1, "vers": len(cs), "key": key, "offset": 0, "curve": _curve(key), "lead": cfg.get("lyricLead", 0.1)}

DEV = {"t": 0, "n": "", "busy": False}
async def _debug():
    """Every media player Windows knows about, and whether the Music page accepts it (for the 'Test all features' button)."""
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    if "m" not in _M: _M["m"] = await M.request_async()
    names = {4: "playing", 5: "paused", 3: "stopped", 2: "changing", 1: "opened", 0: "closed"}
    try: tabs = await asyncio.get_running_loop().run_in_executor(None, _tab_names)
    except Exception as e: tabs = []
    return {"browser_tabs": len(tabs), "youtube_music_open": any("youtube music" in x.lower() for x in tabs),
            "sessions": [{"app": x.source_app_user_model_id, "state": names.get(int(x.get_playback_info().playback_status), "?"), "accepted": await _is_music(x)} for x in _M["m"].get_sessions()],
            "tab_check": {a: {k: v[k] for k in ("ok", "tries", "tabs", "err")} for a, v in VID.items()}}

def _bluetooth(name):
    """Is this output a Bluetooth one? Windows notes for every output what it hangs on. None: not found.
    Windows shows "Headphones (3- Name)" but stores the card without the "3- "; the same name can also be there for an output that is not connected."""
    name = re.sub(r"\((\d+- )", "(", name)
    try:
        import winreg as w
        root = w.OpenKey(w.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render", 0, w.KEY_READ | w.KEY_WOW64_64KEY)
        for i in range(w.QueryInfoKey(root)[0]):
            try:
                with w.OpenKey(root, w.EnumKey(root, i), 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                    if w.QueryValueEx(k, "DeviceState")[0] & 0xF != 1: continue
                with w.OpenKey(root, w.EnumKey(root, i) + r"\Properties", 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                    card = w.QueryValueEx(k, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")[0]; kind = w.QueryValueEx(k, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")[0]
                    if name == re.sub(r"\((\d+- )", "(", f"{kind} ({card})"): return str(w.QueryValueEx(k, "{a45c254e-df1c-4efd-8020-67d146a850e0},24")[0]).upper().startswith("BTH")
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

def handle(h, method):
    S["srv"] = h.server
    r = urllib.parse.urlparse(h.path).path.rsplit("/", 1)[-1]
    try:
        if method == "GET":
            if r == "now":
                d = run(_now()); d["dev"] = _dev(); d["bt"] = DEV.get("bt")
                return h.send(json.dumps(d))
            if r == "debug": return h.send(json.dumps(run(_debug())))
            if r == "listen":
                import listen_sync as L
                return h.send(json.dumps({"status": L.ST["msg"] or "idle", "busy": L.ST["busy"], "pip_started": bool(L.ST["pip"]), "model_ready": bool(L.ST["model"]), "selftest": L.selftest()}))
            if r == "vibe": return h.send(json.dumps(genre(S["meta"]) if S["meta"] else {"genre": ""}))
            if r == "lyrics":
                pk = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("pick")
                return h.send(json.dumps(lyrics(pk[0] if pk else None)))
            if r == "art":
                b = S["art"]
                q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query); same = b and q.get("k") == [S["id"]] and q.get("v") == [str(S["artv"])]      # the cover of the song that was asked for: the phone may keep it for a while
                return h.send(b, "image/png" if b[:4] == b"\x89PNG" else "image/webp" if b[8:12] == b"WEBP" else "image/jpeg", cache="private, max-age=600" if same else "no-store")
            if r == "level":
                import audio_api
                return h.send(json.dumps(audio_api.level()))
            return h.send('{"error":"not found"}', code=404)
        d = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))))
        run(_ctl(d["cmd"], d.get("value")))
        h.send('{"ok":true}')
    except Exception as e:
        h.send(json.dumps({"error": f"{e} (pip install winsdk pyautogui)"}), code=500)
