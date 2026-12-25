"""Shared pieces: folders, output language, patient-data hints."""
import json
import os
import re
import sys
import unicodedata

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCUMENTS = os.path.join(SKILL, "documents", "scripts", "convert.py")
VIDEO = os.path.join(SKILL, "video", "scripts")
PY = os.path.join(SKILL, "video", ".venv", "bin", "python")
sys.path.insert(0, VIDEO)
from language import IT, system_language  # noqa: E402,F401


def L(it, en):
    """Text of the outputs: English, or Italian when it is asked (--lang, RS_LANG) or is the language of the computer."""
    return it if IT() else en


def clock(t):
    t = int(t)
    return (f"{t // 3600}:" if t >= 3600 else "") + f"{t % 3600 // 60:02d}:{t % 60:02d}"


def plain(t):
    """Lower case, no accents: only for comparing."""
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def slug(t, n=48):
    s = re.sub(r"[^a-z0-9]+", "-", plain(t)).strip("-")
    return (s if len(s) <= n else s[:n].rsplit("-", 1)[0]) or "source"


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    """Written whole or not at all: a run stopped halfway leaves the previous file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=list)
    os.replace(path + ".tmp", path)


PATIENT = [   # (what, in Italian, pattern): identifiers of one person, not words about patients in general
    # a digit of a fiscal code can be a letter (L M N P Q R S T U V) when two people would have the same one; two true digits at least
    ("Italian fiscal code", "codice fiscale", r"\b(?=(?:[A-Z]*\d){2})[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-EHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b"),
    ("patient's name", "nome del paziente", r"(?i:\bpaziente|\bassistit[oa]|\bpatient(?:'s)? name)\s*:\s*[A-ZÀ-Ý][\w'’-]+\s+[A-ZÀ-Ý]"),
    ("surname and name", "cognome e nome", r"(?i:\bcognome(?: e nome)?|\bsurname)\s*:\s*[A-ZÀ-Ý][\w'’-]+"),
    ("date of birth", "data di nascita", r"(?i)(?:\bnat[oa]\b[^.\n]{0,40}\bil|data di nascita|date of birth|\bDOB)\s*:?\s*\d{1,2}[/.\- ]\d{1,2}[/.\- ]\d{2,4}"),
    ("record number", "numero di cartella", r"(?i)\b(?:MRN|numero (?:di )?cartella|cartella clinica n\.?|tessera sanitaria)\s*:?\s*\d{5,}"),
]


def patient_hints(text):
    """Names of the identifiers found (never their content)."""
    return [L(it, what) for what, it, pat in PATIENT if re.search(pat, text)]
