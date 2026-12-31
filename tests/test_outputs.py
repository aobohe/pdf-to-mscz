"""Regression checks with synthetic files, no MuseScore process required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pdf-to-mscz" / "scripts"))
import render_pdf_pages as render
import to_mscz as exporter

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class OutputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    @unittest.skipUnless(Image, "Pillow needed")
    def test_short_staves_and_marginalia_survive(self):
        page = self.folder / "test.png"
        im = Image.new("RGB", (600, 1000), "white")
        draw = ImageDraw.Draw(im)
        draw.text((20, 5), "Title", fill="black")
        for y in (100, 400, 700):
            for i in range(5):
                draw.line((60, y+i*15, 540, y+i*15), fill="black", width=2)
            draw.line((60, y, 60, y+60), fill="black", width=2)
            draw.text((0, y+80), "Lyrics", fill="black")
        draw.text((5, 980), "Footer", fill="black")
        im.save(page)
        crops = render.split_systems_from_page(page, self.folder, 1)
        self.assertEqual(len(crops), 3)
        restored = []
        for _, _, path, _, _ in crops:
            with Image.open(path) as crop:
                restored.append(crop.tobytes())
        self.assertEqual(b"".join(restored), im.tobytes())

    def test_score_must_be_referenced_and_contain_measures(self):
        path = self.folder / "result.mscz"
        valid = '<museScore><Score><Staff><Measure/></Staff></Score></museScore>'
        container = '<container><rootfiles><rootfile full-path="main.mscx"/></rootfiles></container>'
        for manifest, body in (("broken", valid), (container.replace("main", "wrong"), valid),
                               (container, "<invalid/>"), (container, "<museScore><Score/></museScore>"),
                               (container, valid)):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("META-INF/container.xml", manifest)
                archive.writestr("main.mscx", body)
            if manifest == container and body == valid:
                self.assertEqual(exporter.verify(path), ["main.mscx"])
            else:
                with self.assertRaises((ET.ParseError, ValueError)):
                    exporter.verify(path)

    def test_missing_explicit_binary_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            exporter.find_mscore(str(self.folder / "does-not-exist"))

    def test_truncated_output_is_rejected(self):
        path = self.folder / "bad.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        with self.assertRaises((OSError, ValueError)):
            exporter.check_png(path, False)
        with patch.dict(sys.modules, {"PIL": None}), self.assertRaises(ValueError):
            exporter.check_png(path, False)
        path = self.folder / "empty.wav"
        path.write_bytes(b"x")
        with self.assertRaises(ValueError):
            exporter.probe_audio(path)

    @unittest.skipUnless(Image, "Pillow needed")
    def test_verified_white_background_and_stdlib_fallback(self):
        path = self.folder / "proof.png"
        Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(path)
        self.assertEqual(exporter.check_png(path, True), "decoded")
        with Image.open(path) as im:
            self.assertEqual(im.getpixel((0, 0)), (255, 255, 255))
        with patch.dict(sys.modules, {"PIL": None}):
            self.assertEqual(exporter.check_png(path, False), "chunks_only")


if __name__ == "__main__":
    unittest.main()
