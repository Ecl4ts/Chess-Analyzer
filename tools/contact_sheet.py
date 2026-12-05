from pathlib import Path

from PIL import Image, ImageDraw

import tools.piece_data as pd

CACHE = pd.CACHE
sets = sorted([p for p in (CACHE / "rendered").iterdir() if any(p.glob("*.png"))])
cc = sorted([p for p in (CACHE / "chesscom").iterdir() if (p / "wp.png").exists()])
print("svg sets", [p.name for p in sets])
print("cc sets", [p.name for p in cc])
print("cc incomplete", [p.name for p in (CACHE / "chesscom").iterdir() if not (p / "wp.png").exists()])
cols = 12
rows = len(sets) + len(cc)
cell = 56
labelw = 110
sheet = Image.new("RGB", (labelw + cols * cell, rows * (cell + 18) + 10), (40, 40, 40))
d = ImageDraw.Draw(sheet)
y = 4
for group, folders in [("svg", sets), ("cc", cc)]:
    for folder in folders:
        d.text((4, y + 18), f"{group}:{folder.name}", fill=(230, 230, 230))
        for i, name in enumerate(
            ["wP", "wN", "wB", "wR", "wQ", "wK", "bP", "bN", "bB", "bR", "bQ", "bK"]
        ):
            p = folder / f"{name}.png"
            if not p.exists():
                p = folder / f"{name.lower()}.png"
            if p.exists():
                im = Image.open(p).convert("RGBA").resize((cell, cell), Image.LANCZOS)
                bg = Image.new("RGBA", (cell, cell), (200, 200, 200, 255))
                bg.alpha_composite(im)
                sheet.paste(bg.convert("RGB"), (labelw + i * cell, y + 18))
            else:
                d.text((labelw + i * cell + 4, y + 30), "??", fill=(255, 100, 100))
        y += cell + 18
sheet.save("tools/pieces_contact.png")
print("saved tools/pieces_contact.png")
