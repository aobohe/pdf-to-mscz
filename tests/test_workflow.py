"""Exercise the resume protocol independently of the PDF and MSCZ backends."""
import json
from pathlib import Path
import sys
import tempfile
import zipfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pdf-to-mscz/scripts"))
import workflow as wf


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.pdf, self.work = root / "练习 1.pdf", root / "工作 1"
        self.pdf.write_bytes(b"fixture")
        renderer = patch.object(wf, "render", side_effect=lambda pdf, folder, page=None, expected_systems=None:
                         [folder / "page-1.png"] if page else [folder / "a.png", folder / "b.png"])
        hints = patch.object(wf.staff_hints, "suggest", return_value=None)
        hints.start()
        self.addCleanup(hints.stop)
        renderer.start()
        self.addCleanup(renderer.stop)
        self.plan = {"score": {"parts": [{"id": "P1"}], "key": 0, "time": [4, 4]},
                     "pages": [[[1]], [[2]]]}
        self.path = self.step()["file"]
        self.assertEqual(self.step()["stage"], "plan")
        write(self.path, self.plan)

    def step(self, reviewed=None):
        return wf.advance(self.pdf, self.work, xml_only=True, reviewed=reviewed)

    def populate(self):
        first = self.step()
        self.assertEqual(first, self.step())
        write(first["file"], [{"num": 1, "parts": {"P1": ["G4~:w"]}}])
        second = self.step()
        self.assertEqual(second["previous"], first["file"])
        self.assertEqual(second["incoming"]["open"][0]["code"], "unclosed_tie")
        write(second["file"], [{"num": 2, "parts": {"P1": ["~G4:w"]}}])
        return first["file"], second["file"]

    @patch.object(wf.to_mscz, "convert", side_effect=AssertionError("unexpected CLI"))
    def test_two_pages_cross_page_tie_review_resume_and_edit(self, cli):
        self.populate()
        first = self.step()
        self.assertEqual(first["stage"], "review")
        run = first["folder"].name
        with self.assertRaisesRegex(ValueError, "核对标记"):
            self.step(run + "-p002")
        second = self.step(run + "-p001")
        self.assertEqual(second["systems"], [[2]])
        self.assertEqual(second, self.step())
        ready = self.step(run + "-p002")
        self.assertEqual(ready["stage"], "ready")
        self.assertEqual(self.step(), ready)
        xml = ready["outputs"][0]
        self.assertEqual(len(ET.parse(xml).findall("./part/measure")), 2)
        self.assertEqual(ET.parse(xml).find("./part/measure[2]/print").get("new-page"), "yes")
        self.plan["score"]["title"] = "Revised"
        write(self.path, self.plan)
        updated = self.step()
        self.assertEqual(updated["stage"], "review")
        self.assertNotEqual(first["folder"], updated["folder"])
        self.assertNotIn("Revised", xml.read_text(encoding="utf-8"))
        cli.assert_not_called()

    def test_modified_export_is_preserved(self):
        self.populate()
        old = self.step()["outputs"][0]
        old.write_bytes(b"user revision")
        self.assertNotEqual(old, self.step()["outputs"][0])
        self.assertEqual(old.read_bytes(), b"user revision")

    def test_wrong_page_count_and_missing_measure(self):
        write(self.path, dict(self.plan, pages=[[[1]]]))
        with self.assertRaisesRegex(ValueError, "2"):
            self.step()
        write(self.path, self.plan)
        first = self.step()["file"]
        write(first, [{"num": 2, "parts": {"P1": ["wr"]}}])
        with self.assertRaisesRegex(ValueError, "p001-s01.json"):
            self.step()

    def test_failed_prefix_gives_location_and_blocks_next(self):
        first = self.step()["file"]
        write(first, [{"num": 1, "parts": {"Pl": ["wr"]}}])
        with self.assertRaisesRegex(ValueError, "p001-s01.json.*Pl"):
            self.step()
        self.assertFalse((self.work / "p002-s01.json").exists())

    def test_changed_pdf_blocked(self):
        self.pdf.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "原谱"):
            self.step()

    def test_no_mscz_on_validator_failure(self):
        _, last = self.populate()
        write(last, [{"num": 2, "parts": {"P1": ["wr"]}}])
        with patch.object(wf.to_mscz, "convert") as cli:
            with self.assertRaisesRegex(ValueError, "unclosed_tie"):
                wf.advance(self.pdf, self.work)
            cli.assert_not_called()

    def test_cli_failure_keeps_xml_and_retry_works(self):
        self.populate()
        with patch.object(wf.to_mscz, "convert", side_effect=FileNotFoundError("missing")):
            with self.assertRaisesRegex(RuntimeError, "MSCZ 未完成"):
                wf.advance(self.pdf, self.work)
        self.assertEqual(len(list(self.work.glob("run-*/*.musicxml"))), 1)
        self.assertEqual(self.step()["stage"], "review")

    def test_imported_score_missing_staff_or_measure(self):
        archive = self.work / "broken.mscz"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("main.mscx", "<museScore><Score><Staff><Measure/></Staff></Score></museScore>")
        for body in ("<measure/><measure/>", "<measure><attributes><staves>2</staves></attributes></measure>"):
            with self.assertRaisesRegex(ValueError, "MSCZ"):
                wf.check_import({"output": archive, "mscx": ["main.mscx"]},
                                f"<score-partwise><part>{body}</part></score-partwise>")

    def test_explicit_system_boundary_and_changed_clef(self):
        self.plan["pages"] = [[[1], [2]], []]
        write(self.path, self.plan)
        first = self.step()
        write(first["file"], [{"num": 1, "time": [3, 4], "key": -1,
                               "parts": {"P1": {"clef": "F4", "v1": ["C3:h."]}}}])
        second = self.step()
        state = second["incoming"]
        self.assertEqual((state["time"], state["key"], state["clefs"]["P1.1"]), ([3, 4], -1, "F4"))
        write(second["file"], [{"num": 2, "parts": {"P1": ["r:h."]}}])
        review = self.step()
        xml = review["outputs"][0]
        self.assertEqual(ET.parse(xml).find("./part/measure[2]/print").get("new-system"), "yes")
        self.assertEqual(review["no_hints"], [1, 2])
        self.assertIn("no_hints", review["next"])

    def test_plan_template_has_title_and_review_passes_active_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf, work = root / "t.pdf", root / "w"
            pdf.write_bytes(b"pdf")
            with patch.object(wf, "render", return_value=[work / "overview" / "p1.png"]):
                plan_res = wf.advance(pdf, work, xml_only=True)
            self.assertIn("title", json.loads(plan_res["file"].read_text(encoding="utf-8"))["score"])
        seen = []
        with patch.object(wf.staff_hints, "suggest", side_effect=lambda p, g, l, parts, st: seen.append((l, dict(st))) or None):
            self.plan["pages"] = [[[1], [2]], []]
            write(self.path, self.plan)
            first = self.step()
            write(first["file"], [{"num": 1, "key": -2, "parts": {"P1": {"clef": "F4", "v1": ["C3:w"]}}}])
            second = self.step()
            write(second["file"], [{"num": 2, "parts": {"P1": ["D3:w"]}}])
            seen.clear()
            rev = self.step()
            self.assertEqual(rev["stage"], "review")
            self.assertEqual(seen[0][1]["key"], 0)
            self.assertEqual(seen[1][1]["key"], -2)
            self.assertEqual(seen[1][1]["clefs"]["P1.1"], "F4")

    def test_build_compare_strips_stacks_source_over_proof(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def make_page(path, y_starts):
                im = Image.new("RGB", (400, 420), (255, 255, 255))
                d = ImageDraw.Draw(im)
                for y0 in y_starts:
                    for k in range(5):
                        d.line((30, y0 + k * 10, 370, y0 + k * 10), fill=(0, 0, 0), width=2)
                im.save(path)
            s_full = root / "s.png"; make_page(s_full, [40, 240])
            s1 = root / "s1.png"; Image.open(s_full).crop((0, 0, 400, 190)).save(s1)
            s2 = root / "s2.png"; Image.open(s_full).crop((0, 190, 400, 420)).save(s2)
            p1 = root / "proof-1.png"; make_page(p1, [40])
            p2 = root / "proof-2.png"; make_page(p2, [40])
            strips = wf.build_compare_strips(root, 1, [[1], [2]], [s_full, s1, s2], [p1, p2], 0, 2)
            self.assertEqual(len(strips), 2)
            for sp in strips:
                self.assertTrue(sp.is_file())
                with Image.open(sp) as im:
                    self.assertGreater(im.height, 400)
            wide = root / "wide.png"
            Image.new("RGB", (2000, 500), (255, 255, 255)).save(wide)
            zooms = wf.split_wide_crop(wide, 4)
            self.assertEqual(len(zooms), 2)
            for zp in zooms:
                self.assertTrue(zp.is_file())
                with Image.open(zp) as im:
                    self.assertEqual(im.height, 500)
                    self.assertGreater(im.width, 1050)
            self.assertEqual(wf.split_wide_crop(wide, 2), [])
