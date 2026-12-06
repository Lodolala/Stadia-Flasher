"""Generate a 1920x1080 video cover matching the app's DotField background."""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
APP = HERE.parent
LOGO = HERE / "app-icon-preview.png"
FONT = Path("C:/Windows/Fonts/msyhbd.ttc")
OUT = APP / "video-cover.png"

W, H = 1920, 1080
BG = (7, 7, 10)
BLUE = (66, 133, 244)
RED = (234, 67, 53)


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def add_glow(img: Image.Image) -> Image.Image:
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse((W * 0.10, H * 0.00, W * 0.75, H * 0.80), fill=(*BLUE, 78))
    d.ellipse((W * 0.42, H * 0.22, W * 1.10, H * 1.10), fill=(*RED, 52))
    glow = glow.filter(ImageFilter.GaussianBlur(190))
    return Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")


def add_dots(img: Image.Image) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    spacing = 24
    r = 2
    random.seed(7)
    for gy in range(-spacing, H + spacing, spacing):
        for gx in range(-spacing, W + spacing, spacing):
            t = max(0.0, min(1.0, (gx / W + gy / H) / 2))
            color = lerp(BLUE, RED, t)
            wave = math.sin(gx / 96 + gy / 74) * 2.6
            alpha = int(58 + 26 * (0.5 + 0.5 * math.sin(gx / 130 - gy / 110)))
            if random.random() < 0.012:
                alpha += 70
            d.ellipse(
                (gx - r, gy + wave - r, gx + r, gy + wave + r),
                fill=(*color, min(alpha, 220)),
            )


def add_center_shade(img: Image.Image) -> Image.Image:
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(shade)
    d.ellipse((W / 2 - 520, H / 2 - 380, W / 2 + 520, H / 2 + 380), fill=(*BG, 120))
    shade = shade.filter(ImageFilter.GaussianBlur(130))
    return Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")


def main() -> None:
    img = add_glow(Image.new("RGB", (W, H), BG))
    add_dots(img)
    img = add_center_shade(img)

    d = ImageDraw.Draw(img, "RGBA")

    # Logo shadow
    logo_size = 360
    shadow = Image.new("RGBA", (logo_size + 120, logo_size + 120), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse((60, 60, logo_size + 60, logo_size + 60), fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(48))

    group_h = logo_size + 52 + 86
    top = (H - group_h) // 2
    logo_x = (W - logo_size) // 2
    img.paste(shadow, (logo_x - 60, top - 60), shadow)

    logo = Image.open(LOGO).convert("RGBA").resize((logo_size, logo_size), Image.Resampling.LANCZOS)
    img.paste(logo, (logo_x, top), logo)

    text = "Stadia 刷机助手"
    font = ImageFont.truetype(str(FONT), 72)
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2 - bbox[0]
    ty = top + logo_size + 52
    d.text((tx + 2, ty + 4), text, font=font, fill=(0, 0, 0, 190))
    d.text((tx, ty), text, font=font, fill=(246, 247, 250, 255))

    img.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
