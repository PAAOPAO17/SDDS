"""The USB phone's whole storage and its SD card, for Master Control on the other phone: look around, find, view and download. Reads only, changes nothing.
GET /api/x/drive?act=list&path=DCIM          the folder: {"path", "items": [{"n": name, "d": folder?, "s": bytes, "t": seconds}]}. At the top also "free", "total", "sd"
GET /api/x/drive?act=find&path=DCIM&q=text   files and folders with that in their name (the first 300)
GET /api/x/drive?act=media&kind=photo|video  the newest photos or videos of the phone and its SD card
GET /api/x/drive?act=thumb&path=..&m=..[&sharp=1]   small picture of a photo or video (without sharp: the one inside the photo, if it has one)
GET /api/x/drive?act=file&path=..[&view=1]   the file itself (view=1: photos, videos and sound open in the page). Can continue a stopped download
GET /api/x/drive?act=zip&path=DCIM/x.zip&n=Camera&n=a.jpg    those things from the folder DCIM in one zip (no n = everything in it)
A path that starts with @sd is on the SD card."""
import hashlib, io, json, mimetypes, os, posixpath, re, shutil, socket, struct, subprocess, tarfile, tempfile, threading, time, zipfile
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
import files_api as F

TOP = "/sdcard"
VIEW = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "video/", "audio/")     # never pages or drawings: those could run code
MIME = {"apk": "application/vnd.android.package-archive", "webp": "image/webp", "heic": "image/heic", "mkv": "video/x-matroska", "m4a": "audio/mp4", "flac": "audio/flac", "ogg": "audio/ogg", "opus": "audio/ogg", "js": "text/javascript"}
KIND = {"photo": ("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic"), "video": ("mp4", "mkv", "webm", "mov", "m4v", "3gp")}
q = F.q
MEM = F.__dict__.setdefault("_drive", {"gate": threading.Semaphore(3), "sd": {}, "pick": {}})        # this file is read again for every call, files_api is not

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

def find(dev, rel, text):
    text = text.strip()
    if not text: return {"path": rel, "items": []}
    pat = "*" + re.sub(r"([*?\[\]\\])", r"\\\1", text) + "*"; found = []
    for p, pre in _roots(dev, rel):
        out = _sh(dev, f"cd {q(p)} && find . -mindepth 1 {SKIP} -iname {q(pat)} -print 2>/dev/null | head -n 300 | tr '\\n' '\\0' | xargs -0 -r stat -c '%f|%s|%Y|%n' 2>/dev/null")
        found += [item(pre + n[2:], d, s, t) for n, d, s, t in rows(out)]
    return {"path": full(dev, rel)[1], "items": found[:300]}

def media(dev, kind):
    if kind not in KIND: raise Bad("missing")
    names = " -o ".join(f"-iname '*.{e}'" for e in KIND[kind]); found = []
    for p, pre in _roots(dev, ""):
        found += [item(pre + n[2:], d, s, t) for n, d, s, t in rows(_sh(dev, f"cd {q(p)} && find . -mindepth 1 {SKIP} -type f \\( {names} \\) {STAT} 2>/dev/null"))]
    found.sort(key=lambda i: -i["t"])
    return {"path": "", "items": found[:3000], "all": len(found)}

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

def thumb(h, rel, m, sharp):
    p = "/" + posixpath.normpath("/" + rel).lstrip("/"); key = hashlib.md5(("drive2" + p + "|" + m).encode()).hexdigest()
    fine, quick, none = F.CACHE / (key + ".jpg"), F.CACHE / (key + "q.jpg"), F.CACHE / (key + ".none")
    f = fine if sharp or fine.exists() or not quick.exists() else quick
    if none.exists(): raise Bad("missing")
    if not f.exists():
        dev = device()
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
    b = f.read_bytes()
    h.send_response(200); h.send_header("Content-Type", "image/jpeg"); h.send_header("Content-Length", str(len(b))); h.send_header("Cache-Control", "private, max-age=604800"); h.end_headers(); h.wfile.write(b)

def handle(h, method):
    host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
    if method != "GET" or host not in ("localhost", "127.0.0.1") or h.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
        return h.send('{"error":"refused"}', code=403)          # another website open on this PC
    a = parse_qs(urlsplit(h.path).query); h.q = {k: v[0] for k, v in a.items()}
    act, rel = h.q.get("act", "list"), h.q.get("path", "")
    try:
        if act == "thumb": return thumb(h, rel, h.q.get("m", ""), h.q.get("sharp") == "1")
        dev = device()
        if act == "list": return h.send(json.dumps(listing(dev, rel)))
        if act == "find": return h.send(json.dumps(find(dev, rel, h.q.get("q", ""))))
        if act == "media": return h.send(json.dumps(media(dev, h.q.get("kind", ""))))
        if act == "file": return send_file(h, dev, rel, h.q.get("view") == "1")
        if act == "zip": return send_zip(h, dev, rel, a.get("n", []))
        h.send('{"error":"missing"}', code=404)
    except Bad as e: h.send(json.dumps({"error": str(e)}), code=404 if str(e) == "missing" else 400 if str(e) == "many" else 503)
    except (TimeoutError, subprocess.TimeoutExpired):
        if act in ("file", "zip"): h.close_connection = True            # the answer had started
        else: h.send('{"error":"slow"}', code=504)
    except OSError:
        h.close_connection = True           # the other phone hung up, or a picture that can't be read
        if act == "thumb":
            try: h.send('{"error":"missing"}', code=404)
            except OSError: pass
