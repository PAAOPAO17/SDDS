"""Lock PC: covers the PC with the PhoneDeck lock screen. It opens with the phone's fingerprint / face (or the password set in Studio)."""
def run(args):
    try: import pclock
    except ImportError: raise RuntimeError("Update PhoneDeck first (PhoneDeck-Update.zip), then lock again")
    pclock.lock()

def selftest():     # never runs the real action during Test-all-features
    try: import pclock; return ("ok", "ready" + ("" if pclock.has_password() else " (no unlock password set)"))
    except ImportError: return ("warn", "pclock.py missing: drag PhoneDeck-Update.zip onto Studio")
