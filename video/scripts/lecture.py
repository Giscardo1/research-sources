"""Join slides and speech into one Markdown. Usage: lecture.py OUTDIR [--title T]
Reads slides.json, transcript.json, slide_NN.png (and descriptions.json {"3": "text"} if present).
Writes lecture.json (structure used by the PPTX and Excel steps) and lecture.md."""
import json, os, re, sys
import cv2
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rapidfuzz import fuzz
from wordfreq import zipf_frequency
from language import localize, unit
from structure import background_color, checked_boxes, structure, tables

UNITS = r"(ms|msec|millisecond[io]?s?|mm|cm|mv|mg|mcg|µg|g|kg|ml|dl|l|mmhg|bpm|battiti|beats|%|per cento|percent|anni|years?|giorni|days?|ore|hours?|minuti|minutes?|mmol|mol|iu|ui|hz|w|watt|mets?)"
CANON = {"msec": "ms", "millisecondo": "ms", "millisecondi": "ms", "millisecond": "ms", "milliseconds": "ms", "per cento": "%", "percent": "%", "battiti": "bpm", "beats": "bpm", "anni": "years", "year": "years", "giorni": "days", "day": "days", "ore": "hours", "hour": "hours", "minuti": "minutes", "minute": "minutes", "met": "mets"}
clock = lambda t: (f"{int(t) // 3600}:" if t >= 3600 else "") + f"{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"


def measures(t, voice=False):
    """{(value, unit)} of the numbers written with a unit; ranges give both ends. In speech a bare number takes
    the unit of a similar measure in the same sentence ("470 milliseconds in men and 490 in women")."""
    if voice:
        out = set()
        for f in re.split(r"(?<=[.?!])\s+(?=[A-ZÀ-Ù])", t):
            m = measures(f); out |= m
            for x in re.finditer(r"(?<![\d.,/-])(\d+(?:[.,]\d+)?)(?![\d.,]*\d)(?!\s*" + UNITS + r"(?![a-zà-ù]))", f.lower()):
                n = float(x[1].replace(",", ".")); u = {b for a, b in m if a and .7 < n / a < 1.43}
                if len(u) == 1 and not (1900 <= n <= 2100): out.add((n, u.pop()))
        return out
    out = set(); t = t.lower().replace("–", "-")
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)(?:\s*(?:-|a|to|e|and|/)\s*(\d+(?:[.,]\d+)?))?\s*" + UNITS + r"(?![a-zà-ù])", t):
        u = CANON.get(m[3], m[3])
        for n in (m[1], m[2]):
            if n: out.add((float(n.replace(",", ".")), u))
    return out


def correct(seg, slide, language):
    """Names the engine misheard ("olter") take the spelling on the slides; every change is recorded."""
    vocab = {}
    for s in slide:
        for l in s["lines"]:
            if l["s"] < .9: continue
            for w in re.findall(r"[^\W\d_]{5,}", l["t"]): vocab.setdefault(w.lower(), w)
    note = []
    for g in seg:
        def repl(m):
            """Only a word that exists in no dictionary is replaced, and only by a capitalised name written on a slide."""
            w = m[0]; k = w.lower(); after = m.string[m.end():m.end() + 1]
            if k in vocab or after in ("'", "\u2019") or max(zipf_frequency(x, y) for x in (k, k.rstrip("s")) for y in (language, "en")) >= 1.5: return w
            c = max((v for v in vocab if vocab[v][:1].isupper()), key=lambda v: fuzz.ratio(k, v), default=None)
            if not c or fuzz.ratio(k, c) < 76 or abs(len(c) - len(k)) > 2 or os.path.commonprefix([k, c]) in (k, c) or len(os.path.commonprefix([k, c])) >= min(len(k), len(c)) - 2: return w
            note.append(dict(t=g["t0"], heard=w, corrected=vocab[c])); return vocab[c]
        g["text"] = re.sub(r"[^\W\d_]{5,}", repl, g["text"])
    return note


def paragraphs(seg):
    """Sentences grouped in paragraphs of about 90 words, broken at pauses when possible."""
    out, cur, n = [], [], 0
    for i, g in enumerate(seg):
        cur.append(g); n += len(g["text"].split()); pause = i + 1 < len(seg) and seg[i + 1]["t0"] - g["t1"] > 1.2
        if g["text"][-1:] in ".?!" and (n > 90 or n > 45 and pause): out.append(cur); cur, n = [], 0
    return out + ([cur] if cur else [])


def fixed_lines(slide):
    """{slide: indices} of what stays in the same place on many different slides: channel logos, course footers, a warning window
    left open on the speaker's screen. Position decides, because the reader spells small print differently every time."""
    if len(slide) < 6: return {}, []
    threshold = max(5, .3 * len(slide)); G = []
    for s in slide:
        for i, l in enumerate(s["lines"]):
            if l["y"] < .02 and l["h"] > .06 or re.fullmatch(r"\W*\d{1,3}\W*", l["t"]): continue
            for g in G:
                m = g[0][2]
                if abs(m["x"] - l["x"]) < .018 and abs(m["y"] - l["y"]) < .012 and abs(m["w"] - l["w"]) < .04 and fuzz.ratio(m["t"].lower(), l["t"].lower()) > 60: g.append((s["n"], i, l)); break
            else: G.append([(s["n"], i, l)])
    F = [g for g in G if len({n for n, _, _ in g}) >= threshold]; out = {}
    if not F: return {}, []
    # the area of a compact group of fixed lines (a window) is fixed too: later lines read in it are not content
    for g in F:
        for n, i, _ in g: out.setdefault(n, set()).add(i)
    # words worth showing once: the most confident reading of each
    return out, [max((l for _, _, l in g), key=lambda l: l["s"])["t"] for g in F]


def window(d, slide, fixed_idx):
    """(box, {slides}) of a window left open over the slides: around the fixed lines, the pixels that are equal on those slides
    and differ from each slide's own background. None when the fixed lines are only a logo or a footer on the background."""
    N = [s["n"] for s in slide if s["n"] in fixed_idx]
    if len(N) < 5: return None, set()
    P = {s["n"]: cv2.resize(cv2.imread(f"{d}/slide_{s['n']:02d}.png"), (320, 180), interpolation=cv2.INTER_AREA).astype(np.int16) for s in slide}
    ref = np.median([P[n] for n in N], axis=0); equal = np.mean([np.abs(P[n] - ref).max(2) < 24 for n in N], axis=0) > .7
    different = np.mean([np.abs(ref - background_color(P[n].astype(np.uint8))).max(2) > 30 for n in N], axis=0) > .5
    m = cv2.morphologyEx((equal & different).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)); _, lb, st, _ = cv2.connectedComponentsWithStats(m)
    L = [next(s for s in slide if s["n"] == n)["lines"][i] for n in N for i in fixed_idx[n]]; votes = [lb[min(179, int((l["y"] + l["h"] / 2) * 180)), min(319, int((l["x"] + l["w"] / 2) * 320))] for l in L]; votes = [v for v in votes if v]
    if not votes: return None, set()
    x, y, w, h, area = st[max(set(votes), key=votes.count)]
    if w * h < 250 or w * h > .3 * 320 * 180 or area < .6 * w * h: return None, set()
    z = np.s_[y:y + h, x:x + w]; where = {n for n in P if float(np.abs(P[n][z] - ref[z]).max(2).mean()) < 26}
    return (float(x / 320 - .006), float(y / 180 - .01), float((x + w) / 320 + .006), float((y + h) / 180 + .01)), where


def main(d, title=None):
    D = json.load(open(d + "/slides.json")); T = json.load(open(d + "/transcript.json")); lang = T["language"] or "en"
    desc = json.load(open(d + "/descriptions.json")) if os.path.exists(d + "/descriptions.json") else {}
    fixed_idx, fixed_text = fixed_lines(D["slide"]); win, having = window(d, D["slide"], fixed_idx); json.dump(dict(window=win, slide=sorted(having), text=fixed_text), open(d + "/fixed.json", "w"), ensure_ascii=False)
    for s in D["slide"]:
        away = set(fixed_idx.get(s["n"], ()))
        if win and s["n"] in having: away |= {i for i, l in enumerate(s["lines"]) if win[0] < l["x"] + l["w"] / 2 < win[2] and win[1] < l["y"] + l["h"] / 2 < win[3]}
        if away:   # indices change: the build steps and the table must follow
            remap = {i: k for k, i in enumerate(i for i in range(len(s["lines"])) if i not in away)}; s["lines"] = [l for i, l in enumerate(s["lines"]) if i not in away]; s["remap"] = remap
            for p in s["steps"]: p["lines"] = [remap[i] for i in p["lines"] if i in remap]
    seg = T["segments"]; fixes = correct(seg, D["slide"], lang)
    # who is on screen: a slide stays "current" until the next one, room shots included
    begins = sorted([(s["t0"], s["n"]) for s in D["slide"]] + [(r[0], s["n"]) for s in D["slide"] for r in s["returns"]])
    by_slide, before = {s["n"]: [] for s in D["slide"]}, []
    # cut the sentences at word level when a slide changes in the middle
    for g in seg:
        pieces = {}
        for a, b, w, p in g["words"] or [[g["t0"], g["t1"], g["text"], 1]]:
            k = next((i for i in range(len(begins) - 1, -1, -1) if begins[i][0] <= (a + b) / 2 + .3), -1); pieces.setdefault(k, []).append((a, b, w))
        k = max(pieces, key=lambda k: len(pieces[k])); (by_slide[begins[k][1]] if k >= 0 else before).append(dict(g, visit=k))
    dis, out, tab, rq = [], [], tables(d), checked_boxes(d)
    for s in D["slide"]:
        t_ = tab.get(str(s["n"]))
        if t_ and "remap" in s: t_["lines"] = [s["remap"][i] for i in t_["lines"] if i in s["remap"]]
        im = cv2.imread(f"{d}/slide_{s['n']:02d}.png"); st = structure(im, s["lines"], t_, rq.get(str(s["n"])), win if s["n"] in having else None); voice = " ".join(g["text"] for g in by_slide[s["n"]])
        written = " ".join(l["t"] for l in s["lines"]); ms, mv = measures(written), measures(voice, True)
        for n, u in sorted(mv - ms):
            nearby = sorted(x for x, y in ms if y == u and x)
            similar = [x for x in nearby if .5 < n / x < 2 and n] if n else []
            if similar and n >= 1:
                g = next((g for g in by_slide[s["n"]] if (n, u) in measures(g["text"], True)), None); dis.append(dict(slide=s["n"], t=g["t0"] if g else s["t0"], voice=f"{n:g} {unit(u)}", written=", ".join(f"{x:g} {unit(u)}" for x in nearby), sentence=g["text"] if g else ""))
        out.append(dict(n=s["n"], t0=s["t0"], t1=s["t1"], returns=s["returns"], steps=s["steps"], lines=s["lines"], structure=st, voice=by_slide[s["n"]], description=desc.get(str(s["n"])), unwarped=s["unwarped"]))
    title = title or (out[0]["structure"]["title"] if out else "") or os.path.splitext(os.path.basename(D["video"]))[0]
    json.dump(dict(video=D["video"], duration=D["duration"], language=lang, title=title, slide=out, before=before, disagreements=dis, corrections=fixes), open(d + "/lecture.json", "w"), ensure_ascii=False, indent=1, default=float)
    M = [f"# {title}", "", f"Video: `{os.path.basename(D['video'])}`, length {clock(D['duration'])}, language {lang}, {len(out)} slides.", "", "## To check", ""]
    if dis: M += ["Voice and slide disagree here:", "", "| Minute | Slide | Voice | Written on the slide | Sentence |", "|---|---|---|---|---|"] + [f"| {clock(x['t'])} | {x['slide']} | **{x['voice']}** | {x['written']} | {x['sentence'].replace('|', '/')} |" for x in dis]
    else: M += ["No disagreement found between the numbers with a unit said and written."]
    if fixes: M += ["", "Names heard in the voice and corrected with the spelling of the slides:", ""] + [f"- {clock(x['t'])}: «{x['heard']}» → «{x['corrected']}»" for x in fixes]
    unsure = [(s["n"], l["t"]) for s in out for l in s["lines"] if l["s"] < .8 and len(l["t"]) > 3]
    inside = lambda s, l: any(l["t"] in f["labels"] for f in s["structure"]["figures"])
    small = sum(l["s"] < .8 and inside(s, l) for s in out for l in s["lines"]); unsure = [(s["n"], l["t"]) for s in out for l in s["lines"] if l["s"] < .8 and len(l["t"]) > 3 and not inside(s, l)]
    if small: M += ["", f"{small} tiny labels inside the figures were read with little confidence: look at the picture."]
    if unsure: M += ["", "Words read with little confidence:", ""] + [f"- slide {n}: «{t}»" for n, t in unsure[:40]]
    for n, t in tab.items():
        if t["doubts"]: M += ["", f"Table of slide {n}, the two readers do not see the same numbers in: " + "; ".join(f"«{c}»" for c in t["doubts"]) + "."]
        if t["outside"]: M += ["", f"Slide {n}, cells seen by one reader only: " + "; ".join(f"«{c}»" for c in t["outside"]) + "."]
    if fixed_text: M += ["", "Fixed text, the same on many slides, left out (logos, footers, windows left open): " + "; ".join(f"«{x}»" for x in fixed_text[:12]) + "."]
    missing = [s["n"] for s in out if s["structure"]["figures"] and not s["description"]]
    if missing: M += ["", "Figures not yet described in words: slides " + ", ".join(map(str, missing)) + "."]
    M.append("")
    if before: M += ["## Before the first slide", ""] + [" ".join(g["text"] for g in p) + "\n" for p in paragraphs(before)]
    for s in out:
        st = s["structure"]; M += [f"## Slide {s['n']}: {st['title'] or 'no title'}", "", f"Minutes {clock(s['t0'])}–{clock(s['t1'])}" + ("; again at " + ", ".join(clock(r[0]) for r in s["returns"]) if s["returns"] else "") + ".", "", f"![Slide {s['n']}](slide_{s['n']:02d}.png)", "", "### Text of the slide", ""]
        for p in st["points"]: M.append(("  " * p["level"] + ("" if re.match(r"\d{1,2}[.)]\s", p["t"]) else "- ") + p["t"]) if p["mark"] else "\n" + p["t"] + "\n")
        if st["table"]:
            c = [[x.replace("|", "\\|") for x in r] for r in st["table"]]; M += ["", "| " + " | ".join(c[0]) + " |", "|" + "---|" * len(c[0])] + ["| " + " | ".join(r) + " |" for r in c[1:]]
        for i, f in enumerate(st["figures"], 1):
            if f["labels"]: M += ["", f"Words inside figure {i}: " + "; ".join(f["labels"]) + "."]
        if not (st["points"] or st["table"] or st["figures"]): M.append("(title only)")
        if s["description"]: M += ["", "### What it shows", "", s["description"]]
        M += ["", "### Spoken explanation", ""]; M += [f"[{clock(p[0]['t0'])}] " + " ".join(g["text"] for g in p) + "\n" for p in paragraphs(s["voice"])] or ["(none)\n"]
    open(d + "/lecture.md", "w").write(localize(re.sub(r"\n{3,}", "\n\n", "\n".join(M))) + "\n")
    print(len(out), "slides |", len(dis), "disagreements |", len(fixes), "corrections |", sum(len(s["structure"]["figures"]) for s in out), "figures")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[sys.argv.index("--title") + 1] if "--title" in sys.argv else None)
