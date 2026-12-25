"""Sources given by identifier or address. Only lawful open copies: Europe PMC full text, arXiv, the open copies OpenAlex lists,
the publisher's PDF when its licence is open, a public web page, a public video. No library proxy, no paywall tricks: what is not open is listed as missing."""
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request

import refs
from common import PY, clock
from lxml import etree

IDS = [("doi", re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)$", re.I)), ("pmid", re.compile(r"^(?:https?://pubmed\.ncbi\.nlm\.nih\.gov/|pmid:?\s*)(\d{4,9})/?$", re.I)),
       ("pmcid", re.compile(r"^(?:https?://(?:www\.ncbi\.nlm\.nih\.gov/pmc|pmc\.ncbi\.nlm\.nih\.gov)/articles/|pmcid:?\s*)?(PMC\d+)/?$", re.I)),
       ("arxiv", re.compile(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?$", re.I))]
AGENT = {"User-Agent": "Mozilla/5.0 (Macintosh; Apple Silicon Mac OS X) research-sources/1.1"}
# sites of recordings: a link to them is a video or an audio, never a page to read
VIDEO_SITES = ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com", "twitch.tv", "tiktok.com", "loom.com", "ted.com", "rumble.com", "odysee.com", "bilibili.com", "streamable.com", "wistia.com",
               "vk.com", "ok.ru", "soundcloud.com", "mixcloud.com", "podcasts.apple.com", "raiplay.it", "raiplaysound.it", "panopto.com", "panopto.eu", "kaltura.com", "fb.watch")
REFUSES = ("europepmc.org/articles", "europepmc.org/abstract", "ncbi.nlm.nih.gov/pmc/", "pmc.ncbi.nlm.nih.gov/")   # pages that turn scripts away: they are not asked
FILES = {".docx", ".pptx", ".xlsx", ".doc", ".ppt", ".xls", ".odt", ".ods", ".odp", ".rtf", ".epub", ".csv", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}   # documents a link can lead to


def identifier(s):
    """("doi", "10...") or None"""
    return next(((k, m[1]) for k, rx in IDS for m in [rx.match(s.strip())] if m), None)


def get(url, limit=200_000_000, wait=25):
    """(bytes, content type, final address) or (None, reason, url)"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=wait) as r:
            return r.read(limit), r.headers.get_content_type(), r.geturl()
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:160], url


# ---------------------------------------------------------------- Europe PMC full text (JATS XML) -> Markdown
def _inline(e, skip=("fig", "table-wrap", "table-wrap-group", "disp-quote", "list", "ack", "fig-group")):
    """Text of an element with emphasis, superscripts and formulas readable."""
    t = e.text or ""
    for c in e:
        tag = etree.QName(c).localname if isinstance(c.tag, str) else ""
        if not tag or tag in skip or tag == "break":
            t += (" " if tag == "break" else "") + (c.tail or "")
            continue
        x = _inline(c, skip)
        if tag == "italic" and x.strip():
            x = f"*{x.strip()}*" if x == x.strip() else x
        elif tag == "bold" and x.strip():
            x = f"**{x.strip()}**" if x == x.strip() else x
        elif tag == "sup" and x.strip():
            x = x if c.find(".//xref") is not None and "[" in x else f"^{x.strip()}^" if not x.strip().startswith("^") else x
        elif tag == "sub" and x.strip():
            x = f"~{x.strip()}~"
        elif tag == "xref" and c.get("ref-type") == "bibr":
            x = "[" + x.strip().strip("[]^") + "]" if x.strip() and "[" not in (e.text or "")[-1:] else x
        elif tag in ("tex-math",):
            x = " $" + re.sub(r"\\documentclass.*?\\begin\{document\}|\\end\{document\}", "", x, flags=re.S).strip().strip("$") + "$ "
        elif tag in ("math", "alternatives") and c.find(".//{*}tex-math") is not None and tag == "math":
            x = ""
        t += x + (c.tail or "")
    return t


_bare = lambda t: re.sub(r"\*{2,}|(?<!\w)\*(?=\w)|(?<=[\w.,;:)])\*(?!\w)", "", t)   # emphasis inside a table cell only breaks the words
_one = lambda e: re.sub(r"\s+", " ", _inline(e)).strip() if e is not None else ""


def _table(t):
    """Rows with spans repeated in every cell they cover: no value loses its heading."""
    grid = {}
    rows = t.findall(".//tr")
    for i, r in enumerate(rows):
        j = 0
        for c in [c for c in r if isinstance(c.tag, str) and etree.QName(c).localname in ("td", "th")]:
            while (i, j) in grid:
                j += 1
            x = _bare(re.sub(r"\s+", " ", _inline(c, ()))).strip().replace("|", "\\|")
            for a in range(int(c.get("rowspan") or 1)):
                for b in range(int(c.get("colspan") or 1)):
                    grid[(i + a, j + b)] = x
    if not grid:
        return ""
    w = max(j for _, j in grid) + 1
    out = ["| " + " | ".join(grid.get((i, j), "") for j in range(w)) + " |" for i in range(len(rows))]
    return "\n".join(out[:1] + ["|" + "---|" * w] + out[1:])


def _body(e, level, out):
    for c in e:
        if not isinstance(c.tag, str):
            continue
        tag = etree.QName(c).localname
        if tag == "ref-list" or tag == "sec" and c.get("sec-type") in ("ref-list", "fn-group"):
            continue   # the list of references is written once, at the end
        if tag == "sec":
            if _one(c.find("title")):
                out.append("#" * min(level, 6) + " " + _one(c.find("title")))
            _body(c, level + 1, out)
        elif tag == "p":
            if _one(c):
                out.append(_one(c))
            _body([x for x in c if isinstance(x.tag, str) and etree.QName(x).localname in ("fig", "table-wrap", "list", "disp-quote", "fig-group")], level, out)
        elif tag == "list":
            out.append("\n".join("- " + re.sub(r"\s+", " ", " ".join(_inline(p) for p in i.findall("p")) or _inline(i)).strip() for i in c.findall("list-item")))
        elif tag in ("fig-group", "table-wrap-group", "disp-quote", "boxed-text", "app"):
            if tag == "app" and _one(c.find("title")):
                out.append("#" * min(level, 6) + " " + _one(c.find("title")))
            _body(c, level, out)
        elif tag == "fig":
            out.append(f"**{_one(c.find('label')) or 'Figure'}** " + " ".join(_one(x) for x in c.findall("caption/*")))
        elif tag == "table-wrap":
            out.append(f"**{_one(c.find('label')) or 'Table'}** " + " ".join(_one(x) for x in c.findall("caption/*")))
            for t in c.findall(".//table"):
                out.append(_table(t))
            foot = " ".join(_one(p) for p in c.findall("table-wrap-foot//p"))
            if foot:
                out.append(foot)
        elif tag == "disp-formula":
            out.append(_one(c))


def jats(xml):
    """Markdown of a full-text article, or "" when the record has no body."""
    root = etree.fromstring(xml, etree.XMLParser(recover=True, resolve_entities=False, no_network=True))
    art = root if etree.QName(root).localname == "article" else root.find(".//article")
    if art is None or art.find("body") is None:
        return ""
    m = art.find("front/article-meta")
    doi = next((x.text for x in m.findall("article-id") if x.get("pub-id-type") == "doi"), None)
    names = [" ".join(filter(None, (_one(n.find("given-names")), _one(n.find("surname"))))) for g in m.findall("contrib-group") if "editor" not in (g.get("content-type") or "") for c in g.findall("contrib") if c.get("contrib-type", "author") == "author" for n in c.findall("name")[:1]]
    y = m.find("pub-date/year")
    out = ["# " + _one(m.find("title-group/article-title")), ", ".join(names), " ".join(filter(None, (_one(art.find("front/journal-meta//journal-title")), y.text if y is not None else "", f"doi:{doi}" if doi else "")))]
    for a in m.findall("abstract"):
        out.append("## " + (_one(a.find("title")) or "Abstract"))
        _body([x for x in a if etree.QName(x).localname != "title"] if len(a) else [], 3, out)
    _body(art.find("body"), 2, out)
    for s in art.findall("back/app-group"):
        _body(s, 2, out)
    if art.find(".//ref-list") is not None:
        entries = []
        for r in art.findall(".//ref-list//ref"):
            c = next((x for x in r if isinstance(x.tag, str) and etree.QName(x).localname in ("element-citation", "mixed-citation", "citation", "citation-alternatives")), None)
            if c is None:
                continue
            if etree.QName(c).localname == "citation-alternatives":
                c = c[0]
            ids = {x.get("pub-id-type"): (x.text or "").strip() for x in c.findall(".//pub-id")}
            for x in c.findall(".//ext-link"):
                ids.setdefault(x.get("ext-link-type"), (x.get("{http://www.w3.org/1999/xlink}href") or "").strip())
            if c.find("article-title") is not None and c.find(".//surname") is not None and etree.QName(c).localname != "mixed-citation":
                au = ", ".join(" ".join(filter(None, (_one(n.find("surname")), re.sub(r"[^A-Z]", "", _one(n.find("given-names")))))) for n in c.findall(".//name"))
                t = f"{au}. {_one(c.find('article-title')).rstrip('.')}. {_one(c.find('source'))}. {_one(c.find('year'))};{_one(c.find('volume'))}:{_one(c.find('fpage'))}"
                t += f"-{_one(c.find('lpage'))}" if _one(c.find("lpage")) else ""
            else:
                for x in c.findall(".//pub-id") + c.findall(".//ext-link"):
                    x.text = ""
                t = _one(c)
                if refs.DOI.search(t):
                    ids.pop("doi", None)
            entries.append(re.sub(r"\s+([.,;])", r"\1", t).rstrip(" .") + "." + (f" doi:{ids['doi']}" if ids.get("doi") else "") + (f" PMID: {ids['pmid']}" if ids.get("pmid") else ""))
        if entries:
            out += ["## References", "\n".join(f"{i}. {t}" for i, t in enumerate(entries, 1))]
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(x for x in out if x.strip())) + "\n"


def paper(kind, ident, folder):
    """{ok, text and/or file, origin, record, note} for a DOI, PMID, PMCID or arXiv number. The text is the publisher's own
    (Europe PMC), when it is open; an open PDF comes with it for the page numbers, or alone when there is no such text."""
    os.makedirs(folder, exist_ok=True)
    if kind == "arxiv":
        b, typ, _ = get(f"https://arxiv.org/pdf/{ident}")
        if not b or b[:5] != b"%PDF-":
            return dict(ok=False, note=f"arXiv {ident}: {typ}")
        p = os.path.join(folder, f"arXiv_{ident}.pdf")
        with open(p, "wb") as f:
            f.write(b)
        r = next(iter(refs.art.arxiv("id_list=" + ident.split("v")[0])), None)
        rec = dict(title=r["title"], authors=[refs.initials(a) for a in r["authors"]], journal="arXiv", short="arXiv", year=r["year"], volume=None, issue=None, pages=None, doi=r["doi"], pmid=None, type="preprint", notices=[], archive="arXiv", sure="doi") if r else None
        return dict(ok=True, file=p, origin=f"arXiv {ident}", record=rec, title=(rec or {}).get("title"))
    q = {"doi": f'DOI:"{ident}"', "pmid": f"EXT_ID:{ident} AND SRC:MED", "pmcid": f"PMCID:{ident.upper()}"}[kind]
    b, why, _ = get("https://www.ebi.ac.uk/europepmc/webservices/rest/search?format=json&resultType=lite&query=" + urllib.parse.quote(q))
    silent = not b
    hit = (json.loads(b)["resultList"]["result"] or [{}])[0] if b else {}
    doi = ident if kind == "doi" else hit.get("doi")
    rec = refs.crossref([doi]).get((doi or "").lower()) if doi else None
    base = dict(doi=doi, record=dict(refs.record(rec), sure="doi", _refs=rec.get("reference") or []) if rec else None,
                title=hit.get("title") or ((rec.get("title") or [""])[0] if rec else ""), pmid=hit.get("pmid"))
    md = ""
    if hit.get("pmcid"):
        for wait in (25, 50):
            x, why, _ = get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{hit['pmcid']}/fullTextXML", wait=wait)
            if x or "404" in why:
                break
        silent = silent or not x and "404" not in why
        md = jats(x) if x else ""
    pdf, where = open_pdf(doi, rec, folder) if doi else (None, None)
    if md:
        return dict(base, ok=True, text=md, origin=f"Europe PMC {hit['pmcid']}" + (f"; {where}" if pdf else ""), **(dict(file=pdf) if pdf else {}))
    if pdf:
        return dict(base, ok=True, file=pdf, origin=where)
    if silent:
        return dict(base, ok=False, note="Europe PMC did not answer: run the same command again later")
    return dict(base, ok=False, note="no open copy found" if hit or rec else f"{kind} {ident}: not found in the archives")


# ---------------------------------------------------------------- web pages and videos
def video_site(url):
    """Is this the address of a site of recordings, where the page itself has nothing to read?"""
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(h == s or h.endswith("." + s) for s in VIDEO_SITES)


def open_pdf(doi, rec, folder):
    """An open copy of a paper as PDF, saved in folder: (path, where it comes from) or (None, None). Only copies that an
    index lists as open, or that the publisher gives under an open licence; a site that turns scripts away is not asked."""
    urls = []
    b, _, _ = get("https://api.openalex.org/works/doi:" + urllib.parse.quote(doi) + "?select=best_oa_location,locations")
    try:
        w = json.loads(b) if b else {}
    except ValueError:
        w = {}
    for loc in [w.get("best_oa_location") or {}] + (w.get("locations") or []):
        if loc.get("is_oa") and loc.get("pdf_url"):
            urls.append((loc["pdf_url"], "open copy listed by OpenAlex"))
    if rec and any("creativecommons.org" in (x.get("URL") or "") for x in rec.get("license") or []):
        urls += [(x["URL"], "publisher's PDF under an open licence") for x in rec.get("link") or [] if x.get("content-type") == "application/pdf" and x.get("URL")]
    first = {}
    for u, origin in urls:
        first.setdefault(u, origin)
    for u, origin in list(first.items())[:5]:
        if any(x in u for x in REFUSES):
            continue
        b, _, _ = get(u)
        if b and b[:5] == b"%PDF-":
            p = os.path.join(folder, re.sub(r"[^\w.-]+", "_", doi) + ".pdf")
            with open(p, "wb") as f:
                f.write(b)
            return p, origin
    return None, None


def is_video(url):
    r = subprocess.run([PY, "-c", "import sys,yt_dlp.extractor as e\nprint(any(x.suitable(sys.argv[1]) and x.IE_NAME!='generic' for x in e.gen_extractors()))", url], capture_output=True, text=True)
    return r.stdout.strip() == "True"


def video(url, folder):
    """{ok, file, title, author, date, seconds}: the video is saved for the local reading."""
    os.makedirs(folder, exist_ok=True)
    ff = subprocess.run([PY, "-c", "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())"], capture_output=True, text=True).stdout.strip()
    r = subprocess.run([PY, "-m", "yt_dlp", "--no-playlist", "-S", "res:1080", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "--ffmpeg-location", ff,
                        "--write-info-json", "-o", os.path.join(folder, "video.%(ext)s"), url], capture_output=True, text=True)
    f = next((os.path.join(folder, x) for x in sorted(os.listdir(folder)) if x.startswith("video.") and not x.endswith((".json", ".part"))), None)
    if not f:
        return dict(ok=False, note=(r.stderr.strip().splitlines() or ["download failed"])[-1][:200])
    i = json.load(open(os.path.join(folder, "video.info.json"))) if os.path.exists(os.path.join(folder, "video.info.json")) else {}
    d = i.get("upload_date") or ""
    # the subtitles published with the video, as a second reading of the voice: those a person made, in the language spoken when
    # the site says it; the site's automatic ones only in that language (in another one they are a machine's translation)
    lang, kinds = (i.get("language") or "")[:2].lower(), {}
    for k in i.get("subtitles") or {}:
        if k != "live_chat" and (not lang or k.lower().startswith(lang)) and len(kinds) < 4:
            kinds[k] = "site"
    if lang and not kinds:
        kinds = {k: "machine" for k in [next((x for x in (lang + "-orig", lang) if x in (i.get("automatic_captions") or {})), None)] if k}
    if kinds:
        try:
            subprocess.run([PY, "-m", "yt_dlp", "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-format", "vtt", "--sub-langs", ",".join(kinds),
                            "-o", os.path.join(folder, "video.%(ext)s"), url], capture_output=True, text=True, timeout=120)
            with open(os.path.join(folder, "video.captions.json"), "w", encoding="utf-8") as h:
                json.dump(kinds, h)
        except (OSError, subprocess.SubprocessError):
            pass
    return dict(ok=True, file=f, title=i.get("title"), author=i.get("channel") or i.get("uploader"), date=f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None, length=clock(i.get("duration") or 0))


def page(url, folder):
    """A web address: a PDF or another document is saved, a page becomes Markdown (main text only)."""
    os.makedirs(folder, exist_ok=True)
    b, typ, final = get(url)
    if not b:
        return dict(ok=False, note=typ)
    ext = os.path.splitext(urllib.parse.urlparse(final).path)[1].lower()
    if b[:5] == b"%PDF-" or ext in FILES and not re.match(rb"\s*<(?:!doctype|html)", b[:200], re.I):
        ext = ".pdf" if b[:5] == b"%PDF-" else ext
        p = os.path.join(folder, re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(urllib.parse.urlparse(final).path))[0])[:80] or "document") + ext
        with open(p, "wb") as f:
            f.write(b)
        return dict(ok=True, file=p, origin=final)
    import trafilatura
    md = trafilatura.extract(b, url=final, output_format="markdown", include_tables=True, include_links=False, favor_recall=True)
    if not md or len(md.split()) < 40:
        return dict(ok=False, note="the page has no readable text (it may need a sign-in or be built by scripts): save it as PDF")
    m = trafilatura.extract_metadata(b)
    title = (m.title if m else None) or final
    return dict(ok=True, text=(f"# {title}\n\n" if not md.lstrip().startswith("# ") else "") + f"<!-- {final} -->\n\n{md}\n", title=title, author=m.author if m else None, origin=final)
