# research-sources

A Claude skill for people who work on sources: it reads papers, scans, photos, slides, lectures, interviews, web pages and
identifiers (DOI, PMID, PMCID, arXiv) into one folder of Markdown, on your own Mac, and checks what can be checked.

- **Documents and OCR**: born-digital PDFs from their text layer, with their figures; scanned pages with one, two or four local
  OCR engines compared word by word; Office files and EPUB.
- **Lectures**: slides found in the video and rebuilt as Markdown and editable PowerPoint, speech with minutes, figures, tables.
- **Interviews, podcasts, short videos**: transcript with minutes, the voices told apart ("Speaker 1", "Speaker 2"), subtitles
  `.srt` and `.vtt` for MAXQDA, ATLAS.ti and NVivo, frames at the changes of scene, words on screen. Subtitles that come with a
  video are used as a second reading: the words they write otherwise are listed.
- **Open copies**: the publisher's text from Europe PMC with the open PDF for the page numbers, arXiv, the open copies listed by
  OpenAlex, the publisher's PDF when its licence is open. What is not open goes in a list of papers to obtain.
- **Search with page or minute**: every passage found carries `[S01, p. 5]` or `[S02, slide 3, 04:10]`; `look` shows the page.
- **Bibliography**: every cited work looked up on Crossref, PubMed, arXiv and DataCite. The index says which entries print
  another year, first author or title than the archive has, which DOI belongs to another work or to none, which work is cited
  twice, which is retracted. `.ris` and `.bib` carry the archive's records, with a note where the entry was different.
- **Numbers**: percentages, confidence intervals and P values recomputed; what does not add up is listed, never changed.
- **Quotations**: a draft's quotations compared with the sources.
- **Patients**: a text that carries a patient's identifiers is flagged and kept off the network.

Documents, images and voices are read on the Mac. The network is used for links, open copies and bibliographic look-ups; `--offline`
turns it off. The index and the labels are in English, or in Italian (`--lang it`, and by default on a Mac set to Italian); the sources can be
in any language the engines read.

## Install

It needs a Mac with Apple silicon, macOS 14 or later, about 18 GB free for the engines and their models, and Claude Code.

```bash
git clone https://github.com/Giscardo1/research-sources.git
open research-sources/install.command        # if macOS refuses the first time: right-click > Open
```

The installer copies the skill to `~/.claude/skills/research-sources`, builds its Python environments with
[uv](https://docs.astral.sh/uv/) and downloads the models once; an earlier copy is moved to `~/.claude/skills-old`. Then ask Claude Code,
for example: *"Read these papers and this lecture into a research folder"* or *"Check the references of this draft"*.

The same files are on the release page as one package, `research-sources.skill`, for those who also want the skill in the Claude app:
the readings still run on the Mac, where the installer must have been run.

## Without Claude

The skill is a command-line program that Claude drives; it works by itself too:

```bash
R=~/.claude/skills/research-sources/scripts/research.py
python3 $R read ~/Desktop/review paper1.pdf scan.jpg lecture.mp4 10.3390/jcm11010279 "arXiv:1706.03762"
python3 $R find ~/Desktop/review "premature ventricular beats"
python3 $R look ~/Desktop/review S01 p5
python3 $R --help
```

What Claude adds is in `SKILL.md`: when to ask, what to look at before quoting a number, how to say what a check found.

## What was measured

| Test | Result |
|---|---|
| 29 open-access cardiology papers and guidelines (PDF): paper recognised | 29 of 29 |
| Same papers: results recomputed (ratios, percentages) | 115 seen, 3 inconsistencies, all printed in the published papers |
| Same papers: page of 1205 passages of ten words | right in 99.5 % (97.8 % before the last correction, made on these papers) |
| Slides found in five MIT lectures (279 slides shown) | 276, with 2 wrong pictures |
| Speech, one MIT lecture against its official transcript | word error rate 6.8 % |
| Speech in Italian, 140 clips of old novels and poems read aloud (10 readers, 34 minutes) | word error rate 9.1 %; by reader from 2.9 % to 20.7 % (the worst on verse of the fourteenth century) |
| Voices, four Italian test conversations of 2 to 4 readers | 95.6 % of the speech to the right person; 99.5 % with the number of speakers told; one voice too many in two of the four |
| Cited works: 216 correct entries of 18 papers, with the DOI taken out of the text | 210 verified with the right DOI (206 in version 1.0.0), 2 more found with the right DOI, 2 not found; another record taken for the cited one: 1 (5 before) |
| 40 entries with the year made wrong | 38 found, and the difference said (before: all 40 "not found"); none accepted as right |
| 39 entries with the first author made wrong | 35 found, and the difference said; 1 accepted as right, because the archive's record has no authors (before: 13 accepted) |
| 36 entries with words of the title changed | none accepted without reason (before: 4); 4 found, and the difference said |
| 30 invented entries | 30 "not found", as before |

The slide figures were measured on the lectures also used for the last corrections: on a new video expect a little less. The test
conversations are made of read speech put in a row, without people speaking over each other: real talk is harder. The reference
check was corrected twice after looking at these same entries (the numbers above are those of the last run), so on other lists expect a little less.
Not tested on videos filmed with a phone nor on real lectures in Italian. OCR measurements: `documents/docs/test-bench.md`.

## Licence

Apache-2.0. Engines and models keep their own licences: `documents/THIRD_PARTY_LICENSES.md` and `THIRD_PARTY.md`.
