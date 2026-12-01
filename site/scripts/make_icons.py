"""Draw Iris's head as PNG app icons (no SVG renderer needed). Run: python3 scripts/make_icons.py"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "public" / "icons"
INK, CREAM, PINK, CHEEK, NOSE, PURPLE, SUN, SKY = (
    (59, 58, 90), (255, 246, 234), (247, 183, 197), (244, 154, 176), (232, 120, 150), (124, 92, 214), (245, 197, 66),
    (234, 243, 255),
)


def ellipse(d, cx, cy, rx, ry, fill, outline=None, width=0):
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill, outline=outline, width=width)


def draw(size: int, pad: float) -> Image.Image:
    s = 4 * size  # draw big, then shrink for smooth edges
    img = Image.new("RGBA", (s, s), SKY + (255,))
    d = ImageDraw.Draw(img)
    k = s * (1 - 2 * pad) / 200
    ox = s * pad
    oy = s * pad - 18 * k

    def X(v):
        return ox + v * k

    def Y(v):
        return oy + v * k

    w = max(2, int(5 * k))
    for cx in (78, 122):
        ear = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        e = ImageDraw.Draw(ear)
        ellipse(e, X(cx), Y(70), 19 * k, 50 * k, CREAM, INK, w)
        ellipse(e, X(cx), Y(76), 8 * k, 34 * k, PINK)
        ear = ear.rotate(12 if cx == 78 else -12, center=(X(cx), Y(110)), resample=Image.BICUBIC)
        img.alpha_composite(ear)
    ellipse(d, X(100), Y(140), 70 * k, 60 * k, CREAM, INK, w)
    for cx in (76, 124):
        ellipse(d, X(cx), Y(136), 9 * k, 9 * k, INK)
        ellipse(d, X(cx + 3), Y(133), 3 * k, 3 * k, (255, 255, 255))
    for cx in (58, 142):
        ellipse(d, X(cx), Y(158), 11 * k, 7 * k, CHEEK)
    d.polygon([(X(93), Y(150)), (X(107), Y(150)), (X(100), Y(158))], fill=NOSE)
    for a in range(5):
        petal = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        pd = ImageDraw.Draw(petal)
        ellipse(pd, X(150), Y(86), 7 * k, 13 * k, PURPLE)
        petal = petal.rotate(a * 72, center=(X(150), Y(96)), resample=Image.BICUBIC)
        img.alpha_composite(petal)
    ellipse(d, X(150), Y(96), 5 * k, 5 * k, SUN)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192, 0.06).save(OUT / "icon-192.png")
    draw(512, 0.06).save(OUT / "icon-512.png")
    draw(512, 0.16).save(OUT / "icon-maskable-512.png")
    draw(180, 0.06).convert("RGB").save(OUT / "apple-touch-icon.png")
    print("Icons written to", OUT)
