"""Joining the voices that a model cut too finely: the arithmetic, without the models.
Run: video/.venv/bin/python -m unittest discover -s tests"""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "scripts")]
import voices  # noqa: E402

A, B, C = np.eye(3)
unit = lambda v: v / np.linalg.norm(v)


def fine():
    """Four voices from the first pass: 0 and 2 are one person, 1 is another, 3 is a scrap of two seconds like nobody."""
    return {0: (60.0, A), 1: (50.0, B), 2: (20.0, unit(A + .3 * B)), 3: (2.0, unit(A + B + 2 * C))}


class Joining(unittest.TestCase):
    def test_alike_voices_become_one(self):
        g = voices.group(fine(), like=.6)
        self.assertEqual((g[0] == g[2], g[0] == g[1], len(set(g.values()))), (True, False, 3))

    def test_a_scrap_goes_to_the_voice_it_resembles_most(self):
        g = voices.group(fine(), like=.6, tiny=(4, .02))
        self.assertEqual((len(set(g.values())), g[3] == g[0]), (2, True))

    def test_a_voice_that_speaks_little_but_enough_stays(self):
        P = fine()
        P[3] = (9.0, P[3][1])
        self.assertEqual(len(set(voices.group(P, like=.6, tiny=(4, .02)).values())), 3)

    def test_when_the_number_is_told_the_smallest_voices_are_given_away(self):
        g = voices.group(fine(), like=.99, n=2)
        self.assertEqual((len(set(g.values())), g[0] == g[2], g[0] == g[1]), (2, True, False))

    def test_stretches_too_short_for_a_print_take_the_voice_nearest_in_time(self):
        pred = [(0, 5, 0), (5, 9, 1), (9, 9.5, 7), (9.6, 15, 2)]
        self.assertEqual(voices.relabel(pred, {0: 0, 1: 1, 2: 0}), [(0, 5, 0), (5, 9, 1), (9, 9.5, 1), (9.6, 15, 0)])

    def test_no_print_at_all(self):
        self.assertEqual(voices.group({}, like=.6), {})
        self.assertEqual(voices.relabel([(0, .5, 0)], {}), [])


if __name__ == "__main__":
    unittest.main()
