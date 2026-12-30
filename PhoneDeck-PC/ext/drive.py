"""The USB phone's whole storage, for Master Control on the other phone: look around, find, view and download. Reads only, changes nothing.
GET /api/x/drive?act=list&path=DCIM          the folder: {"path", "items": [{"n": name, "d": folder?, "s": bytes, "t": seconds}], "free", "total"}
GET /api/x/drive?act=find&path=DCIM&q=text   files and folders with that in their name (the first 300)
GET /api/x/drive?act=thumb&path=..&m=..      small picture
GET /api/x/drive?act=file&path=..[&view=1]   the file itself (view=1: photos, videos and sound open in the page). Can continue a stopped download
GET /api/x/drive?act=zip&path=DCIM/x.zip&n=Camera&n=a.jpg    those things from the folder DCIM in one zip (no n = everything in it)"""
import json, mimetypes, posixpath, re, shutil, subprocess, tarfile, tempfile, threading, time, zipfile
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
import files_api as F

TOP = "/sdcard"
VIEW = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "video/", "audio/")     # never pages or drawings: those could run code
MIME = {"apk": "application/vnd.android.package-archive", "webp": "image/webp", "heic": "image/heic", "mkv": "video/x-matroska", "m4a": "audio/mp4", "flac": "audio/flac", "ogg": "audio/ogg", "opus": "audio/ogg", "js": "text/javascript"}
q = F.q

class Bad(Exception): pass

def device():
    """The phone with the PhoneDeck app, when several are plugged in."""
    r = subprocess.run([F.ADB, "devices"], capture_output=True, timeout=15, creationflags=F.NOWIN).stdout.decode("utf-8", "replace")
    ds = re.findall(r"^(\S+)\tdevice\b", r, re.M)
    if not ds: raise Bad("unauthorized" if "\tunauthorized" in r else "unplugged")
    if len(ds) == 1: return ds[0]
    return next((d for d in ds if "package:" in _sh(d, "pm path com.phonedeck.app")), ds[0])

def _sh(dev, cmd, t=60):
    return subprocess.run([F.ADB, "-s", dev, "shell", cmd], capture_output=True, stdin=subprocess.DEVNULL, timeout=t, creationflags=F.NOWIN).stdout.decode("utf-8", "replace")

def _open(dev, cmd):
    return subprocess.Popen([F.ADB, "-s", dev, "exec-out", cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=F.NOWIN)

def full(rel):
    if "\0" in rel or "\n" in rel: raise Bad("missing")
    rel = posixpath.normpath("/" + rel).lstrip("/")        # blocks ../ escapes
    return (f"{TOP}/{rel}" if rel else TOP), rel

def rows(text):
    for line in text.splitlines():
        f = line.split("|", 3)
        if len(f) < 4: continue
        try: mode, size, t = int(f[0], 16), int(f[1]), int(f[2])
        except ValueError: continue
        yield f[3], mode & 0o170000 == 0o040000, size, t

STAT = "-exec stat -c '%f|%s|%Y|%n' {} +"

def listing(dev, rel):
    p, rel = full(rel)
    # cd first: /sdcard is a link, and find would not look inside it
    out = _sh(dev, f"cd {q(p)} && echo @ok && find . -mindepth 1 -maxdepth 1 {STAT} 2>/dev/null; echo @brand $(getprop ro.product.brand); df -k /sdcard | tail -n 1")
    if "@ok" not in out: raise Bad("missing")
    items = [{"n": n[2:], "d": d, "s": 0 if d else s, "t": t} for n, d, s, t in rows(out) if not n[2:].startswith(".")]
    df = out.splitlines()[-1].split()
    ok = len(df) > 3 and df[1].isdigit() and df[3].isdigit()
    brand = re.search(r"^@brand (\w[\w -]*)", out, re.M)
    return {"path": rel, "items": items, "phone": brand[1].strip().title() if brand else "", "total": int(df[1]) * 1024 if ok else 0, "free": int(df[3]) * 1024 if ok else 0}

def find(dev, rel, text):
    p, rel = full(rel)
    text = text.strip()
    if not text: return {"path": rel, "items": []}
    pat = "*" + re.sub(r"([*?\[\]\\])", r"\\\1", text) + "*"
    out = _sh(dev, f"cd {q(p)} && find . -mindepth 1 -name '.?*' -prune -o -path ./Android/data -prune -o -path ./Android/obb -prune -o -iname {q(pat)} -print 2>/dev/null | head -n 300 | tr '\\n' '\\0' | xargs -0 -r stat -c '%f|%s|%Y|%n' 2>/dev/null")
    return {"path": rel, "items": [{"n": n[2:], "d": d, "s": 0 if d else s, "t": t} for n, d, s, t in rows(out)]}

def mime(name): return MIME.get(name.rsplit(".", 1)[-1].lower()) or mimetypes.guess_type(name)[0] or "application/octet-stream"

def _attach(name): return "attachment; filename=\"" + re.sub(r'[^ -~]|["\\%]', "_", name) + "\"; filename*=UTF-8''" + quote(name, safe="")

def _copy(pr, out, left=None):
    try:
        while left is None or left > 0:
            b = pr.stdout.read(1 << 16 if left is None else min(left, 1 << 16))
            if not b: break
            out(b)
            if left is not None: left -= len(b)
    finally: pr.kill(); pr.stdout.close(); pr.wait()         # the other phone may have stopped the download

def send_file(h, dev, rel, view):
    p, rel = full(rel)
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
    p, rel = full(posixpath.dirname(rel.strip("/"))); title = posixpath.basename(h.q["path"])
    if any("/" in n or n in ("", ".", "..") or "\n" in n for n in names): raise Bad("missing")
    what = " ".join(q("./" + n) for n in names) or "."
    if len(what) > 20000: raise Bad("many")          # the longest command Windows takes
    pr = _open(dev, f"tar -C {q(p)} -cf - {what} 2>/dev/null")
    try:
        tar = tarfile.open(fileobj=pr.stdout, mode="r|", bufsize=1 << 16)
        first = tar.next()
        if first is None: raise tarfile.ReadError
    except tarfile.TarError: pr.kill(); raise Bad("missing")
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
    finally: pr.kill(); pr.stdout.close(); pr.wait()

def thumb(h, dev, rel, m):
    import hashlib
    from PIL import Image, ImageOps
    p, _ = full(rel); f = F.CACHE / (hashlib.md5((p + m).encode()).hexdigest() + ".jpg")
    if not f.exists():
        with F.__dict__.setdefault("_drive_gate", threading.Semaphore(3)):       # a folder full of photos must not hold up the deck
            d = Path(tempfile.mkdtemp())
            try:
                subprocess.run([F.ADB, "-s", dev, "pull", p, str(d / "x")], capture_output=True, stdin=subprocess.DEVNULL, timeout=60, creationflags=F.NOWIN)
                with Image.open(d / "x") as im:
                    im.draft("RGB", (720, 720)); im = ImageOps.exif_transpose(im); im.thumbnail((360, 360)); im.convert("RGB").save(f, "JPEG", quality=80)
            finally: shutil.rmtree(d, ignore_errors=True)
    b = f.read_bytes()
    h.send_response(200); h.send_header("Content-Type", "image/jpeg"); h.send_header("Content-Length", str(len(b))); h.send_header("Cache-Control", "private, max-age=604800"); h.end_headers(); h.wfile.write(b)

def handle(h, method):
    host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
    if method != "GET" or host not in ("localhost", "127.0.0.1") or h.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
        return h.send('{"error":"refused"}', code=403)          # another website open on this PC
    a = parse_qs(urlsplit(h.path).query); h.q = {k: v[0] for k, v in a.items()}
    act, rel = h.q.get("act", "list"), h.q.get("path", "")
    try:
        dev = device()
        if act == "list": return h.send(json.dumps(listing(dev, rel)))
        if act == "find": return h.send(json.dumps(find(dev, rel, h.q.get("q", ""))))
        if act == "thumb": return thumb(h, dev, rel, h.q.get("m", ""))
        if act == "file": return send_file(h, dev, rel, h.q.get("view") == "1")
        if act == "zip": return send_zip(h, dev, rel, a.get("n", []))
        h.send('{"error":"missing"}', code=404)
    except Bad as e: h.send(json.dumps({"error": str(e)}), code=404 if str(e) == "missing" else 400 if str(e) == "many" else 503)
    except OSError: h.close_connection = True           # the other phone hung up
    except subprocess.TimeoutExpired: h.send('{"error":"slow"}', code=504)
