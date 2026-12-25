"""Tables of the slides, read by a local vision model and accepted only if the first reader saw the same words.
Usage: tables.py OUTDIR  -> OUTDIR/tables.json {n: {cells, lines, doubts, outside}}. Skipped if LightOnOCR-2 (installed with the
documents engine) is missing: structure.py then finds simple tables by itself."""
import glob, json, os, re, subprocess, sys
from rapidfuzz import fuzz
C = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "documents"); PY, VLM = C + "/.venv-vlm/bin/python", C + "/scripts/vlm_pages.py"
tok = lambda t: re.findall(r"[^\W_]+(?:[.,][0-9]+)*", re.sub(r"[*_`\\]", "", t).lower())


def candidate(s):
    """At least 9 short lines that share rows and columns: worth 15 seconds of the vision model."""
    R = [l for l in s["lines"] if len(l["t"].split()) <= 6 and l["h"] > .012 and l["s"] > .6]
    peers = sum(any(m is not l and abs(m["y"] - l["y"]) < .5 * l["h"] and abs(m["x"] - l["x"]) > .08 for m in R) for l in R); column = sum(any(m is not l and min(abs(m["x"] - l["x"]), abs(m["x"] + m["w"] / 2 - l["x"] - l["w"] / 2)) < .01 for m in R) for l in R)
    return len(R) >= 9 and peers >= 6 and column >= 6


def tables_md(t):
    out, cur = [], []
    for r in t.splitlines() + [""]:
        if r.strip().startswith("|"): cur.append([re.sub(r"\*\*|__", "", c).replace("\\", "").strip() for c in re.split(r"(?<!\\)\|", r.strip())[1:-1]])
        elif cur: out.append([c for c in cur if not all(re.fullmatch(r":?-+:?", x) for x in c)]); cur = []
    return [t for t in out if len(t) >= 3 and len(t[0]) >= 2]


def accept(cells, lines):
    """(lines used, doubtful cells) or None when the two readers disagree."""
    P = {w for l in lines for w in tok(l["t"])}; everything = [w for r in cells for c in r for w in tok(c)]
    if len(everything) < 6: return None
    saw = lambda w: w in P or len(w) > 4 and any(fuzz.ratio(w, p) > 82 for p in P)
    if sum(map(saw, everything)) / len(everything) < .85: return None
    doubts = [c for r in cells for c in r for w in tok(c) if any(ch.isdigit() for ch in w) and w not in P]
    # a line belongs to the table only if its words stand together in one cell: nothing else is taken away from the slide
    T = [tok(c) for r in cells for c in r if c]; near = lambda w, c: w in c or len(w) > 4 and any(fuzz.ratio(w, p) > 82 for p in c)
    list_mark = lambda t: re.fullmatch(r"\W?(?:\d{1,2}|[Il])[.)]", t.strip())   # "3." is a list number, never a cell
    used = [i for i, l in enumerate(lines) if tok(l["t"]) and not list_mark(l["t"]) and any(sum(near(w, c) for w in tok(l["t"])) >= .8 * len(tok(l["t"])) and len(tok(l["t"])) <= len(c) + 1 for c in T)]
    if len(used) < 4: return None
    # a lone line far from the others (the same word used elsewhere) is not part of it
    xs, ys = sorted(lines[i]["x"] for i in used), sorted(lines[i]["y"] for i in used)
    def alone(i): l = lines[i]; return not any(k != i and abs(lines[k]["y"] - l["y"]) < .11 and lines[k]["x"] < l["x"] + l["w"] + .16 and l["x"] < lines[k]["x"] + lines[k]["w"] + .16 for k in used)
    used = [i for i in used if not alone(i)]; words = {w for i in used for w in tok(lines[i]["t"])}
    if len(used) < 4: return None
    # columns: a stray line standing apart, on the side of the table, is text of the slide that happens to share its words
    groups = []
    for i in sorted(used, key=lambda i: lines[i]["x"]):
        l = lines[i]
        if groups and l["x"] < groups[-1][0] + .06: groups[-1][0] = max(groups[-1][0], l["x"] + l["w"]); groups[-1][1].append(i)
        else: groups.append([l["x"] + l["w"], [i]])
    used = [i for g in groups if len(g[1]) >= 3 for i in g[1]]
    if len(used) < 4: return None
    # inside the hull of the table, a line made of words of the table (or a lone number the two readers read differently) is a cell too
    hull = (min(lines[i]["x"] for i in used) - .01, min(lines[i]["y"] for i in used) - .01, max(lines[i]["x"] + lines[i]["w"] for i in used) + .01, max(lines[i]["y"] + lines[i]["h"] for i in used) + .01); all_words = {w for c in T for w in c}
    for i, l in enumerate(lines):
        k = tok(l["t"]); cx, cy = l["x"] + l["w"] / 2, l["y"] + l["h"] / 2
        if i not in used and k and not list_mark(l["t"]) and hull[0] < cx < hull[2] and hull[1] < cy < hull[3] and (sum(near(w, all_words) for w in k) >= .6 * len(k) or len(k) <= 2 and any(ch.isdigit() for ch in l["t"])): used.append(i)
    used.sort()
    return used, doubts, sorted({c for r in cells for c in r for w in tok(c) if len(w) > 4 and not near(w, words)})   # cells seen by the second reader only


def main(d):
    D = json.load(open(d + "/slides.json"))["slide"]; S = {f"{d}/slide_{s['n']:02d}.png": s for s in D if candidate(s)}; out = {}
    if S and os.path.exists(PY) and os.path.exists(VLM):
        j = d + "/_tables_read.json"; old = {os.path.basename(k): v for k, v in json.load(open(j)).items()} if os.path.exists(j) else {}; fresh = [f for f in S if os.path.basename(f) not in old]
        if fresh:
            r = subprocess.run([PY, VLM, j + ".tmp", *fresh], capture_output=True, text=True)
            if os.path.exists(j + ".tmp"): old.update({os.path.basename(k): v for k, v in json.load(open(j + ".tmp")).items()}); os.remove(j + ".tmp"); json.dump(old, open(j, "w"), ensure_ascii=False)
            else: print("table reader failed:", r.stderr[-200:])
        for f, s in S.items():
            cand = [(t, a) for p in old.get(os.path.basename(f), {}).values() for t in tables_md(p) for a in [accept(t, s["lines"])] if a]
            if cand:
                t, (u, doubts, outside) = max(cand, key=lambda x: len(x[1][0])); k = max(len(r) for r in t); out[s["n"]] = dict(cells=[r + [""] * (k - len(r)) for r in t], lines=u, doubts=sorted(set(doubts)), outside=outside)
    json.dump(out, open(d + "/tables.json", "w"), ensure_ascii=False, indent=1); print(len(S), "slides looked at,", len(out), "tables accepted:", {n: (len(t["cells"]), len(t["cells"][0])) for n, t in out.items()}, "| cells with doubtful numbers:", sum(len(t["doubts"]) for t in out.values()))


if __name__ == "__main__": main(sys.argv[1])
