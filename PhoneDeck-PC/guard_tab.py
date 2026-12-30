"""The Guard page of DECK. The guard itself is guard.py and runs in the tray app; this page only asks it and shows the answers."""
import json, os, threading, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from studio import PORT, S1, MU, ROSE, AMBER, MINT, Btn, Flow, ScrollArea, card, wrap

class GuardTab(ttk.Frame):
    """What the guard (guard.py, in the tray app) sees. Nothing is changed unless you press "Lock it away"."""
    def __init__(self, parent):
        super().__init__(parent); self.sig, self.on, self.note, self.asking = None, False, 0, False
        box = ttk.Frame(self); box.pack(fill="both", expand=True, padx=18, pady=16)
        o, i = card(box, pad=16); o.pack(fill="x"); h = ttk.Frame(i, style="Card.TFrame"); h.pack(fill="x")
        self.dot = tk.Label(h, text="●", bg=S1, fg=MU, font=("Segoe UI", 13)); self.dot.pack(side="left", anchor="n", padx=(0, 10)); r = ttk.Frame(h, style="Card.TFrame"); r.pack(side="left", fill="x", expand=True)
        self.head = ttk.Label(r, text="Checking…", style="H.TLabel"); self.head.pack(anchor="w"); self.sub = wrap(ttk.Label(r, text=" ", style="CardMuted.TLabel", justify="left")); self.sub.pack(fill="x", pady=(3, 0))
        bf = Flow(box); bf.pack(fill="x", pady=(12, 0)); self.pb = Btn(bf, text="Pause", command=self.pause)
        for w, right in ((Btn(bf, text="Check a file…", command=self.file, style="Accent.TButton"), 0), (Btn(bf, text="Check a folder…", command=self.folder), 0), (Btn(bf, text="Quick scan", command=self.quick), 0), (self.pb, 1)): bf.add(w, bool(right))
        self.msg = tk.StringVar(value=self.HELP); wrap(ttk.Label(box, textvariable=self.msg, style="Muted.TLabel", justify="left")).pack(fill="x", pady=10)
        self.sc = ScrollArea(box); self.sc.pack(fill="both", expand=True); self.bind("<Map>", lambda e: e.widget is self and self.tick())
    HELP = "You can also drop a file on this page to have it checked. Nothing is locked away unless you press the button, and nothing is ever sent anywhere."

    def api(self, act="", body=None, done=None):
        import urllib.request
        def work():
            try:
                url = f"http://127.0.0.1:{PORT}/api/x/" + (act if act.startswith("health") else "guard" + (f"?act={act}" if act else ""))
                r = json.loads(urllib.request.urlopen(urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"X-PhoneDeck": "1"}), timeout=300 if act in ("lock", "unlock") else 30).read())
            except Exception: r = {"error": "PhoneDeck is not running, so nothing is being watched. Open DECK again to start it."}
            try: self.after(0, lambda: self.winfo_exists() and done(r))
            except (RuntimeError, tk.TclError): pass
        threading.Thread(target=work, daemon=True).start()
    def tick(self):      # asks only while this page is open
        if self.on: return
        self.on = True
        def again():
            self.on = False
            if self.winfo_ismapped(): self.tick()
        def got(r): self.show(r); self.after(4000, again)
        self.api(done=got)
    def say(self, r):
        self.note = time.time(); self.msg.set(r.get("msg") or r.get("error") or "Done"); self.api(done=self.show)

    def show(self, r):
        if r.get("error"): self.dot.config(fg=ROSE); self.head.config(text="The guard is not running"); self.sub.config(text=r["error"]); return
        c, lv = r["counts"], r["level"] if r["on"] and r["protected"] is not False else "warn" if r["level"] != "bad" else "bad"; self.paused = r["paused"]; self.pb.config(text="Resume" if r["paused"] else "Pause")
        self.dot.config(fg={"ok": MINT, "warn": AMBER, "bad": ROSE}[lv] if r["beat"] or r["paused"] else MU); self.head.config(text=r["text"])
        L = [{True: "Windows virus protection is on", False: "Windows virus protection is OFF"}.get(r["protected"], "")] + ([f"Watching {c['programs']} running programs, {c.get('startup', 0)} things that start by themselves and {c.get('documents', 0)} sample documents"] + (["It remembers 1 thing it caught here" if r["caught"] == 1 else f"It remembers {r['caught']} things it caught here"] if r.get("caught") else []) if c.get("programs") and not r["paused"] else [])
        self.sub.config(text=".  ".join(x for x in L if x) + "." if any(L) else "Windows Defender keeps working on its own.")
        if r["checking"]: self.msg.set("Checking " + r["checking"] + " with Windows Defender…"); self.note = time.time()
        elif time.time() - self.note > 12: self.msg.set(self.HELP)
        locked, online = r.get("locked", []), r.get("online", []); sig = json.dumps([[(e["id"], e.get("done"), e["here"]) for e in r["events"]], [m["id"] for m in locked], [n["path"] for n in online]])
        if sig == self.sig: return
        self.sig = sig; b = self.sc.body
        for w in b.winfo_children(): w.destroy()
        op = [e for e in r["events"] if not e.get("done") and e["level"] != "info"]; rest = [e for e in r["events"] if e not in op]
        for e in sorted(op, key=lambda e: e["level"] != "bad")[:25]:
            o, i = card(b, pad=16); o.pack(fill="x", pady=(0, 10)); h = ttk.Frame(i, style="Card.TFrame"); h.pack(fill="x")
            tk.Label(h, text="●", bg=S1, fg=ROSE if e["level"] == "bad" else AMBER, font=("Segoe UI", 11)).pack(side="left", anchor="n", padx=(0, 8)); ttk.Label(h, text=self.when(e["t"]), style="CardMuted.TLabel").pack(side="right", anchor="n", padx=(10, 0)); wrap(ttk.Label(h, text=e["title"], style="H.TLabel", justify="left")).pack(side="left", fill="x", expand=True)
            wrap(ttk.Label(i, text="\n".join(e["why"] + ([e["path"]] if e["path"] and e["path"] not in " ".join(e["why"]) else [])), style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(6, 0))
            f = Flow(i, style="Card.TFrame"); f.pack(fill="x", pady=(12, 0)); e["here"] and f.add(Btn(f, text="Lock it away", style="Accent.TButton", command=lambda e=e: self.lock(e))); f.add(Btn(f, text="It's fine", command=lambda e=e: self.api("ok", {"id": e["id"]}, self.say)))
            if e["here"]: f.add(Btn(f, text="Show the file", command=lambda e=e: self.api("show", {"id": e["id"]}, self.say))); f.add(Btn(f, text="Check it again", command=lambda e=e: self.check([e["path"]])))
            f.add(Btn(f, text="Open Windows Security", command=self.security))
        if not op: self.quiet(b)
        if locked:
            o, i = card(b, "Locked away", "These can't run any more. Nothing was deleted.", pad=16); o.pack(fill="x", pady=(0, 10))
            for m in locked: self.line(i, self.when(m["t"]), m["name"], m["from"], ("Put it back", lambda m=m: self.unlock(m)))
        if online:
            o, i = card(b, "Programs that talk to the internet", "Only the ones from outside the usual program folders, since the guard started.", pad=16); o.pack(fill="x", pady=(0, 10))
            for n in online[:15]: self.line(i, self.when(n["last"]), n["name"], f"Made by {n['signer']}" if n.get("signer") else "Nobody signed it. " + n["path"])
        if rest:
            o, i = card(b, "History", pad=16); o.pack(fill="x", pady=(0, 10))
            for e in rest[:40]:
                self.line(i, self.when(e["t"]), e["title"], e.get("done") or ". ".join(e["why"][:2]))
        self.sc.fit()
    def line(self, i, when, title, text="", btn=None):
        l = ttk.Frame(i, style="Card.TFrame"); l.pack(fill="x", pady=4); ttk.Label(l, text=when, style="CardMuted.TLabel", width=13).pack(side="left", anchor="n")
        if btn: Btn(l, text=btn[0], command=btn[1]).pack(side="right", anchor="n", padx=(10, 0))
        x = ttk.Frame(l, style="Card.TFrame"); x.pack(side="left", fill="x", expand=True); wrap(ttk.Label(x, text=title, style="Card.TLabel", justify="left")).pack(fill="x")
        if text: wrap(ttk.Label(x, text=text, style="CardMuted.TLabel", justify="left")).pack(fill="x")
    def lock(self, e):
        n = os.path.basename(e["path"].replace("\\", "/"))
        if messagebox.askyesno("Lock it away", f"Stop {n} and lock its file away?\n\n{e['path']}\n\nIt can't run any more, and unsaved work in it is lost. The file is not deleted: you can put it back on this page.", icon="warning", parent=self): self.note = time.time() + 60; self.msg.set(f"Locking {n} away…"); self.api("lock", {"id": e["id"]}, self.say)
    def unlock(self, m):
        if messagebox.askyesno("Put it back", f"Put {m['name']} back?\n\n{m['from']}\n\nIt was locked away because: {m.get('why', '')}. It will be able to run again, and the guard will stay quiet about it.", icon="warning", default="no", parent=self): self.note = time.time() + 60; self.msg.set(f"Putting {m['name']} back…"); self.api("unlock", {"lid": m["id"]}, self.say)
    def quiet(self, b):
        o, i = card(b, "Nothing to look at", "The guard speaks up when it sees one of these.", pad=16); o.pack(fill="x", pady=(0, 10))
        wrap(ttk.Label(i, text="\n".join(("•  A program that pretends to be part of Windows or to be a document", "•  Something unknown that makes itself start with Windows", "•  Commands that download and run something in secret", "•  Defender being switched off or told to skip a folder", "•  A command from a fake “I'm not a robot” page, pasted into Windows", "•  A program that opens the logins saved in your browser", "•  A browser extension that didn't come from the browser's store", "•  Your documents being scrambled, as ransomware does", "•  Anything that looks like something it caught here before")), style="Card.TLabel", justify="left")).pack(fill="x")
    def when(self, t): return time.strftime("%H:%M" if time.time() - t < 72000 else "%d %b %H:%M", time.localtime(t))

    def check(self, files): self.note = time.time(); self.msg.set("Asking Windows Defender…"); self.api("check", {"paths": [os.path.normpath(f) for f in files]}, self.say)
    def file(self):
        f = filedialog.askopenfilenames(parent=self, title="Check with Windows Defender")
        if f: self.check(f)
    def folder(self):
        f = filedialog.askdirectory(parent=self, title="Check a folder with Windows Defender")
        if f: self.check([f])
    def quick(self): self.note = time.time(); self.msg.set("Asking Windows Defender to start a quick scan…"); self.api("health?act=av", {}, self.say)
    def pause(self): self.api("pause", {"on": not getattr(self, "paused", False)}, self.say)
    def security(self):
        try: os.startfile("windowsdefender://threat")
        except Exception: self.msg.set("Open Windows Security from the Start menu")
