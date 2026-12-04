"""Generate the two icon variants from icon-source.png.

- app-mark.png   : transparent white glyph for the in-app title bar
- app-icon.ico   : rounded-square external icon for exe / taskbar / installer
- app-icon-preview.png : 512px preview, not shipped

Build-time dependency: Pillow (pip install pillow).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
APP = HERE.parent
SRC = HERE / "icon-source.png"
MARK = APP / "web" / "src" / "assets" / "app-mark.png"
ICO = HERE / "app-icon.ico"
PREVIEW = HERE / "app-icon-preview.png"


def white_glyph() -> Image.Image:
    """Turn the black-square source into a transparent white glyph."""
    src = Image.open(SRC).convert("RGBA")
    lum = src.convert("L")
    # Preserve antialiased edges: black background -> 0, white glyph -> 255.
    alpha = lum.point(lambda v: max(0, min(255, int((v - 8) * 255 / 247))))
    glyph = Image.new("RGBA", src.size, (255, 255, 255, 0))
    glyph.putalpha(alpha)
    bbox = glyph.getbbox()
    if bbox is None:
        raise SystemExit("source image has no white glyph")
    return glyph.crop(bbox)


def fit(img: Image.Image, box: int, padding: int = 0) -> Image.Image:
    w, h = img.size
    limit = box - 2 * padding
    scale = limit / max(w, h)
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS)


def save_mark(glyph: Image.Image) -> None:
    size = 256
    canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    g = fit(glyph, size, padding=18)
    canvas.alpha_composite(g, ((size - g.width) // 2, (size - g.height) // 2))
    MARK.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(MARK)


def save_ico(glyph: Image.Image) -> None:
    size = 1024
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    # QQ-like rounded square, near-black surface.
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=int(size * 0.22), fill=(12, 12, 16, 255)
    )
    g = fit(glyph, size, padding=int(size * 0.23))
    canvas.alpha_composite(g, ((size - g.width) // 2, (size - g.height) // 2))
    canvas.save(
        ICO,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    canvas.resize((512, 512), Image.Resampling.LANCZOS).save(PREVIEW)


def main() -> None:
    glyph = white_glyph()
    save_mark(glyph)
    save_ico(glyph)
    print(f"mark   : {MARK}")
    print(f"ico    : {ICO}")
    print(f"preview: {PREVIEW}")


if __name__ == "__main__":
    main()
