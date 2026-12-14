"""Shuts the PC down in 10 seconds."""
import os, subprocess

def run(args):
    if os.name != "nt": raise RuntimeError("Shut down only works on Windows")
    # 10 s to change your mind: run  shutdown /a  to cancel
    subprocess.Popen(["shutdown", "/s", "/t", "10", "/c", "PhoneDeck: shutting down"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def selftest():     # never runs the real action during Test-all-features
    return ("ok", "ready") if callable(run) else ("fail", "no run()")
