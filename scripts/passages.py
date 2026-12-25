"""Where a sentence comes from: page of a document, minute of a recording. Search and quotation check.
A passage is {sid, text, page | t | slide, head}."""
import math
import os
import re
import sqlite3
from collections import Counter

from common import clock
from rapidfuzz import fuzz

MARK = re.compile(r"<!-- p\. (\d+) -->(?:\n+| )?")
COMMENT = re.compile(r"<!--.*?-->", re.S)
WORD = re.compile(r"[^\W_]+(?:[.,]\d+)*")


def words(t):
    return [w for w in (x.lower() for x in WORD.findall(COMMENT.sub(" ", t))) if len(w) > 2 or w.isdigit()]


def blocks(md):
    """[(start, end)] of the pieces separated by blank lines; fenced code stays whole."""
    out, pos, fence, start = [], 0, False, None
    for line in md.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fence = not fence
        if line.strip() or fence:
            start = pos if start is None else start
        elif start is not None:
            out.append((start, pos))
            start = None
        pos += len(line)
    if start is not None:
        out.append((start, pos))
    return out


class Pager:
    """Page of a block: the page whose words cover it best, rare words counting more."""

    def __init__(self, pages):
        self.sets = {int(p): set(words(t)) for p, t in (pages or {}).items() if t and t.strip()}
        n = Counter(w for s in self.sets.values() for w in s)
        self.weight = {w: math.log(1 + len(self.sets) / c) for w, c in n.items()}
        self.top = math.log(1 + max(1, len(self.sets)))

    def page(self, text, near=None):
        w = set(words(text))
        if not self.sets or len(w) < 3:
            return None
        total = sum(self.weight.get(x, self.top) for x in w)
        best = max(self.sets, key=lambda p: (sum(self.weight[x] for x in w & self.sets[p]) / total
                                             + (.04 if near is not None and p in (near, near + 1) else 0), -p))
        return best if sum(self.weight[x] for x in w & self.sets[best]) / total >= .6 else None


    def turn(self, text, near=None):
        """(page, next page or None, where the next one starts): a paragraph often goes on in the following page. The cut is
        the point that leaves most words on their own page; it counts only if both sides have words the other page lacks."""
        p, d = self.page(text, near), set(words(text))
        if p is None and len(d) >= 6:   # split about in half: no page alone covers enough, two in a row do
            total = sum(self.weight.get(x, self.top) for x in d)
            both = {a: sum(self.weight[x] for x in d & (s | self.sets[a + 1])) / total for a, s in self.sets.items() if a + 1 in self.sets}
            p = max(both, key=both.get) if both and max(both.values()) >= .75 else None
        if p is None or text.lstrip().startswith("|"):
            return p, None, None
        W = [(m.start(), m[0].lower()) for m in WORD.finditer(COMMENT.sub(lambda m: " " * len(m[0]), text)) if len(m[0]) > 2 or m[0].isdigit()]
        w = [self.weight.get(x, 0) for _, x in W]
        best = (sum(v for v, (_, x) in zip(w, W) if x in self.sets[p]) + 1e-6, p, None, None)
        for a, b in ((p - 1, p), (p, p + 1)):
            if a not in self.sets or b not in self.sets:
                continue
            left, right = [v if x in self.sets[a] else 0 for v, (_, x) in zip(w, W)], [v if x in self.sets[b] else 0 for v, (_, x) in zip(w, W)]
            l, r = 0, sum(right)
            for k in range(1, len(W)):
                l += left[k - 1]
                r -= right[k - 1]
                if l + r > best[0] + 1e-6 and sum(x not in self.sets[b] and x in self.sets[a] for _, x in W[:k]) >= 2 and sum(x not in self.sets[a] and x in self.sets[b] for _, x in W[k:]) >= 2:
                    best = (l + r, a, b, W[k][0])
        return best[1:]


def sheet_end(md):
    """Where the text starts: after the control sheets of the maximum level, which quote passages of every page."""
    end = 0
    while (m := re.compile(r"\s*(?:<!--.*?-->\s*)?## Control sheet\n.*?\n---\n", re.S).match(md, end)):
        end = m.end()
    return end


def mark_pages(md, pages):
    """<!-- p. N --> before the first block of each page, in the order of the text."""
    md, pager = MARK.sub("", md), Pager(pages)
    if not pager.sets:
        return md
    out, last, cur, near, start = [], 0, 0, None, sheet_end(md)
    for a, b in blocks(md):
        if a < start:
            continue
        p, q, cut = pager.turn(md[a:b], near)
        near = q or p or near
        if p is not None and p > cur:
            out.append(md[last:a] + f"<!-- p. {p} -->\n\n")
            last, cur = a, p
        if q and q == cur + 1 and not md[a:b].lstrip().startswith(("#", "!", "```", "<")):
            out.append(md[last:a + cut] + f"<!-- p. {q} --> ")
            last, cur = a + cut, q
    return "".join(out) + md[last:]


def _pieces(t, size=1100):
    """A long block in parts: a table by rows, a paragraph by sentences."""
    if len(t) <= size:
        return [t]
    units = t.split("\n") if t.lstrip().startswith("|") else re.split(r"(?<=[.?!;])\s+", t)
    out, cur = [], ""
    for u in units:
        if cur and len(cur) + len(u) > size:
            out.append(cur)
            cur = ""
        cur += ("\n" if t.lstrip().startswith("|") else " ") * bool(cur) + u
    return out + [cur]


def document_passages(md, pages=None, sid=""):
    out, pager, head, near, start = [], Pager(pages), "", None, sheet_end(md)
    for a, b in blocks(md):
        t = COMMENT.sub("", md[a:b]).strip()
        if a < start or not re.search(r"\w", t) or re.fullmatch(r"!\[[^\]]*\]\([^)]*\)", t):
            continue
        h = re.match(r"#{1,6}\s+(.+)", t)
        if h and "\n" not in t:
            head = re.sub(r"[*_`]", "", h[1]).strip()
        for x in _pieces(t):
            p, q, cut = pager.turn(x, near)
            near = q or p or near
            u = out[-1] if out else None   # lines of a slide or of a poster: a few together say more than each alone
            if (u and len(u["text"]) < 160 and len(x) < 600 and u["head"] == head and p in (None, u["page"]) and not h
                    and not q and not u.get("page2") and not re.match(r"#|\|", u["text"]) and not x.startswith("|")):
                u["text"] += "\n" + x
                continue
            out.append(dict(sid=sid, text=x, page=p, head=head, **(dict(page2=q, cut=cut) if q else {})))
    return out


def place_of(p, part):
    """Page of one part of a passage (a number, a quotation) when the passage goes over two pages."""
    if not p.get("page2"):
        return p.get("page")
    flat = lambda t: re.sub(r"\W+", "", t).lower()
    i = flat(p["text"]).find(flat(part))
    if i < 0:
        return p["page"]
    return p["page"] if i + len(flat(part)) / 2 <= len(flat(p["text"][:p["cut"]])) else p["page2"]


def where(p):
    """How to cite the place: "p. 5", "slide 3, 04:10", "04:10"."""
    if p.get("page"):
        return f"pp. {p['page']}-{p['page2']}" if p.get("page2") else f"p. {p['page']}"
    bits = [f"slide {p['slide']}"] if p.get("slide") else []
    bits += [clock(p["t"])] if p.get("t") is not None else []
    return ", ".join(bits) or (f"§ {p['head'][:60]}" if p.get("head") else "")


# ---------------------------------------------------------------- search
def build_index(path, passages):
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.execute("CREATE VIRTUAL TABLE p USING fts5(sid UNINDEXED, place UNINDEXED, head, text, tokenize='unicode61 remove_diacritics 2')")
    db.executemany("INSERT INTO p VALUES (?,?,?,?)", [(x["sid"], where(x), x.get("head") or "", re.sub(r"[*_`]", "", x["text"])) for x in passages if not re.match(r"#{1,6}\s[^\n]*$", x["text"])])   # a heading alone answers nothing: it is searched with the text below it
    db.commit()
    db.close()


def find(path, query, n=10):
    """[(sid, place, text, all words present?)], the passages with every word first."""
    w = re.findall(r"[^\W_]+(?:[.,]\d+)?", query)
    if not w:
        return []
    db, out = sqlite3.connect(path), []
    q = [f'"{x}"' + ("*" if len(x) > 4 and x.isalpha() else "") for x in w]
    for op in (" ", " OR ") if len(q) > 1 else (" ",):
        for r in db.execute("SELECT sid, place, text FROM p WHERE p MATCH ? ORDER BY bm25(p, 0, 0, .6, 1) LIMIT ?", (op.join(q), n)):
            if not any(r == o[:3] for o in out):
                out.append((*r, op == " "))
    db.close()
    return out[:n]


# ---------------------------------------------------------------- quotations
def _flat(t):
    t = COMMENT.sub(" ", t).translate({0x2019: "'", 0x2018: "'", 0x201C: '"', 0x201D: '"', 0xAB: '"', 0xBB: '"', 0x2013: "-", 0x2014: "-", 0x2212: "-", 0xAD: "", 0xA0: " "})
    return re.sub(r"\s+", " ", re.sub(r"[*_`]|\[\d+(?:[,-]\d+)*\]", "", t)).strip().lower()


def quotes_in(draft, least=4):
    """The quotations of a draft: at least four words between quotation marks."""
    q = re.findall(r"«([^»]{8,1500})»|“([^”]{8,1500})”|\"([^\"\n]{8,1500})\"", draft)
    return [x for x in (next(filter(None, t)).strip() for t in q) if len(x.split()) >= least]


def _exactly(p, words_found, **kw):
    """The passage with the one page where these words are."""
    return dict({k: v for k, v in p.items() if k not in ("page2", "cut")}, page=place_of(p, words_found), **kw) if p.get("page") else dict(p, **kw)


def check_quote(quote, passages):
    """exact: the same words are in a source; close: nearly, with what differs; absent. "[...]" cuts are checked piece by piece."""
    parts = [x for x in re.split(r"\s*[\[(]?(?:\.{3}|…)[\])]?\s*", quote) if len(x.split()) > 1] or [quote]
    if len(parts) > 1:
        r = [check_quote(x, passages) for x in parts]
        worst = min(r, key=lambda x: ("absent", "close", "exact").index(x["outcome"]))
        return dict(worst, quote=quote)
    q, by = _flat(quote).strip(" .,;:\"'"), {}
    for p in passages:
        by.setdefault(p["sid"], []).append(p)
    best = dict(outcome="absent", quote=quote, score=0)
    for sid, ps in by.items():
        text, starts = "", []
        for p in ps:   # joined, so that a sentence broken between two pages is still found
            starts.append(len(text))
            text += _flat(p["text"]) + " "
        at = lambda i: ps[max(k for k, s in enumerate(starts) if s <= i)]
        i = text.find(q)
        if i >= 0:
            return _exactly(at(i), text[i:i + len(q)], outcome="exact", quote=quote, score=100, note="")
        if len(q) > 12 and (a := fuzz.partial_ratio_alignment(q, text, score_cutoff=max(85, best["score"]))) and a.score > best["score"]:
            near = text[a.dest_start:a.dest_end]
            mine, theirs = Counter(WORD.findall(q)), Counter(WORD.findall(near))
            d1, d2 = list((mine - theirs)), list((theirs - mine))
            best = _exactly(at(a.dest_start), near, outcome="close", quote=quote, score=a.score, source_words=near,
                        note=" ".join(d1[:8]) + " → " + " ".join(d2[:8]))
    return best
