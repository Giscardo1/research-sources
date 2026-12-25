"""Slides of a lecture video. Usage: slides.py VIDEO OUTDIR [--fps 2]
1 sample frames; 2 split into still stretches; 3 average each stretch (removes noise), find and straighten the
projected screen; 4 read text with boxes (RapidOCR, local); 5 keep slides, drop room shots; 6 join build steps and
returns to an earlier slide. Writes OUTDIR/slide_NN.png, slide_NN_original.png and slides.json."""
import glob, json, os, re, subprocess, sys
import cv2, numpy as np, imageio_ffmpeg
from rapidfuzz import fuzz
from wordfreq import zipf_frequency
FF = imageio_ffmpeg.get_ffmpeg_exe()
CHANGE = 0.0022      # share of changed pixels that opens a new stretch (a mouse pointer stays below it)
STILL_S = 1.4        # shortest still stretch kept, seconds
FLASH_S = 0.9        # shorter ones, down to this, only if the frame has plain margins: a chapter title shown for a second


def info(v):
    c = cv2.VideoCapture(v); r = int(c.get(3)), int(c.get(4)), c.get(7) / max(c.get(5), 1); c.release(); return r


def samples(v, fps, w, h):
    p = subprocess.Popen([FF, "-loglevel", "error", "-i", v, "-vf", f"fps={fps},scale={w}:{h}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    n = w * h * 3
    while True:
        b = p.stdout.read(n)
        if len(b) < n: break
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    p.wait()


def stretches(v, fps, W, H):
    """[(first, last, mean change)] still stretches in sample indices."""
    w = 640; h = int(round(H * w / W / 2) * 2); out = []; prev = begin = None; base = None; diffs = []; ALL = []
    i = -1
    for i, f in enumerate(samples(v, fps, w, h)):
        g = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if prev is None: prev, base, begin = g, g, 0; continue
        d = float((cv2.absdiff(g, prev) > 22).mean()); b = float((cv2.absdiff(g, base) > 28).mean())
        ALL.append(d)
        if d > CHANGE or b > 2.5 * CHANGE:
            out.append((begin, i - 1, float(np.mean(diffs)) if diffs else 0)); begin, base, diffs = i, g, []
        else: diffs.append(d)
        prev = g
    out.append((begin, i, float(np.mean(diffs)) if diffs else 0))
    still = [t for t in out if (t[1] - t[0] + 1) / fps >= FLASH_S]
    # a slide with a film clip inside never stands still: in the gaps, keep scenes between hard cuts too
    blanks, u = [], 0
    for a, b, _ in still + [(i + 1, i + 1, 0)]:
        if (a - u) / fps >= 5: blanks.append((u, a - 1))
        u = b + 1
    moved = []
    for a, b in blanks:
        x = a
        for k in range(a + 1, b + 2):
            if k > b or k >= len(ALL) or ALL[k] > .2:   # the last gap may end with the film
                if (k - x) / fps >= 4: moved.append((x, k - 1, float(np.mean(ALL[x + 1:k]))))
                x = k
    return sorted(still + moved)


def average(v, a, b, W, H, n=12):
    """Mean of up to n full-size frames between seconds a and b: noise falls, still content stays sharp."""
    k = min(n, max(2, int((b - a) * 4))); r = k / max(b - a, .1)
    p = subprocess.run([FF, "-loglevel", "error", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", v, "-vf", f"fps={r:.4f}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(p, np.uint8); m = len(fr) // (W * H * 3)
    if not m: return None
    return np.median(fr[:m * W * H * 3].reshape(m, H, W, 3), axis=0).astype(np.uint8)


BANDS = None


def bands(pics):
    """Black bars around the slides, decided on the whole video: equal on the two sides, leaving a standard shape, seen in several
    scenes. One dark slide alone never decides, so a black slide is not cropped to its text."""
    if not pics: return None
    H, W = pics[0].shape[:2]; votes = {}
    for im in pics:
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY); col, row = np.where(g.max(0) > 40)[0], np.where(g.max(1) > 40)[0]
        if not len(col) or not len(row): continue
        x0, x1, y0, y1 = col[0], col[-1] + 1, row[0], row[-1] + 1
        for prop in (4 / 3, 16 / 9, 16 / 10):
            w = H * prop; h = W / prop
            if w < .97 * W and abs(x0 - (W - w) / 2) < .012 * W and abs(W - x1 - (W - w) / 2) < .012 * W: votes.setdefault((round((W - w) / 2), round((W + w) / 2), 0, H), []).append(1)
            if h < .97 * H and abs(y0 - (H - h) / 2) < .015 * H and abs(H - y1 - (H - h) / 2) < .015 * H: votes.setdefault((0, W, round((H - h) / 2), round((H + h) / 2)), []).append(1)
    if not votes: return None
    k = max(votes, key=lambda k: len(votes[k])); return k if len(votes[k]) >= min(3, len(pics)) else None


def unwarp(im, q):
    """Unwarp the quadrilateral q (tl, tr, br, bl) of a projected screen to a 1440-pixel-wide slide."""
    q = np.float32(q); L = lambda a, b: float(np.linalg.norm(q[a] - q[b]))
    w, h = max(L(0, 1), L(3, 2)), max(L(0, 3), L(1, 2))
    r = 4 / 3 if w / h < 1.5 else 16 / 9
    W, H = 1440, int(round(1440 / r))
    return cv2.warpPerspective(im, cv2.getPerspectiveTransform(q, np.float32([[0, 0], [W, 0], [W, H], [0, H]])), (W, H), flags=cv2.INTER_CUBIC)


def crop(im):
    """(slide, corners or None): drops black side bars; a projected screen seen in a room is unwarped."""
    H, W = im.shape[:2]; g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY); ox = oy = 0
    if BANDS and max(g[:, :BANDS[0]].max(initial=0), g[:, BANDS[1]:].max(initial=0), g[:BANDS[2]].max(initial=0), g[BANDS[3]:].max(initial=0)) <= 40:
        x0, x1, y0, y1 = BANDS; im = im[y0:y1, x0:x1]; g = g[y0:y1, x0:x1]; ox, oy = x0, y0
    H, W = g.shape
    s = cv2.GaussianBlur(g, (7, 7), 0)
    best = None
    for th in (cv2.threshold(s, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1], (cv2.absdiff(s, np.full_like(s, int(np.median(np.r_[s[:, :8].ravel(), s[:8].ravel()])))) > 16).astype(np.uint8) * 255):
        th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
        for c in cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            a = cv2.contourArea(c)
            if not .15 * W * H < a < .93 * W * H: continue
            hull = cv2.convexHull(c)
            for e in (.01, .02, .03, .05):
                q = cv2.approxPolyDP(hull, e * cv2.arcLength(hull, True), True)
                if len(q) == 4 and cv2.contourArea(q) > (best[0] if best else 0) and a / cv2.contourArea(q) > .93: best = (cv2.contourArea(q), q.reshape(4, 2).astype(np.float32)); break
    if not best: return im, None
    q = best[1]; s_, d_ = q.sum(1), q[:, 0] - q[:, 1]
    q = np.float32([q[s_.argmin()], q[d_.argmax()], q[s_.argmax()], q[d_.argmin()]])
    w, h = np.linalg.norm(q[0] - q[1]), np.linalg.norm(q[0] - q[3])
    if not .9 < w / max(h, 1) < 2.4: return im, None
    # a box inside a full-screen slide is level; a projected screen is tilted, or stands in a dark room with a margin
    sides = [np.degrees(np.arctan2(*(q[j] - q[i])[::o])) for i, j, o in ((0, 1, -1), (3, 2, -1), (0, 3, 1), (1, 2, 1))]
    outside = np.ones((H, W), np.uint8); cv2.fillConvexPoly(outside, q.astype(np.int32), 0)
    margin = min(q[:, 0].min() / W, 1 - q[:, 0].max() / W, q[:, 1].min() / H, 1 - q[:, 1].max() / H)
    skewed = max(abs(x) for x in sides) > 1.2; dark = float(np.median(g[outside > 0])) < .55 * float(np.median(g[outside == 0]))
    if not (dark and (skewed or margin > .02)): return im, None
    return unwarp(im, q), (q + np.float32([ox, oy])).tolist()   # corners in whole-frame coordinates


_OCR = None
def read_lines(im):
    """[{t, x, y, w, h, s}] lines of text, coordinates 0-1."""
    global _OCR
    if _OCR is None:
        import rapidocr
        from rapidocr import RapidOCR
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "documents", ".venv", "lib"); m = glob.glob(d + "/python*/site-packages/rapidocr/models")
        p = {"Global.log_level": "warning"}
        if m:
            r = os.path.join(m[0], "latin_PP-OCRv5_rec_mobile.onnx"); t = os.path.join(m[0], "ch_PP-OCRv5_det_mobile.onnx")
            if os.path.exists(r): p["Rec.model_path"] = r
            if os.path.exists(t): p["Det.model_path"] = t
        _OCR = RapidOCR(params=p)
    H, W = im.shape[:2]; out = []
    # the detector sometimes skips a perfectly clear line at one size: one size is enough, strisce() recovers the line
    for wide in (1600,):
        k = wide / W; z = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA); r = _OCR(z, use_det=True, use_cls=True, use_rec=True)   # flags persist between calls
        if r is None or r.txts is None: continue
        fresh = []
        for b, t, s in zip(r.boxes, r.txts, r.scores):
            b = np.asarray(b, float) / k
            if s < .5 or not t.strip(): continue
            x0, y0, x1, y1 = b[:, 0].min(), b[:, 1].min(), b[:, 0].max(), b[:, 1].max()
            l = dict(t=t.strip(), x=round(float(x0) / W, 4), y=round(float(y0) / H, 4), w=round(float(x1 - x0) / W, 4), h=round(float(y1 - y0) / H, 4), s=round(float(s), 3))
            above = sum(max(0, min(l["x"] + l["w"], m["x"] + m["w"]) - max(l["x"], m["x"])) * max(0, min(l["y"] + l["h"], m["y"] + m["h"]) - max(l["y"], m["y"])) for m in out)
            if above < .15 * l["w"] * l["h"] and (wide == 1600 or l["s"] > .8): fresh.append(l)
        out += fresh
    return order(merge(out + strips(im, out), W / H))


def strips(im, lines):
    """Lines the detector missed: line-shaped strips of ink not covered by any reading, read without detection."""
    k = 1440 / im.shape[1]; z = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC); H, W = z.shape[:2]
    m = ink(z).astype(np.uint8)
    for l in lines: m[max(0, int((l["y"] - .004) * H)):int((l["y"] + l["h"] + .004) * H), max(0, int((l["x"] - .01) * W)):int((l["x"] + l["w"] + .01) * W)] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 27), np.uint8)); n, _, st, _ = cv2.connectedComponentsWithStats(m); out = []
    for x, y, w, h, a in st[1:]:
        if not (.015 * H < h < .1 * H and w > 3 * h and a > .3 * w * h): continue
        c = z[max(0, y - 6):y + h + 6, max(0, x - 8):x + w + 8]; r = _OCR(c, use_det=False, use_cls=False, use_rec=True)
        t, q = (r.txts[0].strip(), float(r.scores[0])) if r is not None and r.txts else ("", 0)
        mark = t[:1] in "•●▪■◦-–" and bool(t); t = t.lstrip("•●▪■◦-– ").strip()
        if mark: d = int(1.3 * h); x += d; w -= d   # the strip starts at the bullet mark, the line after it
        if q > .85 and len(re.findall(r"\w", t)) >= 3: out.append(dict(t=t, x=round(x / W, 4), y=round(y / H, 4), w=round(w / W, 4), h=round(h / H, 4), s=round(q, 3), origin="strip", mark=mark))
    return out


def order(r):
    """Reading order: rows from the top, each from left to right."""
    out, current = [], []
    for l in sorted(r, key=lambda l: l["y"] + l["h"] / 2):
        if current and l["y"] + l["h"] / 2 > np.mean([m["y"] + m["h"] / 2 for m in current]) + .5 * min(l["h"], current[0]["h"]): out += sorted(current, key=lambda m: m["x"]); current = []
        current.append(l)
    return out + sorted(current, key=lambda m: m["x"])


def merge(r, prop):
    """Join pieces of one printed line that the detector split (gap under 0.9 of the line height)."""
    r = sorted(r, key=lambda l: l["x"]); out = []
    for l in r:
        for m in out:
            hy = min(l["y"] + l["h"], m["y"] + m["h"]) - max(l["y"], m["y"]); gap = (l["x"] - m["x"] - m["w"]) * prop
            if hy > .6 * min(l["h"], m["h"]) and max(l["h"], m["h"]) < 1.6 * min(l["h"], m["h"]) and -.5 * l["h"] < gap < .55 * min(l["h"], m["h"]):
                y1 = max(l["y"] + l["h"], m["y"] + m["h"]); m["t"] += " " + l["t"]; m["w"] = round(l["x"] + l["w"] - m["x"], 4); m["y"] = min(l["y"], m["y"]); m["h"] = round(y1 - m["y"], 4); m["s"] = min(l["s"], m["s"]); break
        else: out.append(dict(l))
    return out


def ink(im):
    """Mask of what is drawn on the slide: pixels that differ from their wide neighbourhood."""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    return cv2.absdiff(g, cv2.medianBlur(g, 41)) > 38


def equal(a, b):
    """The same picture: same words in other colours, or with another item highlighted, is another slide."""
    A, B = (cv2.GaussianBlur(cv2.resize(x, (480, 270), interpolation=cv2.INTER_AREA), (3, 3), 0) for x in (a, b))
    return float((cv2.absdiff(A, B).max(2) > 38).mean()) < .004


def continues(a, b):
    """Slide b shows all that a showed, possibly with more: a build step, not a new slide."""
    A, B = (cv2.GaussianBlur(cv2.resize(x, (960, 540), interpolation=cv2.INTER_AREA), (3, 3), 0) for x in (a, b))
    k = ink(A)
    if k.mean() < .002: return False
    return float((cv2.absdiff(A, B).max(2) > 45)[k].mean()) < .06 and (np.abs(np.median(A.reshape(-1, 3), 0) - np.median(B.reshape(-1, 3), 0)) < 14).all()


def plain_margins(im):
    """Side and bottom margins of one plain colour (or black bars around them)."""
    g = im.max(2); c = np.where(g.max(0) > 40)[0]
    if len(c) < .4 * im.shape[1]: return False
    z = cv2.GaussianBlur(cv2.resize(im[:, c[0]:c[-1] + 1], (320, 180)), (3, 3), 0).astype(np.int16)
    return all(float(np.abs(x - np.median(x.reshape(-1, 3), 0)).max(2).mean()) < 9 for x in (z[90:, 3:10], z[90:, -10:-3], z[-10:-3, :]))


def flat(im):
    """Share of the most common colour: slides have a wide plain ground, filmed rooms do not. Idea from video-to-slides
    (github.com/PeterPanSwift/video-to-slides, MIT licence); alone it would discard slides with a gradient, so it only
    counts together with how little can be read."""
    q = (cv2.resize(im, (192, 108), interpolation=cv2.INTER_AREA) // 16).reshape(-1, 3).astype(int); _, c = np.unique(q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2], return_counts=True)
    return float(c.max() / len(q))


def words(r): return re.findall(r"\w{2,}", " ".join(l["t"] for l in r).lower())


def present(l, r):
    """Line l is also in reading r, at the same place."""
    return any(abs(l["x"] - m["x"]) < .03 and abs(l["y"] - m["y"]) < .03 and fuzz.ratio(l["t"].lower(), m["t"].lower()) > 75 for m in r)


def main(v, out, fps=2.0):
    os.makedirs(out, exist_ok=True); W, H, D = info(v); S = []
    for f in glob.glob(out + "/slide_[0-9][0-9]*.png"): os.remove(f)   # pictures of an earlier run of this same script
    tt = stretches(v, fps, W, H); print(len(tt), "still stretches", flush=True)
    ready = []
    for a, b, mov in tt:
        t0, t1 = a / fps, (b + 1) / fps
        im = average(v, t0 + .25, max(t1 - .3, t0 + .6), W, H)
        if im is not None and (t1 - t0 >= STILL_S or plain_margins(im)): ready.append((t0, t1, im, mov))
    global BANDS
    BANDS = bands([x[2] for x in ready]); print("black bars:", BANDS)
    for t0, t1, im, mov in ready: upright, q = crop(im); S.append(dict(t0=t0, t1=t1, im=im, upright=upright, q=q, mov=mov, reject=None))
    # a fixed camera sees the screen always in the same place: use the median corners of the shots that agree
    Q = [np.float32(s["q"]) for s in S if s["q"]]
    cache = out + "/readings.json"; cached = {(round(x["t0"], 2), round(x["t1"], 2)): x["ocr"] for x in json.load(open(cache))} if os.path.exists(cache) else {}
    for s in S:
        if s["q"]:
            nearby = [q for q in Q if np.abs(q - np.float32(s["q"])).max() < .035 * W]
            if len(nearby) < min(3, len(S)): s["to_drop"] = True   # a screen filmed in a room stays put; a tilted shape seen once is a picture
            else: s["q"] = np.median(nearby, axis=0).tolist(); s["upright"] = unwarp(s["im"], s["q"])
        if s.pop("to_drop", False): s["q"] = None; s["upright"] = s["im"] if not BANDS else s["im"][BANDS[2]:BANDS[3], BANDS[0]:BANDS[1]]
        k = (round(s["t0"], 2), round(s["t1"], 2))
        if k in cached: s["ocr"] = cached[k]
        elif s is not S[0] and s["upright"].shape == last_one["upright"].shape and (cv2.absdiff(s["upright"], last_one["upright"]) > 30).mean() < .0005: s["ocr"] = [dict(l) for l in last_one["ocr"]]
        else: s["ocr"] = read_lines(s["upright"])
        last_one = s; k in cached or print(f"  read {s['t0']:.0f}-{s['t1']:.0f} s", flush=True)
        s["n"] = len(words(s["ocr"]))
    json.dump([dict(t0=s["t0"], t1=s["t1"], ocr=s["ocr"]) for s in S], open(cache, "w"), ensure_ascii=False)
    # room shots: no clearly readable words, and margins that are not one flat colour. All of them are listed at the end.
    for s in S:
        good = [w for l in s["ocr"] if l["s"] >= .85 for w in re.findall(r"[^\W_]{3,}", l["t"])]; area = sum(l["w"] * l["h"] for l in s["ocr"] if l["s"] >= .85)
        z = cv2.GaussianBlur(cv2.resize(s["upright"], (320, 180)), (3, 3), 0).astype(np.int16); sides = [z[60:, :8], z[60:, -8:], z[-8:, :]]
        flats = all(np.abs(x - np.median(x.reshape(-1, 3), 0)).max(2).mean() < 6 for x in sides)
        s["reject"] = None if len(good) >= 3 and area > .012 or flats and s["n"] >= 2 or flats and s["t1"] - s["t0"] > 6 else "shot"
        f = flat(s["upright"]); edge = max(float(np.abs(x - np.median(x.reshape(-1, 3), 0)).max(2).mean()) for x in sides)
        real = {w.lower() for w in good if len(w) >= 4 and max(zipf_frequency(w, x) for x in ("it", "en", "fr", "de", "es")) >= 3}
        if s["reject"] and f > .35 and len(real) >= 2: s["reject"] = None   # a figure with few words on a plain ground is a slide
        if not s["q"] and edge > 20 and f < .25 and len(real) < 2: s["reject"] = "shot"   # chalk scribbles give no real words
    G = []
    for s in S:
        if s["reject"]: continue
        if G:
            u = G[-1][-1]
            if continues(u["upright"], s["upright"]) or continues(s["upright"], u["upright"]): G[-1].append(s); continue
        # a return to an earlier slide
        for g in G:
            f = max(g, key=lambda x: x["n"])
            if f["n"] > 5 and s["n"] > 5 and fuzz.token_sort_ratio(" ".join(words(f["ocr"])), " ".join(words(s["ocr"]))) > 88 and any(equal(x["upright"], s["upright"]) for x in g): s["return_to"] = g[0]["num"]; break
        if s.get("return_to"): continue
        s["num"] = len(G) + 1; G.append([s])
    res = []
    for i, g in enumerate(G, 1):
        f = max(g, key=lambda x: (float(ink(cv2.resize(x["upright"], (960, 540))).mean().round(3)), x["n"])); seen, steps = [], []
        # a line that the last reading missed but an earlier step had, and whose pixels are still there, is kept
        for s in g:
            for l in s["ocr"]:
                center = lambda m: m["x"] < l["x"] + l["w"] / 2 < m["x"] + m["w"] and m["y"] < l["y"] + l["h"] / 2 < m["y"] + m["h"]
                if s is not f and len(l["t"]) > 3 and l["s"] > .8 and not present(l, f["ocr"]) and not any(center(m) for m in f["ocr"]):
                    Hh, Ww = f["upright"].shape[:2]; z = np.s_[int(l["y"] * Hh):int((l["y"] + l["h"]) * Hh) + 1, int(l["x"] * Ww):int((l["x"] + l["w"]) * Ww) + 1]
                    if s["upright"].shape == f["upright"].shape and (cv2.absdiff(s["upright"][z], f["upright"][z]) > 60).mean() < .05: f["ocr"].append(dict(l, origin="step"))
        f["ocr"] = order(f["ocr"])
        for s in g[: g.index(f) + 1]:
            fresh = [l for l in f["ocr"] if present(l, s["ocr"]) and l not in seen]
            if fresh: steps.append(dict(t=round(s["t0"], 1), lines=[f["ocr"].index(l) for l in fresh])); seen += fresh
        rest = [k for k, l in enumerate(f["ocr"]) if l not in seen]
        if rest and steps: steps[-1]["lines"] += rest
        cv2.imwrite(f"{out}/slide_{i:02d}.png", f["upright"])
        if f["q"]: cv2.imwrite(f"{out}/slide_{i:02d}_original.png", f["im"])
        back = [[round(s["t0"], 1), round(s["t1"], 1)] for s in S if s.get("return_to") == i]
        res.append(dict(n=i, t0=round(g[0]["t0"], 1), t1=round(g[-1]["t1"], 1), returns=back, unwarped=bool(f["q"]), corners=f["q"], lines=f["ocr"], steps=steps))
    json.dump(dict(video=v, bands=BANDS, duration=D, slide=res, discarded=[[round(s["t0"], 1), round(s["t1"], 1)] for s in S if s["reject"]]), open(out + "/slides.json", "w"), ensure_ascii=False, indent=1)
    print(len(res), "slides,", sum(bool(s["reject"]) for s in S), "shots discarded")
    for s in res: print(s["n"], s["t0"], s["t1"], "steps", [p["t"] for p in s["steps"]], "|", (s["lines"][0]["t"] if s["lines"] else "")[:60], "| unwarped" if s["unwarped"] else "")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 2.0)
