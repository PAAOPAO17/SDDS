"""The other ways to look at the phone's files in DECK: icons in four sizes, a list, tiles and rows with more about each file.
Only what is in view is drawn, and small pictures are fetched for those photos only, so a folder with thousands of files stays quick."""
import hashlib, io, os, threading, tkinter as tk, tkinter.font as tkfont
from collections import OrderedDict
import files_api as F
import newlook
from paths import DATA

#        name               picture  cell (None: worked out below)
VIEWS = {"xl": ("Extra large icons", 200), "l": ("Large icons", 124), "m": ("Medium icons", 76), "s": ("Small icons", 18), "list": ("List", 18),
         "details": ("Details", 0), "tiles": ("Tiles", 52), "content": ("Content", 46)}
PANES = {"details": "Details pane", "preview": "Preview pane"}
FLAG = DATA / "studio_files.txt"      # the view and the pane chosen last
KIND = {"Folder": "folder", "Photos": "image", "Videos": "square-play", "Audio": "music", "Archives": "archive", "Documents": "file-text"}

def load():
    try: v, p = (FLAG.read_text(encoding="utf-8").split() + ["", ""])[:2]
    except OSError: v = p = ""
    return v if v in VIEWS else "details", p if p in PANES or p == "none" else "preview"
def save(view, pane):
    try: FLAG.write_text(f"{view} {pane}", encoding="utf-8")
    except OSError: pass

def small(path, mark):
    """The small picture of a photo on the phone: the same file the phone's own Files page uses, made once."""
    f = F.CACHE / (hashlib.md5((path + mark).encode()).hexdigest() + ".jpg")
    if not f.exists():
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(F.fetch(path))); im.draft("RGB", (360, 360)); im = ImageOps.exif_transpose(im); im.thumbnail((360, 360))
        t = f.with_suffix(f".{os.getpid()}-{threading.get_ident()}.part"); im.convert("RGB").save(t, "JPEG", quality=80); os.replace(t, f)
    return f
def has_picture(it): return it["cat"] == "Photos" and not it["name"].lower().endswith(".heic") and it["size"] < 40 << 20

_mask = {}
def fitted(file, n, whole=False):
    """A picture cut to a square with round corners, or the whole picture no wider than n."""
    from PIL import Image, ImageDraw, ImageOps
    im = Image.open(file).convert("RGB")
    if whole: im.thumbnail((n, n)); return im
    im = ImageOps.fit(im, (n, n), Image.LANCZOS); r = radius(n)
    if n not in _mask: m = Image.new("L", (n * 4, n * 4), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, n * 4 - 1, n * 4 - 1), r * 4, fill=255); _mask[n] = m.resize((n, n), Image.LANCZOS)
    im.putalpha(_mask[n]); return im
def radius(n): return 14 if n > 100 else 11 if n > 60 else 9

_pics = {}
def menu_icon(kind, on, ink, dot):
    """The little drawing in front of a line of the View menu, with a dot when it is the one in use."""
    k = (kind, on, ink, dot)
    if k in _pics: return _pics[k]
    try:
        from PIL import Image, ImageDraw, ImageTk
        q = 6; im = Image.new("RGBA", (44 * q, 24 * q), ink[:7] + "00"); d = ImageDraw.Draw(im); X = 20
        box = lambda a, b, c, e, r=1.5: d.rounded_rectangle([round(v * q) for v in (X + a, b, X + c, e)], r * q, outline=ink, width=round(1.4 * q))
        bar = lambda a, y, c: d.rounded_rectangle([round(v * q) for v in (X + a, y - .7, X + c, y + .7)], round(.7 * q), fill=ink)
        if kind in ("xl", "l", "m"): s = {"xl": 0, "l": 1.5, "m": 3}[kind]; box(1 + s, 3 + s, 17 - s, 17 - s, 3); bar(5, 21, 13)
        elif kind == "s": [box(a, b, a + 6, b + 6, 2) for a in (2, 11) for b in (4, 13)]
        elif kind == "list": [bar(a, y, a + 7) for a in (1, 10) for y in (6, 10, 14, 18)]
        elif kind == "details": [bar(1, y, 17) for y in (6, 10, 14, 18)]
        elif kind == "tiles": [(box(1, y, 7, y + 6, 2), bar(10, y + 1.6, 17), bar(10, y + 4.6, 15)) for y in (4, 14)]
        elif kind == "content": [(box(1, y, 5, y + 4, 1.4), bar(8, y + 2, 17)) for y in (4, 10, 16)]
        else: box(1, 5, 17, 19, 3); d.line([round(v * q) for v in (X + 11, 5, X + 11, 19)], fill=ink, width=round(1.4 * q)); [bar(13, y, 15) for y in ((9, 12, 15) if kind == "p-details" else ())]; kind == "p-preview" and d.rounded_rectangle([round(v * q) for v in (X + 11, 5, X + 17, 19)], 3 * q, fill=ink)
        if on: d.ellipse([round(v * q) for v in (6, 10, 10, 14)], fill=dot)
        _pics[k] = ImageTk.PhotoImage(im.resize((44, 24), Image.LANCZOS))
    except Exception: _pics[k] = ""
    return _pics[k]

class Grid(tk.Canvas):
    """Shows rows [(id, name, file or None)] in one of the VIEWS. It answers selection(), selection_set() and row_at(e) for the page, and says <<Select>> when the choice changes."""
    def __init__(self, parent):
        S = self.S = newlook.S; super().__init__(parent, bg=S.S1, highlightthickness=0, width=10, height=10, takefocus=1)
        self.mode, self.rows, self.sel, self.cur, self.anchor, self.hov = "l", [], set(), 0, 0, None
        self.drawn, self.ph, self.want, self.busy, self.bad, self.empty = {}, OrderedDict(), [], 0, set(), ""; self.lock = threading.Lock()
        self.f1, self.f2 = (tkfont.Font(self, font=(S.FUI, S.pt(n))) for n in (10, 9)); self.lh, self.lh2 = self.f1.metrics("linespace"), self.f2.metrics("linespace"); self.fits = {}
        self.path = lambda it: ""
        self.bind("<Configure>", lambda e: self.lay()); self.bind("<Motion>", lambda e: self.hover(self.hit(e.x, e.y))); self.bind("<Leave>", lambda e: self.hover(None))
        self.bind("<Button-1>", self.press); self.bind("<MouseWheel>", lambda e: self.roll(-1 if e.delta > 0 else 1)); self.bind("<Control-a>", lambda e: self.choose(range(len(self.rows))))
        for k, d in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1))):
            for p in ("", "Shift-"): self.bind(f"<{p}{k}>", lambda e, d=d, p=p: self.step(d, bool(p)))
        for k, i in (("Home", 0), ("End", -1)): self.bind(f"<{k}>", lambda e, i=i: self.rows and self.jump(i % len(self.rows)))
    # ---- what is shown
    def show(self, rows, mode, empty=""):
        self.sel &= {r[0] for r in rows}; self.rows, self.mode, self.empty = rows, mode, empty; self.cur = self.anchor = min(self.cur, max(0, len(rows) - 1)); self.bad.clear(); self.hov = None; self.lay()
    def top(self): self.xview_moveto(0); self.yview_moveto(0); self.cur = self.anchor = 0; self.sel = set(); self.look()
    def lay(self):
        """Works out the size of a cell and how many fit next to each other."""
        W, H, n, m, b = self.winfo_width(), self.winfo_height(), len(self.rows), self.mode, VIEWS[self.mode][1]
        if W < 20 or m == "details": return
        if m in ("xl", "l", "m"): w, h = b + (36 if m == "m" else 22), b + 26 + 2 * self.lh
        else: w, h = {"s": 250, "list": 270, "tiles": 290, "content": W}[m], {"s": self.lh + 14, "list": self.lh + 14, "tiles": 72, "content": 66}[m]
        if m == "list": self.down = max(1, H // h); self.across = -(-n // self.down); self.w, self.h = w, h; tw, th = self.across * w, H
        else: self.across = max(1, min(W // w, 999)); self.w, self.h = W // self.across, h; tw, th = W, -(-n // self.across) * h
        self.configure(scrollregion=(0, 0, max(W, tw), max(H, th)), xscrollincrement=w if m == "list" else 1, yscrollincrement=1); self.look(True)
    def place_of(self, i):
        if self.mode == "list": return i // self.down * self.w, i % self.down * self.h
        return i % self.across * self.w, i // self.across * self.h
    def seen(self):
        x, y, W, H = self.canvasx(0), self.canvasy(0), self.winfo_width(), self.winfo_height(); n = len(self.rows)
        if self.mode == "list": return range(max(0, int(x // self.w) * self.down), min(n, (int((x + W) // self.w) + 1) * self.down))
        return range(max(0, int(y // self.h) * self.across), min(n, (int((y + H) // self.h) + 1) * self.across))
    def look(self, fresh=False):
        """Draws the cells that came into view and drops the ones that left it."""
        if not hasattr(self, "h"): return
        if fresh: self.delete("all"); self.drawn.clear()
        r = self.seen()
        for i in [i for i in self.drawn if i not in r]: self.delete(f"c{i}"); del self.drawn[i]
        for i in r:
            if i not in self.drawn: self.cell(i)
        if fresh and not self.rows and self.empty: self.create_text(self.winfo_width() // 2, max(60, self.winfo_height() * 2 // 5), text=self.empty, fill=self.S.MU, font=self.f1, width=max(100, self.winfo_width() - 60), justify="center")
        self.fetch(r)
    def xview(self, *a): r = super().xview(*a); a and self.look(); return r
    def yview(self, *a): r = super().yview(*a); a and self.look(); return r
    def roll(self, d):
        a, b = self.xview() if self.mode == "list" else self.yview()
        if (a > 0) if d < 0 else (b < 1): self.xview_scroll(d, "units") if self.mode == "list" else self.yview_scroll(d * 90, "units"); self.look()
        self.event_generate("<Motion>", x=self.winfo_pointerx() - self.winfo_rootx(), y=self.winfo_pointery() - self.winfo_rooty()); return "break"
    # ---- one cell
    def clip(self, t, w, lines=1, f=None):
        """The name in the room it has. A long one loses its middle, so the type at the end stays readable."""
        f = f or self.f1; k = (t, w, lines, f is self.f1)
        if k in self.fits: return self.fits[k]
        if len(self.fits) > 4000: self.fits.clear()
        def most(s):      # how many letters fit
            a, b = 0, len(s)
            while a < b:
                m = (a + b + 1) // 2; a, b = (m, b) if f.measure(s[:m]) <= w else (a, m - 1)
            return a
        out, s = [], t
        while lines > 1 and f.measure(s) > w:
            n = max(1, most(s)); c = max(s.rfind(x, n // 2, n) + 1 for x in " _-"); c = c or s.rfind(".", n // 2, n) + 1; n = c or n; out.append(s[:n].rstrip()); s = s[n:].lstrip(); lines -= 1
        if f.measure(s) > w:
            e = s[-6:]
            for n in range(len(s) - 6, 0, -1):
                if f.measure(s[:n] + "…" + e) <= w: s = s[:n].rstrip() + "…" + e; break
            else: s = s[:max(1, most(s) - 1)] + "…"
        self.fits[k] = r = "\n".join(out + [s]); return r
    def art(self, i, x, y, b, tag):
        S, (iid, _, it) = self.S, self.rows[i]; k = self.key(it, b); got = self.ph.get(k) if k else None
        if got: self.ph.move_to_end(k); self.create_image(x, y, image=got, anchor="nw", tags=(tag, f"p{i}")); return
        try: self.create_image(x, y, image=self.plate(b), anchor="nw", tags=(tag, f"p{i}"))
        except Exception: S.rrect(self, x, y, x + b, y + b, radius(b), fill=S.S2, tags=(tag, f"p{i}"))
        self.sign(i, x + b // 2, y + b // 2, max(20, min(56, round(b * .36))), (tag, f"p{i}"))
    def plate(self, b):
        k = ("plate", b, self.S.S2)
        if k not in _pics: _pics[k] = newlook.plate(b, b, radius(b), self.S.S2)
        return _pics[k]
    def sign(self, i, x, y, n, tag):
        S, (iid, _, it) = self.S, self.rows[i]; up = it is None; d = up or it["dir"]
        nm = "up" if up else (KIND.get(it["cat"], "file") if S.MONO else "folder" if d else "file"); im = S.icon(nm, n, S.AC if d and not up else S.MU) or S.icon("file", n, S.MU)
        if im: self.create_image(x, y, image=im, tags=tag)
    def cell(self, i):
        S = self.S; (x, y), w, h, (iid, name, it), m, b = self.place_of(i), self.w, self.h, self.rows[i], self.mode, VIEWS[self.mode][1]; t = f"c{i}"; self.drawn[i] = 1; T = self.create_text
        if iid in self.sel or i == self.hov: S.rrect(self, x + 3, y + 3, x + w - 3, y + h - 3, 22 if m not in ("s", "list") else 14, fill=S.SEL if iid in self.sel else S._mix(S.S1, S.SEL, .55), tags=t)
        size = "" if it is None or it["dir"] else S.fmt(it["size"]); kind = "" if it is None else it["cat"]; when = "" if it is None else it["mtime"][:16]
        if m in ("xl", "l", "m"):
            self.art(i, x + (w - b) // 2, y + 11, b, t); T(x + w // 2, y + 17 + b, anchor="n", text=self.clip(name, w - 12, 2), font=self.f1, fill=S.TX, justify="center", tags=t)
        elif m in ("s", "list"):
            self.sign(i, x + 22, y + h // 2, b, t); T(x + 40, y + h // 2, anchor="w", text=self.clip(name, w - 54), font=self.f1, fill=S.TX, tags=t)
        elif m == "tiles":
            self.art(i, x + 12, y + 10, b, t); u = x + b + 26; r = w - b - 38; sub = "  ".join(v for v in (kind, size) if v)
            T(u, y + h // 2 - (1 if sub else -self.lh // 2), anchor="sw", text=self.clip(name, r), font=self.f1, fill=S.TX, tags=t); sub and T(u, y + h // 2 + 2, anchor="nw", text=self.clip(sub, r, 1, self.f2), font=self.f2, fill=S.MU, tags=t)
        else:
            self.art(i, x + 12, y + 10, b, t); u = x + b + 28; far = w > 430; r = w - b - 44 - (170 if far else 0); sub = "  ".join([v for v in (kind, "" if far else size) if v] + ["#" + v for v in (it or {}).get("tags", [])])
            T(u, y + h // 2 - (1 if sub else -self.lh // 2), anchor="sw", text=self.clip(name, r), font=self.f1, fill=S.TX, tags=t); sub and T(u, y + h // 2 + 2, anchor="nw", text=self.clip(sub, r, 1, self.f2), font=self.f2, fill=S.MU, tags=t)
            if far and when: size and T(x + w - 18, y + h // 2 + 2, anchor="ne", text=size, font=self.f2, fill=S.MU, tags=t); T(x + w - 18, y + h // 2 - (1 if size else -self.lh2 // 2), anchor="se", text=when, font=self.f2, fill=S.MU, tags=t)
    def again(self, *cells):
        for i in cells:
            if i in self.drawn: self.delete(f"c{i}"); self.cell(i)
    # ---- small pictures of photos
    def key(self, it, b): return (self.path(it), it["mtime"] + str(it["size"]), b) if it and has_picture(it) else None
    def fetch(self, r):
        b = VIEWS[self.mode][1]
        if self.mode in ("s", "list", "details"): self.want = []; return
        w = [(i, k) for i in r for k in (self.key(self.rows[i][2], b),) if k and k not in self.ph and k not in self.bad]
        if len(self.ph) * b * b > 9_000_000:      # about 36 MB of pictures: keep the ones in view
            keep = {self.key(self.rows[i][2], b) for i in r}
            for k in [k for k in self.ph if k not in keep]: del self.ph[k]
        with self.lock:
            self.want = w; n = min(2 - self.busy, len(w)); self.busy += max(0, n)
        for _ in range(n): threading.Thread(target=self.work, daemon=True).start()
    def work(self):      # two at a time, and only what is in view at that moment
        while True:
            with self.lock:
                if not self.want: self.busy -= 1; return
                i, k = self.want.pop(0)
            try: im = fitted(small(F.full(k[0])[0], k[1]), k[2])
            except Exception: im = None
            try: self.after(0, self.got, i, k, im)
            except (tk.TclError, RuntimeError):      # the window was closed
                with self.lock: self.busy -= 1; return
    def got(self, i, k, im):
        if im is None: self.bad.add(k); return
        if k not in self.ph: from PIL import ImageTk; self.ph[k] = ImageTk.PhotoImage(im)
        if i in self.drawn and i < len(self.rows) and self.key(self.rows[i][2], VIEWS[self.mode][1]) == k: self.again(i)
    # ---- mouse and keys
    def hit(self, x, y):
        if not self.rows or not hasattr(self, "h"): return None
        x, y = self.canvasx(x), self.canvasy(y); c, r = int(x // self.w), int(y // self.h)
        if x < 0 or y < 0 or (r >= self.down if self.mode == "list" else c >= self.across): return None
        i = c * self.down + r if self.mode == "list" else r * self.across + c
        return i if i < len(self.rows) else None
    def row_at(self, e):
        i = self.hit(e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()); return "" if i is None else self.rows[i][0]
    def hover(self, i):
        if i != self.hov: old, self.hov = self.hov, i; self.again(*(j for j in (old, i) if j is not None))
    def selection(self): return tuple(r[0] for r in self.rows if r[0] in self.sel)
    def selection_set(self, ids):
        new = {ids} if isinstance(ids, str) else set(ids)
        if new != self.sel: old, self.sel = self.sel, new; self.again(*[i for i in list(self.drawn) if (self.rows[i][0] in old) != (self.rows[i][0] in new)]); self.event_generate("<<Select>>")
    def choose(self, cells): self.selection_set([self.rows[i][0] for i in cells if self.rows[i][0] != "up"]); return "break"
    def press(self, e):
        self.focus_set(); i = self.hit(e.x, e.y)
        if i is None: return self.selection_set(())
        if e.state & 1: self.cur = i; return self.choose(range(min(self.anchor, i), max(self.anchor, i) + 1))
        self.cur = self.anchor = i; k = self.rows[i][0]; self.selection_set(self.sel - {"up"} ^ {k} if e.state & 4 else (k,))
    def step(self, d, more):
        if not self.rows: return "break"
        i = self.cur + (d[0] * self.down + d[1] if self.mode == "list" else d[0] + d[1] * self.across) if self.sel else self.cur
        if 0 <= i < len(self.rows): self.jump(i, more)
        return "break"
    def jump(self, i, more=False):
        self.cur = i
        if more: self.choose(range(min(self.anchor, i), max(self.anchor, i) + 1))
        else: self.anchor = i; self.selection_set((self.rows[i][0],))
        self.see(i); return "break"
    def reveal(self, iid):
        i = next((n for n, r in enumerate(self.rows) if r[0] == iid), None)
        if i is not None: self.update_idletasks(); self.lay(); self.cur = self.anchor = i; self.see(i)
    def see(self, i):
        x, y = self.place_of(i); R = [float(v) for v in str(self.cget("scrollregion")).split()]
        if self.mode == "list":
            if not self.canvasx(0) <= x <= self.canvasx(0) + self.winfo_width() - self.w: self.xview_moveto((x if x < self.canvasx(0) else max(0, x + self.w - self.winfo_width() // self.w * self.w)) / R[2])
        elif y < self.canvasy(0): self.yview_moveto(y / R[3])
        elif y + self.h > self.canvasy(0) + self.winfo_height(): self.yview_moveto((y + self.h - self.winfo_height()) / R[3])
        self.look()
