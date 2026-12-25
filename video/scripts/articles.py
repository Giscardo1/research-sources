"""Articles cited in a lecture, checked online, as an Excel file. Usage: articles.py OUTDIR [--offline]
Finds citations on the slides (journal style, "Name et al. 2019", "Name, Journal, 2017", DOI, PMID, arXiv) and by voice
("the paper by X in 2017"). Each is searched on PubMed, Crossref and arXiv. Only the words of the citation leave the computer.
verified = author, year and one more element (journal, title, volume/pages) agree with the record; probable = author and year
only, or a small mismatch; not found = nothing acceptable. Record data come from the archive, never completed by guess."""
import json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from rapidfuzz import fuzz
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from language import cell, note
clock = lambda t: (f"{int(t) // 3600}:" if t >= 3600 else "") + f"{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
plain = lambda t: unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
SURNAME = r"(?:(?:van|von|de|di|del|della|la|el|al) )?[A-ZÀ-Ý][a-zà-ÿ]+(?:[A-Z][a-zà-ÿ]+)?(?:[-'’][A-ZÀ-Ý][a-zà-ÿ]+)?"
JOURNALS = r"JAMA(?: [A-Z]\w+)?|Nature(?: [A-Z]\w+)?|Science|Circulation(?: [A-Z]\w+)?|(?:The )?Lancet(?: [A-Z]\w+)?|NEJM|BMJ|Cell|arXiv|bioRxiv|medRxiv|JACC(?: [A-Z]\w+)?|PNAS|Radiology|Heart|Chest|Blood|Stroke|Gut|Europace|JASE|EHJ|BJSM|MICCAI|CVPR|NeurIPS|NIPS|ICML|ICLR"
ABBREVS = {"nejm": "n engl j med", "bjsm": "br j sports med", "ehj": "eur heart j", "jase": "j am soc echocardiogr", "jacc": "j am coll cardiol", "pnas": "proc natl acad sci u s a"}
letters = lambda t: re.sub(r"[^a-z]", "", plain(t))
YEAR = r"(?:19[5-9]\d|20[0-4]\d)"
SKIP_WORDS = {"the", "in", "figure", "fig", "source", "from", "see", "slide", "image", "adapted", "courtesy", "lecture", "spring", "fall", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "guidelines", "since", "and", "until", "lezione", "corso", "figura", "fonte"}
INSTITUTION = {"societa", "society", "universita", "university", "college", "ospedale", "hospital", "ministero", "association", "associazione", "federazione", "istituto", "institute"}
WORK = re.compile(r"lavoro|studio|articolo|pubblicat|colleghi|criteri|trial|paper|study|studies|article|published|colleagues|et al|work by|group", re.I)
PAUSE = {"api.crossref.org": 1.05, "export.arxiv.org": 3.05, "doi.org": .5}   # seconds between two requests to one site, as each asks of who does not sign in; the others .4
_last = {}
CACHE = None   # an object with get(url) and put(url, bytes): who sets it does not ask twice the same question
ERR = []


def _mail():
    """An address for the archives' "polite" service, only if the user wrote one: RS_MAILTO, or ~/.config/research-sources/mailto."""
    try: x = os.environ.get("RS_MAILTO") or open(os.path.expanduser("~/.config/research-sources/mailto"), encoding="utf-8").read()
    except OSError: x = ""
    x = x.strip(); return x if re.fullmatch(r"[^@\s<>()]+@[^@\s<>()]+\.[^@\s<>()]+", x) else ""
MAILTO = _mail()


def _pace(site, h):
    """The site says how many requests it takes in how much time: keep that pace."""
    try:
        n, t = float(h.get("x-rate-limit-limit") or 0), float((h.get("x-rate-limit-interval") or "").rstrip("s") or 0)
        if n > 0 and t > 0: PAUSE[site] = min(5, max(.05, t / n * 1.05))
    except ValueError: pass


def http_get(url):
    """GET at the pace each site asks, with one patient retry; None if the site refuses or does not have it.
    An answer kept in CACHE is not asked again."""
    b = CACHE.get(url) if CACHE else None
    if b is not None: return b
    site = urllib.parse.urlparse(url).netloc; agent = "research-sources/1.2 (reference check" + (f"; mailto:{MAILTO}" if MAILTO else "") + ")"
    for k in (0, 1):
        time.sleep(max(0, PAUSE.get(site, .4) - (time.time() - _last.get(site, 0)))); _last[site] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=25) as r: b = r.read(); _pace(site, r.headers)
            if CACHE: CACHE.put(url, b)
            return b
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(8 if e.code == 429 else 4)
        except Exception: time.sleep(4)
    ERR.append(site); return None


def parse(t):
    """Fields that the text of a citation really contains."""
    c = dict(text=t.strip()); doi = re.search(r"10\.\d{4,9}/[^\s;,)\]]+", t); c["doi"] = doi[0].rstrip(".") if doi else None
    m = re.search(r"PMID:?\s*(\d{5,8})", t, re.I); c["pmid"] = m[1] if m else None
    m = re.search(r"(?:arxiv[:.\s]*)(\d{4}\.\d{4,5})", t, re.I); c["arxiv"] = m[1] if m else None
    m = re.search(rf"({YEAR})\s*(?:[A-Z][a-z]{{2}}[^;]{{0,8}})?;\s*\d", t) or next(reversed(list(re.finditer(rf"(?<![\d./-])({YEAR})(?![\d-])", t))), None); c["year"] = int(m[1]) if m else None
    m = re.search(rf"{YEAR}\s*(?:[A-Z][a-z]{{2}}[^;]{{0,8}})?;\s*(\d+)\s*(?:\([^)]*\))?\s*:\s*([A-Za-z]?\d+)(?:\s*[-–]\s*([A-Za-z]?\d+))?", t); c["volume"], c["page"] = (m[1], m[2]) if m else (None, None)
    body = t[:t.rindex(str(c["year"]))] if c["year"] else t; jour = re.search(rf"(?<![\w])({JOURNALS})(?![\w])", body); without = body.replace(jour[1], " ") if jour else body
    m = re.match(rf"\W*({SURNAME})", without); c["author"] = m[1] if m and plain(m[1]) not in SKIP_WORDS else None
    # the other authors that the citation names: "A ... Z" (Z is the last one), "A and B", "A, B and C"
    c["last"], c["others"] = None, []
    if c["author"]:
        k = re.match(rf"\W*{SURNAME}(?:\s+[A-Z]{{1,3}}\b)?[,.]?\s*(?:\.{{2,}}|…)[,.]?\s*({SURNAME})", without)
        if k: c["last"] = k[1]
        else:
            k = re.match(rf"\W*({SURNAME}(?:\s+[A-Z]{{1,3}}\b)?(?:,\s*{SURNAME}(?:\s+[A-Z]{{1,3}}\b)?)*,?\s+(?:and|&|e)\s+{SURNAME})", without)
            if k: c["others"] = [x for x in re.findall(SURNAME, k[1]) if x != c["author"]]
    m = re.search(r"(?:et al\.?|[A-Z]{1,3})\.?[,:]?\s+([A-ZÀ-Ý0-9][^.]{18,}?)[.?]\s+", t); c["title"] = m[1].strip() if m else None
    r = body.replace(c["title"] or "\0", " ")
    for x in [c["author"], c["last"], *c["others"]]:
        if x: r = re.sub(rf"{re.escape(x)}(?:\s+[A-Z]{{1,3}}\b)?", " ", r, count=1)
    r = re.sub(r"\bet al\b\.?|\.{2,}|…|\b(?:and|e)\b|&", " ", r); r = [x.strip(" .,;(") for x in re.split(r"\.\s+|,\s*", r.strip(" .,;("))]; r = [x for x in r if len(x) > 2]
    c["journal"] = jour[1] if jour else r[-1] if r and len(r[-1]) < 60 else None
    return c


def apa(t):
    """"Pauker, S. G., Gorry, G. A., & Schwartz, W. B. (1976). Title. Journal, 60(7), 981-996." -> fields, or None."""
    m = re.search(rf"({SURNAME})[,.]?\s+(?:[A-Z]\.\s?-?)+(.{{0,220}}?)\(\s*({YEAR})[a-z]?\s*\)\.?\s*([A-ZÀ-Ý0-9][^.?]{{14,}}[.?])\s*([^,.]{{4,80}})?(?:[,.]\s*(\d+)\s*(?:\([^)]*\))?\s*[,:]\s*([A-Za-z]?\d+))?", t)
    if not m: return None
    others = [x for x in re.findall(rf"({SURNAME})[,.]\s+[A-Z]\.", m[2])][:4]
    return dict(text=t[m.start():].strip(), doi=(re.search(r"10\.\d{4,9}/[^\s;,)\]]+", t) or [None])[0], pmid=None, arxiv=None, year=int(m[3]), volume=m[6], page=m[7], author=m[1], last=None, others=others, title=m[4].strip(" .?"), journal=(m[5] or "").strip() or None)


def find_citations(L):
    """[(citation, slide, seconds, where)]"""
    out = []
    for s in L["slide"]:
        st = s["structure"]; T = [p["t"] for p in st["points"]] + [x for f in st["figures"] for x in f["labels"]] + [c for r in st["table"] or [] for c in r] + ([st["title"]] if re.search(YEAR, st["title"]) else [])
        # a reference in small print can be read as several lines: look at the slide's running text too
        for t in dict.fromkeys(T + [" ".join(l["t"] for l in s["lines"][i:i + 4]) for i, l in enumerate(s["lines"]) if re.match(rf"\W*(?:\d+[.)]\s*)?{SURNAME}[,.]\s+[A-Z]\.", l["t"])]):
            c = apa(t)
            if c and not any(x[0]["author"] == c["author"] and x[0]["year"] == c["year"] and x[1] == s["n"] for x in out): out.append((c, s["n"], s["t0"], "slide"))
        for t in T:
            if apa(t): continue
            for pz in re.split(r";\s+(?=[A-ZÀ-Ý][a-zà-ÿ]+)|\s+(?=\[\d+\]\s)", t):
                strong = re.search(r"10\.\d{4,9}/|PMID|arxiv", pz, re.I) or re.search(rf"{YEAR}\s*;\s*\d+", pz)
                auth = re.search(rf"({SURNAME})(?:\s+[A-Z]{{1,3}})?(?:,?\s*(?:et al\.?|and colleagues|e coll\.?|…|\.\.\.+)|\s+(?:&|and|e)\s+{SURNAME})[^;]{{0,140}}?\b{YEAR}\b", pz)
                short = re.search(rf"^\W*({SURNAME}(?:,?\s+(?:[A-Z]{{1,3}}\b|\.{{3}}|…|{SURNAME}))*),?\s*[(,]?\s*[A-Za-z .&]{{0,60}},?\s*\(?{YEAR}\)?\W*$", pz)
                if strong or auth or short:
                    q = pz if strong or len(pz) < 90 else pz[auth.start():] if auth else pz
                    if strong and auth and re.search(r"arxiv|10\.\d{4}", pz, re.I): q = pz[auth.start():]
                    c = parse(q)
                    if c["doi"] or c["pmid"] or c["arxiv"] or c["author"] and c["year"]: out.append((c, s["n"], s["t0"], "slide"))
        for g in s["voice"]:
            for m in re.finditer(rf"(?:by|di|from|of|dal? gruppo di)\s+(?:Dr\.?\s+)?({SURNAME})[^.?!]{{0,60}}?\b({YEAR})\b", g["text"]):
                if plain(m[1]) not in SKIP_WORDS and INSTITUTION.isdisjoint(plain(g['text'][max(0, m.start() - 45):m.end(1)]).split()) and WORK.search(g['text']): out.append((dict(parse(m[1] + " " + m[2]), text=g["text"]), s["n"], g["t0"], "voice"))
    return out


def crossref_record(m):
    a = m.get("author") or [{}]; d = next((m[k]["date-parts"][0][0] for k in ("published-print", "issued", "published-online") if m.get(k) and m[k]["date-parts"][0] and m[k]["date-parts"][0][0]), None)
    return dict(title=re.sub(r"<[^>]+>", "", (m.get("title") or [""])[0]), authors=[(x.get("family") or x.get("name") or "") + (" " + "".join(p[0] for p in x["given"].split() if p) if x.get("given") else "") for x in a], journal=(m.get("container-title") or [""])[0], abbrev=(m.get("short-container-title") or [""])[0], year=d, years={m[k]["date-parts"][0][0] for k in ("published-print", "issued", "published-online") if m.get(k) and m[k]["date-parts"][0]}, volume=m.get("volume"), page=(m.get("page") or "").split("-")[0], pages=m.get("page"), doi=m.get("DOI"), pmid=None, source="Crossref", retracted=any(u.get("type") in ("retraction", "withdrawal", "removal") for u in m.get("updated-by") or []))


def pubmed(ids):
    if not ids: return []
    b = http_get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&retmode=json&id=" + ",".join(ids))
    if not b: return []
    r = json.loads(b).get("result", {}); out = []
    for i in r.get("uids", []):
        x = r[i]; y = re.search(YEAR, x.get("pubdate", "")); e = re.search(YEAR, x.get("epubdate", "") or "")
        out.append(dict(title=x.get("title", "").rstrip("."), authors=[a["name"] for a in x.get("authors", [])], journal=x.get("fulljournalname", ""), abbrev=x.get("source", ""), year=int(y[0]) if y else None, years={int(z[0]) for z in (y, e) if z}, volume=x.get("volume"), page=(x.get("pages") or "").split("-")[0], pages=x.get("pages"), doi=next((a["value"] for a in x.get("articleids", []) if a["idtype"] == "doi"), None), pmid=i, source="PubMed", retracted="Retracted Publication" in x.get("pubtype", [])))
    return out


def esearch(q):
    b = http_get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&retmode=json&retmax=20&term=" + urllib.parse.quote(q)); return json.loads(b)["esearchresult"].get("idlist", []) if b else []


def arxiv(q):
    b = http_get("https://export.arxiv.org/api/query?max_results=6&" + q)
    if not b: return []
    n = {"a": "http://www.w3.org/2005/Atom"}; out = []
    for e in ET.fromstring(b).findall("a:entry", n):
        i = re.search(r"abs/([^v]+)", e.findtext("a:id", "", n)); y = e.findtext("a:published", "", n)[:4]
        if i: out.append(dict(title=" ".join(e.findtext("a:title", "", n).split()), authors=[a.findtext("a:name", "", n) for a in e.findall("a:author", n)], journal="arXiv", abbrev="arXiv", year=int(y), years={int(y)}, volume=None, page="", pages=None, doi="10.48550/arXiv." + i[1], pmid=None, source="arXiv", retracted=False))
    return out


def same_journal(a, r):
    if not a: return False
    a = plain(a); a = ABBREVS.get(a, a)
    def starts(x, y):   # each word of the abbreviation starts a word of the full name, in order
        w = [k for k in re.findall(r"[a-z]+", y) if k not in ("the", "of", "and", "in", "for", "on")]; k = 0
        for p in re.findall(r"[a-z]+", x):
            while k < len(w) and not w[k].startswith(p): k += 1
            if k == len(w): return False
            k += 1
        return True
    return any(b and (fuzz.ratio(a, plain(b)) > 86 or starts(a, plain(b))) for b in (r["journal"], r["abbrev"]))


def agreement(c, r, context=""):
    """(points, agreements, mismatches)"""
    U = [letters(a) for a in r["authors"]]; yes, no = [], []
    def has(n, a):   # PubMed writes "Di Carli MF", arXiv "Marcelo Di Carli"
        n = letters(n); return bool(n) and (a.startswith(n) and len(a) - len(n) <= 4 or a.endswith(n) or len(n) > 5 and fuzz.ratio(n, a[:len(n)]) >= 85)   # one letter misread
    (yes if U and c["author"] and has(c["author"], U[0]) else no).append("first author"); other = False
    if c.get("last"): (yes if U and any(has(c["last"], a) for a in U[-2:]) else no).append("last author")
    if c.get("others"): (yes if all(any(has(n, a) for a in U) for n in c["others"]) else no).append("co-authors")
    if c["year"]: (yes if c["year"] in r["years"] or c["year"] == r["year"] else no).append("year")
    if c["journal"]: (yes if same_journal(c["journal"], r) else no).append("journal")
    if c["title"]: (yes if fuzz.token_set_ratio(plain(c["title"]), plain(r["title"])) > 88 else no).append("title")
    if c["volume"]: (yes if c["volume"] == str(r["volume"] or "") else no).append("volume")
    if c["page"]: (yes if c["page"] == (r["page"] or "") else no).append("page")
    topic = len(set(re.findall(r"[a-z]{5,}", plain(context))) & set(re.findall(r"[a-z]{5,}", plain(r["title"]))))
    return len(yes) * 2 - len(no) * 2 + min(1.5, topic * .5) + (.5 if other else 0), yes, no, topic


NOTICE = re.compile(r"\W*(?:author |publisher )?(correction|corrigendum|erratum|errata|addendum|retraction|expression of concern|reply|response|comment)\b", re.I)


def notice(title, text):
    """The record is a notice about a paper (its correction, a reply to it) and the citation does not say so: not the paper."""
    m = NOTICE.match(title or ""); return bool(m) and not re.search(r"\b" + m[1] + r"\b", text, re.I)


def verify(c, context):
    """A missing answer from an archive is not evidence that the paper does not exist."""
    n = len(ERR); r = find(c, context)
    if r["state"] == "not found" and len(ERR) > n: r = dict(state="try again", note="no answer from: " + ", ".join(sorted(set(ERR[n:]))) + "; run again later")
    return r


def find(c, context):
    K = []; a = c["author"] or ""
    if c["pmid"]: K += pubmed([c["pmid"]])
    if c["doi"]:
        b = http_get("https://api.crossref.org/works/" + urllib.parse.quote(c["doi"])); K += [crossref_record(json.loads(b)["message"])] if b else []
    if c["arxiv"]: K += arxiv("id_list=" + c["arxiv"])
    direct = bool(K)
    if not K and a and c["year"]:
        y = f"{c['year'] - 1}:{c['year'] + 1}[dp]"; topic = " ".join(sorted(set(re.findall(r"[A-Za-z]{6,}", c["title"] or context)), key=len, reverse=True)[:4])
        names = "".join(f" AND {n}[au]" for n in [c.get("last"), *c.get("others", [])] if n)
        if names: K += pubmed(esearch(f"{a}[1au]{names} AND {y}"))
        if c["volume"] and c["page"] and not K: K += pubmed(esearch(f"{a}[1au] AND {c['volume']}[vi] AND {c['page']}[pg]"))
        if c["title"]: K += pubmed(esearch(f"{a}[1au] AND {y} AND ({' AND '.join(w + '[ti]' for w in topic.split())})"))
        if not K and c["journal"] and plain(c["journal"]) != "arxiv": K += pubmed(esearch(f'{a}[1au] AND {c["year"]}[dp] AND "{c["journal"]}"[ta]'))
        if names and (plain(c["journal"] or "") == "arxiv" or not K): K += arxiv("search_query=" + urllib.parse.quote(" AND ".join(f'au:"{n}"' for n in [a, c.get("last"), *c.get("others", [])] if n)))
        elif plain(c["journal"] or "") == "arxiv" or not K: K += arxiv("search_query=" + urllib.parse.quote(f'au:"{a}"' + (" AND (" + " OR ".join("all:" + w for w in topic.split()) + ")" if topic else "")))
        q = " ".join(x for x in (a, c.get("last") or "", *c.get("others", []), c["title"] or topic, c["journal"] or "", str(c["year"])) if x)
        b = http_get(f"https://api.crossref.org/works?rows=5&query.bibliographic={urllib.parse.quote(q[:200])}&filter=from-pub-date:{c['year'] - 1},until-pub-date:{c['year'] + 1}")
        if b: K += [crossref_record(m) for m in json.loads(b)["message"]["items"]]
    if not direct: K = [r for r in K if not notice(r["title"], c["text"])]
    if not c["author"] and not direct: return dict(state="not found", note="incomplete citation: no author")
    if not K: return dict(state="not found", note="no result in the archives")
    G = sorted(((agreement(c, r, context), i, r) for i, r in enumerate(K)), key=lambda x: (-x[0][0], x[1])); (p, yes, no, topic), _, r = G[0]
    peers = [x for x in G[1:] if x[0][0] >= p - .4 and plain(x[2]["title"])[:40] != plain(r["title"])[:40]]
    # what singles out one paper: title, volume and page, or a second author; a surname, a year and a journal do not
    decisive = [x for x in yes if x in ("title", "volume", "page", "last author", "co-authors")]; close = c["year"] is None or r["year"] is None or abs(c["year"] - r["year"]) <= 1
    if direct and ("first author" in yes or not c["author"]): st = "verified"
    elif "first author" in yes and "year" in yes and decisive and not {"title", "last author", "co-authors"} & set(no) and not peers and ({"title", "volume", "page"} & set(yes) and (len(decisive) + ("journal" in yes) > 1 or not no) or "journal" in yes or topic >= 2) and not ("volume" in no and "page" in no): st = "verified"
    elif "first author" in yes and close and not {"title", "last author", "co-authors"} & set(no) and (decisive or topic >= 1 and ("year" in yes or "journal" in yes)) and not ("volume" in no and "page" in no) and not (peers and not decisive): st = "probable"
    else: return dict(state="not found", note="the nearest result does not agree: " + ", ".join(no))
    if r["doi"] and not r["pmid"]:
        i = esearch(r["doi"] + "[doi]"); r["pmid"] = i[0] if len(i) == 1 else None
    note = "agree: " + ", ".join(yes) + ("; disagree: " + ", ".join(no) if no else "") + ("; other papers fit too" if peers else "") + ("; RETRACTED" if r["retracted"] else "")
    return dict(state=st, note=note, **{k: r[k] for k in ("title", "authors", "journal", "year", "volume", "pages", "doi", "pmid", "source")})


def main(d, network=True):
    L = json.load(open(d + "/lecture.json")); U = []
    for c, n, t, where in find_citations(L):
        for u in U:
            if c["author"] and u["c"]["author"] == c["author"] and u["c"]["year"] == c["year"] and (not c["journal"] or not u["c"]["journal"] or plain(c["journal"]) == plain(u["c"]["journal"])): u["where"].append((n, t, where)); u["c"] = c if len(c["text"]) > len(u["c"]["text"]) and where == "slide" else u["c"]; break
        else: U.append(dict(c=c, where=[(n, t, where)]))
    R = []
    for u in U:
        s = next(s for s in L["slide"] if s["n"] == u["where"][0][0]); ctx = s["structure"]["title"] + " " + " ".join(p["t"] for p in s["structure"]["points"]); ctx = ctx.replace(u["c"]["text"], "")
        R.append(dict(u, r=verify(u["c"], ctx) if network else dict(state="not checked", note="network search off"))); print(R[-1]["r"]["state"], "|", u["c"]["text"][:80], "->", (R[-1]["r"].get("title") or R[-1]["r"]["note"])[:80], flush=True)
    W = Workbook(); w = W.active; w.title = cell("Cited articles")
    w.append([cell(x) for x in ("N.", "State", "Citation as it appears in the video", "Authors", "Title", "Journal", "Year", "Volume and pages", "DOI", "PMID", "Link", "Slide", "Minute", "Where", "Check")])
    col = {"verified": "C6E7C8", "probable": "FFE9A8", "not found": "F6C1BC", "try again": "D9D2E9"}
    for i, x in enumerate(R, 1):
        r = x["r"]; a = r.get("authors") or []; link = f"https://doi.org/{r['doi']}" if r.get("doi") else f"https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/" if r.get("pmid") else ""
        w.append([i, cell(r["state"]), x["c"]["text"], ", ".join(a[:6]) + (" et al." if len(a) > 6 else ""), r.get("title", ""), r.get("journal", ""), r.get("year"), ":".join(str(v) for v in (r.get("volume"), r.get("pages")) if v), r.get("doi", ""), r.get("pmid", ""), link, ", ".join(dict.fromkeys(str(n) for n, _, _ in x["where"])), ", ".join(dict.fromkeys(clock(t) for _, t, _ in x["where"])), cell(" and ".join(dict.fromkeys(z for _, _, z in x["where"]))), note(r["note"])])
        w.cell(i + 1, 2).fill = PatternFill("solid", fgColor=col.get(r["state"], "DDDDDD"))
        if link: w.cell(i + 1, 11).hyperlink = link; w.cell(i + 1, 11).font = Font(color="0563C1", underline="single")
    for k, l in enumerate((5, 13, 48, 36, 52, 30, 8, 18, 30, 12, 42, 10, 12, 12, 48), 1): w.column_dimensions[get_column_letter(k)].width = l
    for c in w[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in w.iter_rows():
        for c in r: c.alignment = Alignment(wrap_text=True, vertical="top")
    w.freeze_panes = "C2"; w.auto_filter.ref = w.dimensions; W.save(d + "/cited_articles.xlsx")
    json.dump(R, open(d + "/articles.json", "w"), ensure_ascii=False, indent=1, default=list); print(len(R), "citations |", {k: sum(x["r"]["state"] == k for x in R) for k in ("verified", "probable", "not found", "try again")}, "| archives that did not answer:", sorted(set(ERR)) or "none")


if __name__ == "__main__": main(sys.argv[1], "--offline" not in sys.argv)
