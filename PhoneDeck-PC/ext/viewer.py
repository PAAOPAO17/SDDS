"""Look inside a file on the USB phone without downloading it: PDF, Word, Excel, PowerPoint and HEIC as page pictures, text and code as text, a zip as a list. Reads only.
path as in drive.py: from /sdcard, @sd/ for the SD card. m={time}-{size}: a changed file gets a new address, so pictures can be kept.
GET /api/x/viewer?act=info&path=..&m=..            {"kind": "pages", "pages": n, "ratios": [height / width of each page]}
                                                   {"kind": "text", "text": "..", "cut": true when only the first part is here}
                                                   {"kind": "zip", "items": [{"n": name, "s": bytes}], "count": all of them}
                                                   {"state": "making", "step": "what is going on"}: ask again (a document is being turned into pages)
GET /api/x/viewer?act=page&path=..&m=..&n=1&w=1200 one page as a JPEG
Errors: {"error": "unplugged" | "unauthorized" | "missing" | "slow" | "password" | "unsupported" | "damaged" | "big" | "office" (LibreOffice is not on the PC)}
A document is opened by a separate small program, never by DECK itself, without macros and without fetching anything from the internet. Copies from the phone are removed after half an hour."""
import hashlib, importlib.util, json, os, posixpath, re, shutil, socket, struct, subprocess, sys, threading, time, types, zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LIBS = Path(__file__).resolve().parent.parent / "tools" / "convert"
PDF, OFFICE, PIC = {"pdf"}, set("doc docx odt rtf xls xlsx ods ppt pptx odp".split()), {"heic", "heif", "tif", "tiff"}
ZIP = {"zip", "jar", "apk", "cbz"}
TEXT, KEEP, MOST = 600_000, 1800, {"pdf": 300 << 20, "office": 80 << 20, "pic": 80 << 20}

# ------------------------------------------------------------------ the separate program: draws one page after the other
def worker():
    sys.path[:] = [x for x in sys.path if x != os.path.dirname(os.path.abspath(__file__))] + [str(LIBS)]; have, doc = None, None      # not from this folder: DECK's add-ons could have the name of a library
    for line in sys.stdin:
        a = json.loads(line); r = {}
        try:
            if a["f"] != have:
                if hasattr(doc, "close"): doc.close()
                doc = have = None
                if a["pic"]:
                    from PIL import Image, ImageOps
                    Image.MAX_IMAGE_PIXELS = 120_000_000
                    if a["pic"].startswith("hei"): import pillow_heif; pillow_heif.register_heif_opener()
                    doc = [ImageOps.exif_transpose(Image.open(a["f"])).convert("RGB")]
                else:
                    import pypdfium2 as lib
                    doc = lib.PdfDocument(a["f"])
                have = a["f"]
            size = (lambda k: doc[k].size) if a["pic"] else (lambda k: doc.get_page_size(k))
            if not a.get("n"): r = {"pages": len(doc), "ratios": [round(y / x, 4) if x > 0 else 1.4 for x, y in (size(k) for k in range(min(len(doc), 3000)))]}
            elif not 1 <= a["n"] <= len(doc): r = {"error": "missing"}
            else:
                x, y = size(a["n"] - 1); z = min(a["w"] / max(x, 1), (24_000_000 / max(x * y, 1)) ** .5)
                if a["pic"]: im = doc[0].copy(); im.thumbnail((a["w"], a["w"] * 6))
                else: im = doc[a["n"] - 1].render(scale=z).to_pil().convert("RGB")
                im.save(a["o"] + ".part", "JPEG", quality=84); os.replace(a["o"] + ".part", a["o"]); r = {"ok": 1}
        except ImportError as e: r = {"error": "need " + str(e.name)}
        except Exception as e: r = {"error": "password" if "assword" in str(e) else "damaged"}
        print(json.dumps(r), flush=True)

if __name__ == "__main__": worker(); sys.exit()

import files_api as F
DIR = F.CACHE / "viewer"
ST = sys.modules.setdefault("_pd_viewer", types.ModuleType("_pd_viewer"))      # stays when this file is read again
if not hasattr(ST, "p"): ST.p, ST.lock, ST.make, ST.jobs, ST.used, ST.dev = None, threading.Lock(), threading.Lock(), {}, {}, (0, None); shutil.rmtree(DIR, ignore_errors=True)
q = F.q

class Bad(Exception): pass

# ------------------------------------------------------------------ the phone
def _dial(t):
    at = ("127.0.0.1", int(os.environ.get("ANDROID_ADB_SERVER_PORT", 5037)))
    try: s = socket.create_connection(at, 3)
    except OSError:
        subprocess.run([F.ADB, "start-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=20, creationflags=F.NOWIN)
        try: s = socket.create_connection(at, 3)
        except OSError: raise Bad("unplugged")
    s.settimeout(t); return s
def _exact(s, n):
    b = b""
    while len(b) < n:
        x = s.recv(min(n - len(b), 1 << 18))
        if not x: raise Bad("unplugged")
        b += x
    return b
def _ask(s, what):
    w = what.encode(); s.sendall(b"%04x" % len(w) + w)
    if _exact(s, 4) != b"OKAY": raise Bad("unplugged")
def run(dev, cmd, t=30):
    with _dial(t) as s:
        _ask(s, "host:transport:" + dev); _ask(s, "exec:" + cmd); out = []
        while b := s.recv(1 << 18): out.append(b)
    return b"".join(out)
def device():
    if ST.dev[1] and time.monotonic() - ST.dev[0] < 5: return ST.dev[1]
    with _dial(10) as s: _ask(s, "host:devices"); r = _exact(s, int(_exact(s, 4), 16)).decode("utf-8", "replace")
    ds = re.findall(r"^(\S+)\tdevice\b", r, re.M)
    if not ds: raise Bad("unauthorized" if "\tunauthorized" in r else "unplugged")
    d = ds[0] if len(ds) == 1 else next((d for d in ds if b"package:" in run(d, "pm path com.phonedeck.app")), ds[0])      # the phone with the DECK app
    ST.dev = (time.monotonic(), d); return d
def full(dev, rel):
    if "\0" in rel or "\n" in rel: raise Bad("missing")
    rel = posixpath.normpath("/" + rel).lstrip("/"); top, _, rest = rel.partition("/")      # blocks ../ escapes
    if top != "@sd": return "/sdcard/" + rel
    m = re.search(rb"^[0-9A-F]{4}-[0-9A-F]{4}\r?$", run(dev, "ls -1 /storage 2>/dev/null"), re.M)
    if not m: raise Bad("missing")
    return f"/storage/{m[0].decode().strip()}/{rest}"
def size(dev, p):
    r = run(dev, f"[ -f {q(p)} ] && stat -L -c %s {q(p)} 2>/dev/null").strip()
    if not r.isdigit(): raise Bad("missing")
    return int(r)
def pull(dev, p, to, most):
    """One file over adb's own transfer, onto this PC."""
    got = 0
    with _dial(60) as s, open(to, "wb") as f:
        _ask(s, "host:transport:" + dev); _ask(s, "sync:"); b = p.encode(); s.sendall(b"RECV" + struct.pack("<I", len(b)) + b)
        while True:
            k = _exact(s, 8); n = struct.unpack("<I", k[4:])[0]
            if k[:4] == b"DONE": return
            if k[:4] != b"DATA": raise Bad("missing")
            got += n
            if got > most: raise Bad("big")
            f.write(_exact(s, n))
class Far:
    """A file on the phone of which only the asked parts are read, so the list of a zip of any size is there at once."""
    def __init__(self, dev, p, n): self.dev, self.p, self.n, self.at, self.have = dev, p, n, 0, (0, b"")
    def seekable(self): return True
    def tell(self): return self.at
    def seek(self, a, how=0): self.at = max(0, a + (0, self.at, self.n)[how]); return self.at
    def read(self, n=-1):
        n = self.n - self.at if n is None or n < 0 else min(n, self.n - self.at)
        if n <= 0: return b""
        if n > 32 << 20: raise Bad("big")
        a, b = self.have
        if not (a <= self.at and self.at + n <= a + len(b)):
            a = self.at if n > 1 << 16 or self.at < self.n - (1 << 18) else max(0, self.n - (1 << 18)); k = max(n + self.at - a, 1 << 16)
            b = run(self.dev, f"tail -c +{a + 1} {q(self.p)} 2>/dev/null | head -c {k}"); self.have = (a, b)
        r = b[self.at - a:self.at - a + n]; self.at += len(r); return r

# ------------------------------------------------------------------ the program that draws
def stop():
    p, ST.p = ST.p, None
    if p:
        try: p.kill()
        except OSError: pass
def draw(**a):
    with ST.lock:
        for again in (1, 0):
            if not ST.p or ST.p.poll() is not None:
                ST.p = subprocess.Popen([sys.executable.replace("pythonw", "python"), os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                        creationflags=F.NOWIN | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
            p = ST.p; late = threading.Timer(30, p.kill); late.daemon = True; late.start()
            try: p.stdin.write(json.dumps(a) + "\n"); p.stdin.flush(); r = p.stdout.readline()
            except OSError: r = ""
            finally: late.cancel()
            if r: break
            stop()
            if not again: raise Bad("damaged")      # it fell over this file twice
        ST.seen = time.monotonic()
    r = json.loads(r); e = r.get("error", "")
    if e.startswith("need "): raise ImportError(e[5:])
    if e: raise Bad(e)
    return r
def tidy():
    """The drawing program goes after two minutes, copies of files after half an hour."""
    while True:
        time.sleep(30); now = time.monotonic()
        with ST.lock:
            if ST.p and now - getattr(ST, "seen", now) > 120: stop()
        for k, t in list(ST.used.items()):
            if now - t > KEEP:
                with ST.lock: stop()
                ST.used.pop(k, None); ST.jobs.pop(k, None); shutil.rmtree(DIR / k, ignore_errors=True)
if not hasattr(ST, "tidy"): ST.tidy = threading.Thread(target=tidy, daemon=True); ST.tidy.start()

# ------------------------------------------------------------------ from the phone to pages
SAFE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
""" + "".join(f'<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="{n}" oor:op="fuse"><value>{v}</value></prop></item>\n' for n, v in
              (("DisableMacrosExecution", "true"), ("MacroSecurityLevel", 3), ("BlockUntrustedRefererLinks", "true"), ("DisableActiveContent", "true"))) + "</oor:items>\n"
def lib(name):
    s = importlib.util.spec_from_file_location("_viewer_convert", Path(__file__).with_name("convert.py")); C = importlib.util.module_from_spec(s); s.loader.exec_module(C); return C
def make(k, job, ext, dev, p):
    d = DIR / k
    try:
        with ST.make:
            C = lib("convert"); n = size(dev, p); kind = "pdf" if ext in PDF else "pic" if ext in PIC else "office"; most = MOST[kind]
            if n > most: raise Bad("big")
            job["step"] = "Getting it from the phone"; d.mkdir(parents=True, exist_ok=True); src = d / ("in." + ext); pull(dev, p, src, most); f = src
            J = C.Job(tell=lambda s: job.update(step=s))
            if kind == "office":
                if ext in ("docx", "xlsx", "pptx") and src.open("rb").read(4) == b"\xd0\xcf\x11\xe0": raise Bad("password")      # a locked one is wrapped in the old format
                exe = F.soffice()
                if not exe: raise Bad("office")
                prof = F.CACHE / "viewer-profile"; x = prof / "user" / "registrymodifications.xcu"; x.parent.mkdir(parents=True, exist_ok=True); x.write_text(SAFE, encoding="utf-8")
                job["step"] = "Turning it into pages"
                C.call(J, [exe, "--headless", "--norestore", f"-env:UserInstallation={prof.as_uri()}", "--convert-to", "pdf", "--outdir", d, src], 180); f = d / "in.pdf"; src.unlink(missing_ok=True)
                if not f.is_file(): raise Bad("password" if job.get("locked") else "damaged")
            pic = ext if kind == "pic" else ""
            for m in ("pypdfium2",) if not pic else ("pillow_heif",) if pic.startswith("hei") else ():      # the converter's helper; fetched once if this PC never needed it
                C.need(J, m)
            job["step"] = "Opening it"; job["r"] = {"kind": "pages", **draw(f=str(f), pic=pic)}; job.update(f=str(f), pic=pic)
    except Bad as e: job["e"] = str(e)
    except (TimeoutError, subprocess.TimeoutExpired): job["e"] = "slow"
    except Exception as e: job["e"] = "damaged"; job["why"] = str(e)[:200]
    if "e" in job: shutil.rmtree(d, ignore_errors=True)
    job["done"].set()
def words(b, whole):
    """The text, whatever it was saved as, or None when it is not text."""
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"): return b[:len(b) & ~1].decode("utf-16", "replace")
    if b"\0" in b or sum(c < 9 or 13 < c < 27 or 27 < c < 32 for c in b[:4000]) > len(b[:4000]) * .02: return None
    for cut in range(1 if whole else 4):      # the end may be in the middle of a letter
        try: return b[:len(b) - cut].decode("utf-8-sig")
        except UnicodeDecodeError: pass
    return b.decode("cp1252", "replace")
def handle(h, method):
    host = (h.headers.get("Host") or "").rsplit(":", 1)[0]
    if method != "GET" or host not in ("localhost", "127.0.0.1") or h.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"): return h.send('{"error":"refused"}', code=403)      # another website open on this PC
    a = {k: v[0] for k, v in parse_qs(urlsplit(h.path).query).items()}; rel, m = a.get("path", ""), a.get("m", "")
    ext = rel.rsplit("/", 1)[-1].rsplit(".", 1)[-1].lower() if "." in rel.rsplit("/", 1)[-1] else ""; dumps = lambda j: json.dumps(j, ensure_ascii=False)
    try:
        dev = device()
        if ext in PDF | OFFICE | PIC:
            k = hashlib.md5(f"{dev}|{rel}|{m}".encode()).hexdigest(); ST.used[k] = time.monotonic(); job = ST.jobs.get(k)
            if job and "e" in job and a.get("act") != "page": ST.jobs.pop(k, None)      # asked again: try again
            new = {"done": threading.Event(), "step": "Waiting for the one before it"}; job = ST.jobs.setdefault(k, new)
            if job is new: threading.Thread(target=make, args=(k, job, ext, dev, full(dev, rel)), daemon=True).start()
            if not job["done"].wait(20): return h.send(dumps({"state": "making", "step": job["step"]}))
            if "e" in job: raise Bad(job["e"])
            if a.get("act") != "page": return h.send(dumps(job["r"]))
            n, w = int(a.get("n", 1)), min(2400, max(200, int(a.get("w", 1200)))); o = DIR / k / f"{n}-{w}.jpg"
            if not o.is_file(): draw(f=job["f"], pic=job["pic"], n=n, w=w, o=str(o))
            return h.send(o.read_bytes(), "image/jpeg", cache="private, max-age=3600" if m else "no-store")
        p = full(dev, rel); n = size(dev, p)
        if ext in ZIP:
            try: l = [i for i in zipfile.ZipFile(Far(dev, p, n)).infolist() if not i.is_dir()]
            except (zipfile.BadZipFile, NotImplementedError, struct.error, ValueError): raise Bad("damaged")
            return h.send(dumps({"kind": "zip", "count": len(l), "size": sum(i.file_size for i in l), "items": [{"n": i.filename, "s": i.file_size} for i in l[:3000]]}))
        t = words(run(dev, f"head -c {TEXT} {q(p)} 2>/dev/null"), n <= TEXT)
        if t is None: raise Bad("unsupported")
        h.send(dumps({"kind": "text", "text": t, "cut": n > TEXT, "size": n}))
    except Bad as e: h.send(json.dumps({"error": str(e)}), code={"missing": 404, "unplugged": 503, "unauthorized": 503, "slow": 504}.get(str(e), 422))
    except (TimeoutError, subprocess.TimeoutExpired): h.send('{"error":"slow"}', code=504)
    except ValueError: h.send('{"error":"missing"}', code=404)
    except OSError: h.close_connection = True      # the page that asked was closed
