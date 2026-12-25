"""Contact sheet with the structure drawn on each slide. Usage: boxes.py OUTDIR FILE.jpg [--figures] [N ...]   red = pictures, green = table, blue = text, pink = title"""
import cv2, json, sys
import numpy as np
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from structure import checked_boxes, structure, tables
d, f = sys.argv[1:3]; N = [int(x) for x in sys.argv[3:] if x.isdigit()]; I = []; only = "--figures" in sys.argv
F = json.load(open(d + "/fixed.json")) if os.path.exists(d + "/fixed.json") else dict(window=None, slide=[])
for s in json.load(open(d + "/lecture.json"))["slide"]:
    if N and s["n"] not in N: continue
    m = cv2.imread(f"{d}/slide_{s['n']:02d}.png"); r = s["structure"]; m = cv2.resize(m, (400, 300))
    if only and not r["figures"]: continue
    box = lambda x, y, w, h, c, k=2: cv2.rectangle(m, (int(x * 400), int(y * 300)), (int((x + w) * 400), int((y + h) * 300)), c, k)
    for p in r["figures"]: box(p["x"], p["y"], p["w"], p["h"], (0, 0, 255))
    for i in r["table_lines"]: l = s["lines"][i]; box(l["x"], l["y"], l["w"], l["h"], (0, 160, 0), 1)
    for i in r["title_lines"]: l = s["lines"][i]; box(l["x"], l["y"], l["w"], l["h"], (255, 0, 255), 1)
    for p in r["points"]: box(p["x"], p["y"], p["w"], p["y1"] - p["y"], (255, 130, 0), 1)
    cv2.putText(m, str(s["n"]), (4, 294), 0, .8, (0, 0, 255), 2); I.append(m)
while len(I) % 5: I.append(np.zeros_like(I[0]))
cv2.imwrite(f, np.vstack([np.hstack(I[i:i + 5]) for i in range(0, len(I), 5)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
