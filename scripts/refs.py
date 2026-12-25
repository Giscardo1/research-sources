"""Bibliography: which paper a document is, the works it cites, whether they exist and whether they were retracted.
Archives: Crossref, PubMed, arXiv, DataCite; doi.org says whether a DOI exists. Only titles, names, years and identifiers
leave the computer.
Everything exported comes from an archive's record; nothing is completed by guess."""
import collections
import html
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "video", "scripts"))
import articles as art  # noqa: E402
from common import plain  # noqa: E402
from rapidfuzz import fuzz  # noqa: E402

DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>\[\]{}|\\^`]+")
HEAD = re.compile(r"^\s*(?:#{1,6}\s*|\*\*)?(?:\d+\.?\s*)?(?:references?|reference list|references and notes|literature cited|bibliography|bibliografia|"
                  r"riferimenti(?: bibliografici)?|referenze|voci bibliografiche)(?: \(\d+\))?\s*:?\s*(?:\*\*)?\s*$", re.I | re.M)
ENTRY = re.compile(r"^\s*(?:[-*]\s+)?(?:\\?\[?\d{1,4}\\?\]?[.)]?\s+|[-*]\s+)(?=\S)")


class Cache:
    """Answers of the archives, kept for a week: reading a folder again, or going on after a time limit, does not ask them
    again. It holds only what was asked (titles, names and identifiers of published works) and what the archive answered."""

    def __init__(self, path, days=7, fresh=False):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db, self.age, self.fresh = sqlite3.connect(path, timeout=30), days * 86400, fresh
        self.db.execute("CREATE TABLE IF NOT EXISTS answers (url TEXT PRIMARY KEY, t REAL, body BLOB)")
        self.db.execute("DELETE FROM answers WHERE t < ?", (time.time() - 30 * 86400,))
        self.db.commit()

    def get(self, url):
        if self.fresh:   # asked to check again: what is kept is not trusted, new answers take its place
            return None
        try:
            r = self.db.execute("SELECT body FROM answers WHERE url = ? AND t > ?", (url, time.time() - self.age)).fetchone()
        except sqlite3.Error:
            return None
        return bytes(r[0]) if r else None

    def put(self, url, body):
        try:
            self.db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?, ?)", (url, time.time(), body))
            self.db.commit()
        except sqlite3.Error:
            pass


def clean_doi(d):
    d = re.sub(r"\\(?=[_()])", "", d or "").rstrip(".,;:*'")
    while d.endswith(")") and d.count("(") < d.count(")"):
        d = d[:-1].rstrip(".,;")
    return d


# ---------------------------------------------------------------- records
def notices(m):
    """[{kind, doi, source}] kind: retraction, concern, correction."""
    kinds = {"retraction": "retraction", "partial_retraction": "retraction", "withdrawal": "retraction", "removal": "retraction",
             "expression_of_concern": "concern", "concern": "concern", "correction": "correction", "erratum": "correction", "corrigendum": "correction"}
    out = [dict(kind=kinds[k], doi=u.get("DOI"), source=u.get("source")) for u in m.get("updated-by") or []
           for k in [(u.get("type") or "").lower().replace(" ", "_").replace("-", "_")] if k in kinds]
    if re.match(r"\W*(?:retracted|withdrawn|ritirato)\b", (m.get("title") or [""])[0], re.I) and not any(n["kind"] == "retraction" for n in out):
        out.append(dict(kind="retraction", doi=None, source="title"))
    return [n for i, n in enumerate(out) if n["kind"] not in [x["kind"] for x in out[:i]]]


def _confirmed(ns):
    """A notice whose title only lifts a concern is no retraction: read the title of the notice before saying so."""
    out = []
    for n in ns:
        if n["kind"] == "retraction" and n["doi"]:
            b = art.http_get("https://api.crossref.org/works/" + urllib.parse.quote(n["doi"]))
            title = ((json.loads(b)["message"].get("title") or [""])[0] if b else "")
            if re.search(r"(removal|lifting|withdrawal|retraction) of (?:the |an )?expression of concern", title, re.I):
                continue
        out.append(n)
    return out


def record(m):
    r = art.crossref_record(m)
    return dict(title=r["title"], authors=[a for a in r["authors"] if a], journal=r["journal"], short=r["abbrev"], year=r["year"], volume=r["volume"],
                issue=m.get("issue"), pages=r["pages"], doi=r["doi"], pmid=None, type=m.get("type"), notices=notices(m), archive="Crossref", _r=r)


def crossref(dois, missed=None):
    """{doi in lower case: raw record}, twenty DOIs per request. missed, a set, receives the DOIs that got no answer:
    for them the archive was not heard, which is not the same as a DOI it does not have."""
    out, dois = {}, list(dict.fromkeys(d.lower() for d in dois if d))
    single, simple = [d for d in dois if "," in d], [d for d in dois if "," not in d]
    for i in range(0, len(simple), 20):
        n = len(art.ERR)
        b = art.http_get("https://api.crossref.org/works?rows=20&filter=" + urllib.parse.quote(",".join("doi:" + d for d in simple[i:i + 20]), safe=":,/"))
        if b:
            out.update({m["DOI"].lower(): m for m in json.loads(b)["message"]["items"]})
        elif len(art.ERR) > n:   # one DOI that the archive cannot read spoils the request of all twenty: one by one
            single += simple[i:i + 20]
    silent = []
    for d in single:
        if len(silent) >= 2:   # twice in a row without an answer: the archive is not there now
            silent.append(d)
            continue
        n = len(art.ERR)
        b = art.http_get("https://api.crossref.org/works/" + urllib.parse.quote(d))
        if b:
            m, silent = json.loads(b)["message"], []   # it answers: the one before was a DOI it cannot read
            out[m["DOI"].lower()] = m
        elif len(art.ERR) > n:
            silent.append(d)
    if missed is not None:
        missed.update(silent)
    return out


# ---------------------------------------------------------------- which paper is this document
def identify(md, doi=None):
    """Record of the document itself, or None. A DOI found inside counts only if its title is printed at the start:
    the first DOI of a page can belong to a cited paper."""
    head = plain(re.sub(r"[#*_`]|<!--.*?-->", " ", md[:9000], flags=re.S))
    head = re.sub(r"\s+", " ", head)
    cand = [doi] if doi else list(dict.fromkeys(clean_doi(d) for d in DOI.findall(md[:9000]) + DOI.findall(md[-3000:])))[:8]
    for m in crossref(cand).values():
        t = plain(re.sub(r"<[^>]+>", "", (m.get("title") or [""])[0]))
        if doi or len(t) > 12 and fuzz.partial_ratio(re.sub(r"\s+", " ", t), head) >= 90:
            return dict(record(m), sure="doi", _refs=m.get("reference") or [])
    if doi:
        return None
    for t in [re.sub(r"[*_`]", "", x).strip() for x in re.findall(r"^#{1,3}\s+(.+)$", md[:6000], re.M)][:4]:
        if len(t) < 30 or len(t.split()) < 5:
            continue
        b = art.http_get("https://api.crossref.org/works?rows=3&query.title=" + urllib.parse.quote(t[:220]))
        for m in json.loads(b)["message"]["items"] if b else []:
            r = record(m)
            if fuzz.ratio(plain(t), plain(r["title"])) >= 93 and r["authors"] and plain(r["authors"][0].split()[0]) in head:
                return dict(r, sure="title", _refs=m.get("reference") or [])
    return None


# ---------------------------------------------------------------- the works it cites
def printed_list(md):
    """Entries of the last reference list of a text."""
    hs = list(HEAD.finditer(md))
    if not hs:
        return []
    body = re.sub(r"<!--.*?-->|!\[[^\]]*\]\([^)]*\)", "", md[hs[-1].end():], flags=re.S)
    out, numbered = [], len(re.findall(r"^\s*(?:[-*]\s+)?\\?\[?\d{1,4}\\?\]?[.)]?\s+[A-ZÀ-Ý]", body, re.M)) > 3
    gap, last = False, 0
    for line in body.splitlines():
        s = line.strip()
        if re.match(r"#{1,6}\s", s) or re.match(r"\*\*[^*]{3,60}\*\*$", s):
            if len(out) > 1 and not numbered:   # in a numbered list the headings are running titles of the page
                break
            gap = True
            continue
        if not s:
            gap = True
            continue
        gap, after = False, gap
        s = re.sub(r"\[(?:CrossRef|PubMed|Google Scholar|Green Version)\](?:\([^)]*\))?", "", re.sub(r"\[([^\]]*)\]\((https?:[^)]*)\)", r"\1 \2", s), flags=re.I).strip()
        e = ENTRY.match(line)
        if numbered:   # 1, 2, 3...: what does not follow in order is not an entry
            k = re.match(r"\s*(?:[-*]\s+)?\\?\[?(\d{1,4})\\?\]?[.)]?\s+\S", line)
            if k and last < int(k[1]) <= last + 4:
                last = int(k[1])
            else:
                e = None
        if e or not numbered and re.search(art.YEAR, s) and re.match(r"[A-ZÀ-Ý]", s):
            out.append(line[e.end():].strip() if e else s)
            out[-1] = re.sub(r"\[([^\]]*)\]\((https?:[^)]*)\)", r"\1 \2", out[-1])
            out[-1] = re.sub(r"\[(?:CrossRef|PubMed|Google Scholar|Green Version)\]", "", out[-1], flags=re.I).strip()
        elif out and not (after and re.search(r"10\.\d{4,9}/\S+$|\d[-–]\w?\d+\.?$", out[-1])):   # not the caption that falls between two entries
            out[-1] += " " + s
    out = [re.sub("\u00ad\\s*", "", x) for x in out]   # a word cut at the end of a line of the page: "find- ings" with a soft hyphen
    return [re.sub(r"\s+", " ", x) for x in out if len(x) > 20 and re.search(art.YEAR + "|" + DOI.pattern, x)]


def fields(e):
    """What an entry says of itself: author, year, title, journal, volume, first page, DOI."""
    e = html.unescape(re.sub(r"[*_`]", "", e))
    c = art.apa(e) or art.parse(e)
    d = DOI.search(e)
    c["doi"] = clean_doi(d[0]) if d else None
    k = re.match(r" ([\w.()/;:-]*\d[\w.()/;:-]*)", e[d.end():]) if d else None   # a DOI cut in two by the end of a line: the whole one is tried when the first half is not a DOI
    c["doi2"] = clean_doi(d[0] + k[1]) if k else None
    m = re.search(rf"(?<!\d)({art.YEAR}),\s*(\d{{1,4}}),\s*([A-Za-z]?\d+)(?!\d)", e)   # "2018, 25, 2003-2011": the year is the one before the volume, not a page
    if m:
        c["year"], c["volume"], c["page"] = int(m[1]), m[2], m[3]
    if not c.get("volume"):   # "2017, 376, 61-72"  "376(1), 61-72"  "2017;376:61"
        m = re.search(rf"{art.YEAR}[a-z]?\)?[,;.]?\s*(\d+)\s*(?:\([^)]*\))?\s*[,:]\s*([A-Za-z]?\d+)", e) or re.search(r"\b(\d{1,4})\s*\(\d+[^)]*\)\s*[,:]\s*([A-Za-z]?\d+)", e)
        if m:
            c["volume"], c["page"] = m[1], m[2]
    if not c.get("author"):
        m = re.match(rf"\W*({art.SURNAME})", e)
        c["author"] = m[1] if m else None
    m = re.search(r"\bet al\.?[,:]?\s+([A-ZÀ-Ý0-9][^.]{18,}?)[.?]\s", e + " ")   # after a long list of authors the title is what follows "et al."
    if m and len(m[1].split()) >= 4 and not re.search(art.YEAR, m[1]) and (not c.get("title") or re.search(r"\bet al\b|(?:[A-ZÀ-Ý][\w'’-]+ [A-Z]{1,3},\s*){2}", c["title"])):
        c["title"] = m[1].strip()
    x = re.search(r"\babs/(\d{4}\.\d{4,5})", e) or re.search(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})", e, re.I)
    c["arxiv"] = c.get("arxiv") or (x[1] if x else None)
    c["text"] = e
    return c


def _same(c, k):
    """Is this entry of the publisher's list (Crossref) the printed entry c? The same year, and: the whole entry as it was
    deposited, or the same volume and first page, or the same title, numbers included ("Part 2" is not "Part 1"), when the
    two do not give two places in the journal. Titles that share most of their words are not enough: a group often
    publishes two such papers in one year."""
    if c["doi"] and k.get("DOI"):
        return c["doi"].lower() == k["DOI"].lower()
    if str(k.get("year") or "")[:4] != str(c["year"]):
        return False
    if k.get("unstructured") and fuzz.ratio(_flat(c["text"]), _flat(k["unstructured"])) > 90:
        return True
    vol, page = bool(c["volume"] and k.get("volume")), bool(c["page"] and k.get("first-page"))   # both say it
    if vol and page:
        return c["volume"] == str(k["volume"]) and c["page"] == str(k["first-page"])
    t = _flat(k.get("article-title") or "")
    return bool(c["title"] and t) and fuzz.ratio(_flat(c["title"]), t) > 90 and set(re.findall(r"\d+", t)) <= set(re.findall(r"\d+", _flat(c["text"]))) and (not vol or c["volume"] == str(k["volume"]))


def initials(a):
    """"Ashish Vaswani" -> "Vaswani A", as in the other archives"""
    p = a.split()
    return p[-1] + " " + "".join(x[0] for x in p[:-1]) if len(p) > 1 and not re.fullmatch(r"[A-Z]{1,3}", p[-1]) else a


def _search(c):
    """One question to Crossref with the whole entry -> (the record that is the printed work, or None; the nearest record
    with what differs in it, or None)."""
    q = re.sub(r"https?://\S+|\bdoi:?\s*10\.\S+|\b10\.\d{4,9}/\S+", " ", c["text"], flags=re.I)
    b = art.http_get("https://api.crossref.org/works?rows=6&query.bibliographic=" + urllib.parse.quote(re.sub(r"\s+", " ", q).strip()[:300]))
    exact, near = [], None
    for r in map(record, json.loads(b)["message"]["items"] if b else []):
        s, d = judge(c, r)
        if s == "verified":
            exact.append(r)
        elif s == "differs" and near is None:
            near = (r, d)
    # a paper and its translation, or the same guideline in two journals, carry one title: the record with most of the printed details
    rank = lambda r: (r["type"] in ("journal-article", "book", "monograph", "book-chapter", "proceedings-article"), len(art.agreement(c, r["_r"])[1]))
    best = max(exact, key=rank) if exact else None
    if best and {"journal", "volume", "page"} <= set(art.agreement(c, best["_r"])[2]):   # the same text in another journal: a translation or a reprint, not the cited edition
        where = " ".join(x for x in (best.get("journal") or "", f"{best.get('volume') or ''}:{best.get('pages') or ''}") if x)
        return None, (best, [dict(field="place", printed=f"{c['volume']}:{c['page']}", archive=where)])
    return best, near


def _pubmed_batch(C):
    """{index: record} for a whole list in few requests: PubMed finds a paper by year, volume, page and author, and the
    title it returns must be printed in the entry."""
    ask, ids, out = [i for i, c in enumerate(C) if c["year"] and c["volume"] and c["page"]], {}, {}
    for k in range(0, len(ask), 40):
        q = "\r".join(f"|{C[i]['year']}|{C[i]['volume']}|{C[i]['page']}|{plain(C[i]['author'] or '')}|{i}|" for i in ask[k:k + 40])
        b = art.http_get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/ecitmatch.cgi?db=pubmed&retmode=xml&bdata=" + urllib.parse.quote(q))
        for row in (b or b"").decode("utf-8", "replace").splitlines():
            p = row.strip().split("|")
            if len(p) >= 7 and p[5].isdigit() and p[6].isdigit():
                ids[int(p[5])] = p[6]
    found, want = {}, list(dict.fromkeys(ids.values()))
    for k in range(0, len(want), 100):
        found.update({r["pmid"]: r for r in art.pubmed(want[k:k + 100])})
    for i, pm in ids.items():
        r = found.get(pm)
        if r and fuzz.partial_ratio(re.sub(r"\W+", " ", plain(r["title"])).strip(), re.sub(r"\W+", " ", plain(C[i]["text"]))) >= 90:
            out[i] = dict(title=r["title"], authors=r["authors"], journal=r["journal"], short=r["abbrev"], year=r["year"], volume=r["volume"], issue=None, pages=r["pages"], doi=r["doi"], pmid=pm, type="journal-article",
                          notices=[dict(kind="retraction", doi=None, source="PubMed")] if r["retracted"] else [], archive="PubMed", _r=r)
    return out


def _issue_year(doi):
    """PubMed's record of a DOI, or None. Crossref dates an old paper from the day it went online; PubMed has the year of the issue."""
    ids = art.esearch(doi + "[doi]")
    p = art.pubmed(ids) if len(ids) == 1 else []
    return p[0] if p else None


def _title_differs(title, text):
    """A work found by its author, journal, volume and page: is a title printed in the entry, and is it another one?
    Part of the words of the true title are there and part are not. None of them: the entry prints no title, as some styles do."""
    w = set(re.findall(r"[a-z]{4,}", plain(title)))
    have = len(w & set(re.findall(r"[a-z]{4,}", plain(text)))) / max(1, len(w))
    return len(w) >= 3 and .3 <= have < .8


def _flat(t):
    return re.sub(r"\W+", " ", plain(t)).strip()


def _title_in(r, text):
    """Is the title of the record printed in the entry? Its numbers too: "2019 update" is not "2020 update"."""
    t, e = _flat(r["title"]), _flat(text)
    return len(t) >= 18 and fuzz.partial_ratio(t, e) >= 92 and set(re.findall(r"\d+", t)) <= set(re.findall(r"\d+", e))


def _surname(a):
    """"Perazzolo Marra M" -> "perazzolomarra" """
    return art.letters(a.rsplit(" ", 1)[0] if " " in a else a)


def _parts(a):
    """The words of a surname: "Carballeira Pol L" -> {"carballeira", "pol"}; an entry may print one of them only."""
    return {art.letters(x) for x in re.split(r"[\s-]+", a.rsplit(" ", 1)[0] if " " in a else a)} - {""}


def _alike(p, q):
    """The same surname, but for a transliteration or a missing part: Muller and Mueller, Marra and Perazzolo Marra."""
    return bool(p and q) and (p == q or min(len(p), len(q)) >= 4 and (p in q or q in p) or min(len(p), len(q)) > 4 and fuzz.ratio(p, q) >= 85)


def _author_diff(c, r):
    """What differs when the first author printed is not the first author of the record; None when it is, or when nothing
    can be compared."""
    A, P = [a for a in r["authors"] if a], art.letters(c.get("author") or "")
    R = [_surname(a) for a in A]
    if not R or not P or _alike(P, R[0]) or len(P) >= 3 and P in _parts(A[0]):
        return None
    start = art.letters(c["text"])
    if start.startswith(R[0]) or art.plain(c["author"]) in art.SKIP_WORDS and R[0] in start[:60]:
        return None   # the first word read was not the name: the first author of the record opens the entry
    return dict(field="first author", printed=c["author"], archive=r["authors"][0])


def _year_diff(c, r):
    """What differs when no year printed in the entry (those inside the title aside) is the year of the record, give or
    take one: a paper is online one year and in an issue the next."""
    have = {int(y) for y in (r.get("_r") or {}).get("years", ()) if y} | ({int(r["year"])} if r.get("year") else set())
    years = lambda t: collections.Counter(int(y) for y in re.findall(r"(?<!\d)" + art.YEAR + r"(?!\d)", t))
    printed = years(c["text"]) - years(r["title"])
    if not have or not printed or any(abs(p - h) <= 1 for p in printed for h in have):
        return None
    return dict(field="year", printed=c["year"] if c.get("year") in printed else max(printed), archive=r.get("year"))


def judge(c, r):
    """How a record of an archive stands to a printed entry.
    ("verified", []): its title is printed there, with its first author and its year.
    ("differs", [what]): the title is printed, but either the year or the first author is another one.
    (None, []): another work."""
    if not _title_in(r, c["text"]):
        return None, []
    if art.notice(r["title"], c["text"]):
        return None, []   # the correction of a paper, or a reply to it, is not the paper
    d = [x for x in (_year_diff(c, r), _author_diff(c, r)) if x]
    if not d:
        return "verified", []
    if len(d) > 1 or len(_flat(r["title"])) < 30:
        return None, []
    if d[0]["field"] == "first author":   # two papers can carry one title: the same place in the journal, or the printed name among the authors, says it is this one
        yes = art.agreement(c, r["_r"])[1] if r.get("_r") else []
        if not ({"volume", "page"} & set(yes) or any(_alike(art.letters(c["author"]), _surname(a)) or art.letters(c["author"]) in _parts(a) for a in r["authors"][1:])):
            return None, []
    return "differs", d


def _public(r):
    return {k: v for k, v in r.items() if k != "_r"}


def registered(doi):
    """True: a registry knows this DOI. False: none does. None: no answer."""
    n = len(art.ERR)
    b = art.http_get("https://doi.org/api/handles/" + urllib.parse.quote(doi))
    try:
        return json.loads(b).get("responseCode") == 1 if b else False if len(art.ERR) == n else None
    except ValueError:
        return None


def datacite(doi):
    """Record of a DOI registered at DataCite (data sets, software, theses, preprints), or None."""
    b = art.http_get("https://api.datacite.org/dois/" + urllib.parse.quote(doi))
    try:
        a = json.loads(b)["data"]["attributes"] if b else {}
    except (ValueError, KeyError, TypeError):
        return None
    title = ((a.get("titles") or [{}])[0].get("title") or "").strip()
    if not title:
        return None
    who = []
    for x in a.get("creators") or []:
        fam, giv = (x.get("familyName"), x.get("givenName") or "") if x.get("familyName") else ((x.get("name") or "").split(",", 1) + [""])[:2] if "," in (x.get("name") or "") else (x.get("name"), "")
        who.append(((fam or "").strip() + " " + "".join(p[0] for p in giv.split() if p)).strip())
    y, pub = a.get("publicationYear"), a.get("publisher")
    pub = (pub.get("name") if isinstance(pub, dict) else pub) or ""
    r = dict(title=title, authors=[w for w in who if w], journal=pub, abbrev="", year=y, years={y} if y else set(), volume=None, page="", pages=None, doi=a.get("doi") or doi, pmid=None, source="DataCite", retracted=False)
    return dict(title=title, authors=r["authors"], journal=pub, short="", year=y, volume=None, issue=None, pages=None, doi=r["doi"], pmid=None,
                type=((a.get("types") or {}).get("resourceTypeGeneral") or "").lower() or None, notices=[], archive="DataCite", _r=r)


def _doi_fits(c, r):
    """Does the record that a printed DOI leads to describe the printed work? Its title is printed there, or first author
    and year agree, or three details do. An entry that is a DOI alone has nothing to disagree with."""
    if not re.search(r"[^\W\d_]{4}", re.sub(r"https?://\S+|" + DOI.pattern + r"|\bdoi\b", "", c["text"], flags=re.I)):
        return True
    yes = art.agreement(c, r["_r"])[1]
    return _title_in(r, c["text"]) or {"first author", "year"} <= set(yes) or len(yes) >= 3


def _listed_fits(c, r):
    """Does the record that a DOI of the publisher's list leads to describe the printed entry? Nobody printed that DOI, and
    a list can pair an entry with the DOI of another paper: it counts when the title of the record is printed in the entry,
    or its volume and first page are the printed ones."""
    return _title_in(r, c["text"]) or {"volume", "page"} <= set(art.agreement(c, r["_r"])[1])


def cited(md, paper=None, network=True, say=print, minutes=None):
    """One row per cited work: {n, text, state, note, diff, title, authors, ...}. state:
    verified; differs (found, but the year or the first author printed is another one: see diff); probable;
    wrong DOI (the printed DOI is of another work or of none: see wrong_doi; the work itself may have been found all the same);
    not found (no_doi: the printed DOI does not exist either); try again (an archive did not answer);
    not checked (no network, or the minutes were over: later=True, and the next run goes on from there)."""
    deadline = None if minutes is None else time.time() + minutes * 60
    printed, listed = [fields(e) for e in printed_list(md)], (paper or {}).get("_refs") or []
    partly = len(printed) < len(listed)
    if listed and len(printed) < .6 * len(listed):   # list not readable in the text: the one deposited by the publisher
        printed = []
        for k in listed:
            t = k.get("unstructured") or ". ".join(str(x) for x in (k.get("author"), k.get("article-title") or k.get("volume-title"), k.get("journal-title"), k.get("year")) if x)
            c = fields(t) if t else dict(text="", author=None, year=None, title=None, journal=None, volume=None, page=None, doi=None, doi2=None, pmid=None, arxiv=None)
            c.update(doi=k.get("DOI") or c["doi"], volume=k.get("volume") or c["volume"], page=k.get("first-page") or c["page"], year=int(str(k["year"])[:4]) if re.match(r"\d{4}", str(k.get("year") or "")) else c["year"])
            c.update(author=(k.get("author") or "").split(",")[0].split(" ")[0] or c["author"], title=k.get("article-title") or c["title"], journal=k.get("journal-title") or c["journal"], text=t or "DOI " + (k.get("DOI") or "?"), deposited=bool(k.get("DOI")))
            printed.append(c)
    if not network:
        return [dict(n=i, text=c["text"], state="not checked", note="", doi=c["doi"], year=c["year"], notices=[], diff=[]) for i, c in enumerate(printed, 1)]
    for c in printed:
        if not c["doi"]:
            k = next((k for k in listed if k.get("DOI") and _same(c, k)), None)
            if k:
                c["doi"], c["listed"] = k["DOI"], True
    silent = set()
    recs = crossref([c["doi"] for c in printed], silent)
    recs.update(crossref([c["doi2"] for c in printed if c.get("doi2") and (c["doi"] or "").lower() not in recs]))   # a DOI cut in two by the end of a line
    good, wrong = {}, {}
    for i, c in enumerate(printed):
        m = recs.get((c["doi"] or "").lower()) or recs.get((c.get("doi2") or "").lower())
        if m:
            r = record(m)
            if c.get("deposited") or (_listed_fits(c, r) if c.get("listed") else _doi_fits(c, r)):
                good[i] = r
            elif c.get("listed"):   # the list gave this DOI, not the page: the entry goes on without one, and is looked for as it is printed
                c["doi"] = None
            else:
                wrong[i] = dict(doi=m["DOI"], title=r["title"])
    left = [i for i in range(len(printed)) if i not in good]
    batch = {left[k]: r for k, r in _pubmed_batch([printed[i] for i in left]).items()}
    out, asked = [], 0
    for i, c in enumerate(printed):
        base = dict(n=i + 1, text=c["text"], state="not found", note="", notices=[], diff=[])
        if i in good:
            out.append({**base, **_public(good[i]), "state": "verified"})
            continue
        r, near, note, known, bad = batch.get(i), None, "", None, wrong.get(i)
        if r:   # found on PubMed by year, volume and page: is it the printed work?
            s, d = judge(c, r)
            r, near = (r, None) if s == "verified" else (None, (r, d) if s == "differs" else None)
        unheard = (c["doi"] or "").lower() in silent
        if deadline is not None and time.time() > deadline:
            out.append({**base, **_public(r), "state": "verified"} if r else {**base, **_public(near[0]), "state": "differs", "diff": near[1]} if near else {**base, "state": "not checked", "later": True, "doi": c["doi"]})
            continue
        asked += 1
        if asked % 10 == 0:
            say(f"    {i + 1}/{len(printed)}")
        if c["doi"] and not bad and not unheard and not c.get("arxiv"):   # a DOI that Crossref does not have: of another registry, or of none
            known = registered(c["doi"])
            d = datacite(c["doi"]) if known else None
            if d and _doi_fits(c, d):
                r = r or d
            elif d:
                bad = dict(doi=c["doi"], title=d["title"])
            elif known is False:
                bad = dict(doi=c["doi"], title=None)
        if not r and c.get("arxiv"):
            k = next(iter(art.arxiv("id_list=" + c["arxiv"])), None)
            k = k and dict(title=k["title"], authors=[initials(a) for a in k["authors"]], journal="arXiv", year=k["year"], doi=k["doi"], pmid=None, archive="arXiv", type="preprint", notices=[])
            r = k if k and fuzz.partial_ratio(_flat(k["title"]), _flat(c["text"])) >= 90 else None
        if not r and not near and len(c["text"]) > 40 and not c.get("arxiv"):
            r, near = _search(c)
        if near and [d["field"] for d in near[1]] in (["year"], ["first author"]) and near[0].get("doi") and near[0].get("archive") == "Crossref":
            p = _issue_year(near[0]["doi"])   # the second archive: the entry may be right and one record wrong
            if p and near[1][0]["field"] == "year" and any(abs(int(near[1][0]["printed"]) - y) <= 1 for y in p["years"]):   # the printed year is that of the issue
                r, near, note = dict(near[0], year=p["year"], pmid=p["pmid"]), None, "year of the issue from PubMed: Crossref has the year it went online"
            elif p and near[1][0]["field"] == "first author" and p["authors"] and _alike(art.letters(c["author"]), _surname(p["authors"][0])):
                r, near, note = dict(near[0], authors=p["authors"], pmid=p["pmid"]), None, "first author as in PubMed: the record of Crossref has another one"
        if near and near[1][0]["field"] == "place":   # the cited edition is looked for by its volume and page
            v = art.verify(dict(c, doi=None), "")
            if v["state"] == "verified" and v.get("doi") and v["doi"].lower() != (near[0].get("doi") or "").lower():
                r, near = dict(title=v["title"], authors=v["authors"], journal=v["journal"], year=v["year"], volume=v["volume"], pages=v["pages"], doi=v["doi"], pmid=v["pmid"], archive=v["source"],
                               notices=[dict(kind="retraction", doi=None, source="archive")] if "RETRACTED" in v["note"] else []), None
        if not r and not near and re.search(r"arxiv|CoRR|Neural|Learning|Computational|ICLR|NIPS|ICML|CVPR", c["text"]):   # computer science: by title on arXiv
            t = next((x for x in re.split(r"(?<=[a-z?])[.?]\s+", re.sub(r"\bet al\.", "", c["text"]))[1:3] if len(x.split()) > 3), None)
            for k in art.arxiv("search_query=" + urllib.parse.quote('ti:"' + re.sub(r"[^\w\s-]", " ", t)[:150] + '"')) if t else []:
                k = dict(title=k["title"], authors=[initials(a) for a in k["authors"]], journal="arXiv", year=k["year"], doi=k["doi"], pmid=None, archive="arXiv", type="preprint", notices=[])
                if judge(c, k)[0] == "verified":
                    r, note = k, "" if "arxiv" in c["text"].lower() or "CoRR" in c["text"] else "arXiv version of the work"
                    break
        if r:
            row = {**base, **_public(r), "state": "verified", "note": note}
        elif near:
            row = {**base, **_public(near[0]), "state": "differs", "diff": near[1]}
        else:   # last, field by field in PubMed, arXiv and Crossref; the DOI was already asked above
            v = art.verify(dict(c, doi=None), "")
            row = dict(base, state=v["state"], note=v["note"])
            if v.get("title"):
                row.update(title=v["title"], authors=v["authors"], journal=v["journal"], year=v["year"], volume=v["volume"], pages=v["pages"], doi=v["doi"], pmid=v["pmid"], archive=v["source"])
            if "RETRACTED" in v["note"]:
                row["notices"] = [dict(kind="retraction", doi=None, source="archive")]
            if row["state"] == "verified" and row.get("title") and not _title_in(dict(title=row["title"]), c["text"]) and _title_differs(row["title"], c["text"]):
                row.update(state="differs", diff=[dict(field="title", printed=None, archive=row["title"])])
        found = row["state"] in ("verified", "differs", "probable") and bool(row.get("title"))
        if bad and not found:
            row.update(**(dict(state="wrong DOI", wrong_doi=bad) if bad["title"] else dict(no_doi=bad["doi"])))
        elif bad and not (row.get("doi") or "").lower().startswith(bad["doi"].lower()):   # a DOI that is the beginning of the right one was cut by the reading
            row.update(state="wrong DOI", wrong_doi=bad)
        elif known and not found:
            row.update(state="probable", doi=c["doi"], note="DOI registered outside Crossref and DataCite: details not compared")
        elif unheard and not found and row["state"] == "not found":
            row.update(state="try again", note="Crossref did not answer")
        out.append(row)
    first = {}
    for x in out:   # one work under two numbers of the same list
        k = (x.get("doi") or "").lower() or (_flat(x["title"])[:90] if x.get("title") else "")
        if k and k in first:
            x["twice"] = first[k]
        elif k:
            first[k] = x["n"]
    if partly:   # entries lost in the reading (a scan, a broken column): the publisher's list completes them
        have = {(x.get("doi") or "").lower() for x in out}
        for d, m in crossref([k["DOI"] for k in listed if k.get("DOI") and k["DOI"].lower() not in have][:len(listed) - len(out)]).items():
            out.append(dict(_public(record(m)), n=None, text="DOI " + d, state="verified", note="publisher's list, not read in the text", diff=[]))
    late = crossref([x["doi"] for x in out if x.get("doi") and x["state"] in ("verified", "differs", "probable", "wrong DOI") and x.get("archive") != "Crossref"])
    for x in out:   # found on PubMed: Crossref still knows about retractions, concerns and corrections
        m = late.get((x.get("doi") or "").lower())
        if m:
            x["notices"] = notices(m) or x.get("notices") or []
        x["notices"] = _confirmed(x.get("notices") or [])
    return out


# ---------------------------------------------------------------- files for Zotero and the like
def _names(a):
    """"Rossi MA" -> ("Rossi", "M. A.")"""
    p = a.rsplit(" ", 1)
    return (p[0], " ".join(x + "." for x in p[1])) if len(p) == 2 and re.fullmatch(r"[A-ZÀ-Ý]{1,4}", p[1]) else (a, "")


def export(works, stem):
    """stem.ris and stem.bib with the records an archive returned: the verified works, and those printed with a wrong DOI,
    year or first author, in the archive's form and with a note that says what was printed (w["remark"]). Each exported
    work gets its citation key in w["key"]. Returns how many."""
    ris, bib, keys = [], [], set()
    for w in works:
        if w.get("state", "verified") not in ("verified", "differs", "wrong DOI") or not w.get("title"):
            continue
        A = [_names(a) for a in w.get("authors") or []]
        kind = "GEN" if (w.get("journal") or "") == "arXiv" else "CHAP" if w.get("type") == "book-chapter" else "BOOK" if w.get("type") in ("book", "monograph") else "JOUR"
        first, _, last = str(w.get("pages") or "").partition("-")
        remark = w.get("remark") if w.get("state", "verified") != "verified" else None
        rows = [("TY", kind), *[("AU", f"{s}, {g}" if g else s) for s, g in A], ("TI", w["title"]), ("T2", w.get("journal")), ("PY", w.get("year")), ("VL", w.get("volume")), ("IS", w.get("issue")),
                ("SP", first), ("EP", last), ("DO", w.get("doi")), ("AN", w.get("pmid")), ("UR", f"https://doi.org/{w['doi']}" if w.get("doi") else None), ("N1", remark),
                ("KW", "RETRACTED" if any(n["kind"] == "retraction" for n in w.get("notices") or []) else None), ("ER", "")]
        ris.append("\n".join(f"{k}  - {v}" for k, v in rows if v or k == "ER") + "\n")
        key = art.letters((A[0][0] if A else "anonymous").split()[-1]) + str(w.get("year") or "") + next((x for x in re.findall(r"[a-z]{4,}", plain(w["title"]))), "")
        while key in keys:
            key += "a"
        keys.add(key)
        w["key"] = key
        f = [("title", "{" + w["title"] + "}"), ("author", " and ".join(f"{s}, {g}" if g else "{" + s + "}" for s, g in A)), ("journal", w.get("journal")), ("year", w.get("year")), ("volume", w.get("volume")),
             ("number", w.get("issue")), ("pages", str(w.get("pages") or "").replace("-", "--")), ("doi", w.get("doi")), ("pmid", w.get("pmid")), ("note", remark)]
        bib.append("@" + {"BOOK": "book", "GEN": "misc", "CHAP": "incollection"}.get(kind, "article") + "{" + key + ",\n" + ",\n".join(f"  {k} = {{{str(v).replace('&', chr(92) + '&')}}}" for k, v in f if v) + "\n}\n")
    for ext, rows in (("ris", ris), ("bib", bib)):
        with open(f"{stem}.{ext}", "w", encoding="utf-8") as h:
            h.write("\n".join(rows))
    return len(ris)
