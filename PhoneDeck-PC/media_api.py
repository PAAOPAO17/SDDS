"""Button images and wallpaper: shrink what the user picks and store it where the phone can fetch it (/icons/.., /wallpaper/..)."""
import time
from pathlib import Path
from paths import ROOT

ICONS, WALLS = ROOT / "icons", ROOT / "wallpapers"
EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")

def _open(src, side):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(src))
    im.thumbnail((side, side))
    return im

def _wipe(folder, prefix=""):
    for f in folder.glob(prefix + "*") if folder.exists() else []:
        try: f.unlink()
        except OSError: pass

def save_icon(src, bid):
    """Any png/jpg/webp/gif -> 256px PNG (keeps transparency). Returns the URL stored in buttons.json."""
    ICONS.mkdir(exist_ok=True)
    im = _open(src, 256)
    name = f"{''.join(c for c in str(bid) if c.isalnum())}_{int(time.time())}.png"
    _wipe(ICONS, "".join(c for c in str(bid) if c.isalnum()) + "_")
    im.convert("RGBA").save(ICONS / name)
    return "/icons/" + name

def clear_icon(url):
    if url and url.startswith("/icons/"):
        try: (ICONS / Path(url).name).unlink()
        except OSError: pass

def save_wall(src):
    """-> file name of a JPEG (max 2000px, so the phone loads it fast). Old wallpaper is deleted."""
    WALLS.mkdir(exist_ok=True)
    im = _open(src, 2000).convert("RGB")
    _wipe(WALLS)
    name = f"wall_{int(time.time())}.jpg"
    im.save(WALLS / name, "JPEG", quality=86)
    return name

def clear_wall(): _wipe(WALLS)
