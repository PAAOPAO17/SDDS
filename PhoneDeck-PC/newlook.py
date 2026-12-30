"""The New look of the DECK window: black and white, plain shapes, and a thin ring around what matters. It is a theme ("mono" is light, "monodark" is dark in settings.json), so the
phone deck and this window change together. studio.py sets S to itself before anything here is used; every tab stays the same code in both looks."""
import json, math, os, re, sys, threading, time, urllib.parse, urllib.request
import tkinter as tk
from paths import ROOT, DATA

S = None
COLOURS = {"mono": ("#ffffff", "#f3f3f4", "#e6e6e8", "#0a0a0b", "#66666b", "#0a0a0b"), "monodark": ("#0a0a0b", "#1b1b1d", "#2b2b2e", "#f7f7f8", "#9d9da3", "#f7f7f8")}
NAMES = "layout-grid moon smartphone folder repeat puzzle image archive contrast circle-arrow-up git-branch shield-check activity file-text arrow-up undo-2 sun sparkles skip-back skip-forward play pause trash-2 chevron-left chevron-right plus music star cloud-sun tv globe square-play gamepad-2 folders scan lock speaker mic monitor bitcoin satellite-dish heart-pulse gauge rotate-cw power keyboard audio-lines webcam hand eye disc-3".split()
MAP, WORDS = {"tv": ["Apps", "tv"], "music": ["Apps", "music"], "chrome": ["Apps", "globe"], "yt": ["Apps", "square-play"], "notepad": ["Apps", "gamepad-2"], "vault": ["PC", "folders"], "files": ["PC", "folder"], "play": ["Controls", "play"], "shot": ["Controls", "scan"], "lock": ["Controls", "lock"], "phoneaudio": ["Controls", "speaker"], "pkg-voicemod": ["Apps", "mic"], "pkg-monitor": ["PC", "monitor"], "pkg-diag": ["PC", "activity"], "pkg-crypto": ["Apps", "bitcoin"], "pkg-uimode": ["Controls", "contrast"], "pkg-audiodev": ["Controls", "satellite-dish"], "pkg-health": ["PC", "heart-pulse"], "pkg-guard": ["PC", "shield-check"], "pkg-fps": ["PC", "gauge"], "pkg-restartpc": ["Controls", "rotate-cw"], "pkg-shutdownpc": ["Controls", "power"], "pkg-wakescreen": ["Controls", "sun"], "pkg-rgbsync": ["Controls", "keyboard"], "pkg-lyricdoctor": ["PC", "audio-lines"], "pkg-webcam": ["Hands", "webcam"], "pkg-gesture": ["Hands", "hand"], "pkg-handcontrol": ["Hands", "eye"], "page-music-cinematic-fast": ["Apps", "disc-3"]}, [["steam", "gamepad-2"], ["youtube", "square-play"], ["brave|chrome|edge|browser|firefox", "globe"], ["notepad|word|docs", "file-text"], ["spotify", "music"], ["netflix", "tv"], ["game", "gamepad-2"], ["camera", "webcam"]]      # the same groups and icons as on the phone (pages/mono.html)
GROUPS = ["Apps", "PC", "Controls", "Hands"]
TABS = {"deck": "layout-grid", "idle": "moon", "live": "smartphone", "files": "folder", "conv": "repeat", "feat": "puzzle", "logos": "image", "backup": "archive", "look": "contrast", "upd": "circle-arrow-up", "git": "git-branch",
        "guard": "shield-check", "diag": "activity", "folder": "folder", "file": "file-text", "up": "arrow-up"}
FONT = [None]

def ready():
    """The letters are loaded for this program only (nothing is installed). True when Pillow and the pictures are there too, so the New look can be drawn."""
    if FONT[0] is None:
        FONT[0] = "Segoe UI"
        try:
            fs = [ROOT / "fonts" / f"Geist-{w}.ttf" for w in ("Regular", "Bold")]
            if os.name == "nt":
                import ctypes
                if all([ctypes.windll.gdi32.AddFontResourceExW(str(f), 0x10, 0) for f in fs]): FONT[0] = "Geist"
            elif all(f.is_file() for f in fs): FONT[0] = "Geist"
        except Exception: pass
    try: import PIL.ImageTk
    except Exception: return False
    return (ROOT / "fonts" / "newlook-icons.png").is_file()

def group(b):
    if b.get("group"): return b["group"]
    p = b.get("page") or ""
    return MAP[b["id"]][0] if p in ("Apps", "Controls", "Main", "") and b.get("id") in MAP else p or "Main"
def icon_of(b):
    l = (b.get("label") or "").lower(); w = next((w for w in WORDS if re.search(w[0], l)), None)
    return w[1] if w else MAP[b["id"]][1] if b.get("id") in MAP else None

# ---------------------------------------------------------------- pictures
_pic, _src = {}, {}
def _keep(key, make):
    if key not in _pic:
        if len(_pic) > 600: _pic.clear()
        _pic[key] = make()
    return _pic[key]
def _open(name):
    from PIL import Image
    if name not in _src: _src[name] = Image.open(ROOT / "fonts" / name); _src[name].load(); _src[name] = _src[name].convert("L" if "icons" in name else "RGBA")
    return _src[name]
def icon(name, size, col):
    name = TABS.get(name, name)
    if name not in NAMES: return None
    def make():
        from PIL import Image, ImageTk
        i = NAMES.index(name); m = _open("newlook-icons.png").crop((i % 10 * 96, i // 10 * 96, i % 10 * 96 + 96, i // 10 * 96 + 96)).resize((size, size), Image.LANCZOS); im = Image.new("RGBA", m.size, col); im.putalpha(m); return ImageTk.PhotoImage(im)
    return _keep(("i", name, size, col), make)
def cover(d):
    """The cover of the song that is on, as a round grey picture. d is [size, id, bytes]; None when it has none."""
    def make():
        import io
        from PIL import Image, ImageDraw, ImageOps, ImageTk
        n = d[0]; im = ImageOps.fit(Image.open(io.BytesIO(d[2])).convert("L"), (n, n), Image.LANCZOS); m = Image.new("L", (n * 4, n * 4), 0); ImageDraw.Draw(m).ellipse((0, 0, n * 4 - 1, n * 4 - 1), fill=255)
        im = im.convert("RGBA"); im.putalpha(m.resize((n, n), Image.LANCZOS)); return ImageTk.PhotoImage(im)
    try: return _keep(("cover", d[0], d[1]), make)
    except Exception: return None
def plate(w, h, r, col, alpha=1.0):
    """A rounded rectangle with smooth corners."""
    def make():
        from PIL import Image, ImageDraw, ImageTk
        R = r * 4; c = Image.new("L", (R * 2, R * 2), 0); ImageDraw.Draw(c).ellipse((0, 0, R * 2 - 1, R * 2 - 1), fill=255); c = c.resize((r * 2, r * 2), Image.LANCZOS); m = Image.new("L", (w, h), 255)
        for sx, x in ((0, 0), (r, w - r)):
            for sy, y in ((0, 0), (r, h - r)): m.paste(c.crop((sx, sy, sx + r, sy + r)), (x, y))
        if alpha < 1: m = m.point(lambda v: int(v * alpha))
        im = Image.new("RGBA", (w, h), col); im.putalpha(m); return ImageTk.PhotoImage(im)
    return _keep(("p", w, h, r, col, alpha), make)
_base = {}
def ring(size, p, bg, ink, spin=0.0, boot=1.0):
    """The ring: a thin circle, short marks, and how far something is (p, 0 to 1; None = no line)."""
    from PIL import Image, ImageDraw, ImageTk
    q = 3; Z = size * q; c = Z / 2; R = c - 7 * q; mix = S._mix
    def arc(d, r, a, b, w, f): r += w * q / 2; d.arc((c - r, c - r, c + r, c + r), a - 90, b - 90, fill=f, width=max(1, round(w * q)))
    def dot(d, a, r, rad, f): x, y = c + r * math.sin(math.radians(a)), c - r * math.cos(math.radians(a)); d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=f)
    k = (size, bg, ink)
    if k not in _base:
        if len(_base) > 3: _base.clear()
        im = Image.new("RGB", (Z, Z), bg); d = ImageDraw.Draw(im); arc(d, R, 0, 360, 2, mix(bg, ink, .14)); r1, f = R * .92, mix(bg, ink, .3)
        for i in range(72):
            a = math.radians(i * 5); r2 = r1 - R * .035; d.line((c + r1 * math.sin(a), c - r1 * math.cos(a), c + r2 * math.sin(a), c - r2 * math.cos(a)), fill=f, width=round(1.5 * q))
        _base[k] = im
    im = _base[k].copy()
    if p is not None:
        d = ImageDraw.Draw(im); a = max(.4, 360 * min(1, max(0, p)) * boot); arc(d, R, 0, a, 3, ink); dot(d, 0, R, 1.5 * q, ink); dot(d, a, R, 4.5 * q, ink)
    return ImageTk.PhotoImage(im.resize((size, size), Image.BOX))

# ---------------------------------------------------------------- the song that is on, asked in the background only while the window is in view
NOW, _poll, _art = {"at": 0.0}, [], []
def _ask(path, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{S.PORT}{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=4) as f: return json.loads(f.read() or b"{}")
def _poller():
    while True:
        if time.monotonic() - _poll[0] < 3:
            try: d = _ask("/api/music/now"); d["at"] = time.monotonic()
            except Exception: d = {"at": time.monotonic()}
            k = (d.get("id"), d.get("artv")) if d.get("active") and d.get("art") else None
            if k and _art[:1] != [k]:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{S.PORT}/api/music/art?" + urllib.parse.urlencode({"k": k[0], "v": k[1]}), timeout=4) as f: _art[:] = [k, f.read()]
                except Exception: _art[:] = [k, b""]
            d["cover"] = bool(k and _art[1]); NOW.clear(); NOW.update(d)
        time.sleep(2 if NOW.get("active") else 4)
def playing(): return bool(NOW.get("active") and NOW.get("playing"))
def _where():
    if not NOW.get("active") or not NOW.get("dur"): return None
    return min(1, (NOW.get("pos", 0) + (time.monotonic() - NOW["at"] if NOW.get("playing") else 0)) / NOW["dur"])

# ---------------------------------------------------------------- the widgets under the ring: volume, this PC and the phone, also asked only while they are in view
SYS, _hist, _vol = {}, {"cpu": [], "ram": []}, {"v": None, "mute": False, "at": 0.0, "want": None, "busy": False}
def _phone():
    """The phone on the cable, asked from the running adb (no new program is started): its name, "allow" while it waits for permission, "stuck" when adb gives no answer, "" without a phone."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 5037), 1) as s:
            s.settimeout(2); s.sendall(b"000ehost:devices-l"); b = b""
            while True:
                x = s.recv(4096)
                if not x: break
                b += x
                if len(b) >= 8 and len(b) >= 8 + int(b[4:8], 16): break
        rows = [l.split() for l in b[8:].decode("utf-8", "replace").splitlines() if len(l.split()) > 1]
        for r in rows:
            if r[1] == "device": return next((x[6:].replace("_", " ") for x in r if x.startswith("model:")), "Phone")
        return "allow" if any(r[1] == "unauthorized" for r in rows) else ""
    except TimeoutError: return "stuck"
    except (OSError, ValueError): return ""
def _watch():
    n = 0
    while True:
        if time.monotonic() - _poll[0] < 3:
            try: d = _ask("/api/stats"); SYS.update(cpu=round(d["cpu"]), ram=round(d["ram"]), disk=round(d["disk"]), up=int(d["uptime"])); [(h.append(SYS[k]), h.__delitem__(slice(0, -40))) for k, h in _hist.items()]
            except Exception: SYS.pop("cpu", None); SYS.pop("ram", None)
            hot = SYS.get("cpu", 0) >= 85      # the PC is busy with something else: ask and draw less
            if time.monotonic() - _vol["at"] > 2 and (not hot or n % 2 == 0):
                try: d = _ask("/api/x/volume"); _vol.update(v=d.get("v") if d.get("ok") else None, mute=bool(d.get("mute"))) if time.monotonic() - _vol["at"] > 2 else None
                except Exception: _vol["v"] = None
            if n % 4 == 0: SYS["phone"] = _phone()
            n += 1; SYS["n"] = n
        time.sleep(5 if SYS.get("cpu", 0) >= 85 else 3)
def _set_volume():
    """Sends the newest volume only, so dragging never makes a queue."""
    if _vol["busy"]: return
    _vol["busy"] = True
    def work():
        try:
            while _vol["want"]: w, _vol["want"] = _vol["want"], None; _ask("/api/x/volume?act=" + w[0], w[1])
        except Exception: pass
        finally: _vol["busy"] = False
    threading.Thread(target=work, daemon=True).start()
def _span(s): d, h, m = s // 86400, s // 3600 % 24, s // 60 % 60; return f"{d} d {h} h" if d else f"{h} h {m} min" if h else f"{m} min"
def spark(w, h, vals, bg, ink):
    """The last minute or so as a thin line that ends in a dot."""
    from PIL import Image, ImageDraw, ImageTk
    q = 3; im = Image.new("RGB", (w * q, h * q), bg); d = ImageDraw.Draw(im); y = lambda v: (h - 4 - (h - 8) * min(100, max(0, v)) / 100) * q; n = max(7, len(vals) - 1); x = lambda i: (4 + (w - 9) * i / n) * q
    d.line((x(0), y(0), x(n), y(0)), fill=S._mix(bg, ink, .16), width=q); p = [(x(n - len(vals) + 1 + i), y(v)) for i, v in enumerate(vals)]
    if len(p) > 1: d.line(p, fill=S._mix(bg, ink, .7), width=round(1.6 * q), joint="curve")
    if p: r = 2.6 * q; d.ellipse((p[-1][0] - r, p[-1][1] - r, p[-1][0] + r, p[-1][1] + r), fill=ink)
    return ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
def slider(w, h, p, bg, ink, big):
    from PIL import Image, ImageDraw, ImageTk
    q = 4; im = Image.new("RGB", (w * q, h * q), bg); d = ImageDraw.Draw(im); c = h * q // 2; a, b = 8 * q, (w - 8) * q; x = a + (b - a) * p; r = 2 * q; d.rounded_rectangle((a - r, c - r, b + r, c + r), r, fill=S._mix(bg, ink, .2)); d.rounded_rectangle((a - r, c - r, x + r, c + r), r, fill=ink); r = (8 if big else 6.5) * q; d.ellipse((x - r, c - r, x + r, c + r), fill=ink)
    return ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))

class Side(tk.Canvas):
    """The card on the right: the cover in its ring (the date when nothing plays), the song, and the music buttons. note(): what to say when nothing plays."""
    def __init__(self, parent, note=lambda: ("Nothing playing", "")):
        super().__init__(parent, bg=S.BG, highlightthickness=0, width=300); self.note, self.said, self.p, self.R, self.hov, self.guest = note, None, 0.0, 236, None, None; f = S.FUI; self.gw = self.create_window(0, 0, state="hidden")
        self.create_image(0, 0, anchor="nw", tags="card"); self.create_image(0, 0, tags="ring"); self.create_image(0, 0, tags="pic"); self.create_text(0, 0, tags="day", fill=S.TX, font=(f, -64)); self.create_text(0, 0, tags="week", fill=S.MU, font=(f, -15))
        self.create_text(0, 0, tags="cap", fill=S.TX, font=(f, -20, "bold"), justify="center", anchor="n"); self.create_text(0, 0, tags="sub", fill=S.MU, font=(f, -14), justify="center", anchor="n")
        for n in ("prev", "play", "next"):
            self.create_image(0, 0, tags=(n, "ctl", n + "_b")); self.create_image(0, 0, tags=(n, "ctl", n + "_i")); self.tag_bind(n, "<Button-1>", lambda e, n=n: self.press(n)); self.tag_bind(n, "<Enter>", lambda e, n=n: self.over(n)); self.tag_bind(n, "<Leave>", lambda e: self.over(None))
        self.bind("<Configure>", lambda e: self.lay())
        self.wg, self.wsaid, self.drag = {}, {}, False
        for n, page in (("vol", None), ("cpu", "diag"), ("ram", "diag"), ("phone", "live"), ("disk", "diag"), ("up", "diag")):
            g = "w_" + n; self.create_image(0, 0, anchor="nw", tags=("wg", g, g + "_p")); self.create_image(0, 0, anchor="nw", tags=("wg", g, g + "_g")); self.create_image(0, 0, tags=("wg", g, g + "_i")); self.create_text(0, 0, anchor="w", tags=("wg", g, g + "_t"), fill=S.MU, font=(f, -13)); self.create_text(0, 0, anchor="w", tags=("wg", g, g + "_v"), fill=S.TX, font=(f, -15 if n == "phone" else -14 if n == "vol" else -22, "bold"))
            if page: self.tag_bind(g, "<Button-1>", lambda e, page=page: self.open(page)); self.tag_bind(g, "<Enter>", lambda e, n=n: self.lit(n)); self.tag_bind(g, "<Leave>", lambda e: self.lit(None))
        self.tag_bind("w_vol_g", "<Button-1>", self.pull); self.tag_bind("w_vol_g", "<B1-Motion>", self.pull); self.tag_bind("w_vol_g", "<ButtonRelease-1>", lambda e: self.let()); self.tag_bind("w_vol_i", "<Button-1>", lambda e: self.quiet()); self.bind("<MouseWheel>", lambda e: "vol" in self.wg and _vol["v"] is not None and self.wg["vol"][1] <= e.y <= self.wg["vol"][1] + self.wg["vol"][3] and self.loud(_vol["v"] + (2 if e.delta > 0 else -2)) or None)
        for x in ("w_vol_g", "w_vol_i"): self.tag_bind(x, "<Enter>", lambda e: self.configure(cursor="hand2")); self.tag_bind(x, "<Leave>", lambda e: self.configure(cursor=""))
        self.itemconfigure("wg", state="hidden")
        if not _poll: _poll.append(0.0); [threading.Thread(target=w, daemon=True).start() for w in (_poller, _watch)]
        self.after(200, self.tick)
    def host(self, w):
        """A page's own widget (it has fit(radius)) in the place of the ring, or None for the ring and the date. The song stays below it."""
        if w is self.guest: return
        self.guest = w; [self.itemconfigure(t, state="hidden" if w else "normal") for t in ("ring", "pic", "day", "week")]; self.itemconfigure(self.gw, state="normal" if w else "hidden", window=w or ""); self.configure(width=340 if w else 300); self.lay()
    def lay(self):
        W, H = self.winfo_width(), self.winfo_height()
        if W < 60 or H < 60: return
        self.R = max(150, min(228, W - 64, H - 210)) if not self.guest else max(220, min(W - 20, H - 210)) // 2 * 2; self.cx = W // 2; self.cy = (12 if self.guest else 30) + self.R // 2; self.itemconfigure("card", image=plate(W, H, 20, S.S1)); [self.coords(t, self.cx, self.cy) for t in ("ring", "pic")]; self.coords("day", self.cx, self.cy - 10); self.coords("week", self.cx, self.cy + 34)
        self.wg = {}; self.coords("cap", self.cx, self.cy + self.R // 2 + 20); self.itemconfigure("cap", width=W - 40); self.itemconfigure("sub", width=W - 48); self.said = None; self.say(); self.draw()
        if self.guest: self.coords(self.gw, self.cx, self.cy); self.guest.R != self.R // 2 and (self.guest.fit(self.R // 2), self.guest.draw())
    def say(self):
        on = bool(NOW.get("active")); cap, sub = (NOW.get("title") or "Music", NOW.get("artist") or "") if on else ("", "") if self.guest else self.note()
        now = (cap, sub, on, playing(), self.hov, on and NOW.get("cover") and _art[0], time.strftime("%d"))
        if now == self.said: return
        self.said = now; short = lambda t, n: t if len(t) <= n else t[:n - 1].rstrip() + "…"; im = (now[5] and cover([round(self.R * .66), _art[0], _art[1]]) or icon("music", 54, S.MU)) if on else ""
        self.itemconfigure("pic", image=im); self.itemconfigure("day", text="" if on else str(time.localtime().tm_mday)); self.itemconfigure("week", text="" if on else time.strftime("%A"))
        self.itemconfigure("cap", text=short(cap, 44)); self.itemconfigure("sub", text=short(sub, 96)); b = self.bbox("cap") or (0, 0, 0, self.cy + self.R // 2 + 20); self.coords("sub", self.cx, b[3] + 5); y = (self.bbox("sub") or b)[3] + 38
        room = y + 26 < self.winfo_height()
        for n, x, w, ic in (("prev", -64, 44, "skip-back"), ("play", 0, 62, "pause" if playing() else "play"), ("next", 64, 44, "skip-forward")):
            self.itemconfigure(n, state="normal" if on and room else "hidden"); self.coords(n + "_b", self.cx + x, y); self.coords(n + "_i", self.cx + x, y); big = n == "play"
            self.itemconfigure(n + "_b", image=plate(w, 42, 11, S._mix(S.AC, S.BG, .15) if big and self.hov == n else S.AC if big else S.S2 if self.hov == n else S.S1)); self.itemconfigure(n + "_i", image=icon(ic, 20, S.BG if big else S.TX))
        self.widgets((y + 21 if on and room else (self.bbox("sub") or b)[3] if sub or cap else self.cy + self.R // 2) + 22)
    # ---- the widgets: they stand on the bottom of the card, and the less important ones leave first when it is low
    def widgets(self, top):
        W, H = self.winfo_width(), self.winfo_height(); gap, x, w = 10, 16, W - 32; half = (w - gap) // 2; room = H - 16 - top; rows, used = [], 0
        for r, lo, hi in ((("vol",), 70, 78), (("cpu", "ram"), 88, 124), (("phone",), 58, 66), (("disk", "up"), 66, 78)):
            if used + lo + (gap if rows else 0) > room: break
            used += lo + (gap if rows else 0); rows.append([r, lo, hi])
        more = room - used
        for r in rows: a = min(more, r[2] - r[1]); r[1] += a; more -= a
        y, new = H - 16 - sum(r[1] for r in rows) - gap * max(0, len(rows) - 1), {}
        for r, h, _ in rows:
            for i, n in enumerate(r): new[n] = (x + i * (half + gap), y, w if len(r) == 1 else half if i == 0 else w - gap - half, h)
            y += h + gap
        if new != self.wg: self.wg, self.wsaid = new, {}; self.itemconfigure("wg", state="hidden"); [self.itemconfigure("w_" + n, state="normal") for n in new]
        self.fill()
    def fill(self):
        """Writes what has changed, and nothing else."""
        pct = lambda k: f"{SYS[k]}%" if k in SYS else "–"; ph = SYS.get("phone"); v = _vol["v"]; mute = _vol["mute"]
        now = {"vol": (v, mute, self.drag), "cpu": (pct("cpu"), SYS.get("n")), "ram": (pct("ram"), SYS.get("n")), "disk": pct("disk"), "up": _span(SYS["up"]) if "up" in SYS else "–", "phone": ph}
        for n, (x, y, w, h) in self.wg.items():
            k = (now[n], self.lit_ == n)
            if self.wsaid.get(n) == k: continue
            fresh = n not in self.wsaid; self.wsaid[n] = k; g = "w_" + n; bg = S._mix(S.S2, S.TX, .07) if k[1] else S.S2
            if fresh: self.coords(g + "_p", x, y)
            self.itemconfigure(g + "_p", image=plate(w, h, 13, bg))
            if n == "vol":
                self.coords(g + "_t", x + 44, y + 21); self.coords(g + "_i", x + 25, y + 21); self.coords(g + "_v", x + w - 16, y + 21); self.itemconfigure(g + "_v", anchor="e", text="–" if v is None else "Muted" if mute else str(v)); self.itemconfigure(g + "_t", text="Volume"); self.itemconfigure(g + "_i", image=icon("speaker", 18, S.MU if mute else S.TX))
                self.gv = slider(w - 20, 26, (v or 0) / 100, bg, S.MU if mute or v is None else S.AC, self.drag); self.coords(g + "_g", x + 10, y + h - 36); self.itemconfigure(g + "_g", image=self.gv)
            elif n == "phone":
                self.coords(g + "_i", x + 26, y + h // 2); self.itemconfigure(g + "_i", image=icon("smartphone", 22, S.TX if ph not in (None, "", "allow", "stuck") else S.MU)); self.coords(g + "_v", x + 50, y + h // 2 - 9); self.coords(g + "_t", x + 50, y + h // 2 + 11)
                self.itemconfigure(g + "_v", text="Phone" if ph in (None, "", "allow", "stuck") else ph if len(ph) < 24 else ph[:23] + "…"); self.itemconfigure(g + "_t", text="Looking for it" if ph is None else "Not on the cable" if not ph else "Tap Allow on the phone" if ph == "allow" else "Not answering, plug it in again" if ph == "stuck" else "Connected by cable")
            else:
                self.itemconfigure(g + "_t", text={"cpu": "Processor", "ram": "Memory", "disk": "Drive used", "up": "PC on for"}[n]); self.itemconfigure(g + "_v", text=k[0][0] if n in _hist else k[0]); self.coords(g + "_t", x + 14, y + 20); self.coords(g + "_v", x + 14, y + 43)
                if n == "up": self.itemconfigure(g + "_v", font=(S.FUI, -17, "bold"))
                if n in _hist: im = spark(w - 20, h - 60, _hist[n], bg, S.TX); setattr(self, "g_" + n, im); self.coords(g + "_g", x + 10, y + 56); self.itemconfigure(g + "_g", image=im)
    lit_ = None
    def lit(self, n): self.lit_ = n; self.configure(cursor="hand2" if n else ""); self.fill()
    def open(self, page):
        w = self
        while w is not None and not isinstance(w, S.Shell): w = w.master
        if w is not None: w.go(page)
    def loud(self, v): v = max(0, min(100, round(v))); _vol.update(v=v, at=time.monotonic(), want=("set", {"v": v})); _set_volume(); self.fill()
    def pull(self, e):
        if _vol["v"] is None: return
        x, _, w, _ = self.wg["vol"]; self.drag = True; self.loud((e.x - x - 18) / (w - 36) * 100)
    def let(self): self.drag = False; _set_volume(); self.fill()
    def quiet(self):
        if _vol["v"] is None: return
        _vol.update(mute=not _vol["mute"], at=time.monotonic(), want=("mute", {"mute": not _vol["mute"]})); _set_volume(); self.fill()
    def over(self, n): self.hov = n; self.configure(cursor="hand2" if n else ""); self.said and self.say()
    def press(self, n):
        cmd = {"prev": "prev", "play": "toggle", "next": "next"}[n]
        if n == "play" and NOW.get("active"): NOW["pos"] = (_where() or 0) * (NOW.get("dur") or 0); NOW["at"] = time.monotonic(); NOW["playing"] = not NOW.get("playing"); self.say()
        def work():
            try: _ask("/api/music/ctl", {"cmd": cmd})
            except Exception: pass
        threading.Thread(target=work, daemon=True).start()
    def aim(self): w = _where(); return w if w is not None else time.localtime().tm_sec / 60
    def draw(self):
        if self.guest: return
        self.pr = ring(self.R, self.p, S.S1, S.TX); self.itemconfigure("ring", image=self.pr)
    def sweep(self):
        """A new page: the line runs to its place again."""
        if self.winfo_width() < 60: return
        self.said = None; self.say(); to = self.aim(); a = self.p
        def step(p): self.p = a + (to - a) * p; self.draw()
        S.anim(self, "ring", 300, step)
    def live(self):
        try: return bool(self.winfo_viewable()) and self.winfo_width() > 60
        except tk.TclError: return False
    def tick(self):
        if self.live():
            _poll[0] = time.monotonic(); self.say(); self.fill(); a = self.aim()
            if "ring" not in self.__dict__.get("_an", {}) and abs(a - self.p) * self.R > (12 if SYS.get("cpu", 0) >= 85 else 6 if not NOW.get("active") else .8): self.p = a; self.draw()
        self.after(1000, self.tick)

class Head(tk.Canvas):
    """The chosen button in the ring, on top of its settings."""
    def __init__(self, parent, size=164):
        super().__init__(parent, bg=S.S1, highlightthickness=0, height=size + 4); self.R, self.b = size, None; self.create_image(0, size // 2 + 1, tags="r"); self.create_image(0, size // 2 + 1, tags="i"); self.create_text(0, size // 2 + 1, tags="t", fill=S.TX, font=("Segoe UI Emoji", -50)); self.bind("<Configure>", lambda e: self.lay())
    def lay(self): [self.coords(t, self.winfo_width() // 2, self.R // 2 + 1) for t in "rit"]
    def show(self, b, photo):
        n, new = icon_of(b), b is not self.b; self.b = b; im = icon(n, 46, S.TX) if n else photo(b["img"], 62) if b.get("img") else None; self.itemconfigure("i", image=im or ""); self.itemconfigure("t", text="" if im else b.get("icon") or "●")
        def step(p): self.pr = ring(self.R, None, S.S1, S.TX, 90 * p, .2 + .8 * p); self.itemconfigure("r", image=self.pr)
        S.anim(self, "ring", 380, step) if new else step(1)

def grey(im):      # logos you chose yourself, without their colours
    from PIL import Image
    a = im.getchannel("A"); im = im.convert("L").convert("RGBA"); im.putalpha(a); return im

def draw_deck(t):
    """The buttons of one group: the icon on a plate, its name under it."""
    c = t.board; c.delete("all"); t.rects = []; [S.still(t, k) for k in ("enter", "ring", "lift")]; t.lift = {}
    W, H = max(c.winfo_width(), 300), max(c.winfo_height(), 200); items = [b for b in t.cfg["buttons"] if t.pg(b) == t.page]; n = 5 if len(items) > 8 and W > 560 else 4; cw = min(178, (W - 8) // n); rows = -(-len(items) // n)
    pw = min(108, cw - 18); ph = round(pw * .93); ch = min(ph + 66, max(ph + 38, (H - 8) // max(1, rows))); x0 = max(4, (W - n * cw) // 2); t.cell = (pw, ph); c.configure(scrollregion=(0, 0, W, max(H, rows * ch + 8)))
    if not items: c.create_text(W // 2, H // 2, fill=S.MU, font=(S.FUI, 12), text="No buttons in this group yet.\nPress “Add button” to make the first one.", justify="center")
    for i, b in enumerate(items):
        x, y, tag = x0 + i % n * cw, 8 + i // n * ch, f"t{i}"; t.rects.append((x, y, x + cw, y + ph + 34, b)); on = b is t.sel or b is t.over; cx = x + cw // 2; ink = S.BG if on else S.TX
        c.create_image(cx - pw // 2, y, image=t.tile(S.AC if on else S.S1, pw, ph), anchor="nw", tags=(tag, "plate")); k = icon_of(b); s = round(ph * .34)
        im = icon(k, s, ink) if k else t.photo(b["img"], s + 4) if b.get("img") else None
        if im: c.create_image(cx, y + ph // 2, image=im, tags=(tag, "pic"))
        else: c.create_text(cx, y + ph // 2, text=b.get("icon") or "●", fill=ink, font=("Segoe UI Emoji", -s), tags=(tag, "pic"))
        t.name(c, cx, y + ph + 19, b.get("label", ""), cw - 8, tag); c.tag_bind(tag, "<Button-1>", lambda e, b=b: t.select(b))
    if t.due and c.winfo_width() > 40 and items: t.due = False; t.enter()
    elif t.hv is not None: b, t.hv = t.hv, None; t.hover(b, True)

class Pages(tk.Frame):
    """The groups as a row of names; the open one is filled in."""
    def __init__(self, parent, pick): super().__init__(parent, bg=S.BG); self.pick, self.now = pick, None
    def show(self, names, cur):
        if (names, cur) == self.now: return
        if not self.now or self.now[0] != names:
            for w in self.winfo_children(): w.destroy()
            for n in names: S.Btn(self, text=n, command=lambda n=n: self.pick(n)).pack(side="left", padx=(0, 4))
        self.now = (list(names), cur)
        for w in self.winfo_children(): w.configure(style="Accent.TButton" if w.cget("text") == cur else "Ghost.TButton")

# ---------------------------------------------------------------- the window
def shell(base):
    class NewShell(base):
        """The names of the pages on the left, the page in the middle, the ring card on the right when there is room for it."""
        NW = 232; NEED = {"files": 1120, "conv": 820, "live": 1040, "idle": 900}
        def __init__(self, root, items):
            tk.Frame.__init__(self, root, bg=S.BG); self.pages, self.rows, self.fac, self.cur, self.order, self.hov = {}, {}, {}, None, [], None; self.busy, self.half = time.monotonic(), None; self.li, self.lx = [], None
            for ev in ("<ButtonPress>", "<KeyPress>", "<ButtonRelease>"): root.bind_all(ev, lambda e: setattr(self, "busy", time.monotonic()))
            self.nv = c = tk.Canvas(self, bg=S.BG, width=self.NW, highlightthickness=0); c.pack(side="left", fill="y"); f = S.FUI
            self.side = Side(self, self.note); self.main = m = tk.Canvas(self, bg=S.BG, highlightthickness=0); m.pack(side="left", fill="both", expand=True)
            self.inner = tk.Frame(m, bg=S.BG); self.mw = m.create_window(0, 78, window=self.inner, anchor="nw"); m.bind("<Configure>", self._main_cfg); self.bind("<Configure>", lambda e: e.widget is self and self.room()); self.body = tk.Frame(self.inner, bg=S.BG); self.body.pack(fill="both", expand=True, padx=8, pady=(0, 8)); self.tx = [m.create_text(27, 24, anchor="nw", font=(f, -28, "bold"), fill=S.TX)]
            for n, (x, y) in enumerate(((0, 0), (14, 0), (14, 14), (0, 14))): c.create_image(30 + x, 27 + y, anchor="nw", image=plate(12, 12, 3, S.AC if n == 1 else S.S2), tags=f"k{n}")
            c.create_text(68, 40, text="DECK", anchor="w", fill=S.TX, font=(f, -21, "bold")); self.pill = c.create_image(20, -90, anchor="nw"); self.by = None; self.gap = None
            for key_, label, ic, fac in items:
                if label is None:
                    if self.order: self.gap = len(self.order)
                    continue
                self.fac[key_] = fac; self.order.append(key_); i = c.create_image(0, 0, image=S.icon(key_, 20, S.MU)); t = c.create_text(0, 0, text=label, anchor="w", font=(f, -15)); self.rows[key_] = [0, None, i, t, 0.0, 0.0, True]
            import updater
            self.ver = c.create_text(136, 43, anchor="w", text=updater.VERSION, fill=S.MU, font=(f, -12)); c.tag_bind(self.ver, "<Button-1>", lambda e: self.go("upd"))
            for n, x, w in (("old", 20, 138), ("dark", 164, 48)): c.create_image(x, 0, anchor="nw", tags=(n, n + "_b")); c.tag_bind(n, "<Button-1>", lambda e, n=n: switch("" if n == "old" else "mono" if S.MONO == "monodark" else "monodark", e)); c.tag_bind(n, "<Enter>", lambda e, n=n: self.foot(n)); c.tag_bind(n, "<Leave>", lambda e: self.foot(None))
            c.create_image(42, 0, image=icon("undo-2", 19, S.TX), tags=("old", "old_i")); c.create_text(59, 0, text="Classic look", anchor="w", fill=S.TX, font=(f, -14), tags=("old", "old_i")); c.create_image(188, 0, image=icon("sun" if S.MONO == "monodark" else "moon", 20, S.TX), tags=("dark", "dark_i")); self.foot(None)
            c.bind("<Configure>", lambda e: self.lay()); c.bind("<Motion>", lambda e: self._hover(self.at(e))); c.bind("<Leave>", lambda e: self._hover(None)); c.bind("<Button-1>", lambda e: self.at(e) and self.go(self.at(e)))
            for i, k in enumerate(self.order[:9], 1): root.bind(f"<Control-Key-{i}>", lambda e, k=k: self.go(k))
        def note(self): return ("Nothing playing", "Widgets your phone shows when you are away, in dark or light" if self.cur == "idle" else self.TITLES.get(self.cur, ("", ""))[1])
        def foot(self, on):
            for n, w in (("old", 138), ("dark", 48)): self.nv.itemconfigure(n + "_b", image=plate(w, 44, 11, S.S2 if on == n else S.S1))
            self.nv.configure(cursor="hand2" if on else "")
        def lay(self):      # rows get a little lower when the window is low, so everything stays in view
            c, H = self.nv, self.nv.winfo_height(); n = len(self.order); self.rh = h = max(34, min(44, (H - 78 - 14 - 72) // max(1, n))); y = 78
            for i, k in enumerate(self.order):
                if i == self.gap: y += 14
                self.rows[k][0] = y; self.paint(k); y += h
            c.itemconfigure(self.pill, image=plate(self.NW - 40, h, 11, S.AC)); f = H - 62
            for n_ in ("old", "dark"): c.coords(n_ + "_b", {"old": 20, "dark": 164}[n_], f)
            a, b = c.find_withtag("old_i"); c.coords(a, 42, f + 22); c.coords(b, 59, f + 22); c.coords("dark_i", 188, f + 22)
            if self.cur and "pill" not in self.__dict__.get("_an", {}): self.by = self.rows[self.cur][0]; c.coords(self.pill, 20, self.by)
        def at(self, e): return next((k for k, r in self.rows.items() if r[0] and r[0] <= e.y < r[0] + self.rh and 20 <= e.x <= self.NW - 20), None)
        def paint(self, k):
            c = self.nv; y, _, i, t, on, hv, _p = self.rows[k]; fg = S._mix(S._mix(S.MU, S.TX, hv), S.BG, on); c.itemconfigure(t, fill=fg); c.itemconfigure(i, image=S.icon(k, 20, fg)); y += self.rh // 2; c.coords(i, 44, y); c.coords(t, 68 + round(3 * max(hv, on)), y)
        rh = 44
        def room(self):
            """The ring card takes its place when the page beside it keeps enough width. Deck layout has its own ring."""
            w = self.winfo_width(); on = self.cur not in (None, "deck") and w - self.NW - 324 >= self.NEED.get(self.cur, 780)
            if on and not self.side.winfo_manager(): self.side.pack(side="right", fill="y", padx=(0, 24), pady=(26, 20), before=self.main)
            elif not on and self.side.winfo_manager(): self.side.pack_forget()
            return on
        def _main_cfg(self, e): self.main.itemconfigure(self.mw, width=max(200, e.width - 4), height=max(100, e.height - 78))
        def show(self, k, old):
            c, m = self.nv, self.main; y1 = self.rows[k][0]; y0 = self.by if self.by is not None else y1; self.fade(); on = self.room(); p = self.pages[k]; self.side.host(p.dock(self.side) if hasattr(p, "dock") else None)
            def step(p): self.by = y0 + (y1 - y0) * p; c.coords(self.pill, 20, round(self.by))
            S.anim(self, "pill", 240, step); m.itemconfigure(self.tx[0], text=self.TITLES.get(k, (k.title(), ""))[0])
            S.anim(self, "title", 260, lambda p: (m.coords(self.tx[0], 27 + round(20 * (1 - p)), 24), m.itemconfigure(self.tx[0], fill=S._mix(S.BG, S.TX, .15 + .85 * p))))
            if old and old != k: S.anim(self, "page", 220, lambda p: m.coords(self.mw, 0, 78 + round(22 * (1 - p))))
            if on and old != k and not self.side.guest: self.side.sweep()
        def build(self, k):
            base.build(self, k); self.letters(self.pages[k])
        def letters(self, w):      # tabs that bring their own letters get the same ones too
            for x in w.winfo_children():
                try:
                    f = self.tk.splitlist(str(x.cget("font")))
                    if f and f[0].startswith("Segoe UI") and "Emoji" not in f[0] and S.FUI != f[0]: x.configure(font=(S.FUI, int(f[1]), *(["bold"] if "Semi" in f[0] or "bold" in f else [])))
                except (tk.TclError, IndexError, ValueError): pass
                self.letters(x)
    return NewShell

# ---------------------------------------------------------------- changing the look, for this window and the phone at once
def want():
    """What settings.json asks for now: "" is Classic."""
    try: t = json.loads((DATA / "settings.json").read_text(encoding="utf-8")).get("theme"); return t if t in COLOURS else ""
    except Exception: return None
def save(to):
    import sync_api
    s = sync_api.read(); now = s.get("theme")
    if to: d = {"theme": to, "accent": None, **({} if now in COLOURS else {"themeBefore": now, "accentBefore": s.get("accent")})}
    else: b = s.get("themeBefore"); d = {"theme": b if b and b not in COLOURS else "midnight", "accent": s.get("accentBefore")}
    sync_api.update(d)
def switch(to, e=None, write=True):
    """The new colours open like a circle from the button you pressed, a ring runs round, and the window is there again on the same page."""
    root = S.ROOTW; root_w, H = root.winfo_width(), root.winfo_height()
    if getattr(root, "_turning", False) or to == S.MONO: return
    if write:
        try: save(to)
        except Exception as ex: return S.messagebox.showerror("DECK", f"Couldn't save the look:\n{ex}", parent=root)
    root._turning = True; x, y = (e.x_root - root.winfo_rootx(), e.y_root - root.winfo_rooty()) if e is not None else (root_w // 2, H // 2); far = math.hypot(max(x, root_w - x), max(y, H - y)) + 4
    old = (S.BG, S.TX); S._colours(to); bg, tx = S.BG, S.TX; v = tk.Canvas(root, bg=old[0], highlightthickness=0); shot = None
    if S.MOVE[0]:
        try:
            from PIL import ImageGrab, ImageTk
            shot = ImageTk.PhotoImage(ImageGrab.grab((root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root_w, root.winfo_rooty() + H))); v.create_image(0, 0, image=shot, anchor="nw")
        except Exception: shot = None
    o = v.create_oval(x, y, x, y, fill=bg, outline=bg); v.place(x=0, y=0, relwidth=1, relheight=1); tk.Misc.tkraise(v); v.shot = shot; cx, cy = root_w // 2, H // 2 - 10; r = v.create_image(cx, cy)
    def grow(p): q = far * p; v.coords(o, x - q, y - q, x + q, y + q)
    def spin(p):
        try: v.pr = ring(230, p, bg, tx, 160 * p, max(.05, p)); v.itemconfigure(r, image=v.pr)
        except Exception: pass
    def boot():
        if to: v.create_image(cx, cy, image=icon("contrast", 60, tx))
        S.anim(v, "spin", 420, spin, build)
    def build(): v.after(1, build2)      # outside the animation, which keeps quiet about windows that are gone
    def build2():
        try: root._refill(v)
        except Exception:      # never leave a half made window: write it down and open a fresh one
            import traceback; (ROOT / "studio-error.log").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n") + traceback.format_exc(), encoding="utf-8"); return S.reopen_studio(root)
        root.update_idletasks(); root.after(90, lift)
    def lift(): S.anim(v, "lift", 300, lambda p: v.place_configure(y=-round((H + 4) * p)), done)
    def done(): v.destroy(); root._turning = False
    S.anim(v, "grow", 380, grow, boot)
def follow():
    """The look was changed on the phone: this window changes too."""
    root = S.ROOTW
    try:
        m = (DATA / "settings.json").stat().st_mtime
        if m != getattr(root, "_smt", None) and not getattr(root, "_turning", False):
            w = want()
            if w is None or w and not ready() or w == S.MONO: root._smt = m
            elif not root.grab_current() and not any(isinstance(c, tk.Toplevel) and c.winfo_viewable() for c in _all(root)): root._smt = m; switch(w, write=False)
    except (OSError, tk.TclError): pass
    root._fol = root.after(1500, follow)
def _all(w):
    for c in w.winfo_children(): yield c; yield from _all(c)
