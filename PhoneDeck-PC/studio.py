"""DECK: edit the deck layout and manage the phone's files, from the PC."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time
import pathlib
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
from paths import ROOT, DATA
import paths
import files_api as F
import newlook
import files_view as V

CFG = DATA / "buttons.json"
PORT, PKG = int(os.environ.get("PHONEDECK_PORT", "38765")), "com.phonedeck.app"
UI_FLAG = DATA / "studio_ui.txt"   # minimal look is the default; "classic" there brings the old colourful one back (Appearance)
MOVE_FLAG = DATA / "studio_motion.txt"      # "off" there stops the animations (Appearance)
try: MOVE = [MOVE_FLAG.read_text().strip() != "off"]
except OSError: MOVE = [True]
def _mix(c1, c2, t):
    a_, b_ = [int(c1[i:i + 2], 16) for i in (1, 3, 5)], [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a_[i] + (b_[i] - a_[i]) * t) for i in range(3))
def _lum(c):
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]; v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
def _palette():
    """The window wears the phone's theme and accent (read once, when it opens). Light themes and unreadable files give Midnight."""
    d = ["#0e0f18", "#161824", "#202232", "#e8e9f3", "#9c9fb4", "#fb8e60"]; hexc = lambda c: isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)
    try:
        s = json.loads((DATA / "settings.json").read_text(encoding="utf-8")); p = json.loads((ROOT / "palettes.json").read_text(encoding="utf-8")).get(s.get("theme"))
        if p and len(p) > 6 and all(map(hexc, p[1:7])) and _lum(p[1]) < .1: d = list(p[1:7])
        if hexc(s.get("accent")): d[5] = s["accent"]
    except Exception: pass
    if d[0] != "#000000":      # AMOLED stays black, that is its point
        while _lum(d[5]) < .16: d[5] = _mix(d[5], "#ffffff", .15)
        b = _mix(d[1], d[5], .09); g = "#" + "%02x" % round(sum(int(b[i:i + 2], 16) * k for i, k in ((1, .3), (3, .59), (5, .11)))) * 3      # the theme's hue, less loud
        while _lum(b) < .0225: b, g = _mix(b, d[3], .02), _mix(g, d[3], .02)      # every theme gets the same, clearly not black, depth
        d[0], l = _mix(b, g, .22), _mix(d[3], d[5], .4); d[1], d[2] = _mix(d[0], l, .065), _mix(d[0], l, .14)
    d[4] = _mix(d[0], d[3], .68)
    while _lum(d[5]) < .16: d[5] = _mix(d[5], "#ffffff", .15)      # an accent too dark to see on the panels gets lighter
    return tuple(d)
MONO = ""      # "mono" or "monodark" while the New look is on (newlook.py)
_NAMES = "MONO MIN BG S1 S2 TX MU AC BG0 S3 ON_AC SEL EDGE MINT LAV AMBER ROSE SKY FUI FB".split()
def _colours(look=None):
    """Works out every colour and font for the look that is chosen now. Runs when this file loads, and again when the look changes while the window is open."""
    global MONO, MIN, BG, S1, S2, TX, MU, AC, BG0, S3, ON_AC, SEL, EDGE, MINT, LAV, AMBER, ROSE, SKY, FUI, FB
    MONO = newlook.want() if look is None else look
    if not (MONO and newlook.ready()): MONO = ""
    try: MIN = bool(MONO) or UI_FLAG.read_text().strip() != "classic"
    except OSError: MIN = True
    BG, S1, S2, TX, MU, AC = newlook.COLOURS[MONO] if MONO else _palette() if MIN else ("#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8")
    BG0, S3, ON_AC = (BG, _mix(S2, TX, .1), BG) if MONO else (_mix(BG, "#000000", .2), _mix(S2, TX, .1), _mix(AC, "#000000", .86) if _lum(AC) > .18 else "#ffffff") if MIN else ("#0b0f19", "#222a3c", "#0b0f19")   # window behind the panels, hairlines, text on the accent
    SEL = _mix(S1, AC, .1 if MONO else .14) if MIN else S2; EDGE = S1   # selected row, quiet edge of a card
    MINT, LAV, AMBER, ROSE, SKY = (MU, MU, _mix(S1, TX, .7), TX, MU) if MONO else ("#62dac2", "#b48ef6", "#f8c54f", "#f47183", "#5fc1f2")
    FUI = newlook.FONT[0] if MONO else "Segoe UI"; FB = semi(10)      # letters; titles and the main button
    for m in list(sys.modules.values()):      # the tabs in files of their own took these names from here
        if m and getattr(m, "__name__", "") in ("studio", "git_tab", "guard_tab", "updates_tab") and m.__dict__ is not globals(): m.__dict__.update({n: globals()[n] for n in _NAMES if n in m.__dict__})
def pt(size): return size + 1 if MONO else size      # the round letters look smaller than the ones of Windows
def semi(size): return (FUI, pt(size), "bold") if MONO else ("Segoe UI Semibold", size)
newlook.S = newlook.S or sys.modules[__name__]; _colours()
ACTIONS = ["launch", "url", "cmd", "hotkey", "plugin", "open", "audio", "pc"]
HINTS = {"launch": "App name or path, e.g. chrome", "url": "https://...", "cmd": "Command to run",
         "hotkey": "Keys separated by commas: ctrl,shift,esc", "plugin": "Plugin file name (no .py)",
         "open": "Deck page, e.g. /music", "audio": "Nothing needed (toggles phone speaker)", "pc": "Nothing needed (shows your PC screen on the phone, touch = mouse)"}

def fmt(n):
    return f"{n/1e9:.1f} GB" if n > 1e9 else f"{n/1e6:.1f} MB" if n > 1e6 else f"{max(1, round(n/1e3))} KB"

# ------------------------------------------------------------------ building blocks
def _on(cls, name):
    """The same ttk widget, but it picks the style made for the surface it sits on (page, card or selected row), so its rounded corners never show a wrong colour."""
    class W(cls):
        def __init__(self, master=None, **k):
            try: m = str(master.cget("style"))
            except tk.TclError: m = ""
            pre, st = "Card." if m.startswith(("Card", "Panel")) else "Sel." if m.startswith("Sel") else "", k.get("style") or name
            if (MIN or name == "TCheckbutton") and pre and not st.startswith(pre): k["style"] = pre + st
            super().__init__(master, **k)
    W.__name__ = cls.__name__
    return W
Btn, Chk, Rad, Ent, Cmb, Spn, Scl = (_on(c, n) for c, n in ((ttk.Button, "TButton"), (ttk.Checkbutton, "TCheckbutton"), (ttk.Radiobutton, "TRadiobutton"), (ttk.Entry, "TEntry"),
                                     (ttk.Combobox, "TCombobox"), (ttk.Spinbox, "TSpinbox"), (ttk.Scale, "TScale")))

def still(w, key):
    """Stops an animation where it is."""
    a = w.__dict__.setdefault("_an", {}).pop(key, None)
    if a: w.after_cancel(a)
def anim(w, key, ms, step, done=None):
    """Calls step(0..1) until ms have passed, fast first and then settling. It goes by the clock, so a slow PC shows fewer steps, never a longer wait. A new one with the same key replaces the old one."""
    still(w, key); t0 = time.perf_counter()
    if not MOVE[0]: step(1); return done and done()
    def tick():
        try:
            p = min(1, (time.perf_counter() - t0) * 1000 / ms); step(1 - (1 - p) ** 3)
            if p < 1: w._an[key] = w.after(10, tick)
            else: w._an.pop(key, None); done and done()
        except tk.TclError: pass      # the window was closed meanwhile
    step(0); w._an[key] = w.after(5, tick)

# line icons on a 24 x 24 grid: L = line through points, O = ellipse, A = arc (box, from, to), B = rounded box (box, radius), D = dot
ICONS = {"deck": "B4,4,10.5,10.5,2 B13.5,4,20,10.5,2 B4,13.5,10.5,20,2 B13.5,13.5,20,20,2", "idle": "A4,4,20,20,24,246 A9.2,.6,21.2,12.6,62,208", "live": "B7,3,17,21,2.6 L10.8,18,13.2,18",
         "files": "L3.5,18.5,3.5,5.5,9.3,5.5,11.6,8,20.5,8,20.5,18.5,3.5,18.5", "conv": "L4,8.5,19.5,8.5 L15.5,4.5,19.5,8.5,15.5,12.5 L20,15.5,4.5,15.5 L8.5,11.5,4.5,15.5,8.5,19.5", "feat": "B4,4,10.5,10.5,2 B4,13.5,10.5,20,2 B13.5,13.5,20,20,2 L16.8,3.8,16.8,10.8 L13.3,7.3,20.3,7.3",
         "logos": "B3.5,4.5,20.5,19.5,2.6 O7.2,7.8,10.4,11 L4.4,18,10,13,13,15.6,16.4,11.6,20,15.4", "backup": "L12,3.8,12,14.5 L7.6,10.2,12,14.6,16.4,10.2 L4,15.5,4,20,20,20,20,15.5", "look": "O4,4,20,20 A4,4,20,20,270,90 F12,4.6,19.4,19.4,270,90",
         "upd": "O3.6,3.6,20.4,20.4 L12,16.2,12,8 L8.6,11.2,12,7.8,15.4,11.2",
         "git": "O4.6,3.6,9.2,8.2 O4.6,15.8,9.2,20.4 O14.8,5.6,19.4,10.2 L6.9,8.2,6.9,15.8 L17.1,10.2,17.1,11.4,16.2,13,14.6,13.6,9.6,13.6,7.8,14.4,6.9,15.8", "guard": "L12,3.6,19,6.2,19,11.6,17.6,15.4,15.2,18.2,12,20.4,8.8,18.2,6.4,15.4,5,11.6,5,6.2,12,3.6 L8.9,11.8,11.2,14.1,15.3,9.6", "diag": "L3,12.5,7.4,12.5,10,5.5,14,18.8,16.4,12.5,21,12.5",
         "folder": "L3.5,18.5,3.5,5.5,9.3,5.5,11.6,8,20.5,8,20.5,18.5,3.5,18.5", "file": "L13.5,3.5,6,3.5,6,20.5,18,20.5,18,8,13.5,3.5,13.5,8,18,8", "up": "L12,19.5,12,5 L6,11,12,5,18,11"}
_icons = {}
def icon(name, size, col):
    """One of the line icons as a picture in this colour, or None without Pillow. Drawn once, then reused."""
    key = (name, size, col, MONO)
    if key in _icons: return _icons[key]
    if MONO: _icons[key] = newlook.icon(name, size, col); return _icons[key]
    try:
        from PIL import Image, ImageDraw, ImageTk
        k = size * 6 / 24; m = Image.new("L", (size * 6, size * 6), 0); d = ImageDraw.Draw(m); w = 1.7 * k; r = w / 2; dot = lambda x, y: d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        for t in ICONS[name].split():
            v = [float(q) for q in t[1:].split(",")]; b = [q * k for q in v[:4]]; o = (b[0] - r, b[1] - r, b[2] + r, b[3] + r) if len(b) == 4 else b
            if t[0] == "L":
                p = [(v[i] * k, v[i + 1] * k) for i in range(0, len(v), 2)]; d.line(p, fill=255, width=round(w)); [dot(*q) for q in p]
            elif t[0] == "O": d.ellipse(o, outline=255, width=round(w))
            elif t[0] == "A": d.arc(o, v[4], v[5], fill=255, width=round(w))
            elif t[0] == "F": d.pieslice((b[0] * 2 - b[2], b[1], b[2], b[3]), v[4], v[5], fill=255)
            elif t[0] == "B": d.rounded_rectangle(o, v[4] * k + r, outline=255, width=round(w))
        im = Image.new("RGBA", m.size, col); im.putalpha(m); _icons[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
    except Exception: _icons[key] = None
    return _icons[key]

def card(parent, title="", note="", pad=20):
    """A rounded card. Returns (card, inside): pack or grid the card, fill the inside."""
    o = ttk.Frame(parent, style="Panel.TFrame"); i = ttk.Frame(o, style="Card.TFrame"); i.pack(fill="both", expand=True, padx=pad, pady=pad - 2)
    if title: ttk.Label(i, text=title, style="H.TLabel").pack(anchor="w", pady=(0, 0 if note else 8))
    if note: wrap(ttk.Label(i, text=note, style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(3, 10))
    return o, i

def wrap(label, room=0):
    """Text that breaks to the width it gets instead of running out of the window."""
    label.bind("<Configure>", lambda e: label.config(wraplength=max(120, e.width - room - 8))); label.config(wraplength=300); return label

class More(Btn):
    """A "more" button: opens a short menu with the things that are needed now and then. items: (text, command)"""
    def __init__(self, parent, items, text="More"):
        super().__init__(parent, text=text, width=-6, command=self.open); self.items = items
        self.menu = tk.Menu(self, tearoff=0, bg=S2, fg=TX, activebackground=AC, activeforeground=ON_AC, bd=0, relief="flat", font=(FUI, pt(10)))
        for t, c in items: self.menu.add_command(label="  " + t + "  ", command=c)
    def open(self): self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4)

class Fold(ttk.Frame):
    """A quiet line of text that opens and closes the settings under it. Fill .body"""
    def __init__(self, parent, title, open_=False):
        m = str(parent.cget("style")); on = m.startswith(("Card", "Panel")); super().__init__(parent, style="Card.TFrame" if on else "TFrame"); self.t, self.on = title, not open_
        self.h = ttk.Label(self, style="CardMuted.TLabel" if on else "Muted.TLabel", cursor="hand2", takefocus=1); self.h.pack(anchor="w"); self.body = ttk.Frame(self, style="Card.TFrame" if on else "TFrame")
        for e in ("<Button-1>", "<Return>", "<space>"): self.h.bind(e, lambda ev: self.flip())
        self.flip()
    def flip(self):
        self.on = not self.on; self.h.config(text=("▾  " if self.on else "▸  ") + self.t)
        if self.on: self.body.pack(fill="x", pady=(8, 0))
        else: self.body.pack_forget()

class Flow(ttk.Frame):
    """A toolbar that starts a new row when the window is too narrow, so no button is ever cut off. add(widget, right=True) keeps it at the right edge while all fit in one row."""
    def __init__(self, parent, gap=8, **k):
        super().__init__(parent, height=34, **k); self.gap, self.it = gap, []; self.bind("<Configure>", lambda e: self.flow())
    def add(self, w, right=False): self.it.append((w, right)); w.bind("<Configure>", lambda e: self.after_idle(self.flow), add="+"); return w
    def flow(self):
        if not self.winfo_exists(): return
        W, g, rows, x = self.winfo_width(), self.gap, [[]], 0
        if W < 40: return
        for w, r in self.it:
            n = w.winfo_reqwidth()
            if x and x + n > W: rows.append([]); x = 0
            rows[-1].append((w, r, n)); x += n + g
        y = 0
        for R in rows:
            h, x, xr = max(w.winfo_reqheight() for w, _, _ in R), 0, W
            for w, r, n in reversed(R):
                if r and len(rows) == 1: xr -= n; w.place(x=xr, y=y + (h - w.winfo_reqheight()) // 2); xr -= g
            for w, r, n in R:
                if not (r and len(rows) == 1): w.place(x=x, y=y + (h - w.winfo_reqheight()) // 2); x += n + g
            y += h + g
        if int(str(self.cget("height"))) != y - g: self.configure(height=y - g)

class ScrollArea(ttk.Frame):
    """A column that scrolls (wheel or bar) when it is taller than its space. Put things in .body"""
    def __init__(self, parent, on_card=False):
        super().__init__(parent, style="Card.TFrame" if on_card else "TFrame")
        self.cv = tk.Canvas(self, bg=S1 if on_card else BG, highlightthickness=0, width=10, height=10); self.sb = ttk.Scrollbar(self, command=self.cv.yview); self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(fill="both", expand=True); self.body = ttk.Frame(self.cv, style="Card.TFrame" if on_card else "TFrame"); self.win = self.cv.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.fit()); self.cv.bind("<Configure>", lambda e: self.fit()); self.over = False
    def fit(self):
        w, h, n = self.cv.winfo_width(), self.cv.winfo_height(), self.body.winfo_reqheight()
        self.cv.itemconfigure(self.win, width=max(40, w - 14)); self.cv.configure(scrollregion=(0, 0, w, max(n, h)))
        if (n > h) != self.over:
            self.over = n > h
            if self.over: self.sb.place(relx=1, rely=0, relheight=1, anchor="ne", width=8)
            else: self.sb.place_forget(); self.cv.yview_moveto(0)
    def wheel(self, d):
        if self.over: self.cv.yview_scroll(-1 if d > 0 else 1, "units")

def bar_(sb):      # a list whose content fits shows no scroll bar
    def put(a, b):
        off = float(a) <= 0 and float(b) >= 1; sb.set(a, b)
        if MIN and off != getattr(sb, "off_", None): sb.off_ = off; sb.configure(style=("Off." if off else "") + ("Vertical" if str(sb.cget("orient")) == "vertical" else "Horizontal") + ".TScrollbar")
    return put

def _wheel(e):   # one wheel handler for the whole window: it scrolls the column under the pointer
    w = e.widget
    if isinstance(w, str) or w.winfo_class() in ("Treeview", "Text", "Listbox"): return
    while w is not None:
        if isinstance(w, ScrollArea): return w.wheel(e.delta)
        w = w.master

class Drop(tk.Canvas):
    """The dashed area that says files can be dropped. It lights up under the pointer."""
    def __init__(self, parent, text):
        super().__init__(parent, bg=BG, highlightthickness=0, height=52); self.text, self.lit = text, 0; self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self.light(1)); self.bind("<Leave>", lambda e: self.light(0))
    def draw(self):
        W = self.winfo_width(); self.delete("all")
        i = self.create_text(W / 2, 0, text=self.text, font=(FUI, pt(10)), width=max(100, W - 48), justify="center", anchor="n", tags="t"); b = self.bbox(i); h = b[3] - b[1] + 32
        self.move(i, 0, 16); r = rrect(self, 1, 1, W - 2, h - 2, 24 if MONO else 12, dash=(4, 4), tags="r"); self.tag_lower(r); self.show(self.lit)
        if int(self.cget("height")) != h: self.configure(height=h)
    def show(self, v): self.lit = v; self.itemconfigure("r", fill=_mix(BG, AC, .12 * v), outline=_mix(_mix(S3, TX, .16), AC, v)); self.itemconfigure("t", fill=_mix(MU, TX, v))
    def light(self, to): v = self.lit; anim(self, "lit", 180, lambda p: self.show(v + (to - v) * p))

# ------------------------------------------------------------------ layout editor
def reopen_studio(root):
    """Open Studio again (to apply the look) without touching the tray app."""
    from paths import start_studio
    start_studio(); root.destroy()

def restart_all(root):
    """Restart the tray app (it reopens by itself) and this window, so updated .py files take effect."""
    import urllib.request
    py = sys.executable.replace("python.exe", "pythonw.exe"); frozen = getattr(sys, "frozen", False)
    if not frozen and (ROOT / "tray.py").exists():       # an old PhoneDeck.exe is still running: it ignores updates, so replace it with the source version
        try:
            import psutil
            old = [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("phonedeck")]
            for p in old: p.terminate()
            if old:
                psutil.wait_procs(old, timeout=4); time.sleep(0.8)
                subprocess.Popen([py, str(ROOT / "tray.py")], cwd=ROOT)
                from paths import start_studio
                start_studio(); root.destroy(); return
        except Exception: pass
    try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/api/restart", data=b"{}", method="POST"), timeout=3)
    except Exception: subprocess.Popen([sys.executable] if frozen else [py, str(ROOT / "tray.py")], cwd=ROOT)   # tray was not running: just start it
    from paths import start_studio
    start_studio(); root.destroy()

class LayoutsDialog(tk.Toplevel):
    """Named, saved layouts: keep your idle screen or your deck as it is now, and switch back to any of them later (files in the layouts folder)."""
    def __init__(self, parent, kind, title, get, apply):
        super().__init__(parent); self.kind, self.get, self.apply = kind, get, apply
        self.dir = DATA / "layouts" / kind; self.title(title); self.configure(bg=BG); self.geometry("520x470"); self.transient(parent)
        ttk.Label(self, text=title, style="H.TLabel", background=BG).pack(anchor="w", padx=18, pady=(16, 2))
        ttk.Label(self, text="Save what you have now under a name, and load any saved layout later. Loading backs up the current one first.", style="Muted.TLabel", wraplength=480, justify="left").pack(anchor="w", padx=18)
        row = ttk.Frame(self); row.pack(fill="x", padx=18, pady=(12, 8))
        self.name = tk.StringVar(); e = Ent(row, textvariable=self.name); e.pack(side="left", fill="x", expand=True); e.focus_set()
        Btn(row, text="Save current as…", command=self.save).pack(side="left", padx=(8, 0))
        self.tree = ttk.Treeview(self, columns=("when",), style="Flat.Treeview" if MIN else "Treeview", selectmode="browse"); self.tree.heading("#0", text="Saved layouts", anchor="w"); self.tree.heading("when", text="Saved", anchor="w")
        self.tree.column("#0", width=300); self.tree.column("when", width=150); self.tree.pack(fill="both", expand=True, padx=18)
        self.tree.bind("<Double-1>", lambda e: self.load()); self.tree.bind("<<TreeviewSelect>>", lambda e: self.name.set(self.tree.selection()[0]) if self.tree.selection() else None)
        bar = ttk.Frame(self); bar.pack(fill="x", padx=18, pady=12)
        Btn(bar, text="Load", command=self.load).pack(side="left"); Btn(bar, text="Delete", command=self.delete).pack(side="left", padx=8); Btn(bar, text="Close", command=self.destroy).pack(side="right")
        self.fill()

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for f in sorted(self.dir.glob("*.json"), key=lambda f: -f.stat().st_mtime): self.tree.insert("", "end", iid=f.stem, text="  " + f.stem, values=(time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime)),))

    def save(self):
        n = re.sub(r"[^\w .-]", "", self.name.get()).strip()[:40]
        if not n: return messagebox.showinfo("Layouts", "Type a name first.", parent=self)
        f = self.dir / (n + ".json")
        if f.exists() and not messagebox.askyesno("Layouts", f"Replace the saved layout “{n}”?", parent=self): return
        self.dir.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(self.get(), indent=1, ensure_ascii=False), encoding="utf-8"); self.fill(); self.tree.selection_set(n)

    def load(self):
        s = self.tree.selection()
        if not s: return messagebox.showinfo("Layouts", "Pick a saved layout first.", parent=self)
        if not messagebox.askyesno("Layouts", f"Switch to “{s[0]}”?\nYour current layout is saved as “before {s[0]}” first.", parent=self): return
        try:
            data = json.loads((self.dir / (s[0] + ".json")).read_text(encoding="utf-8"))
            (self.dir).mkdir(parents=True, exist_ok=True); (self.dir / ("before " + s[0] + ".json")).write_text(json.dumps(self.get(), indent=1, ensure_ascii=False), encoding="utf-8")
            self.apply(data); self.fill()
        except Exception as e: messagebox.showerror("Layouts", f"Could not load it: {e}", parent=self)

    def delete(self):
        s = self.tree.selection()
        if s and messagebox.askyesno("Layouts", f"Delete the saved layout “{s[0]}”?", parent=self):
            try: (self.dir / (s[0] + ".json")).unlink()
            except OSError: pass
            self.fill()

class LayoutTab(ttk.Frame):
    def __init__(self, parent, dnd=False):
        super().__init__(parent)
        self.cfg, self.page, self.sel = {"columns": 4, "buttons": []}, None, None
        self.v = {k: tk.StringVar() for k in ("label", "icon", "page", "color", "type", "target", "extra")}
        self.cols = tk.IntVar(value=4)
        self.photos = {}
        left = ttk.Frame(self); left.pack(side="left", fill="both", expand=True, padx=(18, 10), pady=16)
        bar = Flow(left); bar.pack(fill="x", pady=(0, 12))
        self.pages = Cmb(bar, state="readonly", width=14); self.segs = None if not MONO else newlook.Pages(bar, self.set_page); bar.add(self.segs or self.pages)
        self.pages.bind("<<ComboboxSelected>>", lambda e: self.set_page(self.pages.get()))
        bar.add(Btn(bar, text="Add button", command=self.add, style="Accent.TButton"), True)
        bar.add(More(bar, [*([] if MONO else [("New page", self.new_page), ("2 columns", lambda: self.set_cols(2)), ("3 columns", lambda: self.set_cols(3)), ("4 columns", lambda: self.set_cols(4))]), ("Saved layouts…", self.layouts), ("Removed buttons…", self.recently), ("Reload", self.reload)]), True)
        self.board = tk.Canvas(left, bg=BG, highlightthickness=0)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Configure>", lambda e: self.draw()); self.board.bind("<MouseWheel>", lambda e: self.board.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.rects, self.over, self.due, self.hv, self.lift = [], None, True, None, {}
        self.board.bind("<Motion>", lambda e: self.hover(self.button_at(e))); self.board.bind("<Leave>", lambda e: self.hover(None))
        if dnd:   # drop a picture on a button and it becomes that button's icon
            from tkinterdnd2 import DND_FILES
            self.board.drop_target_register(DND_FILES)
            self.board.dnd_bind("<<DropPosition>>", self.drag_over); self.board.dnd_bind("<<DropLeave>>", lambda e: (self.set_over(None), "copy")[1]); self.board.dnd_bind("<<Drop>>", self.drop_img)
            ttk.Label(left, text="Drop a picture onto a button to make it that button's icon", style="Muted.TLabel").pack(side="bottom", anchor="w", pady=(6, 0))

        hold = ttk.Frame(self, width=324 if MONO else 344); hold.pack(side="right", fill="y", padx=(10, 18), pady=16)
        right = ttk.Frame(hold, style="Panel.TFrame"); right.place(x=0, y=0, relwidth=1, relheight=1); right.pack_propagate(False); hold.pack_configure(before=left)   # the side panel keeps its width however wide the toolbar is
        # the buttons stay at the bottom of the panel; only the form above them scrolls when the window is low
        bf = ttk.Frame(right, style="Card.TFrame"); bf.pack(side="bottom", fill="x", padx=18, pady=(10, 16))
        Btn(bf, text="Save", style="Accent.TButton", command=self.apply).pack(fill="x")
        mv = ttk.Frame(bf, style="Card.TFrame"); mv.pack(fill="x", pady=(8, 0)); mv.columnconfigure(2, weight=1)
        for n, (tx, fn, sty, w_) in enumerate((("◀", lambda: self.move(-1), "TButton", 3), ("▶", lambda: self.move(1), "TButton", 3), ("Delete", self.delete, "Danger.TButton", -6))): Btn(mv, text=tx, command=fn, style=sty, width=w_).grid(row=0, column=n, sticky="e" if n == 2 else "w", padx=(0, 8 if n < 2 else 0))
        self.foot = bf
        area = ScrollArea(right, True); self.side, self.empty = right, newlook.Side(right, lambda: ("Nothing playing", "Click a button to edit it")) if MONO else ttk.Label(right, text="Click a button to edit it", style="Muted.TLabel"); self.area = area; area.pack(fill="both", expand=True, padx=(18, 4), pady=(16, 8)); inner = area.body
        self.head = newlook.Head(inner) if MONO else None; self.head and self.head.pack(fill="x")
        def row(text, w, box=None, side=None):
            ttk.Label(box or inner, text=text, style="CardMuted.TLabel").pack(anchor="w", pady=(10, 3)); w.pack(fill="x")
        def pair():
            f = ttk.Frame(inner, style="Card.TFrame"); f.pack(fill="x"); L_ = []
            for n in (0, 1): f.columnconfigure(n, weight=1, uniform="p"); q = ttk.Frame(f, style="Card.TFrame"); q.grid(row=0, column=n, sticky="ew", padx=(10 * n, 0)); L_.append(q)
            return L_
        a_, b_ = pair(); row("Label", Ent(a_, textvariable=self.v["label"], width=8), a_)
        self.pagebox = Cmb(b_, textvariable=self.v["page"], width=8); row("Group" if MONO else "Page", self.pagebox, b_)
        ic = ttk.Frame(inner, style="Card.TFrame")
        Ent(ic, textvariable=self.v["icon"], width=5).pack(side="left")
        More(ic, [("Choose a picture…", self.choose_img), ("Use the app's own logo", self.auto_logo), ("Remove the picture", self.clear_img)], "Picture").pack(side="left", padx=(8, 0))
        row("Icon", ic)
        self.imgl = ttk.Label(inner, text="", style="CardMuted.TLabel", font=(FUI, pt(8))); self.imgl.pack(anchor="w")
        tb = Cmb(inner, textvariable=self.v["type"], values=ACTIONS, state="readonly", width=8)
        tb.bind("<<ComboboxSelected>>", lambda e: self.hint()); row("When you tap it", tb)
        Ent(inner, textvariable=self.v["target"]).pack(fill="x", pady=(8, 0))
        self.hintl = wrap(ttk.Label(inner, text="", style="CardMuted.TLabel", font=(FUI, pt(9)))); self.hintl.pack(fill="x", pady=(3, 14))
        fo = Fold(inner, "More settings"); fo.pack(fill="x"); more = fo.body
        cf = ttk.Frame(more, style="Card.TFrame")
        Btn(cf, text="Pick", width=4, command=self.pick).pack(side="right", padx=(6, 0)); Ent(cf, textvariable=self.v["color"], width=7).pack(side="left", fill="x", expand=True); row("Color", cf, more)
        row("Plugin options (JSON)", Ent(more, textvariable=self.v["extra"]), more)
        self.lock = tk.BooleanVar(); Chk(more, text="Ask for fingerprint or face first", variable=self.lock).pack(anchor="w", pady=(12, 4))
        self.mt = 0
        self.reload()
        self.after(2000, self.watch)

    def layouts(self):
        def apply(data):
            if not isinstance(data.get("buttons"), list): raise ValueError("that file is not a deck layout")
            imgs = data.pop("_logos", {}); self.cfg = data; self.save(); import logos_api; logos_api.repair(imgs); self.reload()
        def get():   # a saved layout carries its logos, so it looks the same on any PhoneDeck copy
            import logos_api; return dict(self.cfg, _logos=logos_api.pack({b["img"] for b in self.cfg.get("buttons", []) if b.get("img")}))
        LayoutsDialog(self, "deck", "Deck layouts (your pages and buttons)", get, apply)

    # -- data
    def reload(self):
        try: self.cfg = json.loads(CFG.read_text(encoding="utf-8"))
        except Exception: self.cfg = {"columns": 4, "buttons": []}
        self.cols.set(self.cfg.get("columns", 4)); self.sel = None
        try: self.mt = CFG.stat().st_mtime
        except OSError: pass
        self.refresh_pages(); self.draw(); self.fill(None)

    def save(self):
        try:
            if CFG.exists(): shutil.copy(CFG, CFG.with_name("buttons.json.bak"))
            CFG.write_text(json.dumps(self.cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            self.mt = CFG.stat().st_mtime
        except Exception as e:
            messagebox.showerror("DECK", f"Could not save: {e}")

    def watch(self):   # the phone's editor changed buttons.json -> show it here
        try:
            if CFG.stat().st_mtime != self.mt: self.reload()
        except OSError: pass
        self.after(2000, self.watch)

    def page_names(self):
        return sorted(dict.fromkeys(map(self.pg, self.cfg["buttons"])), key=lambda n: newlook.GROUPS.index(n) if MONO and n in newlook.GROUPS else 9 if MONO else 0) or ["Main"]
    def pg(self, b): return newlook.group(b) if MONO else b.get("page") or "Main"      # the New look sorts the buttons into its own groups; your pages stay as they are

    def refresh_pages(self):
        names = self.page_names()
        if self.page not in names: self.page = names[0]
        self.pages["values"] = names; self.pages.set(self.page); self.pagebox["values"] = list(dict.fromkeys(newlook.GROUPS + names)) if MONO else names; self.segs and self.segs.show(names, self.page)

    def set_page(self, p):
        self.page, self.sel, self.due = p, None, True; self.segs and self.segs.show(self.page_names(), p); self.draw(); self.fill(None)

    def new_page(self):
        n = simpledialog.askstring("New page", "Page name:", parent=self)
        if n and n.strip():
            self.page = n.strip(); self.pages["values"] = self.page_names() + [self.page]
            self.pages.set(self.page); self.sel = None; self.draw(); self.fill(None)

    def set_cols(self, n): self.cols.set(n); self.on_cols()
    def on_cols(self):
        try: self.cfg["columns"] = max(2, min(4, int(self.cols.get())))
        except Exception: return
        self.save(); self.draw()

    # -- preview: rounded tiles on a canvas, like the phone
    def color(self, c):
        try: self.winfo_rgb(c); return c
        except Exception: return "#374151"

    def rrect(self, x1, y1, x2, y2, r, **kw):
        pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
        return self.board.create_polygon(pts, smooth=True, **kw)

    def photo(self, url, size):
        key = (url, size)
        if key not in self.photos:
            try:
                from PIL import Image, ImageTk
                im = Image.open(paths.where(url.lstrip("/"))).convert("RGBA"); im.thumbnail((size, size)); im = newlook.grey(im) if MONO else im
                self.photos[key] = ImageTk.PhotoImage(im)
            except Exception: self.photos[key] = None
        return self.photos[key]

    def tile(self, col, w, h, lv=3):
        """The phone's tile: a dark plate with a hint of the button's colour. Drawn once per colour and size, then reused. lv: 1 and 2 are fainter, for coming in."""
        if MONO: return newlook.plate(w, h, round(h * .2), col, (0, .3, .7, 1)[lv])
        key = ("tile", col, w, h, lv)
        if key not in self.photos:
            try:
                from PIL import Image, ImageDraw, ImageTk
                k, rgb = 3, "#%02x%02x%02x" % tuple(v >> 8 for v in self.winfo_rgb(col)); W, H = w * k, h * k
                g = Image.new("RGB", (1, 64)); A, B = ([int(z[i:i + 2], 16) for i in (1, 3, 5)] for z in (_mix(S1, rgb, .22), _mix(S1, rgb, .16)))
                g.putdata([tuple(round(A[j] + (B[j] - A[j]) * i / 63) for j in range(3)) for i in range(64)]); im = g.resize((W, H))
                m = Image.new("L", (W, H), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), 14 * k, fill=255)
                im.putalpha(m); im = im.resize((w, h), Image.LANCZOS); al = im.getchannel("A")
                for n_, f in ((1, .3), (2, .7), (3, 1)): im.putalpha(al.point(lambda v: int(v * f))); self.photos[key[:4] + (n_,)] = ImageTk.PhotoImage(im)
            except Exception: self.photos[key] = None
        return self.photos[key]

    def draw(self):
        if MONO: return newlook.draw_deck(self)
        c = self.board; c.delete("all"); self.rects = []; still(self, "enter"); still(self, "ring"); still(self, "lift"); self.lift = {}
        W, H = max(c.winfo_width(), 300), max(c.winfo_height(), 200)
        items = [b for b in self.cfg["buttons"] if (b.get("page") or "Main") == self.page]
        n = max(2, int(self.cfg.get("columns", 4))); gap = 14
        s = int(max(76, min(210, (W - 4 - gap * (n - 1)) / n))); h = int(s * .72)
        x0 = max(2, (W - (n * s + (n - 1) * gap)) // 2); rows = -(-len(items) // n)
        c.configure(scrollregion=(0, 0, W, max(H, rows * (h + gap))))
        if not items:
            c.create_text(W // 2, H // 2, fill=MU, font=(FUI, pt(11)), text="No buttons on this page yet.\nPress “Add button” to make the first one.", justify="center")
        for i, b in enumerate(items):
            col = self.color(b.get("color") or "#374151")
            x, y = x0 + (i % n) * (s + gap), 2 + (i // n) * (h + gap)
            tag = f"t{i}"; self.rects.append((x, y, x + s, y + h, b)); hot = b is self.over
            tl = self.tile(col, s, h)
            if tl: c.create_image(x, y, image=tl, anchor="nw", tags=(tag, "plate"))
            else: self.rrect(x, y, x + s, y + h, 20, fill=S2, outline="", tags=tag)
            if hot or b is self.sel: self.rrect(x + 1, y + 1, x + s - 1, y + h - 1, 16, fill="", outline="#ffffff" if hot else AC, width=2, tags=(tag, "ring"))
            my = y + int(h * .17) + int(h * .46) // 2; img = self.photo(b["img"], int(h * .38)) if b.get("img") else None
            if img: c.create_image(x + s // 2, my, image=img, tags=(tag, "pic"))
            else: c.create_text(x + s // 2, my, text=b.get("icon") or "⬛", fill=TX, font=("Segoe UI Emoji", -max(15, int(h * .23))), tags=(tag, "pic"))
            self.name(c, x + s // 2, y + int(h * .82), b.get("label", ""), s - 16, tag)
            c.tag_bind(tag, "<Button-1>", lambda e, b=b: self.select(b))
        if self.due and c.winfo_width() > 40 and items: self.due = False; self.enter()
        elif self.hv is not None: b, self.hv = self.hv, None; self.hover(b, True)

    # -- motion: the buttons come in one after the other, rise and glow under the pointer
    def arrive(self): self.due = True; self.after_idle(lambda: self.due and self.draw())

    def enter(self):
        c, n = self.board, len(self.rects); self.lift = {}; seen = {}; total = 210 + 20 * min(n, 18)
        cols = [(AC if r[4] is self.sel else S1, *self.cell) for r in self.rects] if MONO else [(self.color(r[4].get("color") or "#374151"), r[2] - r[0], r[3] - r[1]) for r in self.rects]
        def step(p):
            t = (1 - (1 - p) ** (1 / 3)) * total      # back to plain time: every button has its own start
            for i in range(n):
                q = max(0, min(1, (t - 20 * min(i, 18)) / 210)); q = 1 - (1 - q) ** 3; y = round(18 * (1 - q)); lv = 0 if q <= .02 else 1 if q < .55 else 2 if q < .9 else 3
                if self.lift.get(i, 0) != y: c.move(f"t{i}", 0, y - self.lift.get(i, 0)); self.lift[i] = y
                if seen.get(i) != lv:
                    seen[i] = lv; c.itemconfigure(f"t{i}", state="hidden" if not lv else "normal"); im = self.tile(*cols[i], lv) if lv else None
                    if im: c.itemconfigure(f"t{i}&&plate", image=im)
                    c.itemconfigure(f"t{i}&&name", fill=_mix(BG, TX, (.3, .3, .7, 1)[lv]))
        anim(self, "enter", total, step)

    def ring(self):      # the frame around the chosen button closes in on it
        r = next((r for r in self.rects if r[4] is self.sel), None)
        if not r or not MOVE[0]: return
        c, i = self.board, self.rects.index(r); it = c.find_withtag(f"t{i}&&ring")
        if not it: return
        w = [r[0] + 1, r[1] + 1, r[2] - 1, r[3] - 1]
        def step(p):
            g = 9 * (1 - p); y = self.lift.get(i, 0); a, b, d, e = w[0] - g, w[1] - g + y, w[2] + g, w[3] + g + y; k = 16 + g
            c.coords(it[0], a + k, b, d - k, b, d, b, d, b + k, d, e - k, d, e, d - k, e, a + k, e, a, e, a, e - k, a, b + k, a, b); c.itemconfigure(it[0], outline=_mix(BG, AC, .25 + .75 * p))
        anim(self, "ring", 260, step)

    def hover(self, b, now=False):
        if b is self.hv or "enter" in self.__dict__.get("_an", {}): return
        self.hv = b; c = self.board; k = next((i for i, r in enumerate(self.rects) if r[4] is b), None); c.delete("glow"); c.configure(cursor="hand2" if k is not None else "")
        if k is not None and MOVE[0]:
            x0, y0, x1, y1 = self.rects[k][:4]; im = self.glow(self.color(b.get("color") or "#374151"), x1 - x0, y1 - y0)
            if im: c.create_image((x0 + x1) // 2, (y0 + y1) // 2 + 5, image=im, tags="glow"); c.tag_lower("glow")
        if not MOVE[0]: return
        old = dict(self.lift); ks = {i for i, y in old.items() if y} | ({k} if k is not None else set())
        def step(p):
            for i in ks:
                y = round(old.get(i, 0) + ((-5 if i == k else 0) - old.get(i, 0)) * p); d = y - self.lift.get(i, 0)
                if d: c.move(f"t{i}", 0, d); self.lift[i] = y
        if now: step(1)
        else: anim(self, "lift", 150, step)

    def glow(self, col, w, h):
        """A soft light in the button's own colour, shown under it while the pointer is on it."""
        if MONO: return None
        key = ("glow", col, w, h)
        if key not in self.photos:
            try:
                from PIL import Image, ImageDraw, ImageFilter, ImageTk
                rgb = _mix("#%02x%02x%02x" % tuple(v >> 8 for v in self.winfo_rgb(col)), "#ffffff", .12); q = 26; m = Image.new("L", ((w + 2 * q) // 4, (h + 2 * q) // 4), 0)
                ImageDraw.Draw(m).rounded_rectangle((q // 4, q // 4, (w + q) // 4, (h + q) // 4), 4, fill=150); m = m.filter(ImageFilter.GaussianBlur(3)).resize((w + 2 * q, h + 2 * q), Image.BICUBIC)
                im = Image.new("RGBA", m.size, rgb); im.putalpha(m); self.photos[key] = ImageTk.PhotoImage(im)
            except Exception: self.photos[key] = None
        return self.photos[key]

    def name(self, c, x, y, text, room, tag):   # one line; a long name ends in "…"
        if not hasattr(self, "nf"): self.nf = tkfont.Font(family=FUI, size=11 if MONO else 10)
        text = " ".join(text.split())
        if self.nf.measure(text) > room:
            while text and self.nf.measure(text + "…") > room: text = text[:-1]
            text = text.rstrip() + "…"
        c.create_text(x, y, text=text, fill=TX, font=self.nf, tags=(tag, "name"))

    def select(self, b):
        new = b is not self.sel; self.sel = b; self.fill(b); self.draw(); new and self.ring()

    def button_at(self, e):
        x, y = e.x_root - self.board.winfo_rootx(), self.board.canvasy(e.y_root - self.board.winfo_rooty())
        return next((b for x0, y0, x1, y1, b in self.rects if x0 <= x <= x1 and y0 <= y <= y1), None)

    def set_over(self, b):
        if b is not self.over: self.over = b; self.draw()

    def drag_over(self, e): self.set_over(self.button_at(e)); return "copy"

    def drop_img(self, e):
        b = self.button_at(e); self.set_over(None)
        files = [f for f in self.tk.splitlist(e.data) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"))]
        if not b: messagebox.showinfo("DECK", "Drop the picture right on top of a button.", parent=self)
        elif not files: messagebox.showinfo("DECK", "That isn't a picture (png, jpg, webp, gif).", parent=self)
        else:
            try:
                import media_api
                media_api.clear_icon(b.get("img")); b["img"] = media_api.save_icon(files[0], b["id"])
            except Exception as ex: return messagebox.showerror("DECK", f"Couldn't use that image:\n{ex}", parent=self) or "copy"
            self.photos.clear(); self.sel = b; self.save(); self.fill(b); self.draw()
        return "copy"

    # -- form
    def hint(self): self.hintl.config(text=HINTS.get(self.v["type"].get(), ""))

    def fill(self, b):
        v = self.v
        if b and str(self.side.cget("style")) == "TFrame": anim(self, "side", 240, lambda p: self.side.place_configure(x=round(46 * (1 - p))))      # the panel slides in
        self.side.configure(style="Panel.TFrame" if b else "TFrame")
        if b: self.empty.place_forget(); self.foot.pack(side="bottom", fill="x", padx=18, pady=(10, 16)); self.area.pack(fill="both", expand=True, padx=(18, 4), pady=(16, 8))
        else: self.foot.pack_forget(); self.area.pack_forget(); self.empty.place(relwidth=1, relheight=1) if MONO else self.empty.place(relx=.5, rely=.4, anchor="center")
        if b and MONO: self.head.show(b, self.photo)
        if not b:
            for k in v: v[k].set("")
            self.lock.set(False)
            v["page"].set(self.page or ""); v["type"].set("launch"); v["color"].set("#2563eb"); self.imgl.config(text=""); self.hint(); return
        a = b.get("action", {}); t = a.get("type", "launch")
        v["label"].set(b.get("label", "")); v["icon"].set(b.get("icon", "")); v["page"].set(self.pg(b))
        v["color"].set(b.get("color", "#374151")); v["type"].set(t)
        v["target"].set(",".join(a.get("keys", [])) if t == "hotkey" else a.get("name", "") if t == "plugin" else a.get("target", ""))
        v["extra"].set(json.dumps(a["args"]) if a.get("args") else ""); self.lock.set(bool(b.get("lock")))
        self.imgl.config(text="Using an image (overrides the emoji)" if b.get("img") else ""); self.hint()

    def choose_img(self):
        if not self.sel: return messagebox.showinfo("DECK", "Select a button first.", parent=self)
        p = filedialog.askopenfilename(parent=self, title="Choose a button image",
                                       filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.gif"), ("All files", "*.*")])
        if not p: return
        try:
            import media_api
            media_api.clear_icon(self.sel.get("img"))
            self.sel["img"] = media_api.save_icon(p, self.sel["id"])
        except Exception as e: return messagebox.showerror("DECK", f"Couldn't use that image:\n{e}", parent=self)
        self.save(); self.fill(self.sel); self.draw()

    def auto_logo(self):
        if not self.sel: return messagebox.showinfo("DECK", "Select a button first.", parent=self)
        self.apply(); self.config(cursor="watch"); self.update_idletasks()    # take the target typed in the panel first
        try: import logos_api; url, msg = logos_api.auto(self.sel)
        finally: self.config(cursor="")
        if not url: return messagebox.showinfo("Auto logo", msg, parent=self)
        self.sel["img"] = url; self.save(); self.fill(self.sel); self.draw()

    def clear_img(self):
        if self.sel and self.sel.get("img"):
            import media_api
            media_api.clear_icon(self.sel.pop("img")); self.save(); self.fill(self.sel); self.draw()

    def action(self):
        t, val = self.v["type"].get(), self.v["target"].get().strip(); a = {"type": t}
        if t == "hotkey": a["keys"] = [k.strip() for k in val.split(",") if k.strip()]
        elif t == "plugin":
            a["name"] = val; ex = self.v["extra"].get().strip()
            if ex: a["args"] = json.loads(ex)
        elif t not in ("audio", "pc"): a["target"] = val
        return a

    def apply(self):
        b = self.sel
        if not b: return self.add()
        try: act = self.action()
        except ValueError:
            return messagebox.showerror("DECK", "Plugin args must be valid JSON, e.g. {\"key\": \"volumemute\"}")
        b.update(label=self.v["label"].get().strip() or "Button", icon=self.v["icon"].get(),
                 **{"group" if MONO else "page": self.v["page"].get().strip() or "Main"}, color=self.v["color"].get().strip() or "#374151", action=act)
        if self.lock.get(): b["lock"] = True
        else: b.pop("lock", None)
        self.page = self.pg(b); MONO and self.head.show(b, self.photo); self.save(); self.refresh_pages(); self.draw()

    def add(self):
        b = {"id": f"btn{int(time.time() * 1000) % 10**8}", "page": self.page or "Main", "label": "New button", **({"group": self.page or "Apps", "page": self.cfg["buttons"][0].get("page") or "Main" if self.cfg["buttons"] else "Main"} if MONO else {}),
             "icon": "⭐", "color": "#2563eb", "action": {"type": "launch", "target": ""}}
        self.cfg["buttons"].append(b); self.save(); self.refresh_pages(); self.select(b)

    def delete(self):
        if self.sel and messagebox.askyesno("Delete", f"Delete “{self.sel.get('label')}”?", parent=self):
            import btn_trash; btn_trash.add([self.sel])   # kept 30 days in Recently deleted (its picture too)
            self.cfg["buttons"].remove(self.sel); self.sel = None
            self.save(); self.refresh_pages(); self.draw(); self.fill(None)

    def recently(self):
        import btn_trash
        d = tk.Toplevel(self); d.title("Recently deleted"); d.configure(bg=BG); d.geometry("460x360"); d.transient(self)
        ttk.Label(d, text="Deleted buttons are kept for 30 days, then removed for good.", style="Muted.TLabel").pack(anchor="w", padx=14, pady=(12, 6))
        lb = tk.Listbox(d, bg=S1, fg=TX, selectbackground=AC, selectforeground=BG, relief="flat", highlightthickness=0, font=(FUI, pt(11)), activestyle="none")
        lb.pack(fill="both", expand=True, padx=14); items = []
        def fill():
            items[:] = btn_trash.listing(); lb.delete(0, "end")
            for x in items: lb.insert("end", f"  {x['icon']}  {x['label']}   ·   {x['page']}   ·   {x['left']} days left")
            if not items: lb.insert("end", "  Nothing deleted recently.")
        def pick():
            s = lb.curselection(); return items[s[0]] if s and items else None
        def restore():
            x = pick()
            if x and btn_trash.restore(x["id"]): self.reload(); fill()
        def forget():
            x = pick()
            if x and messagebox.askyesno("Delete forever", f"Delete “{x['label']}” forever? It cannot be recovered.", parent=d): btn_trash.forget(x["id"]); fill()
        bf = ttk.Frame(d); bf.pack(fill="x", padx=14, pady=12)
        Btn(bf, text="Restore", style="Accent.TButton", command=restore).pack(side="left", expand=True, fill="x")
        Btn(bf, text="Delete forever", command=forget).pack(side="left", expand=True, fill="x", padx=(8, 0))
        fill()

    def move(self, d):
        b, L = self.sel, self.cfg["buttons"]
        if not b: return
        page = [x for x in L if self.pg(x) == self.page]
        i = page.index(b); j = i + d
        if 0 <= j < len(page):
            a, c = L.index(page[i]), L.index(page[j]); L[a], L[c] = L[c], L[a]
            self.save(); self.draw()

    def pick(self):
        c = colorchooser.askcolor(color=self.v["color"].get() or None, parent=self)[1]
        if c: self.v["color"].set(c)

# ------------------------------------------------------------------ phone file manager
DND_ERR = ""   # why drag & drop is missing (shown in the window), filled in by main()
NO_DND = lambda: ("Drag & drop is not available here" + (f" ({DND_ERR})" if DND_ERR else "") + ".  Use the buttons instead.\n"
                  "Running the .exe? Rebuild it with  --collect-all tkinterdnd2  (PhoneDeck.bat > 7).  Running from source? pip install tkinterdnd2")

class Preview(tk.Frame):
    """Shows what a phone file contains: the picture, the text, or the details. Pulls the file over adb in the background."""
    TEXT = set("txt md json csv log ini xml html htm py js css yml yaml cfg bat sh srt lrc".split())
    def __init__(self, parent, width=300):
        super().__init__(parent, width=width, bg=S1); self.pack_propagate(False)
        self.gen, self.cache, self.tmp, self.ph = 0, {}, tempfile.mkdtemp(), None
        self.head = tk.Label(self, bg=S1, fg=TX, font=FB, anchor="w", justify="left", wraplength=width - 16)
        self.head.pack(fill="x", padx=8, pady=(8, 2))
        self.meta = tk.Label(self, bg=S1, fg=MU, font=(FUI, pt(9)), anchor="w", justify="left", wraplength=width - 16)
        self.meta.pack(fill="x", padx=8)
        self.img = tk.Label(self, bg=S1); self.txt = tk.Text(self, bg=S1, fg=TX, bd=0, highlightthickness=0, wrap="word", font=("Consolas", 9), width=1, height=1, insertbackground=TX)
        self.facts, self.fx = False, tk.Frame(self, bg=S1); self.show(None)
    def clear(self, head="", meta=""):
        self.img.pack_forget(); self.txt.pack_forget(); self.fx.pack_forget(); self.head.config(text=head); self.meta.config(text=meta)
    def show(self, rel, it=None):
        self.gen += 1; g = self.gen
        if not rel or not it: return self.clear("Details" if self.facts else "Preview", "Click a file to see more about it." if self.facts else "Click a file to see what is inside it.")
        if self.facts: return self.about(rel, it, g)
        meta = f"{it['cat']} · " + ("" if it["dir"] else fmt(it["size"]) + " · ") + it.get("mtime", "")[:16]
        self.clear(re.sub(r"^\d+_", "", it["name"]), meta)
        ext = it["name"].rsplit(".", 1)[-1].lower() if "." in it["name"] else ""
        if it["dir"]: return self.meta.config(text="Folder · double-click to open")
        img, txt = ext in F.IMG - {"heic"}, ext in self.TEXT
        if not (img or txt): return self.meta.config(text=meta + "\nDouble-click to open it on the PC.")
        if it["size"] > (40 << 20): return self.meta.config(text=meta + "\nToo big to preview. Double-click to open it.")
        self.meta.config(text=meta + "\nLoading…")
        def work():
            try:
                f = self.cache.get(rel)
                if not f or not os.path.exists(f):
                    d = tempfile.mkdtemp(dir=self.tmp); F.adb("pull", F.full(rel)[0], d, timeout=300); f = os.path.join(d, it["name"].rsplit("/", 1)[-1]); self.cache[rel] = f
                if img:
                    from PIL import Image, ImageOps, ImageTk
                    im = ImageOps.exif_transpose(Image.open(f)); w, h = im.size; im.thumbnail((self.winfo_width() - 16 or 284, 380))
                    r = ("img", im.convert("RGB"), f"{w}×{h}")
                else:
                    r = ("txt", open(f, "rb").read(30000).decode("utf-8", "replace"), "")
            except Exception as e: r = ("err", str(e)[:120], "")
            self.after(0, lambda: self.done(g, r, meta))
        threading.Thread(target=work, daemon=True).start()
    def about(self, rel, it, g):
        """The Details pane: a small picture and the facts, without fetching the whole file."""
        self.clear(re.sub(r"^\d+_", "", it["name"])); [c.destroy() for c in self.fx.winfo_children()]; self.fx.columnconfigure(1, weight=1); ext = it["name"].rsplit(".", 1)[-1].upper() if "." in it["name"] and not it["dir"] else ""
        rows = [("Type", "Folder" if it["dir"] else it["cat"] + (f" ({ext})" if ext else "")), ("Size", "" if it["dir"] else fmt(it["size"])), ("Modified", it["mtime"][:16]), ("Folder", "/ " + rel.rpartition("/")[0].replace("/", " / ")), ("Tags", " ".join("#" + t for t in it["tags"]) or "None")]
        for n, (k, v) in enumerate(r for r in rows if r[1]):
            for c, (t, col) in enumerate(((k, MU), (v, TX))): tk.Label(self.fx, text=t, bg=S1, fg=col, font=(FUI, pt(9)), anchor="nw", justify="left", wraplength=0 if not c else 170).grid(row=n, column=c, sticky="nw", padx=(0, 14), pady=4)
        self.fx.pack(fill="x", padx=8, pady=(10, 0))
        if not V.has_picture(it): return
        def work():
            try: im = V.fitted(V.small(F.full(rel)[0], it["mtime"] + str(it["size"])), 250, True)
            except Exception: return
            try: self.after(0, lambda: self.done(g, ("img", im, ""), ""))
            except (tk.TclError, RuntimeError): pass
        threading.Thread(target=work, daemon=True).start()
    def done(self, g, r, meta):
        if g != self.gen: return          # the selection moved on
        k, v, extra = r
        if k == "img":
            from PIL import ImageTk
            self.ph = ImageTk.PhotoImage(v); self.img.config(image=self.ph); self.img.pack(padx=8, pady=8, anchor="n"); extra and self.meta.config(text=meta + " · " + extra)
        elif k == "txt":
            self.txt.config(state="normal"); self.txt.delete("1.0", "end"); self.txt.insert("1.0", v or "(empty)"); self.txt.config(state="disabled")
            self.txt.pack(fill="both", expand=True, padx=8, pady=8); self.meta.config(text=meta)
        else: self.meta.config(text=meta + "\nCan't preview: " + v)

class DupDialog(tk.Toplevel):
    """Finds identical files (same content, any name) in this folder and below, keeps one of each, and moves the rest to the phone's Trash."""
    def __init__(self, files):
        super().__init__(files); self.files = files; self.title("Duplicate files"); self.configure(bg=BG); self.geometry("1000x600"); self.transient(files)
        where = "/" + files.path if files.path else "the whole vault"
        self.head = ttk.Label(self, text=f"Scanning {where} for identical files…", style="Muted.TLabel", wraplength=960); self.head.pack(anchor="w", padx=14, pady=(12, 6))
        bar = ttk.Frame(self); bar.pack(side="bottom", fill="x", padx=14, pady=10)
        self.go = Btn(bar, text="Move marked to Trash", command=self.trash, state="disabled"); self.go.pack(side="right")
        Btn(bar, text="Mark all but one", command=lambda: self.automark()).pack(side="left")
        Btn(bar, text="Mark none", command=lambda: self.automark(False)).pack(side="left", padx=6)
        self.sum = ttk.Label(bar, text="", style="Muted.TLabel"); self.sum.pack(side="left", padx=12)
        body = ttk.Frame(self); body.pack(fill="both", expand=True, padx=14)
        self.pv = Preview(body); self.pv.pack(side="right", fill="y", padx=(8, 0))
        self.tree = ttk.Treeview(body, columns=("act", "size"), selectmode="browse")
        self.tree.heading("#0", text="File (click the Action column to switch)", anchor="w"); self.tree.column("#0", width=430)
        self.tree.heading("act", text="Action", anchor="w"); self.tree.column("act", width=110)
        self.tree.heading("size", text="Size", anchor="w"); self.tree.column("size", width=80)
        sb = ttk.Scrollbar(body, command=self.tree.yview); self.tree.configure(yscrollcommand=bar_(sb)); sb.pack(side="right", fill="y"); self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Button-1>", self.click); self.tree.bind("<<TreeviewSelect>>", self.peek)
        self.groups, self.mark, self.info = [], {}, {}
        threading.Thread(target=self.scan, daemon=True).start()

    def scan(self):
        try: r = F.dupes(self.files.path)
        except Exception as e: r = e
        self.after(0, lambda: self.fill(r))

    def fill(self, r):
        if isinstance(r, Exception): return self.head.config(text="Scan failed: " + str(r)[:200])
        self.groups = r
        if not r: return self.head.config(text="No duplicates found here. Every file is different.")
        n = sum(len(g["files"]) - 1 for g in r)
        self.head.config(text=f"{len(r)} sets of identical files · {n} extra copies. The copy with the cleanest name is kept; the others are marked for the Trash (you can restore them from Trash).")
        for gi, g in enumerate(r):
            top = self.tree.insert("", "end", iid=f"g{gi}", open=True, text=f"{len(g['files'])} identical copies · {fmt(g['size'])} each", values=("", ""))
            for fi, f in enumerate(sorted(g["files"], key=lambda f: (len(f.rsplit("/", 1)[-1]), len(f), f))):
                self.tree.insert(top, "end", iid=f"f{gi}_{fi}", text="  " + f, image=icon("file", 18, MU) or "", values=("", fmt(g["size"])))
                self.info[f"f{gi}_{fi}"] = (f, g["size"])
        self.automark()

    def automark(self, on=True):
        for gi, g in enumerate(self.groups):
            for fi in range(len(g["files"])): self.mark[f"f{gi}_{fi}"] = on and fi > 0
        self.paint()

    def paint(self):
        for iid, m in self.mark.items(): self.tree.set(iid, "act", "Delete" if m else "Keep")
        k = [self.info[i] for i, m in self.mark.items() if m]
        self.sum.config(text=f"{len(k)} marked · frees {fmt(sum(s for _, s in k))}"); self.go.config(state="normal" if k else "disabled")

    def click(self, e):
        iid = self.tree.identify_row(e.y)
        if iid in self.mark and self.tree.identify_column(e.x) == "#1":
            sib = [i for i in self.mark if i.split("_")[0] == iid.split("_")[0]]
            if not self.mark[iid] and sum(not self.mark[i] for i in sib) < 2: return messagebox.showinfo("Duplicates", "Keep at least one copy of each file.", parent=self)
            self.mark[iid] = not self.mark[iid]; self.paint()

    def peek(self, e=None):
        s = self.tree.selection()
        if s and s[0] in self.info:
            f, n = self.info[s[0]]; self.pv.show(f, {"name": f.rsplit("/", 1)[-1], "dir": False, "size": n, "mtime": "", "cat": F.cat(f)})
        else: self.pv.show(None)

    def trash(self):
        k = [self.info[i][0] for i, m in self.mark.items() if m]
        if not k or not messagebox.askyesno("Duplicates", f"Move {len(k)} duplicate file(s) to the phone's Trash?\nOne copy of each stays where it is.", parent=self): return
        self.go.config(state="disabled"); self.head.config(text="Moving to Trash…")
        def work():
            try:
                for f in k: F.op({"op": "delete", "path": f})
                r = None
            except Exception as ex: r = ex
            self.after(0, lambda: (self.files.refresh(), self.destroy(), messagebox.showerror("Duplicates", str(r)) if r else None))
        threading.Thread(target=work, daemon=True).start()

class OrganizeDialog(tk.Toplevel):
    """Sorts loose files into Photos, Documents and so on, only in the folders that are ticked here. Nothing is ticked at the start except folders that were selected in the list."""
    def __init__(self, files):
        super().__init__(files); self.files, self.vars, self.n = files, {}, {}; self.title("Organize"); self.configure(bg=BG); self.geometry("620x560"); self.minsize(480, 360); self.transient(files)
        ttk.Label(self, text="Which folders should be organized?", font=(FUI, pt(13), "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        wrap(ttk.Label(self, text="The files in a ticked folder move into Photos, Documents, Videos and so on inside that same folder. Folders you don't tick stay exactly as they are.", style="Muted.TLabel", justify="left")).pack(fill="x", padx=20)
        bar = ttk.Frame(self); bar.pack(side="bottom", fill="x", padx=20, pady=16); self.go = Btn(bar, text="Organize", style="Accent.TButton", command=self.run); self.go.pack(side="right"); Btn(bar, text="Cancel", command=self.destroy).pack(side="right", padx=8)
        self.sum = ttk.Label(bar, style="Muted.TLabel"); self.sum.pack(side="left")
        o = ttk.Frame(self, style="Panel.TFrame"); o.pack(fill="both", expand=True, padx=20, pady=(12, 0)); a = ScrollArea(o, True); a.pack(fill="both", expand=True, padx=14, pady=12); picked = {i["name"] for i in files.selected() if i["dir"]}
        self.rows = [(files.path, "Loose files here")] + [(files.rel(i), i["name"]) for i in sorted(files.items, key=lambda i: i["name"].lower()) if i["dir"]]
        for p, name in self.rows:
            r = ttk.Frame(a.body, style="Card.TFrame"); r.pack(fill="x", pady=3); v = tk.BooleanVar(value=p != files.path and name in picked); b = Chk(r, text=mid(name, 34), variable=v, command=self.count); b.pack(side="left"); b.state(["disabled"]); l = ttk.Label(r, text="Looking…", style="CardMuted.TLabel"); l.pack(side="right", padx=(8, 4)); self.vars[p] = (v, b, l)
        self.count(); self.bind("<Escape>", lambda e: self.destroy()); threading.Thread(target=self.look, args=(list(files.items),), daemon=True).start()
    def look(self, here):      # what would move, folder by folder
        for p, _ in self.rows:
            try: r = F.to_sort(p, here if p == self.files.path else None)
            except Exception: r = None
            try: self.after(0, self.found, p, r)
            except (tk.TclError, RuntimeError): return
    def found(self, p, r):
        v, b, l = self.vars[p]; n = sum(r.values()) if r else 0; self.n[p] = n
        l.config(text="Couldn't look inside" if r is None else ", ".join(f"{k} {c}" for k, c in sorted(r.items(), key=lambda x: -x[1])[:3]) + (f", {sum(sorted(r.values())[:-3])} more" if len(r) > 3 else "") if n else "Nothing to sort")
        if n: b.state(["!disabled"])
        else: v.set(False)
        self.count()
    def chosen(self): return [p for p, _ in self.rows if self.vars[p][0].get() and self.n.get(p)]
    def count(self):
        c = self.chosen(); n = sum(self.n[p] for p in c); self.go.state(["!disabled" if c else "disabled"]); self.sum.config(text=f"{n} file{'s' * (n != 1)} will move" if c else "Nothing ticked yet")
    def run(self):
        c = self.chosen(); self.destroy()
        def work():
            for p in c: F.op({"op": "organize", "path": p})
        c and self.files.run(work, lambda r: self.files.refresh(f"   ·   {len(c)} folder{'s' * (len(c) != 1)} organized" if c != [self.files.path] else "   ·   organized"), "Organizing…")

def converter():
    """ext/convert.py: the converter the phone's Files page uses too, read when it is needed."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("pd_convert", DATA / "ext" / "convert.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

GOOD = {"mp3": ("everywhere", "Plays on everything"), "m4a": ("small", "Small file, good sound"), "wav": ("full quality", "Full quality, big file"), "flac": ("lossless", "Full quality, smaller file"), "ogg": ("open", "Small, for games and apps"), "opus": ("smallest", "The smallest that still sounds good"),
        "aac": ("phones", "For phones and TVs"), "wma": ("old Windows", "For old Windows programs"), "aiff": ("Mac", "Full quality, for a Mac"), "mp4": ("everywhere", "Plays on everything"), "mkv": ("keeps all", "Keeps the picture as it is"), "mov": ("Apple", "For Apple and video editing"), "webm": ("websites", "For websites"),
        "avi": ("old", "For old players"), "wmv": ("old Windows", "For old Windows programs"), "3gp": ("old phones", "For old phones"), "gif": ("moving", "Short moving picture, no sound"), "jpg": ("small", "Small file, best for sharing"), "png": ("sharp", "Sharp, keeps see-through parts"), "webp": ("web", "Small file for websites"),
        "bmp": ("very big", "Old type, very big file"), "tiff": ("print", "For printing"), "ico": ("icon", "Windows icon"), "avif": ("tiny", "The smallest picture file"), "pdf": ("looks the same", "Looks the same everywhere"), "docx": ("Word", "Edit it in Word"), "doc": ("old Word", "For old Word"), "odt": ("LibreOffice", "Edit it in LibreOffice"),
        "rtf": ("any editor", "Opens in every text program"), "txt": ("only words", "Only the words"), "html": ("web page", "Opens in a browser"), "epub": ("e-book", "For e-book readers"), "xlsx": ("Excel", "Edit it in Excel"), "xls": ("old Excel", "For old Excel"), "ods": ("LibreOffice", "Edit it in LibreOffice"), "csv": ("plain table", "A plain table for any program"),
        "json": ("for apps", "Data for apps"), "pptx": ("PowerPoint", "Edit it in PowerPoint"), "ppt": ("old", "For old PowerPoint"), "odp": ("LibreOffice", "Edit it in LibreOffice"), "zip": ("everywhere", "Opens on everything"), "7z": ("smallest", "The smallest archive"), "tar.gz": ("Linux", "For Linux"), "tar": ("Linux", "For Linux, not made smaller"),
        "srt": ("everywhere", "Works in every player"), "vtt": ("websites", "For websites"), "ass": ("styled", "With colours and places"), "lrc": ("lyrics", "Song lyrics")}      # what each type is good for: in the block, and in the middle

KEY = "#010203"      # this colour is see-through in the wheel's own window
def mid(t, n): return t if len(t) <= n else t[:n - n // 3 - 1] + "…" + t[-(n // 3):]

class Dial(tk.Canvas):
    """The conversion wheel. Every type the files can become is a block that says what it is good for. pick(type, dial) starts the conversion: the wheel fills up while it runs (progress) and then offers
    what to do with the result (finish). more() is the middle. shut() closes the window it is in; a wheel that has its own place on a page (shut=None) stays, and has nothing to show when groups is empty."""
    def __init__(self, parent, R, out, pick, more, shut=None):
        super().__init__(parent, bg=out, highlightthickness=0, cursor="hand2"); self.out, self.pick, self.more, self.shut, self._an = out, pick, more, shut, {}; self.dpi = max(1, self.winfo_fpixels("1i") / 96)
        self.mode, self.to, self.pct, self.note, self.spin, self.fan, self.pop, self.at, self.spins, self.seg, self.first, self.c, self.two, self.title_, self.name = "pick", "", None, "", 0, 1, 1, -2, False, [], [], .38, False, "", ""; self.fit(R)
        self.bind("<Motion>", lambda e: self.mark(self.hit(e.x, e.y))); self.bind("<Leave>", lambda e: self.mark(-2)); self.bind("<Button-1>", lambda e: self.choose(self.hit(e.x, e.y)))
    def fit(self, R): self.R = R; self.k = R / 196; self.kt = max(self.k, .9 * self.dpi); self.configure(width=2 * R, height=2 * R)
    def load(self, title, groups, name=""):
        self.title_, self.name = title, name; two = sum(len(l) for _, l in groups) > 10 and len(groups) > 1; self.first = []
        for (a, b), ring in zip(((.30, .63), (.63, .95)) if two else ((.38, .95),), (groups[:1], groups[1:]) if two else (groups,)):
            ts = [(g, t) for g, l in ring for t in l]
            self.first += [(i, len(ts), a, b, t, g) for i, (g, t) in enumerate(ts)]
        self.again()
    def open_(self, p): self.fan = p; self.draw()
    def hit(self, x, y):
        import math
        x, y = x - self.R, y - self.R; d = math.hypot(x, y) / self.R
        if d > 1.02: return -2
        if d < self.c: return -1
        return next((n for n, (i, m, a, b, t, g) in enumerate(self.seg) if a <= d <= b + .04 * (b > .9) and int(((math.atan2(y, x) + math.pi / 2) / (2 * math.pi) + 1 + .5 / m) % 1 * m) == i), -2)
    def mark(self, n):
        if n == self.at: return
        self.at = n; anim(self, "pop", 110, self.pop_) if n >= 0 else self.draw()
    def pop_(self, p): self.pop = p; self.draw()
    def draw(self):
        import math
        from PIL import Image, ImageDraw, ImageTk
        R, Q, k, kt, cv, n = self.R, 2, self.k, self.kt, self, self.at; C = R * Q; rim = _mix(BG, "#000000", .3); im = Image.new("RGB", (2 * C, 2 * C), self.out); d = ImageDraw.Draw(im)
        disc = lambda r, **q: d.ellipse((C - r * Q, C - r * Q, C + r * Q, C + r * Q), **q)
        disc(R - 1, fill=_mix(rim, S3, .55)); disc(R - 1 - 1.2 * k, fill=rim)
        def block(i, m, a, b, fill, out=0):      # a piece of the ring with round corners and an even gap to the next one
            cr, gap = 9 * k, 2.5 * k; a, b = a + gap + cr, b + out - gap - cr; mid, half = 2 * math.pi * i / m - math.pi / 2, math.pi / m * self.fan; at = lambda r, v: (C + r * Q * math.cos(v), C + r * Q * math.sin(v)); pts, ends = [], []
            for rad, off, back in ((b, cr, 0), (a, -cr, 1)):
                w = max(.01, half - (math.asin(min(1, (gap + cr) / rad)) if m > 1 else 0)); v = [mid - w + w * j / 30 for j in range(61)]; v = v[::-1] if back else v; pts += [at(rad, v[0]), *(at(rad + off, x) for x in v), at(rad, v[-1])]; ends += [at(rad, v[0]), at(rad, v[-1])]
            d.polygon(pts, fill=fill); q = cr * Q
            for px, py in ends: d.ellipse((px - q, py - q, px + q, py + q), fill=fill)
            if m > 1:
                for n1, n2 in ((1, 2), (3, 0)): d.line((*ends[n1], *ends[n2]), fill=fill, width=round(2 * q))
        if self.mode != "run":
            for j, (i, m, a, b, t, g) in enumerate(self.seg):
                on = j == n; block(i, m, a * R, b * R, _mix(S2, AC, self.pop) if on else S2, 5 * k * self.pop if on and b > .9 else 0)
            if not self.seg: block(0, 1, self.c * R, .95 * R, S2)
        else:      # the ring fills up; without a percentage a piece of it runs round
            ro, w = .82 * R * Q, round(20 * k * Q); box = (C - ro, C - ro, C + ro, C + ro); d.ellipse(box, outline=S2, width=w); a0, a1 = (-90, -90 + 3.6 * max(1, self.pct)) if self.pct is not None else (self.spin, self.spin + 80)
            d.arc(box, a0, a1, fill=AC, width=w); q, rr = w / 2, ro - w / 2
            for v in (a0, a1): vx, vy = C + rr * math.cos(math.radians(v)), C + rr * math.sin(math.radians(v)); d.ellipse((vx - q, vy - q, vx + q, vy + q), fill=AC)
        hub = self.c * R - 5 * k
        if self.mode != "run": disc(hub, fill=S3 if n == -1 else S1)
        im = im.resize((2 * R, 2 * R), Image.LANCZOS); lim = Image.new("L", (2 * R, 2 * R), 0); ImageDraw.Draw(lim).ellipse((1, 1, 2 * R - 2, 2 * R - 2), fill=255)
        self.im = ImageTk.PhotoImage(Image.composite(im, Image.new("RGB", im.size, self.out), lim)); cv.delete("all"); cv.create_image(0, 0, image=self.im, anchor="nw")
        text = lambda y, t, size, col, bold=False, w=0, top="center": cv.create_text(R, R + y * kt, anchor=top, text=t, fill=col, font=(FUI, pt(size), "bold") if bold else (FUI, pt(size)), width=(w or 1.75 * hub), justify="center")
        if self.mode == "run":
            text(-26, f"→ {self.to.upper()}", 12, MU, True); text(6, f"{self.pct}%" if self.pct is not None else "Working…", 24 if self.pct is not None else 16, TX, True, 250 * k); text(40, self.note, 9, MU, w=240 * k); return
        if self.fan > .6:
            for j, (i, m, a, b, t, g) in enumerate(self.seg):
                v, on = math.radians(i * 360 / m - 90), j == n; q = (a + b) / 2 * R + (3 * k if on and b > .9 else 0); x, y = R + q * math.cos(v), R + q * math.sin(v); sub = "" if self.two or self.mode != "pick" else GOOD.get(t, ("",))[0]
                cv.create_text(x, y - (8 * kt if sub else 0), text=t.upper() if self.mode == "pick" else t, width=96 * k, justify="center", fill=ON_AC if on else TX, font=(FUI, pt((9 if R < 180 * self.dpi else 10) if self.two else 12), "bold"))
                if sub: cv.create_text(x, y + 10 * kt, text=sub, fill=ON_AC if on else MU, font=(FUI, pt(8)))
        if self.mode == "done": text(-30, "✓" if self.ok else "!", 18, TX, True); text(-10, self.note, 9, TX if self.ok else MU, top="n"); return
        s_ = self.seg[n] if n >= 0 else None
        if s_: text(-16, s_[4].upper(), 15, TX, True); text(2, GOOD.get(s_[4], ("", s_[5]))[1], 9, MU, top="n")
        elif not self.first: text(-12, self.title_, 12, TX, True); text(4, self.name, 9, MU, top="n")
        elif hub < 50 * kt: text(-9, self.title_, 14, TX, True); text(13, "More…", 9, TX)      # no room for the name
        else: text(-24, self.title_, 15, TX, True); text(2, mid(self.name.replace(" ", "\u00a0"), min(16, int(2 * hub / (6.6 * kt)))), 8, MU, w=2 * hub); text(24, "More…", 9, TX)
    def progress(self, step, pct=None):
        if not self.winfo_exists() or self.mode != "run": return
        self.note, self.pct = step, pct; self.draw()
    def turn(self):
        if self.winfo_exists() and self.mode == "run":
            if self.pct is None: self.spin = (self.spin + 9) % 360; self.draw()
            self.after(33, self.turn)
        else: self.spins = False
    def run(self, to):
        self.to, self.mode, self.pct, self.note, self.at = to, "run", None, "Starting", -2; self.draw()
        if not self.spins: self.spins = True; self.turn()
    def finish(self, ok, note, acts):
        """acts: [(label, what it does)] become the blocks of the ring."""
        if not self.winfo_exists(): return
        self.mode, self.ok, self.note, self.acts, self.at, self.two = "done", ok, mid(note, 44) if ok else note, acts, -2, False; self.c = .42; self.seg = [(i, len(acts), self.c, .95, t, "") for i, (t, _) in enumerate(acts)]; anim(self, "fan", 200, self.open_)
    def again(self): self.mode, self.seg, self.at, self.c = "pick", self.first, -2, self.first[0][2] if self.first else .42; self.two = len({s[2] for s in self.seg}) > 1; anim(self, "fan", 200, self.open_)
    def close(self): self.shut() if self.shut else self.again()
    def choose(self, n):
        if self.mode == "run": return
        if self.mode == "done":
            if n < 0: return self.shut and n < -1 and self.close()
            f = self.acts[n][1]
            if f in (None, self.again): return self.close() if f is None else self.again()
            if self.shut: self.close()
            return f()
        if n < -1: return self.shut and self.close()
        if n >= 0: self.run(self.seg[n][4]); return self.pick(self.to, self)
        if not self.shut: return self.more()
        m = self.master.master; self.close(); m.winfo_toplevel().focus_force(); m.after(30, self.more)      # DECK gets the focus back first, or Windows closes the menu again at once

class Wheel(tk.Toplevel):
    """The wheel in a window of its own, around the pointer. A click elsewhere or Esc closes it; a running conversion goes on."""
    def __init__(self, parent, x, y, title, groups, pick, more, name=""):
        super().__init__(parent); self.withdraw(); self.overrideredirect(True); self.configure(bg=KEY)
        try: self.attributes("-transparentcolor", KEY)
        except tk.TclError: pass
        self.attributes("-topmost", True); R = round(196 * max(1, self.winfo_fpixels("1i") / 96)); d = self.dial = Dial(self, R, KEY, pick, more, self.close); d.pack(); d.load(title, groups, name)
        x0, y0, w, h = self.winfo_vrootx(), self.winfo_vrooty(), self.winfo_vrootwidth(), self.winfo_vrootheight()
        self.geometry(f"{2 * R}x{2 * R}+{max(x0, min(x0 + w - 2 * R, x - R))}+{max(y0, min(y0 + h - 2 * R, y - R))}"); self.deiconify(); self.lift(); self.focus_force()
        d.bind("<Button-3>", lambda e: self.close()); self.bind("<Escape>", lambda e: self.close()); self.bind("<FocusOut>", lambda e: self.after(60, self.left))
        for key, n in (("<Right>", 1), ("<Down>", 1), ("<Tab>", 1), ("<Left>", -1), ("<Up>", -1)): self.bind(key, lambda e, n=n: (d.mark((d.at + n) % len(d.seg) if d.at >= 0 else 0) if d.seg else None, "break")[1])
        self.bind("<Return>", lambda e: d.choose(d.at))
    def left(self):      # another window or another part of DECK was clicked
        try:
            if self.winfo_exists() and self.focus_displayof() is not self: self.close()
        except (KeyError, tk.TclError): pass
    def close(self):
        if self.winfo_exists(): self.destroy()

def steps(t):
    """"Converting 43%" -> ("Converting", 43)"""
    m = re.fullmatch(r"(.*?) (\d+)%", t); return (m[1], int(m[2])) if m else (t, None)

FROM = "From 4a"      # the folder that Master Control on the other phone uploads into
class FilesTab(ttk.Frame):
    def __init__(self, parent, dnd=False):
        super().__init__(parent)
        self.path, self.items, self.view = "", [], []; self.look, self.pane = V.load()
        self.q, self.status = tk.StringVar(), tk.StringVar(value="")
        bar = Flow(self); bar.pack(fill="x", padx=18, pady=(14, 8))
        bar.add(Btn(bar, text="←", width=3, command=self.up)); bar.add(Btn(bar, text="Upload", command=self.upload, style="Accent.TButton")); bar.add(Btn(bar, text="Download", command=self.download))
        bar.add(More(bar, [("New folder…", self.mkdir), ("Refresh", self.refresh), ("Organize…", self.organize), ("Find duplicates…", self.duplicates), ("Trash (open or leave)", self.toggle_trash)]))
        self.vb = bar.add(Btn(bar, text="View", width=-6, command=self.view_menu)); self.vm = tk.Menu(self, tearoff=0, bg=S2, fg=TX, activebackground=_mix(S2, TX, .14), activeforeground=TX, bd=0, relief="flat", font=(FUI, pt(10)))
        sf = ttk.Frame(bar); ttk.Label(sf, text="Search", style="Muted.TLabel").pack(side="left", padx=(0, 8)); Ent(sf, textvariable=self.q, width=18).pack(side="left"); bar.add(sf, True)
        self.q.trace_add("write", lambda *a: self.fill())
        tabs = ttk.Frame(bar); self.tabs = {}; bar.it.insert(-1, (tabs, False)); tabs.bind("<Configure>", lambda e: bar.after_idle(bar.flow), add="+")
        for p in ("", FROM): self.tabs[p] = b = Btn(tabs, text=p or "All files", command=lambda p=p: self.go(p)); b.pack(side="left", padx=(12, 4) if not p else 0)
        self.lit()
        self.where = ttk.Label(self, text="/", style="Muted.TLabel"); self.where.pack(anchor="w", padx=20)
        Drop(self, "Drop files here to move them to the phone. The PC copy goes to the Recycle Bin." if dnd else NO_DND()).pack(fill="x", padx=18, pady=(6, 6))
        both = ttk.Frame(self); both.pack(fill="both", expand=True, padx=18, pady=6)
        pv = self.pvf = ttk.Frame(both, style="Panel.TFrame"); lp = self.lp = ttk.Frame(both, style="Panel.TFrame"); lp.pack(side="left", fill="both", expand=True); box = ttk.Frame(lp, style="Card.TFrame"); box.pack(fill="both", expand=True, padx=10, pady=10)
        wrap_ = self.tf = ttk.Frame(box, style="Card.TFrame"); gf = self.gf = ttk.Frame(box, style="Card.TFrame"); self.grid_ = g = V.Grid(gf); g.path = self.rel
        gy = ttk.Scrollbar(gf, command=g.yview); gx = self.gx = ttk.Scrollbar(gf, orient="horizontal", command=g.xview); g.configure(yscrollcommand=bar_(gy), xscrollcommand=bar_(gx)); gx.pack(side="bottom", fill="x"); gy.pack(side="right", fill="y"); g.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(wrap_, columns=("cat", "size", "mod", "tags"), style="Flat.Treeview" if MIN else "Treeview", selectmode="extended")
        for c, t, w in (("#0", "Name", 250), ("cat", "Category", 95), ("size", "Size", 80), ("mod", "Modified", 135), ("tags", "Tags", 100)):
            self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w")
        self.pv = Preview(pv, 270)
        self.pv.pack(fill="y", expand=True, padx=8, pady=8)
        sb = ttk.Scrollbar(wrap_, command=self.tree.yview); self.tree.configure(yscrollcommand=bar_(sb))
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.peek); g.bind("<<Select>>", self.peek); self._pk = None
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel").pack(side="bottom", anchor="w", padx=20, pady=(0, 4), before=both)
        for w in (self.tree, g):
            w.bind("<Double-1>", self.on_double); w.bind("<Button-3>", self.on_right)
            for k in ("<BackSpace>", "<Alt-Left>"): w.bind(k, lambda e: (self.up() if self.path else None, "break")[1])
            w.bind("<Return>", lambda e: self.up() if self.lst.selection()[:1] == ("up",) else [self.open_item(it) for it in self.selected()[:1]])
            if dnd:
                from tkinterdnd2 import DND_FILES
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<DropPosition>>", self.hover); w.dnd_bind("<<DropLeave>>", lambda e: (self.lst.selection_set(()), "copy")[1]); w.dnd_bind("<<Drop>>", self.dropped)
        self.none = ttk.Label(box, style="CardMuted.TLabel", justify="center", wraplength=300); self.arrange(); self.after(300, self.refresh)

    lst = property(lambda self: self.tree if self.look == "details" else self.grid_)      # the list in use: the table, or one of the other views
    def row(self, e): return self.tree.identify_row(e.y_root - self.tree.winfo_rooty()) if self.look == "details" else self.grid_.row_at(e)

    def arrange(self):
        """Shows the chosen view and the pane beside it."""
        on, off = (self.tf, self.gf) if self.look == "details" else (self.gf, self.tf); off.pack_forget(); on.pack(fill="both", expand=True)
        if self.look == "list": self.gx.pack(side="bottom", fill="x", before=self.grid_)
        else: self.gx.pack_forget()
        if self.pane == "none": self.pvf.pack_forget()
        else: self.pvf.pack(side="right", fill="y", padx=(12, 0), before=self.lp); self.pv.facts = self.pane == "details"
    def set_view(self, view=None, pane=None):
        if view and view != self.look:
            s = self.lst.selection(); self.look = view; self.arrange(); self.fill(); self.lst.selection_set(s); self.lst.focus_set(); s and (self.tree.see(s[0]) if view == "details" else self.grid_.reveal(s[0]))
        if pane: self.pane = "none" if pane == self.pane else pane; self.arrange(); self.peek()
        V.save(self.look, self.pane)
    def view_menu(self):
        m = self.vm; m.delete(0, "end"); d = AC if MONO else TX
        for k, (t, _) in V.VIEWS.items(): m.add_command(label="  " + t + "    ", image=V.menu_icon(k, k == self.look, TX, d), compound="left", command=lambda k=k: self.set_view(k))
        m.add_separator()
        for k, t in V.PANES.items(): m.add_command(label="  " + t + "    ", image=V.menu_icon("p-" + k, k == self.pane, TX, d), compound="left", command=lambda k=k: self.set_view(pane=k))
        m.tk_popup(self.vb.winfo_rootx(), self.vb.winfo_rooty() + self.vb.winfo_height() + 4)

    trash = lambda self: self.path == ".Trash"
    rel = lambda self, it: (self.path + "/" if self.path else "") + it["name"]
    selected = lambda self: [self.view[int(i)] for i in self.lst.selection() if i != "up"]

    def run(self, fn, done=None, busy="Working…"):
        self.status.set(busy)
        def work():
            try: r = fn()
            except Exception as e: r = e
            self.after(0, lambda: self.finish(r, done))
        threading.Thread(target=work, daemon=True).start()

    def finish(self, r, done):
        if isinstance(r, Exception):
            self.status.set(""); return messagebox.showerror("DECK", str(r))
        if done: done(r)

    def refresh(self, note=""):
        def work():
            try: on = "\tdevice" in F.adb("devices", timeout=10)
            except subprocess.TimeoutExpired: return "stuck"
            except FileNotFoundError: on = False      # adb is not set up yet
            if not on:
                return None
            return F.listing(self.path)
        def done(d):
            if d == "stuck": return self.status.set("The phone isn't answering. Unplug it, plug it in again, then refresh.")
            if d is None: return self.status.set("No phone found. Plug it in, unlock it and allow USB debugging, then refresh.")
            self.items, self.path = d["items"], d["path"]
            self.where.config(text="/ " + self.path.replace("/", " / ") + f"      ·  {d['free']} free")
            self.fill(); self.status.set(f"{len(self.items)} items{note}")
        self.run(work, done, "Loading…")

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        q = self.q.get().lower().strip()
        rows = sorted(self.items, key=lambda i: (not i["dir"], i["name"].lower())); top = self.path == FROM
        if top: rows.sort(key=lambda i: i["mtime"], reverse=True)      # what was sent last comes first
        if top and self.items == []: self.none.configure(text="Nothing here yet.\nFiles you upload with Master Control on your Nothing Phone (4a) show up here."); self.none.place(relx=.5, rely=.42, anchor="center")
        else: self.none.place_forget()
        self.view = [i for i in rows if q in i["name"].lower()]
        back = "Back to " + (self.path.rsplit("/", 1)[0].replace("/", " / ") if "/" in self.path else "the top"); shown = lambda i: re.sub(r"^\d+_", "", i["name"]) if self.trash() else i["name"]
        if self.look != "details":
            here = (self.path, q)
            if here != getattr(self, "_at", None): self._at = here; self.grid_.top()
            return self.grid_.show([("up", back, None)] * bool(self.path and not top) + [(str(n), shown(i), i) for n, i in enumerate(self.view)], self.look, "Nothing matches your search" if q and self.items else "")
        if self.path and not top: self.tree.insert("", "end", iid="up", image=icon("up", 18, MU) or "", text="  " + back, values=("", "", "", ""))
        for n, i in enumerate(self.view):
            name = shown(i)
            self.tree.insert("", "end", iid=str(n), image=icon("folder" if i["dir"] else "file", 18, AC if i["dir"] else MU) or "", text="  " + name,
                             values=(i["cat"], "" if i["dir"] else fmt(i["size"]), i["mtime"][:16], " ".join("#" + t for t in i["tags"])))

    def go(self, p): self.path = p; self.lit(); self.refresh()
    def sent(self): return (self.path + "/").startswith(FROM + "/")      # in the folder with the files that came from the other phone
    def lit(self):
        on = FROM if self.sent() else ""
        for p, b in self.tabs.items(): b.configure(style="Accent.TButton" if p == on else "Ghost.TButton" if MONO else "TButton")
    def up(self): self.go("/".join(self.path.split("/")[:-1]))
    def toggle_trash(self): self.go("" if self.trash() else ".Trash")

    def ops(self, items, make, busy="Working…"):
        def work():
            for it in items: F.op(make(it))
        self.run(work, lambda r: self.refresh(), busy)

    def mkdir(self):
        n = simpledialog.askstring("New folder", "Folder name:", parent=self)
        if n: self.run(lambda: F.op({"op": "mkdir", "path": self.path, "name": n}), lambda r: self.refresh())

    def upload(self):
        files = filedialog.askopenfilenames(parent=self)
        if files: self.upload_paths(files)

    def peek(self, e=None):
        if self._pk: self.after_cancel(self._pk)
        def go():
            s = self.selected()
            self.pv.show(self.rel(s[0]), s[0]) if len(s) == 1 else self.pv.show(None)
        self._pk = self.after(180, go)

    def duplicates(self):
        DupDialog(self)

    def row_dir(self, e):
        """The folder row under the mouse while dragging, or None."""
        row = self.row(e)
        if row == "up": return {"name": "..", "dir": True, "up": True}
        it = self.view[int(row)] if row else None
        return it if it and it["dir"] and not self.trash() else None

    def hover(self, e):   # light up the folder the files would go into
        it = self.row_dir(e); row = self.row(e)
        self.lst.selection_set((row,) if it else ())
        return "copy"

    def dropped(self, e):
        it = self.row_dir(e); self.lst.selection_set(())
        self.upload_paths(self.tk.splitlist(e.data), ("/".join(self.path.split("/")[:-1]) if it.get("up") else self.rel(it)) if it else None, move=True)
        return "copy"

    def upload_paths(self, files, rel=None, move=False):      # move: dropped files leave the PC (Recycle Bin) once the phone is checked to have them
        dest = F.full(self.path if rel is None else rel)[0] + "/"
        def work():
            if dest.endswith("/" + FROM + "/"): F.sh("mkdir -p " + F.q(dest))
            return [F.push(f, dest, move) for f in files]
        def done(r):
            bad = [m for m, _ in r if m]; ask = [x for _, x in r if x]
            self.refresh("   ·   moved to the phone, the originals are in the Recycle Bin" if move and not bad and not ask else "")
            if bad: messagebox.showwarning("DECK", "Not everything was moved:\n\n" + "\n".join(bad), parent=self)
            if ask and messagebox.askyesno("DECK", "These are on the phone now, but could not go to the Recycle Bin:\n\n" + "\n".join(f"{os.path.basename(os.path.normpath(s))}  ({w})" for s, w in ask) + "\n\nDelete them from the PC for good?", icon="warning", parent=self):
                self.erase_for_good([s for s, _ in ask])
        self.run(work, done, "Moving…" if move else "Uploading…")

    def erase_for_good(self, paths):
        def work():
            try: F.erase(paths)
            except PermissionError as e: return str(e)
        def after(err):
            if not err: return self.status.set("Deleted from the PC")
            if messagebox.askyesno("DECK", f"Windows will not let this account delete it:\n\n{err}\n\nTry again with administrator permission? (Windows will ask you to confirm.)", icon="warning", parent=self):
                self.run(lambda: (F.fix_access(paths), F.erase(paths))[1], lambda _: self.status.set("Deleted from the PC"), "Fixing permissions…")
            else: self.status.set("Left on the PC (it is on the phone)")
        self.run(work, after, "Deleting…")

    def download(self):
        sel = self.selected()
        if not sel: return messagebox.showinfo("Download", "Select files or folders first.", parent=self)
        dest = filedialog.askdirectory(parent=self, title="Save to folder")
        if not dest: return
        def work():
            for it in sel: F.adb("pull", F.full(self.rel(it))[0], dest, timeout=3600)
        self.run(work, lambda r: self.status.set(f"Saved {len(sel)} item(s) to {dest}"), "Downloading…")

    def open_item(self, it):
        if it["dir"]: return self.go(self.rel(it))
        def work():
            d = tempfile.mkdtemp(); F.adb("pull", F.full(self.rel(it))[0], d, timeout=600)
            return os.path.join(d, it["name"])
        self.run(work, lambda p: (self.status.set(""), os.startfile(p)), "Opening…")

    def rename(self):
        s = self.selected()
        if len(s) == 1:
            n = simpledialog.askstring("Rename", "New name:", initialvalue=s[0]["name"], parent=self)
            if n: self.ops(s, lambda it: {"op": "rename", "path": self.rel(it), "name": n})

    def move(self):
        s = self.selected()
        d = s and simpledialog.askstring("Move", "Move to folder (e.g. Work/2026, blank = top):", parent=self)
        if d is not None and s: self.ops(s, lambda it: {"op": "move", "path": self.rel(it), "to": d})

    def tag(self):
        s = self.selected()
        t = s and simpledialog.askstring("Tag", "Tag to add/remove (e.g. work):", parent=self)
        if t: self.ops(s, lambda it: {"op": "tag", "path": self.rel(it), "tag": t.strip().lower()})

    def delete(self):
        s = self.selected()
        if s and messagebox.askyesno("Delete", ("Delete forever?" if self.trash() else "Move to trash?"), parent=self):
            self.ops(s, lambda it: {"op": "purge" if self.trash() else "delete", "path": self.rel(it)})

    def restore(self):
        self.ops(self.selected(), lambda it: {"op": "restore", "path": self.rel(it)})

    def convert(self, s, to, w=None):
        """Converts the files one after the other. A file that fails does not stop the rest."""
        paths_ = [self.rel(it) for it in s]; here = self.path
        def work():
            C, made, bad = converter(), [], []
            for n, p in enumerate(paths_):
                name = p.rsplit("/", 1)[-1]; head = f"{name} → {to.upper()}" + (f"  ({n + 1} of {len(paths_)})" if len(paths_) > 1 else "") + "  ·  "
                def tell(t, head=head, n=n):
                    self.after(0, self.status.set, head + t)
                    if w: a, q = steps(t); self.after(0, w.progress, a + (f" ({n + 1} of {len(paths_)})" if len(paths_) > 1 else ""), q)
                try: made.append(C.convert(C.Job(p, to, tell)))
                except Exception as e: bad.append(f"{name}: {e}")
            return made, bad
        def done(r):
            made, bad = r; note = f"   ·   saved {made[0] if len(made) == 1 else str(len(made)) + ' files'}" if made else ""
            self.refresh(note) if self.path == here else self.status.set(note.strip(" ·"))
            if w and w.winfo_exists() and (made or bad):
                one = {"name": made[-1], "dir": "." not in made[-1]} if made else None
                if one and self.path == here: w.finish(True, f"Saved {made[0]}" if len(made) == 1 else f"{len(made)} files saved" + (f", {len(bad)} failed" if bad else ""), ([("Open", lambda: self.open_item(one))] if len(made) == 1 else []) + [("Another type", w.again), ("Close", None)]); bad = [] if not made else bad
                elif bad: w.finish(False, bad[0].split(": ", 1)[-1][:110], [("Another type", w.again), ("Close", None)]); bad = bad[1:]
                else: w.close()
            if bad: messagebox.showwarning("DECK", "Could not convert:\n\n" + "\n".join(bad), parent=self)
        self.run(work, done, "Converting…")

    def wheel(self, s, x, y):
        """Opens the conversion wheel for the selected files. False when they cannot become anything."""
        if self.trash() or any(i["dir"] for i in s): return False
        try: C = converter(); g = C.common([i["name"] for i in s])
        except Exception as e: self.status.set(f"The converter could not start: {e}"); return False
        if not g: return False
        ext = {C.split(i["name"])[1].upper() for i in s}
        Wheel(self, x, y, ext.pop() if len(ext) == 1 else f"{len(s)} files", g, lambda t, w: self.convert(s, t, w), lambda: self.menu(s, x, y), s[0]["name"] if len(s) == 1 else ""); return True

    def organize(self):
        if self.trash(): return messagebox.showinfo("DECK", "Leave the Trash first.", parent=self)
        OrganizeDialog(self)

    def on_double(self, e):
        iid = self.row(e)
        if iid == "up": return self.up()
        if iid: self.open_item(self.view[int(iid)])

    def on_right(self, e):
        iid = self.row(e)
        if iid == "up": return
        if iid and iid not in self.lst.selection(): self.lst.selection_set(iid)
        s = self.selected()
        if s and not self.wheel(s, e.x_root, e.y_root): self.menu(s, e.x_root, e.y_root)

    def menu(self, s, x, y):
        m = tk.Menu(self, tearoff=0, bg=S1, fg=TX, activebackground=AC)
        if len(s) == 1: m.add_command(label="Open", command=lambda: self.open_item(s[0]))
        m.add_command(label="Download…", command=self.download)
        if self.trash():
            m.add_command(label="Restore", command=self.restore); m.add_command(label="Delete forever", command=self.delete)
        else:
            if len(s) == 1: m.add_command(label="Rename…", command=self.rename)
            m.add_command(label="Move…", command=self.move); m.add_command(label="Tag…", command=self.tag)
            m.add_separator()
            m.add_command(label="Move to trash", command=self.delete)
        m.tk_popup(x, y)

# ------------------------------------------------------------------ convert: files on this PC
PAST = pathlib.Path(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")) / "PhoneDeck" / "convert-history.json"      # not in DECK's own folder: names of private files must not go to GitHub or into a backup

class ConvertTab(ttk.Frame):
    """Drop files, pick a type. The new file is saved next to the original (or in a folder you choose) and the original stays as it is. The list is a history: it is still there the next time."""
    KEEP = 300
    def __init__(self, parent, dnd=False):
        super().__init__(parent); self.files, self.queue, self.job, self.folder, self.n = {}, [], None, None, 0; self.wh = self.dial = None      # wh: the wheel at work and what it waits for; dial: the wheel in the card on the right
        self.status = tk.StringVar(value="The original files are always kept.")
        d = Drop(self, "Drop files here to convert them, or click to choose" if dnd else "Click to choose files to convert"); d.pack(fill="x", padx=18, pady=(14, 10)); d.config(cursor="hand2"); d.bind("<Button-1>", lambda e: self.pick())
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel").pack(side="bottom", anchor="w", padx=20, pady=(0, 6))
        bar = Flow(self); bar.pack(side="bottom", fill="x", padx=18, pady=(8, 10))
        self.stop_ = Btn(bar, text="Stop", command=self.stop, state="disabled"); bar.add(self.stop_); bar.add(Btn(bar, text="Show in folder", command=self.show)); bar.add(Btn(bar, text="Clear history", command=self.wipe))
        self.where = tk.StringVar(value="Save next to the original"); w = Btn(bar, textvariable=self.where, command=self.dest); bar.add(w, True)
        co, self.ci = card(self, pad=14); co.pack(side="bottom", fill="x", padx=18, pady=(10, 0))
        lo, li = card(self, pad=10); lo.pack(fill="both", expand=True, padx=18)
        self.tree = ttk.Treeview(li, columns=("size", "state", "when"), style="Flat.Treeview" if MIN else "Treeview", selectmode="extended", height=5)
        for c, t, w, st in (("#0", "File", 280, True), ("size", "Size", 90, False), ("state", "Result", 250, True), ("when", "Date", 120, False)): self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w", stretch=st)
        sb = ttk.Scrollbar(li, command=self.tree.yview); self.tree.configure(yscrollcommand=bar_(sb)); sb.pack(side="right", fill="y"); self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.types()); self.tree.bind("<Double-1>", self.open_); self.tree.bind("<Button-3>", self.right); self.tree.bind("<Delete>", lambda e: self.clear(self.tree.selection()))
        self.load(); self.types()

    def pick(self):
        f = filedialog.askopenfilenames(parent=self, title="Choose files to convert")
        if f: self.add(f)

    def add(self, paths_):
        skip, new = [], []; have = {f["path"]: i for i, f in self.files.items()}
        for p in map(os.path.abspath, paths_):
            if p in have: new.append(have[p]); self.touch(have[p]); continue
            if not os.path.isfile(p): skip.append(os.path.basename(p)); continue
            self.n += 1; i = str(self.n); self.files[i] = {"path": p, "new": "", "made": [], "size": os.path.getsize(p), "state": "", "when": time.time()}; new.append(i); self.row(i, 0)
        if new: self.tree.selection_set(new); self.tree.see(new[-1]); self.save()
        self.status.set("Folders cannot be converted: " + ", ".join(skip) if skip else "The original files are always kept."); self.types()

    def row(self, i, at="end"):
        f = self.files[i]; t = time.localtime(f["when"]); day = "Today" if t[:3] == time.localtime()[:3] else time.strftime("%d %b" if t[0] == time.localtime()[0] else "%d %b %Y", t)
        self.tree.insert("", at, iid=i, text=os.path.basename(f["path"]), values=(fmt(f["size"]), f["state"], f"{day} {time.strftime('%H:%M', t)}"))

    def touch(self, i):      # used again: to the top, with the time of now
        sel = i in self.tree.selection(); self.files[i]["when"] = time.time(); self.tree.delete(i); self.row(i, 0); sel and self.tree.selection_add(i)

    def load(self):
        try: past = json.loads(PAST.read_text(encoding="utf-8"))
        except (OSError, ValueError): past = []
        for f in past if isinstance(past, list) else []:
            try: self.n += 1; i = str(self.n); self.files[i] = {"path": str(f["path"]), "new": str(f["new"]), "made": list(map(str, f["made"])), "size": int(f["size"]), "state": str(f["state"]), "when": float(f["when"])}; self.row(i)
            except (KeyError, TypeError, ValueError, OSError, OverflowError): self.files.pop(i, None)
        top = self.tree.get_children()
        if top: self.tree.selection_set(top[0])

    def save(self):
        try: PAST.parent.mkdir(parents=True, exist_ok=True); tmp = PAST.with_suffix(".tmp"); tmp.write_text(json.dumps([self.files[i] for i in self.tree.get_children()[:self.KEEP]], ensure_ascii=False), encoding="utf-8"); os.replace(tmp, PAST)
        except OSError as e: self.status.set(f"The history could not be saved: {e}")

    def wipe(self):
        if self.files and messagebox.askyesno("DECK", "Clear the whole history? Your files stay where they are.", parent=self): self.clear()

    def run_(self, p):
        """Opens a file from the history, which may be gone by now."""
        if os.path.exists(p): os.startfile(p)
        else: self.status.set(f"{os.path.basename(p)} is not there any more. It was moved, renamed or deleted.")

    def picked(self): return [i for i in self.tree.selection() if i in self.files]

    def types(self):
        """The buttons under the list: every type all the selected files can become."""
        self.aim(); ids = self.picked(); names = tuple(sorted({os.path.basename(self.files[i]["path"]).rsplit(".", 1)[-1].lower() for i in ids}))
        if getattr(self, "_shown", None) == (names, len(ids)): return
        self._shown = names, len(ids)
        for w in self.ci.winfo_children(): w.destroy()
        try: g = converter().common([os.path.basename(self.files[i]["path"]) for i in ids])
        except Exception as e: g = []; self.status.set(f"The converter could not start: {e}")
        head = "Convert to" if not ids else f"Convert {os.path.basename(self.files[ids[0]]['path'])} to" if len(ids) == 1 else f"Convert {len(ids)} files to"
        ttk.Label(self.ci, text=head, style="H.TLabel").pack(anchor="w", pady=(0, 4))
        if not g: ttk.Label(self.ci, style="CardMuted.TLabel", text="Add a file, or pick one from the list, and the types it can become show up here." if not ids else "This type of file cannot be converted." if len(ids) == 1 else "These files have no type in common. Select fewer in the list.").pack(anchor="w")
        for name, ts in g:
            r = ttk.Frame(self.ci, style="Card.TFrame"); r.pack(fill="x", pady=3); ttk.Label(r, text=name, style="CardMuted.TLabel", width=11).pack(side="left", anchor="n", pady=6)
            f = Flow(r, 6, style="Card.TFrame"); f.pack(side="left", fill="x", expand=True)
            for t in ts: f.add(Btn(f, text=t.upper(), width=7, command=lambda t=t: self.begin(self.picked(), t)))

    def start(self, ids, to):
        gone = [i for i in ids if not os.path.isfile(self.files[i]["path"])]; ids = [i for i in ids if i not in gone]
        for i in gone: self.put(i, "⚠ The original was moved, renamed or deleted", True); self.tell_wheel(i, to, bad="The original was moved, renamed or deleted")
        for i in ids:
            if any(q[0] == i and q[1] == to for q in self.queue): continue
            self.queue.append((i, to, self.folder)); self.tree.set(i, "state", f"{to.upper()}: waiting")
        if not self.job: self.next()

    def dock(self, card):
        """The wheel for the card on the right (New look). It always shows the files that are selected."""
        if not self.dial: self.dial = Dial(card, 160, S1, lambda t, w: self.begin(self.picked(), t), lambda: self.menu(self.picked(), *self.winfo_pointerxy()) if self.picked() else self.pick()); self.shown_ = None; self.aim()
        return self.dial

    def docked(self): return bool(self.dial and self.dial.winfo_exists() and self.dial.winfo_viewable())

    def aim(self):
        ids = sorted(self.picked())
        if not self.dial or self.dial.mode == "run" and self.wh or ids == self.shown_: return
        self.shown_ = ids
        if not ids: return self.dial.load("Pick a file" if self.files else "Add a file", [], "in the list" if self.files else "Drop it here or click")
        t, g, n = self.can(ids); self.dial.load(t, g, n if g else "Can't be converted" if len(ids) == 1 else "No type in common")

    def can(self, ids):
        """What the wheel shows for these files: its title, the types and the name."""
        names = [os.path.basename(self.files[k]["path"]) for k in ids]
        try: C = converter(); g = C.common(names); ext = {C.split(n)[1].upper() for n in names}
        except Exception: g, ext = [], ()
        return next(iter(ext)) or "File" if len(ext) == 1 else f"{len(ids)} files", g, names[0] if len(names) == 1 else ""

    def begin(self, ids, to):
        """From a button or from the wheel in the card: that wheel shows how it goes."""
        self.by_wheel(ids, to, self.dial) if self.docked() else self.start(ids, to)

    def by_wheel(self, ids, to, w):
        """The wheel shows how far it is, and what to do with the result."""
        new = {(i, to) for i in ids if i in self.files}; h = self.wh
        if not new: return
        if h and h["w"] is w and w.mode == "run": h["n"] += len(new - h["left"]); h["left"] |= new      # one more while it is still busy
        else: self.wh = {"w": w, "left": new, "n": len(new), "made": [], "bad": []}; w.run(to)
        self.start(ids, to)

    def tell_wheel(self, i, to, step="", r="", bad=""):
        h = self.wh
        if not h or (i, to) not in h["left"]: return
        w, many = h["w"], h["n"] > 1
        if step: a, q = steps(step); w.to = to; return w.progress(a + (f" ({h['n'] - len(h['left']) + 1} of {h['n']})" if many else ""), q)
        h["left"].discard((i, to)); (h["made"] if r else h["bad"]).append(r or bad)
        if h["left"]: return
        self.wh = None; made, bad_ = h["made"], h["bad"]; back = [("Another type", self.back if w is self.dial else w.again)]
        if made: f = made[-1]; w.finish(True, f"Saved {os.path.basename(f)}" if len(made) == 1 else f"{len(made)} files saved" + (f", {len(bad_)} failed" if bad_ else ""), [("Open", lambda: self.run_(f)), ("Show in folder", lambda: self.reveal(f)), *back])
        else: w.finish(False, bad_[0][:110], back + [("Close", None)] * (w is not self.dial))

    def back(self): self.shown_ = None; self.aim()      # the wheel again, for what is selected now

    def next(self):
        self.stop_.config(state="normal" if self.queue else "disabled")
        if not self.queue: self.job = None; return
        i, to, folder = self.queue.pop(0)
        if i not in self.files: return self.next()
        path = self.files[i]["path"]; tag = to.upper(); say = lambda t: (self.after(0, self.put, i, f"{tag}: {t}"), self.after(0, self.tell_wheel, i, to, t))
        try: C = converter(); job = self.job = C.Job(path, to, say)
        except Exception as e: self.job = None; rest = [(i, to), *(q[:2] for q in self.queue)]; self.queue.clear(); self.put(i, f"⚠ {e}"); bad = str(e); return [self.tell_wheel(*q, bad=bad) for q in rest]
        def work():
            try: r, bad = C.local(job, path, folder), ""
            except Exception as e: r, bad = "", "stopped" if job.stop else str(e) or type(e).__name__
            self.after(0, over, r, bad)
        def over(r, bad):
            if i in self.files and r: f = self.files[i]; f["new"] = r; f["made"] = [x for x in f["made"] if x != r] + [r]; self.touch(i)
            self.put(i, f"✓ Saved {os.path.basename(r)}" if r else f"{tag}: stopped" if bad == "stopped" else f"⚠ {tag}: {bad}", True); self.status.set(f"Saved {r}. The original is kept." if r else bad if bad != "stopped" else "Stopped. The original is kept."); self.tell_wheel(i, to, r=r, bad=bad); self.next()
        threading.Thread(target=work, daemon=True).start(); self.stop_.config(state="normal")

    def put(self, i, t, end=False):      # end: how it ended, so it goes in the history
        if self.tree.exists(i): self.tree.set(i, "state", t)
        if end and i in self.files: self.files[i]["state"] = t; self.save()

    def stop(self):
        gone = self.queue[:]; self.queue.clear()
        for i, to, _ in gone: self.put(i, f"{to.upper()}: stopped"); self.tell_wheel(i, to, bad="Stopped")
        self.job and self.job.cancel()

    def clear(self, ids=None):
        for i in list(self.files) if ids is None else ids: self.files.pop(i, None); self.tree.delete(i)
        self.save(); self.types()

    def dest(self):
        if self.folder: self.folder = None
        else: self.folder = filedialog.askdirectory(parent=self, title="Save converted files in") or None
        self.where.set(f"Save in {os.path.basename(self.folder) or self.folder}  ✕" if self.folder else "Save next to the original")

    def show(self):
        i = next((i for i in self.picked() if self.files[i]["new"]), None); p = self.files[i]["new"] if i else None
        if not p and self.picked(): p = self.files[self.picked()[0]]["path"]      # nothing converted yet: the original
        if not p: return self.status.set("Pick a file in the list first.")
        if not os.path.exists(p): return self.run_(p)
        self.reveal(p)

    def reveal(self, p): subprocess.Popen(f'explorer /select,"{os.path.normpath(p)}"')

    def open_(self, e):
        f = self.files.get(self.tree.identify_row(e.y))
        if f: self.run_(f["new"] or f["path"])

    def right(self, e):
        i = self.tree.identify_row(e.y)
        if not i: return
        if i not in self.tree.selection(): self.tree.selection_set(i)
        ids = self.picked(); more = lambda: self.menu(ids, e.x_root, e.y_root)
        if self.docked(): return more()      # the wheel is already there, in the card on the right
        t, g, n = self.can(ids); Wheel(self, e.x_root, e.y_root, t, g, lambda to, w: self.by_wheel(ids, to, w), more, n) if g else more()

    def menu(self, ids, x, y):
        """The middle of the wheel: what else can be done with these files."""
        ids = [i for i in ids if i in self.files]
        if not ids: return
        m = tk.Menu(self, tearoff=0, bg=S1, fg=TX, activebackground=AC, activeforeground=ON_AC); f = self.files[ids[0]]
        if len(ids) == 1:
            for p in f["made"][:-7:-1]: m.add_command(label=f"Open {os.path.basename(p)}", command=lambda p=p: self.run_(p))
            m.add_command(label="Open the original", command=lambda: self.run_(f["path"]))
        m.add_command(label="Show in folder", command=self.show)
        m.add_command(label="Save next to the original" if self.folder else "Save in another folder…", command=self.dest); m.add_separator()
        m.add_command(label="Remove from the history", command=lambda: self.clear([i for i in ids if i in self.files])); m.tk_popup(x, y)

# ------------------------------------------------------------------ features: drag a file in, the phone updates
class FeaturesTab(ttk.Frame):
    def __init__(self, parent, dnd=False):
        super().__init__(parent)
        import features_api, sync_api
        self.fa, self.sa = features_api, sync_api
        self.restart_wanted = False
        top = ttk.Frame(self); top.pack(fill="x", padx=18, pady=(14, 0))
        try:
            import ctypes; admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception: admin = False
        Drop(top, "This DECK window runs as administrator, and Windows then blocks drag & drop.\nClose it and open DECK from the PhoneDeck tray icon (that starts it with normal rights), or use “Add file…” below." if admin else
             "Drop feature files anywhere in this window" if dnd else NO_DND()).pack(fill="x")
        wrap(ttk.Label(top, style="Muted.TLabel", font=(FUI, pt(9)), justify="left",
                  text="Takes .py, .html, .zip and .apk files.  "
                       "Only add files you trust.")).pack(fill="x", pady=(8, 0))
        bar = Flow(self); bar.pack(fill="x", padx=18, pady=12)
        for t, c in (("Add file…", self.pick), ("Turn on / off", self.toggle)): bar.add(Btn(bar, text=t, command=c, style="Accent.TButton" if t == "Add file…" else "TButton"))
        bar.add(More(bar, [("Remove the selected one", self.remove), ("Refresh", self.refresh)]))
        # bottom up, so the list in the middle takes whatever height is left
        lo, li = card(self, pad=10); self.logc = lo; tk.Frame(self, bg=BG, height=16).pack(side="bottom")
        self.log = tk.Text(li, height=3, bg=S1, fg=TX, relief="flat", wrap="word", insertbackground=TX, highlightthickness=0, padx=6, pady=2, font=(FUI, pt(9))); self.log.pack(fill="x")
        fk = Fold(self, "Keys and passwords"); self.keys = fk; fk.pack(side="bottom", fill="x", padx=22, pady=(12, 0)); ko, ki = card(fk.body, pad=14); ko.pack(fill="x"); ki.columnconfigure(1, weight=1)
        import pclock; self.pcl = pclock
        self.vkey = tk.StringVar(value=self.vm_cfg().get("key", "")); self.vmsg = tk.StringVar(value="Saved ✓" if self.vkey.get() else "Not set")
        self.lpw = tk.StringVar(); self.lmsg = tk.StringVar(value="Set ✓" if pclock.has_password() else "Not set (the phone unlocks it)")
        for n, (name, var, b1, fn, clear, msg) in enumerate((("Voicemod client key", self.vkey, "Save", self.vm_save, lambda: (self.vkey.set(""), self.vm_save()), self.vmsg),
                                                             ("PC lock password", self.lpw, "Set", self.lock_pw, lambda: (self.lpw.set(""), self.lock_pw()), self.lmsg))):
            p = dict(row=n, pady=(8 * n, 0)); ttk.Label(ki, text=name, style="Card.TLabel").grid(column=0, sticky="w", **p)
            Ent(ki, textvariable=var, show="•", width=16).grid(column=1, sticky="ew", padx=12, **p)
            Btn(ki, text=b1, command=fn, width=6).grid(column=2, **p); Btn(ki, text="Clear", command=clear, width=6).grid(column=3, padx=8, **p); ttk.Label(ki, textvariable=msg, style="CardMuted.TLabel", width=26).grid(column=4, sticky="w", **p)
        fo, fi = card(self, pad=10); fo.pack(fill="both", expand=True, padx=18)
        self.tree = ttk.Treeview(fi, columns=("type", "state"), style="Flat.Treeview" if MIN else "Treeview", height=4, selectmode="browse")
        for c, t, w in (("#0", "Feature", 300), ("type", "Type", 130), ("state", "State", 90)):
            self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(fi, command=self.tree.yview); self.tree.configure(yscrollcommand=bar_(sb)); sb.pack(side="right", fill="y"); self.tree.pack(side="left", fill="both", expand=True)
        self.refresh()

    def lock_pw(self):
        pw = self.lpw.get(); self.pcl.set_password(pw); self.lpw.set(""); self.lmsg.set("Set ✓ (used by the lock screen)" if pw else "Cleared: only the phone unlocks it")

    def vm_cfg(self):
        try: return json.loads((DATA / "voicemod.json").read_text(encoding="utf-8"))
        except Exception: return {}

    def vm_save(self):
        c = self.vm_cfg(); k = self.vkey.get().strip()
        if k: c["key"] = k
        else: c.pop("key", None)
        try: (DATA / "voicemod.json").write_text(json.dumps(c), encoding="utf-8"); self.vmsg.set("Saved ✓" if k else "Cleared")
        except OSError as e: self.vmsg.set(f"Could not save: {e}")

    def refresh(self):
        self.rows = self.fa.listing()["features"]; self.tree.delete(*self.tree.get_children())
        for i, f in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), text=f['label'],
                             values=("built-in" if f["builtin"] else f.get("kind", ""), "On" if f["on"] else "Off"))

    def say(self, t):
        if not self.logc.winfo_ismapped(): self.logc.pack(side="bottom", fill="x", padx=18, pady=(12, 0), before=self.keys)     # the message box shows once there is something to say
        self.log.insert("end", t + "\n"); self.log.see("end")
    def pick(self):
        files = filedialog.askopenfilenames(parent=self)
        if files: self.install(files)

    def install(self, files):
        self.say(f"Installing {len(files)} file(s)…")
        def work():
            for f in files:
                m = self.fa.install(f); self.restart_wanted = self.restart_wanted or "Restart PhoneDeck" in m; self.after(0, lambda m=m: self.say("•  " + m))
            self.after(0, self.refresh); self.after(0, lambda: self.offer_restart(files))
        threading.Thread(target=work, daemon=True).start()

    def offer_restart(self, files):
        if not self.restart_wanted: return
        self.restart_wanted = False
        self.say("•  Updated. Restarting PhoneDeck and reopening DECK…"); self.update_idletasks()
        self.after(900, lambda: restart_all(self.winfo_toplevel()))   # automatic: no question, no rebuild

    def sel(self):
        s = self.tree.selection(); return self.rows[int(s[0])] if s else None

    def toggle(self):
        f = self.sel()
        if f: self.sa.update({"features": {f["id"]: not f["on"]}}); self.refresh()

    def remove(self):
        f = self.sel()
        if not f: return
        if f["builtin"]: return self.say("Built-in features can only be turned off, not removed.")
        if messagebox.askyesno("Remove", f"Remove “{f['label']}” and its deck button?", parent=self):
            self.say(self.fa.remove(f["id"])); self.refresh()


class LogosTab(ttk.Frame):
    """Logos: auto app logos, the built-in icon pack, and repair (a button picture is always restored from logos.json)."""
    def __init__(self, parent):
        super().__init__(parent)
        import logos_api; self.L = logos_api; self.th = []
        o, box = card(self, "Automatic logos", "Takes each app's own icon (or a website's icon) and fits it to the button. Every picture is also kept inside logos.json, so it comes back by itself if the icons folder is lost.")
        o.pack(fill="x", padx=18, pady=(16, 12))
        bf = Flow(box, style="Card.TFrame"); bf.pack(fill="x")
        bf.add(Btn(bf, text="Add logos to buttons without one", style="Accent.TButton", command=lambda: self.auto(True)))
        bf.add(Btn(bf, text="Redo all", command=lambda: self.auto(False))); bf.add(Btn(bf, text="Repair logos", command=self.repair))
        self.msg = tk.StringVar(); wrap(ttk.Label(box, textvariable=self.msg, style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(8, 0))
        o, box = card(self, "Icon pack"); o.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        pf = ttk.Frame(box, style="Card.TFrame"); pf.pack(fill="x", pady=(4, 10))
        ttk.Label(pf, text="Pick a button, then click its new icon", style="CardMuted.TLabel").pack(side="left")
        self.who = Cmb(pf, state="readonly", width=28); self.who.pack(side="right"); self.pull()
        area = ScrollArea(box, True); area.pack(fill="both", expand=True); grid = area.body; tiles = []
        def place(e=None):   # as many columns as fit
            n = max(3, (area.cv.winfo_width() - 14) // 88)
            if n != getattr(self, "gn", 0):
                self.gn = n
                for i, b in enumerate(tiles): b.grid(row=i // n, column=i % n, padx=6, pady=6)
        try:
            from PIL import Image, ImageDraw, ImageTk
            m = Image.new("L", (228, 228), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, 227, 227), 54, fill=255); m = m.resize((76, 76), Image.LANCZOS)
            for name in self.L.library():
                bg = Image.new("RGBA", (76, 76), _mix(S2, AC, .22)); ic = Image.open(self.L.PACK / f"{name}.png").convert("RGBA").resize((44, 44), Image.LANCZOS); bg.alpha_composite(ic, (16, 16)); bg.putalpha(m)
                ph = ImageTk.PhotoImage(bg); self.th.append(ph)
                b = tk.Label(grid, image=ph, bg=S1, cursor="hand2", bd=0); b.bind("<Button-1>", lambda e, n=name: self.use(n)); tiles.append(b)
            area.cv.bind("<Configure>", place, add="+"); place()
        except Exception as e: ttk.Label(grid, text=f"Icon pack unavailable: {e}", style="Card.TLabel").pack()

    def cfg(self): return json.loads(CFG.read_text(encoding="utf-8"))

    def put(self, cfg):
        if CFG.exists(): shutil.copy(CFG, CFG.with_name("buttons.json.bak"))
        CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")   # the Deck layout page notices and reloads

    def pull(self):
        try: self.names = [(f"{b.get('label')}  ({b.get('page')})", b["id"]) for b in self.cfg()["buttons"]]
        except Exception: self.names = []
        self.who.config(values=[n for n, _ in self.names])
        if self.names and not self.who.get(): self.who.current(0)

    def auto(self, only_missing):
        self.msg.set("Looking up app icons…"); self.update_idletasks(); self.config(cursor="watch")
        try: cfg = self.cfg(); done, notes = self.L.auto_all(cfg, only_missing); self.put(cfg)
        except Exception as e: done, notes = 0, [str(e)]
        finally: self.config(cursor="")
        self.msg.set(f"{done} logo(s) set." + ("  Skipped: " + " | ".join(notes[:6]) if notes else ""))

    def repair(self):
        r, m = self.L.repair(); self.msg.set(f"{r} picture(s) restored." + (f"  Missing and not restorable: {', '.join(m[:6])}" if m else "  Everything is in place."))

    def use(self, name):
        i = self.who.current()
        if i < 0: return self.msg.set("Pick a button first.")
        try:
            import media_api; cfg = self.cfg(); b = next(x for x in cfg["buttons"] if x["id"] == self.names[i][1])
            media_api.clear_icon(b.get("img")); b["img"] = self.L.apply_pack(name, b["id"]); self.put(cfg); self.msg.set(f"“{name}” applied to {b.get('label')}.")
        except Exception as e: self.msg.set(f"Could not apply: {e}")

class BackupTab(ttk.Frame):
    """Moving to a new PC: back up everything that is yours, restore it there (or drop the zip on Studio)."""
    def __init__(self, parent):
        super().__init__(parent)
        import backup_api; self.B = backup_api
        o, box = card(self, "Back up this PC", "One zip with your buttons, layouts, logos, wallpapers, settings and installed features."); o.pack(fill="x", padx=18, pady=(16, 12))
        bf = Flow(box, style="Card.TFrame"); bf.pack(fill="x"); bf.add(Btn(bf, text="Back up now", style="Accent.TButton", command=self.make)); bf.add(Btn(bf, text="Open backups folder", command=self.show))
        o, box = card(self, "Restore or move", "On a new PC: install PhoneDeck, then restore the zip here, or just drop it onto this window. Your present setup is saved first."); o.pack(fill="x", padx=18)
        bf = Flow(box, style="Card.TFrame"); bf.pack(fill="x"); bf.add(Btn(bf, text="Restore a backup…", command=self.restore)); bf.add(Btn(bf, text="Import from an old folder…", command=self.imp))
        self.msg = tk.StringVar(); wrap(ttk.Label(self, textvariable=self.msg, style="Muted.TLabel", justify="left")).pack(fill="x", padx=20, pady=14)

    def make(self):
        try: p = self.B.backup(); self.msg.set(f"Saved: {p}")
        except Exception as e: self.msg.set(f"Could not back up: {e}")

    def restore(self):
        f = filedialog.askopenfilename(parent=self, title="Choose a PhoneDeck backup", filetypes=[("Backup", "*.zip")])
        if not f: return
        if not self.B.is_backup(f): return messagebox.showinfo("PhoneDeck", "That zip is not a PhoneDeck backup.", parent=self)
        n, before = self.B.restore(f); self.msg.set(f"Restored {n} files. Your previous data was saved as {before.name}. Restarting…")
        self.after(900, lambda: restart_all(self.winfo_toplevel()))

    def imp(self):
        d = filedialog.askdirectory(parent=self, title="Choose your old PhoneDeck folder (for example C:\\PhoneDeck-PC)")
        if not d: return
        n = self.B.import_folder(d); self.msg.set(f"Imported {n} items from {d}. Restarting…")
        self.after(900, lambda: restart_all(self.winfo_toplevel()))

    def show(self):
        self.B.BACKUPS.mkdir(parents=True, exist_ok=True)
        if os.name == "nt": os.startfile(self.B.BACKUPS)
        else: self.msg.set(str(self.B.BACKUPS))

class DiagnoseTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        box = ttk.Frame(self); box.pack(fill="both", expand=True, padx=18, pady=16)
        bf = Flow(box); bf.pack(fill="x")
        for tx, fn, r in (("Run diagnosis", self.go, 0), ("Fix PC problems", self.go_pc, 0), ("Test all features", self.go_test, 0), ("Show file", self.show, 1), ("Copy", self.copy, 1)): bf.add(Btn(bf, text=tx, command=fn, style="Accent.TButton" if tx == "Run diagnosis" else "TButton"), bool(r))
        self.msg = tk.StringVar(value="Results are saved in PhoneDeck-diagnosis.txt. Passwords and keys are not included."); wrap(ttk.Label(box, textvariable=self.msg, style="Muted.TLabel", justify="left")).pack(fill="x", pady=10)
        o, i = card(box, pad=12); o.pack(fill="both", expand=True); self.rep, self.fx, self.fixing = o, ScrollArea(box), False
        self.t = tk.Text(i, bg=S1, fg=TX, relief="flat", bd=0, highlightthickness=0, font=("Consolas", 10), wrap="word", padx=6, pady=4, height=8, insertbackground=TX)
        sb = ttk.Scrollbar(i, command=self.t.yview); self.t.configure(yscrollcommand=bar_(sb)); sb.pack(side="right", fill="y"); self.t.pack(side="left", fill="both", expand=True)
        self.t.insert("end", "Run diagnosis checks the files, the phone link, the server, the features and the crash log.\nFix PC problems looks for viruses, a full drive, crashes, bad drivers and more, and offers a fix for each. Nothing changes until you press a fix.\nTest all features tries every installed feature and takes up to a minute.\n", "hint"); self.t.tag_config("hint", foreground=MU, spacing3=6)
        self.t.tag_config("bad", foreground=TX if MONO else "#f87171"); self.t.tag_config("warn", foreground=TX if MONO else "#fbbf24"); self.t.tag_config("ok", foreground=MU if MONO else "#4ade80"); self.pc_on = False

    def go(self):
        self.side(False); import diagnose; self.diag = diagnose; self.msg.set("Checking… (a few seconds)"); self.update_idletasks()
        threading.Thread(target=lambda: self.after(0, self.done, diagnose.run()), daemon=True).start()

    def go_test(self):
        """Tests the core and every installed feature (read from features.json each time, so new ones are included)."""
        self.side(False); self.pc_on = False; self.msg.set("Testing every feature… (up to a minute)"); self.update_idletasks()
        def work():
            try: import selftest; t = selftest.run()
            except Exception as e: t = f"FAIL  the test itself crashed: {type(e).__name__}: {e}  <-- PROBLEM\n"
            self.after(0, self.test_done, t)
        threading.Thread(target=work, daemon=True).start()

    def test_done(self, text):
        self.t.delete("1.0", "end")
        for l in text.splitlines(): self.t.insert("end", l + "\n", "bad" if l.startswith("FAIL") else "warn" if l.startswith("WARN") else "ok" if l.startswith("OK") else ())
        self.msg.set(text.strip().splitlines()[-1] if text.strip() else "")

    def side(self, cards):
        """Shows the problem cards or the text report."""
        self.rep.pack_forget(); self.fx.pack_forget(); (self.fx if cards else self.rep).pack(fill="both", expand=True)

    def go_pc(self):
        """PC health: every problem as a card with its fixes. Needs the PC health feature; the read-only storage scan runs along in the background."""
        import importlib.util, paths
        f = paths.DATA / "ext" / "health.py"
        if not f.exists(): self.msg.set("Install the PC health feature first (Features > Add file… > PC-health-feature.zip)"); return
        sp = importlib.util.spec_from_file_location("health_pc", f); self.hp = importlib.util.module_from_spec(sp); sp.loader.exec_module(self.hp)
        self.hp.start_scan(); self.look()

    def look(self, note=""):
        """Checks (again) in the background and shows the cards."""
        if self.fixing: return
        self.pc_on = False; self.fixing = True; self.msg.set((note + "  " if note else "") + "Checking the PC… (up to 30 seconds)"); hp = self.hp
        def work():
            try: r = hp.problems(True)
            except Exception as e: r = {"problems": [], "error": f"{type(e).__name__}: {e}"}
            self.after(0, self.cards, r, note)
        threading.Thread(target=work, daemon=True).start()

    def cards(self, r, note=""):
        self.fixing = False
        for w in self.fx.body.winfo_children(): w.destroy()
        P = r["problems"]; self.side(True); self.fx.cv.yview_moveto(0)
        self.msg.set((note + "  " if note else "") + (f"The check failed: {r['error']}" if r.get("error") else f"{len(P)} problem(s) found. Nothing changes until you press a fix." if P else "No problems found.") + (" Some checks did not answer." if r.get("partial") else ""))
        for p in P:
            o, i = card(self.fx.body, pad=16); o.pack(fill="x", pady=(0, 10)); h = ttk.Frame(i, style="Card.TFrame"); h.pack(fill="x")
            tk.Label(h, text="●", bg=S1, fg=ROSE if p["level"] == "bad" else AMBER, font=(FUI, pt(11))).pack(side="left", anchor="n", padx=(0, 8)); wrap(ttk.Label(h, text=p["title"], style="H.TLabel", justify="left")).pack(side="left", fill="x", expand=True)
            wrap(ttk.Label(i, text=p["why"], style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(4, 0))
            if p["items"]: wrap(ttk.Label(i, text="\n".join(p["items"]), style="Card.TLabel", justify="left")).pack(fill="x", pady=(8, 0))
            if p["fixes"]:
                b = Flow(i, style="Card.TFrame"); b.pack(fill="x", pady=(12, 0))
                for n, f in enumerate(p["fixes"]): b.add(Btn(b, text=f["label"], command=lambda f=f: self.fix(f)))
            if p["rows"]:
                d = Fold(i, f"Choose programs ({len(p['rows'])})"); d.pack(fill="x", pady=(10, 0))
                for x in p["rows"]:
                    l = ttk.Frame(d.body, style="Card.TFrame"); l.pack(fill="x", pady=2); Btn(l, text=x["label"], command=lambda x=x: self.fix(x)).pack(side="right"); ttk.Label(l, text=x["name"], style="Card.TLabel").pack(side="left", fill="x")
        b = Flow(self.fx.body); b.pack(fill="x", pady=(2, 10)); b.add(Btn(b, text="Check again", command=self.look)); b.add(Btn(b, text="Full report", command=self.full)); self.fx.fit()

    def full(self): self.side(False); self.pc_on = True; self.msg.set("Full report. The storage scan keeps going in the background."); self.pc_tick()

    def fix(self, f):
        if self.fixing or (f.get("ask") and not messagebox.askyesno(f["label"], f["ask"] + "\n\nGo on?", parent=self, icon="warning", default="no")): return
        self.fixing = True; self.msg.set(f"{f['label']}… If Windows asks for permission, answer on this PC."); hp = self.hp
        def work():
            try: r = hp.fix(f["id"])
            except Exception as e: r = {"ok": False, "msg": f"That did not work: {type(e).__name__}: {e}"}
            self.after(0, end, r)
        def end(r):
            self.fixing = False
            if f["id"] == "scan_storage": self.full()
            elif f["id"].startswith(("open_", "threat_show")) or f["id"] == "startup": self.msg.set(r["msg"])
            else: self.look(r["msg"])
        threading.Thread(target=work, daemon=True).start()

    def pc_tick(self):
        if not (self.pc_on and self.winfo_exists()): return
        def work():
            try: L = self.hp.report()
            except Exception as e: L = [(f"PC check failed: {type(e).__name__}: {e}", "bad")]
            self.after(0, self.pc_show, L)
        threading.Thread(target=work, daemon=True).start()

    def pc_show(self, L):
        if not self.pc_on: return
        self.t.delete("1.0", "end")
        for l, v in L: self.t.insert("end", l + "\n", "bad" if v == "bad" else "warn" if v == "warn" else ())
        done = any("Storage scan: Done" in l or "Storage scan: Stopped" in l for l, _ in L)
        if done: self.pc_on = False; self.msg.set("Full report. The storage scan is finished.")
        else: self.after(4000, self.pc_tick)

    def done(self, text):
        self.pc_on = False
        self.t.delete("1.0", "end")
        for l in text.splitlines(): self.t.insert("end", l + "\n", "bad" if "PROBLEM" in l or "CHECK FAILED" in l else ())
        self.msg.set("Saved: " + str(self.diag.OUT))

    def copy(self): self.clipboard_clear(); self.clipboard_append(self.t.get("1.0", "end"))

    def show(self):
        import diagnose
        if os.name == "nt": subprocess.Popen(["explorer", "/select,", str(diagnose.OUT)])
        else: self.msg.set(str(diagnose.OUT))

# ------------------------------------------------------------------ live phone screen
class LiveTab(ttk.Frame):
    """Mirrors the phone's real screen (adb screencap, ~1-2 fps). Click the picture to tap on the phone."""
    def __init__(self, parent):
        super().__init__(parent)
        self.img = self.photo = None; self.busy = False; self.live = tk.BooleanVar(value=True); self.msg = tk.StringVar(value="Looking for the phone…")
        left = ttk.Frame(self); left.pack(side="left", fill="both", expand=True, padx=(18, 10), pady=16)
        self.cv = tk.Canvas(left, bg=BG0, highlightthickness=0); self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self.tap); self.cv.bind("<Configure>", lambda e: self.show())
        right = ttk.Frame(self, style="Panel.TFrame", width=300); right.pack(side="right", fill="y", padx=(10, 18), pady=16); right.pack_propagate(False)
        inner = ttk.Frame(right, style="Card.TFrame"); inner.pack(fill="both", expand=True, padx=18, pady=16)
        ttk.Label(inner, text="Phone controls", style="H.TLabel").pack(anchor="w")
        ttk.Label(inner, textvariable=self.msg, style="CardMuted.TLabel", wraplength=260).pack(anchor="w", pady=(4, 12))
        Chk(inner, text="Live (refresh automatically)", variable=self.live).pack(anchor="w")
        for text, fn in (("Open the deck", lambda: self.page("/")), ("Show idle screen", lambda: self.page("/idle")), ("Open music", lambda: self.page("/music")),
                         ("Phone Home button", lambda: self.key(3)), ("Phone Back button", lambda: self.key(4)), ("Refresh now", self.grab)):
            Btn(inner, text=text, command=fn).pack(fill="x", pady=(8, 0))
        ttk.Label(inner, text="Click the picture to tap the phone.", style="CardMuted.TLabel").pack(anchor="w", pady=(14, 0))
        self.after(800, self.loop)

    def adb(self, *a, **k):
        import files_api; return files_api.adb(*a, **k)

    def bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def page(self, path):
        self.bg(lambda: self.adb("shell", "am", "start", "-n", f"{PKG}/.DeckActivity", "--es", "url", f"http://localhost:{PORT}{path}"))

    def key(self, code): self.bg(lambda: self.adb("shell", "input", "keyevent", str(code)))

    def loop(self):
        if self.live.get() and self.winfo_ismapped() and not self.busy: self.grab()
        self.after(900, self.loop)

    def grab(self):
        if self.busy: return
        self.busy = True
        def work():
            try:
                import files_api, subprocess, io
                from PIL import Image
                r = subprocess.run([files_api.ADB, "exec-out", "screencap", "-p"], capture_output=True, timeout=10, creationflags=files_api.NOWIN)
                im = Image.open(io.BytesIO(r.stdout)); im.load()
                self.after(0, lambda: self.got(im))
            except FileNotFoundError: self.after(0, lambda: self.fail("adb was not found (set the ADB variable or add platform-tools to PATH)."))
            except Exception: self.after(0, lambda: self.fail("No phone found. Plug it in, unlock it and allow USB debugging."))
        self.bg(work)

    def fail(self, m): self.busy = False; self.img = None; self.msg.set(m); self.show()

    def got(self, im): self.busy = False; self.img = im; self.msg.set(f"Live · {im.width}×{im.height}"); self.show()

    def show(self):
        c = self.cv; c.delete("all")
        if not self.img: return c.create_text(c.winfo_width() // 2, c.winfo_height() // 2, text=self.msg.get(), fill=MU, font=(FUI, pt(11)), width=380, justify="center")
        from PIL import Image, ImageTk
        W, H = max(c.winfo_width(), 50), max(c.winfo_height(), 50); s = min(W / self.img.width, H / self.img.height)
        self.scale = s; w, h = int(self.img.width * s), int(self.img.height * s); self.org = ((W - w) // 2, (H - h) // 2)
        self.photo = ImageTk.PhotoImage(self.img.resize((w, h))); c.create_image(*self.org, image=self.photo, anchor="nw")

    def tap(self, e):
        if not self.img: return
        x, y = int((e.x - self.org[0]) / self.scale), int((e.y - self.org[1]) / self.scale)
        if 0 <= x < self.img.width and 0 <= y < self.img.height:
            self.bg(lambda: self.adb("shell", "input", "tap", str(x), str(y))); self.after(500, self.grab)

# ------------------------------------------------------------------ idle screen editor with live preview
IDLE_CAT = [("clock", "🕒", "Clock", "Big time"), ("date", "📅", "Date", "Today's date"), ("weather", "🌤️", "Weather", "Outside temperature"), ("crypto", "₿", "Crypto", "Price, trend, buy zone"),
            ("notif", "🔔", "Notifications", "Instagram, Gmail, Messenger…"), ("music", "🎵", "Now playing", "Song and cover"), ("stats", "📊", "PC stats", "CPU, RAM, disk"),
            ("phonebat", "🔋", "Phone battery", "Level and charging"), ("worldclock", "🌍", "World clock", "Time in other cities"), ("countdown", "⏳", "Countdown", "Days until a date"),
            ("calendar", "🗓️", "Calendar", "This month"), ("volume", "🔊", "Volume", "Slider or knob"), ("text", "✏️", "Text", "Your own words"),
            ("analog", "🕰️", "Analog clock", "Round clock face"), ("timer", "⏱️", "Timer", "Stopwatch or countdown"), ("progress", "📆", "Progress", "Day, week, month, year"),
            ("gauge", "🎯", "PC gauge", "One big CPU / RAM / disk ring"), ("ticker", "📢", "Ticker", "Scrolling message"),
            ("fps", "🎮", "Live FPS", "FPS of the game on the PC"), ("health", "🛡️", "PC health", "Viruses, slowdowns, storage"), ("gif", "🎞️", "GIF", "Animated picture")]
IDLE_NAMES = {t: n for t, _, n, _ in IDLE_CAT}; IDLE_ICONS = {t: i for t, i, _, _ in IDLE_CAT}; IDLE_DESC = {t: d for t, _, _, d in IDLE_CAT}
IDLE_FIELDS = {   # ("sel", key, label, [(value, text)], "b"?) / ("chk", key, label, default_on?) / ("txt", key, label, hint)
    "clock": [("sel", "h12", "Hour format", [("0", "24-hour"), ("1", "12-hour")], "b"), ("chk", "ampm", "AM/PM", 1), ("chk", "sec", "Seconds"),
              ("sel", "style", "Style", [("thin", "Thin"), ("bold", "Bold"), ("mono", "Mono")])],
    "date": [("sel", "fmt", "Format", [("long", "Friday, 11 December"), ("short", "Fri 11 Dec"), ("numeric", "11/12/2026")])],
    "crypto": [("sel", "coin", "Coin", [("bitcoin", "Bitcoin"), ("ethereum", "Ethereum"), ("solana", "Solana"), ("binancecoin", "BNB"), ("ripple", "XRP"), ("dogecoin", "Dogecoin")]),
               ("sel", "cur", "Currency", [("usd", "USD"), ("php", "PHP"), ("eur", "EUR"), ("jpy", "JPY"), ("gbp", "GBP")]), ("sel", "range", "Chart", [("7", "7 days"), ("30", "30 days")]),
               ("txt", "target", "Alert when price is at or below", "90000"), ("chk", "detail", "Show RSI and averages", 1)],
    "weather": [("txt", "city", "City (blank = where you are)", ""), ("sel", "units", "Units", [("c", "°C"), ("f", "°F")]), ("sel", "style", "Style", [("card", "Card"), ("compact", "Compact")]),
                ("chk", "days", "3-day forecast"), ("chk", "sun", "Sunrise and sunset")],
    "stats": [("sel", "style", "Style", [("bars", "Bars"), ("rings", "Rings"), ("compact", "Numbers"), ("spark", "Graphs")]),
              ("chk", "cpu", "CPU", 1), ("chk", "ram", "RAM", 1), ("chk", "disk", "Disk", 1), ("chk", "bat", "PC battery")],
    "music": [("sel", "style", "Style", [("card", "Card"), ("compact", "Compact"), ("big", "Big cover")])],
    "volume": [("sel", "style", "Control", [("slider", "Slider"), ("knob", "Knob")])],
    "worldclock": [("txt", "zones", "Cities (Name=Zone, Name=Zone)", "Tokyo=Asia/Tokyo, London=Europe/London"), ("sel", "h12", "Hour format", [("0", "24-hour"), ("1", "12-hour")], "b")],
    "countdown": [("txt", "label", "Counting down to", "Birthday"), ("txt", "date", "Date (YYYY-MM-DD)", "2027-01-05")],
    "calendar": [("chk", "mon", "Week starts Monday", 1)],
    "analog": [("chk", "sec", "Second hand", 1)],
    "timer": [("sel", "mode", "Mode", [("up", "Stopwatch"), ("down", "Countdown")]), ("txt", "min", "Countdown minutes", "25")],
    "progress": [("chk", "day", "Day", 1), ("chk", "week", "Week", 1), ("chk", "month", "Month", 1), ("chk", "year", "Year", 1)],
    "gauge": [("sel", "stat", "Shows", [("cpu", "CPU"), ("ram", "RAM"), ("disk", "Disk")])],
    "ticker": [("txt", "text", "Message", "Anything you like")],
    "fps": [("chk", "detail", "Frame time and 1% low", 1)],
    "gif": [("txt", "back", "Back to picture 1 after (seconds)", "empty = stays on picture 2"), ("sel", "fit", "Fit", [("cover", "Fill the box"), ("contain", "Whole picture")])],
    "health": [("chk", "why", "Why it may be slow", 1), ("chk", "store", "Storage and duplicates", 1)],
    "notif": [("chk", "ig", "Instagram", 1), ("chk", "gm", "Gmail", 1), ("chk", "fb", "Messenger / Facebook", 1), ("chk", "wa", "WhatsApp", 1), ("chk", "tg", "Telegram", 1), ("chk", "sms", "SMS", 1),
              ("chk", "other", "Other apps"), ("sel", "max", "Show", [("3", "3"), ("5", "5"), ("8", "8")]), ("chk", "pop", "Pop-up on new", 1), ("chk", "hide", "Hide message text")]}

class IdleTab(ttk.Frame):
    """Edit the idle screen here (or long-press it on the phone): saved to widgets.json, the phone follows within 2 seconds."""
    SW, SH = 937, 411                # the Infinix Hot 20S in landscape (CSS px); the canvas shows it to scale
    PW = 672; S = PW / SW; PH = round(SH * S)
    BASE = {"clock": 520, "date": 520, "stats": 400, "music": 400, "volume": 320, "text": 400, "notif": 400, "weather": 400, "crypto": 400, "phonebat": 260, "worldclock": 360, "countdown": 360, "calendar": 340,
            "analog": 260, "timer": 300, "progress": 360, "gauge": 220, "ticker": 520, "fps": 300, "health": 400, "gif": 300}
    def __init__(self, parent):
        super().__init__(parent)
        import widgets_api, sync_api
        self.wa, self.sa = widgets_api, sync_api
        self.W = None; self.save_id = None; self.mt = 0
        try: self.pal = json.loads((ROOT / "palettes.json").read_text(encoding="utf-8"))
        except Exception: self.pal = {}
        self.sel = None; self.drag = None; self.z = 1.0; self.fk = 1.0; self.guides = []; self.snap_on = tk.BooleanVar(value=True)
        top = ttk.Frame(self); top.pack(fill="both", expand=True, padx=18, pady=(14, 12))
        right = ttk.Frame(top, width=340); right.pack(side="right", fill="y", padx=(18, 0)); right.pack_propagate(False)
        left = ttk.Frame(top); left.pack(side="left", fill="both", expand=True); left.bind("<Configure>", self.resize)
        self.cv = tk.Canvas(left, width=self.PW, height=self.PH, highlightthickness=0, cursor="fleur"); self.cv.pack(anchor="w")
        self.mode = tk.StringVar(); self.info = tk.StringVar()
        bar = Flow(left); bar.pack(fill="x", pady=(12, 0))
        for tx, val in (("Free", "free"), ("Blocks", "blocks"), ("Auto", "auto")): bar.add(Rad(bar, text=tx, variable=self.mode, value=val, command=self.set_mode))
        bar.add(Chk(bar, text="Snap", variable=self.snap_on))
        bar.add(More(bar, [("Saved layouts…", self.layouts), ("Reset the layout…", self.reset_layout)]), True); bar.add(Btn(bar, text="Show on phone", style="Accent.TButton", command=self.show_on_phone), True)
        wrap(ttk.Label(left, textvariable=self.info, style="Muted.TLabel", justify="left")).pack(fill="x", pady=(8, 0))
        self.scr = ttk.Frame(left, style="Panel.TFrame"); self.scr.pack(fill="x", pady=(12, 0))
        for ev, f in (("<ButtonPress-1>", self.press), ("<B1-Motion>", self.move), ("<ButtonRelease-1>", lambda e: self.release()), ("<MouseWheel>", self.wheel), ("<Key>", self.key)): self.cv.bind(ev, f)
        self.sc = ScrollArea(right); self.sc.pack(fill="both", expand=True); self.box = self.sc.body
        self.load(); self.after(2000, self.watch)

    def resize(self, e):   # the preview is as wide as its column, so the lists beside it are never cut off
        n = max(300, min(980, e.width, int((e.height - 250) * self.SW / self.SH)))
        if abs(n - self.PW) < 3 or self.drag: return
        self.PW = n; self.S = n / self.SW; self.PH = round(self.SH * self.S); self.cv.config(width=n, height=self.PH)
        if self.W: self.draw()

    # -- data
    def load(self):
        try: self.W = json.loads(self.wa.W.read_text(encoding="utf-8"))
        except Exception: self.W = json.loads(json.dumps(self.wa.DEFAULT))
        self.W.setdefault("notify", {"on": False, "secs": 5}); self.mode.set("blocks" if self.W.get("blocks") and self.W.get("free") else "free" if self.W.get("free") else "auto")
        st = self.W.get("stage") or {}      # this phone's real landscape size, reported by the phone itself
        sw, sh = int(st.get("w") or 937), int(st.get("h") or 411)
        if (sw, sh) != (self.SW, self.SH):
            self.SW, self.SH = sw, sh; self.S = self.PW / sw; self.PH = round(sh * self.S); self.cv.config(height=self.PH)
        try: self.mt = self.wa.W.stat().st_mtime
        except OSError: self.mt = 0
        if self.blocks(): self.wa.pack_blocks(self.W)       # give any widget without a block (e.g. a new type) its place
        self.build(); self.draw()

    def watch(self):   # changed on the phone (long-press editor) -> refresh here
        try:
            if self.wa.W.stat().st_mtime != self.mt and self.save_id is None: self.load()
        except OSError: pass
        self.after(2000, self.watch)

    def changed(self, rebuild=False):
        if rebuild: self.lists()
        self.draw()
        if self.save_id: self.after_cancel(self.save_id)
        self.save_id = self.after(500, self.save)

    def save(self):
        self.save_id = None
        try:
            self.wa.W.write_text(json.dumps(self.W, indent=1), encoding="utf-8"); self.mt = self.wa.W.stat().st_mtime
        except Exception as e: messagebox.showerror("DECK", f"Could not save: {e}")

    def layouts(self):
        def apply(data):
            if not isinstance(data.get("widgets"), list): raise ValueError("that file is not an idle layout")
            st = self.W.get("stage") or {"w": self.SW, "h": self.SH}
            self.W = self.wa.rescale(data, st["w"], st["h"]); self.save(); self.load()    # made on another phone? positions are scaled to this one
        LayoutsDialog(self, "idle", "Idle screen layouts", lambda: self.W, apply)

    def show_on_phone(self):
        self.save()
        threading.Thread(target=lambda: F.adb("shell", "am", "start", "-n", f"{PKG}/.DeckActivity", "--es", "url", f"http://localhost:{PORT}/idle"), daemon=True).start()

    # -- editor: Screen card (left), then Add / Your widgets / Options (right)
    def build(self):
        for w in self.box.winfo_children(): w.destroy()
        for w in self.scr.winfo_children(): w.destroy()
        self.lst = ttk.Frame(self.box); self.lst.pack(fill="x")
        self.screen_card(); self.gallery(); self.lists()

    def screen_card(self):
        W, nf = self.W, self.W["notify"]; ti = ttk.Frame(self.scr, style="Card.TFrame"); ti.pack(fill="x", padx=16, pady=12)
        ttk.Label(ti, text="Screen", style="H.TLabel").grid(row=0, column=0, sticky="w", columnspan=3)
        v1, v2, v3, v4 = tk.StringVar(value=str(W.get("idle_seconds", 60))), tk.BooleanVar(value=bool(W.get("drift", True))), tk.BooleanVar(value=bool(nf.get("on"))), tk.StringVar(value=str(nf.get("secs", 5)))
        def sync(*_):
            try: W["idle_seconds"] = max(0, int(v1.get()))
            except ValueError: pass
            W["drift"] = bool(v2.get()); nf["on"] = bool(v3.get())
            try: nf["secs"] = max(2, min(30, int(v4.get())))
            except ValueError: pass
            self.changed()
        ttk.Label(ti, text="Start after (seconds, 0 = never)", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        sp = Spn(ti, from_=0, to=3600, width=7, textvariable=v1, command=sync); sp.grid(row=1, column=1, padx=8, pady=(8, 0), sticky="w"); sp.bind("<KeyRelease>", sync)
        Chk(ti, text="Shift the picture every minute (no burn-in)", variable=v2, command=sync, style="Card.TCheckbutton").grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        r = ttk.Frame(ti, style="Card.TFrame"); r.grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        Chk(r, text="Song-change pop-up for", variable=v3, command=sync, style="Card.TCheckbutton").pack(side="left")
        sp2 = Spn(r, from_=2, to=30, width=4, textvariable=v4, command=sync); sp2.pack(side="left", padx=6); sp2.bind("<KeyRelease>", sync)
        ttk.Label(r, text="seconds", style="CardMuted.TLabel").pack(side="left")

    def gallery(self):
        c = ttk.Frame(self.box, style="Panel.TFrame"); c.pack(fill="x", pady=(0, 10)); i = ttk.Frame(c, style="Card.TFrame"); i.pack(fill="x", padx=14, pady=12)
        fo = Fold(i, "Add a widget"); fo.pack(fill="x"); i = fo.body
        g = ttk.Frame(i, style="Card.TFrame"); g.pack(fill="x")
        for n, (t, ico, name, desc) in enumerate(IDLE_CAT):
            Btn(g, text=f"{ico} {name}", command=lambda t=t: self.add(t)).grid(row=n // 2, column=n % 2, sticky="ew", padx=3, pady=3)
        for j in range(2): g.columnconfigure(j, weight=1, uniform="g")

    def use_gif(self, w, path, sfx=""):
        """Copy a picture into the gifs folder and make it this widget's picture 1 (sfx "") or picture 2 (sfx "2"); it replaces that slot's link."""
        n = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(path)); gd = DATA / "gifs"; gd.mkdir(exist_ok=True)
        if os.path.abspath(path) != str(gd / n): shutil.copyfile(path, gd / n)
        o = w.setdefault("opts", {}); o["file" + sfx] = n; o.pop("url" + sfx, None); self.changed(rebuild=True)

    def drop_files(self, files):
        """Pictures dropped on the Idle screen tab go to the selected GIF widget (a new one when none is selected): they fill picture 1, then picture 2;
        when both are set, a dropped picture replaces picture 2."""
        pics = [f for f in files if f.lower().endswith((".gif", ".webp", ".png", ".jpg", ".jpeg"))]
        if not pics: return messagebox.showinfo("DECK", "That isn't a picture (gif, webp, png, jpg).", parent=self)
        w = self.sel if isinstance(self.sel, dict) and self.sel.get("type") == "gif" else None
        if not w: self.add("gif"); w = self.sel
        for f in pics[:2]:
            o = w.get("opts") or {}
            self.use_gif(w, f, "" if not (o.get("file") or o.get("url")) else "2")

    def add(self, typ):
        o = {"text": {"text": "Hello 👋"}, "volume": {"style": "slider"}}.get(typ, {})
        w = {"id": f"{typ[0]}{int(time.time() * 1000) % 10**9}", "type": typ, "size": "m", "on": True, "opts": o}
        self.W["widgets"].append(w); self.sel = w
        if self.blocks(): self.wa.pack_blocks(self.W)
        self.changed(True); self.after(60, lambda: self.sc.cv.yview_moveto(0) if len(self.W["widgets"]) < 5 else None)

    def lists(self):
        for w in self.lst.winfo_children(): w.destroy()
        L = self.W["widgets"]; c = ttk.Frame(self.lst, style="Panel.TFrame"); c.pack(fill="x", pady=(0, 10)); i = ttk.Frame(c, style="Card.TFrame"); i.pack(fill="x", padx=14, pady=12)
        ttk.Label(i, text="Your widgets", style="H.TLabel").pack(anchor="w")
        if not L: ttk.Label(i, text="No widgets yet. Add one below.", style="CardMuted.TLabel").pack(anchor="w")
        for n, w in enumerate(L):
            sel = w is self.sel; p = "Sel" if sel else "Card"
            r = ttk.Frame(i, style=f"{p}.TFrame"); r.pack(fill="x", pady=2)
            on = tk.BooleanVar(value=bool(w.get("on", True)))
            Chk(r, variable=on, style=f"{p}.TCheckbutton", command=lambda w=w, on=on: (w.__setitem__("on", bool(on.get())), self.changed())).pack(side="left", padx=(6, 0), pady=6)
            lb = ttk.Label(r, text=IDLE_NAMES.get(w['type'], w['type']), style=f"{p}.TLabel", font=FB if sel else (FUI, pt(10)), cursor="hand2")
            lb.pack(side="left", padx=(4, 0), fill="x", expand=True)
            for wd in (r, lb): wd.bind("<Button-1>", lambda e, w=w: self.pick_widget(w))
            def swap(a, b):
                if 0 <= b < len(L): L[a], L[b] = L[b], L[a]; self.changed(True)
            if not sel: continue
            Btn(r, text="✕", style="Mini.TButton", command=lambda n=n, w=w: (L.pop(n), setattr(self, "sel", None) if self.sel is w else None, self.changed(True))).pack(side="right", padx=(0, 6))
            Btn(r, text="▼", style="Mini.TButton", command=lambda n=n: swap(n, n + 1)).pack(side="right", padx=3); Btn(r, text="▲", style="Mini.TButton", command=lambda n=n: swap(n, n - 1)).pack(side="right")
            self.options(i)

    def pick_widget(self, w):
        self.sel = None if self.sel is w else w; self.lists(); self.draw()

    def options(self, parent):
        """The selected widget's settings, opened right under its row."""
        w = self.sel; o = w.setdefault("opts", {}); i = ttk.Frame(parent, style="Card.TFrame"); i.pack(fill="x", padx=(8, 2), pady=(4, 12))
        g = ttk.Frame(i, style="Card.TFrame"); g.pack(fill="x"); g.columnconfigure(1, weight=1); row = [0]
        def line(lab, widget=None, span=False):
            if span: widget.grid(row=row[0], column=0, columnspan=2, sticky="w", pady=3)
            else:
                if lab: ttk.Label(g, text=lab, style="CardMuted.TLabel", wraplength=250, justify="left").grid(row=row[0], column=0, columnspan=2, sticky="w", pady=(6, 2)); row[0] += 1
                widget.grid(row=row[0], column=0, columnspan=2, sticky="ew", pady=(0, 4))
            row[0] += 1
        if self.blocks() and "gx" in w:
            ttk.Label(g, text=f"Box size  ·  {w['gw']}×{w['gh']} cells", style="CardMuted.TLabel").grid(row=row[0], column=0, columnspan=2, sticky="w", pady=(4, 0)); row[0] += 1
            bf = ttk.Frame(g, style="Card.TFrame"); line("", bf, True)
            for n, (a, b) in enumerate(((1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (4, 1), (4, 2), (4, 3), (8, 1))):
                Btn(bf, text=f"{a}×{b}", width=4, style="On.Accent.TButton" if (a, b) == (w["gw"], w["gh"]) else "Mini.TButton",
                           command=lambda a=a, b=b: self.put_box(w, min(w["gx"], self.wa.COLS - a), min(w["gy"], self.wa.ROWS - b), a, b)).grid(row=n // 3, column=n % 3, padx=2, pady=2)
            ttk.Label(g, text="Resize and move (or drag on the board)", style="CardMuted.TLabel").grid(row=row[0], column=0, columnspan=2, sticky="w", pady=(6, 0)); row[0] += 1
            mf = ttk.Frame(g, style="Card.TFrame"); line("", mf, True)
            for n, (t, d) in enumerate((("W −", (0, 0, -1, 0)), ("W +", (0, 0, 1, 0)), ("H −", (0, 0, 0, -1)), ("H +", (0, 0, 0, 1)), ("◀", (-1, 0, 0, 0)), ("▲", (0, -1, 0, 0)), ("▼", (0, 1, 0, 0)), ("▶", (1, 0, 0, 0)))):
                Btn(mf, text=t, width=4, style="Mini.TButton", command=lambda d=d: self.put_box(w, w["gx"] + d[0], w["gy"] + d[1], w["gw"] + d[2], w["gh"] + d[3])).grid(row=n // 4, column=n % 4, padx=2, pady=2)
        else:
            sz = Cmb(g, values=["Small", "Medium", "Large"], width=10, state="readonly"); sz.set({"s": "Small", "m": "Medium", "l": "Large"}.get(w.get("size", "m"), "Medium"))
            sz.bind("<<ComboboxSelected>>", lambda e: (w.__setitem__("size", {"Small": "s", "Medium": "m", "Large": "l"}[sz.get()]), self.changed())); line("Size (Auto grid)", sz)
        for kind, key, lab, *rest in IDLE_FIELDS.get(w["type"], []):
            if kind == "sel":
                opts, ty = rest[0], (rest[1] if len(rest) > 1 else "")
                cur = str(int(bool(o.get(key)))) if ty == "b" else str(o.get(key, opts[0][0]))
                cb = Cmb(g, values=[l for _, l in opts], width=20, state="readonly"); cb.set(dict(opts).get(cur, opts[0][1]))
                cb.bind("<<ComboboxSelected>>", lambda e, cb=cb, opts=opts, key=key, ty=ty: (o.__setitem__(key, ([v for v, l in opts if l == cb.get()][0] == "1") if ty == "b" else [v for v, l in opts if l == cb.get()][0]), self.changed())); line(lab, cb)
            elif kind == "txt":
                t = tk.StringVar(value=str(o.get(key, ""))); e = Ent(g, textvariable=t, width=26); e.bind("<KeyRelease>", lambda ev, t=t, key=key: (o.__setitem__(key, t.get().strip()), self.changed())); line(lab, e)
                if rest and rest[0]: ttk.Label(g, text="e.g. " + rest[0], style="CardMuted.TLabel", font=(FUI, pt(8)), wraplength=250, justify="left").grid(row=row[0], column=0, columnspan=2, sticky="w"); row[0] += 1
            else:
                v = tk.BooleanVar(value=bool(o.get(key, bool(rest[0]) if rest else False)))
                line("", Chk(g, text=lab, variable=v, style="Card.TCheckbutton", command=lambda v=v, key=key: (o.__setitem__(key, bool(v.get())), self.changed())), True)
        if w["type"] == "gif":      # two pictures: a tap on the phone switches between them. Each is a file from this PC OR a link, never both
            gd = DATA / "gifs"; names = sorted(p.name for p in gd.iterdir() if p.is_file()) if gd.is_dir() else []
            line("", ttk.Label(g, text="Drag a GIF onto this window (1st drop = picture 1, 2nd = picture 2)", style="CardMuted.TLabel", font=(FUI, pt(10), "bold"), wraplength=240), True)
            for sfx, title in (("", "Picture 1"), ("2", "Picture 2  (shown when you tap)")):
                fk, uk = "file" + sfx, "url" + sfx
                if o.get(fk) and o.get(uk): o.pop(uk)     # older layouts could hold both
                line("", ttk.Label(g, text=title, style="H.TLabel"), True)
                cb = Cmb(g, values=["— none —"] + names, width=24, state="readonly"); cb.set(o.get(fk) or "— none —"); tv = tk.StringVar(value=str(o.get(uk, "")))
                def pick(_=None, cb=cb, tv=tv, fk=fk, uk=uk):
                    n = "" if cb.get().startswith("—") else cb.get()
                    if n: o[fk] = n; o.pop(uk, None); tv.set("")
                    else: o.pop(fk, None)
                    self.changed()
                cb.bind("<<ComboboxSelected>>", pick); line("From this PC", cb)
                def add_gif(sfx=sfx):
                    p = filedialog.askopenfilename(parent=self, title="Choose a GIF", filetypes=[("Pictures", "*.gif *.webp *.png *.jpg *.jpeg")])
                    if p: self.use_gif(w, p, sfx)
                line("", Btn(g, text="Add a GIF file…", command=add_gif), True)
                ue = Ent(g, textvariable=tv, width=26)
                def typed(_=None, cb=cb, tv=tv, fk=fk, uk=uk):
                    u = tv.get().strip()
                    if u: o[uk] = u; o.pop(fk, None); cb.set("— none —")
                    else: o.pop(uk, None)
                    self.changed()
                ue.bind("<KeyRelease>", typed); line("…or a link", ue)
        if w["type"] == "text":
            t = tk.StringVar(value=o.get("text", "")); e = Ent(g, textvariable=t, width=26); e.bind("<KeyRelease>", lambda ev: (o.__setitem__("text", t.get()), self.changed())); line("Text", e)
        if w["type"] == "crypto": ttk.Label(i, text="Needs the Crypto feature (features/Crypto-feature.zip) and internet on the PC. The buy signal is a few simple indicators, not financial advice.", style="CardMuted.TLabel", wraplength=250, justify="left").pack(anchor="w", pady=(8, 0))
        if w["type"] == "weather": ttk.Label(i, text="Needs the Weather feature (features/Weather-feature.zip) and internet on the PC.", style="CardMuted.TLabel", wraplength=250, justify="left").pack(anchor="w", pady=(8, 0))
        if w["type"] == "notif": ttk.Label(i, text="Needs the Notifications feature. Shows the notifications Windows gets on this PC.", style="CardMuted.TLabel", wraplength=250, justify="left").pack(anchor="w", pady=(8, 0))

    # -- preview (a drawing of the phone's idle screen using the chosen styles)
    def colors(self):
        s = self.sa.read(); p = self.pal.get(s.get("theme"), next(iter(self.pal.values()), ["", "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"]))
        return dict(bg=p[1], s1=p[2], s2=p[3], tx=p[4], mu=p[5], ac=s.get("accent") or p[6])

    def rr(self, x1, y1, x2, y2, r, **kw):
        pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
        return self.cv.create_polygon(pts, smooth=True, **kw)

    # -- stage geometry (stage px; the phone uses the same numbers)
    def bw(self, w):
        """Widget width at scale 1 (the compact weather card is narrow)."""
        return 260 if w["type"] == "weather" and (w.get("opts") or {}).get("style") == "compact" else self.BASE[w["type"]]

    def hs(self, w):
        o, ty = w.get("opts") or {}, w["type"]
        if ty == "stats":
            n = max(1, sum(1 for key in ("cpu", "ram", "disk") if o.get(key, True) is not False) + (1 if o.get("bat") is True else 0))
            return {"rings": 160, "compact": 110}.get(o.get("style", "bars"), 61 + 34 * n)
        if ty == "music": return {"compact": 80, "big": 250}.get(o.get("style", "card"), 110)
        if ty == "crypto": return 242 + (45 if o.get("detail") is not False else 0) + (16 if str(o.get("target") or "").strip() else 0)
        if ty == "weather": return 107 if o.get("style") == "compact" else 190 + (23 if o.get("sun") else 0) + (91 if o.get("days") else 0)
        if ty == "worldclock": return 36 + 49 * max(1, min(5, len([z for z in str(o.get("zones") or "a,b,c").split(",") if z.strip()])))
        if ty == "notif": return 60 + 73 * min(int(o.get("max") or 3), 3)
        return {"clock": 110, "date": 40, "text": 64, "volume": 76, "phonebat": 90, "countdown": 120, "calendar": 232, "analog": 260, "timer": 140, "progress": 190, "gauge": 220, "ticker": 60, "fps": 120, "health": 190, "gif": 210}.get(ty, 60)

    def vis(self): return [w for w in self.W["widgets"] if w.get("on", True)]

    def arrange(self, items):
        """Flow layout, used by Reset layout and the Auto preview: {id: (fx, fy, fk)}."""
        out, x, y, rh = {}, 20, 12, 0
        for w in items:
            c = w["type"] in ("clock", "date"); k = 1.0 if c else 0.8; bw, h = self.bw(w) * k, self.hs(w) * k
            if c or x + bw > self.SW - 20:
                if rh: y += rh + 8
                x, rh = 20, 0
            if c: out[w["id"]] = ((self.SW - bw) / 2, y, k); y += h + 8; continue
            out[w["id"]] = (x, y, k); x += bw + 12; rh = max(rh, h)
        return out

    def ensure_free(self):
        miss = [w for w in self.W["widgets"] if "fx" not in w]
        if len(miss) == len(self.W["widgets"]): self.reset_layout(False); return
        for w in miss: w["fx"], w["fy"], w["fk"] = round((self.SW - self.bw(w) * .8) / 2), 150, 0.8

    def reset_layout(self, ch=True):
        for i, (fx, fy, fk) in self.arrange(self.vis()).items():
            w = next(w for w in self.W["widgets"] if w["id"] == i); w["fx"], w["fy"], w["fk"] = round(fx), round(fy), fk
        if ch: self.changed()

    def set_mode(self):
        m = self.mode.get(); self.W["free"] = m in ("free", "blocks"); self.W["blocks"] = m == "blocks"
        if m == "blocks": self.wa.pack_blocks(self.W); self.sel = self.sel if self.sel in self.vis() else None
        elif self.W["free"]: self.ensure_free()
        self.changed(True)

    # -- Blocks: the stage is a COLS x ROWS board, a widget owns a box of cells (gx, gy, gw, gh)
    def blocks(self): return bool(self.W.get("blocks") and self.W.get("free"))
    G = (8, 6)   # margin, gap (stage px) - same numbers as the phone
    def pitch(self): return (self.SW - 2 * self.G[0] + self.G[1]) / self.wa.COLS, (self.SH - 2 * self.G[0] + self.G[1]) / self.wa.ROWS
    def cell_box(self, w):
        px, py = self.pitch(); m, g = self.G
        gx, gy, gw, gh = (w.get(k) if isinstance(w.get(k), int) else d for k, d in (("gx", 0), ("gy", 0), ("gw", 1), ("gh", 1)))     # a widget without a box (added elsewhere) must not stop the page opening
        return m + gx * px, m + gy * py, gw * px - g, gh * py - g
    def fit_fk(self, w):
        x, y, bw, bh = self.cell_box(w); return max(.2, min(3, bw / self.bw(w), bh / self.hs(w)))
    def put_box(self, w, gx, gy, gw, gh):
        if not self.wa.fits(self.W, w, gx, gy, gw, gh): return False
        w["gx"], w["gy"], w["gw"], w["gh"] = gx, gy, gw, gh; self.changed(True); return True

    def wbox(self, w, lay=None):
        if self.blocks() and "gx" in w: x, y, bw, bh = self.cell_box(w); return x * self.S, y * self.S, bw * self.S, bh * self.S
        fx, fy, fk = lay or (w.get("fx", 0), w.get("fy", 0), w.get("fk", 1)); S = self.S
        return fx * S, fy * S, self.bw(w) * fk * S, self.hs(w) * fk * S

    def draw(self):
        c, k = self.cv, self.colors(); c.delete("all"); c.configure(bg=k["bg"])
        free = bool(self.W.get("free")); items = self.vis(); blk = self.blocks()
        if blk: self.wa.pack_blocks(self.W)
        elif free: self.ensure_free()
        lay = None if free else self.arrange(items)
        if blk: self.board(c, k)
        elif free: self.rulers(c, k)
        for w in items:
            lw = lay[w["id"]] if lay else None
            x, y, cw, h = self.wbox(w, lw); self.fk = self.fit_fk(w) if blk else lw[2] if lw else w.get("fk", 1); self.piece(w, x, y, cw, h, k)
            if blk: c.create_rectangle(x, y, x + cw, y + h, outline=k["s2"])
        sel = self.sel if free and self.sel in items else None
        for kind, v in (self.guides if free else []):      # the lines the dragged widget snapped to
            (c.create_line(v * self.S, 0, v * self.S, self.PH, fill=k["ac"], width=1) if kind == "v" else c.create_line(0, v * self.S, self.PW, v * self.S, fill=k["ac"], width=1))
        if sel:
            x, y, cw, h = self.wbox(sel)
            c.create_rectangle(x, y, x + cw, y + h, outline=k["ac"], width=2); c.create_rectangle(x + cw - 9, y + h - 9, x + cw + 3, y + h + 3, fill=k["ac"], outline="")
        if blk and sel and "gx" in sel:
            self.fk = self.fit_fk(sel)
        tip = "Drag to move, drag the corner to resize. Arrow keys nudge."
        if blk: self.info.set("Drag to move, drag the corner to resize."
                              + (f"\n{IDLE_NAMES[sel['type']]}: box {sel['gw']}×{sel['gh']} at column {sel['gx'] + 1}, row {sel['gy'] + 1}" if sel and "gx" in sel else "\nThe board is full, so this widget has no place yet. Make a box smaller or remove a widget." if sel else ""))
        else: self.info.set(tip + (f"\n{IDLE_NAMES[sel['type']]}: x {sel['fx']}, y {sel['fy']}, size {round(sel.get('fk', 1) * 100)}%" + self.where(sel) if sel else "") if free
                      else "The phone arranges the widgets itself.")
        if self.W["notify"].get("on"):
            m = self.PW / 2; self.rr(m - 130, 8, m + 130, 54, 14, fill=k["s2"], outline=""); self.rr(m - 124, 14, m - 88, 48, 8, fill=k["s1"], outline="")
            c.create_text(m - 78, 22, text="NOW PLAYING", anchor="w", fill=k["mu"], font=(FUI, pt(6), "bold")); c.create_text(m - 78, 36, text="Midnight City", anchor="w", fill=k["tx"], font=(FUI, pt(9), "bold"))

    # -- mouse: move / resize in Free mode
    def press(self, e):
        if not self.W.get("free"): return
        self.sel = None; self.cv.focus_set()
        for w in reversed(self.vis()):
            x, y, cw, h = self.wbox(w)
            if x <= e.x <= x + cw and y <= e.y <= y + h:
                self.sel = w; self.drag = ("size" if e.x > x + cw - 18 and e.y > y + h - 18 else "move", e.x - x, e.y - y); break
        self.draw(); self.lists()

    def move(self, e):
        w = self.sel
        if not (self.W.get("free") and w and self.drag): return
        S, bw = self.S, self.bw(w)
        if self.blocks() and "gx" in w:
            px, py = self.pitch(); m, g = self.G; x0, y0, _, _ = self.cell_box(w)
            if self.drag[0] == "size": self.put_box(w, w["gx"], w["gy"], max(1, round((e.x / S - x0 + g) / px)), max(1, round((e.y / S - y0 + g) / py)))
            else:
                gx = max(0, min(self.wa.COLS - w["gw"], round(((e.x - self.drag[1]) / S - m) / px))); gy = max(0, min(self.wa.ROWS - w["gh"], round(((e.y - self.drag[2]) / S - m) / py)))
                if (gx, gy) != (w["gx"], w["gy"]): self.put_box(w, gx, gy, w["gw"], w["gh"])
            return
        if self.drag[0] == "size": w["fk"] = round(max(.3, min(3, (e.x - w["fx"] * S) / (bw * S))) * 20) / 20
        else:
            fk = w.get("fk", 1); wd, ht = bw * fk, self.hs(w) * fk
            fx, fy = (e.x - self.drag[1]) / S, (e.y - self.drag[2]) / S
            self.guides = []
            if self.snap_on.get(): fx, fy = self.snap(w, fx, fy, wd, ht)
            w["fx"], w["fy"] = round(max(0, min(self.SW - wd, fx))), round(max(0, min(self.SH - ht, fy)))
        self.changed()

    def board(self, c, k):
        """The Lego board: a dotted cell for every place a box can go."""
        px, py = self.pitch(); m, g = self.G; S = self.S
        for i in range(self.wa.COLS):
            for j in range(self.wa.ROWS):
                x, y = (m + i * px) * S, (m + j * py) * S
                c.create_rectangle(x, y, x + (px - g) * S, y + (py - g) * S, outline=k["s2"], dash=(2, 4))

    def rulers(self, c, k):
        """Always-visible guides: the centre cross and a safe margin, so you can see what is centred."""
        S, m = self.S, 16
        c.create_line(self.PW / 2, 0, self.PW / 2, self.PH, fill=k["s2"], dash=(3, 5)); c.create_line(0, self.PH / 2, self.PW, self.PH / 2, fill=k["s2"], dash=(3, 5))
        c.create_rectangle(m * S, m * S, self.PW - m * S, self.PH - m * S, outline=k["s2"], dash=(2, 6))

    def lines(self, w):
        """Alignment lines: the stage centre, the margins and every other widget's edges and middle."""
        xs, ys = [16, self.SW / 2, self.SW - 16], [16, self.SH / 2, self.SH - 16]
        for o in self.vis():
            if o is w or "fx" not in o: continue
            fk = o.get("fk", 1); x, y, wd, ht = o["fx"], o["fy"], self.bw(o) * fk, self.hs(o) * fk
            xs += [x, x + wd / 2, x + wd]; ys += [y, y + ht / 2, y + ht]
        return xs, ys

    def snap(self, w, fx, fy, wd, ht, T=8):
        xs, ys = self.lines(w)
        best = lambda pts, cands: min(((abs(p - c), c - p) for p in pts for c in cands if abs(p - c) <= T), default=None)
        bx = best([fx, fx + wd / 2, fx + wd], xs); by = best([fy, fy + ht / 2, fy + ht], ys)
        if bx: fx += bx[1]
        if by: fy += by[1]
        self.guides = [("v", c) for c in xs if any(abs(p - c) < .5 for p in (fx, fx + wd / 2, fx + wd))] + [("h", c) for c in ys if any(abs(p - c) < .5 for p in (fy, fy + ht / 2, fy + ht))]
        return fx, fy

    def where(self, w):
        fk = w.get("fk", 1); wd, ht = self.bw(w) * fk, self.hs(w) * fk; out = []
        if abs(w["fx"] + wd / 2 - self.SW / 2) < 1.5: out.append("centred left-right")
        if abs(w["fy"] + ht / 2 - self.SH / 2) < 1.5: out.append("centred up-down")
        return ("  -  " + ", ".join(out)) if out else ""

    def release(self):
        self.drag = None; self.guides = []; self.draw()

    def key(self, e):
        w = self.sel; d = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.get(e.keysym)
        if not (self.W.get("free") and w and d): return
        if self.blocks() and "gx" in w: self.put_box(w, w["gx"] + d[0], w["gy"] + d[1], w["gw"], w["gh"]); return
        n = 10 if e.state & 1 else 1; fk = w.get("fk", 1)
        w["fx"] = round(max(0, min(self.SW - self.bw(w) * fk, w["fx"] + d[0] * n))); w["fy"] = round(max(0, min(self.SH - self.hs(w) * fk, w["fy"] + d[1] * n))); self.changed()

    def wheel(self, e):
        w = self.sel
        if self.W.get("free") and w and not self.blocks(): w["fk"] = round(max(.3, min(3, w.get("fk", 1) + (.05 if e.delta > 0 else -.05))) * 20) / 20; self.changed()

    def fz(self, fam, size, *rest): return (fam, max(5, round(size * self.z))) + rest

    def piece(self, w, x, y, cw, h, k):
        c, o, t = self.cv, w.get("opts") or {}, w["type"]; cx = x + cw / 2; self.z = z = cw / 276
        if t == "clock":
            now = time.localtime(); hh = now.tm_hour
            if o.get("h12"): hh = hh % 12 or 12
            s = f"{hh:02d}" if not o.get("h12") else str(hh); s += f":{now.tm_min:02d}" + (f":{now.tm_sec:02d}" if o.get("sec") else "")
            st = o.get("style", "thin"); px = -max(8, round(110 * self.S * self.fk)); font = (FUI, px, "bold" if st == "bold" else "normal") if MONO else ("Consolas", px, "normal") if st == "mono" else (FUI, px, "bold") if st == "bold" else ("Segoe UI Light", px)
            ap = bool(o.get("h12") and o.get("ampm", True)); tw = tkfont.Font(font=font).measure(s)
            c.create_text(cx - (20 * z if ap else 0), y + h / 2, text=s, fill=k["tx"], font=font)
            if ap: c.create_text(cx - 20 * z + tw / 2 + 6, y + h / 2 - 12 * z, anchor="w", text="PM" if now.tm_hour >= 12 else "AM", fill=k["mu"], font=self.fz(FUI, pt(9), "bold"))
        elif t == "date":
            f = {"long": "%A, %d %B", "short": "%a %d %b", "numeric": "%d/%m/%Y"}.get(o.get("fmt", "long"), "%A, %d %B")
            c.create_text(cx, y + h / 2, text="\u200a".join(time.strftime(f).upper()), fill=k["mu"], font=(FUI, -max(8, round(17 * self.S * self.fk)), "bold"))
        elif t == "text": self.rr(x, y, x + cw, y + h, 14, fill=k["s1"], outline=""); c.create_text(cx, y + h / 2, text=o.get("text", ""), fill=k["tx"], font=self.fz(FUI, pt(11)), width=cw - 20)
        elif t == "stats": self.stats(o, x, y, cw, h, k)
        elif t == "music": self.music(o.get("style", "card"), x, y, cw, h, k)
        elif t in ("weather", "crypto", "phonebat", "worldclock", "countdown", "calendar", "notif", "analog", "timer", "progress", "gauge", "ticker", "fps", "health", "gif"): self.newpiece(t, o, x, y, cw, h, k)
        elif t == "volume":
            self.rr(x, y, x + cw, y + h, 14 * z, fill=k["s1"], outline="")
            c.create_text(x + 22 * z, y + h / 2, text="🔊", fill=k["tx"], font=("Segoe UI Emoji", max(6, round(12 * z))))
            if o.get("style") == "knob":
                kx, ky, r = cx + 8 * z, y + h / 2, 17 * z
                c.create_arc(kx - r, ky - r, kx + r, ky + r, start=225, extent=-270, style="arc", outline=k["s2"], width=3)
                c.create_arc(kx - r, ky - r, kx + r, ky + r, start=225, extent=-150, style="arc", outline=k["ac"], width=3)
                q = 11 * z; c.create_oval(kx - q, ky - q, kx + q, ky + q, fill=k["s2"], outline=""); c.create_line(kx, ky - 4 * z, kx + 5 * z, ky - 9 * z, fill=k["tx"], width=2)
            else:
                x1, x2, yy = x + 48 * z, x + cw - 18 * z, y + h / 2; c.create_line(x1, yy, x2, yy, fill=k["s2"], width=3); xm = x1 + (x2 - x1) * .55
                q = 6 * z; c.create_line(x1, yy, xm, yy, fill=k["ac"], width=3); c.create_oval(xm - q, yy - q, xm + q, yy + q, fill=k["tx"], outline="")

    def newpiece(self, t, o, x, y, cw, h, k):
        """Drawings of the weather / battery / world clock / countdown / calendar / notifications widgets (stage px x s = preview px)."""
        c, s = self.cv, self.fk * self.S; self.rr(x, y, x + cw, y + h, 26 * s, fill=k["s1"], outline="")
        F = lambda px, *st: (FUI, -max(6, round(px * s)), *st); E = lambda px: ("Segoe UI Emoji", -max(6, round(px * s)))
        T = lambda xx, yy, txt, font, col, anchor="w": c.create_text(x + xx * s, y + yy * s, text=txt, font=font, fill=col, anchor=anchor)
        gr, rd, am = (k["tx"],) * 3 if MONO else ("#34d399", "#f87171", "#fbbf24")
        if MONO:
            T0 = T
            def T(xx, yy, txt, font, col, anchor="w"):
                n = {"⛅": "cloud-sun", "✅": "shield-check", "🎞️": "image"}.get(txt)
                if n: im = icon(n, max(10, round(-font[1] * .95)), col); return c.create_image(x + xx * s, y + yy * s, image=im, anchor=anchor)
                txt = re.sub("[\u2600-\u27bf\ufe0f\U0001f000-\U0001faff] ?", "", txt); return T0(xx, yy, (txt[:1] + txt[1:].lower()).replace("Pc ", "PC ").replace("fps", "FPS") if txt.isupper() and len(txt) > 4 else txt, font, col, anchor)
        bw, bh = cw / s, h / s            # the box in widget px (Blocks stretches the card, so centre inside it)
        if t == "analog":
            r = min(bw, bh) / 2 - 14; cx0, cy0 = x + cw / 2, y + h / 2; R = r * s
            c.create_oval(cx0 - R, cy0 - R, cx0 + R, cy0 + R, fill=k["s2"], outline=""); now = time.localtime()
            for n2, (a, ln, wd, col) in enumerate((((now.tm_hour % 12 + now.tm_min / 60) * 30, .5, 3, k["tx"]), (now.tm_min * 6, .75, 2, k["tx"]), (now.tm_sec * 6, .85, 1, k["ac"]))):
                import math; rad = math.radians(a); c.create_line(cx0, cy0, cx0 + math.sin(rad) * R * ln, cy0 - math.cos(rad) * R * ln, fill=col, width=max(1, wd * s), capstyle="round")
            return
        if t == "timer":
            T(18, 26, "STOPWATCH" if o.get("mode") != "down" else f"COUNTDOWN {o.get('min') or 25} MIN", F(12, "bold"), k["mu"]); T(bw / 2, bh / 2 - 6, "00:00", (FUI if MONO else "Segoe UI Light", -max(8, round(54 * s))), k["tx"], "center")
            self.rr(x + (bw / 2 - 90) * s, y + (bh - 56) * s, x + (bw / 2 - 5) * s, y + (bh - 18) * s, 12 * s, fill=k["ac"], outline=""); self.rr(x + (bw / 2 + 5) * s, y + (bh - 56) * s, x + (bw / 2 + 90) * s, y + (bh - 18) * s, 12 * s, fill=k["s2"], outline="")
            return
        if t == "progress":
            rows = [(n2, v) for key, n2, v in (("day", "Day", .93), ("week", "Week", .8), ("month", "Month", .38), ("year", "Year", .94)) if o.get(key) is not False]; step = min(46, (bh - 20) / max(1, len(rows)))
            for i, (n2, v) in enumerate(rows):
                yy = bh / 2 - step * len(rows) / 2 + step * (i + .5); T(18, yy, n2, F(13), k["mu"]); x1, x2 = x + 78 * s, x + (bw - 60) * s
                c.create_line(x1, y + yy * s, x2, y + yy * s, fill=k["s2"], width=max(3, 10 * s), capstyle="round"); c.create_line(x1, y + yy * s, x1 + (x2 - x1) * v, y + yy * s, fill=k["ac"], width=max(3, 10 * s), capstyle="round"); T(bw - 18, yy, f"{int(v * 100)}%", F(13), k["tx"], "e")
            return
        if t == "gauge":
            r = min(bw, bh) / 2 - 16; R = r * s; cx0, cy0 = x + cw / 2, y + h / 2
            c.create_arc(cx0 - R, cy0 - R, cx0 + R, cy0 + R, start=90, extent=359, style="arc", outline=k["s2"], width=max(3, 9 * s)); c.create_arc(cx0 - R, cy0 - R, cx0 + R, cy0 + R, start=90, extent=-90, style="arc", outline=k["ac"], width=max(3, 9 * s))
            c.create_text(cx0, cy0 - 6 * s, text="25%", fill=k["tx"], font=(FUI if MONO else "Segoe UI Light", -max(8, round(44 * s)))); c.create_text(cx0, cy0 + 28 * s, text=str(o.get("stat") or "cpu").upper(), fill=k["mu"], font=F(13, "bold"))
            return
        if t == "gif":
            T(bw / 2, bh / 2 - 12, "🎞️", E(46), k["tx"], "center"); T(bw / 2, bh / 2 + 34, (lambda n: n if len(n) < 27 else n[:12] + "…" + n[-12:])(str(o.get("url") or o.get("file") or "Choose a GIF").rsplit("/", 1)[-1]), F(13), k["mu"], "center"); return
        if t == "fps":
            T(18, 22, "LIVE FPS", F(12, "bold"), k["mu"]); T(18, bh / 2 + 4, "144", (FUI if MONO else "Segoe UI Light", -max(8, round(60 * s))), gr); T(18, bh - 22, "Game.exe · 6.9 ms · 1% low 118", F(13), k["mu"]); return
        if t == "health":
            T(18, 34, "✅", E(30), k["tx"]); T(64, 26, "PC HEALTH", F(11, "bold"), k["mu"]); T(64, 48, "Healthy", F(20, "bold"), k["tx"])
            for i, ln in enumerate(("Virus protection on · nothing found", "🐌 Nothing is slowing the PC down", "💾 C:\\ 84 GB free", "♻️ 3.2 GB in duplicates")): T(18, 82 + 20 * i, ln, F(13), k["mu"])
            return
        if t == "ticker":
            T(bw / 2, bh / 2, o.get("text") or "Hello from PhoneDeck", F(26), k["tx"], "center"); return
        if t == "crypto":
            T(18, 22, (str(o.get("coin") or "bitcoin") + " · " + str(o.get("cur") or "usd")).upper(), F(12, "bold"), k["mu"]); T(cw / s - 18, 22, "BUY ZONE", F(12, "bold"), gr, "e")
            T(18, 62, "$87,420", F(38, "bold"), k["tx"]); T(190, 66, "+0.2% 24h", F(16, "bold"), gr)
            pts = [(18 + (cw / s - 36) * i / 9, 150 - v) for i, v in enumerate((70, 62, 66, 52, 48, 40, 34, 36, 24, 28))]
            c.create_line(*[q for xx, yy in pts for q in (x + xx * s, y + yy * s)], fill=rd, width=max(2, 2.5 * s), smooth=True)
            c.create_line(x + 18 * s, y + 166 * s, x + cw - 18 * s, y + 166 * s, fill=gr, width=max(2, 5 * s), capstyle="round")
            yy = 190
            if o.get("detail") is not False: T(18, yy, "30d: $85,100 – $98,300", F(13), k["mu"]); T(18, yy + 20, "7d -3.6% · 30d -13.6%", F(13), k["mu"]); T(18, yy + 40, "RSI 28 (oversold) · near 30-day low", F(13), k["mu"]); yy += 45
            if str(o.get("target") or "").strip(): T(18, yy + 14, "🎯 Alert at " + str(o["target"]), F(13, "bold"), am)
            return
        if t == "weather":
            u = "°F" if o.get("units") == "f" else "°C"; u = "°"
            if o.get("style") == "compact":
                T(18, 24, (o.get("city") or "Your city").upper(), F(11, "bold"), k["mu"]); T(18, 66, "⛅", E(34), k["tx"]); T(66, 60, "31°", (FUI if MONO else "Segoe UI Light", -max(8, round(34 * s))), k["tx"]); T(66, 86, "Partly cloudy · 💧 20%", F(13), k["mu"]); return
            T(18, 26, (o.get("city") or "Your city").upper(), F(12, "bold"), k["mu"]); T(18, 78, "⛅", E(50), k["tx"]); T(100, 76, "31°", (FUI if MONO else "Segoe UI Light", -max(8, round(56 * s))), k["tx"]); T(100, 116, "Partly cloudy", F(16), k["mu"])
            T(18, 142, f"Feels like 36{u} · H 33{u} L 25{u}", F(14), k["mu"]); T(18, 165, "💧 20% rain · 💨 10 km/h · 💦 70%", F(14), k["mu"]); yy = 188
            if o.get("sun"): T(18, yy, "🌅 06:12 · 🌇 17:31", F(14), k["mu"]); yy += 23
            if o.get("days"):
                c.create_line(x + 18 * s, y + (yy + 6) * s, x + cw - 18 * s, y + (yy + 6) * s, fill=k["s2"])
                for i, (d, ic, hi, lo) in enumerate((("Sun", "🌧️", 31, 24), ("Mon", "☁️", 32, 25), ("Tue", "☀️", 33, 25))):
                    cxx = 18 + (364 / 3) * (i + .5); T(cxx, yy + 26, d, F(13), k["mu"], "center"); T(cxx, yy + 54, ic, E(26), k["tx"], "center"); T(cxx, yy + 82, f"{hi}{u} {lo}{u}", F(13), k["tx"], "center")
        elif t == "phonebat":
            T(18, 45, "📱", E(34), k["tx"]); T(66, 36, "87%", (FUI if MONO else "Segoe UI Light", -max(8, round(30 * s))), k["tx"]); T(66, 66, "⚡ CHARGING", F(11, "bold"), k["mu"])
            x1, x2, yy = x + 170 * s, x + 238 * s, y + 45 * s; c.create_line(x1, yy, x2, yy, fill=k["s2"], width=max(3, 12 * s), capstyle="round"); c.create_line(x1, yy, x1 + (x2 - x1) * .87, yy, fill=k["ac"], width=max(3, 12 * s), capstyle="round")
        elif t == "worldclock":
            zs = [z.strip() for z in str(o.get("zones") or "London=Europe/London, New York=America/New_York, Tokyo=Asia/Tokyo").split(",") if z.strip()][:5]
            for i, z in enumerate(zs):
                yy = 18 + 49 * i + 24; name = z.split("=")[0].strip() if "=" in z else z.split("/")[-1].replace("_", " ")
                T(18, yy, name, F(15), k["mu"]); T(342, yy, "12:15", (FUI if MONO else "Segoe UI Light", -max(8, round(28 * s))), k["tx"], "e")
                if i: c.create_line(x + 18 * s, y + (yy - 24) * s, x + cw - 18 * s, y + (yy - 24) * s, fill=k["s2"])
        elif t == "countdown":
            T(180, 52, "24", (FUI if MONO else "Segoe UI Light", -max(8, round(64 * s))), k["tx"], "center"); T(180, 98, f"days until {o.get('label') or 'the big day'}", F(16), k["mu"], "center")
        elif t == "calendar":
            import calendar as cal
            n = time.localtime(); mon = o.get("mon", True) is not False; cal.setfirstweekday(0 if mon else 6)
            T(170, 28, time.strftime("%B %Y"), F(15, "bold"), k["tx"], "center")
            for i, d in enumerate("MTWTFSS" if mon else "SMTWTFS"): T(18 + 304 / 7 * (i + .5), 56, d, F(11, "bold"), k["mu"], "center")
            for r, week in enumerate(cal.monthcalendar(n.tm_year, n.tm_mon)):
                for i, d in enumerate(week):
                    if not d: continue
                    cxx, cyy = 18 + 304 / 7 * (i + .5), 84 + 28 * r
                    if d == n.tm_mday: c.create_oval(x + (cxx - 12) * s, y + (cyy - 12) * s, x + (cxx + 12) * s, y + (cyy + 12) * s, fill=k["ac"], outline="")
                    T(cxx, cyy, str(d), F(13, "bold" if d == n.tm_mday else "normal"), k["bg"] if d == n.tm_mday else k["tx"], "center")
        elif t == "notif":
            T(18, 28, "🔔 NOTIFICATIONS · 3", F(12, "bold"), k["mu"])
            for i, (ic, app, ti, tx) in enumerate((("📸", "Instagram", "alice", "hey are you there?"), ("✉️", "Gmail", "Boss", "Report due today"), ("💬", "Messenger", "Mom", "Call me"))[:min(int(o.get("max") or 3), 3)]):
                yy = 60 + 73 * i
                if i: c.create_line(x + 18 * s, y + yy * s, x + cw - 18 * s, y + yy * s, fill=k["s2"])
                self.rr(x + 18 * s, y + (yy + 14) * s, x + 56 * s, y + (yy + 52) * s, 12 * s, fill=k["s2"], outline=""); T(37, yy + 33, ic, E(22), k["tx"], "center")
                T(68, yy + 21, app.upper(), F(11, "bold"), k["mu"]); T(68, yy + 39, ti, F(15, "bold"), k["tx"]); T(68, yy + 58, "New message" if o.get("hide") else tx, F(14), k["mu"])

    def stats(self, o, x, y, cw, h, k):
        c, st = self.cv, o.get("style", "bars"); self.rr(x, y, x + cw, y + h, 14 * self.z, fill=k["s1"], outline="")
        keys = [n for n, lab in (("cpu", "CPU"), ("ram", "RAM"), ("disk", "Disk"), ("bat", "Battery")) if (o.get(n) is True if n == "bat" else o.get(n, True) is not False)]
        val = {"cpu": 37, "ram": 62, "disk": 48, "bat": 81}; lab = {"cpu": "CPU", "ram": "RAM", "disk": "Disk", "bat": "Battery"}
        if not keys: return
        if st == "rings":
            n = len(keys); step = cw / n
            for i, n_ in enumerate(keys):
                cx, cy, r = x + step * (i + .5), y + h / 2 - 8 * self.z, 25 * self.z
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=k["s2"], width=4)
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-360 * val[n_] / 100, style="arc", outline=k["ac"], width=4)
                c.create_text(cx, cy, text=f"{val[n_]}%", fill=k["tx"], font=self.fz(FUI, pt(9), "bold")); c.create_text(cx, cy + r + 12 * self.z, text=lab[n_], fill=k["mu"], font=self.fz(FUI, pt(7), "bold"))
        elif st == "compact":
            step = cw / len(keys)
            for i, n_ in enumerate(keys):
                c.create_text(x + step * (i + .5), y + h / 2 - 6 * self.z, text=f"{val[n_]}%", fill=k["tx"], font=self.fz("Segoe UI Light", 20)); c.create_text(x + step * (i + .5), y + h / 2 + 18 * self.z, text=lab[n_], fill=k["mu"], font=self.fz(FUI, pt(7), "bold"))
        else:
            rh = (h - 16 * self.z) / len(keys)
            for i, n_ in enumerate(keys):
                yy = y + 8 * self.z + rh * (i + .5); c.create_text(x + 12 * self.z, yy, text=lab[n_], anchor="w", fill=k["mu"], font=self.fz(FUI, pt(8), "bold")); x1, x2 = x + 62 * self.z, x + cw - 40 * self.z
                if st == "spark":
                    import math; pts = []
                    for j in range(24): pts += [x1 + (x2 - x1) * j / 23, yy + 6 * self.z - (val[n_] / 100 * 12 + 4 * math.sin(j / 3 + i)) * self.z]
                    c.create_line(*pts, fill=k["ac"], width=2, smooth=True)
                else:
                    c.create_line(x1, yy, x2, yy, fill=k["s2"], width=7, capstyle="round"); c.create_line(x1, yy, x1 + (x2 - x1) * val[n_] / 100, yy, fill=k["ac"], width=7, capstyle="round")
                c.create_text(x + cw - 10 * self.z, yy, text=f"{val[n_]}%", anchor="e", fill=k["mu"], font=self.fz(FUI, pt(8)))

    def music(self, st, x, y, cw, h, k):
        c, z = self.cv, self.z; self.rr(x, y, x + cw, y + h, 14 * z, fill=k["s1"], outline="")
        if st == "big":
            s = 100 * z; self.rr(x + cw / 2 - s / 2, y + 10 * z, x + cw / 2 + s / 2, y + 10 * z + s, 12 * z, fill=k["s2"], outline="")
            c.create_text(x + cw / 2, y + 126 * z, text="Midnight City", fill=k["tx"], font=self.fz(FUI, pt(11), "bold")); c.create_text(x + cw / 2, y + 144 * z, text="M83", fill=k["mu"], font=self.fz(FUI, pt(9)))
            yy = y + h - 14 * z
        else:
            s = (28 if st == "compact" else 48) * z; self.rr(x + 10 * z, y + 10 * z, x + 10 * z + s, y + 10 * z + s, 8 * z, fill=k["s2"], outline="")
            c.create_text(x + 22 * z + s, y + 18 * z, text="Midnight City", anchor="w", fill=k["tx"], font=self.fz(FUI, 10 if st == "card" else 9, "bold")); c.create_text(x + 22 * z + s, y + 34 * z, text="M83", anchor="w", fill=k["mu"], font=self.fz(FUI, pt(8)))
            yy = y + h - 12 * z
        c.create_line(x + 10 * z, yy, x + cw - 10 * z, yy, fill=k["s2"], width=3); c.create_line(x + 10 * z, yy, x + 10 * z + (cw - 20 * z) * .3, yy, fill=k["ac"], width=3)

# ------------------------------------------------------------------ appearance (shared with the phone)
class AppearanceTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        import sync_api, widgets_api
        self.sa, self.wa = sync_api, widgets_api
        try: self.pal = json.loads((ROOT / "palettes.json").read_text(encoding="utf-8"))
        except Exception: self.pal = {"midnight": ["Midnight", "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"]}
        self.names = {v[0]: k for k, v in self.pal.items() if k not in newlook.COLOURS}
        self.v = {"theme": tk.StringVar(), "accent": tk.StringVar(), "art": tk.BooleanVar(), "style": tk.StringVar(), "idle": tk.StringVar(), "hap": tk.BooleanVar(), "hms": tk.StringVar(), "lead": tk.StringVar()}
        area = ScrollArea(self); area.pack(fill="both", expand=True, padx=(18, 4), pady=(16, 12)); outer = area.body
        outer.columnconfigure(0, weight=1); left = ttk.Frame(outer); left.grid(row=0, column=0, sticky="new"); right = ttk.Frame(outer); right.grid(row=0, column=1, sticky="ne", padx=(14, 0))
        def group(title, note=""):
            o, i = card(left, title, note); o.pack(fill="x", pady=(0, 14)); i.columnconfigure(0, weight=1); g = ttk.Frame(i, style="Card.TFrame"); g.pack(fill="x"); g.columnconfigure(0, weight=1); return g
        def row(g, t, w):
            n = g.grid_size()[1]; ttk.Label(g, text=t, style="Card.TLabel").grid(row=n, column=0, sticky="w", pady=6); w.grid(row=n, column=1, sticky="e", padx=(12, 0), pady=6)
        def tick(g, t, var, fn): Chk(g, text=t, variable=var, command=fn).grid(row=g.grid_size()[1], column=0, columnspan=2, sticky="w", pady=6)
        if MONO:
            g = group("New look", "The phone and this window change together. Your old look is kept as Classic."); f = ttk.Frame(g, style="Card.TFrame"); f.grid(row=0, column=0, sticky="w")
            for t, k in (("Dark", "monodark"), ("Light", "mono"), ("Classic look", "")): Btn(f, text=t, style="Accent.TButton" if k == MONO else "TButton", command=lambda k=k: newlook.switch(k)).pack(side="left", padx=(0, 8))
        g = group("Colours", "")
        if MONO: self.gcol = g.master.master      # colours belong to Classic: made, but not shown
        th = Cmb(g, textvariable=self.v["theme"], values=list(self.names), state="readonly", width=18)
        th.bind("<<ComboboxSelected>>", lambda e: self.set({"theme": self.names[self.v["theme"].get()], "accent": None})); row(g, "Theme", th)
        self.cv = tk.Canvas(g, width=300, height=44, bg=S1, highlightthickness=0); self.cv.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 8))
        af = ttk.Frame(g, style="Card.TFrame"); Ent(af, textvariable=self.v["accent"], width=9).pack(side="left")
        Btn(af, text="Pick…", command=self.pick).pack(side="left", padx=6); Btn(af, text="Theme's own", command=lambda: self.set({"accent": None})).pack(side="left"); row(g, "Accent", af)
        tick(g, "Accent follows the album cover (Music page)", self.v["art"], lambda: self.set({"artAccent": bool(self.v["art"].get())}))
        Btn(g, text="Reopen this window with the new colours", command=lambda: reopen_studio(self.winfo_toplevel())).grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        if MONO: self.gcol.pack_forget()
        g = group("Phone")
        tick(g, "Vibrate when a button is pressed", self.v["hap"], lambda: self.set({"haptics": bool(self.v["hap"].get())}))
        hm = Cmb(g, textvariable=self.v["hms"], values=["Light", "Medium", "Strong"], state="readonly", width=12)
        hm.bind("<<ComboboxSelected>>", lambda e: self.set({"hapticMs": {"Light": 8, "Medium": 14, "Strong": 26}[self.v["hms"].get()]})); row(g, "Vibration strength", hm)
        ii = Spn(g, from_=0, to=3600, width=8, textvariable=self.v["idle"], command=self.idle); ii.bind("<Return>", lambda e: self.idle()); row(g, "Idle after (seconds, 0 = never)" if MONO else "Idle screen after (seconds, 0 = never)", ii)
        g = group("Lyrics")
        ls = Cmb(g, textvariable=self.v["style"], values=["auto", "flow", "stage"], state="readonly", width=12)
        ls.bind("<<ComboboxSelected>>", lambda e: self.set({"lyricStyle": self.v["style"].get()})); row(g, "Style (auto: big on choruses)" if MONO else "Style (auto = full screen on choruses)", ls)
        ld = Spn(g, from_=-2.0, to=2.0, increment=0.05, width=8, textvariable=self.v["lead"], format="%.2f", command=self.lead); ld.bind("<Return>", lambda e: self.lead())
        row(g, "Timing trim (seconds)", ld)
        ttk.Label(g, text="The extra delay of Bluetooth speakers is added by itself.", style="CardMuted.TLabel", font=(FUI, pt(9))).grid(row=g.grid_size()[1], column=0, columnspan=2, sticky="w")
        g = group("This window")
        self.v["login"] = tk.BooleanVar(value=self.sa.read().get("studioLogin", False)); tick(g, "Open it every time Windows starts", self.v["login"], self.login)
        self.v["min"] = tk.BooleanVar(value=MIN); MONO or tick(g, "Calm colours (untick for the colourful ones; it reopens)", self.v["min"], self.minimal)
        self.v["move"] = tk.BooleanVar(value=MOVE[0]); tick(g, "Animations", self.v["move"], self.motion)
        self.wall_ui(ttk.Frame(right, style="Panel.TFrame"))
        self.mt = 0; self.load(); self.after(2000, self.watch)

    def wall_ui(self, card):
        card.pack(anchor="n")
        inner = ttk.Frame(card, style="Card.TFrame"); inner.pack(padx=18, pady=16)
        ttk.Label(inner, text="Wallpaper", style="H.TLabel").pack(anchor="w")
        ttk.Label(inner, text="Shown behind the deck, files, TV remote and idle screens.", style="CardMuted.TLabel", wraplength=270, justify="left").pack(anchor="w", pady=(2, 10))
        self.wc = tk.Canvas(inner, width=270, height=118, bg=S1, highlightthickness=0); self.wc.pack()
        bf = ttk.Frame(inner, style="Card.TFrame"); bf.pack(fill="x", pady=10)
        Btn(bf, text="Choose image…", style="Accent.TButton", command=self.choose_wall).pack(side="left", expand=True, fill="x")
        Btn(bf, text="Remove", command=self.clear_wall).pack(side="left", padx=(6, 0))
        self.wd, self.wb = tk.IntVar(value=45), tk.IntVar(value=0)
        for t, var, hi, key in (("Darken", self.wd, 80, "wallDim"), ("Blur", self.wb, 20, "wallBlur")):
            ttk.Label(inner, text=t, style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))
            sc = Scl(inner, from_=0, to=hi, variable=var, length=270); sc.pack(fill="x")
            sc.bind("<ButtonRelease-1>", lambda e, v=var, k=key: self.set({k: int(float(v.get()))}))
        self.wphoto = None

    def choose_wall(self):
        p = filedialog.askopenfilename(parent=self, title="Choose a wallpaper", filetypes=[("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")])
        if not p: return
        try:
            import media_api
            self.set({"wallpaper": media_api.save_wall(p)})
        except Exception as e: messagebox.showerror("DECK", f"Couldn't use that image:\n{e}", parent=self)

    def clear_wall(self):
        import media_api
        media_api.clear_wall(); self.set({"wallpaper": ""})

    def draw_wall(self, s):
        c = self.wc; c.delete("all"); rrect(c, 0, 0, 269, 117, 14, fill=BG)
        f = DATA / "wallpapers" / s.get("wallpaper", "")
        if s.get("wallpaper") and f.is_file():
            try:
                from PIL import Image, ImageTk, ImageOps, ImageEnhance
                im = ImageOps.fit(Image.open(f).convert("RGB"), (270, 118))
                im = ImageEnhance.Brightness(im).enhance(1 - int(s.get("wallDim", 45)) / 100)
                self.wphoto = ImageTk.PhotoImage(im); c.create_image(0, 0, image=self.wphoto, anchor="nw"); return
            except Exception: pass
        c.create_text(135, 59, text="No wallpaper", fill=MU)

    def login(self):
        on = bool(self.v["login"].get())
        try: paths.studio_login(on); self.sa.update({"studioLogin": on})
        except Exception as e: messagebox.showerror("PhoneDeck", f"Could not change it: {e}"); self.v["login"].set(not on)

    def motion(self):
        MOVE[0] = bool(self.v["move"].get())
        try: MOVE_FLAG.write_text("on" if MOVE[0] else "off")
        except OSError as e: messagebox.showerror("DECK", f"Couldn't save it:\n{e}", parent=self)

    def minimal(self):
        try:
            UI_FLAG.write_text("minimal" if self.v["min"].get() else "classic")
        except OSError as e: return messagebox.showerror("DECK", f"Couldn't save the look:\n{e}", parent=self)
        reopen_studio(self.winfo_toplevel())

    def lead(self):
        try: self.set({"lyricLead": max(-2.0, min(2.0, round(float(self.v["lead"].get()) * 20) / 20))})
        except ValueError: pass

    def set(self, patch):
        try: self.sa.update(patch)
        except Exception as e: messagebox.showerror("DECK", str(e))
        self.load()

    def pick(self):
        c = colorchooser.askcolor(color=self.v["accent"].get() or None, parent=self)[1]
        if c: self.set({"accent": c})

    def idle(self):
        try:
            n = max(0, int(self.v["idle"].get()))
            w = json.loads(self.wa.W.read_text(encoding="utf-8")) if self.wa.W.exists() else json.loads(json.dumps(self.wa.DEFAULT))
            w["idle_seconds"] = n; self.wa.W.write_text(json.dumps(w, indent=1), encoding="utf-8")
        except Exception: pass

    def load(self):
        s = self.sa.read(); key = s["theme"] if s["theme"] in self.pal else next(iter(self.pal))
        self.v["theme"].set(self.pal[key][0]); self.v["accent"].set(s.get("accent") or "")
        self.v["art"].set(bool(s["artAccent"])); self.v["style"].set(s["lyricStyle"]); self.v["lead"].set(f'{float(s.get("lyricLead", 0.1)):.2f}')
        self.v["hap"].set(bool(s["haptics"])); self.v["hms"].set({8: "Light", 14: "Medium", 26: "Strong"}.get(s["hapticMs"], "Medium"))
        try: self.v["idle"].set(str(json.loads(self.wa.W.read_text(encoding="utf-8")).get("idle_seconds", 60)))
        except Exception: self.v["idle"].set("60")
        self.wd.set(int(s.get("wallDim", 45))); self.wb.set(int(s.get("wallBlur", 0))); self.draw_wall(s)
        p = self.pal[key]; self.cv.delete("all")
        for i, c in enumerate((p[1], p[2], p[3], p[4], s.get("accent") or p[6])):
            rrect(self.cv, i * 58 + 1, 1, i * 58 + 51, 42, 12, fill=c, outline=S3)
        try: self.mt = self.sa.SET.stat().st_mtime
        except OSError: pass

    def watch(self):
        try:
            if self.sa.SET.stat().st_mtime != self.mt: self.load()
        except OSError: pass
        self.after(2000, self.watch)

# ------------------------------------------------------------------ app
def _px(w, h, fn):
    im = tk.PhotoImage(width=w, height=h)
    for y in range(h):
        im.put("{" + " ".join(fn(x, y) for x in range(w)) + "}", to=(0, y))
    return im
def _cov(x, y, inside):   # 4x4 supersample: smooth edges on a plain PhotoImage
    return sum(inside(x + (i + .5) / 4, y + (j + .5) / 4) for i in range(4) for j in range(4)) / 16
def rrect(c, x1, y1, x2, y2, r, **kw):   # rounded rectangle on a canvas
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)
def _rgba(w, h, fn):   # a small picture with soft, see-through edges (fn gives colour and 0..1 opacity), so it looks right on any surface
    return _png([b"".join(bytes.fromhex(c[1:]) + bytes([round(max(0, min(1, a)) * 255)]) for c, a in (fn(x, y) for x in range(w))) for y in range(h)], w, h)
def _png(rows, w, h):
    import base64, struct, zlib
    raw = b"".join(b"\0" + r for r in rows)
    ch = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return tk.PhotoImage(data=base64.b64encode(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw, 1)) + ch(b"IEND", b"")))
def _in(a, b, r, lo, hi):   # inside a rounded square from lo to hi
    cx, cy = min(max(a, lo + r), hi - r), min(max(b, lo + r), hi - r); return (a - cx) ** 2 + (b - cy) ** 2 <= r * r
def btn_img(fill, edge, r=9, n=24, line=1, W=0, H=0, on=None):
    """One picture that buttons, fields and cards are stretched from: the four corners stay, the middle repeats. Windows paints every repeat as a separate picture, so the middle is
    made W x H big: a card is a handful of pieces, not twenty thousand. on: the colour behind it, for a picture without see-through edges (much quicker to paint)."""
    seen = {}
    def px(x, y):      # the eight parts of a corner picture mirror each other: each is worked out once
        k = tuple(sorted((min(x, n - 1 - x), min(y, n - 1 - y))))
        if k not in seen: seen[k] = px1(*k)
        return seen[k]
    def px1(x, y):
        o = _cov(x, y, lambda a, b: _in(a, b, r, 0, n)); i = _cov(x, y, lambda a, b: _in(a, b, r - line, line, n - line)); c = _mix(edge, fill, i / o if o else 0); return (_mix(on, c, o), 1) if on else (c, o)
    m = n // 2; R = []
    for y in range(n):
        q = [bytes.fromhex(c[1:]) + bytes([round(max(0, min(1, a)) * 255)]) for c, a in (px(x, y) for x in range(n))]; R.append(b"".join(q[:m]) + q[m] * W + b"".join(q[m:]))
    return _png(R[:m] + [R[m]] * H + R[m:], n + W, n + H)


class Shell(tk.Frame):
    """One quiet window: the pages on the left, the open page with its title on the right. Pages are built the first time they are opened (or while you are idle), so it starts fast."""
    TITLES = {"deck": ("Deck layout", "Arrange the buttons on your phone"), "idle": ("Idle screen", "Widgets the phone shows when you are away"),
              "live": ("Live phone", "See and steer what the phone shows right now"), "files": ("Phone files", "Browse, send and fetch files on the phone"),
              "conv": ("Convert", "Turn a file on this PC into another type. The original is kept"),
              "feat": ("Features", "Plugins and add-ons. Drag a file into this window to install it"), "logos": ("Logos", "The app logos used on your buttons"),
              "backup": ("Backup", "Save your whole setup or move it to another PC"), "look": ("Appearance", "Theme, accent and lyric style, shared with the phone"),
              "git": ("GitHub", "Send your changes to your repository, and new versions to everyone"), "guard": ("Guard", "Watches this PC for viruses, together with Windows Defender"), "diag": ("Diagnose", "Check that everything is connected and working"), "upd": ("Updates", "The version you have, and what is new")}
    def __init__(self, root, items):
        super().__init__(root, bg=BG0)
        self.pages, self.rows, self.fac, self.cur, self.order, self.hov = {}, {}, {}, None, [], None
        self.busy, self.half = time.monotonic(), None
        for ev in ("<ButtonPress>", "<KeyPress>", "<ButtonRelease>"): root.bind_all(ev, lambda e: setattr(self, "busy", time.monotonic()), add="+")
        self.nv = c = tk.Canvas(self, bg=BG0, width=212, highlightthickness=0); c.pack(side="left", fill="y")
        self.main = tk.Canvas(self, bg=BG0, highlightthickness=0); self.main.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.main, bg=BG); self.mw = self.main.create_window(6, 90, window=self.inner, anchor="nw"); self.main.bind("<Configure>", self._main_cfg)
        # the mark: a deck of four keys, one of them lit
        for n, (qx, qy) in enumerate(((1, 1), (12, 1), (12, 12), (1, 12))): rrect(c, 22 + qx, 27 + qy, 31 + qx, 36 + qy, 4, fill=AC if n == 1 else _mix(BG0, TX, .5), tags=f"k{n}")
        c.create_text(54, 38, text="DECK", anchor="w", fill=TX, font=("Segoe UI Semibold", 13)); y = 72
        self.pill = c.create_image(12, -60, anchor="nw", image=self._pill()); self.bar = rrect(c, 12, -40, 15, -22, 1.5, fill=AC); self.by = None
        for key, label, ic, fac in items:
            if label is None:
                if self.order: y += 20
                continue
            self.fac[key] = fac; self.order.append(key)
            h = rrect(c, 12, y, 202, y + 40, 11, fill=BG0, state="hidden"); c.tag_lower(h); im = icon(key, 20, _mix(BG0, TX, .72))
            i = c.create_image(34, y + 20, image=im) if im else c.create_text(34, y + 20, text=ic, font=("Segoe UI Symbol", 11)); t = c.create_text(56, y + 20, text=label, anchor="w", font=(FUI, pt(10)))
            self.rows[key] = [y, h, i, t, 0.0, 0.0, bool(im)]; self.paint(key); y += 42      # top, hover plate, icon, text, how much it is chosen, how much the pointer is on it
        if newlook.ready():      # the way to the New look: at the bottom, above the version
            self.nl = [c.create_image(12, -90, anchor="nw", image=newlook.plate(190, 42, 11, AC), tags="nl"), c.create_image(62, -90, image=newlook.icon("sparkles", 18, ON_AC), tags="nl"), c.create_text(79, -90, text="New look", anchor="w", fill=ON_AC, font=semi(10), tags="nl")]
            c.tag_bind("nl", "<Button-1>", lambda e: newlook.switch("monodark", e)); c.tag_bind("nl", "<Enter>", lambda e: (c.configure(cursor="hand2"), c.itemconfigure(self.nl[0], image=newlook.plate(190, 42, 11, _mix(AC, "#ffffff", .18))))); c.tag_bind("nl", "<Leave>", lambda e: (c.configure(cursor=""), c.itemconfigure(self.nl[0], image=newlook.plate(190, 42, 11, AC))))
        import updater
        self.ver = c.create_text(24, -40, anchor="sw", text="Version " + updater.VERSION, fill=_mix(BG0, TX, .5), font=(FUI, pt(9))); self.low = y      # the version, bottom left: opens Updates
        c.bind("<Configure>", lambda e: self.low_end(e.height)); c.tag_bind(self.ver, "<Button-1>", lambda e: self.go("upd"))
        c.tag_bind(self.ver, "<Enter>", lambda e: c.configure(cursor="hand2")); c.tag_bind(self.ver, "<Leave>", lambda e: c.configure(cursor=""))
        c.bind("<Motion>", lambda e: self._hover(self.at(e))); c.bind("<Leave>", lambda e: self._hover(None)); c.bind("<Button-1>", lambda e: self.at(e) and self.go(self.at(e)))
        for i, k in enumerate(self.order[:9], 1): root.bind(f"<Control-Key-{i}>", lambda e, k=k: self.go(k))
        m = self.main; self.lights = self._lights(); self.li = [m.create_image(-900, 0, anchor="n", image=im) for im in self.lights]; self.lx = None; self.tx = [m.create_text(38, 22, anchor="nw", font=("Segoe UI Semibold", 19)), m.create_text(38, 60, anchor="nw", font=(FUI, pt(10)))]
        self.body = tk.Frame(self.inner, bg=BG); self.body.pack(fill="both", expand=True, padx=14, pady=(0, 6)); self.after(1500, self.drift)

    def low_end(self, H):
        c = self.nv; two = hasattr(self, "nl"); v = H - (96 if two else 40) > self.low; c.coords(self.ver, 24, H - 16 if v else -40)      # no room for the version: Updates is in the list anyway
        if two: y = H - (92 if v else 52); [c.coords(i, x, y + d) for i, x, d in zip(self.nl, (12, 62, 79), (0, 21, 21))]

    def look_for_update(self):
        """Ask once per window whether there is a newer version, and say so next to the version number. Nothing is downloaded."""
        import updater
        if not updater.installed(): return
        def work():
            try: d = updater.check()
            except Exception: return      # no internet: the Updates page tells it when you press the button
            if d["new"]: self.after(0, lambda: self.nv.itemconfigure(self.ver, text=f"Update to {d['version']}", fill=AC, font=FB))
        threading.Thread(target=work, daemon=True).start()

    def _pill(self):
        """The plate behind the open page's name: a touch of the accent that fades out to the right."""
        try:
            from PIL import Image, ImageDraw, ImageTk
            A, B = ([int(q[i:i + 2], 16) for i in (1, 3, 5)] for q in (_mix(BG0, AC, .3), _mix(BG0, TX, .07))); g = Image.new("RGB", (190, 1)); g.putdata([tuple(round(A[j] + (B[j] - A[j]) * i / 189) for j in range(3)) for i in range(190)]); g = g.resize((190, 40))
            m = Image.new("L", (760, 160), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, 759, 159), 32, fill=255); g.putalpha(m.resize((190, 40), Image.LANCZOS)); self.pim = ImageTk.PhotoImage(g)
        except Exception: self.pim = btn_img(_mix(BG0, TX, .11), _mix(BG0, TX, .11), 8, 40, 1, 150, 0)
        return self.pim
    def _lights(self):
        """Two soft lights behind the page title, in the accent and the colour next to it."""
        try:
            import colorsys
            from PIL import Image, ImageTk
            v = colorsys.rgb_to_hls(*(int(AC[i:i + 2], 16) / 255 for i in (1, 3, 5))); two = "#%02x%02x%02x" % tuple(round(q * 255) for q in colorsys.hls_to_rgb((v[0] + .13) % 1, v[1], v[2])); r = []
            for col, w, a in ((AC, 820, 96), (two, 640, 84)):
                m = Image.radial_gradient("L").crop((0, 128, 256, 256)).resize((w, 90), Image.BICUBIC).point(lambda q: int(max(0, 1 - q / 178) ** 1.4 * a)); im = Image.new("RGBA", m.size, col); im.putalpha(m); r.append(ImageTk.PhotoImage(im))
            return r
        except Exception: return []

    def _main_cfg(self, e):      # the page is one sheet: only its top left corner is round
        c = self.main; c.delete("bg"); rrect(c, 0, 0, e.width + 40, e.height + 40, 16, fill=BG, tags="bg"); c.tag_lower("bg")
        c.itemconfigure(self.mw, width=max(200, e.width - 12), height=max(100, e.height - 92)); still(self, "light"); self.lx = self.home(); self.shine()
    def home(self):      # where the lights belong: further right for every page further down
        w = self.main.winfo_width(); lo = 450; return lo + max(0, w - 180 - lo) * (self.order.index(self.cur) if self.cur in self.order else 0) / max(1, len(self.order) - 1)
    def shine(self):
        import math
        if self.lx is None: return
        t = time.monotonic() if MOVE[0] else 0
        for i, it in enumerate(self.li): self.main.coords(it, self.lx + (0, 190)[i] + (46, -70)[i] * math.sin(t / (3.1, 4.3)[i]), 0)
    def drift(self):      # the lights wander slowly, only while you are using the window
        on = False
        try: on = MOVE[0] and self.winfo_viewable() and self.focus_displayof() is not None
        except (KeyError, tk.TclError): pass
        if on and "light" not in self.__dict__.get("_an", {}): self.shine()
        self.after(66 if on else 600, self.drift)
    def at(self, e): return next((k for k, r in self.rows.items() if r[0] <= e.y < r[0] + 41 and 8 <= e.x <= 206), None)
    def _hover(self, k):
        if k == self.hov: return
        self.hov = k; self.nv.configure(cursor="hand2" if k else ""); self.fade()

    def paint(self, k):
        c = self.nv; y, h, i, t, on, hv, pic = self.rows[k]; fg = _mix(BG0, TX, .72 + .28 * max(on, hv)); ac = _mix(fg, AC, on)
        c.itemconfigure(h, state="normal" if hv > .02 and on < .5 else "hidden", fill=_mix(BG0, TX, .06 * hv)); c.itemconfigure(t, fill=fg, font=FB if on > .5 else (FUI, pt(10))); c.itemconfigure(i, **({"image": icon(k, 20, ac)} if pic else {"fill": ac}))
        c.coords(t, 56 + 3 * max(hv, on), y + 20)

    def fade(self):      # every name moves from how it looks now to how it should look
        old = {k: (r[4], r[5]) for k, r in self.rows.items()}; to = {k: (float(k == self.cur), float(k == self.hov)) for k in self.rows}; ks = [k for k in old if old[k] != to[k]]
        def step(p):
            p = round(p * 6) / 6      # six shades are enough, and their icons are drawn only once
            for k in ks:
                r = self.rows[k]; v = [a + (b - a) * p for a, b in zip(old[k], to[k])]
                if r[4:6] != v: r[4:6] = v; self.paint(k)
        anim(self, "fade", 170, step)

    def show(self, k, old):
        """The motion of a page change: the plate glides to the new name, the title comes in, the light moves on, the page rises into place."""
        c, m = self.nv, self.main; y1 = self.rows[k][0]; y0 = self.by if self.by is not None else y1; self.fade(); G = _mix(BG0, TX, .5)
        def bar(a, b): c.coords(self.bar, 13.5, a, 13.5, a, 15, a, 15, a + 1.5, 15, b - 1.5, 15, b, 13.5, b, 13.5, b, 12, b, 12, b - 1.5, 12, a + 1.5, 12, a)
        def step(p):
            self.by = y = y0 + (y1 - y0) * p; c.coords(self.pill, 12, round(y)); q = p * p; a, b = y0 + (y1 - y0) * p, y0 + (y1 - y0) * q; bar(min(a, b) + 11, max(a, b) + 29)
        anim(self, "pill", 260, step)
        t, sb = self.TITLES.get(k, (k.title(), "")); m.itemconfigure(self.tx[0], text=t); m.itemconfigure(self.tx[1], text=sb)
        def title(p):
            q = max(0, p * 1.25 - .25); m.coords(self.tx[0], 38 + round(22 * (1 - p)), 22); m.coords(self.tx[1], 38 + round(30 * (1 - q)), 60); m.itemconfigure(self.tx[0], fill=_mix(BG, TX, .2 + .8 * p)); m.itemconfigure(self.tx[1], fill=_mix(BG, MU, .2 + .8 * q))
        anim(self, "title", 300, title)
        if old and old != k:
            x0, x1 = self.lx if self.lx is not None else self.home(), self.home()
            def light(p): self.lx = x0 + (x1 - x0) * p; self.shine()
            anim(self, "light", 620, light); anim(self, "page", 230, lambda p: m.coords(self.mw, 6, 90 + round(26 * (1 - p))))
            def keys(p):      # the lit key runs once around the mark
                z = (1 + 4 * p) % 4
                for n in range(4): d = abs(z - n); c.itemconfigure(f"k{n}", fill=_mix(AC, G, min(1, min(d, 4 - d))))
            anim(self, "keys", 620, keys)

    def build(self, k):
        try: self.pages[k] = self.fac[k](self.body)
        except Exception:      # a page that fails to build used to leave the busy cursor forever: show what went wrong instead
            import traceback; tb = traceback.format_exc()
            try: (ROOT / "studio-error.log").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n") + tb, encoding="utf-8")
            except OSError: pass
            f = ttk.Frame(self.body); ttk.Label(f, text="This page could not open. Please send this text (also saved in studio-error.log):\n\n" + tb[-1400:], wraplength=720, justify="left").pack(anchor="w", padx=24, pady=24)
            self.pages[k] = f

    def ready(self):
        """Makes the pages you have not opened yet, one at a time and only while you are not clicking or typing, so the first click on a tab is as quick as the second."""
        if time.monotonic() - self.busy < .8: return self.after(300, self.ready)
        if self.half:      # second step: lay it out outside the window, at the size it will have
            k, self.half = self.half, None; f = self.pages[k]
            if k != self.cur and not f.winfo_manager():
                w, h = max(200, self.body.winfo_width()), max(100, self.body.winfo_height()); f.place(x=-w - 400, y=0, width=w, height=h); self.update_idletasks(); f.place_forget()
        else:
            k = next((k for k in self.order if k not in self.pages), None)
            if not k: return
            self.build(k); self.half = k
        self.after(120, self.ready)

    def go(self, k):
        old = self.cur; self.busy = time.monotonic()
        if k not in self.pages:
            self.config(cursor="watch"); self.update_idletasks()
            try: self.build(k)
            finally: self.config(cursor="")
        if old and old != k: self.pages[old].pack_forget()
        self.cur = k; p = self.pages[k]
        if old != k and hasattr(p, "arrive"): p.arrive()
        p.pack(fill="both", expand=True); self.show(k, old)
        return self.pages[k]

def style_new(st, root):
    """The new look: rounded buttons, fields and cards drawn once at start, one accent, quiet edges."""
    keep = st._pd = []; root._pds = getattr(root, "_pds", []) + [keep]; rb, nb, eb = (9, 28, 12) if MONO else (7, 26, 11); root.option_add("*Font", "{%s} %d" % (FUI, pt(10)))
    def pic(im): keep.append(im); return im
    surf = (("", BG), ("Card.", S1), ("Sel.", SEL)); hi, lo = (_mix(AC, BG, .14), _mix(AC, BG, .26)) if MONO else (_mix(AC, "#ffffff", .16), _mix(AC, "#000000", .12)); off = _mix(MU, S1, .45)
    # cards
    st.element_create("card_pd", "image", pic(btn_img(S1, S1, 18, 46, 1, 1100, 800, BG) if MONO else btn_img(S1, EDGE, 12, 40, 1, 1100, 800, BG)), border="20" if MONO else "17", width="40", height="40", padding="1", sticky="nswe"); st.layout("Panel.TFrame", [("card_pd", {"sticky": "nswe"})]); st.configure("Panel.TFrame", background=BG)
    st.configure("H.TLabel", font=("Segoe UI Semibold", 11)); st.configure("Sel.TFrame", background=SEL); st.configure("Sel.TLabel", background=SEL, foreground=TX)
    # buttons
    red = _mix(S2, ROSE, .22)
    for nm, (n_, h_, p_, fg) in {"TButton": (S2, S3, _mix(S3, TX, .10), TX), "Accent.TButton": (AC, hi, lo, ON_AC), "Danger.TButton": (S2, red, _mix(S2, ROSE, .32), ROSE), **({"Ghost.TButton": (BG, S1, S2, MU)} if MONO else {})}.items():
        el = nm.replace(".", "_") + "_pd"; a, b, c = (pic(btn_img(q, q, rb, nb, 1, 260, 30)) for q in (n_, h_, p_)); f = pic(btn_img(n_, _mix(n_, BG if nm[0] == "A" else TX, .4) if MONO else TX if nm[0] == "A" else AC, rb, nb, 2, 260, 30))
        st.element_create(el, "image", a, ("pressed", c), ("active", b), ("focus", f), border=str(eb), width=str(nb), height=str(nb), padding="2", sticky="nswe")
        st.layout(nm, [(el, {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        for pre, bg in surf:
            st.configure(pre + nm, background=bg, foreground=fg, padding=(15, 7) if MONO else (14, 6), anchor="center", font=FB if nm[0] == "A" else (FUI, pt(10))); st.map(pre + nm, background=[("active", bg), ("pressed", bg), ("disabled", bg)], foreground=[("disabled", off), ("active", fg)])
    st.configure("TButton", width=-6)
    for pre, bg in surf: st.configure(pre + "Mini.TButton", background=bg, padding=(2, 2), width=2); st.map(pre + "Mini.TButton", background=[("active", bg), ("pressed", bg), ("disabled", bg)])   # small square ones in lists
    for pre, bg in surf: st.configure(pre + "On.Accent.TButton", background=bg, padding=(2, 2), width=2, foreground=ON_AC, font=(FUI, pt(10))); st.map(pre + "On.Accent.TButton", background=[("active", bg), ("pressed", bg), ("disabled", bg)], foreground=[("active", ON_AC)])
    # fields
    st.element_create("field_pd", "image", pic(btn_img(BG, S3, 7, 24, 1, 420, 30)), ("focus", pic(btn_img(BG, AC, 7, 24, 2, 420, 30))), border="10", width="24", height="24", padding="3", sticky="nswe")
    if MONO:      # fields: no line around them, a tone apart from what they are on
        for pre, bg, fl in (("", BG, S1), ("Card.", S1, BG), ("Sel.", SEL, BG)): st.element_create(pre[:-1] + "fld_pd", "image", pic(btn_img(fl, fl, 9, 28, 1, 420, 30)), ("focus", pic(btn_img(fl, _mix(fl, TX, .45), 9, 28, 2, 420, 30))), border="13", width="28", height="28", padding="4", sticky="nswe")
    def chev(up):
        pts = ((3, 8), (7, 4), (11, 8)) if up else ((3, 4.5), (7, 8.5), (11, 4.5))
        def hit(fx, fy):
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                dx, dy = x2 - x1, y2 - y1; t = max(0, min(1, ((fx - x1) * dx + (fy - y1) * dy) / (dx * dx + dy * dy)))
                if (fx - x1 - t * dx) ** 2 + (fy - y1 - t * dy) ** 2 <= .75: return True
            return False
        return pic(_rgba(14, 12, lambda x, y: (MU, _cov(x, y, hit))))
    st.element_create("Cmb.downarrow", "image", chev(False), sticky=""); st.element_create("up_pd", "image", chev(True), sticky="")
    st.layout("TEntry", [("field_pd", {"sticky": "nswe", "children": [("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    st.layout("TCombobox", [("field_pd", {"sticky": "nswe", "children": [("Cmb.downarrow", {"side": "right", "sticky": "ns"}), ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    st.element_create("Spn.uparrow", "image", keep[-1], sticky=""); st.element_create("Spn.downarrow", "image", keep[-2], sticky="")
    st.layout("TSpinbox", [("field_pd", {"sticky": "nswe", "children": [("null", {"side": "right", "sticky": "ns", "children": [("Spn.uparrow", {"side": "top", "sticky": "e"}), ("Spn.downarrow", {"side": "bottom", "sticky": "e"})]}), ("Spinbox.padding", {"sticky": "nswe", "children": [("Spinbox.textarea", {"sticky": "nswe"})]})]})])
    for pre, bg in surf:
        for w_ in ("TEntry", "TCombobox", "TSpinbox"):
            st.configure(pre + w_, background=bg, fieldbackground=BG, foreground=TX, insertcolor=TX, padding=(8, 5), selectbackground=AC, selectforeground=ON_AC)
            st.map(pre + w_, background=[("readonly", bg), ("active", bg)], fieldbackground=[("readonly", BG)], selectbackground=[("readonly", BG), ("!focus", BG)], selectforeground=[("readonly", TX), ("!focus", TX)])
    if MONO:
        for pre, bg, fl in (("", BG, S1), ("Card.", S1, BG), ("Sel.", SEL, BG)):
            for w_ in ("TEntry", "TCombobox", "TSpinbox"):
                st.layout(pre + w_, [(pre[:-1] + "fld_pd", st.layout(w_)[0][1])]); st.configure(pre + w_, fieldbackground=fl); st.map(pre + w_, fieldbackground=[("readonly", fl)], selectbackground=[("readonly", fl), ("!focus", fl)])
    root.option_add("*TCombobox*Listbox.selectForeground", ON_AC); root.option_add("*TCombobox*Listbox.borderWidth", 0)
    # check boxes, round choices, sliders
    def tickm(fx, fy):
        for (x1, y1, x2, y2) in ((4.6, 9.3, 7.6, 12.3), (7.6, 12.3, 13.4, 5.8)):
            dx, dy = x2 - x1, y2 - y1; t = max(0, min(1, ((fx - x1) * dx + (fy - y1) * dy) / (dx * dx + dy * dy)))
            if (fx - x1 - t * dx) ** 2 + (fy - y1 - t * dy) ** 2 <= 1.1: return True
        return False
    dot = lambda R: lambda a, b: (a - 9) ** 2 + (b - 9) ** 2 <= R
    def mark(on, r, inner):   # r: corner radius (9 = a circle)
        def px(x, y):
            if x > 17: return BG, 0
            o, i = _cov(x, y, lambda a, b: _in(a, b, r, 0, 18)), _cov(x, y, lambda a, b: _in(a, b, r - 1.5, 1.5, 16.5))
            return (_mix(AC, ON_AC, _cov(x, y, inner)), o) if on else (_mix(_mix(S3, TX, .34), BG, i / o if o else 0), o)
        return pic(_rgba(26, 18, px))
    for w_, r, inner in (("Checkbutton", 5.5, tickm), ("Radiobutton", 9, dot(11))):
        st.element_create(w_ + "_pd", "image", mark(False, r, inner), ("selected", mark(True, r, inner)), sticky="w")
        for pre, bg in surf:
            st.layout(pre + "T" + w_, [(w_ + ".padding", {"sticky": "nswe", "children": [(w_ + "_pd", {"side": "left", "sticky": ""}), (w_ + ".focus", {"side": "left", "sticky": "w", "children": [(w_ + ".label", {"sticky": "nswe"})]})]})])
            st.configure(pre + "T" + w_, background=bg, foreground=TX, focuscolor=bg); st.map(pre + "T" + w_, background=[("active", bg)], focuscolor=[("focus", AC)], foreground=[("disabled", off)])
    st.element_create("pdn.Horizontal.Scale.slider", "image", pic(_rgba(18, 18, lambda x, y: (AC, _cov(x, y, dot(72))))))
    st.element_create("pdn.Horizontal.Scale.trough", "image", pic(_rgba(420, 18, lambda x, y: (S3, 1 if 7 <= y < 11 else 0))), border=(6, 0, 6, 0), width="20", height="18", sticky="ew")
    for pre, bg in surf: st.layout("Horizontal." + pre + "TScale", [("pdn.Horizontal.Scale.trough", {"sticky": "ew", "children": [("pdn.Horizontal.Scale.slider", {"side": "left", "sticky": ""})]})]); st.configure("Horizontal." + pre + "TScale", background=bg); st.map("Horizontal." + pre + "TScale", background=[("active", bg)])
    # lists and scroll bars
    st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})]); st.configure("Treeview", rowheight=36, background=S1, fieldbackground=S1); st.map("Treeview", background=[("selected", SEL)], foreground=[("selected", TX)])
    st.configure("Treeview.Heading", background=S1, foreground=MU, font=(FUI, pt(9)), relief="flat", borderwidth=0, padding=(4, 4)); st.map("Treeview.Heading", background=[("active", S2)])
    st.element_create("pdn.Vertical.Scrollbar.thumb", "image", pic(btn_img(S3, S3, 4, 10, 1, 0, 700)), ("active", pic(btn_img(MU, MU, 4, 10, 1, 0, 700))), border="4", width="10", height="10", sticky="nswe")
    st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [("pdn.Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})]); st.configure("Vertical.TScrollbar", troughcolor=S1, background=S1, bordercolor=S1, lightcolor=S1, darkcolor=S1, borderwidth=0, width=8)
    st.element_create("off_pd", "image", pic(_png([(bytes.fromhex(S1[1:]) + b"\xff") * 8] * 700, 8, 700)), width="8", height="8", sticky="nswe"); st.layout("Off.Vertical.TScrollbar", [("off_pd", {"sticky": "nswe"})])
    st.element_create("pdn.Horizontal.Scrollbar.thumb", "image", pic(btn_img(S3, S3, 4, 10, 1, 700, 0)), ("active", pic(btn_img(MU, MU, 4, 10, 1, 700, 0))), border="4", width="10", height="10", sticky="nswe")
    st.layout("Horizontal.TScrollbar", [("Horizontal.Scrollbar.trough", {"sticky": "ew", "children": [("pdn.Horizontal.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})]); st.configure("Horizontal.TScrollbar", troughcolor=S1, background=S1, bordercolor=S1, lightcolor=S1, darkcolor=S1); st.element_create("offh_pd", "image", pic(_png([(bytes.fromhex(S1[1:]) + b"\xff") * 700] * 8, 700, 8)), width="8", height="8", sticky="nswe"); st.layout("Off.Horizontal.TScrollbar", [("offh_pd", {"sticky": "nswe"})])
    st.layout("Flat.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"side": "left", "sticky": ""})]})]); st.configure("Flat.Treeview.Item", padding=(4, 0))

def one_window():
    """Only one Studio at a time. An open window that is up to date is brought to the front (True: nothing more to do); one started before the last update is closed, so an old version never stays around."""
    if os.name != "nt": return False
    try:
        import ctypes, psutil
        from ctypes import wintypes as wt
        u = ctypes.windll.user32; me = os.getpid(); new = os.path.getmtime(ROOT / "studio.py")
        PROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def find():
            out = []
            def cb(h, _):
                b = ctypes.create_unicode_buffer(64); u.GetWindowTextW(wt.HWND(h), b, 64)
                if b.value in ("DECK", "PhoneDeck Studio") and u.IsWindowVisible(wt.HWND(h)):
                    pid = wt.DWORD(); u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
                    try:
                        q = psutil.Process(pid.value)
                        if pid.value != me and q.name().lower().startswith(("python", "phonedeck")): out.append((h, q.create_time()))
                    except psutil.Error: pass
                return True
            u.EnumWindows(PROC(cb), 0); return out
        for n in range(8):       # "reopen" starts this copy just before the other one closes: give it a moment
            w = find(); cur = [h for h, at in w if at >= new]
            if not n:
                for h, at in w:
                    if at < new: u.PostMessageW(wt.HWND(h), 0x10, 0, 0)      # the same as clicking its X
            if not cur: return False
            time.sleep(.2)
        h = wt.HWND(cur[0])
        if u.IsIconic(h): u.ShowWindow(h, 9)
        u.SetForegroundWindow(h); return True
    except Exception: return False

def app_icon(root, hw=None):
    """The DECK logo on the window and the taskbar (instead of Python's), and "Pin to taskbar" pins DECK.exe. Without hw: the part that must come before the first window."""
    if os.name != "nt": return
    import ctypes
    from ctypes import wintypes as wt
    app = "PhoneDeck.DECK"      # DECK.exe writes the same id in its shortcuts
    if hw is None: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app)); return
    ico = ROOT / "icon.ico"
    if not ico.is_file(): import make_icon; make_icon.save_ico(ico)
    root.iconbitmap(default=str(ico))
    exe = paths.INSTALL / "DECK.exe"; cmd = f'"{exe}"' if exe.is_file() else subprocess.list2cmdline(paths.studio_cmd())
    class Key(ctypes.Structure): _fields_ = [("fmt", ctypes.c_byte * 16), ("pid", wt.DWORD)]
    class Var(ctypes.Structure): _fields_ = [("vt", ctypes.c_ushort), ("r", ctypes.c_ushort * 3), ("s", ctypes.c_wchar_p), ("x", ctypes.c_void_p)]
    def guid(g):
        b = (ctypes.c_byte * 16)(); ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(g), b); return b
    st = ctypes.c_void_p(); f = ctypes.windll.shell32.SHGetPropertyStoreForWindow; f.argtypes = [wt.HWND, ctypes.c_void_p, ctypes.c_void_p]; f.restype = ctypes.HRESULT
    f(hw, guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"), ctypes.byref(st))
    vt = ctypes.cast(ctypes.cast(st, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    for pid, val in ((2, cmd), (4, "DECK"), (3, f"{ico},0"), (5, app)):      # what a pinned DECK starts, its name, its logo, its id
        ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(vt[6])(st, ctypes.byref(Key(guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), pid)), ctypes.byref(Var(31, s=val)))
    ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(vt[7])(st); ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(vt[2])(st)

def _clam(st, root):      # a fresh copy of the plain theme for each look; the first one is the plain theme itself
    n = len(root._skins); root._clam = getattr(root, "_clam", None)
    if not n:
        st.theme_use("clam"); names = ". TButton TCheckbutton TRadiobutton TEntry TCombobox TSpinbox TScale TScrollbar Treeview Heading TNotebook TNotebook.Tab TFrame TLabel TMenubutton TProgressbar TPanedwindow Sash TLabelframe TSeparator ComboboxPopdownFrame Vertical.TScrollbar Horizontal.TScrollbar".split()
        root._clam = {k: (root.tk.splitlist(root.tk.call("ttk::style", "configure", k)), root.tk.splitlist(root.tk.call("ttk::style", "map", k))) for k in names}; return "clam"
    st.theme_create(f"deck{n}", parent="clam"); st.theme_use(f"deck{n}")
    for k, (a, b) in root._clam.items(): a and root.tk.call("ttk::style", "configure", k, *a); b and root.tk.call("ttk::style", "map", k, *b)
    return f"deck{n}"
def skin(root):
    """Dresses every button, field and list in the colours that are chosen now. Each look is drawn once and then kept."""
    root.configure(bg=BG0); st = ttk.Style(root); root._skins = getattr(root, "_skins", {}); key = (MONO, MIN, BG, S1, S2, TX, AC); (MIN or root._skins) and root.option_add("*Font", "{%s} %d" % (FUI, pt(10)) if MIN else "TkDefaultFont")
    if key in root._skins: st.theme_use(root._skins[key]); options(root); return
    root._skins[key] = _clam(st, root); options(root)
    st.configure(".", background=BG, foreground=TX, fieldbackground=S2, bordercolor=S2, lightcolor=S2, darkcolor=S2, font=(FUI, pt(10)))
    st.configure("Muted.TLabel", foreground=MU)
    st.configure("Card.TFrame", background=S1); st.configure("Card.TLabel", background=S1)
    st.configure("CardMuted.TLabel", background=S1, foreground=MU); st.configure("H.TLabel", background=S1, font=(FUI, pt(13), "bold"))
    st.configure("TButton", background=S2, foreground=TX, padding=(12, 7), borderwidth=0, focuscolor=S2)
    st.map("TButton", background=[("active", "#323c55")])
    st.configure("Accent.TButton", background=AC, foreground="#0b0f19", font=(FUI, pt(10), "bold"))
    st.map("Accent.TButton", background=[("active", "#a5b4fc")], foreground=[("active", "#0b0f19")])
    st.configure("TCheckbutton", background=BG, focuscolor=BG); st.map("TCheckbutton", background=[("active", BG)])
    st.configure("TScale", background=AC, troughcolor=S2, bordercolor=S2, lightcolor=AC, darkcolor=AC); st.map("TScale", background=[("active", "#a5b4fc")])
    st.configure("TCheckbutton", indicatorcolor=S2, indicatorbackground=S2); st.map("TCheckbutton", indicatorcolor=[("selected", AC)], indicatorbackground=[("selected", AC)])
    st.configure("TSpinbox", arrowcolor=TX)
    st.configure("Sel.TFrame", background=S2); st.configure("Sel.TLabel", background=S2, foreground=AC)
    st.configure("Card.TCheckbutton", background=S1, focuscolor=S1); st.map("Card.TCheckbutton", background=[("active", S1)], indicatorcolor=[("selected", AC)], indicatorbackground=[("selected", AC)])
    st.configure("Sel.TCheckbutton", background=S2, focuscolor=S2); st.map("Sel.TCheckbutton", background=[("active", S2)], indicatorcolor=[("selected", AC)], indicatorbackground=[("selected", AC)])
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(12, 8, 12, 0))
    st.configure("TNotebook.Tab", background=BG, foreground=MU, padding=(20, 9), borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG, font=(FUI, pt(10), "bold"))
    st.map("TNotebook.Tab", background=[("selected", S1), ("active", S1)], foreground=[("selected", AC), ("active", TX)])
    st.map("TCombobox", fieldbackground=[("readonly", S2)], foreground=[("readonly", TX)], selectbackground=[("readonly", S2)],
           selectforeground=[("readonly", TX)], background=[("readonly", S2), ("active", S2)])
    st.configure("Treeview", background=S1, fieldbackground=S1, foreground=TX, rowheight=30, borderwidth=0)
    st.configure("Treeview.Heading", background=S2, foreground=TX, relief="flat")
    st.map("Treeview", background=[("selected", AC)], foreground=[("selected", "#111")])
    st.configure("TEntry", insertcolor=TX); st.configure("TCombobox", arrowcolor=TX)
    st.configure("Panel.TFrame", background=S1)
    if MIN: style_new(st, root)
def options(root):
    for k, v in (("background", S2), ("selectBackground", AC), ("selectForeground", ON_AC if MIN else "#0b0f19"), ("foreground", TX)): root.option_add("*TCombobox*Listbox." + k, v)
def title_bar(root):      # Windows 10/11: a title bar in the window's own colour
    try:
        from ctypes import byref, c_int, windll
        root.update_idletasks(); hw = windll.user32.GetParent(root.winfo_id()); d = windll.dwmapi.DwmSetWindowAttribute
        d(hw, 20, byref(c_int(0 if MONO == "mono" else 1)), 4); d(hw, 35, byref(c_int(int(BG0[5:7] + BG0[3:5] + BG0[1:3], 16))), 4)
    except Exception: pass

def private_tabs():
    """Pages of apps that are only for this PC: each name in private.json with a private-app/<name>/tab.py. They are never part of what goes to GitHub or to other people."""
    try: names = [n for n in json.loads((DATA / "private.json").read_text(encoding="utf-8")) if re.fullmatch(r"[a-z0-9_-]+", n)]
    except Exception: return []
    def make(f):
        def build(p):      # read again each time, so the page gets the colours of the look that is on
            import importlib.util
            s = importlib.util.spec_from_file_location("private_tab", f); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m.Tab(p)
        return build
    out = []
    for n in names:
        f = DATA / "private-app" / n / "tab.py"
        if f.is_file(): newlook.TABS.setdefault(n, "globe"); Shell.TITLES.setdefault(n, (n.upper(), "")); out.append((n, n.upper(), "◍", make(f)))
    return out

def main():
    global DND_ERR
    if one_window(): return
    try:      # DECK always opens in the New look; Classic, once chosen, stays until the window is opened again
        if newlook.want() == "" and newlook.ready(): newlook.save("monodark"); _colours()
    except Exception: pass
    try: app_icon(None)
    except Exception: pass
    try:
        from tkinterdnd2 import TkinterDnD
        root, dnd = TkinterDnD.Tk(), True
    except Exception as ex:
        root, dnd, DND_ERR = tk.Tk(), False, str(ex)[:90]
    root.title("DECK"); root.minsize(1060, 700); root.configure(bg=BG0)
    W, H = min(1500 if MONO else 1400, root.winfo_screenwidth() - 40), min(920, root.winfo_screenheight() - 80)
    root.geometry("%dx%d+%d+%d" % (W, H, (root.winfo_screenwidth() - W) // 2, max(0, (root.winfo_screenheight() - H) // 2 - 20)))
    newlook.S = sys.modules[__name__]; globals()["ROOTW"] = root; skin(root)
    root.bind_all("<MouseWheel>", _wheel)
    for c in ("TCombobox", "TSpinbox"): root.unbind_class(c, "<MouseWheel>")      # scrolling past a setting must not change it
    title_bar(root)
    try: from ctypes import windll; app_icon(root, windll.user32.GetParent(root.winfo_id()))
    except Exception: pass
    pages = lambda: [("Phone", None, None, None),
        ("deck", "Deck layout", "▦", lambda p: LayoutTab(p, dnd)), ("idle", "Idle screen", "☾", IdleTab), ("live", "Live phone", "◉", LiveTab),
        ("files", "Phone files", "▤", lambda p: FilesTab(p, dnd)), ("conv", "Convert", "⇄", lambda p: ConvertTab(p, dnd)), ("System", None, None, None),
        ("feat", "Features", "✦", lambda p: FeaturesTab(p, dnd)), ("logos", "Logos", "◧", LogosTab), ("backup", "Backup", "⤓", BackupTab), ("look", "Appearance", "◐", AppearanceTab), *([("git", "GitHub", "⑂", lambda p: __import__("git_tab").GitHubTab(p))] if (ROOT / "git_tab.py").is_file() else []), ("guard", "Guard", "⛨", lambda p: __import__("guard_tab").GuardTab(p)), *private_tabs(), ("diag", "Diagnose", "✚", DiagnoseTab), ("upd", "Updates", "↑", lambda p: __import__("updates_tab").UpdatesTab(p, box[0]))]
    box = [None]
    def fill(veil=None):
        """Puts the pages in the window; after a change of look the same page is open again. veil: what covers the window meanwhile."""
        old = box[0]; k = old.cur if old else "deck"
        if old:
            for a in root.tk.splitlist(root.tk.call("after", "info")): root.tk.call("after", "cancel", a)      # clocks of the pages that go away
            old.destroy(); _icons.clear(); skin(root); title_bar(root)
        shell = box[0] = (newlook.shell(Shell) if MONO else Shell)(root, pages()); shell.pack(fill="both", expand=True)
        if veil: tk.Misc.tkraise(veil)
        shell.go(k); shell.after(900, shell.ready); shell.after(2500, shell.look_for_update); root.after(1500, newlook.follow)
    root._refill = fill; fill(); shell = box[0]
    if (DATA / "update-result.json").exists(): shell.go("upd")      # DECK was just updated: say how it went
    try: paths.studio_login_init()
    except Exception: pass
    if dnd:   # drop files anywhere: on the Phone files tab they upload to the phone, elsewhere they install as features
        from tkinterdnd2 import DND_FILES
        def dropped(e):
            files = root.tk.splitlist(e.data); shell = box[0]
            if shell.cur == "files": shell.pages["files"].upload_paths(files, move=True)
            elif shell.cur == "conv": shell.pages["conv"].add(files)
            elif shell.cur == "idle": shell.pages["idle"].drop_files(files)
            elif shell.cur == "guard": shell.pages["guard"].check(files)
            else: shell.go("feat").install(files)
        root.drop_target_register(DND_FILES); root.dnd_bind("<<Drop>>", dropped)
    root.mainloop()

if __name__ == "__main__":
    main()
