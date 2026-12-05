from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def font(size: int) -> ImageFont.FreeTypeFont:
    for name in ("seguisym.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def centered_text(draw, box, text, fnt, fill):
    left, top, right, bottom = draw.textbbox((0, 0), text, font=fnt)
    tw, th = right - left, bottom - top
    x = box[0] + (box[2] - box[0] - tw) / 2 - left
    y = box[1] + (box[3] - box[1] - th) / 2 - top
    draw.text((x, y), text, font=fnt, fill=fill)


def make_icon() -> None:
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, size - 8, size - 8), radius=52, fill=(129, 182, 76, 255))
    d.rounded_rectangle((8, 8, size - 8, size - 8), radius=52, outline=(144, 198, 90, 255), width=3)
    fnt = font(176)
    centered_text(d, (20, 8, size - 20, size - 4), "\u265e", fnt, (30, 29, 27, 255))
    img.save(ASSETS / "icon.png")
    img.save(
        ASSETS / "icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def make_check() -> None:
    size = 16
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(3, 8), (6.5, 11.5), (13, 4)], fill=(255, 255, 255, 255), width=2, joint="curve")
    img.save(ASSETS / "check.png")


def make_chevron() -> None:
    img = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(2, 4), (6, 8), (10, 4)], fill=(186, 186, 186, 255), width=1, joint="curve")
    img.save(ASSETS / "chevron.png")


def make_radio() -> None:
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((5, 5, 11, 11), fill=(255, 255, 255, 255))
    img.save(ASSETS / "radio_dot.png")


if __name__ == "__main__":
    make_icon()
    make_check()
    make_chevron()
    make_radio()
    print("Assets written to", ASSETS)
