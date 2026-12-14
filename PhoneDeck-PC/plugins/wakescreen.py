"""Turns the monitor back on when it has gone dark (the PC must not be locked or asleep)."""
import ctypes, os, time

def run(args):
    if os.name != "nt": raise RuntimeError("Wake only works on Windows")
    u = ctypes.windll.user32
    u.mouse_event(1, 1, 0, 0, 0); time.sleep(0.05); u.mouse_event(1, -1, 0, 0, 0)    # a 1-pixel nudge counts as activity


def selftest():     # never runs the real action during Test-all-features
    return ("ok", "ready") if callable(run) else ("fail", "no run()")
