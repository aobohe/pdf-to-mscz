#!/usr/bin/env python3
"""Unit and integration tests for pdf-to-mscz skill scripts."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "pdf-to-mscz"
SCRIPTS_DIR = SKILL_DIR / "scripts"
ASSETS_DIR = SKILL_DIR / "assets"

sys.path.insert(0, str(SCRIPTS_DIR))
import build_musicxml as bm  # noqa: E402
import validate_musicxml as vm  # noqa: E402
import render_pdf_pages as rpp  # noqa: E402
import to_mscz as tm  # noqa: E402


class TestBuildMusicXML(unittest.TestCase):
    def test_example_json_builds_and_validates_cleanly(self):
        spec = json.loads((ASSETS_DIR / "score-spec-example.json").read_text(encoding="utf-8"))
        xml_text = bm.build_musicxml(spec)
        check = vm.Validator()
        check.validate(xml_text)
        self.assertEqual(check.errors, [])
        self.assertEqual(check.warnings, [])
        self.assertIn("<work-title>晨光</work-title>", xml_text)
        self.assertNotIn("<movement-title>", xml_text)

    def test_dotted_whole_dict_chords_wr_words_and_english_syllables(self):
        spec = {
            "key": -3, "time": [12, 8],
            "parts": [
                {"id": "V", "clef": "G2"},
                {"id": "P", "staves": 2, "clefs": ["G2", "F4"]},
            ],
            "measures": [
                {"num": 1, "parts": {
                    "V": [{"p": "wr", "words": "Andante"}],
                    "P": {
                        "rh": [{"p": "Eb4+G4", "d": "w.", "dyn": "mp"}],
                        "lh": ["Eb2+Eb3:w."],
                    },
                }},
                {"num": 2, "parts": {
                    "V": [
                        {"p": "G4", "d": "h.", "lyric": "Christ-"},
                        {"p": "Ab4", "d": "q.", "lyric": "mas"},
                        {"p": "Bb4", "d": "q.", "lyric": "won-"},
                    ],
                    "P": {
                        "rh": [{"p": "r", "d": "wr", "words": "tacet"}],
                        "lh": ["Eb2+Eb3:w."],
                    },
                }},
                {"num": 3, "parts": {
                    "V": [
                        {"p": "C5", "d": "h.", "lyric": "der-"},
                        {"p": "Bb4", "d": "h.", "lyric": "ful"},
                    ],
                    "P": {"rh": ["wr"], "lh": ["wr"]},
                }},
            ],
        }
        xml_text = bm.build_musicxml(spec)
        check = vm.Validator()
        check.validate(xml_text)
        self.assertEqual(check.errors, [])
        self.assertEqual(check.warnings, [])
        root = ET.fromstring(xml_text)
        sylls = [(l.findtext("syllabic"), l.findtext("text")) for l in root.findall(".//lyric")]
        self.assertEqual(sylls, [
            ("begin", "Christ"), ("end", "mas"),
            ("begin", "won"), ("middle", "der"), ("end", "ful"),
        ])

    def test_satb_piano_features_ties_accidentals_grace_tuplets_lyrics(self):
        spec = {
            "title": "測試曲",
            "composer": "作曲",
            "lyricist": "作詞",
            "divisions": 24,
            "key": -2,
            "time": [4, 4],
            "rehearsal_parts": ["P1", "P3"],
            "parts": [
                {"id": "P1", "name": "Soprano", "abbr": "Sop.", "clef": "G2", "group": "choir"},
                {"id": "P2", "name": "Tenor", "abbr": "Ten.", "clef": "G2-8", "group": "choir"},
                {"id": "P3", "name": "Piano", "abbr": "Pno.", "staves": 2, "clefs": ["G2", "F4"]},
            ],
            "measures": [
                {
                    "num": 1,
                    "tempo": {"unit": "quarter", "dot": True, "bpm": 60},
                    "rehearsal": "A",
                    "parts": {
                        "P1": [
                            {"p": "En4", "d": "8", "grace": True, "slash": True, "slur": "start"},
                            {"p": "G4~", "d": "h", "slur": "stop", "lyric": ["花", "hua"], "extend": "start"},
                            {"p": "~G4", "d": "q", "extend": "stop"},
                            {"p": "Bb4", "d": "8t", "tuplet": "start"},
                            {"p": "C5", "d": "8t"},
                            {"p": "D5", "d": "8t", "tuplet": "stop"},
                        ],
                        "P2": [
                            {"p": "D4", "d": "h", "dyn": "mf", "wedge": "cresc", "lyric": "Oo", "extend": "start"},
                            {"p": "C4", "d": "h", "extend": "stop", "post_wedge": "stop"},
                        ],
                        "P3": {
                            "rh": [
                                {"p": ["D6", "F#6", "A6"], "d": "h", "arpeggiate": True,
                                 "octave_shift": "8va", "post_octave_shift": "stop"},
                                "Bb4+D5+G5:h",
                            ],
                            "lh": [
                                {"p": "G2", "d": "q"},
                                {"p": "F#3", "d": "q"},
                                {"p": "F#3!", "d": "q", "clef": "G2"},
                                {"p": "D4", "d": "q"},
                            ],
                        },
                    },
                },
                {
                    "num": 2,
                    "time": [6, 4],
                    "barline_right": "light-heavy",
                    "parts": {
                        "P1": ["wr"],
                        "P2": ["wr"],
                        "P3": {
                            "lh_clef": "F4",
                            "rh": ["r:h", "G4+Bb4+D5:w"],
                            "lh": ["G2:h.", "D2+D3:h."],
                        },
                    },
                },
            ],
        }
        xml_text = bm.build_musicxml(spec)
        check = vm.Validator()
        check.validate(xml_text)
        self.assertEqual(check.errors, [])
        self.assertEqual(check.warnings, [])

        root = ET.fromstring(xml_text)
        # Dotted quarter = 60 -> sound tempo = 90
        sound = root.find(".//sound")
        self.assertIsNotNone(sound)
        self.assertEqual(sound.get("tempo"), "90")
        # Courtesy sharp on second F#3! in m.1 LH
        cautionary = [a for a in root.findall(".//accidental") if a.get("cautionary") == "yes"]
        self.assertEqual(len(cautionary), 1)
        self.assertEqual(cautionary[0].text, "sharp")
        # Both Chinese and romanization lyric extend lines closed in m.1 P1
        p1_m1 = root.find("part[@id='P1']/measure[@number='1']")
        stops = [
            ly.get("number")
            for ly in p1_m1.findall(".//lyric")
            if ly.find("extend") is not None and ly.find("extend").get("type") == "stop"
        ]
        self.assertEqual(sorted(stops), ["1", "2"])

    def test_duration_mismatch_raises(self):
        spec = {
            "parts": [{"id": "P1", "name": "Voice", "clef": "G2"}],
            "measures": [{"num": 1, "parts": {"P1": ["C4:q", "D4:q"]}}],
        }
        with self.assertRaises(ValueError) as ctx:
            bm.build_musicxml(spec)
        self.assertIn("m.1 P1", str(ctx.exception))


class TestValidateMusicXML(unittest.TestCase):
    def _validate(self, xml_text):
        check = vm.Validator()
        check.validate(xml_text)
        return check

    def test_template_validates_zero_issues(self):
        xml_text = (ASSETS_DIR / "musicxml-template.musicxml").read_text(encoding="utf-8")
        check = self._validate(xml_text)
        self.assertEqual(check.errors, [])
        self.assertEqual(check.warnings, [])

    def test_catches_unclosed_slur_wedge_octave_shift_and_lyric_extend(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <score-partwise version="4.0">
          <part-list><score-part id="P1"><part-name>Tenor</part-name></score-part></part-list>
          <part id="P1">
            <measure number="1">
              <attributes>
                <divisions>1</divisions>
                <key><fifths>0</fifths></key>
                <time><beats>4</beats><beat-type>4</beat-type></time>
                <clef><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>
              </attributes>
              <direction><direction-type><wedge type="crescendo"/></direction-type></direction>
              <direction><direction-type><octave-shift type="down" size="8"/></direction-type></direction>
              <note>
                <pitch><step>C</step><octave>4</octave></pitch>
                <duration>2</duration><voice>1</voice><type>half</type>
                <notations><slur type="start" number="1"/></notations>
                <lyric number="1"><text>Oo</text><extend type="start"/></lyric>
              </note>
              <note>
                <pitch><step>D</step><octave>4</octave></pitch>
                <duration>2</duration><voice>1</voice><type>half</type>
                <lyric number="1"><text>Next</text></lyric>
              </note>
            </measure>
          </part>
        </score-partwise>"""
        check = self._validate(xml)
        self.assertEqual(check.errors, [])
        codes = {w["code"] for w in check.warnings}
        self.assertIn("unclosed_slur", codes)
        self.assertIn("unclosed_wedge", codes)
        self.assertIn("unclosed_octave_shift", codes)
        self.assertIn("unclosed_lyric_extend", codes)

    def test_catches_tenor_octave_range_and_cross_part_mismatches(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <score-partwise version="4.0">
          <part-list>
            <score-part id="P1"><part-name>Tenor</part-name></score-part>
            <score-part id="P2"><part-name>Bass</part-name></score-part>
          </part-list>
          <part id="P1">
            <measure number="1">
              <attributes>
                <divisions>1</divisions>
                <key><fifths>0</fifths></key>
                <time><beats>4</beats><beat-type>4</beat-type></time>
                <clef><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>
              </attributes>
              <note><pitch><step>G</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note>
            </measure>
          </part>
          <part id="P2">
            <measure number="1">
              <attributes>
                <divisions>1</divisions>
                <key><fifths>1</fifths></key>
                <time><beats>3</beats><beat-type>4</beat-type></time>
                <clef><sign>F</sign><line>4</line></clef>
              </attributes>
              <note><pitch><step>G</step><octave>3</octave></pitch><duration>3</duration><voice>1</voice><type>half</type><dot/></note>
            </measure>
            <measure number="2">
              <note><rest measure="yes"/><duration>3</duration><voice>1</voice></note>
            </measure>
          </part>
        </score-partwise>"""
        check = self._validate(xml)
        err_codes = {e["code"] for e in check.errors}
        warn_codes = {w["code"] for w in check.warnings}
        self.assertIn("measure_count_mismatch", err_codes)
        self.assertIn("clef_range", warn_codes)
        self.assertIn("meter_mismatch", warn_codes)
        self.assertIn("key_mismatch", warn_codes)

    def test_warns_on_same_pitch_slur_but_not_tie_or_different_pitch(self):
        spec = {
            "key": 0, "time": [4, 4],
            "parts": [{"id": "P1", "clef": "G2"}],
            "measures": [
                {"num": 1, "parts": {"P1": [
                    {"p": "G4", "d": "h"},
                    {"p": "G4", "d": "h", "slur": "start"},
                ]}},
                {"num": 2, "parts": {"P1": [
                    {"p": "G4", "d": "h", "slur": "stop"},
                    {"p": "A4", "d": "h", "slur": "start"},
                ]}},
                {"num": 3, "parts": {"P1": [
                    {"p": "B4", "d": "h", "slur": "stop"},
                    {"p": "C5~", "d": "h"},
                ]}},
                {"num": 4, "parts": {"P1": [
                    {"p": "~C5", "d": "h"},
                    "r:h",
                ]}},
            ],
        }
        check = self._validate(bm.build_musicxml(spec))
        self.assertEqual(check.errors, [])
        same_pitch = [w for w in check.warnings if w["code"] == "same_pitch_slur"]
        self.assertEqual(len(same_pitch), 1)
        self.assertEqual(same_pitch[0]["measure"], "2")


class TestRenderAndMuseScoreCLI(unittest.TestCase):
    def test_split_systems_on_synthetic_image(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img = Image.new("RGB", (800, 1000), (255, 255, 255))
            draw = ImageDraw.Draw(img)
            # Draw two separated systems with left connecting barline
            for y0 in (120, 560):
                draw.rectangle((60, y0, 64, y0 + 220), fill=(0, 0, 0))
                for staff_off in (0, 150):
                    for line_i in range(5):
                        y = y0 + staff_off + line_i * 10
                        draw.line((60, y, 740, y), fill=(0, 0, 0), width=2)
            page = tmp_path / "page-001.png"
            img.save(page)
            crops = rpp.split_systems_from_page(page, tmp_path, 1)
            self.assertEqual(len(crops), 2)

    def test_cli_build_validate_convert_png_and_audio(self):
        try:
            tm.find_mscore(None)
        except FileNotFoundError:
            self.skipTest("MuseScore 4 CLI not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            xml_out = tmp_path / "test.musicxml"
            mscz_out = tmp_path / "test.mscz"
            png_dir = tmp_path / "pngs"
            mp3_out = tmp_path / "test.mp3"

            r1 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "build_musicxml.py"),
                 str(ASSETS_DIR / "score-spec-example.json"), str(xml_out), "--json"],
                capture_output=True, text=True, check=True,
            )
            self.assertTrue(json.loads(r1.stdout)["ok"])

            r2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "validate_musicxml.py"),
                 str(xml_out), "--json"],
                capture_output=True, text=True, check=True,
            )
            d2 = json.loads(r2.stdout)
            self.assertTrue(d2["ok"])
            self.assertEqual(d2["summary"]["errors"], 0)
            self.assertEqual(d2["summary"]["warnings"], 0)

            r3 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "to_mscz.py"),
                 str(xml_out), str(mscz_out),
                 "--export-png", str(png_dir), "--png-dpi", "200",
                 "--export-audio", str(mp3_out), "--json"],
                capture_output=True, text=True, check=True,
            )
            d3 = json.loads(r3.stdout)
            self.assertTrue(d3["ok"])
            self.assertEqual(len(d3["pngs"]), 1)
            self.assertTrue(mp3_out.is_file() and mp3_out.stat().st_size > 0)
            self.assertIn("audio", d3)
            try:
                from PIL import Image
                with Image.open(d3["pngs"][0]) as im:
                    self.assertEqual(im.mode, "RGB")
                    self.assertLessEqual(max(im.size), 3000)
            except ImportError:
                pass


if __name__ == "__main__":
    unittest.main()
