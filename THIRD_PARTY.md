# Third-party software of the video, speech and checks part

Installed from PyPI by `install.command`, not copied here. For the document engines see `documents/THIRD_PARTY_LICENSES.md`.

| Package | Used for | Licence |
|---|---|---|
| mlx-whisper, Whisper large-v3-turbo (OpenAI) | speech | MIT |
| sherpa-onnx (k2-fsa) | runs the two voice models | Apache-2.0 |
| imageio-ffmpeg (ships an FFmpeg program) | reading audio and video | BSD-2-Clause; FFmpeg is GPL/LGPL |
| yt-dlp | public videos from a link, with their subtitles | Unlicense |
| OpenCV, NumPy, SciPy, Pillow | images and statistics | Apache-2.0, BSD, HPND |
| RapidOCR, ONNX Runtime | words on slides and frames | Apache-2.0, MIT |
| python-pptx, openpyxl, lxml | PowerPoint, Excel, XML | MIT, MIT, BSD |
| RapidFuzz, wordfreq | comparing words | MIT, Apache-2.0 (word lists: CC BY-SA) |
| trafilatura | main text of a web page | Apache-2.0 |

## Voice models

Downloaded by `install.command` from the releases of sherpa-onnx into `video/models/voices/`, not copied here.

| Model | Used for | Licence |
|---|---|---|
| pyannote segmentation 3.0 (CNRS), converted to ONNX by sherpa-onnx | where the voice changes | MIT |
| WeSpeaker ResNet34-LM, trained on VoxCeleb | the print of each voice | CC BY 4.0: WeSpeaker states that its models follow the licence of their data, and VoxCeleb is CC BY 4.0 |

Wang H. et al., "Wespeaker: a research and production oriented speaker embedding learning toolkit", ICASSP 2023.

## Ideas taken from other tools

No code was copied. What these tools do well was looked at and done again here:

- RefChecker (Mark Russinovich): saying for each entry what is printed and what the archive has, a wrong year as a warning and
  not as an absence, the export of the corrected records.
- The Claude skills verify-refs, manage-refs, fulltext-retrieval and deidentify: an identifier that exists nowhere and the
  duplicates of a list as findings of their own; citation keys for pandoc; the order of the open routes to a paper, never
  around a paywall; the Italian fiscal code with letters in place of digits.
- aTrain and noScribe: speech and speaker detection on one's own computer, transcripts with times for MAXQDA, ATLAS.ti, NVivo.
- paper-parse, pdf-extract, nature-reader: the figures of a PDF saved beside its text.
- video-to-slides (PeterPanSwift, MIT): the share of the most common colour, to tell a slide from a room shot.

Bibliographic data: Crossref, PubMed (NLM), Europe PMC, arXiv, OpenAlex, DataCite; doi.org says whether a DOI is registered.
Test recordings (not copied here): Multilingual LibriSpeech, Italian part.
