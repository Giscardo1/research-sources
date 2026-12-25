"""Labels of the outputs in Italian when it is asked (RS_LANG=it, set by --lang) or, with nothing asked, when it is the language
of the computer. The scripts write English; the templates are few and fixed, and they are translated once, at the end.
Text of the slides and speech is never touched: only whole template lines match."""
import os
import re
import subprocess
import sys

_system = None


def system_language():
    """"it" on a computer set to Italian, else "en"."""
    global _system
    if _system is None:
        v = ""
        if sys.platform == "darwin":   # on a Mac the language is in the preferences; a shell started by a program often says "C"
            try:
                m = re.search(r'"([A-Za-z]{2})', subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout)
                v = m[1] if m else ""
            except (OSError, subprocess.SubprocessError):
                v = ""
        v = v or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
        _system = "it" if v.lower().startswith("it") else "en"
    return _system


def IT(): return (os.environ.get("RS_LANG") or system_language()) == "it"   # asked each time: the language can be chosen after this file is loaded


LINES = [(r"^Video: `(.*)`, length (.*), language (\w+), (\d+) slides\.$", r"Video: `\1`, durata \2, lingua \3, \4 slide."), (r"^## To check$", "## Da controllare"),
    (r"^Voice and slide disagree here:$", "Voce e slide non coincidono in questi punti:"), (r"^\| Minute \| Slide \| Voice \| Written on the slide \| Sentence \|$", "| Minuto | Slide | Voce | Slide scritta | Frase |"),
    (r"^No disagreement found between the numbers with a unit said and written\.$", "Nessun disaccordo trovato fra i numeri con unità di misura detti e scritti."),
    (r"^Names heard in the voice and corrected with the spelling of the slides:$", "Nomi trascritti dalla voce e corretti con la grafia delle slide:"),
    (r"^(\d+) tiny labels inside the figures were read with little confidence: look at the picture\.$", r"\1 scritte minuscole dentro le figure sono lette con poca sicurezza: guarda l'immagine."),
    (r"^Words read with little confidence:$", "Scritte lette con poca sicurezza:"), (r"^Table of slide (\d+), the two readers do not see the same numbers in: ", r"Tabella della slide \1, i due lettori non leggono gli stessi numeri in: "),
    (r"^Slide (\d+), cells seen by one reader only: ", r"Slide \1, celle lette da un solo lettore: "),
    (r"^Fixed text, the same on many slides, left out \(logos, footers, windows left open\): ", "Scritte fisse, uguali su molte slide, tolte dal contenuto (loghi, piè di pagina, finestre rimaste aperte): "),
    (r"^Figures not yet described in words: slides ", "Figure non ancora descritte a parole: slide "), (r"^## Before the first slide$", "## Prima della prima slide"), (r"^(## Slide \d+): no title$", r"\1: senza titolo"),
    (r"^Minutes ([\d:]+–[\d:]+)(?:; again at ([\d:, ]+))?\.$", lambda m: f"Minuti {m[1]}" + (f"; torna a {m[2]}" if m[2] else "") + "."), (r"^### Text of the slide$", "### Testo della slide"),
    (r"^Words inside figure (\d+): ", r"Scritte dentro la figura \1: "), (r"^\(title only\)$", "(solo titolo)"), (r"^### What it shows$", "### Che cosa si vede"), (r"^### Spoken explanation$", "### Spiegazione a voce"),
    (r"^\(none\)$", "(nessuna)")]
LABELS = {"State": "Stato", "Citation as it appears in the video": "Citazione come appare nel video", "Authors": "Autori", "Title": "Titolo", "Journal": "Rivista", "Year": "Anno", "Volume and pages": "Volume e pagine",
    "Minute": "Minuto", "Where": "Dove", "Check": "Controllo", "Cited articles": "Articoli citati", "verified": "verificato", "probable": "probabile", "not found": "non trovato", "try again": "da ricontrollare",
    "not checked": "non controllato", "voice": "voce", "slide and voice": "slide e voce", "voice and slide": "voce e slide"}
CODES = {"first author": "primo autore", "last author": "ultimo autore", "co-authors": "coautori", "year": "anno", "journal": "rivista", "title": "titolo", "page": "pagina"}
NOTES = [("the nearest result does not agree: ", "il risultato più vicino non coincide: "), ("; disagree: ", "; non coincidono: "), ("agree: ", "coincidono: "),
    ("; other papers fit too", "; esistono altri articoli compatibili"), ("RETRACTED", "ARTICOLO RITIRATO"), ("no result in the archives", "nessun risultato negli archivi"),
    ("incomplete citation: no author", "citazione incompleta: manca l'autore"), ("network search off", "ricerca in rete disattivata"), ("no answer from: ", "non hanno risposto: "), ("; run again later", "; rilancia più tardi"), ("no audio", "nessun audio")]
UNITS = {"years": "anni", "days": "giorni", "hours": "ore", "minutes": "minuti"}


def localize(md):
    """The fixed lines of a lecture's Markdown, in Italian when asked."""
    if IT():
        for a, b in LINES: md = re.sub(a, b, md, flags=re.M)
    return md


def cell(v):
    """A heading or a state of the Excel sheet."""
    return LABELS.get(v, v) if IT() and isinstance(v, str) else v


def note(v, italian=None):
    """The note of a check ("agree: first author, year; disagree: title") in the language of the output.
    The notes that versions 1.0 and 1.1 wrote in Italian in their folders are read too, and given in English when asked."""
    italian = IT() if italian is None else italian
    pairs, codes = (NOTES, CODES) if italian else ([(b, a) for a, b in NOTES], {b: a for a, b in CODES.items()})
    lists = "agree|disagree|the nearest result does not agree" if italian else "coincidono|non coincidono|il risultato più vicino non coincide"
    v = re.sub(r"((?:^|; )(?:" + lists + r"): )([a-z, -]+)", lambda m: m[1] + ", ".join(codes.get(x, x) for x in m[2].split(", ")), v)
    for a, b in pairs: v = v.replace(a, b)
    return v


def english(v):
    """A note as it is kept in the work files: in English, whatever the language of the output."""
    return note(v, False)


def unit(u):
    """A unit of measure as it is shown: the numbers are compared with the English name."""
    return UNITS.get(u, u) if IT() else u
