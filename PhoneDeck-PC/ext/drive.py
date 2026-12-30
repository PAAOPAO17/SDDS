"""The USB phone's whole storage and its SD card, for Master Control on the other phone: look around, find, view, download, and add files.
Nothing on the phone is ever replaced or removed: a file with a name that is taken gets a number behind it.
GET /api/x/drive?act=list&path=DCIM          the folder: {"path", "items": [{"n": name, "d": folder?, "s": bytes, "t": seconds}]}. At the top also "free", "total", "sd"
GET /api/x/drive?act=find&path=DCIM&q=text   files and folders with that in their name (the first 300)
GET /api/x/drive?act=media&kind=photo|video  the newest photos or videos of the phone and its SD card
     list and media also take: &was=1  what was there last time, at once (of a long list the first 300: "part"), &sig=.. answers {"same": true} when nothing changed
GET /api/x/drive?act=look&path=..&m=..       a photo made to fit a phone's screen, instead of the whole file
GET /api/x/drive?act=thumb&path=..&m=..[&sharp=1]   small picture of a photo or video (without sharp: the one inside the photo, if it has one)
GET /api/x/drive?act=file&path=..[&view=1]   the file itself (view=1: photos, videos and sound open in the page). Can continue a stopped download
GET /api/x/drive?act=zip&path=DCIM/x.zip&n=Camera&n=a.jpg    those things from the folder DCIM in one zip (no n = everything in it)
GET /api/x/drive?act=room&path=Download&s=..  can that many bytes be put there? {"ok": true, "free": bytes}
GET /api/x/drive?act=part&id=..&run=..        how much of that upload is here already: {"at": bytes}, or the answer below when it is finished
POST /api/x/drive?act=part&path=Download&n=a.jpg&s=bytes&t=seconds&id=..&run=..&at=bytes   the file from there on. It is collected on the PC, so an
     upload that was cut off goes on where it stopped. With the last byte it becomes a new file in that folder: {"ok": true, "n": the name it got}
     POST act=drop&id=..  = stopped: forget it
     Asked again with the same id and run (the answer got lost on the way): the same answer, and no second file
A path that starts with @sd is on the SD card."""
import hashlib, io, json, mimetypes, os, posixpath, re, secrets, shutil, socket, struct, subprocess, tarfile, tempfile, threading, time, zipfile
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
import files_api as F

TOP = "/sdcard"
VIEW = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "video/", "audio/")     # never pages or drawings: those could run code
MIME = {"apk": "application/vnd.android.package-archive", "webp": "image/webp", "heic": "image/heic", "mkv": "video/x-matroska", "m4a": "audio/mp4", "flac": "audio/flac", "ogg": "audio/ogg", "opus": "audio/ogg", "js": "text/javascript"}
KIND = {"photo": ("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic"), "video": ("mp4", "mkv", "webm", "mov", "m4v", "3gp")}
q = F.q
dumps = lambda j: json.dumps(j, ensure_ascii=False, separators=(",", ":"))
MEM = F.__dict__.setdefault("_drive", {"gate": threading.Semaphore(3), "sd": {}, "pick": {}})        # this file is read again for every call, files_api is not
for k in ("was", "dev", "warm", "all", "put", "scan", "now", "locks"): MEM.setdefault(k, {})
WALK = MEM.setdefault("walk", threading.Lock())

class Bad(Exception): pass

# ---- talking to adb's own server on this PC. Starting adb.exe for every little thing takes 5 to 8 times as long
def _dial(t=30):
    at = ("127.0.0.1", int(os.environ.get("ANDROID_ADB_SERVER_PORT", 5037)))
    try: s = socket.create_connection(at, 3)
    except OSError:                    # not running: adb.exe starts it
        subprocess.run([F.ADB, "start-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=20, creationflags=F.NOWIN)
        try: s = socket.create_connection(at, 3)
        except OSError: raise Bad("unplugged")
    s.settimeout(t); return s

def _exact(s, n):
    b = b""
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x: raise Bad("unplugged")
        b += x
    return b

def _ask(s, what):
    w = what.encode(); s.sendall(b"%04x" % len(w) + w)
    if _exact(s, 4) != b"OKAY": raise Bad("unplugged")

def _open(dev, cmd, t=30):
    """What the command writes, as a socket."""
    if len(cmd.encode()) > 60000: raise Bad("many")
    s = _dial(t)
    try: _ask(s, "host:transport:" + dev); _ask(s, "exec:" + cmd); return s
    except BaseException: s.close(); raise

def _read(dev, cmd, t=60):
    s, out = _open(dev, cmd, t), []
    with s:
        while b := s.recv(1 << 18): out.append(b)
    return b"".join(out)

def _sh(dev, cmd, t=60): return _read(dev, cmd, t).decode("utf-8", "replace")

def device():
    """The phone with the PhoneDeck app, when several are plugged in."""
    t, d = MEM["dev"].get("last", (0, None))
    if d and time.monotonic() - t < 2: return d            # a screen full of pictures asks many times in a row
    d = _device(); MEM["dev"]["last"] = (time.monotonic(), d); return d

def _device():
    with _dial(10) as s: _ask(s, "host:devices"); r = _exact(s, int(_exact(s, 4), 16)).decode("utf-8", "replace")
    ds = re.findall(r"^(\S+)\tdevice\b", r, re.M)
    if not ds: raise Bad("unauthorized" if "\tunauthorized" in r else "unplugged")
    if len(ds) == 1: return ds[0]
    if r not in MEM["pick"]: MEM["pick"] = {r: next((d for d in ds if "package:" in _sh(d, "pm path com.phonedeck.app")), ds[0])}
    return MEM["pick"][r]

def card(dev):
    """The folder of the SD card, or None."""
    t, p = MEM["sd"].get(dev, (0, None))
    if time.monotonic() - t > 60 or not t:
        m = re.search(r"^[0-9A-F]{4}-[0-9A-F]{4}$", _sh(dev, "ls -1 /storage 2>/dev/null"), re.M)
        p = "/storage/" + m[0] if m else None; MEM["sd"][dev] = (time.monotonic(), p)
    return p

def full(dev, rel):
    if "\0" in rel or "\n" in rel: raise Bad("missing")
    rel = posixpath.normpath("/" + rel).lstrip("/")        # blocks ../ escapes
    top, _, rest = rel.partition("/")
    if top == "@sd":
        root = card(dev)
        if not root: raise Bad("missing")
        return (f"{root}/{rest}" if rest else root), rel
    return (f"{TOP}/{rel}" if rel else TOP), rel

def rows(text):
    for line in text.splitlines():
        f = line.split("|", 3)
        if len(f) < 4: continue
        try: mode, size, t = int(f[0], 16), int(f[1]), int(f[2])
        except ValueError: continue
        yield f[3], mode & 0o170000 == 0o040000, size, t

STAT = "-exec stat -c '%f|%s|%Y|%n' {} +"
SKIP = "-name '.?*' -prune -o -path ./Android/data -prune -o -path ./Android/obb -prune -o"
item = lambda n, d, s, t: {"n": n, "d": d, "s": 0 if d else s, "t": t}

def _room(line):
    f = line.split(); ok = len(f) > 3 and f[1].isdigit() and f[3].isdigit()
    return {"total": int(f[1]) * 1024 if ok else 0, "free": int(f[3]) * 1024 if ok else 0}

def listing(dev, rel):
    p, rel = full(dev, rel); sd = card(dev) if not rel else None
    # cd first: /sdcard is a link, and find would not look inside it
    cmd = f"cd {q(p)} 2>/dev/null && echo @ok && find . -mindepth 1 -maxdepth 1 {STAT} 2>/dev/null"
    if not rel: cmd += "; echo; echo @brand $(getprop ro.product.brand); echo @in $(df -k /sdcard | tail -n 1)" + (f"; echo @sd $(df -k {q(sd)} | tail -n 1)" if sd else "")
    out = _sh(dev, cmd)
    if not out.startswith("@ok"): raise Bad("missing")
    r = {"path": rel, "items": [item(n[2:], d, s, t) for n, d, s, t in rows(out) if not n[2:].startswith(".")]}
    if not rel:
        at = lambda k: (re.findall(rf"^@{k} (.*)$", out, re.M) or [""])[-1]
        r.update(_room(at("in")), phone=at("brand").strip().title(), sd=_room(at("sd")) if sd else None)
    return r

def _roots(dev, rel):
    p, rel = full(dev, rel); yield p, ""
    if not rel and card(dev): yield card(dev), "@sd/"

# ---- every file of the phone. Walking through all of it takes the phone seconds, so photos, videos and the search share one walk,
# and what it found is kept (also on the PC's disk, next to the small pictures) for the next time
def _book(dev): return F.CACHE / ("drive-" + hashlib.md5(dev.encode()).hexdigest()[:12] + ".json")

def everything(dev, age=None):
    """[(name, folder?, size, time)], at most `age` seconds old. None = however old it is."""
    def have():
        w = MEM["all"].get(dev)
        return w if w and (age is None or time.time() - w[0] < age) else None
    if dev not in MEM["all"]:
        try: t, l = json.loads(_book(dev).read_text(encoding="utf-8")); MEM["all"][dev] = (t, [tuple(i) for i in l])
        except (OSError, ValueError): pass
    if w := have(): return w[1]
    with WALK:
        if w := have(): return w[1]                      # someone else just did it
        l = []
        for p, pre in _roots(dev, ""):
            out = _sh(dev, f"cd {q(p)} && find . -mindepth 1 {SKIP} {STAT} 2>/dev/null; echo; echo @end")
            if not out.rstrip().endswith("@end"): raise Bad("unplugged")       # cut off half way
            l += [(pre + n[2:], d, s, t) for n, d, s, t in rows(out)]
        old = MEM["all"].get(dev); MEM["all"][dev] = (time.time(), l)
        if not old or old[1] != l:
            try: f = _book(dev); t = f.with_suffix(".tmp"); t.write_text(dumps([time.time(), l]), encoding="utf-8"); os.replace(t, f)
            except OSError: pass
        return l

def find(dev, rel, text):
    text = text.strip().lower(); rel = full(dev, rel)[1]; pre = rel + "/" if rel else ""
    if not text: return {"path": rel, "items": []}
    found = [i for i in everything(dev) if text in i[0].rsplit("/", 1)[-1].lower() and i[0].startswith(pre)]
    warm(dev, 60)                          # new files are there for the next search
    found.sort(key=lambda i: -i[3])
    return {"path": rel, "items": [item(n[len(pre):], d, s, t) for n, d, s, t in found[:300]], "all": len(found)}

def media(dev, kind, age=60):
    if kind not in KIND: raise Bad("missing")
    l = [i for i in everything(dev, age) if not i[1] and i[0].rsplit(".", 1)[-1].lower() in KIND[kind]]
    l.sort(key=lambda i: (-i[3], i[0]))
    return keep(dev, "media", kind, {"path": "", "items": [item(*i) for i in l[:20000]], "all": len(l)})

# ---- what was there last time
def keep(dev, act, what, j):
    j["sig"] = hashlib.md5(dumps([j["items"], j.get("free", 0) >> 20]).encode()).hexdigest()[:12]
    w = MEM["was"]; w.pop((dev, act, what), None); w[dev, act, what] = j
    while len(w) > 60:
        try: del w[next(iter(w))]
        except (KeyError, RuntimeError, StopIteration): break
    return j

def answer(h, dev, act, what, fresh):
    j = MEM["was"].get((dev, act, what)) if h.q.get("was") else None
    if not j and act == "media" and h.q.get("was") and what in KIND: j = media(dev, what, None)
    if j:
        n = len(j["items"]); j = {**j, "old": 1, **({"items": j["items"][:300], "part": n} if n > 400 else {})}
        return h.send(dumps(j))
    j = fresh()
    h.send('{"same":true}' if h.q.get("sig") == j["sig"] else dumps(j))

def warm(dev, age=300):
    """Someone is looking at the phone's files: have the list of everything and the newest pictures ready before they are asked for."""
    w = MEM["warm"]
    if w.get(dev) == "busy" or time.time() - MEM["all"].get(dev, (0,))[0] < age: return
    w[dev] = "busy"
    def go():
        try:
            time.sleep(.3); everything(dev, age)
            for i in media(dev, "photo", None)["items"][:48]:
                try: small(dev, i["n"], f"{i['t']}-{i['s']}", False); time.sleep(.03)
                except Exception as e:
                    if str(e) == "unplugged": break
        except Exception: pass
        finally: w.pop(dev, None)
    threading.Thread(target=go, daemon=True).start()

def mime(name): return MIME.get(name.rsplit(".", 1)[-1].lower()) or mimetypes.guess_type(name)[0] or "application/octet-stream"

def _attach(name): return "attachment; filename=\"" + re.sub(r'[^ -~]|["\\%]', "_", name) + "\"; filename*=UTF-8''" + quote(name, safe="")

def _copy(s, out, left):
    with s:                       # closing it stops the command on the phone: the other phone may have stopped the download
        while left > 0 and (b := s.recv(min(left, 1 << 18))): out(b); left -= len(b)
    if left: raise OSError("cut off")

def send_file(h, dev, rel, view):
    p, rel = full(dev, rel)
    r = next(rows(_sh(dev, f"stat -c '%f|%s|%Y|%n' {q(p)} 2>/dev/null")), None)
    if not r or r[1]: raise Bad("missing")
    size, tag, ct = r[2], f'"{r[3]:x}-{r[2]:x}"', mime(p)
    a, b, part = 0, size - 1, False
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", h.headers.get("Range") or "")
    if m and (m[1] or m[2]) and h.headers.get("If-Range", tag) == tag:
        if m[1]: a, b = int(m[1]), min(int(m[2] or b), size - 1)
        else: a = max(0, size - int(m[2]))
        part = True
        if a > b or a >= size:
            h.send_response(416); h.send_header("Content-Range", f"bytes */{size}"); h.send_header("Content-Length", "0"); return h.end_headers()
    h.send_response(206 if part else 200)
    h.send_header("Content-Type", ct); h.send_header("Content-Length", str(b - a + 1)); h.send_header("Accept-Ranges", "bytes"); h.send_header("ETag", tag)
    if part: h.send_header("Content-Range", f"bytes {a}-{b}/{size}")
    if not (view and ct.startswith(VIEW)): h.send_header("Content-Disposition", _attach(posixpath.basename(p)))
    h.send_header("X-Content-Type-Options", "nosniff"); h.send_header("Cache-Control", "no-store"); h.end_headers()
    if size: _copy(_open(dev, f"dd if={q(p)} bs=65536 iflag=skip_bytes skip={a} 2>/dev/null" if a else f"cat {q(p)}"), h.wfile.write, b - a + 1)

def send_zip(h, dev, rel, names):
    p, rel = full(dev, posixpath.dirname(rel.strip("/"))); title = posixpath.basename(h.q["path"])
    if any(not n or n.startswith("/") or "\n" in n or "\0" in n or posixpath.normpath(n).split("/")[0] in (".", "..") for n in names): raise Bad("missing")
    what = " ".join(q("./" + n) for n in names) or "."
    pr = _open(dev, f"tar -C {q(p)} -cf - {what} 2>/dev/null", 120); src = pr.makefile("rb", 1 << 18)
    try:
        tar = tarfile.open(fileobj=src, mode="r|", bufsize=1 << 16)
        first = tar.next()
        if first is None: raise tarfile.ReadError
    except tarfile.TarError: src.close(); pr.close(); raise Bad("missing")
    h.send_response(200); h.send_header("Content-Type", "application/zip"); h.send_header("Content-Disposition", _attach(title)); h.send_header("Cache-Control", "no-store"); h.end_headers()
    class Out:
        write = staticmethod(lambda b: (h.wfile.write(b), len(b))[1])
        flush = staticmethod(lambda: None)
    z = zipfile.ZipFile(Out, "w")                  # not packed smaller: photos and videos already are, and it stays fast
    try:
        t = first
        while t is not None:
            n = posixpath.normpath(t.name)
            if n != ".":
                i = zipfile.ZipInfo(n + ("/" if t.isdir() else ""), max(time.localtime(t.mtime)[:6], (1980, 1, 1, 0, 0, 0)))
                if t.isdir(): i.external_attr = 0x10; z.writestr(i, b"")
                elif t.isreg():
                    i.file_size = t.size
                    with z.open(i, "w") as o: shutil.copyfileobj(tar.extractfile(t), o, 1 << 16)
            t = tar.next()
        z.close()
    except Exception:                  # unplugged or stopped half way: no ending is written, so the zip can't pass for a whole one
        z.fp = None; h.close_connection = True
    finally: src.close(); pr.close()

# ---- putting a file on the phone
MAKE = ("PhoneDeck/From 4a", "Download", "Pictures", "Movies")          # made when the phone doesn't have them

def _spot(dev, rel, size):
    """The folder and its free bytes, after checking that the file can go there."""
    p, rel = full(dev, rel)
    out = _sh(dev, (f"mkdir -p {q(p)} 2>/dev/null; " if rel in MAKE else "") + f"cd {q(p)} 2>/dev/null && echo @ok && [ -w . ] && echo @w; df -k {q(p)} 2>/dev/null | tail -n 1")
    if not out.startswith("@ok"): raise Bad("missing")
    if "@w" not in out: raise Bad("nowrite")
    free = _room(out.strip().splitlines()[-1])["free"]
    if free and size + (20 << 20) > free: raise Bad("full")          # a phone without any room left stops working well
    return p, rel, free

def _name(n):
    """A name that the phone's storage and an SD card both take."""
    n = re.sub(r'[\x00-\x1f\x7f/\\\\:*?"<>|]', "_", n.encode("utf-8", "ignore").decode()).strip().lstrip(".").rstrip(". ") or "file"
    a, dot, e = n.rpartition(".")
    if not dot or len(e) > 12: a, e = n, ""
    else: e = "." + e
    while len((a + e).encode()) > 200: a = a[:-1]
    return a, e

def _scan(dev):
    """Tell the phone's gallery and music apps about the new files, all of a row at once."""
    def go():
        while True:
            time.sleep(2); l = MEM["scan"].get(dev, [])
            if len(l) == n[0]: break
            n[0] = len(l)
        l = MEM["scan"].pop(dev, [])
        for k in range(0, len(l), 100):
            try: _sh(dev, "; ".join(f"content call --uri content://media --method scan_file --arg {q(p)} >/dev/null 2>&1 || am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d {q('file://' + quote(p))} >/dev/null 2>&1" for p in l[k:k + 100]), 300)
            except (Bad, OSError): pass
    n = [0]; threading.Thread(target=go, daemon=True).start()

# An upload is collected here first: a phone that goes to sleep or loses its connection continues where it stopped
UP = F.CACHE / "uploads"

def _key(a):
    k = re.sub(r"[^a-z0-9]", "", a.get("id", ""))[:40]
    if len(k) < 8: raise Bad("cut")
    return k, UP / (k + ".part")

def _here(f):
    try: return f.stat().st_size
    except OSError: return 0

def _tidy():
    for f in UP.glob("*.part"):
        try:
            if time.time() - f.stat().st_mtime > 2 * 86400: f.unlink()
        except OSError: pass

def part(h, dev, a):
    try: size, t, at = int(a.get("s", "")), int(a.get("t") or 0), int(a.get("at") or 0)
    except ValueError: raise Bad("missing")
    h.left = left = int(h.headers.get("Content-Length") or -1); key, f = _key(a); run = key + a.get("run", "")[:20]
    if left < 0 or at < 0 or at + left > size: raise Bad("cut")
    old = MEM["put"].get(run)
    if old: _drain(h, left); return h.send(dumps(old))
    p, rel, _ = _spot(dev, a.get("path", ""), size); UP.mkdir(parents=True, exist_ok=True)
    if at == 0: _tidy()
    if shutil.disk_usage(UP).free < size - at + (2 << 30): raise Bad("pcfull")
    me = MEM["now"][key] = object()                          # the newest call goes on; one that still waits for a phone that went away stops
    lock = MEM["locks"].setdefault(key, threading.Lock())
    if _here(f) != at: _drain(h, left); return h.send(dumps({"at": _here(f)}))
    h.connection.settimeout(60)
    while left:
        b = h.rfile.read1(min(left, 1 << 18))
        if not b: raise Bad("cut")
        with lock:
            if MEM["now"].get(key) is not me or _here(f) != at: raise Bad("cut")
            with f.open("ab") as o: o.write(b)
            at += len(b)
        left -= len(b); h.left = left
    if at < size: return h.send(dumps({"at": at}))
    with lock:                                                # asked twice for the end of it: the second one waits and gets the same answer
        r = MEM["put"].get(run)
        if not r:
            if not size: f.write_bytes(b"")
            elif _here(f) != size: raise Bad("cut")
            r = _place(dev, p, rel, a.get("n", ""), f, size, t, lambda: MEM["now"].get(key)); MEM["put"][run] = r
            while len(MEM["put"]) > 500: MEM["put"].pop(next(iter(MEM["put"])), None)
            try: f.unlink()
            except OSError: pass
    MEM["now"].pop(key, None); h.send(dumps(r))

def drop(h, a):
    """Stopped: what was collected isn't needed."""
    key, f = _key(a); MEM["now"].pop(key, None)
    with MEM["locks"].setdefault(key, threading.Lock()):
        try: f.unlink()
        except OSError: pass
    h.send('{"ok":true}')

def _place(dev, p, rel, n, f, size, t, wanted):
    """From the PC onto the phone, as a new file."""
    base, ext = _name(n); tmp = f"{p}/.mcup-{secrets.token_hex(6)}"; done = False
    if not 0 < t < time.time() + 86400 or t > 0xffffffff: t = int(time.time())
    try:
        with _dial(90) as s, f.open("rb") as o:
            _ask(s, "host:transport:" + dev); _ask(s, "sync:"); w = f"{tmp},{0o100664}".encode(); s.sendall(b"SEND" + struct.pack("<I", len(w)) + w)
            try:
                while b := o.read(65536):
                    if not wanted(): raise Bad("cut")               # stopped
                    s.sendall(b"DATA" + struct.pack("<I", len(b)) + b)
                s.sendall(b"DONE" + struct.pack("<I", t))
            except (BrokenPipeError, ConnectionResetError): pass       # the phone gave up: it says why
            try: k = _exact(s, 8)
            except OSError: raise Bad("unplugged")
            if k[:4] != b"OKAY":
                why = _exact(s, min(400, struct.unpack("<I", k[4:])[0])).decode("utf-8", "replace") if k[:4] == b"FAIL" else ""
                raise Bad("full" if "space" in why else "nowrite")
        # whole? then it gets its name, without ever taking the place of another file
        out = _sh(dev, f"cd {q(p)} && [ \"$(stat -c %s {q(tmp)})\" = {size} ] && {{ b={q(base)}; e={q(ext)}; f=\"$b$e\"; i=1; while [ $i -lt 1000 ]; do if [ ! -e \"$f\" ]; then mv -n {q(tmp)} \"$f\"; [ -e {q(tmp)} ] || {{ echo \"@ok$f\"; break; }}; fi; f=\"$b ($i)$e\"; i=$((i+1)); done; }}; find . -maxdepth 1 -name '.mcup-*' -mmin +120 -exec rm -f {{}} + 2>/dev/null")
        m = re.search(r"^@ok(.+)$", out, re.M)
        if not m: raise Bad("nowrite")
        done = True; name = m[1].rstrip("\r")
    finally:
        if not done:
            try: _sh(dev, f"rm -f {q(tmp)}", 10)
            except (Bad, OSError): pass
    w = MEM["all"].get(dev)
    if w: MEM["all"][dev] = (w[0], w[1] + [((rel + "/" if rel else "") + name, False, size, t)])          # Photos and the search know it at once
    l = MEM["scan"].setdefault(dev, []); l.append(f"{p}/{name}")
    if len(l) == 1: _scan(dev)
    return {"ok": True, "n": name}

def _drain(h, left):
    """Take in the rest of what was sent, or the other side can't read the answer. Not for a large file: that one is cut off."""
    if left > 8 << 20: h.close_connection = True; return
    try:
        h.connection.settimeout(20)
        while left > 0 and (b := h.rfile.read(min(left, 65536))): left -= len(b)
    except OSError: pass

# ---- small pictures
def _part(dev, p, a, n): return _read(dev, f"dd if={q(p)} bs=65536 iflag=skip_bytes skip={a} 2>/dev/null | head -c {n}" if a else f"head -c {n} {q(p)} 2>/dev/null")

def _inside(head):
    """The small picture that cameras put inside a photo: only the first part of the file is needed."""
    from PIL import Image
    with Image.open(io.BytesIO(head)) as im:
        raw, turn, shape = im.info["exif"][6:], im.getexif().get(0x0112, 1), im.size
    e = "<" if raw[:2] == b"II" else ">"
    ifd = struct.unpack(e + "I", raw[4:8])[0]; ifd += 2 + 12 * struct.unpack(e + "H", raw[ifd:ifd + 2])[0]; ifd = struct.unpack(e + "I", raw[ifd:ifd + 4])[0]
    tags = {}
    if ifd:
        for k in range(struct.unpack(e + "H", raw[ifd:ifd + 2])[0]):
            o = ifd + 2 + 12 * k; tag, kind = struct.unpack(e + "HH", raw[o:o + 4]); tags[tag] = struct.unpack(e + ("H" if kind == 3 else "I"), raw[o + 8:o + (10 if kind == 3 else 12)])[0]
    im = Image.open(io.BytesIO(raw[tags[0x201]:tags[0x201] + tags[0x202]])); im.load()
    if abs(im.width / im.height - shape[0] / shape[1]) > .03:            # black bars around it
        w, h = min(im.width, im.height * shape[0] / shape[1]), min(im.height, im.width * shape[1] / shape[0]); im = im.crop((round((im.width - w) / 2), round((im.height - h) / 2), round((im.width + w) / 2), round((im.height + h) / 2)))
    how = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_270, 8: Image.Transpose.ROTATE_90}.get(turn)
    return im.transpose(how) if how is not None else im

def _photo(data):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im: im.draft("RGB", (720, 720)); im = ImageOps.exif_transpose(im); im.thumbnail((400, 400)); return im.convert("RGB")

def _short(dev, p, size, WANT):
    """The start of a video as a small file of its own: enough for its first pictures, without reading all of it."""
    head = _part(dev, p, 0, min(size, WANT)); at = 0; moov = False
    if len(head) < min(size, WANT): raise TimeoutError                # the cable came loose: not the video's fault
    while at + 16 <= len(head) and head[4:8] == b"ftyp":
        n, kind, hl = struct.unpack(">I", head[at:at + 4])[0], head[at + 4:at + 8], 8
        if n == 1: n, hl = struct.unpack(">Q", head[at + 8:at + 16])[0], 16
        if n == 0: n = size - at
        if n < 8: break
        moov = moov or kind == b"moov"
        if kind == b"mdat":
            body = head[at + hl:]
            if len(body) >= n - hl and moov: return head
            cut = head[:at] + (struct.pack(">I4s", len(body) + 8, b"mdat") if hl == 8 else struct.pack(">I4sQ", 1, b"mdat", len(body) + 16)) + body
            if moov: return cut
            end = at + n                    # its table of contents comes after the pictures
            return cut + _part(dev, p, end, min(size - end, 24 << 20)) if 0 < size - end else cut
        at += n
        if kind == b"moov" and at + 16 > len(head):          # a long table of contents at the start
            return _part(dev, p, 0, min(size, at + WANT))
    return head

def _video(dev, p, size, want=700 << 10):
    import cv2
    from PIL import Image
    d = Path(tempfile.mkdtemp())
    try:
        f = d / ("v" + posixpath.splitext(p)[1]); f.write_bytes(_short(dev, p, size, want)); v = cv2.VideoCapture(str(f)); best = None
        try:
            for _ in range(30):                  # not a black one, when there is another
                ok, im = v.read()
                if not ok: break
                light = float(im[::16, ::16].mean())
                if best is None or light > best[0] + 4: best = light, im
                if light > 24: break
        finally: v.release()
    finally: shutil.rmtree(d, ignore_errors=True)
    if best is None:
        if want < 4 << 20 and size > want: return _video(dev, p, size, 4 << 20)          # its first picture is a big one
        raise Bad("missing")
    im = Image.fromarray(cv2.cvtColor(best[1], cv2.COLOR_BGR2RGB)); im.thumbnail((400, 400)); return im

def look(h, dev, rel):
    """The photo at the size of a phone's screen: a tenth of what the whole file would send."""
    from PIL import Image, ImageOps
    p, _ = full(dev, rel)
    with MEM["gate"]: data = _read(dev, f"cat {q(p)} 2>/dev/null")
    if not data: raise Bad("missing")
    with Image.open(io.BytesIO(data)) as im:
        if getattr(im, "is_animated", False) or im.format not in ("JPEG", "PNG", "WEBP"): raise Bad("missing")
        im.draft("RGB", (2400, 2400)); im = ImageOps.exif_transpose(im); im.thumbnail((2400, 2400), Image.Resampling.BILINEAR)
        if im.mode in ("RGBA", "LA", "P"): im = im.convert("RGBA"); bg = Image.new("RGB", im.size); bg.paste(im, mask=im.getchannel("A")); im = bg
        o = io.BytesIO(); im.convert("RGB").save(o, "JPEG", quality=84)
    b = o.getvalue(); h.send_response(200); h.send_header("Content-Type", "image/jpeg"); h.send_header("Content-Length", str(len(b))); h.send_header("Cache-Control", "private, max-age=86400, immutable"); h.end_headers(); h.wfile.write(b)

def small(dev, rel, m, sharp):
    """The file with the small picture, made first if it isn't there."""
    p = "/" + posixpath.normpath("/" + rel).lstrip("/"); key = hashlib.md5(("drive2" + p + "|" + m).encode()).hexdigest()
    fine, quick, none = F.CACHE / (key + ".jpg"), F.CACHE / (key + "q.jpg"), F.CACHE / (key + ".none")
    f = fine if sharp or fine.exists() or not quick.exists() else quick
    if none.exists(): raise Bad("missing")
    if not f.exists():
        dev = dev or device()
        with MEM["gate"]:                      # a folder full of photos must not hold up the deck
            p, _ = full(dev, rel); ext = p.rsplit(".", 1)[-1].lower(); im = None
            try:
                if ext in KIND["video"]:
                    r = next(rows(_sh(dev, f"stat -c '%f|%s|%Y|%n' {q(p)} 2>/dev/null")), None)
                    if not r: raise Bad("missing")
                    im = _video(dev, p, r[2])
                else:
                    if not sharp and ext in ("jpg", "jpeg"):
                        try: im = _inside(_part(dev, p, 0, 1 << 17)); f = quick
                        except (Bad, OSError) as e:
                            if isinstance(e, (Bad, ConnectionError, TimeoutError)): raise
                        except (KeyError, IndexError, ValueError, struct.error, SyntaxError, ZeroDivisionError): pass          # it has none
                    if im is None: im = _photo(_read(dev, f"cat {q(p)} 2>/dev/null")); f = fine
            except (ConnectionError, TimeoutError, Bad) as e:
                if ext not in KIND["video"] or str(e) != "missing": raise
                none.write_bytes(b""); raise                                                                       # don't try again each time the folder opens
            t = f.with_suffix(f".{threading.get_ident()}.tmp"); im.convert("RGB").save(t, "JPEG", quality=80); os.replace(t, f)
    return f

def thumb(h, rel, m, sharp):
    b = small(None, rel, m, sharp).read_bytes()
    h.send_response(200); h.send_header("Content-Type", "image/jpeg"); h.send_header("Content-Length", str(len(b))); h.send_header("Cache-Control", "private, max-age=604800, immutable"); h.end_headers(); h.wfile.write(b)

def handle(h, method):
    host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
    if host not in ("localhost", "127.0.0.1") or h.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none") or method not in ("GET", "POST") or method == "POST" and (urlsplit(h.headers.get("Origin") or "http://localhost").hostname not in ("localhost", "127.0.0.1")):
        return h.send('{"error":"refused"}', code=403)          # another website open on this PC
    a = parse_qs(urlsplit(h.path).query); h.q = {k: v[0] for k, v in a.items()}
    act, rel = h.q.get("act", "list"), h.q.get("path", "")
    if method == "POST" and act not in ("part", "drop"): return h.send('{"error":"refused"}', code=403)
    try:
        if act == "drop" and method == "POST": return drop(h, h.q)
        if act == "part":
            if method == "GET": k, f = _key(h.q); return h.send(dumps(MEM["put"].get(k + h.q.get("run", "")[:20]) or {"at": _here(f)}))
            try: return part(h, device(), h.q)
            except Bad as e: _drain(h, 0 if str(e) == "cut" else getattr(h, "left", int(h.headers.get("Content-Length") or 0))); raise
        if act == "room": return h.send(dumps({"ok": True, "free": _spot(device(), rel, int(h.q.get("s") or 0))[2]}))
        if act == "thumb": return thumb(h, rel, h.q.get("m", ""), h.q.get("sharp") == "1")
        dev = device()
        if act == "list":
            if not rel.strip("/"): warm(dev)
            return answer(h, dev, act, posixpath.normpath("/" + rel), lambda: keep(dev, act, posixpath.normpath("/" + rel), listing(dev, rel)))
        if act == "find": return h.send(dumps(find(dev, rel, h.q.get("q", ""))))
        if act == "media": return answer(h, dev, act, h.q.get("kind", ""), lambda: media(dev, h.q.get("kind", "")))
        if act == "look": return look(h, dev, rel)
        if act == "file": return send_file(h, dev, rel, h.q.get("view") == "1")
        if act == "zip": return send_zip(h, dev, rel, a.get("n", []))
        h.send('{"error":"missing"}', code=404)
    except Bad as e: h.send(json.dumps({"error": str(e)}), code={"missing": 404, "many": 400, "cut": 400, "nowrite": 403, "full": 507, "pcfull": 507}.get(str(e), 503))
    except (TimeoutError, subprocess.TimeoutExpired):
        if act in ("file", "zip"): h.close_connection = True            # the answer had started
        else: h.send('{"error":"slow"}', code=504)
    except OSError:
        h.close_connection = True           # the other phone hung up, or a picture that can't be read
        if act in ("thumb", "look"):
            try: h.send('{"error":"missing"}', code=404)
            except OSError: pass
