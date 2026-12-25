# Lectures and recordings: slides, speech, figures, voices

`research.py read` calls the video engine by itself. This page is for finishing the work and for its limits.
`V=~/.claude/skills/research-sources/video`; the folder of a lecture is `sources/Sxx-...`, called `LECTURE` below.

## 1. What the engine does

Whisper large-v3-turbo writes the speech with the time of every word; the slides are found, straightened and read by OCR;
large tables are read by a second model and accepted only when the two readers agree; numbers with a unit said and written are
compared; the articles named on the slides or by voice are looked up. The slides become an editable PowerPoint, with the order of the
appearances. If a run stops, the same command resumes from the last finished step.

## 2. Alone, without a research folder

```bash
$V/.venv/bin/python $V/scripts/convert_video.py "VIDEO" --out "LECTURE" [--language it] [--offline] [--title "..."] [--lang it|en]
```

## 3. The part that is yours

With patient data in the video do not open the frames: leave figures undescribed and say so. Otherwise (the work files are in
`LECTURE/_work`; a folder read by version 1.0 or 1.1 had them in `_lavoro` under Italian names, and `research.py` renames them
the first time it opens the folder):

1. **Check the boxes.** `$V/.venv/bin/python $V/scripts/boxes.py "LECTURE/_work" /tmp/boxes.jpg --figures` draws the figures found
   (red), tables (green), text (blue), titles (pink). If a figure is cut or includes text, write the right boxes in
   `_work/boxes.json`: `{"52": [[0, 0.15, 1, 0.4]]}` (x, y, width, height from 0 to 1; empty list = no figure). A cut ECG
   trace or chart is always corrected.
2. **Describe the figures** listed under "Figures not yet described": open `slide/slide_NN.png` and write 1-4 sentences on the kind
   of figure, axes and units, groups, what it shows. Only values written in the figure; no estimate by eye, no diagnosis from a trace or an
   image. Save in `_work/descriptions.json`: `{"4": "text"}`.
3. **Charts** (optional), only if every value is written in the figure: `_work/charts.json`:
   `{"7": {"figure": 1, "kind": "bars", "categories": ["A","B"], "series": {"Group": [12, 30]}}}`; kinds `bars`, `lines`, `pie`.
4. **Compose again**: `$V/.venv/bin/python $V/scripts/convert_video.py --refresh "LECTURE" --title "..."` (with `--lang it` or `--lang en`, the language
   of the folder, when it is not the one of the Mac), then `research.py rebuild FOLDER`.
5. **Read "To check"** at the top of `lecture.md`: for every disagreement look at the slide and read the sentence again; say whether it
   is the speaker, the slide, the transcript or a false alarm (a rounding by voice). Do not correct the numbers in the text.

## 4. Recordings of voice: who speaks, subtitles

An interview, a podcast or a talk without slides becomes `text.md` (paragraphs with their minute), `transcript.srt` and
`transcript.vtt` (one sentence a line with its times: MAXQDA, ATLAS.ti and NVivo import them).

- **Voices.** A model cuts the speech where the voice changes (pyannote segmentation 3.0) and a second one takes the print of each
  voice (WeSpeaker ResNet34); voices cut too finely are joined again when their prints are alike. The text then says
  `**Speaker 1:**`, `**Speaker 2:**` (`**Voce 1:**` in Italian). `--voices 2` tells how many people speak: use it whenever the user knows. `--voices 0` leaves the
  voices out. To redo only this on a source already read: `read FOLDER FILE --again --voices 2` (the transcript is kept).
- **Subtitles as a second reading.** A file `NAME.srt` or `NAME.vtt` beside the recording (also `NAME.it.srt`), or the subtitles
  published with a downloaded video, are compared with what was heard: the text lists the words written otherwise, with their
  minute. The site's automatic captions are used only in the language spoken. Nothing is corrected: listen again there.
- Names are never given to the voices by the tool. One or two words that jump to another voice in the middle of a sentence are
  put back; a short answer ("Sì.") stays with who says it.

## 5. Limits to state

- The original animation is not known: the order of the appearances is rebuilt with the plain "Appear" effect.
- Pictures are straightened, with contrast and sharpness adjusted; no AI enlargement, which could invent details in an ECG or a CT.
- Slides seen only from afar, with unreadable text, are not recovered; now and then a room shot passes for a slide. What was left out is
  in `_work/slides.json`, key `discarded`.
- Tiny text inside figures can be misread: the picture is the reference.
- The comparison of voice and slides covers only numbers with a unit.
- Vertical and short videos are read as speech, with a frame at each change of scene and the words on screen: animated captions are read badly.
- Voices: on Italian test conversations built from read speech, 96 % of the speech went to the right person, and 99 % with the
  number of speakers told; in half of them one voice too many came out. Real talk, with people speaking over each other, is harder.
- Tested on MIT lectures in English and on a synthetic Italian one; not on real Italian lectures nor on videos filmed with a phone.
