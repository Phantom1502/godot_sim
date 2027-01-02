import glob
import numpy as np
from PIL import Image, ImageDraw

total = clicks = moves = 0
shots = []
for f in sorted(glob.glob("dataset/*.npz")):
    d = np.load(f)
    fr, a, cur = d["frames"], d["action"], d["cursor"]
    total += len(a)
    clicks += int(a[:, 2].sum())
    moves += int(np.any(a[:, :2] != 0, axis=1).sum())
    for i in np.flatnonzero(a[:, 2]):
        if len(shots) < 12:
            im = Image.fromarray(fr[i])
            x, y = (cur[i] + a[i, :2]) * fr.shape[2] / 1280
            ImageDraw.Draw(im).ellipse([x - 8, y - 8, x + 8, y + 8], outline=(255, 0, 255), width=2)
            shots.append(im)

print(f"mẫu: {total}, có di chuột: {moves}, click: {clicks}")
if shots:
    w, h = shots[0].size
    sheet = Image.new("RGB", (w * 3, h * ((len(shots) + 2) // 3)))
    for k, im in enumerate(shots):
        sheet.paste(im, (k % 3 * w, k // 3 * h))
    sheet.save("check_clicks.png")