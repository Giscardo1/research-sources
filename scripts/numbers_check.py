"""Arithmetic checks on the results printed in a text. They need no model and no network, and they change nothing:
a flag says "look at the page", because the cause may be OCR, the paper itself or a method these checks do not know.

ratio + interval   estimate inside its confidence interval; interval and P value tell the same story
n/N (%)            the percentage is the one of n and N
t, F, chi2, r, z   the P value is the one of the statistic and its degrees of freedom"""
import math
import re

from scipy import stats

NUM = r"[-+]?\d*[.,]?\d+"
RATIO = (r"\b(?:[as]?(?:HR|OR|RR)|IRR|SHR|hazard ratios?|odds ratios?|relative risks?|risk ratios?|rate ratios?|"
         r"rapporto di rischio|rischio relativo)\b")
CI = r"(?:CI|IC|confidence intervals?|intervallo di confidenza)"
RATIO_RE = re.compile(
    RATIO + r"[^0-9.;()\[\]]{0,30}[\s:=,(\[]*(?P<e>\d+[.,]\d+)\s*[;,]?\s*[(\[]?\s*(?:9[59]\s*%\s*)?" + CI +
    r"\s*(?:of\s*)?(?:9[59]\s*%)?[\s:=,(\[]*(?P<lo>\d+(?:[.,]\d+)?)\s*(?:-|to|,\s|;|a)\s*(?P<hi>\d+(?:[.,]\d+)?)(?![\d%])"
    r"(?P<tail>[^.;\d]{0,3}[\s;,)\]]*(?:P|p)(?:[ -]?(?:value|for [a-z ]{1,20}))?\s*(?P<op>=|<|>|≤|≥)\s*(?P<p>[01]?[.,]\d+))?", re.I)
SHARE_RE = re.compile(r"(?<![\d/.,])(?P<n>\d{1,7})\s*(?:/|\s(?:of|su|out of)\s(?:the\s|i\s)?)\s*(?P<N>\d{1,7})(?![\d/.,]*\d)"
                      r"[^\d()\n/]{0,30}\(\s*(?P<pc>\d{1,3}(?:[.,]\d+)?)\s*%\s*\)")
P_RE = r"\s*[,;]?\s*[Pp]\s*(?P<op>=|<|>|≤|≥)\s*(?P<p>[01]?[.,]\d+)"
STATS = [
    ("t", re.compile(r"\bt\s*\(\s*(?P<a>\d+(?:\.\d+)?)\s*\)\s*=\s*(?P<v>[-+]?\d*\.?\d+)" + P_RE)),
    ("F", re.compile(r"\bF\s*\(\s*(?P<a>\d+(?:\.\d+)?)\s*[,;]\s*(?P<b>\d+(?:\.\d+)?)\s*\)\s*=\s*(?P<v>\d*\.?\d+)" + P_RE)),
    ("chi2", re.compile(r"(?:χ|chi|X)\s*(?:2|²|\^2)\s*\(\s*(?P<a>\d+)\s*(?:,\s*[Nn]\s*=\s*\d+)?\s*\)\s*=\s*(?P<v>\d*\.?\d+)" + P_RE)),
    ("r", re.compile(r"\br\s*\(\s*(?P<a>\d+)\s*\)\s*=\s*(?P<v>[-+]?[01]?\.\d+)" + P_RE)),
    ("z", re.compile(r"\b[Zz]\s*=\s*(?P<v>[-+]?\d*\.\d+)" + P_RE)),
]


def _clean(t):
    t = re.sub(r"\s*[(\[](?:CI|IC|[as]?HR|[as]?OR|RR|IRR)[)\]]", "", t.replace("\u00ad", ""))   # "hazard ratio [HR]", "confidence interval (CI)"
    t = re.sub(r"[*_`]|\\(?=[<>*_])", "", t.replace("&lt;", "<").replace("&gt;", ">"))
    return re.sub(r"(?<=\d)·(?=\d)", ".", t).translate({0x2013: "-", 0x2212: "-", 0x2011: "-", 0x2010: "-", 0xA0: " ", 0x2009: " ", 0x202F: " "})


def _val(s):
    """(value, half a unit of its last printed decimal)"""
    s = s.replace(",", ".")
    return float(s), .5 * 10 ** -(len(s.split(".")[1]) if "." in s else 0)


def _agrees(p, op, lo, hi, half):
    """Does the printed P agree with a P that, given the rounding of the inputs, lies between lo and hi?"""
    if op == "=":
        return lo <= p + half and hi >= p - half
    return lo <= p if op in "<≤" else hi >= p


def _p(kind, v, a, b):
    v = abs(v)
    if kind == "t":
        return 2 * stats.t.sf(v, a)
    if kind == "F":
        return stats.f.sf(v, a, b)
    if kind == "chi2":
        return stats.chi2.sf(v, a)
    if kind == "z":
        return 2 * stats.norm.sf(v)
    return 2 * stats.t.sf(v * math.sqrt(a / max(1e-12, 1 - v * v)), a) if v < 1 else 0.0


def check(text):
    """{"seen": results checked, "flags": [{kind, text, why}]}"""
    t, seen, flags = _clean(text), 0, []

    def flag(kind, m, why):
        flags.append(dict(kind=kind, text=re.sub(r"\s+", " ", m.group(0)).strip(), why=why, at=m.start()))

    for m in RATIO_RE.finditer(t):
        (e, de), (lo, dl), (hi, dh) = _val(m["e"]), _val(m["lo"]), _val(m["hi"])
        if lo <= 0 or e <= 0:
            continue
        seen += 1
        if lo > hi or e < lo - dl - de or e > hi + dh + de:
            flag("interval", m, "outside")
            continue
        if not m["p"]:
            continue
        p, dp = _val(m["p"])
        # only clear contradictions: the P of a paper often comes from another test than its interval
        excludes, includes = lo - dl > 1 or hi + dh < 1, lo + dl < 1 < hi - dh
        if excludes and (m["op"] == "=" and p - dp > .10 or m["op"] in ">≥" and p >= .05):
            flag("p", m, "excludes")
        elif includes and m["op"] in "=<≤" and p + (dp if m["op"] == "=" else 0) < (.02 if m["op"] == "=" else .011):
            flag("p", m, "includes")
    for m in SHARE_RE.finditer(t):
        n, N = int(m["n"]), int(m["N"])
        pc, d = _val(m["pc"])
        if not N or n > N or N < 3:
            continue
        seen += 1
        if abs(100 * n / N - pc) > 2 * d + 1e-9:
            flag("percentage", m, f"{100 * n / N:.1f}%")
    for kind, rx in STATS:
        for m in rx.finditer(t):
            g = m.groupdict()
            v, dv = _val(m["v"])
            a, b = float(g.get("a") or 0), float(g.get("b") or 0)
            if kind in ("t", "F", "chi2", "r") and a <= 0:
                continue
            seen += 1
            p, dp = _val(m["p"])
            lo, hi = _p(kind, abs(v) + dv, a, b), _p(kind, max(0, abs(v) - dv), a, b)
            one_sided = kind in ("t", "z", "r") and _agrees(p, m["op"], lo / 2, hi / 2, dp)
            if not _agrees(p, m["op"], lo, hi, dp) and not one_sided:
                flag("statistic", m, f"p ≈ {_p(kind, v, a, b):.2g}")
    flags.sort(key=lambda x: x["at"])
    return dict(seen=seen, flags=flags)
