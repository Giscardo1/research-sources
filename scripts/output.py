"""INDEX.md, bibliography.xlsx and the files for reference managers, from what the checks found."""
import collections
import os
import re
import urllib.parse

import refs
import language  # noqa: E402,I001  (refs puts the video scripts on the path)
from common import L, load, plain
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

STATE = {"verified": ("verificato", "C6E7C8"), "differs": ("trovato con differenze", "FFD3A1"), "probable": ("probabile", "FFE9A8"), "not found": ("non trovato", "F6C1BC"),
         "wrong DOI": ("DOI sbagliato", "F6C1BC"), "try again": ("da ricontrollare", "D9D2E9"), "not checked": ("non controllato", "E4E4E4")}
WORST = ["wrong DOI", "differs", "not found", "try again", "probable", "not checked", "verified"]   # of a work cited by several sources, the worst state is shown
FIELD = {"year": ("anno", "year"), "first author": ("primo autore", "first author"), "title": ("titolo", "title"), "place": ("rivista, volume e pagina", "journal, volume and page")}
NOTES = {"arXiv version of the work": "versione arXiv del lavoro", "first author as in PubMed: the record of Crossref has another one": "primo autore come in PubMed: la scheda di Crossref ne ha un altro", "year of the issue from PubMed: Crossref has the year it went online": "anno del fascicolo da PubMed: Crossref ha l'anno della messa in rete", "publisher's list, not read in the text": "dall'elenco dell'editore, non letta nel testo", "Crossref did not answer": "Crossref non ha risposto",
         "DOI registered outside Crossref and DataCite: details not compared": "DOI registrato fuori da Crossref e DataCite: dati non confrontati"}
NOTICE = {"retraction": ("RITIRATO", "RETRACTED"), "concern": ("espressione di preoccupazione", "expression of concern"), "correction": ("corretto: leggi la correzione", "corrected: read the correction")}
KIND = {"document": ("documento", "document"), "lecture": ("lezione", "lecture"), "speech": ("registrazione", "recording"), "web": ("pagina web", "web page")}


def state(x):
    return L(STATE[x][0], x)


def notice(x, kinds=("retraction", "concern", "correction")):
    return ", ".join(L(*NOTICE[n["kind"]]) + (f" (doi:{n['doi']})" if n.get("doi") else "") for n in x.get("notices") or [] if n["kind"] in kinds)


def why(f):
    """What a number flag means, in words."""
    k, w = f["kind"], f["why"]
    if k == "interval":
        return L("la stima è fuori dal suo intervallo di confidenza", "the estimate is outside its confidence interval")
    if k == "p":
        return L("l'intervallo esclude 1 ma P non è significativa", "the interval excludes 1 but P is not significant") if w == "excludes" else L("l'intervallo comprende 1 ma P è significativa", "the interval includes 1 but P is significant")
    if k == "percentage":
        return L(f"il conto dà {w}", f"the ratio gives {w}")
    return L(f"da statistica e gradi di libertà risulta {w}", f"the statistic and its degrees of freedom give {w}")


def gather(F):
    """The cited works of all the sources, each once: [{..., by: {S01: place}, checks: {S01: what its entry gets wrong}}].
    The state is the worst among the sources that cite the work: printed well by one and badly by another, it stays marked."""
    out, seen = [], {}
    for s in F.reg:
        for x in load(f"{F.work}/{s['id']}_cited.json", []) if s["state"] in ("ok", "partial") else []:
            k = ("d", x["doi"].lower()) if x.get("doi") else ("t", re.sub(r"\W", "", plain(x.get("title") or x["text"]))[:90])
            if k not in seen:
                seen[k] = dict(x, by={}, checks={})
                out.append(seen[k])
            w = seen[k]
            w["by"][s["id"]] = ", ".join(filter(None, (w["by"].get(s["id"]), x.get("place") or (f"n. {x['n']}" if x.get("n") else ""))))
            if WORST.index(x["state"]) < WORST.index(w["state"]):
                w["state"] = x["state"]
            if check_note(x):
                w["checks"].setdefault(s["id"], []).append(check_note(x))
    own = {(s.get("record") or {}).get("doi", "").lower(): s["id"] for s in F.reg if (s.get("record") or {}).get("doi")}
    for x in out:
        x["here"] = own.get((x.get("doi") or "").lower())
        x["remark"] = "; ".join((k + ": " if len(x["by"]) > 1 else "") + "; ".join(v) for k, v in x["checks"].items())
    return sorted(out, key=lambda x: (-len(x["by"]), plain((x.get("authors") or [x["text"]])[0]), x.get("year") or 0))


def check_note(x):
    """What the check found about one entry, in words: for the table, the index and the note of an exported record."""
    out = [L("titolo: quello stampato non è quello dell'archivio", "title: the one printed is not the one of the archive") if d["field"] == "title"
           else f"{L(*FIELD[d['field']])}: {L('stampato', 'printed')} {d['printed']}, {L('in archivio', 'archive')} {d['archive']}" + (L(" (un'altra edizione o una traduzione)", " (another edition or a translation)") if d["field"] == "place" else "")
           for d in x.get("diff") or []]
    w = x.get("wrong_doi")
    if w:
        out.append((L(f"il DOI stampato {w['doi']} porta a un altro lavoro: {w['title'][:110]}", f"the printed DOI {w['doi']} leads to another work: {w['title'][:110]}") if w.get("title")
                    else L(f"il DOI stampato {w['doi']} non esiste in nessun registro", f"the printed DOI {w['doi']} is in no registry"))
                   + (L(f" (quello dell'opera trovata: {x['doi']})", f" (that of the work found: {x['doi']})") if x.get("title") and x.get("doi") else ""))
    if x.get("no_doi"):
        out.append(L(f"anche il DOI stampato {x['no_doi']} non esiste in nessun registro", f"the printed DOI {x['no_doi']} is in no registry either"))
    if x.get("twice"):
        out.append(L(f"stessa opera della voce n. {x['twice']}", f"same work as entry no. {x['twice']}"))
    if x.get("later"):
        out.append(L("non controllata: il tempo era finito, `rebuild` riprende da qui", "not checked: time was over, `rebuild` goes on from here"))
    n = x.get("note") or ""
    if n:
        out.append(L(NOTES[n], n) if n in NOTES else language.note(n))
    return "; ".join(out)


def _short(x, n=150):
    """An entry as it is printed, cut for a list."""
    t = re.sub(r"\s+", " ", x.get("text") or "").replace("|", "/")
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def _sheet(w, heads, widths, rows, links=()):
    w.append(heads)
    for r in rows:
        w.append([re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v) if isinstance(v, str) else v for v in r])
    for i, x in enumerate(widths, 1):
        w.column_dimensions[get_column_letter(i)].width = x
    for r in w.iter_rows():
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for c in w[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    for i in links:
        for r in range(2, w.max_row + 1):
            c = w.cell(r, i)
            if str(c.value or "").startswith("http"):
                c.hyperlink, c.font = c.value, Font(color="0563C1", underline="single")
    w.freeze_panes = "C2"
    w.auto_filter.ref = w.dimensions


def write(F):
    cited, ok = gather(F), [s for s in F.reg if s["state"] in ("ok", "partial")]
    rows = [(s["id"], x) for s in ok for x in load(f"{F.work}/{s['id']}_cited.json", [])]   # every entry of every source
    link = lambda x: f"https://doi.org/{x['doi']}" if x.get("doi") else f"https://pubmed.ncbi.nlm.nih.gov/{x['pmid']}/" if x.get("pmid") else ""
    who = lambda a: ", ".join((a or [])[:6]) + (" et al." if len(a or []) > 6 else "")
    vol = lambda x: ":".join(str(v) for v in (x.get("volume"), x.get("pages")) if v)
    refs.export([s["record"] for s in ok if s.get("record")], F.path + "/sources")   # first: it gives each record its citation key
    n = refs.export(cited, F.path + "/cited")
    # ---- Excel
    W = Workbook()
    _sheet(W.active, ["ID", L("Titolo", "Title"), L("Tipo", "Kind"), L("Autori", "Authors"), L("Rivista", "Journal"), L("Anno", "Year"), L("Volume e pagine", "Volume and pages"), "DOI", "Link", L("Avvisi sull'articolo", "Notices on the paper"), L("Numeri controllati", "Numbers checked"), L("Numeri da riguardare", "Numbers to look at"), L("Opere citate", "Cited works"), L("Stato", "State"), "Note", L("Origine", "Origin"), L("Chiave", "Key")],
           [6, 56, 13, 36, 28, 8, 18, 28, 38, 24, 10, 10, 9, 11, 40, 48, 22],
           [[s["id"], s["title"], L(*KIND[s["kind"]]), who(r.get("authors")) or s.get("author") or "", r.get("journal") or "", r.get("year") or s.get("date") or "", vol(r), r.get("doi") or "", link(r) or (s["input"] if s["input"].startswith("http") else ""), notice(r),
             (s.get("numbers") or {}).get("seen", ""), len((s.get("numbers") or {}).get("flags", [])) or "", len(load(f"{F.work}/{s['id']}_cited.json", [])) or "", s["state"], s.get("note") or "", s["input"], r.get("key") or ""] for s in F.reg for r in [s.get("record") or {}]], (9,))
    W.active.title = L("Fonti", "Sources")
    w = W.create_sheet(L("Opere citate", "Cited works"))
    _sheet(w, [L("Stato", "State"), L("Avvisi", "Notices"), L("Citata da", "Cited by"), "N.", L("Autori", "Authors"), L("Titolo", "Title"), L("Rivista", "Journal"), L("Anno", "Year"), L("Volume e pagine", "Volume and pages"), "DOI", "PMID", "Link", L("Già fra le fonti", "Already a source"), L("Come è stampata", "As printed"), L("Controllo", "Check"), L("Chiave", "Key")],
           [15, 24, 18, 5, 34, 52, 28, 7, 18, 28, 11, 36, 9, 60, 48, 22],
           [[state(x["state"]), notice(x), ", ".join(k + (f" ({v})" if v else "") for k, v in x["by"].items()), len(x["by"]), who(x.get("authors")), x.get("title") or "", x.get("journal") or "", x.get("year") or "", vol(x), x.get("doi") or "", x.get("pmid") or "", link(x), x["here"] or "", x["text"], x["remark"], x.get("key") or ""] for x in cited], (12,))
    for i, x in enumerate(cited, 2):
        w.cell(i, 1).fill = PatternFill("solid", fgColor=STATE[x["state"]][1])
        if notice(x, ("retraction", "concern")):
            w.cell(i, 2).fill, w.cell(i, 2).font = PatternFill("solid", fgColor="C00000"), Font(bold=True, color="FFFFFF")
    W.save(F.path + "/bibliography.xlsx")
    # ---- Index
    M = [f"# {os.path.basename(F.path)}", "", L("Per citare un passo usa la sigla e il posto: [S01, p. 5], [S02, slide 3, 04:10]. Le pagine sono quelle del file PDF, che possono differire da quelle stampate.", "Cite a passage with its code and place: [S01, p. 5], [S02, slide 3, 04:10]. Pages are those of the PDF file and can differ from the printed ones.")
         + (L(" Le sigle `@…` sono le chiavi dei file `.bib`: in un testo per pandoc si cita con `[@chiave]`.", " The `@…` codes are the keys of the `.bib` files: in a text for pandoc, cite with `[@key]`.") if any((s.get("record") or {}).get("key") for s in ok) else ""), "",
         "| | " + " | ".join((L("Fonte", "Source"), L("Tipo", "Kind"), L("Testo", "Text"), L("Avvisi", "Notices"))) + " |", "|---|---|---|---|---|"]
    for s in ok:
        r, av = s.get("record") or {}, []
        if notice(r):
            av.append(f"**{notice(r)}**")
        if s.get("patients"):
            av.append("**" + L("possibili dati di pazienti", "possible patient data") + "** (" + "; ".join(dict.fromkeys(f"{p['what']} {p['place']}".strip() for p in s["patients"])) + ")")
        if s["state"] == "partial":
            av.append(L("lettura incompleta", "incomplete reading"))
        if r.get("sure") == "title":
            av.append(L("articolo riconosciuto dal titolo", "paper recognised by its title"))
        f = len((s.get("numbers") or {}).get("flags", []))
        if f:
            av.append(L("1 numero da riguardare" if f == 1 else f"{f} numeri da riguardare", "1 number to look at" if f == 1 else f"{f} numbers to look at"))
        got = len(load(f"{F.work}/{s['id']}_cited.json", []))
        if got and s.get("listed", 0) > got:
            av.append(L(f"lette {got} opere citate su {s['listed']} dichiarate dall'editore", f"{got} cited works read of {s['listed']} declared by the publisher"))
        name = f"**{s['title']}**".replace("|", "/") + (f"<br>{who(r['authors']).rstrip('.')}. {r.get('journal') or ''} {r.get('year') or ''}" if r.get("authors") else "<br>" + " ".join(filter(None, (s.get("author"), s.get("date"), s["note"] if s["kind"] == "web" else ""))) if s.get("author") or s.get("date") or s["kind"] == "web" else "") + (f" [doi:{r['doi']}]({link(r)})" if r.get("doi") else "") + (f" `@{r['key']}`" if r.get("key") else "")
        M.append(f"| {s['id']} | {name} | {L(*KIND[s['kind']])}{', ' + s['length'] if s.get('length') else ''} | [{s['text']}]({urllib.parse.quote(s['folder'] + '/' + s['text'])}) | {'; '.join(av)} |")
    gone = [s for s in F.reg if s not in ok]
    if gone:
        M += ["", "## " + L("Da procurare", "To obtain"), "", L("Queste fonti non sono state lette. Per gli articoli serve il PDF, per esempio dalla biblioteca:", "These sources were not read. For the papers a PDF is needed, for instance from the library:"), ""]
        M += [f"- {s['id']}: {s['title']}" + (f" **{notice(s.get('record') or {})}**" if notice(s.get("record") or {}) else "") + (f" — {link(r) or s['input']}" if (r := s.get("record") or {"doi": s.get("doi")}) else "") + f" ({s['note']})" for s in gone]
    flags = [(s, f) for s in ok for f in (s.get("numbers") or {}).get("flags", [])]
    seen = sum((s.get("numbers") or {}).get("seen", 0) for s in ok)
    M += ["", "## " + L("Numeri da riguardare", "Numbers to look at"), "", L(f"Controllati con i conti {seen} risultati (rapporti con intervallo, n/N con percentuale, test statistici). ", f"Checked by arithmetic: {seen} results (ratios with interval, n/N with percentage, test statistics). ")
          + (L("Una segnalazione può venire dalla lettura, dall'articolo o da un metodo che il controllo non conosce: guarda la pagina.", "A flag can come from the reading, from the paper or from a method the check does not know: look at the page.") if flags else L("Nessuna incoerenza trovata.", "No inconsistency found."))]
    if flags:
        M += ["", "| | " + L("Dove", "Where") + " | " + L("Testo", "Text") + " | " + L("Perché", "Why") + " |", "|---|---|---|---|"] + [f"| {s['id']} | {f['place']} | {f['text'].replace('|', '/')} | {why(f)} |" for s, f in flags]
    if cited:
        c = {k: sum(x["state"] == k for x in cited) for k in STATE}
        M += ["", "## " + L("Opere citate", "Cited works"), "", f"{len(cited)} " + L("opere", "works") + ": " + ", ".join(f"{v} {state(k)}" for k, v in c.items() if v) + ". "
              + L("Tutte in `bibliography.xlsx`", "All in `bibliography.xlsx`")
              + (L(f"; le {n} che un archivio ha restituito anche in `cited.ris` e `cited.bib` (Zotero, Mendeley, EndNote), con i dati dell'archivio e una nota dove la voce stampata era diversa", f"; the {n} that an archive returned also in `cited.ris` and `cited.bib` (Zotero, Mendeley, EndNote), with the archive's data and a note where the printed entry was different") if n else "")
              + L(". «Non trovato» non vuol dire inesistente: libri, linee guida e atti spesso mancano negli archivi.", ". \"Not found\" does not mean that a work does not exist: books, guidelines and proceedings are often missing from the archives.")]

        def listing(title, items, most=25):
            if items:
                M.extend(["", f"**{title}**", ""] + items[:most] + ([L(f"- …e altre {len(items) - most}: vedi `bibliography.xlsx`", f"- …and {len(items) - most} more: see `bibliography.xlsx`")] if len(items) > most else []))
        at = lambda sid, x: sid + (f" n. {x['n']}" if x.get("n") else "")
        for ks, t in ((("retraction",), L("Ritirate:", "Retracted:")), (("concern",), L("Con espressione di preoccupazione:", "With an expression of concern:"))):
            listing(t, [f"- {who(x.get('authors')).rstrip('.')}. {x.get('title')} {x.get('journal') or ''} {x.get('year') or ''}. doi:{x.get('doi')} — {L('citata da', 'cited by')} {', '.join(x['by'])}" for x in cited if notice(x, ks)], 100)
        listing(L("Trovate con differenze (la voce stampata sbaglia, o cita un'altra edizione: controlla):", "Found with differences (the printed entry is wrong, or it cites another edition: check):"),
                [f"- {at(sid, x)} — {_short(x)} → {check_note(x)}" + (f" · doi:{x['doi']}" if x.get("doi") else "") for sid, x in rows if x.get("diff") and not x.get("wrong_doi")])
        listing(L("DOI stampato sbagliato:", "Printed DOI wrong:"), [f"- {at(sid, x)} — {_short(x)} → {check_note(x)}" for sid, x in rows if x.get("wrong_doi")])
        listing(L("Non trovate, e con un DOI che nessun registro conosce (controlla che esistano davvero):", "Not found, and with a DOI that no registry knows (check that they really exist):"),
                [f"- {at(sid, x)} — {_short(x)} → {x['no_doi']}" for sid, x in rows if x.get("no_doi")])
        listing(L("Citate due volte nello stesso elenco:", "Cited twice in the same list:"), [f"- {sid}: n. {x['n']} = n. {x['twice']} — {_short(x, 110)}" for sid, x in rows if x.get("twice")])
        later = collections.Counter(sid for sid, x in rows if x.get("later"))
        if later:
            M += ["", "**" + L("Non controllate perché il tempo era finito:", "Not checked because time was over:") + "** " + ", ".join(f"{k} ({v})" for k, v in later.items()) + L(". `research.py rebuild CARTELLA` riprende da lì.", ". `research.py rebuild FOLDER` goes on from there.")]
        own = {(s.get("record") or {}).get("doi", "").lower(): s["id"] for s in ok if (s.get("record") or {}).get("doi")}
        each = list(dict.fromkeys(f"{sid} → {own[x['doi'].lower()]}" + (f" (n. {x['n']})" if x.get("n") else "") for sid, x in rows if x.get("doi") and own.get(x["doi"].lower(), sid) != sid))
        if each:
            M += ["", "**" + L("Fonti di questa cartella che ne citano un'altra:", "Sources of this folder that cite another one:") + "** " + ", ".join(each[:60])]
        x = [y for y in cited if len(y["by"]) > 1 and not y["here"]]
        if x:
            M += ["", "**" + L("Citate da più fonti e non ancora in questa cartella:", "Cited by several sources and not yet in this folder:") + "**", ""] + [f"- ({len(y['by'])}) {who((y.get('authors') or [])[:3])}. {y.get('title') or y['text'][:120]} {y.get('year') or ''}" + (f" doi:{y['doi']}" if y.get("doi") else "") for y in x[:15]]
    with open(F.path + "/INDEX.md", "w", encoding="utf-8") as h:
        h.write("\n".join(M) + "\n")
