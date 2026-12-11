"""PhoneDeck Studio: edit the deck layout and manage the phone's files, from the PC."""
import json, os, re, shutil, tempfile, threading, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
from paths import ROOT
import files_api as F

CFG = ROOT / "buttons.json"
BG, S1, S2, TX, MU, AC = "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"
ACTIONS = ["launch", "url", "cmd", "hotkey", "plugin", "open", "audio"]
HINTS = {"launch": "App name or path, e.g. chrome", "url": "https://...", "cmd": "Command to run",
         "hotkey": "Keys separated by commas: ctrl,shift,esc", "plugin": "Plugin file name (no .py)",
         "open": "Deck page, e.g. /music", "audio": "Nothing needed (toggles phone speaker)"}
CONVERT = ["pdf", "docx", "png", "jpg"]

def fmt(n):
    return f"{n/1e9:.1f} GB" if n > 1e9 else f"{n/1e6:.1f} MB" if n > 1e6 else f"{max(1, round(n/1e3))} KB"

# ------------------------------------------------------------------ layout editor
class LayoutTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.cfg, self.page, self.sel = {"columns": 4, "buttons": []}, None, None
        self.v = {k: tk.StringVar() for k in ("label", "icon", "page", "color", "type", "target", "extra")}
        self.cols = tk.IntVar(value=4)
        left = ttk.Frame(self); left.pack(side="left", fill="both", expand=True, padx=14, pady=14)
        bar = ttk.Frame(left); bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, text="Page:").pack(side="left")
        self.pages = ttk.Combobox(bar, state="readonly", width=16); self.pages.pack(side="left", padx=6)
        self.pages.bind("<<ComboboxSelected>>", lambda e: self.set_page(self.pages.get()))
        ttk.Button(bar, text="New page", command=self.new_page).pack(side="left")
        ttk.Label(bar, text="    Columns:").pack(side="left")
        ttk.Spinbox(bar, from_=2, to=8, width=4, textvariable=self.cols, command=self.on_cols).pack(side="left", padx=6)
        ttk.Button(bar, text="Reload", command=self.reload).pack(side="right")
        self.board = tk.Frame(left, bg=BG, highlightthickness=1, highlightbackground=S2)
        self.board.pack(fill="both", expand=True)

        right = ttk.Frame(self, width=300); right.pack(side="right", fill="y", padx=(0, 14), pady=14)
        ttk.Label(right, text="Selected button", font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 8))
        def row(text, w):
            ttk.Label(right, text=text, style="Muted.TLabel").pack(anchor="w", pady=(8, 2)); w.pack(fill="x")
        row("Label", ttk.Entry(right, textvariable=self.v["label"]))
        row("Icon (emoji)", ttk.Entry(right, textvariable=self.v["icon"]))
        self.pagebox = ttk.Combobox(right, textvariable=self.v["page"]); row("Page", self.pagebox)
        cf = ttk.Frame(right)
        ttk.Entry(cf, textvariable=self.v["color"]).pack(side="left", fill="x", expand=True)
        ttk.Button(cf, text="Pick…", command=self.pick).pack(side="left", padx=(6, 0)); row("Color", cf)
        tb = ttk.Combobox(right, textvariable=self.v["type"], values=ACTIONS, state="readonly")
        tb.bind("<<ComboboxSelected>>", lambda e: self.hint()); row("Action", tb)
        self.hintl = ttk.Label(right, text="", style="Muted.TLabel", wraplength=280); self.hintl.pack(anchor="w", pady=(4, 0))
        row("Target / keys / plugin name", ttk.Entry(right, textvariable=self.v["target"]))
        row("Plugin args (JSON, optional)", ttk.Entry(right, textvariable=self.v["extra"]))
        bf = ttk.Frame(right); bf.pack(fill="x", pady=(18, 0))
        ttk.Button(bf, text="Apply & save", command=self.apply).pack(fill="x")
        ttk.Button(bf, text="＋ Add button", command=self.add).pack(fill="x", pady=4)
        mv = ttk.Frame(bf); mv.pack(fill="x")
        ttk.Button(mv, text="◀ Move", command=lambda: self.move(-1)).pack(side="left", expand=True, fill="x")
        ttk.Button(mv, text="Move ▶", command=lambda: self.move(1)).pack(side="left", expand=True, fill="x", padx=(4, 0))
        ttk.Button(bf, text="Delete", command=self.delete).pack(fill="x", pady=(4, 0))
        ttk.Label(right, text="Changes are saved to buttons.json and show on the phone within 2 seconds.",
                  style="Muted.TLabel", wraplength=280).pack(anchor="w", pady=(16, 0))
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

    # -- preview
    def color(self, c):
        try: self.winfo_rgb(c); return c
        except Exception: return "#374151"

    def draw(self):
        for w in self.board.winfo_children(): w.destroy()
        items = [b for b in self.cfg["buttons"] if (b.get("page") or "Main") == self.page]
        n = max(2, int(self.cfg.get("columns", 4)))
        for c in range(n): self.board.columnconfigure(c, weight=1, uniform="k")
        for r in range((len(items) + n - 1) // n + 1): self.board.rowconfigure(r, weight=1, uniform="r")
        for i, b in enumerate(items):
            col = self.color(b.get("color") or "#374151")
            f = tk.Frame(self.board, bg=col, highlightthickness=3, cursor="hand2",
                         highlightbackground=AC if b is self.sel else col)
            f.grid(row=i // n, column=i % n, sticky="nsew", padx=6, pady=6)
            ic = tk.Label(f, text=b.get("icon") or "⬛", bg=col, fg="white", font=("Segoe UI Emoji", 24)); ic.pack(expand=True, pady=(12, 0))
            tx = tk.Label(f, text=b.get("label", ""), bg=col, fg="white", font=("Segoe UI", 10, "bold")); tx.pack(pady=(0, 12))
            for w in (f, ic, tx): w.bind("<Button-1>", lambda e, b=b: self.select(b))

    def select(self, b):
        self.sel = b; self.fill(b); self.draw()

    # -- form
    def hint(self): self.hintl.config(text=HINTS.get(self.v["type"].get(), ""))

    def fill(self, b):
        v = self.v
        if not b:
            for k in v: v[k].set("")
            v["page"].set(self.page or ""); v["type"].set("launch"); v["color"].set("#2563eb"); self.hint(); return
        a = b.get("action", {}); t = a.get("type", "launch")
        v["label"].set(b.get("label", "")); v["icon"].set(b.get("icon", "")); v["page"].set(b.get("page") or "Main")
        v["color"].set(b.get("color", "#374151")); v["type"].set(t)
        v["target"].set(",".join(a.get("keys", [])) if t == "hotkey" else a.get("name", "") if t == "plugin" else a.get("target", ""))
        v["extra"].set(json.dumps(a["args"]) if a.get("args") else ""); self.hint()

    def action(self):
        t, val = self.v["type"].get(), self.v["target"].get().strip(); a = {"type": t}
        if t == "hotkey": a["keys"] = [k.strip() for k in val.split(",") if k.strip()]
        elif t == "plugin":
            a["name"] = val; ex = self.v["extra"].get().strip()
            if ex: a["args"] = json.loads(ex)
        elif t != "audio": a["target"] = val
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
        top = ttk.Frame(self); top.pack(fill="x", padx=18, pady=(16, 6))
        ttk.Label(top, text="Add a feature: just drag the file into this window", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(top, wraplength=1000, style="Muted.TLabel",
                  text=".py = plugin button   ·   .html = new page   ·   .zip = feature package   ·   .apk = phone app update   ·   "
                       "a core file such as music.html = update it.   The phone updates by itself. Only add files you trust.").pack(anchor="w", pady=(2, 8))
        tk.Label(top, bg=S1, fg=MU, font=("Segoe UI", 12), height=3, bd=2, relief="groove",
                 text="⬇   Drop feature files anywhere in this window" if dnd else
                      "Drag & drop needs:  pip install tkinterdnd2      (use “Add file…” for now)").pack(fill="x")
        bar = ttk.Frame(self); bar.pack(fill="x", padx=18, pady=8)
        for t, c in (("Add file…", self.pick), ("Turn on / off", self.toggle), ("Remove", self.remove), ("Refresh", self.refresh)):
            ttk.Button(bar, text=t, command=c).pack(side="left", padx=(0, 6))
        self.tree = ttk.Treeview(self, columns=("type", "state"), height=9, selectmode="browse")
        for c, t, w in (("#0", "Feature", 380), ("type", "Type", 130), ("state", "State", 90)):
            self.tree.heading(c, text=t, anchor="w"); self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="x", padx=18)
        self.log = tk.Text(self, height=8, bg=S1, fg=TX, relief="flat", wrap="word", insertbackground=TX)
        self.log.pack(fill="both", expand=True, padx=18, pady=12)
        self.refresh()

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
                m = self.fa.install(f); self.after(0, lambda m=m: self.say("•  " + m))
            self.after(0, self.refresh)
        threading.Thread(target=work, daemon=True).start()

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
        ttk.Button(bf, text="Push now", command=self.push).pack(side="left", padx=8)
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

# ------------------------------------------------------------------ appearance (shared with the phone)
class AppearanceTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        import sync_api, widgets_api
        self.sa, self.wa = sync_api, widgets_api
        try: self.pal = json.loads((ROOT / "palettes.json").read_text(encoding="utf-8"))
        except Exception: self.pal = {"midnight": ["Midnight", "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"]}
        self.names = {v[0]: k for k, v in self.pal.items()}
        self.v = {"theme": tk.StringVar(), "accent": tk.StringVar(), "art": tk.BooleanVar(), "style": tk.StringVar(), "idle": tk.StringVar(), "hap": tk.BooleanVar(), "hms": tk.StringVar()}
        box = ttk.Frame(self); box.pack(anchor="nw", padx=26, pady=20)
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
        ii = ttk.Spinbox(box, from_=0, to=3600, width=8, textvariable=self.v["idle"], command=self.idle); ii.bind("<Return>", lambda e: self.idle())
        row("Idle screen after (seconds, 0 = never)", ii)
        self.mt = 0; self.load(); self.after(2000, self.watch)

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
        self.v["art"].set(bool(s["artAccent"])); self.v["style"].set(s["lyricStyle"])
        self.v["hap"].set(bool(s["haptics"])); self.v["hms"].set({8: "Light", 14: "Medium", 26: "Strong"}.get(s["hapticMs"], "Medium"))
        try: self.v["idle"].set(str(json.loads(self.wa.W.read_text(encoding="utf-8")).get("idle_seconds", 60)))
        except Exception: self.v["idle"].set("60")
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
    root.title("PhoneDeck Studio"); root.geometry("1120x700"); root.minsize(900, 560); root.configure(bg=BG)
    st = ttk.Style(root); st.theme_use("clam")
    st.configure(".", background=BG, foreground=TX, fieldbackground=S1, bordercolor=S2, lightcolor=S2, darkcolor=S2, font=("Segoe UI", 10))
    st.configure("Muted.TLabel", foreground=MU)
    st.configure("TButton", background=S2, foreground=TX, padding=(10, 6), borderwidth=0)
    st.map("TButton", background=[("active", AC)], foreground=[("active", "#111")])
    st.configure("TNotebook", background=BG, borderwidth=0); st.configure("TNotebook.Tab", background=S1, foreground=MU, padding=(18, 8))
    st.map("TNotebook.Tab", background=[("selected", S2)], foreground=[("selected", TX)])
    st.configure("Treeview", background=S1, fieldbackground=S1, foreground=TX, rowheight=30, borderwidth=0)
    st.configure("Treeview.Heading", background=S2, foreground=TX, relief="flat")
    st.map("Treeview", background=[("selected", AC)], foreground=[("selected", "#111")])
    st.configure("TEntry", insertcolor=TX); st.configure("TCombobox", arrowcolor=TX)
    root.option_add("*TCombobox*Listbox.background", S1); root.option_add("*TCombobox*Listbox.foreground", TX)
    nb = ttk.Notebook(root); nb.pack(fill="both", expand=True)
    fi, ft = FilesTab(nb), FeaturesTab(nb, dnd)
    nb.add(LayoutTab(nb), text="  Deck layout  "); nb.add(fi, text="  Phone files  "); nb.add(ft, text="  Features  ")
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
