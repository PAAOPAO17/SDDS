"""DECK's first start: fetches Google's phone connection tool once, then walks through connecting the phone and watches it happen. DECK.exe opens this until it is finished or skipped."""
import io, os, re, subprocess, sys, threading, time, urllib.request, webbrowser, zipfile
import tkinter as tk
from paths import ROOT, DATA, INSTALL
BG, CARD, TX, MU, AC, OK = "#12242e", "#1b3441", "#e6f1f7", "#9fb4c0", "#38bdf8", "#62dac2"
URL, TERMS = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip", "https://developer.android.com/studio/terms"
TOOLS, DONE, PKG = INSTALL / "platform-tools", DATA / ".phone_setup_done", "com.phonedeck.app"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HELP = ("On the phone, open Settings > About phone and tap \"Build number\" 7 times. On Xiaomi tap \"MIUI version\" or \"OS version\"; on Samsung it is under Software information.",
        "Go back, open Developer options (search for it in Settings) and turn on \"USB debugging\". On Xiaomi also turn on \"Install via USB\".",
        "Plug the phone into this PC with a USB cable that can carry data. Some cables only charge.")

def adb_path():
    return next((str(p) for p in (TOOLS / "adb.exe", ROOT / "platform-tools" / "adb.exe") if p.is_file()), None)

def fetch(say):
    """Only the four files DECK uses are kept. The zip comes straight from Google over https and is checked by its own checksums."""
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "DECK"}), timeout=30) as r:
        total, buf = int(r.headers.get("Content-Length") or 0), bytearray()
        while True:
            b = r.read(1 << 16)
            if not b: break
            buf += b; say(len(buf) / total if total else 0)
    if total and len(buf) != total: raise OSError("the download stopped halfway")
    TOOLS.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(bytes(buf))) as z:
        for n in ("AdbWinApi.dll", "AdbWinUsbApi.dll", "NOTICE.txt", "adb.exe"):      # adb.exe last: it is there only when the rest is
            t = TOOLS / (n + ".part"); t.write_bytes(z.read("platform-tools/" + n)); os.replace(t, TOOLS / n)

def phone(adb):
    """none / ask (waiting for Allow on the phone) / found (DECK is being installed) / ready"""
    r = lambda *a: subprocess.run([adb, *a], capture_output=True, text=True, timeout=20, creationflags=NOWIN).stdout
    out = r("devices")
    if "\tdevice" in out: return "ready" if PKG in r("shell", "pm", "list", "packages", PKG) else "found"
    return "ask" if "\tunauthorized" in out else "none"

def start_deck():
    py = sys.executable.replace("python.exe", "pythonw.exe")
    subprocess.Popen([py, str(ROOT / "tray.py")], cwd=ROOT)      # does nothing but say so when it already runs

class Win:
    def __init__(self):
        r = self.r = tk.Tk(); r.withdraw(); r.title("Set up DECK"); r.configure(bg=BG); r.resizable(False, False)
        try:
            import studio; studio.app_icon(r, None)
        except Exception: pass
        try: r.iconbitmap(default=str(INSTALL / "icon.ico"))
        except Exception: pass
        f = self.f = tk.Frame(r, bg=BG, padx=36, pady=30); f.pack(fill="both", expand=True)
        self.h = tk.Label(f, bg=BG, fg=TX, font=("Segoe UI Semibold", 20), anchor="w", justify="left", wraplength=520); self.h.pack(fill="x")
        self.p = tk.Label(f, bg=BG, fg=MU, font=("Segoe UI", 11), anchor="w", justify="left", wraplength=520); self.p.pack(fill="x", pady=(6, 18))
        self.card = tk.Frame(f, bg=CARD, padx=20, pady=14); self.steps = []
        for n, t in enumerate(HELP, 1):
            q = tk.Frame(self.card, bg=CARD); q.pack(fill="x", pady=7)
            tk.Label(q, text=str(n), bg=CARD, fg=AC, font=("Segoe UI Semibold", 15), width=2, anchor="nw").pack(side="left", anchor="n")
            tk.Label(q, text=t, bg=CARD, fg=TX, font=("Segoe UI", 11), wraplength=440, justify="left", anchor="w").pack(side="left", fill="x")
        self.bar = tk.Canvas(f, height=8, width=520, bg=CARD, highlightthickness=0); self.fill = self.bar.create_rectangle(0, 0, 0, 8, fill=AC, width=0)
        self.foot = tk.Frame(f, bg=BG); self.foot.pack(side="bottom", fill="x", pady=(20, 0))
        self.go = tk.Button(self.foot, bd=0, relief="flat", bg=AC, fg="#08222f", activebackground="#7dd3fc", activeforeground="#08222f", font=("Segoe UI Semibold", 11), padx=22, pady=9, cursor="hand2")
        self.go.pack(side="right"); self.skip = self.link("Do this later", self.finish); self.skip.pack(side="left")
        self.terms = self.link("Google's terms", lambda: webbrowser.open(TERMS))
        r.protocol("WM_DELETE_WINDOW", r.destroy); r.bind("<Return>", lambda e: self.go.winfo_ismapped() and self.go.invoke())
        self.state = None; self.since = time.time(); self.run = False
        if adb_path(): self.connect()
        else: self.intro()
        r.update_idletasks(); w, h = 592, 500; r.geometry(f"{w}x{h}+{(r.winfo_screenwidth() - w) // 2}+{max(0, (r.winfo_screenheight() - h) // 2 - 30)}"); r.deiconify(); r.lift(); r.focus_force()
    def link(self, t, c):
        return tk.Button(self.foot, text=t, command=c, bd=0, relief="flat", bg=BG, fg=MU, activebackground=BG, activeforeground=TX, font=("Segoe UI", 10), cursor="hand2", padx=4)
    def show(self, h, p, go=None, cmd=None, card=False, bar=False):
        self.h.config(text=h); self.p.config(text=p)
        self.go.pack_forget(); self.card.pack_forget(); self.bar.pack_forget()
        if go: self.go.config(text=go, command=cmd); self.go.pack(side="right")
        if card: self.card.pack(fill="x")
        if bar: self.bar.pack(fill="x")
    def intro(self):
        self.terms.pack(side="left", padx=(14, 0))
        self.show("Connect your phone", "DECK turns an Android phone into a control panel for this PC, over its USB cable.\n\nTo talk to the phone, DECK needs Google's free connection tool (Android platform-tools). Connect downloads it from Google, a few megabytes, and accepts Google's terms for it.", "Connect", self.download)
    def download(self):
        self.terms.pack_forget(); self.show("Getting ready", "Downloading Google's connection tool.", bar=True)
        def work():
            try: fetch(lambda k: self.r.after(0, lambda: self.bar.coords(self.fill, 0, 0, 520 * k, 8))); self.r.after(0, self.connect)
            except Exception as e: self.r.after(0, lambda m=str(e)[:120]: self.show("The download did not work", f"Check this PC's internet connection and try again.\n\n{m}", "Try again", self.download))
        threading.Thread(target=work, daemon=True).start()
    def connect(self):
        if self.run: return
        self.run = True; start_deck(); self.set("none")
        def watch():
            while True:
                try: s = phone(adb_path())
                except Exception: s = "none"
                try: self.r.after(0, lambda s=s: self.set(s))
                except Exception: return      # the window was closed
                if s == "ready": return
                time.sleep(2)
        threading.Thread(target=watch, daemon=True).start()
    def set(self, s):
        if s != self.state: self.state, self.since = s, time.time()
        elif not (s == "found" and time.time() - self.since > 25): return
        if s == "none": self.show("Connect your phone", "Do these three things. This window notices the phone by itself.", card=True)
        elif s == "ask": self.show("Look at your phone", "It asks \"Allow USB debugging?\" Tick \"Always allow from this computer\" and tap Allow.\n\nNothing there? Unlock the phone, or unplug the cable and plug it in again.")
        elif s == "found":
            slow = time.time() - self.since > 25
            self.show("Phone found", "DECK is putting its app on the phone." + ("\n\nThis is taking long. Look at the phone: it may ask to allow the installation. On Xiaomi, turn on \"Install via USB\" in Developer options, then unplug the cable and plug it in again." if slow else " This takes a few seconds."))
        else:
            self.h.config(fg=OK); self.skip.pack_forget(); self.show("Your phone is connected", "DECK is open on the phone. From now on it opens by itself whenever you plug the phone in.\n\nIn the DECK window on this PC you choose the buttons, the look and the extras.", "Open DECK", self.finish)
    def finish(self):
        DATA.mkdir(parents=True, exist_ok=True); DONE.write_text("1")
        if not self.run: start_deck()
        from paths import start_studio
        start_studio(); self.r.destroy()

if __name__ == "__main__":
    try: w = Win(); w.r.mainloop()
    except Exception:
        import ctypes, traceback
        log = traceback.format_exc(); DATA.mkdir(parents=True, exist_ok=True); (DATA / "phonedeck.log").write_text(log, encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(0, "DECK could not open its setup window. Run DECK-Setup.exe again to repair it.\n\n" + log[-500:], "DECK", 0x30)
