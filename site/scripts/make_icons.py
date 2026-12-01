"""Draw Jasper the Jerboa's head as PNG app icons (no SVG renderer needed). Run: python3 scripts/make_icons.py"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "public" / "icons"
INK, SAND, CREAM, PINK, CHEEK, NOSE, PURPLE, EYE, SKY = (
    (59, 58, 90), (232, 201, 160), (255, 246, 234), (247, 183, 197), (244, 154, 176), (232, 120, 150),
    (124, 92, 214), (42, 41, 64), (234, 243, 255),
)


def draw(size: int, pad: float) -> Image.Image:
    s = 4 * size  # draw big, then shrink for smooth edges
    img = Image.new("RGBA", (s, s), SKY + (255,))
    k = s * (1 - 2 * pad) / 200
    ox, oy = s * pad, s * pad - 4 * k

    def X(v):
        return ox + v * k

    def Y(v):
        return oy + v * k

    def ellipse(d, cx, cy, rx, ry, fill, outline=None, width=0):
        d.ellipse([X(cx - rx), Y(cy - ry), X(cx + rx), Y(cy + ry)], fill=fill, outline=outline, width=width)

    w = max(2, int(5 * k))
    # Big round ears, tilted outward
    for cx, angle in ((58, 26), (142, -26)):
        ear = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        e = ImageDraw.Draw(ear)
        ellipse(e, cx, 64, 34, 48, SAND, INK, w)
        ellipse(e, cx, 68, 23, 35, PINK)
        ear = ear.rotate(angle, center=(X(cx), Y(110)), resample=Image.BICUBIC)
        img.alpha_composite(ear)
    d = ImageDraw.Draw(img)
    # Scarf peeking under the chin
    d.polygon([(X(70), Y(168)), (X(130), Y(168)), (X(100), Y(196))], fill=PURPLE, outline=INK, width=w)
    # Head, muzzle, eyes, cheeks, nose
    ellipse(d, 100, 128, 62, 52, SAND, INK, w)
    ellipse(d, 100, 150, 26, 16, CREAM)
    for cx in (74, 126):
        ellipse(d, cx, 122, 17, 19, EYE)
        ellipse(d, cx + 5, 115, 5, 5, (255, 255, 255))
        ellipse(d, cx - 4, 128, 2.2, 2.2, (255, 255, 255))
    for cx in (56, 144):
        ellipse(d, cx, 146, 9, 6, CHEEK)
    ellipse(d, 100, 143, 6.5, 4.5, NOSE)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192, 0.05).save(OUT / "icon-192.png")
    draw(512, 0.05).save(OUT / "icon-512.png")
    draw(512, 0.15).save(OUT / "icon-maskable-512.png")
    draw(180, 0.05).convert("RGB").save(OUT / "apple-touch-icon.png")
    print("Icons written to", OUT)
