"""PhoneDeck Studio: edit the deck layout and manage the phone's files, from the PC."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
from paths import ROOT
import files_api as F

CFG = ROOT / "buttons.json"
PORT, PKG = int(os.environ.get("PHONEDECK_PORT", "38765")), "com.phonedeck.app"
UI_FLAG = ROOT / "studio_ui.txt"   # "minimal" or missing (= the original look); set from Appearance
try: MIN = UI_FLAG.read_text().strip() == "minimal"
except OSError: MIN = False
BG, S1, S2, TX, MU, AC = ("#0f1115", "#16181d", "#1f2228", "#e6e7ea", "#8b8f99", "#9db0ff") if MIN else ("#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8")
ACTIONS = ["launch", "url", "cmd", "hotkey", "plugin", "open", "audio", "pc"]
HINTS = {"launch": "App name or path, e.g. chrome", "url": "https://...", "cmd": "Command to run",
         "hotkey": "Keys separated by commas: ctrl,shift,esc", "plugin": "Plugin file name (no .py)",
         "open": "Deck page, e.g. /music", "audio": "Nothing needed (toggles phone speaker)", "pc": "Nothing needed (shows your PC screen on the phone, touch = mouse)"}
CONVERT = ["pdf", "docx", "png", "jpg"]

def fmt(n):
    return f"{n/1e9:.1f} GB" if n > 1e9 else f"{n/1e6:.1f} MB" if n > 1e6 else f"{max(1, round(n/1e3))} KB"

# ------------------------------------------------------------------ layout editor
def reopen_studio(root):
    """Open Studio again (to apply the look) without touching the tray app."""
    from paths import start_studio
    start_studio(); root.destroy()

def restart_all(root):
    """Restart the tray app (it reopens by itself) and this window, so updated .py files take effect."""
    import urllib.request
    py = sys.executable.replace("python.exe", "pythonw.exe"); frozen = getattr(sys, "frozen", False)
    try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/api/restart", data=b"{}", method="POST"), timeout=3)
    except Exception: subprocess.Popen([sys.executable] if frozen else [py, str(ROOT / "tray.py")], cwd=ROOT)   # tray was not running: just start it
    from paths import start_studio
    start_studio(); root.destroy()

class LayoutTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.cfg, self.page, self.sel = {"columns": 4, "buttons": []}, None, None
        self.v = {k: tk.StringVar() for k in ("label", "icon", "page", "color", "type", "target", "extra")}
        self.cols = tk.IntVar(value=4)
        self.photos = {}
        left = ttk.Frame(self); left.pack(side="left", fill="both", expand=True, padx=(18, 10), pady=16)
        bar = ttk.Frame(left); bar.pack(fill="x", pady=(0, 12))
        ttk.Label(bar, text="Page", style="Muted.TLabel").pack(side="left")
        self.pages = ttk.Combobox(bar, state="readonly", width=16); self.pages.pack(side="left", padx=(8, 8))
        self.pages.bind("<<ComboboxSelected>>", lambda e: self.set_page(self.pages.get()))
        ttk.Button(bar, text="New page", command=self.new_page).pack(side="left")
        ttk.Label(bar, text="Columns", style="Muted.TLabel").pack(side="left", padx=(24, 8))
        ttk.Spinbox(bar, from_=2, to=8, width=4, textvariable=self.cols, command=self.on_cols).pack(side="left")
        ttk.Button(bar, text="Reload", command=self.reload).pack(side="right")
        self.board = tk.Canvas(left, bg=BG, highlightthickness=1, highlightbackground=S2)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Configure>", lambda e: self.draw())

        right = ttk.Frame(self, style="Card.TFrame", width=330); right.pack(side="right", fill="y", padx=(10, 18), pady=16)
        right.pack_propagate(False)
        inner = ttk.Frame(right, style="Card.TFrame"); inner.pack(fill="both", expand=True, padx=18, pady=16)
        ttk.Label(inner, text="Selected button", style="H.TLabel").pack(anchor="w", pady=(0, 4))
        def row(text, w):
            ttk.Label(inner, text=text, style="CardMuted.TLabel").pack(anchor="w", pady=(9, 2)); w.pack(fill="x")
        row("Label", ttk.Entry(inner, textvariable=self.v["label"]))
        ic = ttk.Frame(inner, style="Card.TFrame")
        ttk.Entry(ic, textvariable=self.v["icon"], width=6).pack(side="left")
        ttk.Button(ic, text="Image…", command=self.choose_img).pack(side="left", padx=(8, 0))
        ttk.Button(ic, text="Remove", command=self.clear_img).pack(side="left", padx=(6, 0))
        row("Icon: emoji, or a png / jpg image", ic)
        self.imgl = ttk.Label(inner, text="", style="CardMuted.TLabel"); self.imgl.pack(anchor="w")
        self.pagebox = ttk.Combobox(inner, textvariable=self.v["page"]); row("Page", self.pagebox)
        cf = ttk.Frame(inner, style="Card.TFrame")
        ttk.Entry(cf, textvariable=self.v["color"]).pack(side="left", fill="x", expand=True)
        ttk.Button(cf, text="Pick…", command=self.pick).pack(side="left", padx=(6, 0)); row("Color", cf)
        tb = ttk.Combobox(inner, textvariable=self.v["type"], values=ACTIONS, state="readonly")
        tb.bind("<<ComboboxSelected>>", lambda e: self.hint()); row("Action", tb)
        self.hintl = ttk.Label(inner, text="", style="CardMuted.TLabel", wraplength=290); self.hintl.pack(anchor="w", pady=(3, 0))
        row("Target / keys / plugin name", ttk.Entry(inner, textvariable=self.v["target"]))
        row("Plugin args (JSON, optional)", ttk.Entry(inner, textvariable=self.v["extra"]))
        bf = ttk.Frame(inner, style="Card.TFrame"); bf.pack(fill="x", pady=(16, 0))
        ttk.Button(bf, text="Apply & save", style="Accent.TButton", command=self.apply).pack(fill="x")
        ttk.Button(bf, text="＋ Add button", command=self.add).pack(fill="x", pady=5)
        mv = ttk.Frame(bf, style="Card.TFrame"); mv.pack(fill="x")
        ttk.Button(mv, text="◀ Move", command=lambda: self.move(-1)).pack(side="left", expand=True, fill="x")
        ttk.Button(mv, text="Move ▶", command=lambda: self.move(1)).pack(side="left", expand=True, fill="x", padx=(5, 0))
        ttk.Button(bf, text="Delete", command=self.delete).pack(fill="x", pady=(5, 0))
        ttk.Label(inner, text="Saved to buttons.json; shows on the phone within 2 seconds.",
                  style="CardMuted.TLabel", wraplength=290).pack(anchor="w", pady=(12, 0))
        self.mt = 0
        self.reload()
        self.after(2000, self.watch)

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
            messagebox.showerror("PhoneDeck Studio", f"Could not save: {e}")

    def watch(self):   # the phone's editor changed buttons.json -> show it here
        try:
            if CFG.stat().st_mtime != self.mt: self.reload()
        except OSError: pass
        self.after(2000, self.watch)

    def page_names(self):
        return list(dict.fromkeys(b.get("page") or "Main" for b in self.cfg["buttons"])) or ["Main"]

    def refresh_pages(self):
        names = self.page_names()
        if self.page not in names: self.page = names[0]
        self.pages["values"] = names; self.pages.set(self.page); self.pagebox["values"] = names

    def set_page(self, p):
        self.page, self.sel = p, None; self.draw(); self.fill(None)

    def new_page(self):
        n = simpledialog.askstring("New page", "Page name:", parent=self)
        if n and n.strip():
            self.page = n.strip(); self.pages["values"] = self.page_names() + [self.page]
            self.pages.set(self.page); self.sel = None; self.draw(); self.fill(None)

    def on_cols(self):
        try: self.cfg["columns"] = max(2, min(8, int(self.cols.get())))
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
                im = Image.open(ROOT / url.lstrip("/")).convert("RGBA"); im.thumbnail((size, size))
                self.photos[key] = ImageTk.PhotoImage(im)
            except Exception: self.photos[key] = None
        return self.photos[key]

    def draw(self):
        c = self.board; c.delete("all")
        W, H = max(c.winfo_width(), 300), max(c.winfo_height(), 200)
        items = [b for b in self.cfg["buttons"] if (b.get("page") or "Main") == self.page]
        n = max(2, int(self.cfg.get("columns", 4))); gap = 14
        s = int(max(70, min(170, (W - gap * (n + 1)) / n)))
        x0 = max(gap, (W - (n * s + (n - 1) * gap)) // 2)
        if not items:
            c.create_text(W // 2, H // 2, fill=MU, font=("Segoe UI", 11), text="No buttons on this page.\nClick “＋ Add button”.", justify="center")
        for i, b in enumerate(items):
            col = self.color(b.get("color") or "#374151")
            x, y = x0 + (i % n) * (s + gap), gap + (i // n) * (s + gap)
            tag = f"t{i}"
            self.rrect(x, y, x + s, y + s, 22, fill=col, outline=AC if b is self.sel else col, width=3 if b is self.sel else 1, tags=tag)
            img = self.photo(b["img"], int(s * .5)) if b.get("img") else None
            if img: c.create_image(x + s // 2, y + int(s * .42), image=img, tags=tag)
            else: c.create_text(x + s // 2, y + int(s * .42), text=b.get("icon") or "⬛", fill="white", font=("Segoe UI Emoji", max(16, s // 4)), tags=tag)
            c.create_text(x + s // 2, y + int(s * .82), text=b.get("label", ""), fill="white", font=("Segoe UI", 10, "bold"), width=s - 12, tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda e, b=b: self.select(b))

    def select(self, b):
        self.sel = b; self.fill(b); self.draw()

    # -- form
    def hint(self): self.hintl.config(text=HINTS.get(self.v["type"].get(), ""))

    def fill(self, b):
        v = self.v
        if not b:
            for k in v: v[k].set("")
            v["page"].set(self.page or ""); v["type"].set("launch"); v["color"].set("#2563eb"); self.imgl.config(text=""); self.hint(); return
        a = b.get("action", {}); t = a.get("type", "launch")
        v["label"].set(b.get("label", "")); v["icon"].set(b.get("icon", "")); v["page"].set(b.get("page") or "Main")
        v["color"].set(b.get("color", "#374151")); v["type"].set(t)
        v["target"].set(",".join(a.get("keys", [])) if t == "hotkey" else a.get("name", "") if t == "plugin" else a.get("target", ""))
        v["extra"].set(json.dumps(a["args"]) if a.get("args") else "")
        self.imgl.config(text="Using an image (overrides the emoji)" if b.get("img") else ""); self.hint()

    def choose_img(self):
        if not self.sel: return messagebox.showinfo("PhoneDeck Studio", "Select a button first.", parent=self)
        p = filedialog.askopenfilename(parent=self, title="Choose a button image",
                                       filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.gif"), ("All files", "*.*")])
        if not p: return
        try:
            import media_api
            media_api.clear_icon(self.sel.get("img"))
            self.sel["img"] = media_api.save_icon(p, self.sel["id"])
        except Exception as e: return messagebox.showerror("PhoneDeck Studio", f"Couldn't use that image:\n{e}", parent=self)
        self.save(); self.fill(self.sel); self.draw()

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
            return messagebox.showerror("PhoneDeck Studio", "Plugin args must be valid JSON, e.g. {\"key\": \"volumemute\"}")
        b.update(label=self.v["label"].get().strip() or "Button", icon=self.v["icon"].get(),
                 page=self.v["page"].get().strip() or "Main", color=self.v["color"].get().strip() or "#374151", action=act)
        self.page = b["page"]; self.save(); self.refresh_pages(); self.draw()

    def add(self):
        b = {"id": f"btn{int(time.time() * 1000) % 10**8}", "page": self.page or "Main", "label": "New button",
             "icon": "⭐", "color": "#2563eb", "action": {"type": "launch", "target": ""}}
        self.cfg["buttons"].append(b); self.save(); self.refresh_pages(); self.select(b)

    def delete(self):
        if self.sel and messagebox.askyesno("Delete", f"Delete “{self.sel.get('label')}”?", parent=self):
            if self.sel.get("img"):
                import media_api; media_api.clear_icon(self.sel["img"])
            self.cfg["buttons"].remove(self.sel); self.sel = None
            self.save(); self.refresh_pages(); self.draw(); self.fill(None)

    def move(self, d):
        b, L = self.sel, self.cfg["buttons"]
        if not b: return
        page = [x for x in L if (x.get("page") or "Main") == self.page]
        i = page.index(b); j = i + d
        if 0 <= j < len(page):
            a, c = L.index(page[i]), L.index(page[j]); L[a], L[c] = L[c], L[a]
            self.save(); self.draw()

    def pick(self):
        c = colorchooser.askcolor(color=self.v["color"].get() or None, parent=self)[1]
        if c: self.v["color"].set(c)

# ------------------------------------------------------------------ phone file manager
class FilesTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.path, self.items, self.view = "", [], []
        self.q, self.status = tk.StringVar(), tk.StringVar(value="")
        bar = ttk.Frame(self); bar.pack(fill="x", padx=14, pady=(14, 6))
        for text, cmd in (("⬆ Up", self.up), ("⟳ Refresh", self.refresh), ("＋ Folder", self.mkdir), ("⬆ Upload", self.upload),
                          ("⬇ Download", self.download), ("✨ Organize", self.organize), ("🗑 Trash", self.toggle_trash)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=3)
        ttk.Entry(bar, textvariable=self.q, width=22).pack(side="right")
        ttk.Label(bar, text="Search:").pack(side="right", padx=4)
        self.q.trace_add("write", lambda *a: self.fill())
        self.where = ttk.Label(self, text="/", style="Muted.TLabel"); self.where.pack(anchor="w", padx=16)
        wrap = ttk.Frame(self); wrap.pack(fill="both", expand=True, padx=14, pady=6)
        self.tree = ttk.Treeview(wrap, columns=("cat", "size", "mod", "tags"), selectmode="extended")
        for c, t, w in (("#0", "Name", 380), ("cat", "Category", 100), ("size", "Size", 90), ("mod", "Modified", 140), ("tags", "Tags", 140)):
            self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(wrap, command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel").pack(anchor="w", padx=16, pady=(0, 10))
        self.tree.bind("<Double-1>", self.on_double); self.tree.bind("<Button-3>", self.on_right)
        self.after(300, self.refresh)

    trash = lambda self: self.path == ".Trash"
    rel = lambda self, it: (self.path + "/" if self.path else "") + it["name"]
    selected = lambda self: [self.view[int(i)] for i in self.tree.selection()]

    def run(self, fn, done=None, busy="Working…"):
        self.status.set(busy)
        def work():
            try: r = fn()
            except Exception as e: r = e
            self.after(0, lambda: self.finish(r, done))
        threading.Thread(target=work, daemon=True).start()

    def finish(self, r, done):
        if isinstance(r, Exception):
            self.status.set(""); return messagebox.showerror("PhoneDeck Studio", str(r))
        if done: done(r)

    def refresh(self):
        def work():
            if "\tdevice" not in F.adb("devices"):
                raise RuntimeError("No phone found. Plug it in, unlock it and allow USB debugging.\n(Set the ADB variable if adb is not on PATH.)")
            return F.listing(self.path)
        def done(d):
            self.items, self.path = d["items"], d["path"]
            self.where.config(text="/ " + self.path.replace("/", " / ") + f"      ·  {d['free']} free")
            self.fill(); self.status.set(f"{len(self.items)} items")
        self.run(work, done, "Loading…")

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        q = self.q.get().lower().strip()
        rows = sorted(self.items, key=lambda i: (not i["dir"], i["name"].lower()))
        self.view = [i for i in rows if q in i["name"].lower()]
        for n, i in enumerate(self.view):
            name = re.sub(r"^\d+_", "", i["name"]) if self.trash() else i["name"]
            self.tree.insert("", "end", iid=str(n), text=("📁  " if i["dir"] else "📄  ") + name,
                             values=(i["cat"], "" if i["dir"] else fmt(i["size"]), i["mtime"][:16], " ".join("#" + t for t in i["tags"])))

    def go(self, p): self.path = p; self.refresh()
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

    def upload_paths(self, files):
        dest = F.full(self.path)[0] + "/"
        def work():
            for f in files: F.adb("push", f, dest, timeout=3600)
        self.run(work, lambda r: self.refresh(), "Uploading…")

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

    def convert(self, to):
        s = [i for i in self.selected() if not i["dir"]]
        self.ops(s, lambda it: {"op": "convert", "path": self.rel(it), "to": to}, f"Converting to {to.upper()}…")

    def organize(self):
        if messagebox.askyesno("Organize", "Sort files in this folder into Photos / Documents / Videos… folders?", parent=self):
            self.ops([None], lambda it: {"op": "organize", "path": self.path}, "Organizing…")

    def on_double(self, e):
        iid = self.tree.identify_row(e.y)
        if iid: self.open_item(self.view[int(iid)])

    def on_right(self, e):
        iid = self.tree.identify_row(e.y)
        if iid and iid not in self.tree.selection(): self.tree.selection_set(iid)
        s = self.selected()
        if not s: return
        m = tk.Menu(self, tearoff=0, bg=S1, fg=TX, activebackground=AC)
        if len(s) == 1: m.add_command(label="Open", command=lambda: self.open_item(s[0]))
        m.add_command(label="Download…", command=self.download)
        if self.trash():
            m.add_command(label="Restore", command=self.restore); m.add_command(label="Delete forever", command=self.delete)
        else:
            if len(s) == 1: m.add_command(label="Rename…", command=self.rename)
            m.add_command(label="Move…", command=self.move); m.add_command(label="Tag…", command=self.tag)
            cm = tk.Menu(m, tearoff=0, bg=S1, fg=TX, activebackground=AC)
            for t in CONVERT: cm.add_command(label=t.upper(), command=lambda t=t: self.convert(t))
            m.add_cascade(label="Convert to", menu=cm); m.add_separator()
            m.add_command(label="Move to trash", command=self.delete)
        m.tk_popup(e.x_root, e.y_root)

# ------------------------------------------------------------------ features: drag a file in, the phone updates
class FeaturesTab(ttk.Frame):
    def __init__(self, parent, dnd=False):
        super().__init__(parent)
        import features_api, sync_api
        self.fa, self.sa = features_api, sync_api
        self.restart_wanted = False
        top = ttk.Frame(self); top.pack(fill="x", padx=18, pady=(16, 6))
        ttk.Label(top, text="Add a feature: just drag the file into this window", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(top, wraplength=1000, style="Muted.TLabel",
                  text=".py = plugin button   ·   .html = new page   ·   .zip = feature package   ·   .apk = phone app update   ·   "
                       "a core file such as music.html = update it.   The phone updates by itself. Only add files you trust.").pack(anchor="w", pady=(2, 8))
        try:
            import ctypes; admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception: admin = False
        tk.Label(top, bg=S1, fg=MU, font=("Segoe UI", 12), height=3, bd=2, relief="groove",
                 text="This Studio window runs as administrator, and Windows then blocks drag & drop.\nUse “Add file…” below, or open Studio from “PhoneDeck Studio.bat”." if admin else
                      "⬇   Drop feature files anywhere in this window" if dnd else
                      "Drag & drop needs:  pip install tkinterdnd2      (use “Add file…” for now)").pack(fill="x")
        bar = ttk.Frame(self); bar.pack(fill="x", padx=18, pady=8)
        for t, c in (("Add file…", self.pick), ("Turn on / off", self.toggle), ("Remove", self.remove), ("Refresh", self.refresh)):
            ttk.Button(bar, text=t, command=c).pack(side="left", padx=(0, 6))
        vm = ttk.Frame(self, style="Card.TFrame"); vm.pack(fill="x", padx=18, pady=(0, 10)); vr = ttk.Frame(vm, style="Card.TFrame"); vr.pack(fill="x", padx=14, pady=10)
        ttk.Label(vr, text="🎙  Voicemod client key", style="H.TLabel", font=("Segoe UI", 11, "bold")).pack(side="left")
        self.vkey = tk.StringVar(value=self.vm_cfg().get("key", "")); self.vmsg = tk.StringVar(value="Saved ✓" if self.vkey.get() else "Not set")
        e = ttk.Entry(vr, textvariable=self.vkey, width=44, show="•"); e.pack(side="left", padx=12)
        ttk.Button(vr, text="Save", command=self.vm_save).pack(side="left"); ttk.Button(vr, text="Clear", command=lambda: (self.vkey.set(""), self.vm_save())).pack(side="left", padx=6)
        ttk.Label(vr, textvariable=self.vmsg, style="CardMuted.TLabel").pack(side="left", padx=6)
        self.tree = ttk.Treeview(self, columns=("type", "state"), height=9, selectmode="browse")
        for c, t, w in (("#0", "Feature", 380), ("type", "Type", 130), ("state", "State", 90)):
            self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="x", padx=18)
        self.log = tk.Text(self, height=8, bg=S1, fg=TX, relief="flat", wrap="word", insertbackground=TX, highlightthickness=1, highlightbackground=S2, highlightcolor=S2, padx=10, pady=8)
        self.log.pack(fill="both", expand=True, padx=18, pady=12)
        self.refresh()

    def vm_cfg(self):
        try: return json.loads((ROOT / "voicemod.json").read_text(encoding="utf-8"))
        except Exception: return {}

    def vm_save(self):
        c = self.vm_cfg(); k = self.vkey.get().strip()
        if k: c["key"] = k
        else: c.pop("key", None)
        try: (ROOT / "voicemod.json").write_text(json.dumps(c), encoding="utf-8"); self.vmsg.set("Saved ✓" if k else "Cleared")
        except OSError as e: self.vmsg.set(f"Could not save: {e}")

    def refresh(self):
        self.rows = self.fa.listing()["features"]; self.tree.delete(*self.tree.get_children())
        for i, f in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), text=f"{f.get('icon', '')}  {f['label']}",
                             values=("built-in" if f["builtin"] else f.get("kind", ""), "On" if f["on"] else "Off"))

    def say(self, t): self.log.insert("end", t + "\n"); self.log.see("end")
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
        if messagebox.askyesno("PhoneDeck Studio", "The software was updated. Restart PhoneDeck and Studio now?", parent=self): restart_all(self.winfo_toplevel())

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

# ------------------------------------------------------------------ GitHub auto-update
class GitHubTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        import git_sync, sync_api
        self.g, self.sa = git_sync, sync_api
        s = sync_api.read()
        self.repo = tk.StringVar(value=s.get("githubRepo") or git_sync.guess()); self.auto = tk.BooleanVar(value=bool(s.get("githubAuto")))
        self.msg = tk.StringVar(value=s.get("githubLast", ""))
        box = ttk.Frame(self); box.pack(anchor="nw", padx=26, pady=20)
        ttk.Label(box, text="GitHub auto-update", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(box, wraplength=820, style="Muted.TLabel", text="New features, your deck layout and the feature list in README.md are committed and pushed "
                  "to your repo automatically (about a minute after you stop changing things). Needs Git installed and the repo cloned on this PC.").pack(anchor="w", pady=(2, 12))
        ttk.Label(box, text="Local repo folder (the folder that contains .git)", style="Muted.TLabel").pack(anchor="w")
        row = ttk.Frame(box); row.pack(anchor="w")
        ttk.Entry(row, textvariable=self.repo, width=62).pack(side="left")
        ttk.Button(row, text="Browse…", command=self.browse).pack(side="left", padx=6)
        ttk.Checkbutton(box, text="Push automatically after changes", variable=self.auto, command=self.save).pack(anchor="w", pady=14)
        bf = ttk.Frame(box); bf.pack(anchor="w")
        ttk.Button(bf, text="Save", command=self.save).pack(side="left")
        ttk.Button(bf, text="Push now", style="Accent.TButton", command=self.push).pack(side="left", padx=8)
        ttk.Label(box, textvariable=self.msg, wraplength=820).pack(anchor="w", pady=16)
        self.after(3000, self.tick)

    def browse(self):
        d = filedialog.askdirectory(parent=self, title="Choose your local repo folder")
        if d: self.repo.set(d); self.save()

    def save(self):
        self.sa.update({"githubRepo": self.repo.get().strip(), "githubAuto": bool(self.auto.get())})

    def push(self):
        self.save(); self.msg.set("Pushing…")
        threading.Thread(target=lambda: self.after(0, lambda m=self.g.sync("Update from PhoneDeck Studio"): self.msg.set(m)), daemon=True).start()

    def tick(self):
        s = self.sa.read().get("githubLast", "")
        if s and self.msg.get() != "Pushing…": self.msg.set(s)
        self.after(3000, self.tick)

# ------------------------------------------------------------------ live phone screen
class LiveTab(ttk.Frame):
    """Mirrors the phone's real screen (adb screencap, ~1-2 fps). Click the picture to tap on the phone."""
    def __init__(self, parent):
        super().__init__(parent)
        self.img = self.photo = None; self.busy = False; self.live = tk.BooleanVar(value=True); self.msg = tk.StringVar(value="Looking for the phone…")
        left = ttk.Frame(self); left.pack(side="left", fill="both", expand=True, padx=(18, 10), pady=16)
        self.cv = tk.Canvas(left, bg="#05070c", highlightthickness=1, highlightbackground=S2); self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self.tap); self.cv.bind("<Configure>", lambda e: self.show())
        right = ttk.Frame(self, style="Card.TFrame", width=300); right.pack(side="right", fill="y", padx=(10, 18), pady=16); right.pack_propagate(False)
        inner = ttk.Frame(right, style="Card.TFrame"); inner.pack(fill="both", expand=True, padx=18, pady=16)
        ttk.Label(inner, text="Live phone", style="H.TLabel").pack(anchor="w")
        ttk.Label(inner, textvariable=self.msg, style="CardMuted.TLabel", wraplength=260).pack(anchor="w", pady=(4, 12))
        ttk.Checkbutton(inner, text="Live (refresh automatically)", variable=self.live).pack(anchor="w")
        for text, fn in (("Open the deck", lambda: self.page("/")), ("Show idle screen", lambda: self.page("/idle")), ("Open music", lambda: self.page("/music")),
                         ("Phone Home button", lambda: self.key(3)), ("Phone Back button", lambda: self.key(4)), ("Refresh now", self.grab)):
            ttk.Button(inner, text=text, command=fn).pack(fill="x", pady=(8, 0))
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
        if not self.img: return c.create_text(c.winfo_width() // 2, c.winfo_height() // 2, text=self.msg.get(), fill=MU, font=("Segoe UI", 11), width=380, justify="center")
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
IDLE_FIELDS = {
    "clock": [("sel", "h12", "Hour format", [("0", "24-hour"), ("1", "12-hour")], "b"), ("chk", "ampm", "AM/PM", 1), ("chk", "sec", "Seconds"),
              ("sel", "style", "Style", [("thin", "Thin"), ("bold", "Bold"), ("mono", "Mono")])],
    "date": [("sel", "fmt", "Format", [("long", "Friday, 11 December"), ("short", "Fri 11 Dec"), ("numeric", "11/12/2026")])],
    "stats": [("sel", "style", "Style", [("bars", "Bars"), ("rings", "Rings"), ("compact", "Numbers"), ("spark", "Graphs")]),
              ("chk", "cpu", "CPU", 1), ("chk", "ram", "RAM", 1), ("chk", "disk", "Disk", 1), ("chk", "bat", "Battery")],
    "music": [("sel", "style", "Style", [("card", "Card"), ("compact", "Compact"), ("big", "Big cover")])],
    "volume": [("sel", "style", "Control", [("slider", "Slider"), ("knob", "Knob")])]}
IDLE_NAMES = {"clock": "Clock", "date": "Date", "stats": "PC stats", "music": "Now playing", "text": "Text", "volume": "Volume"}

class IdleTab(ttk.Frame):
    """Edit the idle screen here (or long-press it on the phone): saved to widgets.json, the phone follows within 2 seconds."""
    SW, SH = 937, 411                # the Infinix Hot 20S in landscape (CSS px); the canvas shows it to scale
    PW = 672; S = PW / SW; PH = round(SH * S)
    BASE = {"clock": 520, "date": 520, "stats": 400, "music": 400, "volume": 320, "text": 400}
    def __init__(self, parent):
        super().__init__(parent)
        import widgets_api, sync_api
        self.wa, self.sa = widgets_api, sync_api
        self.W = None; self.save_id = None; self.mt = 0
        try: self.pal = json.loads((ROOT / "palettes.json").read_text(encoding="utf-8"))
        except Exception: self.pal = {}
        self.sel = None; self.drag = None; self.z = 1.0; self.fk = 1.0; self.guides = []; self.snap_on = tk.BooleanVar(value=True)
        top = ttk.Frame(self); top.pack(fill="x", padx=18, pady=(14, 6))
        self.cv = tk.Canvas(top, width=self.PW, height=self.PH, highlightthickness=1, highlightbackground=S2, cursor="fleur"); self.cv.pack(side="left")
        side = ttk.Frame(top); side.pack(side="left", anchor="n", padx=18)
        ttk.Label(side, text="Layout", style="H.TLabel").pack(anchor="w")
        self.mode = tk.StringVar(); self.info = tk.StringVar()
        ttk.Radiobutton(side, text="Free - drag and resize", variable=self.mode, value="free", command=self.set_mode).pack(anchor="w", pady=(6, 0))
        ttk.Radiobutton(side, text="Auto grid", variable=self.mode, value="auto", command=self.set_mode).pack(anchor="w")
        ttk.Checkbutton(side, text="Snap to guides", variable=self.snap_on).pack(anchor="w", pady=(6, 0))
        ttk.Label(side, textvariable=self.info, style="Muted.TLabel", wraplength=300, justify="left").pack(anchor="w", pady=10)
        ttk.Button(side, text="Reset layout", command=self.reset_layout).pack(fill="x", pady=(0, 6))
        ttk.Button(side, text="Show on phone", command=self.show_on_phone).pack(fill="x")
        for ev, f in (("<ButtonPress-1>", self.press), ("<B1-Motion>", self.move), ("<ButtonRelease-1>", lambda e: self.release()), ("<MouseWheel>", self.wheel), ("<Key>", self.key)): self.cv.bind(ev, f)
        right = ttk.Frame(self); right.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        self.sc = tk.Canvas(right, bg=BG, highlightthickness=0); bar = ttk.Scrollbar(right, command=self.sc.yview); self.sc.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y"); self.sc.pack(side="left", fill="both", expand=True)
        self.box = ttk.Frame(self.sc); self.win = self.sc.create_window(0, 0, window=self.box, anchor="nw")
        self.box.bind("<Configure>", lambda e: self.sc.configure(scrollregion=self.sc.bbox("all")))
        self.sc.bind("<Configure>", lambda e: self.sc.itemconfigure(self.win, width=e.width))
        self.sc.bind("<Enter>", lambda e: self.sc.bind_all("<MouseWheel>", lambda ev: self.sc.yview_scroll(-1 * (ev.delta // 120), "units")))
        self.sc.bind("<Leave>", lambda e: self.sc.unbind_all("<MouseWheel>"))
        self.load(); self.after(2000, self.watch)

    # -- data
    def load(self):
        try: self.W = json.loads(self.wa.W.read_text(encoding="utf-8"))
        except Exception: self.W = json.loads(json.dumps(self.wa.DEFAULT))
        self.W.setdefault("notify", {"on": False, "secs": 5}); self.mode.set("free" if self.W.get("free") else "auto")
        try: self.mt = self.wa.W.stat().st_mtime
        except OSError: self.mt = 0
        self.build(); self.draw()

    def watch(self):   # changed on the phone (long-press editor) -> refresh here
        try:
            if self.wa.W.stat().st_mtime != self.mt and self.save_id is None: self.load()
        except OSError: pass
        self.after(2000, self.watch)

    def changed(self, rebuild=False):
        if rebuild: self.build()
        self.draw()
        if self.save_id: self.after_cancel(self.save_id)
        self.save_id = self.after(500, self.save)

    def save(self):
        self.save_id = None
        try:
            self.wa.W.write_text(json.dumps(self.W, indent=1), encoding="utf-8"); self.mt = self.wa.W.stat().st_mtime
        except Exception as e: messagebox.showerror("PhoneDeck Studio", f"Could not save: {e}")

    def show_on_phone(self):
        self.save()
        threading.Thread(target=lambda: F.adb("shell", "am", "start", "-n", f"{PKG}/.DeckActivity", "--es", "url", f"http://localhost:{PORT}/idle"), daemon=True).start()

    # -- editor
    def build(self):
        for w in self.box.winfo_children(): w.destroy()
        W, nf = self.W, self.W["notify"]
        top = ttk.Frame(self.box, style="Card.TFrame"); top.pack(fill="x", pady=(0, 10))
        ti = ttk.Frame(top, style="Card.TFrame"); ti.pack(fill="x", padx=16, pady=12)
        ttk.Label(ti, text="Idle screen", style="H.TLabel").grid(row=0, column=0, sticky="w", columnspan=6)
        v1, v2, v3, v4 = tk.StringVar(value=str(W.get("idle_seconds", 60))), tk.BooleanVar(value=bool(W.get("drift", True))), tk.BooleanVar(value=bool(nf.get("on"))), tk.StringVar(value=str(nf.get("secs", 5)))
        def sync(*_):
            try: W["idle_seconds"] = max(0, int(v1.get()))
            except ValueError: pass
            W["drift"] = bool(v2.get()); nf["on"] = bool(v3.get())
            try: nf["secs"] = max(2, min(30, int(v4.get())))
            except ValueError: pass
            self.changed()
        ttk.Label(ti, text="Start after (seconds, 0 = never)", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        sp = ttk.Spinbox(ti, from_=0, to=3600, width=7, textvariable=v1, command=sync); sp.grid(row=1, column=1, padx=8, pady=(8, 0)); sp.bind("<KeyRelease>", sync)
        ttk.Checkbutton(ti, text="Anti burn-in drift", variable=v2, command=sync).grid(row=1, column=2, padx=14, pady=(8, 0))
        ttk.Checkbutton(ti, text="🔔 Song-change notification", variable=v3, command=sync).grid(row=1, column=3, padx=6, pady=(8, 0))
        ttk.Label(ti, text="for", style="CardMuted.TLabel").grid(row=1, column=4, pady=(8, 0))
        sp2 = ttk.Spinbox(ti, from_=2, to=30, width=4, textvariable=v4, command=sync); sp2.grid(row=1, column=5, padx=6, pady=(8, 0)); sp2.bind("<KeyRelease>", sync)
        add = ttk.Frame(self.box); add.pack(fill="x", pady=(0, 8))
        ttk.Button(add, text="＋ Text", command=lambda: self.add("text", {"text": "Hello 👋"})).pack(side="left")
        ttk.Button(add, text="＋ Volume", command=lambda: self.add("volume", {"style": "slider"})).pack(side="left", padx=6)
        for i, w in enumerate(W["widgets"]): self.card(i, w)

    def add(self, typ, opts):
        self.W["widgets"].append({"id": f"{typ[0]}{int(time.time())}", "type": typ, "size": "m", "on": True, "opts": opts}); self.changed(True)

    def card(self, i, w):
        o = w.setdefault("opts", {}); L = self.W["widgets"]
        c = ttk.Frame(self.box, style="Card.TFrame"); c.pack(fill="x", pady=4)
        r = ttk.Frame(c, style="Card.TFrame"); r.pack(fill="x", padx=14, pady=10)
        on = tk.BooleanVar(value=bool(w.get("on", True)))
        ttk.Checkbutton(r, variable=on, command=lambda: (w.__setitem__("on", bool(on.get())), self.changed())).pack(side="left")
        ttk.Label(r, text=IDLE_NAMES.get(w["type"], w["type"]), style="H.TLabel", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(2, 14))
        sz = ttk.Combobox(r, values=["s", "m", "l"], width=3, state="readonly"); sz.set(w.get("size", "m")); sz.pack(side="left")
        sz.bind("<<ComboboxSelected>>", lambda e: (w.__setitem__("size", sz.get()), self.changed()))
        for kind, key, lab, *rest in IDLE_FIELDS.get(w["type"], []):
            if kind == "sel":
                opts, ty = rest[0], (rest[1] if len(rest) > 1 else "")
                cur = str(int(bool(o.get(key)))) if ty == "b" else str(o.get(key, opts[0][0]))
                ttk.Label(r, text=lab, style="CardMuted.TLabel").pack(side="left", padx=(14, 4))
                cb = ttk.Combobox(r, values=[l for _, l in opts], width=18 if w["type"] == "date" else 9, state="readonly"); cb.set(dict(opts).get(cur, opts[0][1])); cb.pack(side="left")
                cb.bind("<<ComboboxSelected>>", lambda e, cb=cb, opts=opts, key=key, ty=ty: (o.__setitem__(key, ([v for v, l in opts if l == cb.get()][0] == "1") if ty == "b" else [v for v, l in opts if l == cb.get()][0]), self.changed()))
            else:
                dflt = bool(rest[0]) if rest else False
                v = tk.BooleanVar(value=bool(o.get(key, dflt)))
                ttk.Checkbutton(r, text=lab, variable=v, command=lambda v=v, key=key: (o.__setitem__(key, bool(v.get())), self.changed())).pack(side="left", padx=(12, 0))
        if w["type"] == "text":
            t = tk.StringVar(value=o.get("text", "")); e = ttk.Entry(r, textvariable=t, width=26); e.pack(side="left", padx=(14, 0))
            e.bind("<KeyRelease>", lambda ev: (o.__setitem__("text", t.get()), self.changed()))
        mv = ttk.Frame(r, style="Card.TFrame"); mv.pack(side="right")
        def swap(j):
            if 0 <= j < len(L): L[i], L[j] = L[j], L[i]; self.changed(True)
        ttk.Button(mv, text="▲", width=3, command=lambda: swap(i - 1)).pack(side="left")
        ttk.Button(mv, text="▼", width=3, command=lambda: swap(i + 1)).pack(side="left", padx=3)
        if w["type"] in ("text", "volume"): ttk.Button(mv, text="🗑", width=3, command=lambda: (L.pop(i), self.changed(True))).pack(side="left")

    # -- preview (a drawing of the phone's idle screen using the chosen styles)
    def colors(self):
        s = self.sa.read(); p = self.pal.get(s.get("theme"), next(iter(self.pal.values()), ["", "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"]))
        return dict(bg=p[1], s1=p[2], s2=p[3], tx=p[4], mu=p[5], ac=s.get("accent") or p[6])

    def rr(self, x1, y1, x2, y2, r, **kw):
        pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
        return self.cv.create_polygon(pts, smooth=True, **kw)

    # -- stage geometry (stage px; the phone uses the same numbers)
    def hs(self, w):
        o, ty = w.get("opts") or {}, w["type"]
        if ty == "stats":
            n = max(1, sum(1 for key in ("cpu", "ram", "disk") if o.get(key, True) is not False) + (1 if o.get("bat") is True else 0))
            return {"rings": 160, "compact": 110}.get(o.get("style", "bars"), 61 + 34 * n)
        if ty == "music": return {"compact": 80, "big": 250}.get(o.get("style", "card"), 110)
        return {"clock": 110, "date": 40, "text": 64, "volume": 76}.get(ty, 60)

    def vis(self): return [w for w in self.W["widgets"] if w.get("on", True)]

    def arrange(self, items):
        """Flow layout, used by Reset layout and the Auto preview: {id: (fx, fy, fk)}."""
        out, x, y, rh = {}, 20, 12, 0
        for w in items:
            c = w["type"] in ("clock", "date"); k = 1.0 if c else 0.8; bw, h = self.BASE[w["type"]] * k, self.hs(w) * k
            if c or x + bw > self.SW - 20:
                if rh: y += rh + 8
                x, rh = 20, 0
            if c: out[w["id"]] = ((self.SW - bw) / 2, y, k); y += h + 8; continue
            out[w["id"]] = (x, y, k); x += bw + 12; rh = max(rh, h)
        return out

    def ensure_free(self):
        miss = [w for w in self.W["widgets"] if "fx" not in w]
        if len(miss) == len(self.W["widgets"]): self.reset_layout(False); return
        for w in miss: w["fx"], w["fy"], w["fk"] = round((self.SW - self.BASE[w["type"]] * .8) / 2), 150, 0.8

    def reset_layout(self, ch=True):
        for i, (fx, fy, fk) in self.arrange(self.vis()).items():
            w = next(w for w in self.W["widgets"] if w["id"] == i); w["fx"], w["fy"], w["fk"] = round(fx), round(fy), fk
        if ch: self.changed()

    def set_mode(self):
        self.W["free"] = self.mode.get() == "free"
        if self.W["free"]: self.ensure_free()
        self.changed()

    def wbox(self, w, lay=None):
        fx, fy, fk = lay or (w.get("fx", 0), w.get("fy", 0), w.get("fk", 1)); S = self.S
        return fx * S, fy * S, self.BASE[w["type"]] * fk * S, self.hs(w) * fk * S

    def draw(self):
        c, k = self.cv, self.colors(); c.delete("all"); c.configure(bg=k["bg"])
        free = bool(self.W.get("free")); items = self.vis()
        if free: self.ensure_free()
        lay = None if free else self.arrange(items)
        if free: self.rulers(c, k)
        for w in items:
            lw = lay[w["id"]] if lay else None
            x, y, cw, h = self.wbox(w, lw); self.fk = lw[2] if lw else w.get("fk", 1); self.piece(w, x, y, cw, h, k)
        sel = self.sel if free and self.sel in items else None
        for kind, v in (self.guides if free else []):      # the lines the dragged widget snapped to
            (c.create_line(v * self.S, 0, v * self.S, self.PH, fill=k["ac"], width=1) if kind == "v" else c.create_line(0, v * self.S, self.PW, v * self.S, fill=k["ac"], width=1))
        if sel:
            x, y, cw, h = self.wbox(sel)
            c.create_rectangle(x, y, x + cw, y + h, outline=k["ac"], width=2); c.create_rectangle(x + cw - 9, y + h - 9, x + cw + 3, y + h + 3, fill=k["ac"], outline="")
        tip = "Drag to move; it snaps to the centre lines, the margins and the other widgets. Drag the corner or scroll the wheel to resize. Arrow keys nudge (Shift = 10)."
        self.info.set(tip + (f"\n{IDLE_NAMES[sel['type']]}: x {sel['fx']}, y {sel['fy']}, size {round(sel.get('fk', 1) * 100)}%" + self.where(sel) if sel else "") if free
                      else "Auto grid: the phone arranges the widgets itself (this preview is approximate). Pick Free to place them yourself.")
        if self.W["notify"].get("on"):
            m = self.PW / 2; self.rr(m - 130, 8, m + 130, 54, 14, fill=k["s2"], outline=""); self.rr(m - 124, 14, m - 88, 48, 8, fill=k["s1"], outline="")
            c.create_text(m - 78, 22, text="NOW PLAYING", anchor="w", fill=k["mu"], font=("Segoe UI", 6, "bold")); c.create_text(m - 78, 36, text="Midnight City", anchor="w", fill=k["tx"], font=("Segoe UI", 9, "bold"))

    # -- mouse: move / resize in Free mode
    def press(self, e):
        if not self.W.get("free"): return
        self.sel = None; self.cv.focus_set()
        for w in reversed(self.vis()):
            x, y, cw, h = self.wbox(w)
            if x <= e.x <= x + cw and y <= e.y <= y + h:
                self.sel = w; self.drag = ("size" if e.x > x + cw - 18 and e.y > y + h - 18 else "move", e.x - x, e.y - y); break
        self.draw()

    def move(self, e):
        w = self.sel
        if not (self.W.get("free") and w and self.drag): return
        S, bw = self.S, self.BASE[w["type"]]
        if self.drag[0] == "size": w["fk"] = round(max(.3, min(3, (e.x - w["fx"] * S) / (bw * S))) * 20) / 20
        else:
            fk = w.get("fk", 1); wd, ht = bw * fk, self.hs(w) * fk
            fx, fy = (e.x - self.drag[1]) / S, (e.y - self.drag[2]) / S
            self.guides = []
            if self.snap_on.get(): fx, fy = self.snap(w, fx, fy, wd, ht)
            w["fx"], w["fy"] = round(max(0, min(self.SW - wd, fx))), round(max(0, min(self.SH - ht, fy)))
        self.changed()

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
            fk = o.get("fk", 1); x, y, wd, ht = o["fx"], o["fy"], self.BASE[o["type"]] * fk, self.hs(o) * fk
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
        fk = w.get("fk", 1); wd, ht = self.BASE[w["type"]] * fk, self.hs(w) * fk; out = []
        if abs(w["fx"] + wd / 2 - self.SW / 2) < 1.5: out.append("centred left-right")
        if abs(w["fy"] + ht / 2 - self.SH / 2) < 1.5: out.append("centred up-down")
        return ("  -  " + ", ".join(out)) if out else ""

    def release(self):
        self.drag = None; self.guides = []; self.draw()

    def key(self, e):
        w = self.sel; d = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.get(e.keysym)
        if not (self.W.get("free") and w and d): return
        n = 10 if e.state & 1 else 1; fk = w.get("fk", 1)
        w["fx"] = round(max(0, min(self.SW - self.BASE[w["type"]] * fk, w["fx"] + d[0] * n))); w["fy"] = round(max(0, min(self.SH - self.hs(w) * fk, w["fy"] + d[1] * n))); self.changed()

    def wheel(self, e):
        w = self.sel
        if self.W.get("free") and w: w["fk"] = round(max(.3, min(3, w.get("fk", 1) + (.05 if e.delta > 0 else -.05))) * 20) / 20; self.changed()

    def fz(self, fam, size, *rest): return (fam, max(5, round(size * self.z))) + rest

    def piece(self, w, x, y, cw, h, k):
        c, o, t = self.cv, w.get("opts") or {}, w["type"]; cx = x + cw / 2; self.z = z = cw / 276
        if t == "clock":
            now = time.localtime(); hh = now.tm_hour
            if o.get("h12"): hh = hh % 12 or 12
            s = f"{hh:02d}" if not o.get("h12") else str(hh); s += f":{now.tm_min:02d}" + (f":{now.tm_sec:02d}" if o.get("sec") else "")
            st = o.get("style", "thin"); px = -max(8, round(110 * self.S * self.fk)); font = ("Consolas", px, "normal") if st == "mono" else ("Segoe UI", px, "bold") if st == "bold" else ("Segoe UI Light", px)
            ap = bool(o.get("h12") and o.get("ampm", True)); tw = tkfont.Font(font=font).measure(s)
            c.create_text(cx - (20 * z if ap else 0), y + h / 2, text=s, fill=k["tx"], font=font)
            if ap: c.create_text(cx - 20 * z + tw / 2 + 6, y + h / 2 - 12 * z, anchor="w", text="PM" if now.tm_hour >= 12 else "AM", fill=k["mu"], font=self.fz("Segoe UI", 9, "bold"))
        elif t == "date":
            f = {"long": "%A, %d %B", "short": "%a %d %b", "numeric": "%d/%m/%Y"}.get(o.get("fmt", "long"), "%A, %d %B")
            c.create_text(cx, y + h / 2, text=time.strftime(f), fill=k["mu"], font=("Segoe UI", -max(8, round(30 * self.S * self.fk))))
        elif t == "text": self.rr(x, y, x + cw, y + h, 14, fill=k["s1"], outline=""); c.create_text(cx, y + h / 2, text=o.get("text", ""), fill=k["tx"], font=self.fz("Segoe UI", 11), width=cw - 20)
        elif t == "stats": self.stats(o, x, y, cw, h, k)
        elif t == "music": self.music(o.get("style", "card"), x, y, cw, h, k)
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
                c.create_text(cx, cy, text=f"{val[n_]}%", fill=k["tx"], font=self.fz("Segoe UI", 9, "bold")); c.create_text(cx, cy + r + 12 * self.z, text=lab[n_], fill=k["mu"], font=self.fz("Segoe UI", 7, "bold"))
        elif st == "compact":
            step = cw / len(keys)
            for i, n_ in enumerate(keys):
                c.create_text(x + step * (i + .5), y + h / 2 - 6 * self.z, text=f"{val[n_]}%", fill=k["tx"], font=self.fz("Segoe UI Light", 20)); c.create_text(x + step * (i + .5), y + h / 2 + 18 * self.z, text=lab[n_], fill=k["mu"], font=self.fz("Segoe UI", 7, "bold"))
        else:
            rh = (h - 16 * self.z) / len(keys)
            for i, n_ in enumerate(keys):
                yy = y + 8 * self.z + rh * (i + .5); c.create_text(x + 12 * self.z, yy, text=lab[n_], anchor="w", fill=k["mu"], font=self.fz("Segoe UI", 8, "bold")); x1, x2 = x + 62 * self.z, x + cw - 40 * self.z
                if st == "spark":
                    import math; pts = []
                    for j in range(24): pts += [x1 + (x2 - x1) * j / 23, yy + 6 * self.z - (val[n_] / 100 * 12 + 4 * math.sin(j / 3 + i)) * self.z]
                    c.create_line(*pts, fill=k["ac"], width=2, smooth=True)
                else:
                    c.create_line(x1, yy, x2, yy, fill=k["s2"], width=7, capstyle="round"); c.create_line(x1, yy, x1 + (x2 - x1) * val[n_] / 100, yy, fill=k["ac"], width=7, capstyle="round")
                c.create_text(x + cw - 10 * self.z, yy, text=f"{val[n_]}%", anchor="e", fill=k["mu"], font=self.fz("Segoe UI", 8))

    def music(self, st, x, y, cw, h, k):
        c, z = self.cv, self.z; self.rr(x, y, x + cw, y + h, 14 * z, fill=k["s1"], outline="")
        if st == "big":
            s = 100 * z; self.rr(x + cw / 2 - s / 2, y + 10 * z, x + cw / 2 + s / 2, y + 10 * z + s, 12 * z, fill=k["s2"], outline="")
            c.create_text(x + cw / 2, y + 126 * z, text="Midnight City", fill=k["tx"], font=self.fz("Segoe UI", 11, "bold")); c.create_text(x + cw / 2, y + 144 * z, text="M83", fill=k["mu"], font=self.fz("Segoe UI", 9))
            yy = y + h - 14 * z
        else:
            s = (28 if st == "compact" else 48) * z; self.rr(x + 10 * z, y + 10 * z, x + 10 * z + s, y + 10 * z + s, 8 * z, fill=k["s2"], outline="")
            c.create_text(x + 22 * z + s, y + 18 * z, text="Midnight City", anchor="w", fill=k["tx"], font=self.fz("Segoe UI", 10 if st == "card" else 9, "bold")); c.create_text(x + 22 * z + s, y + 34 * z, text="M83", anchor="w", fill=k["mu"], font=self.fz("Segoe UI", 8))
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
        self.names = {v[0]: k for k, v in self.pal.items()}
        self.v = {"theme": tk.StringVar(), "accent": tk.StringVar(), "art": tk.BooleanVar(), "style": tk.StringVar(), "idle": tk.StringVar(), "hap": tk.BooleanVar(), "hms": tk.StringVar(), "lead": tk.StringVar()}
        outer = ttk.Frame(self); outer.pack(anchor="nw", padx=26, pady=20)
        box = ttk.Frame(outer); box.pack(side="left", anchor="n")
        self.wall_ui(ttk.Frame(outer, style="Card.TFrame"))
        ttk.Label(box, text="Appearance - shared with the phone", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(box, text="Changes show on the phone within 2 seconds, and changes made on the phone show here.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 8))
        def row(t, w):
            ttk.Label(box, text=t, style="Muted.TLabel").pack(anchor="w", pady=(12, 2)); w.pack(anchor="w")
        th = ttk.Combobox(box, textvariable=self.v["theme"], values=list(self.names), state="readonly", width=22)
        th.bind("<<ComboboxSelected>>", lambda e: self.set({"theme": self.names[self.v["theme"].get()], "accent": None})); row("Theme", th)
        self.cv = tk.Canvas(box, width=380, height=64, bg=BG, highlightthickness=0); self.cv.pack(anchor="w", pady=(8, 0))
        af = ttk.Frame(box); ttk.Entry(af, textvariable=self.v["accent"], width=12).pack(side="left")
        ttk.Button(af, text="Pick…", command=self.pick).pack(side="left", padx=6)
        ttk.Button(af, text="Use theme color", command=lambda: self.set({"accent": None})).pack(side="left"); row("Accent color (blank = theme)", af)
        ttk.Checkbutton(box, text="Accent follows the album cover (Music page)", variable=self.v["art"],
                        command=lambda: self.set({"artAccent": bool(self.v["art"].get())})).pack(anchor="w", pady=(14, 0))
        ttk.Checkbutton(box, text="Vibrate when a button is pressed on the phone", variable=self.v["hap"],
                        command=lambda: self.set({"haptics": bool(self.v["hap"].get())})).pack(anchor="w", pady=(10, 0))
        hm = ttk.Combobox(box, textvariable=self.v["hms"], values=["Light", "Medium", "Strong"], state="readonly", width=12)
        hm.bind("<<ComboboxSelected>>", lambda e: self.set({"hapticMs": {"Light": 8, "Medium": 14, "Strong": 26}[self.v["hms"].get()]})); row("Vibration strength", hm)
        ls = ttk.Combobox(box, textvariable=self.v["style"], values=["auto", "flow", "stage"], state="readonly", width=12)
        ls.bind("<<ComboboxSelected>>", lambda e: self.set({"lyricStyle": self.v["style"].get()})); row("Lyrics style (auto = full-screen on choruses)", ls)
        ld = ttk.Spinbox(box, from_=-2.0, to=2.0, increment=0.05, width=8, textvariable=self.v["lead"], format="%.2f", command=self.lead); ld.bind("<Return>", lambda e: self.lead())
        row("Lyrics timing, all songs (seconds; + = lyrics appear earlier. Try +0.20 to +0.40 on Bluetooth headphones)", ld)
        ii = ttk.Spinbox(box, from_=0, to=3600, width=8, textvariable=self.v["idle"], command=self.idle); ii.bind("<Return>", lambda e: self.idle())
        row("Idle screen after (seconds, 0 = never)", ii)
        self.v["min"] = tk.BooleanVar(value=MIN)
        ttk.Checkbutton(box, text="Minimal look for this Studio window (it reopens). The phone has its own switch: Controls > Interface.", variable=self.v["min"], command=self.minimal).pack(anchor="w", pady=(14, 0))
        self.mt = 0; self.load(); self.after(2000, self.watch)

    def wall_ui(self, card):
        card.pack(side="left", anchor="n", padx=(48, 0))
        inner = ttk.Frame(card, style="Card.TFrame"); inner.pack(padx=20, pady=18)
        ttk.Label(inner, text="Wallpaper", style="H.TLabel").pack(anchor="w")
        ttk.Label(inner, text="Shown behind the deck, files, TV remote and idle screens.", style="CardMuted.TLabel").pack(anchor="w", pady=(2, 10))
        self.wc = tk.Canvas(inner, width=300, height=132, bg=S1, highlightthickness=0); self.wc.pack()
        bf = ttk.Frame(inner, style="Card.TFrame"); bf.pack(fill="x", pady=10)
        ttk.Button(bf, text="Choose image…", style="Accent.TButton", command=self.choose_wall).pack(side="left", expand=True, fill="x")
        ttk.Button(bf, text="Remove", command=self.clear_wall).pack(side="left", padx=(6, 0))
        self.wd, self.wb = tk.IntVar(value=45), tk.IntVar(value=0)
        for t, var, hi, key in (("Darken", self.wd, 80, "wallDim"), ("Blur", self.wb, 20, "wallBlur")):
            ttk.Label(inner, text=t, style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))
            sc = ttk.Scale(inner, from_=0, to=hi, variable=var, length=300); sc.pack(fill="x")
            sc.bind("<ButtonRelease-1>", lambda e, v=var, k=key: self.set({k: int(float(v.get()))}))
        self.wphoto = None

    def choose_wall(self):
        p = filedialog.askopenfilename(parent=self, title="Choose a wallpaper", filetypes=[("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")])
        if not p: return
        try:
            import media_api
            self.set({"wallpaper": media_api.save_wall(p)})
        except Exception as e: messagebox.showerror("PhoneDeck Studio", f"Couldn't use that image:\n{e}", parent=self)

    def clear_wall(self):
        import media_api
        media_api.clear_wall(); self.set({"wallpaper": ""})

    def draw_wall(self, s):
        c = self.wc; c.delete("all"); c.create_rectangle(0, 0, 300, 132, fill=BG, outline=S2)
        f = ROOT / "wallpapers" / s.get("wallpaper", "")
        if s.get("wallpaper") and f.is_file():
            try:
                from PIL import Image, ImageTk, ImageOps, ImageEnhance
                im = ImageOps.fit(Image.open(f).convert("RGB"), (300, 132))
                im = ImageEnhance.Brightness(im).enhance(1 - int(s.get("wallDim", 45)) / 100)
                self.wphoto = ImageTk.PhotoImage(im); c.create_image(0, 0, image=self.wphoto, anchor="nw"); return
            except Exception: pass
        c.create_text(150, 66, text="No wallpaper", fill=MU)

    def minimal(self):
        try:
            if self.v["min"].get(): UI_FLAG.write_text("minimal")
            elif UI_FLAG.exists(): UI_FLAG.unlink()
        except OSError as e: return messagebox.showerror("PhoneDeck Studio", f"Couldn't save the look:\n{e}", parent=self)
        reopen_studio(self.winfo_toplevel())

    def lead(self):
        try: self.set({"lyricLead": max(-2.0, min(2.0, round(float(self.v["lead"].get()) * 20) / 20))})
        except ValueError: pass

    def set(self, patch):
        try: self.sa.update(patch)
        except Exception as e: messagebox.showerror("PhoneDeck Studio", str(e))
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
            self.cv.create_rectangle(i * 76, 0, i * 76 + 70, 60, fill=c, outline=S2)
        try: self.mt = self.sa.SET.stat().st_mtime
        except OSError: pass

    def watch(self):
        try:
            if self.sa.SET.stat().st_mtime != self.mt: self.load()
        except OSError: pass
        self.after(2000, self.watch)

# ------------------------------------------------------------------ app
def main():
    try:
        from tkinterdnd2 import TkinterDnD
        root, dnd = TkinterDnD.Tk(), True
    except Exception:
        root, dnd = tk.Tk(), False
    root.title("PhoneDeck Studio"); root.minsize(1000, 700); root.configure(bg=BG)
    root.geometry("1200x780+%d+%d" % (max(0, (root.winfo_screenwidth() - 1200) // 2), max(0, (root.winfo_screenheight() - 820) // 2)))
    st = ttk.Style(root); st.theme_use("clam")
    st.configure(".", background=BG, foreground=TX, fieldbackground=S2, bordercolor=S2, lightcolor=S2, darkcolor=S2, font=("Segoe UI", 10))
    st.configure("Muted.TLabel", foreground=MU)
    st.configure("Card.TFrame", background=S1); st.configure("Card.TLabel", background=S1)
    st.configure("CardMuted.TLabel", background=S1, foreground=MU); st.configure("H.TLabel", background=S1, font=("Segoe UI", 13, "bold"))
    st.configure("TButton", background=S2, foreground=TX, padding=(12, 7), borderwidth=0, focuscolor=S2)
    st.map("TButton", background=[("active", "#323c55")])
    st.configure("Accent.TButton", background=AC, foreground="#0b0f19", font=("Segoe UI", 10, "bold"))
    st.map("Accent.TButton", background=[("active", "#a5b4fc")], foreground=[("active", "#0b0f19")])
    st.configure("TCheckbutton", background=BG, focuscolor=BG); st.map("TCheckbutton", background=[("active", BG)])
    st.configure("TScale", background=AC, troughcolor=S2, bordercolor=S2, lightcolor=AC, darkcolor=AC); st.map("TScale", background=[("active", "#a5b4fc")])
    st.configure("TCheckbutton", indicatorcolor=S2, indicatorbackground=S2); st.map("TCheckbutton", indicatorcolor=[("selected", AC)], indicatorbackground=[("selected", AC)])
    st.configure("TSpinbox", arrowcolor=TX)
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(12, 8, 12, 0))
    st.configure("TNotebook.Tab", background=BG, foreground=MU, padding=(20, 9), borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG, font=("Segoe UI", 10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", S1), ("active", S1)], foreground=[("selected", AC), ("active", TX)])
    st.map("TCombobox", fieldbackground=[("readonly", S2)], foreground=[("readonly", TX)], selectbackground=[("readonly", S2)],
           selectforeground=[("readonly", TX)], background=[("readonly", S2), ("active", S2)])
    st.configure("Treeview", background=S1, fieldbackground=S1, foreground=TX, rowheight=30, borderwidth=0)
    st.configure("Treeview.Heading", background=S2, foreground=TX, relief="flat")
    st.map("Treeview", background=[("selected", AC)], foreground=[("selected", "#111")])
    st.configure("TEntry", insertcolor=TX); st.configure("TCombobox", arrowcolor=TX)
    root.option_add("*TCombobox*Listbox.background", S2); root.option_add("*TCombobox*Listbox.selectBackground", AC); root.option_add("*TCombobox*Listbox.selectForeground", "#0b0f19"); root.option_add("*TCombobox*Listbox.foreground", TX)
    if MIN:   # flat and quiet: the primary button is just text on a surface, tabs get an underline-style look
        st.configure("Accent.TButton", background=S2, foreground=AC); st.map("Accent.TButton", background=[("active", "#2a2e36")], foreground=[("active", AC)])
        st.map("TButton", background=[("active", "#2a2e36")]); st.configure("TNotebook.Tab", padding=(16, 8), font=("Segoe UI", 10))
        st.configure("Treeview", rowheight=28); st.map("Treeview", background=[("selected", S2)], foreground=[("selected", AC)])
    nb = ttk.Notebook(root); nb.pack(fill="both", expand=True)
    fi, ft = FilesTab(nb), FeaturesTab(nb, dnd)
    nb.add(LayoutTab(nb), text="  Deck layout  "); nb.add(LiveTab(nb), text="  Live phone  "); nb.add(IdleTab(nb), text="  Idle screen  ")
    nb.add(fi, text="  Phone files  "); nb.add(ft, text="  Features  ")
    nb.add(AppearanceTab(nb), text="  Appearance  "); nb.add(GitHubTab(nb), text="  GitHub  ")
    if dnd:   # drop files anywhere: on the Phone files tab they upload to the phone, elsewhere they install as features
        from tkinterdnd2 import DND_FILES
        def dropped(e):
            files = root.tk.splitlist(e.data)
            if nb.select() == str(fi): fi.upload_paths(files)
            else: nb.select(ft); ft.install(files)
        root.drop_target_register(DND_FILES); root.dnd_bind("<<Drop>>", dropped)
    root.mainloop()

if __name__ == "__main__":
    main()
