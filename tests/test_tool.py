"""The command-line tool and the reference check, with archives that are faked: no network, no model.
Run: video/.venv/bin/python -m unittest discover -s tests"""
import argparse
import contextlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

os.environ["RS_LANG"] = "it"   # the labels are checked in Italian, unless a test says otherwise
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "scripts"), os.path.join(HERE, "video", "scripts")]
import common  # noqa: E402
import fetch  # noqa: E402
import language  # noqa: E402
import legacy  # noqa: E402
import output  # noqa: E402
import refs  # noqa: E402
import research  # noqa: E402
from rapidfuzz import fuzz  # noqa: E402


def work(doi, title, authors, year, journal="Heart", volume="1", page="1-9", **more):
    """A record as Crossref gives it."""
    return dict({"DOI": doi, "title": [title], "issued": {"date-parts": [[year]]}, "container-title": [journal], "volume": volume, "page": page,
                 "type": "journal-article", "author": [dict(family=a.split()[0], given=" ".join(a.split()[1:])) for a in authors]}, **more)


class Archive:
    """Answers like Crossref, PubMed and doi.org, for the works it is given."""

    def __init__(self, works, registered=(), datacite=None, silent=(), pubmed=()):
        self.works, self.registered, self.asked = {w["DOI"].lower(): w for w in works}, {d.lower() for d in registered}, []
        self.datacite, self.silent, self.pubmed = datacite or {}, silent, list(pubmed)   # pubmed: [dict(pmid, title, authors, journal, year, volume, pages, doi)]

    def __call__(self, url):
        self.asked.append(url)
        u = urllib.parse.unquote(url)
        if any(x in u for x in self.silent):   # the archive does not answer
            refs.art.ERR.append("silent")
            return None
        if "api.datacite.org/dois/" in u:
            a = self.datacite.get(u.split("/dois/")[1].lower())
            return json.dumps({"data": {"attributes": a}}).encode() if a else None
        if "query.bibliographic=" in u:
            q = u.split("query.bibliographic=")[1].split("&")[0].lower()
            hits = sorted(self.works.values(), key=lambda w: -fuzz.partial_ratio(w["title"][0].lower(), q))[:4]
            return json.dumps({"message": {"items": hits}}).encode()
        if "api.crossref.org/works?" in u:
            dois = [d.lower() for d in re.findall(r"doi:([^,&]+)", u.split("filter=")[1])] if "filter=" in u else []
            return json.dumps({"message": {"items": [self.works[d] for d in dois if d in self.works]}}).encode()
        if "api.crossref.org/works/" in u:
            d = u.split("/works/")[1].lower()
            return json.dumps({"message": self.works[d]}).encode() if d in self.works else None
        if "doi.org/api/handles/" in u:
            d = u.split("/handles/")[1].lower()
            return b'{"responseCode": 1}' if d in self.works or d in self.registered or d in self.datacite else None
        page = lambda x: x["pages"].split("-")[0]
        if "esearch" in u:   # by DOI, or by volume and first page
            term = u.split("term=")[1].lower()
            ids = [x["pmid"] for x in self.pubmed if x.get("doi") and x["doi"].lower() + "[doi]" in term or f"{x['volume']}[vi]" in term and f"{page(x)}[pg]" in term]
            return json.dumps({"esearchresult": {"idlist": ids}}).encode()
        if "esummary" in u:
            ids = u.split("id=")[1].split(",")
            res = {x["pmid"]: dict(title=x["title"], authors=[dict(name=a) for a in x["authors"]], fulljournalname=x["journal"], source=x["journal"], pubdate=str(x["year"]), epubdate="", volume=x["volume"], pages=x["pages"],
                                   articleids=[dict(idtype="doi", value=x["doi"])] if x.get("doi") else [], pubtype=[]) for x in self.pubmed if x["pmid"] in ids}
            for x in self.pubmed:   # the year it went online, when it is another one
                if x["pmid"] in res and x.get("epub"):
                    res[x["pmid"]]["epubdate"] = str(x["epub"])
            return json.dumps({"result": dict(res, uids=list(res))}).encode()
        if "ecitmatch" in u:   # |year|volume|page|author|key| -> the same with the PMID
            rows = []
            for ln in u.split("bdata=")[1].split("\r"):
                p = ln.split("|")
                m = next((x for x in self.pubmed if len(p) > 3 and (str(x["year"]), x["volume"], page(x)) == (p[1], p[2], p[3])), None)
                rows.append("|".join(p[:6]) + "|" + (m["pmid"] if m else "NOT_FOUND"))
            return "\n".join(rows).encode()
        return None


A_DOI, B_DOI = "10.1001/jama.296.13.1593", "10.1016/j.hrthm.2018.08.029"
WORKS = [work(A_DOI, "Trends in sudden cardiovascular death in young competitive athletes after implementation of a preparticipation screening program", ["Corrado D", "Basso C"], 2006, "JAMA", "296", "1593-1601"),
         work(B_DOI, "Predictive value of exercise testing in athletes with ventricular ectopy evaluated by cardiac magnetic resonance", ["Cipriani A", "Zorzi A"], 2019, "Heart Rhythm", "16", "239-248")]
A = "Corrado D, Basso C. Trends in sudden cardiovascular death in young competitive athletes after implementation of a preparticipation screening program. JAMA 2006;296:1593-1601."
B = "Cipriani A, Zorzi A. Predictive value of exercise testing in athletes with ventricular ectopy evaluated by cardiac magnetic resonance. Heart Rhythm 2019;16:239-248."


class Check(unittest.TestCase):
    def cited(self, *entries, registered=(), works=None, datacite=None, silent=(), pubmed=(), paper=None, **kw):
        old, refs.art.http_get = refs.art.http_get, Archive(WORKS if works is None else works, registered, datacite, silent, pubmed)
        self.archive = refs.art.http_get
        try:
            return refs.cited("## References\n\n" + "\n".join(f"{i}. {e}" for i, e in enumerate(entries, 1)) + "\n", paper, say=lambda *a: None, **kw)
        finally:
            refs.art.http_get = old

    def test_right_entry(self):
        x = self.cited(A)[0]
        self.assertEqual((x["state"], x["doi"].lower(), x["diff"]), ("verified", A_DOI, []))

    def test_year_printed_wrong(self):
        x = self.cited(A.replace("2006", "2001"))[0]
        self.assertEqual((x["state"], x["doi"].lower()), ("differs", A_DOI))
        self.assertEqual(x["diff"], [dict(field="year", printed=2001, archive=2006)])

    def test_first_author_printed_wrong(self):
        x = self.cited(A.replace("Corrado D", "Maron BJ"))[0]
        self.assertEqual((x["state"], [d["field"] for d in x["diff"]], x["diff"][0]["archive"]), ("differs", ["first author"], "Corrado D"))

    def test_same_title_by_someone_else_in_another_year_is_not_the_work(self):
        x = self.cited(A.replace("Corrado D, Basso C", "Verdi G").replace("2006", "1990"))[0]
        self.assertEqual(x["state"], "not found")

    def test_doi_of_another_work(self):
        x = self.cited(A + " doi:" + B_DOI)[0]
        self.assertEqual((x["state"], x["doi"].lower(), x["wrong_doi"]["doi"]), ("wrong DOI", A_DOI, B_DOI))
        self.assertIn("Predictive value", x["wrong_doi"]["title"])

    def test_doi_that_no_registry_knows(self):
        x = self.cited(A + " doi:10.1001/jama.296.13.9999")[0]
        self.assertEqual((x["state"], x["doi"].lower(), x["wrong_doi"]), ("wrong DOI", A_DOI, dict(doi="10.1001/jama.296.13.9999", title=None)))

    def test_doi_registered_outside_crossref(self):
        x = self.cited("Rossi M. Electrocardiograms of five hundred athletes collected in Monza: a data set. Zenodo 2021. doi:10.5281/zenodo.123456", registered=["10.5281/zenodo.123456"])[0]
        self.assertEqual((x["state"], x["doi"]), ("probable", "10.5281/zenodo.123456"))

    def test_doi_broken_by_a_space_in_the_text(self):
        x = self.cited(B + " doi: 10.1016/j.hrthm.20 18.08.029")[0]
        self.assertEqual((x["state"], x["doi"].lower(), x.get("wrong_doi")), ("verified", B_DOI, None))

    def test_invented_entry(self):
        x = self.cited("Bianchi M, Russo G. Prognostic value of T-wave inversion in paralympic athletes: a multicentre registry. Eur J Sports Cardiol 2019;12:345-52.")[0]
        self.assertEqual(x["state"], "not found")

    def test_time_limit_leaves_the_rest_for_later(self):
        X = self.cited(A, B, minutes=-1)
        self.assertEqual([(x["state"], x.get("later")) for x in X], [("not checked", True)] * 2)
        self.assertFalse([u for u in self.archive.asked if "query.bibliographic" in u])

    def test_fields(self):
        c = refs.fields(B + " doi: 10.1016/j.hrthm.20 18.08.029")
        self.assertEqual((c["doi"], c["doi2"]), ("10.1016/j.hrthm.20", B_DOI))
        self.assertEqual(refs.fields("Vaswani A. Attention is all you need. 2017. https://doi.org/10.48550/arXiv.1706.03762")["arxiv"], "1706.03762")

    def test_year_in_the_title_is_not_the_year_of_the_work(self):
        r = refs.record(work("10.1093/eurheartj/ehaa605", "2020 ESC Guidelines on sports cardiology and exercise in patients with cardiovascular disease", ["Pelliccia A"], 2021))
        ok = refs.fields("Pelliccia A, et al. 2020 ESC Guidelines on sports cardiology and exercise in patients with cardiovascular disease. Eur Heart J 2021;42:17-96.")
        bad = refs.fields("Pelliccia A, et al. 2020 ESC Guidelines on sports cardiology and exercise in patients with cardiovascular disease. Eur Heart J 2016;42:17-96.")
        self.assertEqual((refs.judge(ok, r)[0], refs.judge(bad, r)[0]), ("verified", "differs"))

    def test_of_two_records_with_one_title_the_one_of_the_printed_journal_is_taken(self):
        w = [work("10.15829/1560-4071-2021-4488", WORKS[0]["title"][0], ["Corrado D", "Basso C"], 2007, "Russian Journal of Cardiology", "26", "4488"), WORKS[0]]   # a translation, listed first
        x = self.cited(A, works=w)[0]
        self.assertEqual((x["state"], x["doi"].lower()), ("verified", A_DOI))

    PM = dict(pmid="17018804", title=WORKS[0]["title"][0], authors=["Corrado D", "Basso C"], journal="JAMA", year=2006, volume="296", pages="1593-1601", doi=A_DOI)

    def test_a_record_found_by_volume_and_page_is_judged_like_the_others(self):
        x = self.cited(A.replace("Corrado D", "Maron BJ"), works=[], pubmed=[self.PM])[0]
        self.assertEqual((x["state"], x["diff"], x["pmid"]), ("differs", [dict(field="first author", printed="Maron", archive="Corrado D")], "17018804"))
        x = self.cited(A, works=[], pubmed=[self.PM])[0]
        self.assertEqual((x["state"], x["diff"], x["archive"]), ("verified", [], "PubMed"))

    def test_surname_of_two_words_printed_by_its_last_one(self):
        w = [dict(work("10.1016/j.hrthm.2013.10.055", "Ventricular premature depolarization QRS duration as a new marker of risk for the development of cardiomyopathy", [], 2014, "Heart Rhythm", "11", "299-306"),
                  author=[dict(family="Carballeira Pol", given="Lidia"), dict(family="Deyell", given="Marc W")])]
        x = self.cited("Pol LC, Deyell MW. Ventricular premature depolarization QRS duration as a new marker of risk for the development of cardiomyopathy. Heart Rhythm 2014;11:299-306.", works=w)[0]
        self.assertEqual((x["state"], x["diff"]), ("verified", []))

    def test_old_paper_that_the_archive_dates_from_when_it_went_online(self):
        e = "Bjornstad H, Storstein L. Ambulatory electrocardiographic findings in top athletes, athletic students and control subjects. Cardiology 1994;84:42-50."
        w = [work("10.1159/000176327", "Ambulatory Electrocardiographic Findings in Top Athletes, Athletic Students and Control Subjects", ["Bjornstad H", "Storstein L"], 2008, "Cardiology", "84", "42-50")]
        pm = dict(pmid="8149388", title=w[0]["title"][0], authors=["Bjornstad H", "Storstein L"], journal="Cardiology", year=1994, volume="99", pages="1-9", doi="10.1159/000176327")   # found by its DOI only
        x = self.cited(e, works=w, pubmed=[pm])[0]
        self.assertEqual((x["state"], x["year"], x["pmid"], x["diff"]), ("verified", 1994, "8149388", []))
        self.assertEqual(self.cited(e, works=w)[0]["state"], "differs")   # PubMed does not have it: the difference is said

    def test_title_printed_with_other_words_is_a_difference(self):
        pm = dict(pmid="32380253", title="Exercise-induced oxidative stress: Friend or foe?", authors=["Powers SK", "Deminice R"], journal="J Sport Health Sci", year=2020, volume="9", pages="415-425", doi="10.1016/j.jshs.2020.04.001")
        x = self.cited("Powers SK, Deminice R. opportunity oxidative stress: Idiopathic or foe? J Sport Health Sci 2020;9:415-425.", works=[], pubmed=[pm])[0]
        self.assertEqual((x["state"], [d["field"] for d in x["diff"]], x["pmid"]), ("differs", ["title"], "32380253"))
        x = self.cited("Powers SK, et al. J Sport Health Sci 2020;9:415-425.", works=[], pubmed=[pm])[0]   # a style without titles: nothing differs
        self.assertEqual((x["state"], x["diff"]), ("verified", []))

    def test_soft_hyphen_left_by_the_page_is_taken_away(self):
        self.assertIn("electrocardiographic findings in", refs.printed_list("## References\n\n1. Rossi M. Ambulatory electrocardiographic find\u00ad ings in athletes. Heart 2019;1:2-3.\n")[0])

    def test_title_after_a_long_list_of_authors(self):
        c = refs.fields("Corrado D, van Tintelen JP, McKenna WJ, Hauer RN, Anastasakis A, Asimaki A et al. Arrhythmogenic right ventricular cardiomyopathy: evaluation of the current diagnostic criteria and differential diagnosis. Eur Heart J 2019;41:1414-29.")
        self.assertEqual(c["title"], "Arrhythmogenic right ventricular cardiomyopathy: evaluation of the current diagnostic criteria and differential diagnosis")

    def test_first_author_that_only_one_archive_has_otherwise(self):
        e, d = "Rosenbaum MB. Classification of ventricular extrasystoles according to form. J Electrocardiol 1969;2:289-297.", "10.1016/s0022-0736(69)80091-9"
        w = [work(d, "Classification of ventricular extrasystoles according to form", ["Kezdi P"], 1969, "Journal of Electrocardiology", "2", "289-297")]
        pm = dict(pmid="5367885", title=w[0]["title"][0], authors=["Rosenbaum MB"], journal="J Electrocardiol", year=1969, volume="99", pages="1-9", doi=d)   # found by its DOI only
        x = self.cited(e, works=w, pubmed=[pm])[0]
        self.assertEqual((x["state"], x["authors"], x["diff"]), ("verified", ["Rosenbaum MB"], []))
        self.assertEqual(self.cited(e, works=w)[0]["state"], "differs")

    def test_a_translation_is_not_the_cited_edition(self):
        t = "2020 ESC Guidelines on sports cardiology and exercise in patients with cardiovascular disease"
        e = "Pelliccia A, Sharma S, Gati S. " + t + ". Eur Heart J 2020;42:17-96."
        w = [work("10.15829/1560-4071-2021-4488", t, ["Pelliccia A", "Sharma S"], 2021, "Russian Journal of Cardiology", "26", "4488")]
        x = self.cited(e, works=w)[0]
        self.assertEqual((x["state"], [d["field"] for d in x["diff"]], x["doi"]), ("differs", ["place"], "10.15829/1560-4071-2021-4488"))
        self.assertIn("Russian Journal of Cardiology 26:4488", x["diff"][0]["archive"])
        pm = dict(pmid="32860412", title=t, authors=["Pelliccia A", "Sharma S"], journal="Eur Heart J", year=2021, epub=2020, volume="42", pages="17-96", doi="10.1093/eurheartj/ehaa605")
        x = self.cited(e, works=w, pubmed=[pm])[0]   # the cited edition is on PubMed, by its volume and page
        self.assertEqual((x["state"], x["doi"], x["diff"]), ("verified", "10.1093/eurheartj/ehaa605", []))

    def test_an_entry_of_the_publisher_s_list_with_a_title_alike_is_not_the_same_work(self):
        t10 = "Arrhythmogenic right ventricular cardiomyopathy: evaluation of the current diagnostic criteria and differential diagnosis"
        e10 = "Corrado, D.; van Tintelen, P.J.; McKenna, W.J. " + t10 + ". Eur. Heart J. 2020, 41, 1414-1429."
        e11 = "Corrado, D.; Perazzolo Marra, M.; Zorzi, A. Diagnosis of Arrhythmogenic Cardiomyopathy: The Padua Criteria. Int. J. Cardiol. 2020, 319, 106-114."
        k10 = {"DOI": "10.1093/eurheartj/ehz669", "year": "2020", "author": "Corrado", "volume": "41", "first-page": "1414", "article-title": t10, "journal-title": "Eur Heart J"}
        k11 = {"DOI": "10.1016/j.ijcard.2020.06.005", "year": "2020", "author": "Corrado", "volume": "319", "first-page": "106", "article-title": "Diagnosis of arrhythmogenic cardiomyopathy: The Padua criteria"}
        c10, c11 = refs.fields(e10), refs.fields(e11)
        self.assertEqual([refs._same(c, k) for c in (c10, c11) for k in (k10, k11)], [True, False, False, True])
        self.assertTrue(refs._same(c11, {"DOI": "10.1016/j.ijcard.2020.06.005", "year": "2020", "unstructured": e11}))   # the whole entry as the publisher deposited it
        self.assertTrue(refs._same(c11, dict(k11, volume=None, **{"first-page": None})))   # the title alone, when the list gives no volume
        self.assertFalse(refs._same(c11, dict(k10, volume=None, **{"first-page": None})))   # by the title alone too, most of the words in common are not the same title
        w = [work("10.1093/eurheartj/ehz669", t10, ["Corrado D", "van Tintelen PJ"], 2020, "European Heart Journal", "41", "1414-1429")]
        X = self.cited(e10, e11, works=w, paper=dict(_refs=[k10, dict(k11, DOI=None)]))
        self.assertEqual([(x["state"], x.get("doi"), x.get("twice")) for x in X], [("verified", "10.1093/eurheartj/ehz669", None), ("not found", None, None)])

    def test_a_doi_of_the_publisher_s_list_that_leads_to_another_work_is_not_taken(self):
        t10 = "Arrhythmogenic right ventricular cardiomyopathy: evaluation of the current diagnostic criteria and differential diagnosis"
        e11 = "Corrado, D.; Perazzolo Marra, M.; Zorzi, A. Diagnosis of Arrhythmogenic Cardiomyopathy: The Padua Criteria. Int. J. Cardiol. 2020, 319, 106-114."
        k = {"DOI": "10.1093/eurheartj/ehz669", "year": "2020", "author": "Corrado", "volume": "319", "first-page": "106", "article-title": "Diagnosis of arrhythmogenic cardiomyopathy: The Padua criteria"}   # the right entry, deposited with the DOI of another paper
        w = [work("10.1093/eurheartj/ehz669", t10, ["Corrado D", "van Tintelen PJ"], 2020, "European Heart Journal", "41", "1414-1429")]
        X = self.cited(e11, works=w, paper=dict(_refs=[k]))
        self.assertEqual([(x["state"], x.get("doi"), x.get("wrong_doi")) for x in X], [("not found", None, None)])   # nobody printed that DOI: it is not a wrong DOI of the entry

    def test_a_doi_of_the_publisher_s_list_is_taken_when_the_place_in_the_journal_is_the_printed_one(self):
        t = "Diagnosis of arrhythmogenic cardiomyopathy: The Padua criteria"
        e = "Corrado, D.; Perazzolo Marra, M.; Zorzi, A. Diagnosis of Arrhythmo Cardio genic the Criteria of. Int. J. Cardiol. 2020, 319, 106-114."   # a title read badly from the page
        k = {"DOI": "10.1016/j.ijcard.2020.06.005", "year": "2020", "author": "Corrado", "volume": "319", "first-page": "106", "article-title": t}
        w = [work("10.1016/j.ijcard.2020.06.005", t, ["Corrado D", "Perazzolo Marra M"], 2020, "International Journal of Cardiology", "319", "106-114")]
        self.assertEqual([(x["state"], x.get("doi")) for x in self.cited(e, works=w)], [("not found", None)])   # alone, the entry is not found
        X = self.cited(e, works=w, paper=dict(_refs=[k]))
        self.assertEqual([(x["state"], x.get("doi")) for x in X], [("verified", "10.1016/j.ijcard.2020.06.005")])

    def test_a_doi_of_the_publisher_s_list_is_taken_when_the_title_of_its_record_is_printed(self):
        t = "Diagnosis of arrhythmogenic cardiomyopathy: The Padua criteria"
        e = "Corrado, D.; Perazzolo Marra, M.; Zorzi, A. Diagnosis of Arrhythmogenic Cardiomyopathy: The Padua Criteria. Int. J. Cardiol. 2020, in press."   # no volume and no page to compare
        k = {"DOI": "10.1016/j.ijcard.2020.06.005", "year": "2020", "author": "Corrado", "article-title": t}
        w = [work("10.1016/j.ijcard.2020.06.005", t, ["Corrado D", "Perazzolo Marra M"], 2020, "International Journal of Cardiology", "319", "106-114")]
        X = self.cited(e, works=w, paper=dict(_refs=[k]))
        self.assertEqual([(x["state"], x.get("doi")) for x in X], [("verified", "10.1016/j.ijcard.2020.06.005")])
        self.assertFalse([u for u in self.archive.asked if "query.bibliographic" in u])   # by the DOI of the list, without a search

    def test_the_same_title_in_another_volume_or_another_year_is_another_entry_of_the_list(self):
        t = "International criteria for electrocardiographic interpretation in athletes: Consensus statement"
        c = refs.fields("Drezner, J.A.; Sharma, S.; Baggish, A. " + t + ". J. Am. Coll. Cardiol. 2017, 69, 1057-1075.")
        k = {"DOI": "10.1136/bjsports-2016-097331", "year": "2017", "author": "Drezner", "volume": "51", "article-title": t}   # the same statement in another journal, without its first page
        self.assertEqual([refs._same(c, k), refs._same(c, dict(k, volume="69")), refs._same(c, dict(k, volume="69", year="2018"))], [False, True, False])

    def test_part_2_of_a_paper_is_not_paired_with_part_1_of_the_list(self):
        t = "Recommendations for participation in competitive sport in adolescent and adult athletes with congenital heart disease: Part %d"
        c = refs.fields("Budts, W.; Pieles, G.E.; Roos-Hesselink, J.W. " + t % 2 + ". Eur. Heart J. 2020, in press.")
        k = lambda n: {"DOI": "10.1000/part%d" % n, "year": "2020", "author": "Budts", "article-title": t % n}
        self.assertEqual([refs._same(c, k(1)), refs._same(c, k(2))], [False, True])

    def test_data_set_checked_at_datacite(self):
        e, d = "Rossi M. Electrocardiograms of five hundred athletes collected in Monza: a data set. Zenodo 2021. doi:10.5281/zenodo.123456", "10.5281/zenodo.123456"
        rec = dict(titles=[dict(title="Electrocardiograms of five hundred athletes collected in Monza: a data set")], creators=[dict(familyName="Rossi", givenName="Mario")], publicationYear=2021, publisher="Zenodo", doi=d)
        x = self.cited(e, datacite={d: rec})[0]
        self.assertEqual((x["state"], x["archive"], x["authors"], x["year"]), ("verified", "DataCite", ["Rossi M"], 2021))
        other = dict(rec, titles=[dict(title="Rainfall in Lombardy from 1950 to 2000: daily series")], creators=[dict(name="Bianchi, Anna")], publicationYear=2015)
        x = self.cited(e, datacite={d: other})[0]
        self.assertEqual((x["state"], x["wrong_doi"]["title"]), ("wrong DOI", "Rainfall in Lombardy from 1950 to 2000: daily series"))

    def test_same_work_twice_in_one_list(self):
        X = self.cited(A, B, A.replace("Corrado D, Basso C.", "Corrado D, et al."))
        self.assertEqual([x.get("twice") for x in X], [None, None, 1])

    def test_update_of_another_year_is_another_work(self):
        w = [work("10.1161/cir.0000000000000757", "Heart Disease and Stroke Statistics-2020 Update: A Report From the American Heart Association", ["Virani SS", "Alonso A"], 2020, "Circulation", "141", "e139-e596")]
        for e in ("Benjamin EJ, Muntner P. Heart disease and stroke statistics-2019 update: a report from the American Heart Association. Circulation 2019;139:e56-e528.",
                  "Virani SS, Alonso A. Heart disease and stroke statistics-2021 update: a report from the American Heart Association. Circulation 2021;143:e254-e743."):
            x = self.cited(e, works=w)[0]
            self.assertEqual((x["state"], x["diff"]), ("not found", []), e)

    def test_correction_of_a_paper_is_not_the_paper(self):
        w = [work("10.1001/jama.297.1.99", "Correction: " + WORKS[0]["title"][0], ["Corrado D"], 2006, "JAMA", "297", "99")]
        self.assertEqual(self.cited(A, works=w)[0]["state"], "not found")
        self.assertEqual(self.cited(A.replace(" 2006;296:1593-1601.", " 2006."), works=w)[0]["state"], "not found")   # no volume or page to tell them apart

    def test_same_authors_and_year_but_another_place_in_the_journal(self):
        w = [work("10.1001/jama.2006.99999", WORKS[0]["title"][0] + ": twenty-six years of follow-up", ["Corrado D", "Basso C"], 2006, "JAMA", "310", "200-208")]
        self.assertEqual(self.cited(A, works=w)[0]["state"], "not found")

    def test_authors_in_another_order(self):
        short = "Trends in sudden cardiovascular death in young competitive athletes after implementation of a preparticipation screening program. 2006."
        x = self.cited("Basso C, Corrado D. " + short)[0]
        self.assertEqual((x["state"], x["diff"]), ("differs", [dict(field="first author", printed="Basso", archive="Corrado D")]))
        self.assertEqual(self.cited("Maron BJ. " + short)[0]["state"], "not found")   # nothing says that it is the same paper

    def test_archive_that_does_not_answer_is_not_an_absent_doi(self):
        x = self.cited(A + " doi:" + A_DOI, works=[], silent=("filter=doi", "/works/10."))[0]
        self.assertEqual((x["state"], x.get("wrong_doi"), x.get("no_doi")), ("try again", None, None))
        self.assertFalse([u for u in self.archive.asked if "handles" in u])

    def test_an_answer_kept_is_not_asked_again(self):
        class Kept(dict):
            put = dict.__setitem__
        old, refs.art.CACHE = getattr(refs.art, "CACHE", None), Kept({"https://example.invalid/x": b"kept"})
        try:
            self.assertEqual(refs.art.http_get("https://example.invalid/x"), b"kept")
        finally:
            refs.art.CACHE = old

    def test_cache(self):
        with tempfile.TemporaryDirectory() as d:
            c = refs.Cache(d + "/x/a.sqlite")
            self.assertIsNone(c.get("u"))
            c.put("u", b"1")
            self.assertEqual(c.get("u"), b"1")
            self.assertIsNone(refs.Cache(d + "/x/a.sqlite", fresh=True).get("u"))
            self.assertIsNone(refs.Cache(d + "/x/a.sqlite", days=0).get("u"))

    def test_export_keeps_the_corrected_record_and_says_so(self):
        rows = [dict(state="differs", title="T", authors=["Rossi M"], year=2006, journal="J", doi="10.1000/a", remark="anno: stampato 2001, in archivio 2006"),
                dict(state="wrong DOI", text="x", wrong_doi=dict(doi="10.1000/z", title=None))]
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(refs.export(rows, d + "/x"), 1)
            self.assertEqual(rows[0]["key"], "rossi2006")
            self.assertIn("N1  - anno: stampato 2001", pathlib.Path(d, "x.ris").read_text())


class Tool(unittest.TestCase):
    ARGS = dict(refs="full", offline=False, again=False, refs_minutes=10, level="accurate", mode="flag", media="auto", language=None, voices="auto")

    def run_in(self, d, call, works=WORKS, **args):
        """call(a) with faked archives and a cache of its own; returns what it printed."""
        os.environ["RS_CACHE"] = d + "/cache.sqlite"
        old, refs.art.http_get = refs.art.http_get, Archive(works)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                call(argparse.Namespace(**dict(self.ARGS, **args)))
            return out.getvalue()
        finally:
            refs.art.http_get = old
            refs.art.CACHE = None
            os.environ.pop("RS_CACHE")

    def folder(self, d, *entries):
        """A folder with one source: a text that cites these entries."""
        F = research.Folder(d)
        s = F.new("k1", "Uno", kind="document", input="x", file="", state="ok", text="text.md", note="")
        pathlib.Path(F.at(s, "text.md")).write_text("# Uno\n\nUn testo di prova.\n\n## References\n\n" + "\n".join(f"{i}. {e}" for i, e in enumerate(entries, 1)) + "\n", encoding="utf-8")
        F.save()
        return F

    def test_after_a_time_limit_rebuild_goes_on(self):
        with tempfile.TemporaryDirectory() as d:
            F = self.folder(d, A, B)
            said = self.run_in(d, lambda a: research.finish(F, a), refs_minutes=-1)
            self.assertNotIn("checked", F.reg[0])
            self.assertIn("rebuild", said)
            self.assertIn("tempo era finito", pathlib.Path(d, "INDEX.md").read_text(encoding="utf-8"))
            self.assertTrue(os.path.exists(d + "/cache.sqlite"))
            self.run_in(d, lambda a: research.finish(F, a))
            self.assertIn("checked", F.reg[0])
            self.assertEqual([x["state"] for x in json.load(open(d + "/_work/S01_cited.json"))], ["verified", "verified"])

    def test_index_and_files_say_what_differs(self):
        with tempfile.TemporaryDirectory() as d:
            F = self.folder(d, A.replace("2006", "2001"), B + " doi:10.1016/j.hrthm.2018.08.999", A)
            self.run_in(d, lambda a: research.finish(F, a))
            index, ris = pathlib.Path(d, "INDEX.md").read_text(encoding="utf-8"), pathlib.Path(d, "cited.ris").read_text(encoding="utf-8")
            self.assertIn("S01 n. 1 — Corrado D, Basso C.", index)
            self.assertIn("anno: stampato 2001, in archivio 2006", index)
            self.assertIn("10.1016/j.hrthm.2018.08.999 non esiste in nessun registro", index)
            self.assertIn("S01: n. 3 = n. 1", index)
            self.assertIn("N1  - anno: stampato 2001, in archivio 2006", ris)
            self.assertIn("PY  - 2006", ris)

    def test_same_content_under_two_names_is_one_source(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("a.txt", "b.txt"):
                pathlib.Path(d, n).write_text("Lo stesso testo, parola per parola.\n", encoding="utf-8")
            self.run_in(d, research.read, folder=d + "/F", sources=[d + "/a.txt", d + "/b.txt"], offline=True, refs="none")
            self.assertEqual(len(research.Folder(d + "/F").reg), 1)

    def test_a_paper_with_its_open_text_and_its_pdf_keeps_both(self):
        old = fetch.paper
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, "x.pdf").write_bytes(b"%PDF-1.4 not really")
            fetch.paper = lambda k, v, folder: dict(ok=True, text="# Titolo\n\nTesto dell'editore.\n", file=d + "/x.pdf", origin="Europe PMC PMC1; open copy", record=None, doi=v, title="Titolo")
            try:
                self.run_in(d, research.read, folder=d + "/F", sources=["10.1000/xyz"], refs="none")
            finally:
                fetch.paper = old
            F = research.Folder(d + "/F")
            s = F.reg[0]
            self.assertEqual((s["state"], s["text"], os.path.basename(s["file"])), ("ok", "text.md", "x.pdf"))
            self.assertIn("Testo dell'editore", pathlib.Path(F.at(s, "text.md")).read_text(encoding="utf-8"))
            self.assertTrue(os.path.exists(F.at(s, "x.pdf")) and os.path.exists(d + "/F/_work/S01_pages.json"))

    def test_which_links_are_read_and_which_are_watched(self):
        asked, old = [], (fetch.page, fetch.video, fetch.is_video)
        fetch.page = lambda u, f: asked.append(("page", u)) or dict(ok=True, text="# T\n\nUn testo.\n", title="T", origin=u)
        fetch.video = lambda u, f: asked.append(("video", u)) or dict(ok=False, note="no")
        fetch.is_video = lambda u: True   # the downloader knows the site: that alone does not make the link a recording
        try:
            with tempfile.TemporaryDirectory() as d:
                self.run_in(d, research.read, folder=d + "/F", sources=["https://www.bbc.com/news/health-1"], refs="none")
                self.run_in(d, research.read, folder=d + "/F", sources=["https://www.youtube.com/watch?v=abc"], refs="none")
                self.run_in(d, research.read, folder=d + "/F", sources=["https://www.bbc.com/news/health-2"], refs="none", media="speech")
        finally:
            fetch.page, fetch.video, fetch.is_video = old
        self.assertEqual([k for k, _ in asked], ["page", "video", "video"])

    def test_finished_only_when_the_index_is_written(self):
        self.assertFalse(research.finished(["Pronto: /x/sources/S01-lezione"]))
        self.assertTrue(research.finished(["Ready: /x/INDEX.md | 2 sources read"]))

    def test_what_to_look_at(self):
        for t, want in (("p5", ("page", 5)), ("pag. 12", ("page", 12)), ("7", ("page", 7)), ("slide 3", ("slide", 3)), ("12:30", ("time", 750)), ("1:02:03", ("time", 3723)), ("boh", None)):
            self.assertEqual(research.target(t), want, t)

    def test_same_file_given_twice_is_one_source(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, "a.txt").write_text("x")
            self.assertEqual(len(research.expand([d + "/a.txt", d + "/a.txt", d])), 1)

    def test_find_before_read_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "research.py"), "find", d, "x"], capture_output=True, text=True)
            self.assertNotIn("Traceback", r.stderr)
            self.assertTrue(r.stdout.strip())
            self.assertFalse(os.path.exists(d + "/_work"))

    def test_video_sites(self):
        self.assertTrue(fetch.video_site("https://www.youtube.com/shorts/abc"))
        self.assertFalse(fetch.video_site("https://www.bbc.com/news/health-1"))

    def test_note_of_the_check_in_words(self):
        os.environ["RS_LANG"] = "it"
        self.assertEqual(output.check_note(dict(state="differs", diff=[dict(field="year", printed=2001, archive=2006)], note="")), "anno: stampato 2001, in archivio 2006")
        self.assertIn("non esiste", output.check_note(dict(state="wrong DOI", wrong_doi=dict(doi="10.1/x", title=None))))
        self.assertEqual(output.check_note(dict(state="differs", diff=[dict(field="title", printed=None, archive="T")])), "titolo: quello stampato non è quello dell'archivio")
        self.assertEqual(output.check_note(dict(state="differs", diff=[dict(field="place", printed="42:17", archive="Russian Journal of Cardiology 26:4488")])),
                         "rivista, volume e pagina: stampato 42:17, in archivio Russian Journal of Cardiology 26:4488 (un'altra edizione o una traduzione)")
        self.assertEqual(output.check_note(dict(state="probable", note="agree: first author, year; disagree: title; other papers fit too; RETRACTED")),
                         "coincidono: primo autore, anno; non coincidono: titolo; esistono altri articoli compatibili; ARTICOLO RITIRATO")
        self.assertEqual(output.check_note(dict(state="not found", note="no answer from: api.crossref.org; run again later")), "non hanno risposto: api.crossref.org; rilancia più tardi")
        os.environ["RS_LANG"] = "en"
        self.assertEqual(output.check_note(dict(state="not found", note="the nearest result does not agree: title, year")), "the nearest result does not agree: title, year")
        self.assertEqual(output.check_note(dict(state="not found", note="il risultato più vicino non coincide: titolo")), "the nearest result does not agree: title")   # a folder made by version 1.1
        self.assertEqual(output.check_note(dict(state="probable", note="coincidono: primo autore, anno; non coincidono: titolo; ARTICOLO RITIRATO")), "agree: first author, year; disagree: title; RETRACTED")
        os.environ["RS_LANG"] = "it"

    def test_fiscal_code_with_letters_in_place_of_digits(self):
        self.assertTrue(common.patient_hints("C.F. RSSMRA8LA01F205X"))


class Legacy(unittest.TestCase):
    """Folders written by versions 1.0 and 1.1: the work files had Italian names and Italian keys."""

    def old(self):
        d = tempfile.mkdtemp()
        os.makedirs(d + "/_lavoro/immagini")
        lecture = dict(video="v.mp4", durata=99, lingua="it", titolo="T", prima=[], correzioni=[dict(t=1, sentito="olter", corretto="Holter")],
                       disaccordi=[dict(slide=1, t=5, voce="5 anni", scritto="6 anni", frase="x")],
                       slide=[dict(n=1, t0=0, t1=9, ritorni=[], passi=[dict(t=3, righe=[0])], descrizione=None, raddrizzata=False,
                                   righe=[dict(t="ciao", x=.1, y=.1, w=.2, h=.05, s=.99, da="striscia", segno=True)],
                                   struttura=dict(titolo="T", punti=[dict(t="a", livello=0, segno=True, righe=[0])], tabella=None, figure=[dict(x=0, y=0, w=1, h=1, etichette=["voce"], pieno=True)], righe_titolo=[0], righe_tabella=[]),
                                   voce=[dict(t0=0, t1=2, testo="buongiorno", parole=[[0, 1, "buongiorno", .9]], vuoto=0.0, visita=0)])])
        articles = [dict(c=dict(testo="Rossi 2019", autore="Rossi", anno=2019, titolo=None, rivista=None, volume=None, pagina=None, doi=None, pmid=None, arxiv=None, ultimo=None, altri=[]), dove=[[1, 5, "voce"]],
                         r=dict(stato="probabile", nota="coincidono: primo autore, anno; non coincidono: titolo", titolo="T", autori=["Rossi M"], rivista="J", anno=2019, volume="1", pagine="1-2", doi="10.1/x", pmid=None, fonte="PubMed"))]
        charts = {"7": dict(figura=1, tipo="torta", categorie=["a"], serie=dict(anno=[1]))}
        for name, data in (("lezione.json", lecture), ("articoli.json", articles), ("grafici.json", charts), ("trascrizione.json", dict(lingua="it", segmenti=[dict(t0=0, t1=1, testo="a", vuoto=0, parole=[])], secondi=2)),
                           ("immagini/elenco.json", [dict(file="f.png", slide=1, minuto=3, pulizia=["bordi più nitidi"], testo=[])]), ("voci_2.json", [[0, 1, 1]])):
            with open(d + "/_lavoro/" + name, "w", encoding="utf-8") as f:
                json.dump(data, f)
        open(d + "/_lavoro/lezione.md", "w").close()
        return d

    def test_work_files_of_an_old_folder_take_the_names_and_the_keys_of_today(self):
        d = self.old()
        self.assertTrue(legacy.upgrade(d))
        self.assertFalse(os.path.exists(d + "/_lavoro"))
        self.assertEqual(sorted(os.listdir(d + "/_work")), ["articles.json", "charts.json", "images", "lecture.json", "lecture.md", "transcript.json", "voices_2.json"])
        L = common.load(d + "/_work/lecture.json")
        self.assertEqual(sorted(L), ["before", "corrections", "disagreements", "duration", "language", "slide", "title", "video"])
        s = L["slide"][0]
        self.assertEqual(sorted(s), ["description", "lines", "n", "returns", "steps", "structure", "t0", "t1", "unwarped", "voice"])
        self.assertEqual((s["lines"][0]["origin"], s["lines"][0]["mark"], s["steps"], s["voice"][0]["text"], s["voice"][0]["words"], s["voice"][0]["no_speech"]), ("strip", True, [dict(t=3, lines=[0])], "buongiorno", [[0, 1, "buongiorno", .9]], 0.0))
        self.assertEqual(s["structure"], dict(title="T", points=[dict(t="a", level=0, mark=True, lines=[0])], table=None, figures=[dict(x=0, y=0, w=1, h=1, labels=["voce"], full=True)], title_lines=[0], table_lines=[]))
        self.assertEqual((L["disagreements"], L["corrections"]), ([dict(slide=1, t=5, voice="5 anni", written="6 anni", sentence="x")], [dict(t=1, heard="olter", corrected="Holter")]))   # what was said stays as it was said
        A = common.load(d + "/_work/articles.json")[0]
        self.assertEqual((A["where"], A["r"]["state"], A["r"]["note"], A["r"]["source"], A["c"]["author"], A["c"]["text"], A["c"]["others"]), ([[1, 5, "voice"]], "probable", "agree: first author, year; disagree: title", "PubMed", "Rossi", "Rossi 2019", []))
        self.assertEqual(common.load(d + "/_work/charts.json"), {"7": dict(figure=1, kind="pie", categories=["a"], series=dict(anno=[1]))})   # the names of the series are the user's
        self.assertEqual(common.load(d + "/_work/images/list.json"), [dict(file="f.png", slide=1, minute=3, cleaning=["bordi più nitidi"], text=[])])
        self.assertEqual(common.load(d + "/_work/transcript.json")["segments"], [dict(t0=0, t1=1, text="a", no_speech=0, words=[])])

    def test_a_folder_of_today_is_left_alone(self):
        d = self.old()
        legacy.upgrade(d)
        before = open(d + "/_work/lecture.json").read()
        self.assertFalse(legacy.upgrade(d))
        self.assertEqual(open(d + "/_work/lecture.json").read(), before)

    def test_the_lecture_of_an_old_folder_is_still_found_after_a_rebuild(self):
        d = tempfile.mkdtemp()
        old = self.old()
        os.makedirs(d + "/_work")
        os.makedirs(d + "/sources")
        shutil.move(old, d + "/sources/S01-lesson")
        common.save(d + "/_work/sources.json", [dict(id="S01", key="file:1", title="Lesson", kind="lecture", folder="sources/S01-lesson", state="ok", text="lezione.md", note="", input="v.mp4", file="v.mp4")])
        F = research.Folder(d)
        self.assertTrue(os.path.exists(F.at(F.reg[0], "_work/lecture.json")))
        self.assertIn("buongiorno", " ".join(p["text"] for p in research.lecture_passages(F, F.reg[0])))
        self.assertEqual([(x["state"], x["text"], x["place"]) for x in research.lecture_cited(F, F.reg[0])], [("probable", "Rossi 2019", "slide 1 00:05")])


class Language(unittest.TestCase):
    """What is asked comes first (--lang, RS_LANG); with nothing asked, the language of the computer."""
    NAMES = ("RS_LANG", "LANG", "LC_ALL", "LC_MESSAGES")

    def setUp(self):
        self.keep = {k: os.environ.get(k) for k in self.NAMES}, language.sys.platform, language.subprocess.run, language._system

    def tearDown(self):
        env, language.sys.platform, language.subprocess.run, language._system = self.keep
        for k, v in env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def computer(self, platform, preferences="", **env):
        for k in self.NAMES:
            os.environ.pop(k, None)
        os.environ.update(env)
        language.sys.platform, language._system = platform, None
        language.subprocess.run = lambda *a, **k: type("R", (), dict(stdout=preferences))()
        return language.system_language()

    def test_the_language_of_the_computer(self):
        self.assertEqual(self.computer("linux"), "en")
        self.assertEqual(self.computer("linux", LANG="it_IT.UTF-8"), "it")
        self.assertEqual(self.computer("linux", LANG="en_US.UTF-8"), "en")
        self.assertEqual(self.computer("darwin", '(\n    "it-IT",\n    "en-GB"\n)\n', LANG="C.UTF-8"), "it")   # a Mac set to Italian whose shell says nothing
        self.assertEqual(self.computer("darwin", '(\n    "en-US"\n)\n', LANG="it_IT.UTF-8"), "en")
        self.assertEqual(self.computer("darwin", "", LANG="it_IT.UTF-8"), "it")   # no answer from the preferences

    def test_labels_follow_what_is_asked_then_the_computer(self):
        both = lambda: (common.L("fonti lette", "sources read"), common.patient_hints("C.F. RSSMRA80A01F205X"), language.cell("State"))
        self.computer("linux")
        self.assertEqual(both(), ("sources read", ["Italian fiscal code"], "State"))
        os.environ["RS_LANG"] = "it"
        self.assertEqual(both(), ("fonti lette", ["codice fiscale"], "Stato"))
        self.computer("linux", LANG="it_IT.UTF-8")
        self.assertEqual(both(), ("fonti lette", ["codice fiscale"], "Stato"))   # nothing asked on an Italian computer
        os.environ["RS_LANG"] = "en"
        self.assertEqual(both(), ("sources read", ["Italian fiscal code"], "State"))


if __name__ == "__main__":
    unittest.main()
