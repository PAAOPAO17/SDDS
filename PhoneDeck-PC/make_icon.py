from PIL import Image, ImageDraw
def icon_img(n=256):
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0)); d = ImageDraw.Draw(im); u = n / 64
    d.rounded_rectangle((2*u, 2*u, 62*u, 62*u), 12*u, fill="#0b0f19")
    for x, y, c in ((12, 12, "#818cf8"), (36, 12, "#818cf8"), (12, 36, "#818cf8"), (36, 36, "#e5e7eb")):
        d.rounded_rectangle((x*u, y*u, (x+16)*u, (y+16)*u), 4*u, fill=c)
    return im
if __name__ == "__main__":
    icon_img().save("icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
