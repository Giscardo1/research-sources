"""Checks that need no network and no model. Run: video/.venv/bin/python -m unittest discover -s tests"""
import os
import pathlib
import sys
import tempfile
import unittest

os.environ["RS_LANG"] = "it"   # the labels are checked in Italian, unless a test says otherwise
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "scripts"), os.path.join(HERE, "video", "scripts")]
import common  # noqa: E402
import numbers_check as nc  # noqa: E402
import passages as ps  # noqa: E402
import refs  # noqa: E402


class Numbers(unittest.TestCase):
    def kinds(self, t):
        return [x["kind"] for x in nc.check(t)["flags"]]

    def test_coherent_ratio_is_silent(self):
        r = nc.check("Mortality fell (HR 0.75, 95% CI 0.60 to 0.94; P=0.012).")
        self.assertEqual((r["seen"], r["flags"]), (1, []))

    def test_estimate_outside_interval(self):
        self.assertEqual(self.kinds("OR 2.75 (95% CI 1.10-1.90)"), ["interval"])

    def test_interval_and_p_disagree(self):
        self.assertEqual(self.kinds("hazard ratio 0.70 (95% CI 0.55-0.89; p = 0.34)"), ["p"])
        self.assertEqual(self.kinds("RR 1.10 (95% CI 0.80-1.51, P<0.001)"), ["p"])

    def test_lancet_dot_and_italian_comma(self):
        self.assertEqual(nc.check("HR 0·75 [95% CI 0·60–0·94]")["seen"], 1)
        r = nc.check("HR 0,75 (IC 95% 0,60-0,94; p=0,012)")
        self.assertEqual((r["seen"], r["flags"]), (1, []))

    def test_written_in_full(self):
        for t in ("hazard ratio [HR]: 0.60, 95% confidence interval [CI]: 0.41- 0.88; P = .009", "OR 12.0, 95% CI 4.59-\u00ad31", "(HR 0.74, 95% CI 0.60-\u00ad0.90, P < .001)"):
            self.assertEqual((nc.check(t)["seen"], nc.check(t)["flags"]), (1, []), t)

    def test_percentages(self):
        self.assertEqual(self.kinds("45/120 (37.5%) and 45 of 120 patients (37.5%)"), [])
        self.assertEqual(self.kinds("45/120 (73.5%)"), ["percentage"])
        self.assertEqual(self.kinds("blood pressure 120/80 (12%)"), [])
        self.assertEqual(self.kinds("12/37 (32%), 1/3 (33%), 2/3 (66%)"), [])   # truncation is accepted

    def test_statistics(self):
        self.assertEqual(self.kinds("t(28) = 2.20, p = .036"), [])
        self.assertEqual(self.kinds("t(28) = 2.20, p = .36"), ["statistic"])
        self.assertEqual(self.kinds("F(2, 57) = 4.10, p = .022; χ2(1) = 3.84, p = .05; r(48) = .30, p = .034"), [])
        self.assertEqual(self.kinds("χ2(1, N = 90) = 0.89, p < .001"), ["statistic"])


class Pages(unittest.TestCase):
    PAGES = {1: "The athlete with frequent premature ventricular beats needs an exercise test",
             2: "Cardiac magnetic resonance identifies late gadolinium enhancement of the left ventricle"}

    def test_page_of_each_block_and_marks(self):
        md = ("# Title\n\nThe athlete with frequent premature ventricular beats needs an exercise test\n\n"
              "Cardiac magnetic resonance identifies late gadolinium enhancement of the left ventricle\n")
        b = ps.document_passages(md, self.PAGES)
        self.assertEqual([x["page"] for x in b if len(x["text"]) > 20], [1, 2])
        out = ps.mark_pages(md, self.PAGES)
        self.assertIn("<!-- p. 2 -->\n\nCardiac magnetic", out)
        self.assertEqual(ps.mark_pages(out, self.PAGES), out)   # running twice changes nothing

    def test_paragraph_over_two_pages(self):
        md = "Intro\n\nThe athlete with frequent premature ventricular beats needs an exercise test. Cardiac magnetic resonance identifies late gadolinium enhancement of the left ventricle.\n"
        p = ps.document_passages(md, self.PAGES)[-1]
        self.assertEqual((p["page"], p["page2"], ps.where(p)), (1, 2, "pp. 1-2"))
        self.assertEqual([ps.place_of(p, x) for x in ("premature ventricular beats", "late gadolinium enhancement")], [1, 2])
        out = ps.mark_pages(md, self.PAGES)
        self.assertIn("<!-- p. 2 --> Cardiac magnetic", out)
        self.assertEqual(ps.mark_pages(out, self.PAGES), out)
        self.assertEqual(ps.MARK.sub("", out), md)
        self.assertEqual(ps.check_quote("identifies late gadolinium enhancement", ps.document_passages(out, self.PAGES))["page"], 2)

    def test_control_sheet_is_not_text(self):
        md = ("<!-- Scanned -->\n\n## Control sheet\n\n- p. 2 (RapidOCR): “Cardiac magnetic resonance identifies late gadolinium enhancement of the left ventricle”\n\n---\n\n"
              "The athlete with frequent premature ventricular beats needs an exercise test\n\nCardiac magnetic resonance identifies late gadolinium enhancement of the left ventricle\n")
        self.assertEqual([x["page"] for x in ps.document_passages(md, self.PAGES)], [1, 2])
        out = ps.mark_pages(md, self.PAGES)
        self.assertLess(out.index("---"), out.index("<!-- p. 1 -->"))
        self.assertLess(out.index("<!-- p. 1 -->"), out.index("<!-- p. 2 -->"))

    def test_text_of_no_page_has_no_page(self):
        b = ps.document_passages("Completely different sentence about renal stones and diet", self.PAGES)
        self.assertIsNone(b[0]["page"])


class Quotes(unittest.TestCase):
    P = [dict(sid="S01", page=4, text="Sudden cardiac death in young athletes is a rare but tragic event."),
         dict(sid="S01", page=5, text="Its incidence was 0.75 per 100 000 person-years.")]

    def test_exact_close_absent(self):
        self.assertEqual(ps.check_quote("rare but **tragic** event", self.P)["outcome"], "exact")
        r = ps.check_quote("Its incidence was 0.57 per 100 000 person-years", self.P)
        self.assertEqual((r["outcome"], r["page"]), ("close", 5))
        self.assertIn("0.57", r["note"])
        self.assertEqual(ps.check_quote("Coffee prevents every arrhythmia in marathon runners", self.P)["outcome"], "absent")

    def test_quotes_of_a_draft(self):
        self.assertEqual(ps.quotes_in("Dice «una frase di almeno quattro parole» e «due parole»."), ["una frase di almeno quattro parole"])


class References(unittest.TestCase):
    MD = ("# Paper\n\ntext\n\n## References\n\n1. Corrado D, Basso C, Schiavon M. Screening for hypertrophic cardiomyopathy in "
          "young athletes. N Engl J Med. 1998;339:364-9.\n2. Maron BJ, Pelliccia A. The heart of trained athletes: cardiac "
          "remodeling and the risks of sports. Circulation 2006;114:1633-44. doi:10.1161/CIRCULATIONAHA.106.613562\n\n"
          "## Publisher's note\n\nSpringer stays neutral.\n")

    def test_list(self):
        e = refs.printed_list(self.MD)
        self.assertEqual(len(e), 2)
        self.assertTrue(e[0].startswith("Corrado D") and e[1].endswith("613562"))

    def test_numbered_list_across_running_titles(self):
        md = ("## References\n\n1. Rossi M. First work on the heart. Heart 2001;1:1-9.\n2. Bianchi A. Second work on the heart. Heart 2002;2:1-9.\n\n"
              "## Review\n\n<!-- p. 8 -->\n\n3. Verdi G. Third work on the heart. Heart 2003;3:1-9.\n\n2019 The authors.\n\n4. Neri L. Fourth work on the heart. Heart 2004;4:1-9.\n")
        e = refs.printed_list(md)
        self.assertEqual([x[:5] for x in e], ["Rossi", "Bianc", "Verdi", "Neri "])
        self.assertTrue(e[2].endswith("3:1-9."))

    def test_mdpi_fields(self):
        c = refs.fields("Corrado, D.; Basso, C.; Thiene, G. Arrhythmogenic right ventricular cardiomyopathy. N. Engl. J. Med. 2017, 376, 61–72. [CrossRef]")
        self.assertEqual((c["author"], c["year"], c["volume"], c["page"]), ("Corrado", 2017, "376", "61"))
        self.assertIn("Arrhythmogenic right", c["title"])
        c = refs.fields("Zorzi, A.; Mastella, G. Burden of ventricular arrhythmias in middle-aged endurance athletes. Eur. J. Prev. Cardiol. 2018, 25, 2003–2011.")
        self.assertEqual((c["year"], c["volume"], c["page"]), (2018, "25", "2003"))

    def test_notice_kinds(self):
        m = {"title": ["A paper"], "updated-by": [{"type": "expression_of_concern", "DOI": "10.1/x"}, {"type": "correction", "DOI": "10.1/y"}]}
        self.assertEqual([n["kind"] for n in refs.notices(m)], ["concern", "correction"])
        self.assertEqual(refs.notices({"title": ["RETRACTED: A paper"]})[0]["kind"], "retraction")

    def test_export_only_what_an_archive_returned(self):
        w = [dict(state="verified", title="T", authors=["Rossi M"], year=2020, journal="J", doi="10.1/a"),
             dict(state="not found", text="Verdi 1999")]
        with tempfile.TemporaryDirectory() as d:
            refs.export(w, d + "/x")
            self.assertEqual(pathlib.Path(d, "x.ris").read_text().count("TY  -"), 1)
            self.assertIn("doi = {10.1/a}", pathlib.Path(d, "x.bib").read_text())


class Patients(unittest.TestCase):
    def test_identifiers(self):
        self.assertTrue(common.patient_hints("Paziente: Mario Rossi, nato il 12/03/1980"))
        self.assertTrue(common.patient_hints("C.F. RSSMRA80A01F205X"))
        self.assertTrue(common.patient_hints("Patient name: John Smith   MRN: 4455667"))
        self.assertFalse(common.patient_hints("Patients born before 1980 were excluded; patient age was 45 years."))


if __name__ == "__main__":
    unittest.main()
