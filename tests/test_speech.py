"""Recordings: who says what, subtitles for the tools of qualitative analysis, captions as a second reading.
No model and no network. Run: video/.venv/bin/python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "scripts"), os.path.join(HERE, "video", "scripts")]
os.environ["RS_LANG"] = "it"
import speech  # noqa: E402


def sentence(t0, *words):
    """A sentence as the transcription gives it: words of 0.4 s one after the other."""
    W = [[round(t0 + .4 * i, 2), round(t0 + .4 * i + .4, 2), " " + w, 1.0] for i, w in enumerate(words)]
    return dict(t0=t0, t1=W[-1][1], text=" ".join(words), words=W)


SEG = [sentence(0.0, "Buongiorno", "dottore."),               # 0.0-0.8
       sentence(1.0, "Lo", "studio", "ha", "arruolato", "45", "atleti."),   # 1.0-3.4, "arruolato" 2.2-2.6
       sentence(4.0, "Secondo", "lei", "perché", "succede?"),              # 4.0-5.6, "perché" from 4.8
       sentence(6.0, "Il", "rimodellamento", "è", "la", "spiegazione.")]   # 6.0-8.0


class Voices(unittest.TestCase):
    def said(self, who, seg=SEG):
        return [(s["voice"], s["text"]) for s in speech.by_voice(seg, who)]

    def test_each_sentence_gets_its_voice(self):
        self.assertEqual(self.said([(0.0, 5.7, 0), (5.9, 8.1, 1)]), [(1, "Buongiorno dottore."), (1, "Lo studio ha arruolato 45 atleti."), (1, "Secondo lei perché succede?"), (2, "Il rimodellamento è la spiegazione.")])

    def test_voices_are_numbered_as_they_appear(self):
        self.assertEqual([v for v, _ in self.said([(0.0, 5.7, 7), (5.9, 8.1, 2)])], [1, 1, 1, 2])

    def test_a_sentence_said_by_two_is_cut_where_the_voice_changes(self):
        self.assertEqual(self.said([(0.0, 4.75, 0), (4.8, 8.1, 1)])[2:4], [(1, "Secondo lei"), (2, "perché succede?")])

    def test_a_flicker_of_one_word_is_not_a_change(self):
        self.assertEqual({v for v, _ in self.said([(0.0, 2.2, 0), (2.2, 2.6, 1), (2.6, 8.1, 0)])}, {None})   # one voice in the end: no labels

    def test_a_flicker_between_two_real_voices(self):
        self.assertEqual([v for v, _ in self.said([(0.0, 2.2, 0), (2.2, 2.6, 1), (2.6, 5.7, 0), (5.9, 8.1, 1)])], [1, 1, 1, 2])

    def test_a_short_answer_is_a_change(self):
        seg = SEG[:3] + [sentence(5.8, "Sì.")] + [sentence(6.6, "Il", "rimodellamento", "è", "la", "spiegazione.")]
        self.assertEqual([v for v, _ in self.said([(0.0, 5.7, 0), (5.75, 6.3, 1), (6.5, 9.0, 0)], seg)], [1, 1, 1, 2, 1])

    def test_one_voice_or_none_gives_no_labels(self):
        self.assertEqual({v for v, _ in self.said([])}, {None})
        self.assertEqual({v for v, _ in self.said([(0, 9, 0)])}, {None})

    def test_a_transcript_without_word_times_keeps_whole_sentences(self):
        seg = [dict(t0=0.0, t1=2.0, text="Prima frase."), dict(t0=3.0, t1=5.0, text="Seconda frase.")]
        self.assertEqual(self.said([(0, 2.4, 0), (2.6, 5, 1)], seg), [(1, "Prima frase."), (2, "Seconda frase.")])


class Subtitles(unittest.TestCase):
    def test_srt_and_vtt_with_the_voices(self):
        S = speech.by_voice(SEG, [(0.0, 5.7, 0), (5.9, 8.1, 1)])
        self.assertTrue(speech.subtitles(S, "srt").startswith("1\n00:00:00,000 --> 00:00:00,800\nVoce 1: Buongiorno dottore.\n\n2\n00:00:01,000 --> 00:00:03,400\n"))
        self.assertTrue(speech.subtitles(S, "vtt").startswith("WEBVTT\n\n00:00:00.000 --> 00:00:00.800\n<v Voce 1>Buongiorno dottore.\n\n"))

    def test_without_voices_no_label(self):
        self.assertIn("\nBuongiorno dottore.\n", speech.subtitles(speech.by_voice(SEG, []), "srt"))

    def test_hours(self):
        self.assertIn("01:01:01,500 --> 01:01:02,300", speech.subtitles(speech.by_voice([sentence(3661.5, "Dopo", "un'ora.")], []), "srt"))


class Captions(unittest.TestCase):
    ROLLING = ("WEBVTT\nKind: captions\nLanguage: it\n\n00:00:00.000 --> 00:00:02.000 align:start position:0%\n \nbuongiorno<00:00:00.400><c> dottore</c>\n\n"
               "00:00:02.000 --> 00:00:02.010 align:start position:0%\nbuongiorno dottore\n \n\n"
               "00:00:02.010 --> 00:00:04.000 align:start position:0%\nbuongiorno dottore\nlo<00:00:02.400><c> studio</c><00:00:02.800><c> ha</c><00:00:03.000><c> arruolato</c>\n")

    def test_rolling_captions_are_read_once(self):
        self.assertEqual(" ".join(t for _, _, t in speech.cues(self.ROLLING)), "buongiorno dottore lo studio ha arruolato")

    def test_srt(self):
        self.assertEqual(speech.cues("1\n00:00:01,000 --> 00:00:02,500\nBuongiorno <i>dottore</i>.\n\n2\n00:00:03,000 --> 00:00:04,000\n- Lo studio.\n"), [(1.0, 2.5, "Buongiorno dottore."), (3.0, 4.0, "- Lo studio.")])

    def test_what_the_captions_write_otherwise(self):
        heard = [[2.0, 2.6, " ruolato", 1], [2.6, 3.2, " 45", 1], [3.2, 4.0, " atleti.", 1], [4.5, 5.0, " Poi", 1], [5.0, 5.5, " perché", 1], [5.5, 6.0, " basta.", 1]]
        self.assertEqual(speech.second_reading(heard, [(2.0, 4.0, "arruolato 45 atleti"), (4.5, 6.0, "poi perche basta")]), [(2.0, "ruolato", "arruolato")])

    def test_digits_or_words_separators_and_apostrophes_are_not_differences(self):
        heard = [[0, .4, " Ne", 1], [.4, .8, " servono", 1], [.8, 1.2, " 4,", 1], [1.2, 1.6, " su", 1], [1.6, 2.0, " 300", 1], [2.0, 2.4, " 000,", 1], [2.4, 2.8, " l", 1], [2.8, 3.2, " 'occhio.", 1]]
        self.assertEqual(speech.second_reading(heard, [(0, 3.2, "ne servono quattro su 300.000 l'occhio")]), [])
        self.assertEqual(speech.second_reading(heard, [(0, 3.2, "ne servono cinque su 300.000 l'orecchio")]), [(0.8, "4", "cinque"), (2.8, "occhio", "orecchio")])

    def test_captions_that_say_less_are_not_differences(self):
        heard = [[0.0, .4, " Allora,", 1], [.4, .8, " ehm,", 1], [.8, 1.2, " lo", 1], [1.2, 1.6, " studio", 1], [1.6, 2.0, " continua.", 1]]
        self.assertEqual(speech.second_reading(heard, [(0.0, 2.0, "Lo studio continua.")]), [])


class Beside(unittest.TestCase):
    """Subtitle files beside a recording: which one is taken, and what the comparison says."""
    T = dict(language="it", segments=[sentence(2.0, "Ha", "ruolato", "45", "atleti."), sentence(5.0, "Poi", "basta.")])

    def folder(self, d, **files):
        for n, text in dict({"talk.mp4": ""}, **files).items():
            with open(os.path.join(d, n.replace("_", ".")), "w", encoding="utf-8") as f:
                f.write(text)
        return os.path.join(d, "talk.mp4")

    def srt(self, *lines):
        return "".join(f"{i}\n00:00:0{2 + 3 * (i - 1)},000 --> 00:00:0{4 + 3 * (i - 1)},000\n{x}\n\n" for i, x in enumerate(lines, 1))

    def test_the_file_in_the_language_spoken_is_taken(self):
        with tempfile.TemporaryDirectory() as d:
            f = self.folder(d, talk_en_vtt="WEBVTT\n\n00:02.000 --> 00:04.000\nHe enrolled 45 athletes\n", talk_it_srt=self.srt("Ha arruolato 45 atleti."), other_it_srt=self.srt("Altro."))
            self.assertEqual(speech.captions(f, "it")[1], [(2.0, 4.0, "Ha arruolato 45 atleti.")])
            self.assertIsNone(speech.captions(f, "de"))
            self.assertIsNone(speech.captions(os.path.join(d, "nothing.mp4"), "it"))

    def test_the_comparison_lists_the_words_written_otherwise(self):
        with tempfile.TemporaryDirectory() as d:
            said = "\n".join(speech.compared(self.T, self.folder(d, talk_srt=self.srt("Ha arruolato 45 atleti.", "Poi basta."))))
            self.assertIn("[00:02] sentito «ruolato» · sottotitoli «arruolato»", said)
            self.assertEqual(said.count("sentito"), 1)

    def test_subtitles_that_do_not_follow_the_speech_are_not_compared(self):
        with tempfile.TemporaryDirectory() as d:
            said = "\n".join(speech.compared(self.T, self.folder(d, talk_srt=self.srt("He enrolled forty-five athletes.", "Then nothing else."))))
            self.assertIn("non seguono", said)
            self.assertNotIn("sentito", said)

    def test_no_subtitles_nothing_said(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(speech.compared(self.T, self.folder(d)), [])


if __name__ == "__main__":
    unittest.main()
