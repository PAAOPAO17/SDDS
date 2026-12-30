"""The Updates page: which version you have, what is new, and the button that installs it."""
import threading, webbrowser
import tkinter as tk
from tkinter import ttk, messagebox
import updater
from studio import BG, S1, S2, AC, TX, Btn, card, wrap

class UpdatesTab(ttk.Frame):
    def __init__(self, parent, shell=None):
        super().__init__(parent)
        self.shell, self.found, self.busy = shell, None, False; own = not updater.installed()
        o, i = card(self); o.pack(fill="x", padx=18, pady=(16, 0))
        ttk.Label(i, text=f"DECK {updater.VERSION}", style="H.TLabel", font=("Segoe UI Semibold", 17)).pack(anchor="w")
        self.msg = tk.StringVar(value="Press the button to see if there is a newer version."); wrap(ttk.Label(i, textvariable=self.msg, style="CardMuted.TLabel", justify="left")).pack(fill="x", pady=(4, 14))
        self.bar = tk.Canvas(i, height=6, bg=S2, highlightthickness=0); self.fillr = self.bar.create_rectangle(0, 0, 0, 6, fill=AC, width=0)
        self.row = r = ttk.Frame(i, style="Card.TFrame"); r.pack(anchor="w")
        self.up = Btn(r, text="Update", style="Accent.TButton", command=self.update_now); self.chk = Btn(r, text="Check for updates", command=self.look); self.chk.pack(side="left")
        self.no, ni = card(self, "What's new"); self.notes = wrap(ttk.Label(ni, style="Card.TLabel", justify="left")); self.notes.pack(fill="x", pady=(2, 0))
        wrap(ttk.Label(self, style="Muted.TLabel", justify="left", text="This DECK runs from its own folder with the source files, so updates are not installed over it: your work here can't be overwritten." if own else
                       "Your buttons, layouts, pictures and settings stay. If a new version doesn't start, DECK goes back to the one you have now.")).pack(side="bottom", fill="x", padx=22, pady=14)
        self.own = own; r = updater.last_result()
        if r: self.told(r)
        elif not own: self.after(400, self.look)

    def told(self, r):
        if r.get("ok"): self.msg.set(f"DECK was updated from {r.get('from')} to {r['version']}." + (" New on your deck: " + ", ".join(r["added"]) + "." if r.get("added") else ""))
        else: self.msg.set(f"The update to {r.get('version')} didn't work, so DECK went back to the version you had. Nothing was lost.\n{r.get('error', '')}")

    def job(self, fn, done):
        """Run fn away from the window, then done(result, problem)."""
        def work():
            try: r, e = fn(), None
            except Exception as x: r, e = None, x
            try: self.after(0, lambda: self.winfo_exists() and done(r, e))
            except (RuntimeError, tk.TclError): pass
        threading.Thread(target=work, daemon=True).start()

    def look(self):
        if self.busy: return
        self.busy = True; self.chk.state(["disabled"]); self.msg.set("Looking for a newer version…"); self.job(updater.check, self.looked)

    def looked(self, d, e):
        self.busy = False; self.chk.state(["!disabled"]); self.up.pack_forget(); self.no.pack_forget(); self.found = d
        if e:
            import urllib.error
            net = isinstance(e, (urllib.error.URLError, OSError)); return self.msg.set("Couldn't reach GitHub. Check your internet connection and try again." if net else f"Couldn't check for updates: {e}")
        if not d["new"]: return self.msg.set("You have the newest version." if d["version"] == updater.VERSION else f"The newest published version is {d['version']}. This one is newer.")
        if d["notes"]: self.notes.config(text="\n".join("•  " + n for n in d["notes"])); self.no.pack(fill="x", padx=18, pady=(14, 0))
        if self.own: return self.msg.set(f"Version {d['version']} is published.")
        self.msg.set(f"Version {d['version']} is ready to install." if not d["needs_setup"] else f"Version {d['version']} is ready. This one needs the full installer: download DECK-Setup.exe and open it. Your buttons and settings stay.")
        self.up.config(text=f"Update to {d['version']}" if not d["needs_setup"] else "Download DECK-Setup.exe"); self.up.pack(side="left", padx=(0, 8), before=self.chk)

    def update_now(self):
        d = self.found
        if self.busy or not d: return
        if d["needs_setup"]: return webbrowser.open(updater.SETUP)
        self.busy = True; self.chk.state(["disabled"]); self.up.state(["disabled"]); self.msg.set("Downloading…"); self.bar.pack(fill="x", pady=(0, 14), before=self.row)
        def progress(p):
            def show():
                if self.winfo_exists(): self.bar.coords(self.fillr, 0, 0, self.bar.winfo_width() * p, 6); p >= 1 and self.msg.set("Checking the new version…")
            try: self.after(0, show)
            except (RuntimeError, tk.TclError): pass
        self.job(lambda: updater.fetch(d, progress), self.fetched)

    def fetched(self, _, e):
        if e:
            self.busy = False; self.chk.state(["!disabled"]); self.up.state(["!disabled"]); self.bar.pack_forget(); self.bar.coords(self.fillr, 0, 0, 0, 6)
            return self.msg.set(f"The update was not installed. {e}")
        self.msg.set("Installing. DECK closes and opens again by itself…"); self.update_idletasks(); updater.apply(self.found)
