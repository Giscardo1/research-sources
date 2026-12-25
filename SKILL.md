---
name: research-sources
description: Turns research sources of every kind into one folder of checked Markdown, searchable and citable by page or minute - PDFs, scans and photos (local OCR), Word, PowerPoint, Excel, EPUB, lecture and congress videos (slides rebuilt as editable PowerPoint, speech, figures), interviews and podcasts (speakers told apart, .srt/.vtt subtitles), web pages, YouTube links, DOI, PMID, PMCID and arXiv numbers. Checks every cited work on Crossref, PubMed, arXiv and DataCite (wrong or invented DOI, wrong year or author, retractions), exports the records for Zotero, recomputes percentages, confidence intervals and P values, verifies quotations. Use it for OCR, "convert to Markdown", transcribing video or audio, reading a batch of papers, checking references or quotes, also of AI-written text. In italiano - converti in Markdown, leggi questi articoli, trascrivi il video o l'intervista, chi parla, sottotitoli, estrai le slide, controlla la bibliografia, verifica le citazioni, riferimenti inventati.
license: Apache-2.0
metadata:
  version: 1.2.0
---

# Research sources

One command reads every kind of source on this Mac and puts the results in one folder, with an index, a searchable text,
a checked bibliography and a list of numbers that do not add up.

```bash
R=~/.claude/skills/research-sources/scripts/research.py
python3 $R inspect SOURCE...                      # what each source is, OCR needed, time; converts nothing
python3 $R read FOLDER SOURCE... --detach         # read them (index and labels in English; --lang it for Italian)
python3 $R status FOLDER                          # progress of a detached run
python3 $R find FOLDER "words" [-n 10]            # passages with [S01, p. 5] or [S02, slide 3, 04:10]
python3 $R look FOLDER S01 p5                     # picture of that page ("slide 3", 12:30 for a recording): prints its path
python3 $R quotes FOLDER DRAFT.docx|"sentence"    # are these quotations really in the sources?
python3 $R rebuild FOLDER                         # index and checks again: after a correction, or to go on with the references
```

SOURCE can be a file, a folder, a DOI, PMID, PMCID, arXiv number or a link. Quote paths and DOIs with brackets. Running
`read` again adds sources or resumes; what is already there is not redone (`--again` forces it, and asks the archives again).
From a chat, run the same commands on the user's Mac with the tool that gives a shell there; it needs the Mac on.

## Workflow

1. **Inspect** everything first. It prints one JSON line per source, with `ocr_pages` and `existing_ocr_pages` for
   documents and `estimate_seconds`. A lecture takes about half its length; a scan 5 s to 2 min per page; a normal PDF seconds.
2. **Patients?** If the sources may contain identifiable patients (faces, names, reports), ask in one line before reading,
   and use `--offline`. What you open afterwards enters the conversation, so it leaves the Mac: the conversion does not.
3. **Scanned pages? Ask once, at the start,** unless the user already said it, both questions together:
   - how to read the N scanned pages: *Accurate (recommended)*, MinerU with a second reading that flags skipped passages,
     about 30 s a page; *Fast*, about 5 s, less faithful; *Maximum*, four engines compared word by word with a control
     sheet, about 2 min a page (`--level accurate|fast|maximum`);
   - at the maximum level, when engines disagree: *Fix cautiously* adds what two engines agree on, numbers never change;
     *Flag only* leaves the text and marks ⚠ (`--mode fix|flag`).
   With no scanned pages ask nothing. With no way to ask, use accurate and flag, and say so.
4. **Read** with `--detach` when it takes more than a minute, then `status`. Options worth knowing:
   - `--voices 2` when the user said how many people speak in an interview: the voices are then told apart more surely
     (default `auto`; `0` leaves them out). `--language it` when the language is known.
   - `--media lecture|speech`: a horizontal video longer than 3 minutes is read as a lecture with slides, the rest as speech.
     A link to an ordinary site is read as a page; with `--media` its video is taken instead. Links to video sites are videos.
   - `--refs-minutes 10` is the time given to the cited works of each source; when it ends, `rebuild` goes on from there
     (answers already received are kept for a week). `--refs none` skips the bibliography, `--offline` uses no network.
   - `--lang it|en` is the language of the index and of the labels, not of the sources. Without it: Italian on a Mac set to
     Italian, English elsewhere. Give it when the user writes in the other one, and keep one language for a folder.
5. **Open `INDEX.md`**, and only then the texts you need. If the run printed `PATIENT DATA?`, do not open those sources: tell
   the user which ones and what kind of identifier was seen, and ask.
6. **Finish lectures**: describe the figures and check the boxes as in `references/video.md`, section 3.
7. **Report briefly**: sources read, sources to obtain (with their links), and from the cited works: retracted ones, entries
   found with differences, wrong DOIs, entries not found whose DOI is in no registry, numbers to look at.

## What is in the folder

| File | Content |
|---|---|
| `INDEX.md` | sources with their codes and citation keys, notices, what is missing, numbers to look at, and the cited works that need a person: retracted, found with differences, wrong DOI, cited twice, not checked yet |
| `sources/S01-.../text.md` | the text; `<!-- p. 5 -->` marks the start of a PDF page; its figures in a folder beside it |
| `sources/S02-.../lecture.md` | a lecture: slides, tables, figures and speech with minutes; also `.pptx`, `slide/`, `images/`, `cited_articles.xlsx` (a folder read by version 1.0 or 1.1 keeps `lezione.md`, `immagini/`, `articoli_citati.xlsx`) |
| `sources/S03-.../transcript.srt`, `.vtt` | a recording of voice: the sentences with their times and voices, for the programs of qualitative analysis |
| `bibliography.xlsx` | sheet 1 the sources, sheet 2 every cited work with state, notices, who cites it, how it was printed, what the check found, key |
| `sources.ris/.bib`, `cited.ris/.bib` | for Zotero, Mendeley, EndNote, pandoc (`[@key]`): the records as the archives give them, with a note where the printed entry differed |

A paper asked by DOI, PMID or PMCID gets the publisher's own text from Europe PMC when it is open, and the open PDF for
page numbers and `look`; with no open text the PDF is converted; with neither, it is listed under "To obtain".

## Rules

1. **Cite the place.** Every statement taken from a source carries its code and page or minute. Get it from `find` or from the
   page marks, never from memory. Pages are those of the PDF file. Search in the language of the source: for an English paper use English words.
2. **Look before quoting a number.** A dose, a cut-off, a table value or anything marked ⚠ or listed in "Numbers to look at" is
   checked on the page: `look FOLDER S01 p5`, then read the picture it names. Do not correct the number: say what is printed and what the sum gives.
3. **Say what the checks mean**, in these words:
   - *verified*: an archive has this work with this title, first author and year;
   - *found with differences*: the archive has it, but the entry prints another year, first author or title, or the archive has
     the same text only in another journal (a translation, a reprint). Report both sides; it can be a mistake of the entry, of
     the archive, or another edition. The exported record is the archive's, with a note;
   - *wrong DOI*: the printed DOI belongs to another work, or to none; the work itself may have been found by its title;
   - *not found*: no archive answered with this work. It does not mean invented: books, guidelines and proceedings are often
     missing. *Not found with a DOI that no registry knows* is a strong sign of an invented or copied-wrong entry: tell the user,
     who decides;
   - a flagged number can be a misreading, a mistake of the paper or a method the check does not know; no flag is not a proof.
4. **Never complete a reference by guess**, nor pick "the one that looks right". Missing papers go to the user as a list: `read` uses
   only lawful open copies, and does not insist with a site that refuses.
5. **Quotations**: before handing over a text with quotations from the sources, run `quotes` on it and fix every CLOSE and ABSENT.
6. **Nothing is sent to an OCR, transcription or voice service.** No cloud options of the engines. A password-protected PDF opens a
   dialog on the Mac (not in a detached run, which says how to redo it): never ask for the password in the chat.
7. **Voices** are told apart by a model, as "Speaker 1", "Speaker 2" ("Voce 1" in Italian): do not put names on them unless the recording itself says who
   speaks, and say that quick exchanges can be attributed wrongly. A voice too many can appear: with the number known, `--voices N`.
   When subtitles came with the video, the text lists the words they write otherwise: listen again there before quoting.
8. Rebuilt slides belong to their authors: fine for study, permission needed for public use.
9. Identifiable patient data stay on the Mac: no copies to consumer clouds. The bibliography of a text that looks like a patient's is not sent to the archives.
10. The archives get only titles, names, years and identifiers of published works, at the pace each asks. Crossref answers
    faster to who gives an e-mail address: only if the user asks for it, they write it themselves in `~/.config/research-sources/mailto`.

## More

- Documents, OCR levels, exit codes, control sheet: `references/documents.md`. One document alone, without a folder:
  `python3 ~/.claude/skills/research-sources/documents/scripts/convert.py FILE -o out.md [--level L]`.
- Lectures, figures, charts, voices and subtitles, limits: `references/video.md`.
- What changed: `CHANGELOG.md`. Tests: `video/.venv/bin/python -m unittest discover -s tests`. Installation: `install.command`.
