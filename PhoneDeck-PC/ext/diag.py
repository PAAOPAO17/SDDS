"""Diagnose: runs PhoneDeck's self-check (diagnose.py) and returns the report. The same report is saved on the PC as PhoneDeck-diagnosis.txt."""
import json

def handle(h, method):
    import diagnose
    h.send(json.dumps({"text": diagnose.run(), "file": str(diagnose.OUT)}))
