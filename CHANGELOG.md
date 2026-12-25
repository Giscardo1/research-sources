# Changelog

## 1.2.0 (25 December 2026)

The code is in English throughout, like its documentation: the lecture engine (modules, functions, keys of its work files,
options, messages) was written with Italian names. What is read and checked does not change: the same sources give the same
texts, index, tables and records, in both languages (compared file by file before and after).

- **Language of the outputs.** Index and labels are in English; in Italian with `--lang it`, and without asking on a computer
  set to Italian. Before: Italian unless `--lang en`.
- **Names.** A lecture is `lecture.md` (was `lezione.md`), its pictures are in `images/`, its sheet `cited_articles.xlsx`; the
  work files are in `_work/`. Engine: `convert_video.py --out --language --offline --title --refresh --lang`. The files that Claude
  writes for a lecture are `descriptions.json`, `boxes.json` and `charts.json`
  (`{"figure": 1, "kind": "bars|lines|pie", "categories": [...], "series": {...}}`).
- **Folders of versions 1.0 and 1.1** go on working: their work files are renamed, with their keys, the first time the folder
  is opened; the texts a person opens keep the names they had.
- In English, the note of a lecture's citation said "non agree" for "disagree"; the kinds of patient data seen in a text and
  the box that stands for a picture in a rebuilt slide were in Italian. In a table of disagreements between voice and slide,
  years, days, hours and minutes were always written in Italian.
- The tests do not depend on the language of the computer.

## 1.1.0 (24 December 2026)

Version 1.0.0 was tested again from the start, and compared with what similar tools do (RefChecker, the Claude skills
verify-refs, manage-refs and fulltext-retrieval, aTrain, noScribe, the PDF skills that save figures). Measures: `README.md`.

### Cited works

- **Found with differences.** A work that the archive has, but printed with another year, another first author or other
  words in the title, is no longer "not found" nor silently accepted: the index says what is printed and what the archive
  has. The exported record is the archive's, with a note.
- **Wrong DOI.** A printed DOI that leads to another work no longer stops the check: the work is searched by its title, and
  the wrong DOI is reported beside the right one. A DOI that no registry knows (asked to doi.org) is said to be so.
- DOIs outside Crossref are checked at DataCite (data sets, software, theses). A DOI cut in two by the end of a line is
  put together. arXiv DOIs are recognised.
- The correction of a paper, or a reply to it, is not taken for the paper. Another paper of the same authors and year, in
  another place of the journal, is not "verified". Of two records with one title (a translation, a guideline printed in two
  journals) the one with the printed journal, volume and page is taken. "2019 update" is not "2020 update".
- A record that PubMed finds by year, volume and page is judged like the others: it was accepted without looking at the author.
- When Crossref and the entry disagree on the year or on the first author, PubMed is asked too: an old paper that Crossref
  dates from the day it went online, or files under another name, is not reported as a mistake of the entry.
- The same text in another journal, with another volume and page (a translation of a guideline, a reprint), is not given as
  the cited work: the cited edition is searched by its volume and page, and if it is not found the difference is said.
- The title of an entry with a long list of authors is read after "et al."; a word cut by the end of a line of the page
  ("find- ings") is put together again.
- The same work under two numbers of one list is marked.
- A DOI that the publisher's list gives to an entry printed without one counts only when its record carries the printed
  title, or the printed volume and first page. Two papers of one group in one year were paired by their words in common,
  and the entry came out "verified" with the record of the other. Part 2 of a paper is not paired with Part 1.
- The archives are asked at the pace they ask (Crossref one request a second, arXiv one every three), and no question is
  asked twice within a week. Each source has ten minutes (`--refs-minutes`); `rebuild` goes on from where time ended.
  An archive that does not answer is not taken for a work that does not exist.
- `cited.bib` and `sources.bib` give citation keys, shown in the index and in the Excel file, for pandoc (`[@key]`).

### The tool

- `look FOLDER S01 p5` (or `"slide 3"`, `12:30`) saves the picture of a page, of a slide or of a moment of a recording.
- `find`, `quotes`, `status`, `rebuild` on a folder never read give a message instead of an error, and create nothing.
- The same file given twice, or the same content under two names, is one source.
- `status` says "finished" only when the index is written.
- A link to an ordinary site is read as a page, also when the video downloader knows the site; `--media` takes its video.
  A link to a Word, PowerPoint or EPUB file is read as that document.
- A detached run never waits for a password dialog: it says how to redo that file.
- The list of cited works that the publisher deposited is kept, so that `rebuild` checks with it too.

### Documents

- The figures of a PDF with its own text are saved beside the text, as those of scans already were.
- A paper asked by DOI, PMID or PMCID gets the publisher's text and, when there is one, the open PDF for the page numbers
  and for `look`. The publisher's own PDF is taken when its licence is open. Sites that turn scripts away are not asked.

### Recordings

- **Who speaks.** The voices of an interview are told apart, on the Mac: "Voce 1", "Voce 2". `--voices 2` when the number is known.
- `transcript.srt` and `transcript.vtt` for MAXQDA, ATLAS.ti, NVivo and any player.
- Subtitles beside a recording, or published with a downloaded video, are compared with what was heard: the words written
  otherwise are listed with their minute.

### Privacy

- An Italian fiscal code with letters in place of digits is recognised as a patient's identifier.
- Nothing new leaves the Mac. Crossref answers faster to who gives an e-mail address: the skill never does it by itself.

### Not done

- Tables as Excel sheets, and the removal of the line numbers of manuscripts under review.
- A test on a real Italian lecture and on recordings where people speak over each other.
