"""The fixed lines and labels of a lecture in the two languages: the scripts write English, Italian is given when asked.
Run: video/.venv/bin/python -m unittest discover -s tests"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "scripts"), os.path.join(HERE, "video", "scripts")]
import language  # noqa: E402
import lecture  # noqa: E402

LINES = [   # (as the scripts write it, as an Italian reader gets it)
    ("Video: `a.mp4`, length 01:39, language it, 6 slides.", "Video: `a.mp4`, durata 01:39, lingua it, 6 slide."),
    ("## To check", "## Da controllare"),
    ("Voice and slide disagree here:", "Voce e slide non coincidono in questi punti:"),
    ("| Minute | Slide | Voice | Written on the slide | Sentence |", "| Minuto | Slide | Voce | Slide scritta | Frase |"),
    ("No disagreement found between the numbers with a unit said and written.", "Nessun disaccordo trovato fra i numeri con unità di misura detti e scritti."),
    ("Names heard in the voice and corrected with the spelling of the slides:", "Nomi trascritti dalla voce e corretti con la grafia delle slide:"),
    ("3 tiny labels inside the figures were read with little confidence: look at the picture.", "3 scritte minuscole dentro le figure sono lette con poca sicurezza: guarda l'immagine."),
    ("Words read with little confidence:", "Scritte lette con poca sicurezza:"),
    ("Table of slide 3, the two readers do not see the same numbers in: «12».", "Tabella della slide 3, i due lettori non leggono gli stessi numeri in: «12»."),
    ("Slide 3, cells seen by one reader only: «a».", "Slide 3, celle lette da un solo lettore: «a»."),
    ("Fixed text, the same on many slides, left out (logos, footers, windows left open): «MIT».", "Scritte fisse, uguali su molte slide, tolte dal contenuto (loghi, piè di pagina, finestre rimaste aperte): «MIT»."),
    ("Figures not yet described in words: slides 4, 7.", "Figure non ancora descritte a parole: slide 4, 7."),
    ("## Before the first slide", "## Prima della prima slide"),
    ("## Slide 2: no title", "## Slide 2: senza titolo"),
    ("Minutes 00:09–00:36.", "Minuti 00:09–00:36."),
    ("Minutes 00:09–00:36; again at 01:10, 01:30.", "Minuti 00:09–00:36; torna a 01:10, 01:30."),
    ("### Text of the slide", "### Testo della slide"),
    ("Words inside figure 1: V5; 25 mm/s.", "Scritte dentro la figura 1: V5; 25 mm/s."),
    ("(title only)", "(solo titolo)"),
    ("### What it shows", "### Che cosa si vede"),
    ("### Spoken explanation", "### Spiegazione a voce"),
    ("(none)", "(nessuna)"),
]


class Labels(unittest.TestCase):
    def setUp(self):
        self.keep, self.system = os.environ.get("RS_LANG"), language._system
        language._system = "en"   # as on a computer set to English: Italian only when asked

    def tearDown(self):
        language._system = self.system
        os.environ.pop("RS_LANG", None)
        if self.keep is not None:
            os.environ["RS_LANG"] = self.keep

    def test_every_fixed_line_of_a_lecture_has_its_italian(self):
        os.environ["RS_LANG"] = "it"
        for en, it in LINES:
            self.assertEqual(language.localize(en), it)
        self.assertEqual(language.localize("\n\n".join(en for en, _ in LINES)), "\n\n".join(it for _, it in LINES))

    def test_without_italian_asked_the_lines_stay_as_written(self):
        for lang in (None, "en"):
            os.environ.pop("RS_LANG", None)
            if lang:
                os.environ["RS_LANG"] = lang
            self.assertEqual([language.localize(en) for en, _ in LINES], [en for en, _ in LINES])

    def test_what_the_speaker_says_is_never_translated(self):
        os.environ["RS_LANG"] = "it"
        said = "[00:10] He wrote ## To check on the board, then (none) and Voice and slide disagree here: twice."
        self.assertEqual(language.localize(said), said)

    def test_a_unit_is_compared_in_english_and_shown_in_the_language_asked(self):
        self.assertEqual(lecture.measures("5 anni, poi 3 years e 2 giorni; 470 millisecondi"), {(5.0, "years"), (3.0, "years"), (2.0, "days"), (470.0, "ms")})
        os.environ["RS_LANG"] = "it"
        self.assertEqual([language.unit(u) for u in ("years", "days", "hours", "minutes", "ms", "%")], ["anni", "giorni", "ore", "minuti", "ms", "%"])
        os.environ["RS_LANG"] = "en"
        self.assertEqual([language.unit(u) for u in ("years", "days", "ms")], ["years", "days", "ms"])

    def test_headings_and_states_of_the_sheet_of_cited_articles(self):
        os.environ["RS_LANG"] = "it"
        self.assertEqual([language.cell(x) for x in ("State", "Citation as it appears in the video", "Volume and pages", "verified", "try again", "slide and voice", "N.", 2019, None)],
                         ["Stato", "Citazione come appare nel video", "Volume e pagine", "verificato", "da ricontrollare", "slide e voce", "N.", 2019, None])
        os.environ["RS_LANG"] = "en"
        self.assertEqual([language.cell(x) for x in ("State", "verified", "slide and voice")], ["State", "verified", "slide and voice"])


if __name__ == "__main__":
    unittest.main()
