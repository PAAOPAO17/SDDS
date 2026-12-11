# Drag this file onto PhoneDeck Studio: a "Hello" button appears on the phone. Press it and a message shows on the PC.
LABEL = "Hello"
ICON = "👋"
COLOR = "#22c55e"
PAGE = "Plugins"

def run(args):
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, "Hello from your phone deck!", "PhoneDeck", 0x40)
