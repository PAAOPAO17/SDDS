"""DECK guard: the watcher itself is guard.py in the program folder and runs inside the tray app. This is its web side: /api/x/guard"""
import guard
def handle(h, method): guard.handle(h, method)
