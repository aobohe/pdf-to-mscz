"""Guard against silent data loss in model-written JSON."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pdf-to-mscz/scripts"))
from build_musicxml import build_musicxml, load_spec
from validate_musicxml import Validator


def single(data, **options):
    return {"parts": [{"id": "P1", **options}], "measures": [{"num": 7, "parts": {"P1": data}}]}


class CompilerGuard(unittest.TestCase):
    def test_load_any_json_but_reject_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text('[{"n": 1}]', encoding="utf-8-sig")
            self.assertEqual(load_spec(path), [{"n": 1}])
            path.write_text('{"parts":{"P1":["wr"],"P1":["C4:w"]}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key 'P1'"):
                load_spec(path)

    def test_missing_or_misspelled_part_never_becomes_rest(self):
        for parts, reason in [({}, "P1"), ({"Pl": ["C4:w"]}, "Pl"), ({"P1": None}, "P1")]:
            spec = single(["wr"])
            spec["measures"][0]["parts"] = parts
            with self.assertRaisesRegex(ValueError, "m.7.*" + reason):
                build_musicxml(spec)

    def test_missing_staff_unknown_hand_or_bad_voice(self):
        for data in [{"rh": ["C4:w"]}, {"rh": ["wr"], "left": ["C3:w"]},
                     {"rh": ["wr"], "lh": []},
                     {"rh": ["wr"], "voices": [{"voice": 1, "staff": 2, "events": ["wr"]}]}]:
            with self.assertRaisesRegex(ValueError, "m.7 P1"):
                build_musicxml(single(data, staves=2))

    def test_unknown_fields_rejected(self):
        for spec in [
            {**single(["wr"]), "temop": 60},
            single(["wr"], stave=2),
            single({"v1": ["C4:w"], "notes": ["wr"]}),
            single([{"p": "C4", "d": "w", "lyrics": "x"}]),
            single([{"p": "C4", "d": "w", "tempo": {"bpm": 40, "dots": True}}]),
        ]:
            with self.assertRaisesRegex(ValueError, "Unknown field"):
                build_musicxml(spec)

    def test_bad_note_has_location(self):
        with self.assertRaisesRegex(ValueError, "m.7 P1 s1.v1.*event 1.*H4"):
            build_musicxml(single(["H4:w"]))

    def test_explicit_partial_lengths_must_agree(self):
        spec = {"parts": [{"id": "P1"}, {"id": "P2"}], "measures": [
            {"num": 1, "partial": True, "P1": ["C4:q"], "P2": ["r:q"]},
            {"num": 2, "P1": ["wr"], "P2": ["wr"]}]}
        root = ET.fromstring(build_musicxml(spec))
        self.assertEqual(root.find("part/measure").get("implicit"), "yes")
        check = Validator()
        check.validate(ET.tostring(root, encoding="unicode"))
        self.assertFalse(check.errors)
        spec["measures"][0]["P2"] = ["wr"]
        with self.assertRaisesRegex(ValueError, "m.1 P2.*96 ticks, expected 24"):
            build_musicxml(spec)
        root.find("part[@id='P2']/measure/note/duration").text = "96"
        check = Validator()
        check.validate(ET.tostring(root, encoding="unicode"))
        self.assertIn("measure_end_mismatch", {e["code"] for e in check.errors})

    def test_bad_partial_flag_and_lyric_on_rest(self):
        spec = single(["C4:q"])
        spec["measures"][0]["partial"] = "false"
        with self.assertRaisesRegex(ValueError, "m.7.*partial"):
            build_musicxml(spec)
        with self.assertRaisesRegex(ValueError, "m.7 P1.*lyric"):
            build_musicxml(single([{"p": "r", "d": "w", "lyric": "x"}]))

    def test_pickup_voices_must_agree(self):
        spec = single({"v1": ["C4:q"], "v2": ["r:h"]})
        spec["measures"][0]["num"] = 0
        with self.assertRaisesRegex(ValueError, "m.0 P1 s1.v2"):
            build_musicxml(spec)

    def test_explicit_voices_and_staff_clefs(self):
        spec = single({"clefs": {"2": "F4"}, "voices": [
            {"voice": 1, "staff": 1, "events": ["C4:w"]},
            {"voice": 5, "staff": 2, "events": ["wr"]}]}, staves=2)
        check = Validator()
        check.validate(build_musicxml(spec))
        self.assertEqual(check.errors + check.warnings, [])
