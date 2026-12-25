"""Figures of the PDFs converted from their text layer: which pictures are kept, where they go, how they are linked."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import convert  # noqa: E402
import docling_md  # noqa: E402


class Im:
    def __init__(self, w, h):
        self.size = (w, h)

    def save(self, path):
        with open(path, "w") as f:
            f.write("png")


class Ref:
    uri = None


class Pic:
    def __init__(self, w, h):
        self._im = Im(w, h) if w else None
        self.image = Ref()

    def get_image(self, doc):
        return self._im


class Doc:
    def __init__(self, *sizes):
        self.pictures = [Pic(*s) for s in sizes]


class Pictures(unittest.TestCase):
    def test_logos_are_left_out_and_numbers_kept(self):
        doc = Doc((467, 29), (149, 32), (462, 532), (0, 0), (1400, 180))   # logo, badge, figure, no image, ECG strip
        with tempfile.TemporaryDirectory() as d:
            n = docling_md.save_pictures(doc, d + "/x.figures")
            self.assertEqual((n, sorted(os.listdir(d + "/x.figures"))), (2, ["figure_03.png", "figure_05.png"]))
            self.assertEqual([p.image is None for p in doc.pictures], [True, True, False, True, False])
            self.assertEqual(str(doc.pictures[2].image.uri), "FIGURES-HERE/figure_03.png")

    def test_folder_takes_the_name_of_the_output(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/w.md.figures")
            os.makedirs(d + "/out")
            open(d + "/w.md.figures/figure_03.png", "w").close()
            md, n, name = convert.place_figures("a\n\n![Figure 3](FIGURES-HERE/figure_03.png)\n", d + "/w.md.figures",
                                                d + "/out/My paper.md")
            self.assertEqual((n, name), (1, "My paper_figure"))
            self.assertIn("![Figure 3](My%20paper_figure/figure_03.png)", md)
            self.assertTrue(os.path.exists(d + "/out/My paper_figure/figure_03.png"))
            self.assertFalse(os.path.exists(d + "/w.md.figures"))

    def test_without_an_output_file_there_are_no_links(self):
        md, n, _ = convert.place_figures("x ![Figure 3](FIGURES-HERE/figure_03.png) y", "/nonexistent/folder", None)
        self.assertEqual((md, n), ("x <!-- image --> y", 0))


if __name__ == "__main__":
    unittest.main()
