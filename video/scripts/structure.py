"""Structure of one slide: title, bullets with level, table, figures, footer. structure(image, lines) -> dict (coordinates 0-1)."""
import re
import cv2, numpy as np

DEBUG = False
BULLET = re.compile(r"^\s*(?:[•●▪■◦○►▸➢✓·*–—-]|\d{1,2}[.)])\s+")


def inside(l, b, q=.6):
    ix = max(0, min(l["x"] + l["w"], b["x"] + b["w"]) - max(l["x"], b["x"])); iy = max(0, min(l["y"] + l["h"], b["y"] + b["h"]) - max(l["y"], b["y"]))
    return ix * iy > q * l["w"] * l["h"]


def background_color(z):
    """Background colour (BGR) from the side and bottom margins, where pictures seldom reach."""
    H, W = z.shape[:2]; a = int(.3 * H)
    return np.median(np.r_[z[a:, :int(.03 * W)].reshape(-1, 3), z[a:, int(.97 * W):].reshape(-1, 3), z[int(.95 * H):].reshape(-1, 3)], axis=0)


def gradient_background(z):
    """Background at every pixel, in LAB: each row goes linearly from the left margin colour to the right one."""
    H, W = z.shape[:2]; lab = cv2.cvtColor(z, cv2.COLOR_BGR2LAB).astype(np.float32); k = max(3, int(.02 * W)); base = cv2.cvtColor(np.uint8([[background_color(z)]]), cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)
    L = np.median(lab[:, 2:k + 2], axis=1); R = np.median(lab[:, -k - 2:-2], axis=1)
    for M, other in ((L, R), (R, L)):   # a picture that touches one margin: trust the other margin, or the general colour
        for y in range(H):
            if np.abs(M[y] - base).max() > 45: M[y] = other[y] if np.abs(other[y] - base).max() <= 45 else M[y] if np.abs(M[y] - other[y]).max() < 8 and y < .3 * H else base
    t = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]; return L[:, None] * (1 - t) + R[:, None] * t


def figures(z, lines, blank=None):
    """Boxes of pictures and charts: textured or coloured areas that are not text, rules or flat bands."""
    H, W = z.shape[:2]; lab = cv2.cvtColor(z, cv2.COLOR_BGR2LAB).astype(np.int16)
    g = cv2.cvtColor(z, cv2.COLOR_BGR2GRAY); m = (cv2.absdiff(g, cv2.medianBlur(g, 41)) > 30).astype(np.uint8)
    background = gradient_background(z).astype(np.int16); m |= (np.abs(lab - background).max(2) > 40).astype(np.uint8)
    # pale panels too (the pink paper of an ECG): smooth colour slightly off the background
    pal = (np.abs(cv2.medianBlur(cv2.cvtColor(z, cv2.COLOR_BGR2LAB), 9).astype(np.int16) - background).max(2) > 9).astype(np.uint8); pal = cv2.morphologyEx(pal, cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))
    if pal[int(.2 * H):].mean() < .8: m |= pal
    # flat bands (header bar, side bar) reach an edge and have hardly any texture
    n, lb, st, _ = cv2.connectedComponentsWithStats(m)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if (w > .9 * W and h < .3 * H and (y < .03 * H or y + h > .97 * H) and a > .7 * w * h or h > .9 * H and w < .2 * W or w > .97 * W and h > .97 * H and a < .1 * W * H) : m[lb == i] = 0
    if blank:
        a = np.s_[max(0, int((blank["y"] - .025) * H)):int((blank["y"] + blank["h"] + .025) * H), max(0, int((blank["x"] - .03) * W)):int((blank["x"] + blank["w"] + .03) * W)]; m[a] = 0; z = z.copy(); z[a] = background_color(z); g = cv2.cvtColor(z, cv2.COLOR_BGR2GRAY)
    whole = m.copy()
    for l in lines: m[max(0, int((l["y"] - .006) * H)):int((l["y"] + l["h"] + .006) * H), max(0, int((l["x"] - .035) * W)):int((l["x"] + l["w"] + .006) * W)] = 0
    # thin frames drawn around a picture (not a table, not the slide itself)
    frames = []
    for c in cv2.findContours(cv2.dilate(m, np.ones((3, 3), np.uint8)), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if w > .12 * W and h > .12 * H and w * h < .8 * W * H and cv2.contourArea(c) > .93 * w * h: frames.append(dict(x=x / W, y=y / H, w=w / W, h=h / H))
    frames = [c for c in frames if sum(inside(l, c) for l in lines) < 6]
    # rules of tables and underlines: long and thin
    for k in (np.ones((1, W // 12), np.uint8), np.ones((H // 8, 1), np.uint8)):
        r = cv2.morphologyEx(m, cv2.MORPH_OPEN, k); thick = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)); m[(cv2.dilate(r, np.ones((3, 3), np.uint8)) > 0) & (cv2.dilate(thick, np.ones((9, 9), np.uint8)) == 0)] = 0
    # what is really drawn: strokes left once text, rules and flat fills are gone
    only = (cv2.absdiff(g, cv2.medianBlur(g, 41)) > 30).astype(np.uint8) & m
    c = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((H // 22, W // 32), np.uint8)); out = []
    n, _, st, _ = cv2.connectedComponentsWithStats(c)
    def full(f):
        """Bars, areas or photographs inside: coloured surfaces that are neither text nor the panel itself."""
        a_ = np.s_[int(f["y"] * H):int((f["y"] + f["h"]) * H), int(f["x"] * W):int((f["x"] + f["w"]) * W)]
        c_ = lab[a_]; ground = np.median(c_.reshape(-1, 3), 0); other = (np.abs(c_ - ground).max(2) > 22).astype(np.uint8); y0_, x0_ = int(f["y"] * H), int(f["x"] * W)
        for l in lines: other[max(0, int((l["y"] - .006) * H) - y0_):max(0, int((l["y"] + l["h"] + .006) * H) - y0_), max(0, int((l["x"] - .02) * W) - x0_):max(0, int((l["x"] + l["w"] + .006) * W) - x0_)] = 0
        o = cv2.morphologyEx(other, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)); n, _, st, _ = cv2.connectedComponentsWithStats(o); H1, W1 = o.shape
        # header rows and columns of a table are long bands: they do not count
        return sum(int(t[4]) for t in st[1:] if not (t[2] > .8 * W1 or t[3] > .8 * H1 and t[2] < .4 * W1)) / max(1, o.size) > .035
    def panel(f):
        """A frame or tinted box around text: several lines of words and almost nothing drawn."""
        T = [l for l in lines if inside(l, f) and len(l["t"].split()) >= 2]
        if len(T) < 4: return False
        q = only[int(f["y"] * H):int((f["y"] + f["h"]) * H), int(f["x"] * W):int((f["x"] + f["w"]) * W)]
        if full(f): return False
        return q.mean() < .02 and sum(l["w"] * l["h"] for l in T) > .1 * f["w"] * f["h"]
    pieces = []
    def cut(x, y, w, h, lvl=0):
        f = dict(x=x / W, y=y / H, w=w / W, h=h / H); T = [l for l in lines if len(l["t"].split()) >= 4 and l["w"] > .15 and inside(l, f, .5)]
        if T: hb = float(np.percentile([l["h"] for l in T], 75)); T = [l for l in T if l["h"] >= .72 * hb]
        if lvl == 0 and panel(f): return
        here = [l for l in lines if inside(l, f)]; t_ = table(here) if len(here) >= 6 and lvl == 0 else None
        if t_ and len(t_[1]) >= .7 * len(here) or len(here) >= 6 and lvl == 0 and full(f) and (len(T) < 3 or whole[y:y + h, x:x + w].mean() > .92): pieces.append((x, y, w, h, 0)); return   # a table stays whole
        if lvl < 4 and len(T) >= 3 and sum(l["w"] * l["h"] for l in T) < .35 * f["w"] * f["h"]:
            tx0, ty0, tx1, ty1 = min(l["x"] for l in T) * W, min(l["y"] for l in T) * H, max(l["x"] + l["w"] for l in T) * W, max(l["y"] + l["h"] for l in T) * H; tries = []
            for r in ((x, y, w, int(ty0) - y - 4), (int(tx1) + 4, y, x + w - int(tx1) - 4, h), (x, y, int(tx0) - x - 26, h), (x, int(ty1) + 4, w, y + h - int(ty1) - 4), (int(tx1) + 4, int(ty0) - 4, x + w - int(tx1) - 4, y + h - int(ty0) + 4), (int(tx1) + 4, y, x + w - int(tx1) - 4, int(ty1) - y)):
                if r[2] > .07 * W and r[3] > .08 * H: tries.append(r)
            keep = []
            for r in sorted(tries, key=lambda r: -int(m[r[1]:r[1] + r[3], r[0]:r[0] + r[2]].sum())):
                if all(r[0] >= q[0] + q[2] - 6 or q[0] >= r[0] + r[2] - 6 or r[1] >= q[1] + q[3] - 6 or q[1] >= r[1] + r[3] - 6 for q in keep):
                    q = m[r[1]:r[1] + r[3], r[0]:r[0] + r[2]]; yy, xx = np.where(q)
                    if len(xx) > 200: keep.append((r[0] + int(xx.min()), r[1] + int(yy.min()), int(np.ptp(xx)) + 1, int(np.ptp(yy)) + 1))
            if keep:
                for r in keep: cut(*r, lvl + 1)
                return
        pieces.append((x, y, w, h, 0))
    for x, y, w, h, a in st[1:]: cut(int(x), int(y), int(w), int(h))
    for x, y, w, h, a in pieces:
        if w > .07 * W and h > .08 * H and w * h > .012 * W * H and m[y:y + h, x:x + w].mean() > .02: out.append(dict(x=x / W, y=y / H, w=w / W, h=h / H))
    def drawing(f):
        q = only[int(f["y"] * H):int((f["y"] + f["h"]) * H), int(f["x"] * W):int((f["x"] + f["w"]) * W)]; z_ = g[int(f["y"] * H):int((f["y"] + f["h"]) * H), int(f["x"] * W):int((f["x"] + f["w"]) * W)]
        return q.mean() > .004 or not any(inside(l, f) for l in lines) and z_.std() > 12
    if DEBUG: print([(round(f["x"], 2), round(f["y"], 2), round(f["w"], 2), round(f["h"], 2), round(float(only[int(f["y"] * H):int((f["y"] + f["h"]) * H), int(f["x"] * W):int((f["x"] + f["w"]) * W)].mean()), 4), panel(f)) for f in out])
    out = [f for f in out if drawing(f) and not panel(f) and max(f["w"] * W, f["h"] * H) < 5 * min(f["w"] * W, f["h"] * H) + 60]
    # a box never cuts through a drawn stroke: it grows to hold every stroke that crosses its edge
    _, lb, st, _ = cv2.connectedComponentsWithStats(whole)
    for f in out:
        x, y, w, h = int(f["x"] * W), int(f["y"] * H), int(f["w"] * W), int(f["h"] * H)
        for i in np.unique(lb[max(0, y):y + h, max(0, x):x + w]):
            a, b, c, e, n = st[i]
            if i and n > 60 and c * e < .85 * W * H and not (c > .9 * W and e < .3 * H):
                u = dict(x=min(f["x"], a / W), y=min(f["y"], b / H)); u["w"] = max(f["x"] + f["w"], (a + c) / W) - u["x"]; u["h"] = max(f["y"] + f["h"], (b + e) / H) - u["y"]
                if sum(inside(l, u, .5) for l in lines if len(l["t"].split()) >= 4 and l["w"] > .15) > sum(inside(l, f, .5) for l in lines if len(l["t"].split()) >= 4 and l["w"] > .15): continue
                x1, y1 = max(f["x"] + f["w"], (a + c) / W), max(f["y"] + f["h"], (b + e) / H); f["x"], f["y"] = min(f["x"], a / W), min(f["y"], b / H); f["w"], f["h"] = x1 - f["x"], y1 - f["y"]
    out = [f for f in out if not any(inside(f, c) for c in frames)] + frames
    long_ones = [l for l in lines if len(l["t"].split()) >= 4 and l["w"] > .15]
    swallows = lambda f: sum(inside(l, f, .5) for l in long_ones)
    changes = True
    while changes:   # merge boxes that touch, unless the union would swallow running text that neither held
        changes = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if a["x"] < b["x"] + b["w"] + .012 and b["x"] < a["x"] + a["w"] + .012 and a["y"] < b["y"] + b["h"] + .015 and b["y"] < a["y"] + a["h"] + .015:
                    x, y = min(a["x"], b["x"]), min(a["y"], b["y"]); u = dict(x=x, y=y, w=max(a["x"] + a["w"], b["x"] + b["w"]) - x, h=max(a["y"] + a["h"], b["y"] + b["h"]) - y)
                    if swallows(u) > swallows(a) + swallows(b): continue
                    out[i] = u; out.pop(j); changes = True; break
            if changes: break
    return [dict({k: round(float(v), 4) for k, v in f.items()}, full=bool(full(f))) for f in out]


def lines_y(R):
    out = []
    for l in sorted(R, key=lambda l: l["y"] + l["h"] / 2):
        if out and l["y"] + l["h"] / 2 < np.mean([m["y"] + m["h"] / 2 for m in out[-1]]) + .5 * l["h"]: out[-1].append(l)
        else: out.append([l])
    return [sorted(r, key=lambda l: l["x"]) for r in out]


def table(R, grid=True):
    """(cells, used lines) if at least 3 rows share at least 2 column starts, else None."""
    rr = lines_y(R); multi = [i for i, r in enumerate(rr) if len(r) >= 2]
    if len(multi) < 3: return None
    # longest run of rows, allowing single-cell rows (wrapped cells) inside
    a, b = multi[0], multi[-1]; zone = rr[a:b + 1]
    if len(multi) < .6 * len(zone): return None
    col = []
    for l in sorted((l for r in zone if len(r) >= 2 for l in r), key=lambda l: l["x"]):
        for c in col:
            if l["x"] < c[1] and l["x"] + l["w"] > c[0]: c[0] = min(c[0], l["x"]); c[1] = max(c[1], l["x"] + l["w"]); c[2] += 1; break
        else: col.append([l["x"], l["x"] + l["w"], 1])
    col.sort(); col = [c for c in col if c[2] >= max(2, .4 * len(multi))]
    if len(col) < 2 or any(p[1] > q[0] for p, q in zip(col, col[1:])): return None
    cells = []
    for r in zone:
        row = [""] * len(col)
        for l in r:
            k = min(range(len(col)), key=lambda k: abs(np.clip(l["x"] + l["w"] / 2, col[k][0], col[k][1]) - l["x"] - l["w"] / 2)); row[k] = (row[k] + " " + l["t"]).strip()
        if cells and not row[0] and sum(bool(c) for c in row) < len(col) / 2 + .5: cells[-1] = [(p + " " + q).strip() for p, q in zip(cells[-1], row)]
        else: cells.append(row)
    # in a table the entries of a column share their left edge, centre or right edge; scattered labels do not
    straight = []
    for c0, c1, _ in col:
        q = [l for r in zone if len(r) >= 2 for l in r if l["x"] < c1 and l["x"] + l["w"] > c0]
        straight.append(max(np.mean([abs(v - np.median(V)) < .012 for v in V]) for V in ([l["x"] for l in q], [l["x"] + l["w"] / 2 for l in q], [l["x"] + l["w"] for l in q])))
    if not grid and (len(multi) < .8 * len(zone) or len(col) < 3) or np.mean(straight) < .72 or len(col) == 2 and np.mean([len(c) for r in cells for c in r]) > 34: return None
    filled = np.mean([bool(c) for r in cells for c in r])
    return (cells, [l for r in zone for l in r]) if len(cells) >= 3 and filled > .6 else None


def ruler(g, R):
    """True if long straight rules or filled bands run through the area of the lines R."""
    if len(R) < 6: return False
    H, W = g.shape; x0, x1 = int(min(l["x"] for l in R) * W), int(max(l["x"] + l["w"] for l in R) * W); y0, y1 = int(min(l["y"] for l in R) * H), int(max(l["y"] + l["h"] for l in R) * H); z = g[y0:y1, x0:x1].astype(np.int16)
    if min(z.shape) < 40: return False
    d = np.abs(z[3:] - z[:-3]) > 8; return int((d.mean(1) > .6).sum()) >= 4   # rows where the grey level jumps along most of the width


def bullet(g, l):
    """A small isolated mark just left of the line."""
    H, W = g.shape; y0, y1 = int(l["y"] * H), int((l["y"] + l["h"]) * H); x1 = int((l["x"] - .003) * W); x0 = max(0, int((l["x"] - .05) * W))
    if x1 - x0 < 6 or y1 - y0 < 8: return False
    z = g[y0:y1, x0:x1].astype(np.int16); m = (np.abs(z - np.median(z)) > 30).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(m); h = y1 - y0
    b = [s for s in st[1:] if s[4] >= 6 and .1 * h < s[3] < .75 * h and s[2] < .9 * h]
    return len(b) == 1 and .2 * h < b[0][1] + b[0][3] / 2 < .85 * h


def checked_boxes(d):
    """boxes.json: {"52": [[0.5, 0.57, 0.5, 0.43]]}; an empty list means: no picture on this slide."""
    import json, os
    return json.load(open(d + "/boxes.json")) if os.path.exists(d + "/boxes.json") else {}


def tables(d):
    import json, os
    return json.load(open(d + "/tables.json")) if os.path.exists(d + "/tables.json") else {}


def structure(im, lines, read_table=None, boxes=None, fixed_box=None):
    """read_table = the table of this slide accepted by tables.py, if any; boxes = [[x, y, w, h], ...] picture boxes corrected by eye; fixed_box = window to ignore."""
    k = 1280 / im.shape[1]; z = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA); g = cv2.cvtColor(z, cv2.COLOR_BGR2GRAY)
    R = [dict(l, i=i) for i, l in enumerate(lines)]
    footer = [l for l in R if (l["y"] > .9 or l["y"] < .05) and re.fullmatch(r"\W*\d{1,3}\W*", l["t"])]; R = [l for l in R if l not in footer]
    for l in R:   # "I. text", "1._ text": the digit one of many fonts looks like a capital i
        l["t"] = re.sub(r"^\W?(\d{1,2}|[Il])[.)][._ ]*(?:\d\s)?(?=[A-Za-zÀ-ÿ\"“>~])", lambda m: ("1" if m[1] in "Il" else m[1]) + ". ", l["t"]) if re.match(r"^\W?(\d{1,2}|[Il])[.)][._ ]", l["t"]) else l["t"]
    # a list number read on its own ("2.") goes back in front of its line
    for n in [l for l in R if re.fullmatch(r"\W?[\dIl]{1,2}[.)]?", l["t"]) and l["w"] < .035]:
        v = [l for l in sorted(R, key=lambda l: l["x"]) if l is not n and -.005 < l["x"] - n["x"] < .075 and abs(l["y"] + l["h"] / 2 - n["y"] - n["h"] / 2) < .6 * l["h"] and len(l["t"]) > 3 and not re.match(r"\W?\d{1,2}[.)]\s", l["t"])]
        if v and len([l for l in R if abs(l["x"] - v[0]["x"]) < .02]) >= 2: v[0]["t"] = re.sub(r"[^\d]", "", n["t"].replace("I", "1").replace("l", "1")) + ". " + v[0]["t"]; v[0]["num"] = n["i"]; R.remove(n)
    R = [l for l in R if re.search(r"\w", l["t"]) and not (len(l["t"]) == 1 and l["w"] < .03 and not l["t"].isdigit())]
    U = [l for l in R if read_table and l["i"] in read_table["lines"]]; area_t = None
    if U:   # the area of a table already read is wiped before looking for pictures
        x0, y0 = min(l["x"] for l in U), min(l["y"] for l in U); area_t = dict(x=x0, y=y0, w=max(l["x"] + l["w"] for l in U) - x0, h=max(l["y"] + l["h"] for l in U) - y0); R = [l for l in R if l not in U]
    if fixed_box:   # a window left open over the slides is painted with the background before looking for pictures
        H_, W_ = z.shape[:2]; a_ = np.s_[max(0, int(fixed_box[1] * H_)):int(fixed_box[3] * H_), max(0, int(fixed_box[0] * W_)):int(min(1, fixed_box[2]) * W_)]; z = z.copy(); z[a_] = background_color(z); g = cv2.cvtColor(z, cv2.COLOR_BGR2GRAY)
    fig = figures(z, R, area_t) if boxes is None else [dict(zip("xywh", b)) for b in boxes]; upper = [l for l in R if l["y"] + l["h"] / 2 < .25 and len(l["t"]) > 2]
    tit = []
    if upper:
        g0 = max(upper, key=lambda l: l["h"] * (1 if l["y"] < .18 else .7)); tit = [g0]; grows = True
        while grows:
            grows = False
            for l in R:
                if l in tit or l["h"] < .66 * g0["h"] or l["y"] > .32 or re.match(r"\W?(\d{1,2}|[Il])[.)]\s", l["t"]): continue
                for m in tit:
                    below = 0 <= abs(l["y"] + l["h"] / 2 - m["y"] - m["h"] / 2) < 1.75 * g0["h"]; row = abs(l["y"] + l["h"] / 2 - m["y"] - m["h"] / 2) < .5 * g0["h"]
                    aligned = abs(l["x"] - m["x"]) < .03 or abs(l["x"] + l["w"] / 2 - m["x"] - m["w"] / 2) < .04
                    if (row and min(abs(l["x"] - m["x"] - m["w"]), abs(m["x"] - l["x"] - l["w"])) < .06) or (below and not row and aligned and max(l["h"], m["h"]) < 1.45 * min(l["h"], m["h"]) and not bullet(g, l)): tit.append(l); grows = True; break
        body = [l["h"] for l in R if l not in tit]
        if body and g0["h"] < 1.08 * np.median(body) and g0["y"] > .14: tit = []
    fig = [f for f in fig if not any(inside(l, f, .5) for l in tit)]; T = [l for l in R if l not in tit]
    within = [[l for l in T if inside(l, f)] for f in fig]
    # a box full of long text lines is a text panel, not a picture
    keep = [boxes is not None or sum(l["w"] * l["h"] for l in n) < .35 * f["w"] * f["h"] for f, n in zip(fig, within)]
    # labels that line up in rows and columns, with little else drawn: a table, not a picture
    for k, (f, n) in enumerate(zip(fig, within)):
        t_ = table(n) if keep[k] and len(n) >= 6 and boxes is None and not f.get("full") else None
        if t_ and len(t_[1]) >= .8 * len(n) and sum(l["w"] * l["h"] for l in n) > .08 * f["w"] * f["h"]: keep[k] = False
    fig = [dict(f, labels=[l["t"] for l in n]) for f, n, ok in zip(fig, within, keep) if ok]; used = {l["i"] for n, ok in zip(within, keep) if ok for l in n}
    body = [l for l in T if l["i"] not in used]; tab = None if U else table(body, ruler(g, body)); cells = None
    if tab: cells, u = tab; ui = {l["i"] for l in u}; body = [l for l in body if l["i"] not in ui]
    if U: tab = (read_table["cells"], U); cells = read_table["cells"]
    # pieces of one line that a change of colour split
    P_ = z.shape[1] / z.shape[0]; joined = []
    for l in sorted(body, key=lambda l: l["x"]):
        for m in joined:
            hy = min(l["y"] + l["h"], m["y"] + m["h"]) - max(l["y"], m["y"]); gap = (l["x"] - m["x"] - m["w"]) * P_
            if hy > .55 * min(l["h"], m["h"]) and max(l["h"], m["h"]) < 1.7 * min(l["h"], m["h"]) and -1.2 * l["h"] < gap < .95 * max(l["h"], m["h"]):
                y1 = max(l["y"] + l["h"], m["y"] + m["h"]); m["t"] += " " + l["t"]; m["w"] = l["x"] + l["w"] - m["x"]; m["y"] = min(m["y"], l["y"]); m["h"] = y1 - m["y"]; m["pieces"] = m.get("pieces", []) + [l["i"]] + l.get("pieces", []) + ([l["num"]] if "num" in l else []); break
        else: joined.append(l)
    body = joined
    for l in body:   # the text of a numbered line starts after its number, wherever the reader put the number
        k = re.match(r"\d{1,2}[.)]\s+", l["t"])
        if k and "num" not in l: d_ = l["w"] * (len(k[0]) + 1.2) / (len(l["t"]) + 1.2); l["x"] += d_; l["w"] -= d_
    points = []; xs = []
    for l in sorted(body, key=lambda l: (l["y"] + l["h"] / 2, l["x"])):
        mark = l.get("mark", False) or bool(re.match(r"\d{1,2}[.)]\s", l["t"])) or bool(BULLET.match(l["t"])) or bullet(g, l); t = BULLET.sub("", l["t"]) if not re.match(r"\s*\d", l["t"]) else l["t"]; u = next((p for p in reversed(points) if abs(p["x"] - l["x"]) < .03 or p["x"] - .01 < l["x"] < p["x"] + .05), None)
        if u and not mark and l["y"] - u["y1"] < .75 * l["h"] and abs(l["h"] - u["h"]) < .4 * u["h"] and (u["mark"] or u["w"] > .3):
            u["t"] = u["t"][:-1] + t if u["t"].endswith("-") and t[:1].islower() else u["t"] + " " + t; u["y1"] = l["y"] + l["h"]; u["lines"] += [l["i"]] + l.get("pieces", []); continue
        points.append(dict(t=t, x=l["x"], y=l["y"], y1=l["y"] + l["h"], h=l["h"], w=l["w"], mark=mark, lines=[l["i"]] + ([l["num"]] if "num" in l else []) + l.get("pieces", [])))
    for p in sorted((p for p in points if p["mark"]), key=lambda p: p["x"]):
        if not xs or p["x"] > xs[-1] + .018: xs.append(p["x"])
    for p in points: p["level"] = min(2, max(0, sum(p["x"] > x - .009 for x in xs) - 1)) if p["mark"] else 0
    return dict(title=" ".join(l["t"] for l in sorted(tit, key=lambda l: (round(l["y"] / .03), l["x"]))), title_lines=[l["i"] for l in tit], points=points, table=cells, table_lines=[l["i"] for l in tab[1]] if tab else [], figures=fig, page=footer[0]["t"] if footer else None)


if __name__ == "__main__":
    import json, sys
    d = sys.argv[1]; V = "--show" in sys.argv
    for s in json.load(open(d + "/slides.json"))["slide"]:
        im = cv2.imread(f"{d}/slide_{s['n']:02d}.png"); r = structure(im, s["lines"], tables(d).get(str(s["n"]))); print(f"--- {s['n']} [{r['title']}] tab={r['table'] and (len(r['table']), len(r['table'][0]))} fig={[(f['x'], f['y'], f['w'], f['h']) for f in r['figures']]}")
        if V:
            for p in r["points"]: print("   " + "  " * p["level"] + ("- " if p["mark"] else "") + p["t"])
            if r["table"]: print(*["   | " + " | ".join(c) for c in r["table"]], sep="\n")
