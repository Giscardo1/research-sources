"""Pictures of the slides as files. Usage: images.py OUTDIR   (after lecture.py)
images/slide_NN_figK.png (straight, cleaned), _original.png (untouched crop), .txt (writing inside, if any).
Cleaning = geometry, contrast, edges only. No AI enlargement: it could invent detail in an ECG or a scan."""
import json, os, sys
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slides import read_lines


def tilt(g):
    """Tilt in degrees of the long straight edges near horizontal/vertical; 0 when they do not agree."""
    L = cv2.HoughLinesP(cv2.Canny(g, 60, 160), 1, np.pi / 1440, 80, minLineLength=int(.3 * min(g.shape)), maxLineGap=6)
    if L is None: return 0.0
    a = []
    for x0, y0, x1, y1 in L.reshape(-1, 4):
        t = np.degrees(np.arctan2(y1 - y0, x1 - x0)); t = (t + 45) % 90 - 45
        if abs(t) < 12: a += [t] * int(np.hypot(x1 - x0, y1 - y0) // 20)
    if len(a) < 12: return 0.0
    m = float(np.median(a)); return m if .4 < abs(m) and np.percentile(np.abs(np.array(a) - m), 60) < .5 else 0.0


def clean(im):
    """(cleaned picture, what was done)"""
    done = []; t = tilt(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)); H, W = im.shape[:2]
    if t:
        b = np.median(np.r_[im[0], im[-1], im[:, 0], im[:, -1]], axis=0).tolist()
        im = cv2.warpAffine(im, cv2.getRotationMatrix2D((W / 2, H / 2), t, 1), (W, H), flags=cv2.INTER_CUBIC, borderValue=b); done.append(f"straightened by {t:.1f} degrees")
    k = min(3, max(1, 1400 / W))
    if k > 1.05: im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_LANCZOS4); done.append(f"enlarged {k:.1f} times (plain interpolation)")
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB); l = lab[..., 0]; a, b = np.percentile(l, (.5, 99.5))
    if b - a < 215 and b - a > 20: lab[..., 0] = np.clip((l.astype(np.float32) - a) * 255 / (b - a), 0, 255).astype(np.uint8); im = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR); done.append("contrast stretched")
    im = cv2.addWeighted(im, 1.5, cv2.GaussianBlur(im, (0, 0), 1.4 * max(1, k / 1.5)), -.5, 0); done.append("sharper edges")
    return im, done


def main(d):
    L = json.load(open(d + "/lecture.json")); os.makedirs(d + "/images", exist_ok=True); E = []
    for s in L["slide"]:
        im = cv2.imread(f"{d}/slide_{s['n']:02d}.png"); H, W = im.shape[:2]
        for i, f in enumerate(s["structure"]["figures"], 1):
            m = .006; x0, y0 = int(max(0, f["x"] - m) * W), int(max(0, f["y"] - m) * H); x1, y1 = int(min(1, f["x"] + f["w"] + m) * W), int(min(1, f["y"] + f["h"] + m) * H)
            c = im[y0:y1, x0:x1]; n = f"slide_{s['n']:02d}_fig{i}"; p, done = clean(c); cv2.imwrite(f"{d}/images/{n}_original.png", c); cv2.imwrite(f"{d}/images/{n}.png", p)
            t = [l["t"] for l in read_lines(c) if len(l["t"]) > 1 or l["t"].isdigit()]   # read on the untouched crop
            if t: open(f"{d}/images/{n}.txt", "w").write("\n".join(t) + "\n")
            f["file"] = n + ".png"; E.append(dict(file=n + ".png", slide=s["n"], minute=s["t0"], cleaning=done, text=t))
    json.dump(L, open(d + "/lecture.json", "w"), ensure_ascii=False, indent=1); json.dump(E, open(d + "/images/list.json", "w"), ensure_ascii=False, indent=1); print(len(E), "pictures,", sum(bool(e["text"]) for e in E), "with words")


if __name__ == "__main__": main(sys.argv[1])
