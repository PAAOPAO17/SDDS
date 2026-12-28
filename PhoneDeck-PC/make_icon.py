"""The DECK logo: four keys, one of them lit (the same mark as in the DECK window). Used by the tray icon, the window, and DECK.exe (icon.ico)."""
from PIL import Image, ImageDraw
def icon_img(n=256):
    s = 8 if n < 100 else 4; N = n * s                      # drawn bigger, then scaled down; every edge sits on a whole pixel, so small sizes stay sharp
    g = max(2, round(n * .08)); m = max(1, round(n * .14)); m += (n - 2 * m - g) % 2; k = (n - 2 * m - g) // 2
    im = Image.new("RGBA", (N, N), "#1b3a49"); lo = Image.new("RGBA", (N, N), "#0f1f29")
    im.paste(lo, (0, 0), Image.linear_gradient("L").resize((N, N)))
    d = ImageDraw.Draw(im); r = max(1, k * .26)
    for x, y, c in ((0, 0, "#9fb1bd"), (1, 0, "#38bdf8"), (0, 1, "#9fb1bd"), (1, 1, "#9fb1bd")):
        a, b = (m + x * (k + g)) * s, (m + y * (k + g)) * s
        d.rounded_rectangle((a, b, a + k * s - 1, b + k * s - 1), r * s, fill=c)
    mask = Image.new("L", (N, N), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, N - 1, N - 1), n * .2 * s, fill=255); im.putalpha(mask)
    return im.resize((n, n), Image.LANCZOS)
def save_ico(path="icon.ico"):
    S = (16, 20, 24, 32, 40, 48, 64, 128, 256); ims = [icon_img(n) for n in S]      # each size is drawn for itself, not shrunk from the big one
    ims[-1].save(path, format="ICO", sizes=[(n, n) for n in S], append_images=ims[:-1], bitmap_format="bmp")
if __name__ == "__main__":
    save_ico()
