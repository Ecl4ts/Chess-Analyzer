import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.piece_data import CACHE
from tools.train_piece_model import PIECES, _load_set, make_sample

d = _load_set(CACHE / "rendered" / "cburnett")
rng = np.random.default_rng(7)
cell = 96
pad = 8
label_h = 20
sheet = Image.new("RGB", (len(PIECES) * (cell + pad) + pad, 3 * (cell + label_h + pad) + pad), (35, 35, 35))
draw = ImageDraw.Draw(sheet)
for variant in range(3):
    for col, key in enumerate(PIECES):
        sample = make_sample(d[key], col, rng)
        print(variant, key, float(sample.channels[0].max()), float(sample.channels[0].mean()), float(sample.channels[1].mean()))
        rgb = np.stack([sample.channels[0], sample.channels[2], sample.channels[1]], axis=2)
        view = cv2.resize((rgb * 255).astype(np.uint8), (cell, cell), interpolation=cv2.INTER_NEAREST)
        x = pad + col * (cell + pad)
        y = pad + variant * (cell + label_h + pad)
        sheet.paste(Image.fromarray(view), (x, y + label_h))
        draw.text((x + 2, y + 2), key, fill=(220, 220, 220))
sheet.save("tools/debug_channels.png")
print("saved")
