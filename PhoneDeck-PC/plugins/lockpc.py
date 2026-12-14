"""Locks Windows. Unlocking it again is done on the PC (the phone cannot type your password for you)."""
import os, subprocess

def run(args):
    if os.name != "nt": raise RuntimeError("Lock only works on Windows")
    subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def selftest():     # never runs the real action during Test-all-features
    return ("ok", "ready") if callable(run) else ("fail", "no run()")
