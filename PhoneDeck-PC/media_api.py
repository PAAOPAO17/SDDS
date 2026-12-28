"""Button images and wallpaper: shrink what the user picks and store it where the phone can fetch it (/icons/.., /wallpaper/..)."""
import time
from pathlib import Path
from paths import ROOT, DATA

ICONS, WALLS = DATA / "icons", DATA / "wallpapers"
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

def _cutout(im, tol=38):
    """Picture on a plain background (white, black, any single colour): make that background transparent.
    Only pixels that are connected to the edge AND close to the corner colour go, so colours inside the logo stay.
    Returns the RGBA image, or the input untouched if the corners don't agree (a photo) or it would erase nearly everything."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    rgb = im.convert("RGB"); w, h = rgb.size
    cs = [rgb.getpixel(c) for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    bg = tuple(sorted(c[i] for c in cs)[1] for i in range(3))                       # median corner colour
    if sum(max(abs(c[i] - bg[i]) for i in range(3)) <= tol for c in cs) < 3: return im
    d = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg)).split()
    m = ImageChops.lighter(ImageChops.lighter(d[0], d[1]), d[2]).point(lambda v: 255 if v <= tol else 0)   # 255 = looks like background
    for x in range(0, w, max(1, w // 40)):
        for y in (0, h - 1):
            if m.getpixel((x, y)) == 255: ImageDraw.floodfill(m, (x, y), 128)
    for y in range(0, h, max(1, h // 40)):
        for x in (0, w - 1):
            if m.getpixel((x, y)) == 255: ImageDraw.floodfill(m, (x, y), 128)
    gone = m.point(lambda v: 255 if v == 128 else 0)
    if gone.histogram()[255] > .94 * w * h: return im
    alpha = gone.point(lambda v: 255 - v).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(.8))   # shave the halo, soften the edge
    out = im.convert("RGBA"); out.putalpha(alpha); return out

def save_icon(src, bid, side=256):
    """Any png/jpg/webp/gif -> clean square PNG: plain background removed, empty margins trimmed, centred with a little air, 256px.
    A photo (busy background) is just cropped to a square. Returns the URL stored in buttons.json."""
    from PIL import Image
    ICONS.mkdir(exist_ok=True)
    im = _open(src, 1024).convert("RGBA")
    if im.getchannel("A").getextrema()[0] == 255: im = _cutout(im)        # no transparency yet: try to remove the background
    box = im.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
    if box and box != (0, 0, *im.size):                                   # has transparent margins (or just got them): trim to the artwork
        im = im.crop(box); n = max(im.size); k = int(n * .12)
        sq = Image.new("RGBA", (n + 2 * k, n + 2 * k), (0, 0, 0, 0)); sq.paste(im, ((n + 2 * k - im.width) // 2, (n + 2 * k - im.height) // 2)); im = sq
    else:                                                                 # fills the frame (photo): centre-crop to a square
        n = min(im.size); im = im.crop(((im.width - n) // 2, (im.height - n) // 2, (im.width + n) // 2, (im.height + n) // 2))
    im = im.resize((side, side), Image.LANCZOS)
    name = f"{''.join(c for c in str(bid) if c.isalnum())}_{int(time.time())}.png"
    _wipe(ICONS, "".join(c for c in str(bid) if c.isalnum()) + "_")
    im.save(ICONS / name)
    try: import logos_api; logos_api.remember("/icons/" + name)       # a copy lives in logos.json: the picture can always be restored
    except Exception: pass
    return "/icons/" + name

def clear_icon(url):
    if url and url.startswith("/icons/"):
        try: (ICONS / Path(url).name).unlink()
        except OSError: pass
        try: import logos_api; logos_api.forget(url)
        except Exception: pass

def save_wall(src):
    """-> file name of a JPEG (max 2000px, so the phone loads it fast). Old wallpaper is deleted."""
    WALLS.mkdir(exist_ok=True)
    im = _open(src, 2000).convert("RGB")
    _wipe(WALLS)
    name = f"wall_{int(time.time())}.jpg"
    im.save(WALLS / name, "JPEG", quality=86)
    return name

def clear_wall(): _wipe(WALLS)
