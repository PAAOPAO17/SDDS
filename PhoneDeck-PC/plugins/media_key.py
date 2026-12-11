# Example plugin: drop any .py with a run(args) function in this folder,
# then point a button at it: {"type":"plugin","name":"<filename>","args":{...}}
def run(args):
    import pyautogui
    pyautogui.press(args["key"])
