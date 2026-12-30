"""Convert files that live on the phone. The Files page and PhoneDeck Studio both use this one file.
GET  /api/x/convert            what every file type can become + the conversions running now
GET  /api/x/convert?job=ID     how far one is
POST /api/x/convert            {"path": "Music/a.mp3", "to": "mp4"} -> {"job": ID}   or {"cancel": ID}
Pictures use Pillow, documents LibreOffice, sound and video FFmpeg. FFmpeg and three small helpers are fetched once into tools/convert the first time they are needed.
The original is never changed, and an existing file is never overwritten."""
import csv, gzip, importlib, io, json, os, posixpath, re, shutil, subprocess, sys, tempfile, threading, time, types, uuid
from pathlib import Path
import files_api as F
from paths import ROOT, DATA

LIBS = ROOT / "tools" / "convert"
PINS = {"imageio_ffmpeg": "imageio-ffmpeg==0.8.2", "pypdfium2": "pypdfium2==5.16.1", "pillow_heif": "pillow-heif==1.9.0", "markdown": "Markdown==3.11.5"}
WIN = os.name == "nt"
QUIET = F.NOWIN | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)      # never slows the deck or a game down

# shared by every request (the server loads this file again for each one)
ST = sys.modules.setdefault("_pd_convert_state", types.ModuleType("_pd_convert_state"))
if not hasattr(ST, "jobs"): ST.jobs, ST.turn, ST.setup = {}, threading.Lock(), threading.Lock()

# ------------------------------------------------------------------ what can become what
KINDS = {"audio": "mp3 wav flac m4a ogg opus aac wma aiff aif amr oga m4b mka", "video": "mp4 mkv mov avi webm wmv 3gp m4v flv mpg mpeg ts",
         "image": "jpg jpeg png webp bmp tif tiff ico heic heif avif", "gif": "gif", "svg": "svg", "text": "doc docx odt rtf txt html htm", "md": "md",
         "sheet": "xls xlsx ods csv", "json": "json", "slides": "ppt pptx odp", "pdf": "pdf", "archive": "zip rar 7z tar gz tgz", "subs": "srt vtt ass lrc"}
KIND = {e: k for k, v in KINDS.items() for e in v.split()}
AUD, PIC = "mp3 m4a wav flac ogg opus aac wma aiff", "jpg png webp gif bmp tiff ico avif"
OUT = {"audio": [("Audio", AUD), ("Video", "mp4 mkv mov webm")], "video": [("Video", "mp4 mkv mov webm avi wmv 3gp gif"), ("Audio", AUD), ("Picture", "jpg png")],
       "image": [("Picture", PIC), ("Document", "pdf")], "gif": [("Picture", PIC), ("Video", "mp4 webm"), ("Document", "pdf")], "svg": [("Picture", "png jpg webp"), ("Document", "pdf")],
       "text": [("Document", "pdf docx doc odt rtf txt html epub"), ("Picture", "jpg png")], "md": [("Document", "pdf docx odt rtf txt html epub"), ("Picture", "jpg png")],
       "sheet": [("Sheet", "xlsx xls ods csv json"), ("Document", "pdf html"), ("Picture", "jpg png")], "json": [("Sheet", "csv xlsx")],
       "slides": [("Slides", "pptx ppt odp"), ("Document", "pdf txt"), ("Picture", "jpg png")], "pdf": [("Document", "docx odt txt pptx"), ("Picture", "jpg png")],
       "archive": [("Archive", "zip 7z tar.gz tar")], "subs": [("Subtitles", "srt vtt ass lrc")]}
SAME = {"jpeg": "jpg", "tif": "tiff", "aif": "aiff", "htm": "html", "tgz": "tar.gz", "oga": "ogg"}

def split(name):
    m = re.match(r"(.+?)\.(tar\.gz|[^.]+)$", name, re.I)
    return (m[1], m[2].lower()) if m else (name, "")

def targets(ext):
    """[(group, [types])] a file of this type can become; empty when there is nothing."""
    me = SAME.get(ext, ext); r = [(g, [t for t in l.split() if t != me]) for g, l in OUT.get(KIND.get(ext.split(".")[-1]), [])]
    return [(g, l) for g, l in r if l]

def common(names):
    """What all of these files can become."""
    ls = [targets(split(n)[1]) for n in names]
    if not ls: return []
    ok = set.intersection(*({t for _, l in x for t in l} for x in ls)); r = [(g, [t for t in l if t in ok]) for g, l in ls[0]]
    return [(g, l) for g, l in r if l]

# ------------------------------------------------------------------ helpers
class Stop(Exception): pass

class Job:
    def __init__(self, path="", to="", tell=None):
        self.id, self.path, self.to, self.tell = uuid.uuid4().hex[:10], path, to, tell
        self.state, self.step, self.pct, self.name, self.error, self.proc, self.stop, self.t = "wait", "Waiting for the one before it", None, "", "", None, False, time.time()
    def say(self, step, pct=None):
        if self.stop: raise Stop()
        self.step, self.pct = step, pct
        if self.tell: self.tell(step + (f" {pct}%" if pct is not None else ""))
    def cancel(self):
        self.stop = True; p = self.proc
        if p:
            try:
                import psutil
                for c in psutil.Process(p.pid).children(recursive=True): c.kill()
            except Exception: pass
            try: p.kill()
            except OSError: pass
    def info(self): return {k: getattr(self, k) for k in ("id", "path", "to", "state", "step", "pct", "name", "error")}

def call(job, cmd, timeout=600, line=None, cwd=None):
    """Runs a program quietly. Returns (exit code, what it printed on stderr). line: gets each stdout line."""
    with tempfile.TemporaryFile() as err:
        p = job.proc = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL, creationflags=QUIET, cwd=cwd)
        late = threading.Timer(timeout, job_kill, (p,)); late.daemon = True; late.start()
        try:
            if job.stop: p.kill()
            for l in p.stdout:
                if line: line(l.decode("utf-8", "replace").strip())
            p.wait()
        finally: late.cancel(); job.proc = None
        if job.stop: raise Stop()
        err.seek(0); return p.returncode, err.read().decode("utf-8", "replace")

def job_kill(p):
    try: p.kill()
    except OSError: pass

def open_up(folder=LIBS):
    """pip leaves what it downloads readable for the account that ran it only. PhoneDeck runs as administrator and DECK does not, so give the files the normal rights of the PhoneDeck folder."""
    if WIN and folder.is_dir(): subprocess.run(["icacls", str(folder / "*"), "/reset", "/t", "/c", "/q"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120, creationflags=F.NOWIN)

def ask_open_up():
    """The same, done by the running PhoneDeck: it may change files that this window may not even read."""
    import urllib.request
    port = os.environ.get("PHONEDECK_PORT", "38765")
    try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/x/convert", data=b'{"repair": 1}', headers={"X-PhoneDeck": "1"}, method="POST"), timeout=130).read()
    except OSError: pass

def need(job, mod):
    """A helper library: the installed one, else the copy in tools/convert, else it is fetched there once."""
    own = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "PhoneDeck" / "convert"      # only when tools/convert stays closed to this account
    def get():
        for p in (LIBS, own):
            if str(p) not in sys.path: sys.path.append(str(p))
        importlib.invalidate_caches()
        try: return importlib.import_module(mod)
        except ImportError as e:
            if isinstance(e.__cause__ or e.__context__, PermissionError): raise PermissionError(str(e))
            return None
    folder = LIBS
    with ST.setup:
        try: m = get()
        except PermissionError:
            job.say("Repairing the converter"); ask_open_up()
            try: m = get()
            except PermissionError: m, folder = None, own; sys.path.remove(str(LIBS))
        if m: return m
        job.say("First time only: getting the converter")
        folder.mkdir(parents=True, exist_ok=True)
        code, err = call(job, [sys.executable.replace("pythonw", "python"), "-m", "pip", "install", "--disable-pip-version-check", "--no-deps", "--only-binary", ":all:", "--target", folder, PINS[mod]], timeout=900)
        open_up(folder); m = get()
        if not m: raise RuntimeError("Could not download the converter this needs. Check the PC's internet and try again. " + err.strip()[-160:])
        return m

def ffmpeg(job):
    for p in (ROOT / "tools" / "ffmpeg.exe", shutil.which("ffmpeg")):
        if p and os.path.isfile(p): return str(p)
    return need(job, "imageio_ffmpeg").get_ffmpeg_exe()

# ------------------------------------------------------------------ sound and video
ACODEC = {"mp3": "-c:a libmp3lame -q:a 2", "m4a": "-c:a aac -b:a 224k", "aac": "-c:a aac -b:a 224k", "wav": "-c:a pcm_s16le", "flac": "-c:a flac", "ogg": "-c:a libvorbis -q:a 6",
          "opus": "-c:a libopus -b:a 160k", "wma": "-c:a wmav2 -b:a 192k", "aiff": "-c:a pcm_s16be"}
EVEN = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
H264 = f"-c:v libx264 -preset veryfast -crf 21 -pix_fmt yuv420p -vf {EVEN}"
VCODEC = {**dict.fromkeys(("mp4", "mov", "mkv", "3gp"), H264), "webm": "-c:v libvpx-vp9 -crf 33 -b:v 0 -deadline realtime -cpu-used 5 -row-mt 1 -pix_fmt yuv420p",
          "avi": "-c:v mpeg4 -q:v 3 -pix_fmt yuv420p", "wmv": "-c:v wmv2 -q:v 4 -pix_fmt yuv420p"}
VAUD = {"webm": "-c:a libopus -b:a 160k", "avi": "-c:a libmp3lame -q:a 2", "wmv": "-c:a wmav2 -b:a 192k"}

def look(job, exe, src):
    _, t = call(job, [exe, "-hide_banner", "-i", src], 60)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t)
    v = [l for l in t.splitlines() if re.search(r"Stream .*Video:", l)]
    return types.SimpleNamespace(dur=int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0, audio=(re.search(r"Audio: (\w+)", t) or [0, ""])[1],
                                 cover=any("attached pic" in l for l in v), video=next((re.search(r"Video: (\w+)", l)[1] for l in v if "attached pic" not in l), ""), pix=" ".join(v))

def ff(job, exe, args, out, dur=0, step="Converting"):
    def line(l):
        m = re.match(r"out_time_us=(\d+)", l)
        if m and dur: job.step, job.pct = step, min(99, int(int(m[1]) / 1e4 / dur)); job.tell and job.tell(f"{step} {job.pct}%")
    job.say(step, 0 if dur else None)
    code, err = call(job, [exe, "-hide_banner", "-nostats", "-loglevel", "error", "-y", "-progress", "pipe:1", *args, out], 6 * 3600, line)
    ok = code == 0 and os.path.isfile(out) and os.path.getsize(out) > 0
    return "" if ok else (err.strip().splitlines() or ["unknown error"])[-1][:200]

def still(cover, title, out):
    """The picture a song shows as a video: its cover on a blurred copy of itself, or its name on a plain background."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
    W, H = 1280, 720
    if cover:
        c = Image.open(cover).convert("RGB"); im = ImageEnhance.Brightness(ImageOps.fit(c, (W, H)).filter(ImageFilter.GaussianBlur(40))).enhance(.45)
        c = ImageOps.contain(c, (560, 560)); im.paste(c, ((W - c.width) // 2, (H - c.height) // 2))
    else:
        im = Image.linear_gradient("L").resize((W, H)); im = ImageOps.colorize(im, "#1b2a3a", "#07111a"); d = ImageDraw.Draw(im)
        font = "malgun.ttf" if re.search(r"[\uac00-\ud7af]", title) else "YuGothM.ttc" if re.search(r"[\u3040-\u9fff]", title) else "segoeui.ttf"
        for size in range(64, 23, -4):
            try: f = ImageFont.truetype(font, size)
            except OSError: f = ImageFont.load_default(size)
            if d.textlength(title, font=f) < W - 160: break
        d.text((W / 2, H / 2), title, font=f, fill="#e8f1f8", anchor="mm")
    im.save(out)

def media(job, src, ext, to, work, stem):
    exe = ffmpeg(job); i = look(job, exe, src); out = work / f"out.{to}"
    kind = KIND[ext]
    if to in ACODEC:
        if not i.audio: raise RuntimeError("This video has no sound to take out")
        base = ["-i", src, "-map", "0:a:0", "-map_metadata", "0"]; tail = ACODEC[to].split() + (["-f", "adts"] if to == "aac" else [])
        if i.cover and to in ("mp3", "m4a", "flac") and not ff(job, exe, base + ["-map", "0:v:0", "-c:v", "mjpeg" if to != "flac" else "png", "-disposition:v:0", "attached_pic"] + tail, out, i.dur): return [out]
        e = ff(job, exe, base + ["-vn"] + tail, out, i.dur)
    elif to in ("jpg", "png"):
        at = min(1, i.dur / 2); e = ff(job, exe, ["-ss", f"{at:.2f}", "-i", src, "-frames:v", "1", "-update", "1"] + (["-q:v", "2"] if to == "jpg" else []), out)
    elif to == "gif":
        if i.dur > 60: raise RuntimeError("This video is over a minute long, too big for a GIF. Choose WEBM or MP4")
        e = ff(job, exe, ["-i", src, "-filter_complex", "[0:v]fps=12,scale='min(480,iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"], out, i.dur)
    elif kind == "audio":
        cov, pic = work / "cover.png", work / "still.png"
        got = i.cover and not ff(job, exe, ["-i", src, "-map", "0:v:0", "-frames:v", "1", "-update", "1"], cov, step="Reading the cover")
        still(cov if got else None, stem, pic)
        v = VCODEC[to].split() + (["-tune", "stillimage"] if to != "webm" else [])
        e = ff(job, exe, ["-loop", "1", "-framerate", "10", "-i", pic, "-i", src, "-map", "0:v:0", "-map", "1:a:0", *v, "-g", "50", *(VAUD.get(to) or "-c:a aac -b:a 224k").split(), "-map_metadata", "1",
                           *(["-t", f"{i.dur:.2f}"] if i.dur else ["-shortest"]), *(["-movflags", "+faststart"] if to in ("mp4", "mov") else [])], out, i.dur)
    else:
        box = to in ("mp4", "mov", "mkv", "3gp"); quick = box and i.video == "h264" and "yuv420p10" not in i.pix      # only the wrapper changes: no quality lost, done in seconds
        v = ["-c:v", "copy"] if quick else VCODEC[to].split()
        a = ["-c:a", "copy"] if box and i.audio == "aac" else (VAUD.get(to) or "-c:a aac -b:a 192k").split()
        args = lambda v, a: ["-i", src, "-map", "0:v:0", "-map", "0:a:0?", *v, *a, "-map_metadata", "0", *(["-movflags", "+faststart"] if to in ("mp4", "mov") else [])]
        e = ff(job, exe, args(v, a), out, i.dur)
        if e and quick: e = ff(job, exe, args(VCODEC[to].split(), (VAUD.get(to) or "-c:a aac -b:a 192k").split()), out, i.dur)
    if e: raise RuntimeError("Could not convert this file: " + e)
    return [out]

# ------------------------------------------------------------------ pictures
def picture(job, src, ext, to, work, stem):
    if ext == "gif" and to in ("mp4", "webm"): return media(job, src, "mp4", to, work, stem)
    if ext in ("heic", "heif"): need(job, "pillow_heif").register_heif_opener()
    from PIL import Image, ImageOps, ImageSequence
    job.say("Converting"); out = work / f"out.{to}"; im = Image.open(src)
    if getattr(im, "n_frames", 1) > 1 and to in ("gif", "webp"):      # moving pictures stay moving
        fr, du = [], []
        for x in ImageSequence.Iterator(im): du.append(max(20, int(x.info.get("duration") or 100))); fr.append(x.convert("RGBA")); job.say("Converting")
        fr[0].save(out, to.upper(), save_all=True, append_images=fr[1:], duration=du, loop=0, **({"disposal": 2} if to == "gif" else {"quality": 82})); return [out]
    icc, im = im.info.get("icc_profile"), ImageOps.exif_transpose(im)
    clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
    im = im.convert("RGBA" if clear else "RGB")
    if clear and to in ("jpg", "bmp", "pdf"): bg = Image.new("RGB", im.size, "white"); bg.paste(im, mask=im.getchannel("A")); im = bg
    if to == "ico": im.thumbnail((256, 256))
    kw = {"jpg": {"quality": 93, "subsampling": 0}, "webp": {"quality": 90}, "avif": {"quality": 75}, "pdf": {"resolution": max(72, max(im.size) / 11)}, "tiff": {"compression": "tiff_lzw"}}.get(to, {})
    if icc and to in ("jpg", "png", "webp", "tiff", "avif"): kw["icc_profile"] = icc
    try: im.save(out, {"jpg": "JPEG"}.get(to, to.upper()), **kw)
    except (KeyError, OSError) as e: raise RuntimeError(f"Could not save this picture as {to.upper()}: {e}")
    return [out]

# ------------------------------------------------------------------ documents, sheets, slides
OFFICE = {"text": {"docx": "docx:MS Word 2007 XML", "doc": "doc:MS Word 97", "rtf": "rtf:Rich Text Format", "txt": "txt:Text (encoded):UTF8", "html": "html:HTML (StarWriter):EmbedImages"},
          "sheet": {"xlsx": "xlsx:Calc MS Excel 2007 XML", "xls": "xls:MS Excel 97", "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1", "html": "html:HTML (StarCalc):EmbedImages"},
          "slides": {"pptx": "pptx:Impress MS PowerPoint 2007 XML", "ppt": "ppt:MS PowerPoint 97"}}

def office(job, src, kind, to, work, infilter=""):
    exe = F.soffice()
    if not exe: raise RuntimeError("Install LibreOffice on the PC to convert documents (libreoffice.org)")
    job.say("Converting"); od = work / f"o{uuid.uuid4().hex[:4]}"; od.mkdir()
    prof = DATA / "cache" / "office-profile"      # its own profile, so it also works while LibreOffice is open on the PC
    code, err = call(job, [exe, "--headless", "--norestore", f"-env:UserInstallation={prof.as_uri()}", *([f"--infilter={infilter}"] if infilter else []), "--convert-to", OFFICE.get(kind, {}).get(to, to), "--outdir", od, src], 420)
    r = sorted(p for p in od.iterdir() if p.suffix == "." + to and p.stat().st_size)
    if not r: raise RuntimeError("LibreOffice could not convert this file. It may be damaged or have a password")
    return r

def text_in(src):
    """A text file as UTF-8, whatever it was saved as."""
    b = src.read_bytes()
    for e in ("utf-16",) if b[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1"):
        try: return b.decode(e)
        except UnicodeDecodeError: pass
    return b.decode("utf-8", "replace")

def pdf_open(job, src):
    lib = need(job, "pypdfium2")
    try: return lib.PdfDocument(str(src))
    except lib.PdfiumError as e: raise RuntimeError("This PDF has a password" if "assword" in str(e) else "This PDF could not be opened, it may be damaged")

def pages(job, src, to, work):
    """Every page of a PDF as a picture."""
    doc, r = pdf_open(job, src), []
    try:
        n = len(doc); w = len(str(n))
        for k in range(n):
            job.say("Converting", int(k * 100 / n) if n > 1 else None); im = doc[k].render(scale=150 / 72).to_pil().convert("RGB"); p = work / f"{k + 1:0{w}d}.{to}"
            im.save(p, "JPEG" if to == "jpg" else "PNG", **({"quality": 90} if to == "jpg" else {})); r.append(p)
    finally: doc.close()
    return r

def pdf_text(job, src, out):
    doc = pdf_open(job, src)
    try: t = "\n\n".join(p.get_textpage().get_text_range() for p in doc)
    finally: doc.close()
    if not t.strip(): raise RuntimeError("There is no text in this file, only pictures (a scan)")
    out.write_text(t.replace("\r\n", "\n"), encoding="utf-8"); return [out]

def document(job, src, ext, to, work, stem):
    kind, inf = KIND[ext], ""
    if kind == "pdf":
        if to in ("jpg", "png"): return pages(job, src, to, work)
        if to == "txt": return pdf_text(job, src, work / "out.txt")
        pdf_open(job, src).close()
        return office(job, src, "slides" if to == "pptx" else "text", to, work, "impress_pdf_import" if to == "pptx" else "writer_pdf_import")
    if kind == "json":
        try: d = json.loads(text_in(src))
        except ValueError: raise RuntimeError("This JSON file has a mistake in it and cannot be read")
        if isinstance(d, dict): d = next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [d])
        if not isinstance(d, list) or not d: raise RuntimeError("This JSON file is not a list, so it does not fit in a table")
        rows = [x if isinstance(x, dict) else {"value": x} for x in d]; cols = list(dict.fromkeys(k for x in rows for k in x)); src = work / "table.csv"
        with open(src, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f); w.writerow(cols); w.writerows([["" if (v := x.get(c)) is None else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for c in cols] for x in rows])
        if to == "csv": return [src]
        kind = ext = "sheet"; inf = "CSV:44,34,76,1"
    elif kind == "md":
        t = text_in(src)
        if to == "txt": out = work / "out.txt"; out.write_text(t, encoding="utf-8"); return [out]
        body = need(job, "markdown").markdown(t, extensions=["extra", "sane_lists"]); src = work / "page.html"
        src.write_text(f"<!doctype html><html><head><meta charset=\"utf-8\"><title></title></head><body>{body}</body></html>", encoding="utf-8")
        if to == "html": return [src]
        kind, ext = "text", "html"
    if ext in ("html", "htm"): inf = "HTML (StarWriter)"
    elif ext == "txt": p = work / "text.txt"; p.write_text(text_in(src), encoding="utf-8"); src, inf = p, "Text (encoded):UTF8"
    elif ext == "csv":
        t = text_in(src); p = work / "table.csv"; p.write_text(t, encoding="utf-8", newline=""); src = p; h = t[:4000].split("\n")[0]
        sep = max(",;\t", key=h.count); inf = f"CSV:{ord(sep)},34,76,1"
    if kind == "sheet" and to == "json":
        r = []
        for c in office(job, src, kind, "csv", work, inf):
            rows = [x for x in csv.reader(io.StringIO(c.read_text(encoding="utf-8-sig"))) if any(x)]; o = c.with_suffix(".json")
            o.write_text(json.dumps([dict(zip(rows[0], x)) for x in rows[1:]] if rows else [], ensure_ascii=False, indent=1), encoding="utf-8"); r.append(o)
        return r
    if to in ("jpg", "png"): return pages(job, office(job, src, kind, "pdf", work, inf)[0], to, work)
    if kind == "slides" and to == "txt": return pdf_text(job, office(job, src, kind, "pdf", work)[0], work / "out.txt")
    return office(job, src, kind, to, work, inf)

def drawing(job, src, ext, to, work, stem):      # svg
    r = office(job, src, "", "pdf" if to == "pdf" else "png", work)
    return r if to in ("pdf", "png") else picture(job, r[0], "png", to, work, stem)

# ------------------------------------------------------------------ archives and subtitles
def archive(job, src, ext, to, work, stem):
    tar = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe") if WIN else shutil.which("bsdtar")      # part of Windows, reads zip, rar, 7z and tar
    if not tar or not os.path.isfile(tar): raise RuntimeError("This Windows has no archive tool (tar.exe)")
    box = work / "files"; box.mkdir(); job.say("Unpacking")
    if ext == "gz":
        with gzip.open(src) as a, open(box / re.sub(r'[<>:"/\\|?*]', "_", stem), "wb") as b: shutil.copyfileobj(a, b)
    else:
        code, err = call(job, [tar, "-xf", src, "-C", box], 3600)
        if code: raise RuntimeError("This archive has a password" if re.search("passphrase|encrypt", err, re.I) else "This archive could not be opened: " + (err.strip().splitlines() or ["damaged"])[0][-160:])
    names = [p.name for p in box.iterdir()]
    if not names: raise RuntimeError("This archive is empty")
    job.say("Packing"); out = work / f"out.{to}"
    code, err = call(job, [tar, *{"zip": ["--format=zip"], "7z": ["--format=7zip"], "tar": ["--format=pax"], "tar.gz": ["--format=pax", "-z"]}[to], "-cf", out, "."], 3600, cwd=box)
    if code or not out.is_file(): raise RuntimeError("Could not pack it again: " + err.strip()[-160:])
    return [out]

def subs(job, src, ext, to, work, stem):
    p = work / f"text.{ext}"; p.write_text(text_in(src), encoding="utf-8"); out = work / f"out.{to}"
    e = ff(job, ffmpeg(job), ["-i", p], out)
    if e: raise RuntimeError("Could not convert these subtitles: " + e)
    return [out]

HOW = {"audio": media, "video": media, "image": picture, "gif": picture, "svg": drawing, "archive": archive, "subs": subs}

# ------------------------------------------------------------------ phone -> PC -> phone
def make(job, src, name, to, work):
    """Converts a file that is already on the PC. Returns the new file(s)."""
    stem, ext = split(name); ext = ext if ext != "tar.gz" else "tgz"
    if to not in [t for _, l in targets(ext) for t in l]: raise RuntimeError(f"A {ext.upper() or 'nameless'} file cannot become {to.upper()}")
    return HOW.get(KIND[ext], document)(job, src, ext, to, work, stem)

def free_name(folder, name, ext):
    have = {x.lower() for x in F.sh(f"ls -1a {F.q(folder)}").splitlines()}; n, k = name + ext, 2
    while n.lower() in have: n = f"{name} ({k}){ext}"; k += 1
    return n

def convert(job):
    """Runs one job from start to end and returns the name of the new file on the phone."""
    p, rel = F.full(job.path); name = posixpath.basename(p); folder = posixpath.dirname(p); stem, ext = split(name)
    if not rel or rel.startswith(".Trash"): raise RuntimeError("Restore this file from the Trash first")
    work = Path(tempfile.mkdtemp(prefix="pdconv"))
    try:
        job.say("Getting it from the phone"); src = work / ("in." + ext); F.adb("pull", p, str(src), timeout=3600)
        if not src.is_file(): raise RuntimeError("Could not read this file from the phone. Is it still connected?")
        made = make(job, src, name, job.to, work); job.say("Saving it on the phone")
        if len(made) == 1: src, new = made[0], free_name(folder, stem, "." + job.to)
        else:      # a page, slide or sheet each: they go in a folder of their own
            src = work / "all"; src.mkdir(); new = free_name(folder, f"{stem} ({job.to.upper()})", "")
            for f in made: shutil.move(str(f), src / re.sub(r"^(in|text|table|page)-", "", f.name))
        tmp = f"{folder}/.pd-{job.id}"
        F.adb("push", str(src), tmp, timeout=3600)
        if F._pc_size(src) != F._phone_size(tmp): F.sh(f"rm -rf {F.q(tmp)}"); raise RuntimeError("It was converted but could not be saved on the phone. Is it still connected, with enough space?")
        F.sh(f"mv -n {F.q(tmp)} {F.q(folder + '/' + new)}"); return new
    finally: shutil.rmtree(work, ignore_errors=True)

def local(job, path, folder=None):
    """The same for a file on the PC (DECK's Convert page). The new file goes next to it, or into folder. Returns its full path. The original is only read."""
    path = Path(path); folder = Path(folder or path.parent); stem, ext = split(path.name)
    if not path.is_file(): raise RuntimeError("This file is not there any more")
    work = Path(tempfile.mkdtemp(prefix="pdconv"))
    try:
        src = path
        if KIND.get(ext.split(".")[-1]) not in ("audio", "video"): src = work / ("in." + ext); shutil.copyfile(path, src)      # Office programs put lock files next to what they open
        made = make(job, src, path.name, job.to, work); job.say("Saving"); many = len(made) > 1; name, end = (f"{stem} ({job.to.upper()})", "") if many else (stem, "." + job.to)
        new, k = folder / (name + end), 2
        while new.exists(): new = folder / f"{name} ({k}){end}"; k += 1
        try:
            if many:
                new.mkdir()
                for f in made: shutil.copyfile(f, new / re.sub(r"^(in|text|table|page)-", "", f.name))
            else: shutil.copyfile(made[0], new)
        except OSError as e: raise RuntimeError(f"Could not save in {folder}: {e.strerror}. Choose another folder")
        return str(new)
    finally: shutil.rmtree(work, ignore_errors=True)

def work_on(job):
    with ST.turn:      # one at a time
        try:
            job.state = "run"; job.name = convert(job); job.state = "done"
        except Stop: job.state = "stopped"
        except Exception as e: job.state, job.error = "error", str(e)[:400] if job.stop is False else ""
        job.t = time.time()

def start(path, to):
    for k in [k for k, j in ST.jobs.items() if j.state not in ("wait", "run") and time.time() - j.t > 900]: ST.jobs.pop(k, None)
    job = Job(path, to); ST.jobs[job.id] = job; threading.Thread(target=work_on, args=(job,), daemon=True).start(); return job

def handle(h, method):
    from urllib.parse import urlparse, parse_qs
    if method == "POST":
        d = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))) or b"{}")
        if h.headers.get("X-PhoneDeck") != "1": return h.send('{"error":"not allowed"}', code=403)      # another website cannot send this header
        if "repair" in d: open_up(); return h.send('{"ok":true}')
        if "cancel" in d:
            j = ST.jobs.get(d["cancel"]); j and j.cancel(); return h.send('{"ok":true}')
        if d.get("to") not in [t for _, l in targets(split(posixpath.basename(d.get("path", "")))[1]) for t in l]: return h.send('{"error":"That conversion is not possible"}', code=400)
        return h.send(json.dumps({"job": start(d["path"], d["to"]).id}))
    q = parse_qs(urlparse(h.path).query)
    if "job" in q: j = ST.jobs.get(q["job"][0]); return h.send(json.dumps(j.info() if j else {"state": "gone"}))
    h.send(json.dumps({"types": {e: targets(e) for e in [*KIND, "tar.gz"]}, "running": [j.info() for j in list(ST.jobs.values()) if j.state in ("wait", "run")]}))
