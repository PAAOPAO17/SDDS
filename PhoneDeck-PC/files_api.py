"""File vault living on the PHONE's storage (via adb): browse, view, organize, tag, convert."""
import hashlib, json, mimetypes, os, re, posixpath, shlex, shutil, subprocess, tempfile, time, urllib.parse
from pathlib import Path

from paths import ROOT
VAULT = "/sdcard/PhoneDeck"            # change this to move the vault
ADB = os.environ.get("ADB", "adb")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CACHE = ROOT / "cache"; CACHE.mkdir(exist_ok=True)
TAGS = ROOT / "tags.json"
CATS = {  # edit/add categories here
    "Photos": "jpg jpeg png gif webp bmp heic",
    "Documents": "pdf doc docx odt txt rtf xls xlsx csv ppt pptx md html",
    "Videos": "mp4 mkv mov avi webm",
    "Audio": "mp3 wav flac m4a ogg",
    "Archives": "zip rar 7z tar gz"}
IMG = set(CATS["Photos"].split())
q = shlex.quote

def cat(name):
    e = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return next((c for c, x in CATS.items() if e in x.split()), "Other")

def adb(*a, timeout=300):
    r = subprocess.run([ADB, *a], capture_output=True, timeout=timeout, creationflags=NOWIN)
    return r.stdout.decode("utf-8", "replace")

def sh(cmd): return adb("shell", cmd)

def full(rel):
    rel = posixpath.normpath("/" + rel).lstrip("/")      # blocks ../ escapes
    return (f"{VAULT}/{rel}" if rel else VAULT), rel

def tags():
    try: return json.loads(TAGS.read_text())
    except Exception: return {}

def retag(old, new):
    t = tags()
    if old in t: t[new] = t.pop(old); TAGS.write_text(json.dumps(t))

def listing(rel):
    p, rel = full(rel)
    sh(f"mkdir -p {q(VAULT)}")
    t, items = tags(), []
    for line in sh(f"ls -la {q(p)}").splitlines():
        f = line.split(None, 7)
        if len(f) < 8 or f[7].startswith("."): continue
        name, d = f[7], f[0][0] == "d"
        items.append({"name": name, "dir": d, "size": int(f[4]) if f[4].isdigit() else 0,
                      "mtime": f"{f[5]} {f[6]}", "cat": "Folder" if d else cat(name),
                      "tags": t.get(f"{rel}/{name}".lstrip("/"), [])})
    df = sh("df -h /sdcard").splitlines()
    return {"path": rel, "items": items, "free": df[-1].split()[3] if len(df) > 1 else "?"}

def raw(h, rel):
    p, _ = full(rel)
    h.send_response(200)
    h.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
    h.end_headers()
    pr = subprocess.Popen([ADB, "exec-out", f"cat {q(p)}"], stdout=subprocess.PIPE, creationflags=NOWIN)
    shutil.copyfileobj(pr.stdout, h.wfile, 1 << 16)

def thumb(h, rel, m):
    p, _ = full(rel)
    f = CACHE / (hashlib.md5((p + m).encode()).hexdigest() + ".jpg")
    if not f.exists():
        from PIL import Image, ImageOps
        d = Path(tempfile.mkdtemp()); tmp = d / "x"
        adb("pull", p, str(tmp))
        im = ImageOps.exif_transpose(Image.open(tmp)); im.thumbnail((360, 360))
        im.convert("RGB").save(f, "JPEG", quality=80)
        shutil.rmtree(d)
    h.send(f.read_bytes(), "image/jpeg")

def soffice():
    return shutil.which("soffice") or next((x for x in (
        r"C:\Program Files\LibreOffice\program\soffice.exe", "/usr/bin/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice") if os.path.exists(x)), None)

def convert(rel, to):
    p, _ = full(rel)
    work = Path(tempfile.mkdtemp()); src = work / posixpath.basename(p)
    adb("pull", p, str(src))
    ext = src.suffix.lower().lstrip("."); out = work / f"{src.stem}.{to}"
    if ext in IMG and to in ("pdf", "png", "jpg"):
        from PIL import Image
        Image.open(src).convert("RGB").save(out, "JPEG" if to == "jpg" else to.upper())
    else:
        exe = soffice()
        if not exe: raise RuntimeError("Install LibreOffice on the PC for document conversion")
        cmd = [exe, "--headless", "--convert-to", "docx:MS Word 2007 XML" if to == "docx" else to,
               "--outdir", str(work), str(src)]
        if ext == "pdf": cmd[2:2] = ["--infilter=writer_pdf_import"]
        subprocess.run(cmd, capture_output=True, timeout=300, creationflags=NOWIN)
    if not out.exists(): raise RuntimeError("Conversion failed or unsupported for this file")
    adb("push", str(out), posixpath.dirname(p) + "/" + out.name)
    shutil.rmtree(work)
    return out.name

def op(d):
    o = d["op"]; p, rel = full(d.get("path", "")); base = posixpath.basename(p)
    if o == "mkdir": sh(f"mkdir -p {q(p + '/' + d['name'])}")
    elif o == "rename":
        sh(f"mv {q(p)} {q(posixpath.dirname(p) + '/' + d['name'])}")
        retag(rel, posixpath.join(posixpath.dirname(rel), d["name"]))
    elif o == "move":
        dp, drel = full(d.get("to", ""))
        sh(f"mkdir -p {q(dp)}; mv {q(p)} {q(dp + '/')}")
        retag(rel, f"{drel}/{base}".lstrip("/"))
    elif o == "delete":   # goes to .Trash inside the vault, not erased
        sh(f"mkdir -p {q(VAULT + '/.Trash')}; mv {q(p)} {q(VAULT + '/.Trash/' + str(int(time.time())) + '_' + base)}")
    elif o == "restore":
        clean = re.sub(r"^\d+_", "", base)
        sh(f"mv -n {q(p)} {q(VAULT + '/' + clean)}")
    elif o == "purge":
        if rel.startswith(".Trash/"): sh(f"rm -rf {q(p)}")
    elif o == "emptytrash": sh(f"rm -rf {q(VAULT + '/.Trash')}/*")
    elif o == "save":
        td = Path(tempfile.mkdtemp()); f = td / base
        f.write_text(d["text"], encoding="utf-8"); adb("push", str(f), p); shutil.rmtree(td)
    elif o == "tag":
        t = tags(); cur = t.get(rel, []); tg = d["tag"]
        cur.remove(tg) if tg in cur else cur.append(tg)
        t[rel] = cur; TAGS.write_text(json.dumps(t))
    elif o == "organize":
        for i in listing(rel)["items"]:
            if not i["dir"]:
                dst = f"{p}/{i['cat']}"
                sh(f"mkdir -p {q(dst)}; mv {q(p + '/' + i['name'])} {q(dst + '/')}")
    elif o == "convert": return {"ok": True, "name": convert(rel, d["to"])}
    return {"ok": True}

def handle(h, method):
    u = urllib.parse.urlparse(h.path)
    a = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    r = u.path.rsplit("/", 1)[-1]
    try:
        if method == "GET":
            if r == "list": return h.send(json.dumps(listing(a.get("path", ""))))
            if r == "raw": return raw(h, a["path"])
            if r == "thumb": return thumb(h, a["path"], a.get("m", ""))
            return h.send('{"error":"not found"}', code=404)
        body = h.rfile.read(int(h.headers.get("Content-Length", 0)))
        if r == "upload":
            d = Path(tempfile.mkdtemp()); f = d / os.path.basename(a["name"]); f.write_bytes(body)
            adb("push", str(f), full(a.get("path", ""))[0] + "/"); shutil.rmtree(d)
            return h.send('{"ok":true}')
        h.send(json.dumps(op(json.loads(body))))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
