"""The GitHub page: this PC's own link to the repository, and the button that sends a new version to everyone. Only on the PC where DECK is made; not part of DECK-Setup.exe."""
import threading
import tkinter as tk
from tkinter import ttk, filedialog
from studio import S2, TX, Btn, Chk, Ent, card, wrap

class GitHubTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        import git_sync, sync_api
        self.g, self.sa = git_sync, sync_api
        s = sync_api.read()
        self.repo = tk.StringVar(value=s.get("githubRepo") or git_sync.guess()); self.auto = tk.BooleanVar(value=bool(s.get("githubAuto")))
        self.msg = tk.StringVar(value=s.get("githubLast", ""))
        o, box = card(self, "Update your repository by itself", "New features, your deck layout and the feature list in README.md are committed and pushed about a minute after you stop changing things. "
                      "Needs Git installed and the repository cloned on this PC."); o.pack(fill="x", padx=18, pady=16)
        ttk.Label(box, text="Repository folder on this PC (the one that contains .git)", style="CardMuted.TLabel").pack(anchor="w", pady=(4, 3))
        row = ttk.Frame(box, style="Card.TFrame"); row.pack(fill="x")
        Btn(row, text="Browse…", command=self.browse).pack(side="right", padx=(8, 0)); Ent(row, textvariable=self.repo).pack(side="left", fill="x", expand=True)
        Chk(box, text="Push automatically after changes", variable=self.auto, command=self.save).pack(anchor="w", pady=14)
        bf = ttk.Frame(box, style="Card.TFrame"); bf.pack(anchor="w")
        Btn(bf, text="Push now", style="Accent.TButton", command=self.push).pack(side="left"); Btn(bf, text="Save", command=self.save).pack(side="left", padx=8)
        wrap(ttk.Label(box, textvariable=self.msg, style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(14, 0))
        PublishCard(self).pack(fill="x", padx=18, pady=(0, 16))
        self.after(3000, self.tick)

    def browse(self):
        d = filedialog.askdirectory(parent=self, title="Choose your local repo folder")
        if d: self.repo.set(d); self.save()

    def save(self):
        self.sa.update({"githubRepo": self.repo.get().strip(), "githubAuto": bool(self.auto.get())})

    def push(self):
        self.save(); self.msg.set("Pushing…")
        threading.Thread(target=lambda: self.after(0, lambda m=self.g.sync("Update from DECK"): self.msg.set(m)), daemon=True).start()

    def tick(self):
        s = self.sa.read().get("githubLast", "")
        if s and self.msg.get() != "Pushing…": self.msg.set(s)
        self.after(3000, self.tick)

class PublishCard(ttk.Frame):
    """Two steps on purpose: first see what people would get, then send it."""
    def __init__(self, parent):
        super().__init__(parent); import updater
        o, i = card(self, "Send an update to everyone", "Puts everything you changed into a new version. People see it on their Updates page and install it with one button. Your own buttons, settings and keys are not included."); o.pack(fill="x")
        self.msg = tk.StringVar(value=f"The last version from this PC is {updater.VERSION}."); wrap(ttk.Label(i, textvariable=self.msg, style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(0, 10))
        self.form = f = ttk.Frame(i, style="Card.TFrame"); self.ver = tk.StringVar()
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x"); ttk.Label(r, text="Version", style="Card.TLabel").pack(side="left"); Ent(r, textvariable=self.ver, width=10).pack(side="left", padx=10)
        ttk.Label(f, text="What's new, one thing per line (this is what people read)", style="CardMuted.TLabel").pack(anchor="w", pady=(10, 3))
        self.notes = tk.Text(f, height=4, bg=S2, fg=TX, insertbackground=TX, relief="flat", wrap="word", highlightthickness=0, padx=8, pady=6, font=("Segoe UI", 10)); self.notes.pack(fill="x")
        self.row = b = ttk.Frame(i, style="Card.TFrame"); b.pack(anchor="w", pady=(4, 0))
        self.go = Btn(b, text="Publish to everyone", style="Accent.TButton", command=self.send); self.see = Btn(b, text="See what changed", command=self.look); self.see.pack(side="left")

    def job(self, fn, done):
        self.see.state(["disabled"]); self.go.state(["disabled"])
        def work():
            try: r, e = fn(), None
            except Exception as x: r, e = None, x
            def end(): self.see.state(["!disabled"]); self.go.state(["!disabled"]); self.msg.set(str(e)) if e else done(r)
            self.after(0, end)
        threading.Thread(target=work, daemon=True).start()

    def look(self):
        import publish
        self.msg.set("Looking at what changed…"); self.job(publish.plan, self.show)

    def show(self, p):
        n = len(p["changes"])
        if not n: self.form.pack_forget(); self.go.pack_forget(); return self.msg.set("Nothing changed since the last version, so there is nothing to send.")
        self.msg.set(f"{n} file{'s' if n > 1 else ''} changed: " + ", ".join(p["changes"][:12]) + (f" and {n - 12} more" if n > 12 else "") + ".")
        self.ver.set(p["version"])
        if p["new"] and not self.notes.get("1.0", "end").strip(): self.notes.insert("1.0", "\n".join("New: " + x for x in p["new"]))
        self.form.pack(fill="x", pady=(0, 12), before=self.row); self.go.pack(side="left", padx=(0, 8), before=self.see)

    def send(self):
        import publish
        v, notes = self.ver.get().strip(), self.notes.get("1.0", "end").splitlines()
        if not any(x.strip() for x in notes): return self.msg.set("Write at least one line about what's new, so people know what they get.")
        self.msg.set("Publishing…"); self.job(lambda: publish.publish(v, notes), self.sent)

    def sent(self, m): self.msg.set(m); self.form.pack_forget(); self.go.pack_forget(); self.notes.delete("1.0", "end")
