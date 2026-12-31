"""Unit tests for optional staff landmarks, separate from musical validation."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/pdf-to-mscz/scripts'))
import staff_hints as hints
import build_musicxml

try:
    import numpy as np
except ImportError:
    np = None


class Hints(unittest.TestCase):
    def test_no_dependency_no_hints(self):
        with patch.dict(sys.modules, {"numpy": None}):
            self.assertIsNone(hints.suggest("unused", [[1]], 1, [], {}))

    def test_diatonic_steps_and_clefs(self):
        self.assertEqual(hints.pitch("G2", -5), "G3")
        self.assertEqual(hints.pitch("G2", 1, fifths=1), "F#4")
        self.assertEqual(hints.pitch("G2", 4, fifths=-1), "Bb4")
        self.assertEqual(hints.pitch("F4", 3, fifths=-3), "C3")
        self.assertEqual(hints.pitch("F4", 5, fifths=-3), "Eb3")
        self.assertEqual(hints.pitch("F4", 3), "C3")
        self.assertEqual(hints.pitch("G2-8", 5), "C4")
        self.assertEqual(hints.pitch("C3", 4), "C4")
        self.assertEqual(hints.pitch("C4", 6), "C4")
        self.assertEqual(hints.staff_names([{"id":"K","staves":2,"clefs":["G2","F4"]}],
                         {"clefs":{"K.2":"G2"}}), {"K.1":"G2","K.2":"G2"})

    @unittest.skipUnless(np is not None, "requires numpy")
    def test_horizontal_lines_chord_and_missing_barline(self):
        page = np.full((240,600), 255, dtype=np.uint8)
        self.assertFalse(list(hints.staff_lines(page)))
        for y in range(60,141,20):
            page[y-1:y+2,20:580] = 0
        page[60:141,300:303] = 0
        rows = list(hints.staff_lines(page))
        self.assertEqual(rows, [(140.,20.)])
        y,x = np.indices(page.shape)
        for px,py in [(160,140),(160,120),(450,100)]:
            page[(((x-px)+.3*(y-py))/12)**2 + ((y-py)/10)**2 < 1] = 0
        self.assertEqual(hints.landmarks(page,rows,{"V.1":"G2"},[1,2]),
                         {"V.1":["E4+G4:•","B4:•"]})
        self.assertEqual(hints.landmarks(page,rows,{"V.1":"G2"},[1,2],fifths=-1),
                         {"V.1":["E4+G4:•","Bb4:•"]})
        self.assertIsNone(hints.landmarks(page,rows,{"V.1":"G2"},[1,2,3]))
        self.assertIsNone(hints.landmarks(page,rows,{"V.1":"percussion"},[1,2]))

    @unittest.skipUnless(np is not None, "requires numpy")
    def test_rejects_time_sig_oval_and_flanked_tangent(self):
        page = np.full((240, 640), 255, dtype=np.uint8)
        for y in range(60, 141, 20):
            page[y-1:y+2, 20:620] = 0
        page[60:141, 340:343] = 0
        # Simulate stacked time-signature ink at x=90..112 with an oval at step=1 and dark tangent at x=112
        y, x = np.indices(page.shape)
        page[60:100, 92:113] = 0
        oval = ((x - 102) / 14) ** 2 + ((y - 130) / 10) ** 2
        hole = ((x - 102) / 6) ** 2 + ((y - 130) / 6) ** 2
        page[(oval <= 1) & (hole > 1)] = 0
        page[60:141, 112:113] = 0
        # Real filled notes in m.1 and m.2 (with a 2nd-interval offset notehead in m.2)
        for px, py in [(200, 140), (450, 120), (472, 110)]:
            page[(((x - px) + .3 * (y - py)) / 12) ** 2 + ((y - py) / 10) ** 2 < 1] = 0
        rows = list(hints.staff_lines(page))
        self.assertEqual(hints.landmarks(page, rows, {"V.1": "G2"}, [1, 2]),
                         {"V.1": ["E4:•", "G4+A4:•"]})

    def test_detects_pitch_shift_and_ignores_accidentals(self):
        score={"parts":[{"id":"P"}],"measures":[{"num":i,"P":["D4+F#4+A4:w"]} for i in (3,4)]}
        xml=build_musicxml.build_musicxml(score)
        self.assertEqual(hints.differences(xml,1,{"P.1":["D4+F#4+A4:w?"]}),[])
        self.assertEqual(hints.differences(xml,1,{"P.1":["D4+F4+A4:w?"]}),[])
        diff=hints.differences(xml,1,{"P.1":["C4+E4+G4:w?"]})
        self.assertEqual(len(diff),1)
        self.assertEqual(diff[0]["num"],"4")
        # Whole-measure rests ("?") must not trigger false discrepancies against empty XML tones.
        rest_xml = build_musicxml.build_musicxml({"parts":[{"id":"P"}],"measures":[{"num":1,"P":["wr"]}]})
        self.assertEqual(hints.differences(rest_xml, 0, {"P.1": ["?"]}), [])

    @unittest.skipUnless(np is not None, "requires numpy")
    def test_cluster_systems_hidden_staves(self):
        # Two systems: sys1 has 2 connected staves (hidden vocal), sys2 has 3 connected staves
        page = np.full((620, 420), 255, dtype=np.uint8)
        tops = [40, 140, 300, 400, 500]
        for t in tops:
            for k in range(5):
                y = t + k * 12
                page[y:y+2, 40:380] = 0
        # Left connecting barlines within sys1 (40..188) and sys2 (300..548), broken in between
        page[40:190, 40:43] = 0
        page[300:550, 40:43] = 0
        staves = list(hints.staff_lines(page))
        self.assertEqual(len(staves), 5)
        groups = hints.cluster_systems(page, staves)
        self.assertEqual([len(g) for g in groups], [2, 3])
