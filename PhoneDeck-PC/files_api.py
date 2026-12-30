"""File vault living on the PHONE's storage (via adb): browse, view, organize, tag, convert."""
import hashlib, io, json, mimetypes, os, re, posixpath, shlex, shutil, socket, struct, subprocess, tempfile, threading, time, urllib.parse
from pathlib import Path

from paths import ROOT, DATA
VAULT = "/sdcard/PhoneDeck"            # change this to move the vault
ADB = os.environ.get("ADB") or next((str(p) for p in (ROOT.parent / "platform-tools" / "adb.exe", ROOT / "platform-tools" / "adb.exe") if p.exists()), "adb")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CACHE = DATA / "cache"; CACHE.mkdir(exist_ok=True)
TAGS = DATA / "tags.json"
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

def phone(cmd, timeout=300, ask=""):
    """Runs a command on the phone and returns the open connection its output arrives on. Talks to the adb server directly: starting adb.exe for each question took most of the time."""
    s = socket.create_connection(("127.0.0.1", int(os.environ.get("ANDROID_ADB_SERVER_PORT", 5037))), 3)
    try:
        s.settimeout(timeout); dev = os.environ.get("ANDROID_SERIAL")
        for ask in ("host:transport:" + dev if dev else "host:transport-any", ask or "exec:{ " + cmd + "\n} 2>/dev/null"):
            b = ask.encode(); s.sendall(b"%04x" % len(b) + b); r = b""
            while len(r) < 4:
                x = s.recv(4 - len(r))
                if not x: break
                r += x
            if r != b"OKAY": raise OSError("adb did not take the command")
        return s
    except Exception: s.close(); raise

def fetch(path):
    """One file as bytes, over adb's own file transfer: for a big photo about three times as fast as reading what cat prints."""
    try:
        with phone("", ask="sync:") as s, s.makefile("rb") as f:
            b = path.encode(); s.sendall(b"RECV" + struct.pack("<I", len(b)) + b); out = []
            while True:
                k = f.read(8); n = struct.unpack("<I", k[4:])[0] if len(k) == 8 else 0
                if k[:4] == b"DONE": return b"".join(out)
                if k[:4] != b"DATA": raise OSError("no such file, or the cable came out")
                x = f.read(n); out.append(x)
                if len(x) < n: raise OSError("the cable came out")
    except OSError: return read_phone(f"cat {q(path)}")

def read_phone(cmd):
    """The whole output, as bytes. When the direct way does not work (adb server not started yet), adb.exe does it, and starts the server."""
    try:
        with phone(cmd) as s, s.makefile("rb") as f: return f.read()
    except OSError:
        return subprocess.run([ADB, "exec-out", cmd], capture_output=True, timeout=300, creationflags=NOWIN).stdout

def _pc_size(p):      # (files, bytes) of a PC file or folder
    p = Path(p); fs = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
    return len(fs), sum(f.stat().st_size for f in fs)

def _phone_size(path):      # the same, as it is on the phone right now
    out = sh(f"find {q(path)} -type f -exec stat -c %s {{}} +").split()
    return len(out), sum(int(x) for x in out if x.isdigit())

def drive_type(p):      # 3 = fixed disk (has a Recycle Bin); 2 = USB stick, 4 = network ...
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(os.path.abspath(p))[0] + "\\")

def _shell_recycle(p):      # the call Explorer itself uses
    import ctypes
    class Op(ctypes.Structure):      # SHFILEOPSTRUCTW
        _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
        _fields_ = [("hwnd", ctypes.c_void_p), ("func", ctypes.c_uint), ("src", ctypes.c_wchar_p), ("dst", ctypes.c_wchar_p), ("flags", ctypes.c_ushort), ("aborted", ctypes.c_int), ("map", ctypes.c_void_p), ("title", ctypes.c_wchar_p)]
    op = Op(None, 3, p + "\0", None, 0x40 | 0x10 | 0x400 | 4, False, None, None)      # delete, undoable (Recycle Bin), no questions, no windows
    c = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return "" if c == 0 else "Explorer call: " + {0x78: "access denied", 0x79: "path too deep", 0x7C: "invalid path", 0x81: "name too long", 0x402: "unknown error", 0x10000: "error on the destination"}.get(c, hex(c))

def _ps_recycle(p):      # second try
    import base64
    ps = "Add-Type -AssemblyName Microsoft.VisualBasic;[Microsoft.VisualBasic.FileIO.FileSystem]::Delete%s('%s','OnlyErrorDialogs','SendToRecycleBin')" % ("Directory" if os.path.isdir(p) else "File", p.replace("'", "''"))
    r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", base64.b64encode(ps.encode("utf-16-le")).decode()], capture_output=True, stdin=subprocess.DEVNULL, timeout=300, creationflags=NOWIN)
    e = r.stderr.decode("utf-8", "replace")
    if e.startswith("#< CLIXML"):      # PowerShell wraps errors in XML when its output is captured
        import html
        e = " ".join(re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), html.unescape(" ".join(re.findall(r'<S S="Error">(.*?)</S>', e, re.S)))).split())
    return "PowerShell: " + (e.strip() or f"code {r.returncode}")[:220] if r.returncode else ""

def recycle(p):
    """PC original to the Recycle Bin (so a move can be undone). Returns "" once it is gone, "nobin" when its drive has no Recycle Bin (USB stick, network: it would
    be deleted for good, so the caller decides), else why Windows refused."""
    p = os.path.abspath(p)
    if drive_type(p) != 3: return "nobin"
    why = []
    for how in (_shell_recycle, _ps_recycle):
        try: why.append(how(p))
        except Exception as e: why.append(str(e)[:140])
        if not os.path.exists(p): return ""
    return " / ".join(w for w in why if w) or "Windows did not remove it"

def erase(paths):      # for good: only after the phone was checked and the person said yes
    def rw(f, p, _): os.chmod(p, 0o700); f(p)      # a read-only file must not stop it
    for p in paths:
        if os.path.isdir(p): shutil.rmtree(p, onerror=rw)
        else: os.chmod(p, 0o700); os.remove(p)

def fix_access(paths):
    """Windows said this account may not delete them. As administrator (a Windows prompt appears, the person confirms): take ownership and give this account full
    control. Nothing is deleted here. Returns "" or what went wrong."""
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
    d = Path(tempfile.mkdtemp()); bat, log = d / "fix.cmd", d / "fix.log"
    bat.write_text("@echo off\r\nchcp 65001 >nul\r\n" + "".join(
        f'takeown /f "{p}" {"/r /d y " if os.path.isdir(p) else ""}>> "{log}" 2>&1\r\nicacls "{p}" /grant "{user}:F" /t /c >> "{log}" 2>&1\r\n' for p in map(os.path.abspath, paths)), encoding="utf-8")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", f"Start-Process -FilePath '{bat}' -Verb RunAs -Wait -WindowStyle Hidden"], capture_output=True, stdin=subprocess.DEVNULL, timeout=900, creationflags=NOWIN)
    out = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""; shutil.rmtree(d, ignore_errors=True)
    return "" if "SUCCESS" in out.upper() or not r.returncode else "the administrator prompt was cancelled or refused"

def push(src, dest, move=False):
    """Copy a PC file or folder into the phone folder `dest` (ends with /). move=True: the PC original then goes to the Recycle Bin, but only once the phone holds
    every file with the same size. Returns (problem, ask): problem is "" when all is well; ask is (src, reason) when it is on the phone but the PC original could not go to the Recycle Bin."""
    adb("push", src, dest, timeout=3600)
    if not move: return "", None
    n = os.path.basename(os.path.normpath(src)); want, got = _pc_size(src), _phone_size(dest + n)
    if not want[0] or want != got: return f"{n}: not on the phone completely ({got[0]} of {want[0]} files), so it was left on the PC", None
    r = recycle(src)
    return ("", (src, "its drive has no Recycle Bin (USB stick or network)" if r == "nobin" else r)) if r else ("", None)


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
    t, items = tags(), []
    # through cat: written straight to this connection, ls puts a backslash before every space in a name
    out, _, df = read_phone(f"[ -d {q(VAULT)} ] || mkdir -p {q(VAULT)}; ls -la {q(p)} | cat; echo; echo //free; df -h /sdcard").decode("utf-8", "replace").rpartition("\n//free")
    for line in out.splitlines():
        f = line.split(None, 7)
        if len(f) < 8 or f[7].startswith("."): continue
        name, d = f[7], f[0][0] == "d"
        items.append({"name": name, "dir": d, "size": int(f[4]) if f[4].isdigit() else 0,
                      "mtime": f"{f[5]} {f[6]}", "cat": "Folder" if d else cat(name),
                      "tags": t.get(f"{rel}/{name}".lstrip("/"), [])})
    df = df.strip().splitlines()
    return {"path": rel, "items": items, "free": df[-1].split()[3] if len(df) > 1 else "?"}

def dupes(rel=""):
    """Identical files (same content) under a folder, recursively: [{"size", "files": [rel paths]}], biggest waste first.
    Only files that share a size are hashed (md5sum on the phone), so it stays fast. Hidden items (.Trash...) are skipped."""
    p, _ = full(rel); cut = len(VAULT) + 1
    by = {}
    for line in adb("shell", f"find {q(p)} -type f -size +0 -not -path '*/.*' -exec stat -c '%s|%n' {{}} +", timeout=900).splitlines():
        n, _, f = line.partition("|")
        if n.isdigit() and f.startswith(VAULT + "/"): by.setdefault(int(n), []).append(f)
    same, size_of = {}, {}
    cands = [(n, f) for n, fs in by.items() if len(fs) > 1 for f in fs]
    i = 0
    while i < len(cands):          # md5sum in batches that fit one shell line
        batch, L = [], 0
        while i < len(cands) and (not batch or (L < 5000 and len(batch) < 60)): batch.append(cands[i]); L += len(cands[i][1]) + 3; i += 1
        for line in adb("shell", "md5sum -- " + " ".join(q(f) for _, f in batch), timeout=1800).splitlines():
            h, f = line[:32], line[34:]
            if len(h) == 32 and f: same.setdefault(h, []).append(f[cut:])
    for n, fs in by.items():
        for f in fs: size_of[f[cut:]] = n
    out = [{"size": size_of[fs[0]], "files": sorted(fs)} for fs in same.values() if len(fs) > 1]
    return sorted(out, key=lambda g: -g["size"] * (len(g["files"]) - 1))

def raw(h, rel, keep=False):
    """The file itself. A video or a song may ask for a part of it, so it starts at once and you can jump in it."""
    p, _ = full(rel)
    if cat(p) == "Photos" and not h.headers.get("Range"):
        b = fetch(p)
        return h.send(b, mimetypes.guess_type(p)[0] or "application/octet-stream", cache="private, max-age=86400" if keep else "no-store") if b else h.send('{"error":"not found"}', code=404)
    m = re.fullmatch(r"bytes=(\d+)-(\d*)", h.headers.get("Range") or "")
    a = int(m[1]) if m else 0; n = int(m[2]) - a + 1 if m and m[2] else 0
    if n < 0: m, a, n = None, 0, 0
    cut = (f"tail -c +{a + 1} {q(p)}" if a else f"cat {q(p)}") + (f" | head -c {n}" if n else "")
    cmd = f"stat -c %s {q(p)}; {cut}"; pr = None
    try: s = phone(cmd); f = s.makefile("rb", 1 << 18)
    except OSError: s = None; pr = subprocess.Popen([ADB, "exec-out", cmd], stdout=subprocess.PIPE, creationflags=NOWIN); f = pr.stdout
    try:
        size = f.readline().strip()
        if not size.isdigit(): return h.send('{"error":"not found"}', code=404)
        size = int(size)
        if m and a >= size:
            h.send_response(416); h.send_header("Content-Range", f"bytes */{size}"); h.send_header("Content-Length", "0"); return h.end_headers()
        left = min(n or size, size - a)
        h.send_response(206 if m else 200)
        h.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
        h.send_header("Accept-Ranges", "bytes"); h.send_header("Content-Length", str(left))
        h.send_header("Cache-Control", "private, max-age=86400" if keep else "no-store")
        if m: h.send_header("Content-Range", f"bytes {a}-{a + left - 1}/{size}")
        h.end_headers(); h.connection.settimeout(None)      # a paused video takes no data for a long time
        try:
            while left:
                b = f.read1(min(left, 1 << 18))
                if not b: h.close_connection = True; break      # the cable came out: the browser must not wait for the rest
                h.wfile.write(b); left -= len(b)
            h.connection.settimeout(h.timeout)
        except OSError: h.close_connection = True      # the player jumped elsewhere or was closed
    finally:
        f.close()
        if s: s.close()
        if pr: pr.kill()

_THUMBS = threading.BoundedSemaphore(3)      # three pictures at a time: the PC and the cable stay free for the rest

def thumb(h, rel, m):
    p, _ = full(rel)
    f = CACHE / (hashlib.md5((p + m).encode()).hexdigest() + ".jpg")
    if not f.exists():
        from PIL import Image, ImageOps
        with _THUMBS:
            if not f.exists():
                im = Image.open(io.BytesIO(fetch(p))); im.draft("RGB", (360, 360))      # a JPEG is unpacked at a fraction of its size
                im = ImageOps.exif_transpose(im); im.thumbnail((360, 360))
                part = f.with_suffix(f".{threading.get_ident()}.part"); im.convert("RGB").save(part, "JPEG", quality=80); os.replace(part, f)
    h.send(f.read_bytes(), "image/jpeg", cache="private, max-age=31536000, immutable" if m else "no-store")      # m changes when the picture does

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

def sortable(rel, items=None):
    """The files that Organize would move in this one folder. Its folders stay, and so do photos that already are in a folder named Photos."""
    return [i for i in (listing(rel)["items"] if items is None else items) if not i["dir"] and i["cat"] != posixpath.basename(rel)]

def to_sort(rel, items=None):      # how many of each kind
    n = {}
    for i in sortable(rel, items): n[i["cat"]] = n.get(i["cat"], 0) + 1
    return n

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
        by = {}
        for i in sortable(rel): by.setdefault(i["cat"], []).append(q(p + "/" + i["name"]))
        for c, fs in by.items():      # many files in one command
            while fs:
                n, L = 0, 0
                while n < len(fs) and n < 60 and (not n or L + len(fs[n]) < 5000): L += len(fs[n]) + 1; n += 1
                sh(f"mkdir -p {q(p + '/' + c)}; mv -n {' '.join(fs[:n])} {q(p + '/' + c + '/')}"); fs = fs[n:]
    elif o == "convert": return {"ok": True, "name": convert(rel, d["to"])}
    return {"ok": True}

def handle(h, method):
    u = urllib.parse.urlparse(h.path)
    a = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    r = u.path.rsplit("/", 1)[-1]
    try:
        if method == "GET":
            if r == "list": return h.send(json.dumps(listing(a.get("path", ""))))
            if r == "raw": return raw(h, a["path"], bool(a.get("m")))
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
