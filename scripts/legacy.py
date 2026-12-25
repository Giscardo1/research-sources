"""Folders written by versions 1.0 and 1.1 of the skill kept the work files of lectures and recordings in "_lavoro", under
Italian names and with Italian keys. upgrade() gives them the names of today, once, so that rebuild, look and a new reading
go on from there. What the person opens (the text, the pictures, the Excel file) keeps the name it had."""
import os
import sys

from common import VIDEO, load, save

sys.path.insert(0, VIDEO)
import language  # noqa: E402

FILES = {"trascrizione.json": "transcript.json", "diapositive.json": "slides.json", "descrizioni.json": "descriptions.json", "grafici.json": "charts.json", "fisse.json": "fixed.json",
         "lezione.json": "lecture.json", "lezione.md": "lecture.md", "articoli.json": "articles.json", "articoli_citati.xlsx": "cited_articles.xlsx", "letture.json": "readings.json",
         "riquadri.json": "boxes.json", "_tabelle_lette.json": "_tables_read.json", "tabelle.json": "tables.json", "elenco.json": "list.json", "immagini": "images"}
KEYS = {"altri": "others", "angoli": "corners", "bande": "bands", "anni": "years", "anno": "year", "autore": "author", "autori": "authors", "categorie": "categories",
        "celle": "cells", "corretto": "corrected", "correzioni": "corrections", "da": "origin", "descrizione": "description",
        "disaccordi": "disagreements", "dove": "where", "dubbi": "doubts", "durata": "duration", "etichette": "labels", "figura": "figure",
        "figure": "figures", "finestra": "window", "fonte": "source", "frase": "sentence", "fuori": "outside", "lingua": "language",
        "livello": "level", "minuto": "minute", "nota": "note", "nuovo": "remap", "pagina": "page", "pagine": "pages", "parole": "words",
        "passi": "steps", "pezzi": "pieces", "pieno": "full", "prima": "before", "pulizia": "cleaning", "punti": "points", "raddrizzata": "unwarped",
        "righe": "lines", "righe_tabella": "table_lines", "righe_titolo": "title_lines", "ritirato": "retracted", "ritorni": "returns",
        "ritorno": "return_to", "rivista": "journal", "scartati": "discarded", "scarto": "reject", "scritto": "written", "secondi": "seconds",
        "segmenti": "segments", "segno": "mark", "sentito": "heard", "serie": "series", "sigla": "abbrev", "stato": "state",
        "struttura": "structure", "tabella": "table", "testo": "text", "tipo": "kind", "titolo": "title", "ultimo": "last", "visita": "visit",
        "voce": "voice", "vuoto": "no_speech"}
VALUES = {"state": {"verificato": "verified", "probabile": "probable", "non trovato": "not found", "da ricontrollare": "try again", "non controllato": "not checked"},
          "where": {"voce": "voice"}, "reject": {"ripresa": "shot"}, "origin": {"striscia": "strip", "passo": "step"}, "kind": {"barre": "bars", "linee": "lines", "torta": "pie"}}


def _today(x, key=None):
    """The same data with the keys of today; of the values, only the codes (a state, a kind of chart) and the notes of the checks."""
    if isinstance(x, dict):
        return {KEYS.get(k, k): v if KEYS.get(k, k) == "series" else _today(v, KEYS.get(k, k)) for k, v in x.items()}   # the names of the series of a chart are the user's
    if isinstance(x, list):
        return [_today(v, key) for v in x]
    if isinstance(x, str) and key == "note":
        return language.english(x)
    if isinstance(x, str) and key in VALUES:
        return VALUES[key].get(x, x)
    return x


def upgrade(folder):
    """True if the folder of a source had the work files of an earlier version: they are renamed, and so are their keys."""
    old, new = os.path.join(folder, "_lavoro"), os.path.join(folder, "_work")
    if not os.path.isdir(old) or os.path.exists(new):
        return False
    os.rename(old, new)
    for d, subs, files in os.walk(new, topdown=False):
        for f in files:
            p = os.path.join(d, f)
            if f.endswith(".json"):
                try:
                    save(p, _today(load(p)))
                except ValueError:
                    pass   # a file cut short by a run that was stopped: the step that wrote it writes it again
            n = FILES.get(f) or ("voices_" + f[5:] if f.startswith("voci_") else None)
            if n:
                os.rename(p, os.path.join(d, n))
        for s in subs:
            if s in FILES:
                os.rename(os.path.join(d, s), os.path.join(d, FILES[s]))
    return True
