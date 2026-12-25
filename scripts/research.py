#!/usr/bin/env python3
"""Research sources of every kind -> one folder of checked Markdown that can be searched and cited by page or minute.

  research.py inspect SOURCE...                       what each source is, OCR needed, time; converts nothing
  research.py read FOLDER SOURCE... [options]         add sources to a folder (run again to resume or add more)
  research.py find FOLDER "words" [-n 10]             passages, with source and page or minute
  research.py quotes FOLDER "sentence"|DRAFT.md       are these quotations really in the sources?
  research.py look FOLDER S01 p5 | "slide 3" | 12:30  picture of that page, slide or moment: to check the text by eye
  research.py rebuild FOLDER                          index, bibliography and checks again, after editing the texts
  research.py status FOLDER                           progress of a detached run

SOURCE: PDF, scan, photo, Word, PowerPoint, Excel, EPUB, audio, video, a folder of them, a DOI, PMID, PMCID or arXiv number,
a link to a video, a PDF or a web page. Texts, images and voices are read on this Mac; the network is used for links and
identifiers, and for the titles and names of a bibliography (never with --offline, nor for a text that looks like a patient's)."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(os.path.dirname(HERE), "video", ".venv", "bin", "python")
if os.path.abspath(sys.prefix) != os.path.dirname(os.path.dirname(VENV)):   # started with the system Python: use the skill's own
    if not os.path.exists(VENV):
        sys.exit("The skill's environment is missing: run install.command in the skill folder.")
    os.execv(VENV, [VENV, os.path.abspath(__file__), *sys.argv[1:]])
sys.path.insert(0, HERE)
import fetch  # noqa: E402
import legacy  # noqa: E402
import numbers_check  # noqa: E402
import output  # noqa: E402
import passages as ps  # noqa: E402
import refs  # noqa: E402
import speech  # noqa: E402
from common import DOCUMENTS, PY, VIDEO, L, clock, load, patient_hints, save, slug, system_language  # noqa: E402

DOC = {".pdf", ".png", ".jpg", ".jpeg", ".heic", ".heif", ".tif", ".tiff", ".webp", ".bmp", ".gif", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".ods", ".odp", ".rtf", ".epub", ".csv", ".html", ".htm"}
AUDIO = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".aiff", ".aif", ".wma", ".amr", ".caf"}
MOVIE = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".mpg", ".mpeg", ".wmv", ".3gp", ".mts"}
PLAIN = {".md", ".txt"}
say = lambda *a: print(*a, flush=True)


def expand(items):
    """[(kind, value)] each once. kind: document, audio, movie, plain, doi, pmid, pmcid, arxiv, url, unknown"""
    out = []
    for x in items:
        p = os.path.expanduser(x)
        ident = fetch.identifier(x)
        if os.path.isdir(p):
            for d, subs, fs in os.walk(p):
                subs[:] = sorted(s for s in subs if not s.startswith((".", "_")))
                out += [y for f in sorted(fs) if not f.startswith((".", "~$")) for y in expand([os.path.join(d, f)]) if y[0] != "unknown"]
        elif os.path.isfile(p):
            e = os.path.splitext(p)[1].lower()
            out.append(("document" if e in DOC else "audio" if e in AUDIO else "movie" if e in MOVIE else "plain" if e in PLAIN else "unknown", os.path.abspath(p)))
        elif ident:
            out.append(ident)
        elif re.match(r"https?://", x):
            out.append(("url", x))
        else:
            out.append(("unknown", x))
    return list(dict.fromkeys(out))


def seconds(f):
    """Length and shape of a recording: (seconds, vertical?)"""
    t = subprocess.run([ffmpeg(), "-hide_banner", "-i", f], capture_output=True, text=True).stderr
    d, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t), re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", t)
    rot = re.search(r"rotation of (-?\d+)", t)
    w, h = (int(s[1]), int(s[2])) if s else (0, 0)
    if rot and abs(int(rot[1])) in (90, 270):
        w, h = h, w
    return (int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else 0), h > w


def ffmpeg():
    if not hasattr(ffmpeg, "exe"):
        import imageio_ffmpeg
        ffmpeg.exe = imageio_ffmpeg.get_ffmpeg_exe()
    return ffmpeg.exe


def finished(lines):
    """A run is over when it has written the index: a lecture alone also says "Pronto" for its own folder."""
    return any(x.startswith(("Pronto:", "Ready:")) and "INDEX.md" in x for x in lines)


def target(text):
    """("page", 5), ("slide", 3), ("time", seconds) or None, from "p5", "pag. 5", "slide 3", "12:30"."""
    t = text.strip().lower()
    m = re.fullmatch(r"(?:p|pp|pag|page|pagina)?\.?\s*(\d+)", t)
    if m:
        return "page", int(m[1])
    m = re.fullmatch(r"slide\s*(\d+)", t)
    if m:
        return "slide", int(m[1])
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", t)
    return ("time", int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])) if m else None


def pdf_pages(f):
    """{page: text} of the text layer of a PDF; {} when poppler is missing or the file does not open."""
    try:
        p = subprocess.run([shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext", "-enc", "UTF-8", f, "-"], capture_output=True, text=True)
    except OSError:
        return {}
    return {str(i): t for i, t in enumerate(p.stdout.split("\f"), 1) if len(t.split()) >= 10}


def look(F, sid, what, dpi=130):
    """A picture of a page, of a slide or of a moment of a recording, to check by eye what the text says. Prints its path."""
    s, t = next((x for x in F.reg if x["id"].lower() == sid.lower()), None), target(what)
    if not s or not t:
        return say(L("Uso: look CARTELLA S01 p5 | look CARTELLA S02 \"slide 3\" | look CARTELLA S02 12:30", "Usage: look FOLDER S01 p5 | look FOLDER S02 \"slide 3\" | look FOLDER S02 12:30"))
    (kind, n), f, out, p = t, s.get("file") or "", os.path.join(F.work, "look"), ""
    ext = os.path.splitext(f)[1].lower()
    os.makedirs(out, exist_ok=True)
    if kind == "slide":
        p = F.at(s, f"slide/slide_{n:02d}.png")
    elif kind == "time" and ext in MOVIE and os.path.exists(f):
        p = f"{out}/{s['id']}_{clock(n).replace(':', '-')}.jpg"
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-ss", str(n), "-i", f, "-frames:v", "1", "-vf", "scale='min(1600,iw)':-2", "-q:v", "2", p])
    elif kind == "page" and ext == ".pdf" and os.path.exists(f):
        p = f"{out}/{s['id']}_p{n}.png"
        try:
            subprocess.run([shutil.which("pdftoppm") or "/opt/homebrew/bin/pdftoppm", "-f", str(n), "-l", str(n), "-r", str(dpi), "-png", "-singlefile", f, p[:-4]], capture_output=True)
        except OSError:
            pass
    elif kind == "page" and n == 1 and ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp") and os.path.exists(f):
        p = f
    say(p if p and os.path.exists(p) else L("Nessuna immagine per questo punto: la fonte non ha pagine o riprese, il numero è fuori dal documento, oppure il file originale non è più dov'era.",
                                            "No picture for this place: the source has no pages or footage, the number is outside the document, or the original file is no longer where it was."))


def inspect(items):
    X, docs = expand(items), []
    for k, v in X:
        if k == "document":
            docs.append(v)
        elif k in ("audio", "movie"):
            s, vertical = seconds(v)
            speechy = k == "audio" or vertical or s < 180
            say(json.dumps(dict(file=os.path.basename(v), kind=k, length=clock(s), as_=L("solo parlato", "speech only") if speechy else L("lezione con slide", "lecture with slides"), estimate_seconds=round(20 + s * (.31 if speechy else .5))), ensure_ascii=False))
        else:
            say(json.dumps(dict(source=v, kind=k), ensure_ascii=False))
    if docs:
        subprocess.run(["/usr/bin/python3", DOCUMENTS, *docs, "--analyze"])


# ---------------------------------------------------------------- reading
class Folder:
    def __init__(self, path):
        self.path = os.path.abspath(os.path.expanduser(path))
        self.work = os.path.join(self.path, "_work")
        self.reg = load(self.work + "/sources.json", [])
        for s in self.reg:   # work files of versions 1.0 and 1.1, under their Italian names
            if s.get("folder"):
                legacy.upgrade(self.at(s))

    def save(self):
        save(self.work + "/sources.json", self.reg)

    def new(self, key, title, **kw):
        """The entry of a source; an earlier failed one with the same key is reused."""
        s = next((s for s in self.reg if s["key"] == key), None)
        if s is None:
            n = 1 + max([int(x["id"][1:]) for x in self.reg] or [0])
            s = dict(id=f"S{n:02d}", key=key)
            self.reg.append(s)
        s.update(title=title, added=time.strftime("%Y-%m-%d %H:%M"), **kw)
        s["folder"] = s.get("folder") or f"sources/{s['id']}-{slug(title)}"
        os.makedirs(os.path.join(self.path, s["folder"]), exist_ok=True)
        return s

    def at(self, s, name=""):
        return os.path.join(self.path, s["folder"], name)

    def done(self, key):
        return any(s["key"] == key and s["state"] in ("ok", "partial") for s in self.reg)


def filekey(f):
    h = hashlib.sha256()
    with open(f, "rb") as r:
        for b in iter(lambda: r.read(1 << 20), b""):
            h.update(b)
    return "file:" + h.hexdigest()[:20]


def documents(F, files, a):
    """[(path, extra fields)] through the documents engine, a few at a time: models loaded once, progress saved often."""
    if not files:
        return
    os.makedirs(F.work, exist_ok=True)
    r = subprocess.run(["/usr/bin/python3", DOCUMENTS, *[f for f, _ in files], "--analyze"], capture_output=True, text=True).stdout.splitlines()
    info = [json.loads(x) for x in r if x.startswith("{")]
    info = info if len(info) == len(files) else [{} for _ in files]
    todo = []
    for (f, extra), i in zip(files, info):
        scan = bool(not i or i.get("ocr_pages") or i.get("existing_ocr_pages") or i.get("protected") or i.get("error"))
        level = a.level if scan or a.level != "fast" else "accurate"   # "fast" is for scans: a PDF with its own text keeps the better converter
        todo.append((f, extra, level, (i.get("estimate_seconds") or {}).get(level) or 0))
    alone = bool(os.environ.get("RS_UNATTENDED"))   # nobody is there to type a password
    while todo:
        batch, names, level = [], set(), todo[0][2]
        for x in list(todo):   # one level a round; same-named files in different rounds; long readings in short rounds
            stem = os.path.splitext(os.path.basename(x[0]))[0]
            if x[2] == level and len(batch) < 6 and stem not in names and (not batch or sum(y[3] for y in batch) + x[3] <= 600):
                batch.append(x)
                names.add(stem)
                todo.remove(x)
        wait = sum(x[3] for x in batch)
        tmp = tempfile.mkdtemp(prefix="research-", dir=F.work)
        try:
            say(f"[{L('documenti', 'documents')}] " + ", ".join(os.path.basename(x[0]) for x in batch) + (f" (≈ {clock(wait)})" if wait > 45 else ""))
            r = subprocess.run(["/usr/bin/python3", DOCUMENTS, *[x[0] for x in batch], "--outdir", tmp, "--page-texts", tmp + "/pages.json", "--level", level, "--mode", a.mode],
                               stderr=subprocess.PIPE, text=True, env=dict(os.environ, **({"CONVERT_NO_DIALOG": "1"} if alone else {})))
            texts = load(tmp + "/pages.json", {})
            for f, extra, _, _ in batch:
                name = os.path.basename(f)
                stem = os.path.splitext(name)[0]
                note = next((m[1] for ln in reversed(r.stderr.splitlines()) for m in [re.search(r"(?:^|\s)" + re.escape(name) + r": (.*)", ln)] if m), "")
                if alone and "password" in note.lower():
                    note += L(". Per aprirlo: rilancia `read` su questo file senza --detach e digita la password nella finestra del Mac", ". To open it: run `read` on this file again without --detach and type the password in the dialog on the Mac")
                s = F.new(extra.pop("key", None) or filekey(f), extra.pop("title", None) or stem, kind="document", input=extra.pop("input", f), file=f, level=level, note=note, **extra)
                src = os.path.join(tmp, stem + ".md")
                if not os.path.exists(src):
                    s["state"] = "failed"
                    F.save()
                    say(f"  {s['id']} {name}: {note or 'failed'}")
                    continue
                shutil.move(src, F.at(s, "text.md"))
                if f.startswith(F.work):   # a downloaded file is kept beside its text
                    s["file"] = F.at(s, os.path.basename(f))
                    shutil.copy(f, s["file"])
                for d in os.listdir(tmp):   # figures of this document (whole, or of a stretch of pages)
                    if d.startswith(stem) and re.fullmatch(r"(?:_p[\d,\- ]+)?_figure", d[len(stem):]):
                        shutil.rmtree(F.at(s, d), ignore_errors=True)
                        shutil.move(os.path.join(tmp, d), F.at(s, d))
                pages = pdf_pages(f) if f.lower().endswith(".pdf") else {}
                pages.update(texts.get(f) or {})   # pages read by OCR
                save(f"{F.work}/{s['id']}_pages.json", pages)
                s.update(state="partial" if re.search(r"truncated|salvage|conversion failed", note, re.I) else "ok", text="text.md")
                F.save()
                say(f"  {s['id']} {name}: {note}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def media(F, f, a, **kw):
    """A lecture (slides + voice) through the video engine, or only the voice."""
    s, vertical = seconds(f)
    lecture = a.media == "lecture" or a.media == "auto" and os.path.splitext(f)[1].lower() not in AUDIO and not vertical and s >= 180
    e = F.new(kw.pop("key", None) or filekey(f), kw.pop("title", None) or os.path.splitext(os.path.basename(f))[0], kind="lecture" if lecture else "speech", input=kw.pop("input", f), file=f, note="", **kw)
    e["length"] = clock(s)
    if f.startswith(F.work):   # a downloaded recording is kept beside its text, with the subtitles that came with it
        for x in os.listdir(os.path.dirname(f)):
            if x.startswith(os.path.splitext(os.path.basename(f))[0] + ".") and x.lower().endswith((".vtt", ".srt", ".captions.json")):
                shutil.move(os.path.join(os.path.dirname(f), x), F.at(e, x))
        shutil.move(f, F.at(e, os.path.basename(f)))
        f = e["file"] = F.at(e, os.path.basename(f))
    F.save()
    say(f"[{'video' if lecture else L('parlato', 'speech')}] {e['id']} {e['title']} ({clock(s)})")
    lang = ["--language", a.language] if a.language else []
    if lecture:
        r = subprocess.run([PY, os.path.join(VIDEO, "convert_video.py"), f, "--out", F.at(e), "--title", e["title"], *lang, *(["--offline"] if a.offline else [])])
        d = load(F.at(e, "_work/lecture.json"), {})
        if r.returncode == 0 and d.get("slide"):
            e.update(state="ok", text="lecture.md", note=f"{len(d['slide'])} slide")
            more = speech.compared(load(F.at(e, "_work/transcript.json"), dict(segments=[])), f)
            if more:   # subtitles beside the video: a second reading of the voice
                with open(F.at(e, "lecture.md"), "a", encoding="utf-8") as h:
                    h.write("\n## " + L("Sottotitoli e voce", "Subtitles and voice") + "\n\n" + "\n\n".join(more) + "\n")
        elif os.path.exists(F.at(e, "_work/transcript.json")):   # no slides, or a step failed: the voice is kept
            e.update(kind="speech", note=L("nessuna slide riconosciuta: solo il parlato", "no slides recognised: speech only"))
            lecture = False
        else:
            e.update(state="failed", note=L("lettura non riuscita", "reading failed"))
    if not lecture and e.get("state") != "failed":
        ok, note = speech.read(f, F.at(e), e, a.language, a.voices)
        e.update(state="ok" if ok else "failed", text="text.md", note=(e["note"] + "; " if e["note"] else "") + note)
    F.save()


def read(a):
    F, files, doing = Folder(a.folder), [], set()
    for k, v in expand(a.sources):
        key = filekey(v) if os.path.isfile(v) else f"{k}:{v}"
        if F.done(key) and not a.again:
            say(f"{L('già presente', 'already there')}: {v}")
            continue
        if key in doing:   # the same content under another name
            say(f"{L('uguale a un altro file dato', 'the same as another file given')}: {v}")
            continue
        doing.add(key)
        if k == "unknown":
            say(f"{L('fonte non riconosciuta', 'source not recognised')}: {v}")
        elif k == "document":
            files.append((v, dict(key=key)))
        elif k in ("audio", "movie"):
            media(F, v, a, key=key)
        elif k == "plain":
            s = F.new(key, os.path.splitext(os.path.basename(v))[0], kind="document", input=v, file=v, state="ok", text="text.md", note=L("testo già pronto", "text used as it is"))
            shutil.copy(v, F.at(s, "text.md"))
            F.save()
        elif a.offline:
            say(f"--offline: {v} " + L("saltato", "skipped"))
        elif k in ("doi", "pmid", "pmcid", "arxiv"):
            tmp = F.work + "/download/" + slug(v)
            r = fetch.paper(k, v, tmp)
            rec = r.get("record")
            title = (rec or {}).get("title") or r.get("title") or v
            if r.get("file") and not r.get("text"):
                files.append((r["file"], dict(key=key, input=v, title=title if title != v else None, origin=r["origin"], record=rec)))
                continue
            s = F.new(key, title, kind="document", input=v, origin=r.get("origin"), record=rec, doi=r.get("doi"), state="ok" if r["ok"] else "missing", text="text.md" if r["ok"] else None, note=r.get("note", ""))
            if r["ok"]:   # the publisher's own text; with an open PDF, its pages give the places and `look` shows them
                with open(F.at(s, "text.md"), "w", encoding="utf-8") as h:
                    h.write(r["text"])
                if r.get("file"):
                    s["file"] = F.at(s, os.path.basename(r["file"]))
                    shutil.copy(r["file"], s["file"])
                    save(f"{F.work}/{s['id']}_pages.json", pdf_pages(s["file"]))
                s["note"] = L("testo dell'editore; pagine dal PDF aperto", "publisher's text; pages from the open PDF") if r.get("file") else L("testo dell'editore, senza numeri di pagina: nessun PDF aperto trovato", "publisher's text, without page numbers: no open PDF found")
            else:
                shutil.rmtree(F.at(s), ignore_errors=True)
            F.save()
            say(f"  {s['id']} {v}: {r.get('origin') or r.get('note')}")
        else:
            tmp = F.work + "/download/" + slug(v)
            ext = os.path.splitext(urllib.parse.urlparse(v).path)[1].lower()
            recording = a.media != "auto" or ext in AUDIO | MOVIE or fetch.video_site(v)   # asked as a recording, or a site of videos
            r = fetch.video(v, tmp) if recording else fetch.page(v, tmp)
            if not r["ok"] and not recording and fetch.is_video(v):   # nothing to read there: the page may be only a player
                r2 = fetch.video(v, tmp)
                r = r2 if r2["ok"] else r
            extra = {x: r.get(x) for x in ("author", "date") if r.get(x)}
            if not r["ok"]:
                F.new(key, v, kind="web", input=v, state="missing", note=r["note"], text=None)
                F.save()
                say(f"  {v}: {r['note']}")
            elif r.get("text"):
                also = fetch.is_video(v)
                s = F.new(key, r["title"], kind="web", input=v, state="ok", text="text.md", note=L("letta il ", "read on ") + time.strftime("%Y-%m-%d"), **extra)
                with open(F.at(s, "text.md"), "w", encoding="utf-8") as h:
                    h.write(r["text"])
                F.save()
                say(f"  {s['id']} {v}: {L('pagina letta come testo', 'page read as text')}" + (L(" (se volevi il video che contiene: aggiungi --media lecture, o --media speech per la sola voce)", " (if you wanted the video in it: add --media lecture, or --media speech for the voice alone)") if also else ""))
            elif os.path.splitext(r["file"])[1].lower() in DOC:
                files.append((r["file"], dict(key=key, input=v, origin=r["origin"])))
            else:
                media(F, r["file"], a, key=key, input=v, title=r.get("title"), **extra)
    documents(F, files, a)
    finish(F, a)


# ---------------------------------------------------------------- checks and outputs
def lecture_passages(F, s):
    d, out = load(F.at(s, "_work/lecture.json"), {}), []
    for x in d.get("slide", []):
        st = x["structure"]
        t = [st["title"] or ""] + [p["t"] for p in st["points"]] + [" | ".join(r) for r in st["table"] or []] + [e for f in st["figures"] for e in f["labels"]]
        t = " ".join(filter(None, t))
        if t:
            out.append(dict(sid=s["id"], slide=x["n"], t=x["t0"], text=t, head=""))
        if x.get("description"):
            out.append(dict(sid=s["id"], slide=x["n"], t=x["t0"], text=x["description"], head=""))
        out += [dict(sid=s["id"], slide=x["n"], t=g[0]["t0"], text=" ".join(y["text"] for y in g), head="") for g in speech.paragraphs(x["voice"])]
    out += [dict(sid=s["id"], t=g[0]["t0"], text=" ".join(y["text"] for y in g), head="") for g in speech.paragraphs(d.get("before", []))]
    return sorted(out, key=lambda p: p["t"])


def lecture_cited(F, s):
    out = []
    for x in load(F.at(s, "_work/articles.json"), []):
        r = x["r"]
        out.append(dict(text=x["c"]["text"], state=r["state"], note=r["note"], title=r.get("title"), authors=r.get("authors"), journal=r.get("journal"), year=r.get("year") or x["c"]["year"], volume=r.get("volume"), pages=r.get("pages"),
                        doi=r.get("doi"), pmid=r.get("pmid"), notices=[dict(kind="retraction", doi=None, source="archive")] if "RETRACTED" in r["note"] else [], place=", ".join(dict.fromkeys(f"slide {n} {clock(t)}" for n, t, _ in x["where"]))))
    return out


def finish(F, a):
    """Pages, patient hints, identity, bibliography and numbers of every source; then the files for the reader."""
    allp, late = [], {}
    kept = os.environ.get("RS_CACHE") or "~/.cache/research-sources/archives.sqlite"   # RS_CACHE=off: nothing is kept
    if not a.offline and a.refs != "none" and kept != "off":
        try:
            refs.art.CACHE = refs.Cache(os.path.expanduser(kept), fresh=a.again)
        except Exception:   # no place for it: every question goes to the archives
            pass
    for s in F.reg:
        if s["state"] not in ("ok", "partial"):
            continue
        path = F.at(s, s["text"])
        if not os.path.exists(path):
            s.update(state="failed", note=L("testo mancante", "text missing"))
            continue
        with open(path, encoding="utf-8") as h:
            md = h.read()
        if s["kind"] == "lecture":
            P = lecture_passages(F, s)
        elif s["kind"] == "speech":
            P = [dict(p, sid=s["id"]) for p in load(F.at(s, "speech.json"), [])]
        else:
            pages = load(f"{F.work}/{s['id']}_pages.json", {})
            new = ps.mark_pages(md, pages)
            if new != md:
                with open(path, "w", encoding="utf-8") as h:
                    h.write(new)
                md = new
            P = ps.document_passages(md, pages, s["id"])
        allp += P
        mark = hashlib.sha256(md.encode()).hexdigest()[:16] + a.refs + str(a.offline)
        if s.get("checked") == mark and not a.again:
            continue
        s["patients"] = [dict(what=w, place=ps.where(p)) for p in P for w in patient_hints(p["text"])][:6]
        net = not a.offline and not s["patients"]
        cut = next((i for i, p in enumerate(P) if refs.HEAD.match("# " + (p.get("head") or ""))), len(P))
        seen, flags = 0, []
        for p in P[:cut]:
            r = numbers_check.check(p["text"])
            seen += r["seen"]
            flags += [f for x in r["flags"] for f in [dict(kind=x["kind"], text=x["text"], why=x["why"], place=ps.where(dict(p, page=ps.place_of(p, x["text"]), page2=None)))] if f not in flags]
        s["numbers"] = dict(seen=seen, flags=flags)
        if s["kind"] == "document" and net:
            if not s.get("record"):
                s["record"] = refs.identify(md, s.get("doi"))
            if s.get("record"):
                s["title"] = s["record"]["title"] or s["title"]
        paper, again = s.get("record") or {}, False
        if a.refs != "none" and s["kind"] in ("document", "lecture"):
            if s["kind"] == "lecture":
                if net and any(x["r"]["state"] in ("try again", "not checked") for x in load(F.at(s, "_work/articles.json"), [])):   # the archives that did not answer, asked again
                    subprocess.run([PY, os.path.join(VIDEO, "articles.py"), F.at(s, "_work")], capture_output=True)
                    if os.path.exists(F.at(s, "_work/cited_articles.xlsx")):
                        shutil.copy(F.at(s, "_work/cited_articles.xlsx"), F.at(s))
                C = lecture_cited(F, s)
            else:
                say(f"[{L('bibliografia', 'bibliography')}] {s['id']} {s['title'][:70]}")
                lst = f"{F.work}/{s['id']}_listed.json"   # the list of cited works that the publisher deposited, kept for the next check
                if "_refs" in paper:
                    save(lst, paper["_refs"])
                elif net and paper.get("doi") and paper.get("archive") == "Crossref" and not os.path.exists(lst):
                    m = refs.crossref([paper["doi"]]).get(paper["doi"].lower())
                    if m:
                        save(lst, m.get("reference") or [])
                C = refs.cited(md, dict(paper, _refs=load(lst, [])), network=net, say=say, minutes=a.refs_minutes or None)
                s["listed"] = len(load(lst, []))
            save(f"{F.work}/{s['id']}_cited.json", C)
            n = sum(bool(x.get("later")) for x in C)
            if n:
                late[s["id"]] = n
            again = bool(n) or net and any(x["state"] == "try again" for x in C)
        paper.pop("_refs", None)
        paper.pop("_r", None)
        if again:   # the next rebuild asks again what was left; what the archives already answered is kept, and is not asked twice
            s.pop("checked", None)
        else:
            s["checked"] = mark
        F.save()
    F.save()
    save(F.work + "/passages.json", allp)
    ps.build_index(F.work + "/index.sqlite", allp)
    shutil.rmtree(F.work + "/download", ignore_errors=True)
    output.write(F)
    if late:
        say(f"[{L('bibliografia', 'bibliography')}] " + L(f"tempo finito ({a.refs_minutes:g} min per fonte), voci non ancora controllate: ", f"time was over ({a.refs_minutes:g} min a source), entries not checked yet: ") + ", ".join(f"{k} {v}" for k, v in late.items())
            + L(f". Per continuare da lì: research.py rebuild \"{F.path}\" (--refs-minutes 0 toglie il limite)", f". To go on from there: research.py rebuild \"{F.path}\" (--refs-minutes 0 removes the limit)"))
    bad = [s for s in F.reg if s["state"] in ("missing", "failed")]
    pat = [s["id"] for s in F.reg if s.get("patients")]
    say(f"{L('Pronto', 'Ready')}: {F.path}/INDEX.md | {len(F.reg) - len(bad)} {L('fonti lette', 'sources read')}" + (f", {len(bad)} {L('mancanti', 'missing')}: " + ", ".join(s["id"] for s in bad) if bad else ""))
    if pat:
        say("PATIENT DATA? " + ", ".join(pat) + ": " + L("possibili dati di pazienti. Non aprire questi testi senza chiedere all'utente.", "possible patient identifiers. Do not open these texts before asking the user."))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["inspect", "read", "find", "quotes", "look", "rebuild", "status"])
    p.add_argument("args", nargs="+")
    p.add_argument("--level", choices=["fast", "accurate", "maximum"], default="accurate", help="pages read by OCR")
    p.add_argument("--mode", choices=["fix", "flag"], default="flag", help="maximum level: add what two readers agree on, or only mark it")
    p.add_argument("--media", choices=["auto", "lecture", "speech"], default="auto", help="recordings: slides and voice, or only voice; with a link, take its video and not the text of the page")
    p.add_argument("--language", help="spoken language (it, en...); otherwise recognised")
    p.add_argument("--voices", default="auto", help="recordings of voice only: how many people speak (2, 3...) when it is known; auto: as many as the voice model finds; 0: voices not told apart")
    p.add_argument("--refs", choices=["full", "none"], default="full", help="check the cited works in the archives")
    p.add_argument("--refs-minutes", type=float, default=10, help="minutes given to the cited works of each source (0: no limit); rebuild goes on from where time ended")
    p.add_argument("--offline", action="store_true", help="no network at all")
    p.add_argument("--again", action="store_true", help="read again sources already in the folder, and ask the archives again")
    p.add_argument("--lang", choices=["it", "en"], default=os.environ.get("RS_LANG") or system_language(), help="language of index and labels; without it, Italian on a computer set to Italian, else English")
    p.add_argument("--detach", action="store_true", help="work in the background; follow it with status")
    p.add_argument("-n", type=int, default=10)
    a = p.parse_args()
    if a.voices != "auto" and not a.voices.isdigit():
        p.error("--voices: a number, or auto")
    os.environ["RS_LANG"] = a.lang
    os.environ.update(HF_HUB_DISABLE_PROGRESS_BARS="1", HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", PYTHONWARNINGS="ignore")
    if a.command == "inspect":
        return inspect(a.args)
    a.folder, a.sources = a.args[0], a.args[1:]
    work = os.path.join(os.path.abspath(os.path.expanduser(a.folder)), "_work")
    if a.command == "read":
        if not a.sources:
            p.error("no source given")
        os.makedirs(work, exist_ok=True)
    elif not os.path.exists(work + "/sources.json") and not (a.command == "status" and os.path.exists(work + "/run.json")):   # nothing to look into, and nothing is created
        return say(L(f"In questa cartella non ci sono ancora fonti lette. Prima: research.py read \"{a.folder}\" FONTE...", f"No sources read in this folder yet. First: research.py read \"{a.folder}\" SOURCE..."))
    if a.command in ("read", "rebuild"):
        if a.detach:
            with open(work + "/log.txt", "w") as log:
                q = subprocess.Popen(["/usr/bin/caffeinate", "-i", VENV, "-u", os.path.abspath(__file__), *[x for x in sys.argv[1:] if x != "--detach"]], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True, env=dict(os.environ, RS_UNATTENDED="1"))
            save(work + "/run.json", dict(pid=q.pid, started=time.time()))
            return say(f"{L('Avviato', 'Started')} (pid {q.pid}). research.py status \"{a.folder}\"")
        return read(a) if a.command == "read" else finish(Folder(a.folder), a)
    if a.command == "status":
        r = load(work + "/run.json", {})
        try:
            os.kill(r.get("pid", -1), 0) if r.get("pid") else (_ for _ in ()).throw(OSError())
            alive = True
        except OSError:
            alive = False
        lines = open(work + "/log.txt", encoding="utf-8").read().splitlines() if os.path.exists(work + "/log.txt") else []
        say((L("in corso", "running") + f", {clock(time.time() - r['started'])}") if alive else L("finito", "finished") if finished(lines) else L("interrotto: rilancia lo stesso comando", "stopped: run the same command again"))
        return say("\n".join(lines[-12:]))
    if a.command == "look":
        return look(Folder(a.folder), a.sources[0] if a.sources else "", " ".join(a.sources[1:]))
    if not os.path.exists(work + "/index.sqlite") or not os.path.exists(work + "/passages.json"):
        return say(L(f"L'indice non è ancora pronto: la lettura è in corso o si è interrotta. research.py status \"{a.folder}\"", f"The index is not ready yet: the reading is going on or it stopped. research.py status \"{a.folder}\""))
    if a.command == "find":
        F, hits = Folder(a.folder), ps.find(work + "/index.sqlite", " ".join(a.sources), a.n)
        names = {s["id"]: s["title"] for s in F.reg}
        for sid, place, t, whole in hits:
            say(f"[{sid}{', ' + place if place else ''}] {names.get(sid, '')[:70]}" + ("" if whole else L("  (solo alcune parole)", "  (some of the words)")) + "\n  " + re.sub(r"\s+", " ", t)[:700] + "\n")
        return say(L("nessun passo trovato", "nothing found")) if not hits else None
    P = load(work + "/passages.json", [])
    draft = os.path.expanduser(a.sources[0]) if a.sources else p.error("no quotation given")
    if os.path.isfile(draft):
        t = draft
        if not draft.lower().endswith((".md", ".txt")):   # a Word draft: its text first
            t = tempfile.mkstemp(suffix=".md")[1]
            subprocess.run(["/usr/bin/python3", DOCUMENTS, draft, "-o", t], stderr=subprocess.DEVNULL)
        Q = ps.quotes_in(open(t, encoding="utf-8").read())
    else:
        Q = [" ".join(a.sources)]
    label = dict(exact=L("ESATTA", "EXACT"), close=L("SIMILE", "CLOSE"), absent=L("ASSENTE", "ABSENT"))
    for q in Q:
        r = ps.check_quote(q, P)
        say(f"{label[r['outcome']]:8} {'[' + r['sid'] + ', ' + ps.where(r) + '] ' if r.get('sid') else ''}«{q[:160]}»" + (f"\n         {L('diverso', 'differs')}: {r['note']}\n         {L('fonte', 'source')}: {r['source_words'][:300]}" if r["outcome"] == "close" else ""))
    say(f"{len(Q)} {L('citazioni controllate', 'quotations checked')}")


if __name__ == "__main__":
    sys.exit(main())
