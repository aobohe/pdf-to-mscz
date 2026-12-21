#!/usr/bin/env python3
"""Render selected one-based PDF pages as PNGs for local score review."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile


def pages(spec, count):
    if count < 1:
        raise ValueError("PDF has no pages")
    if spec is None:
        return range(1, count + 1)
    selected = set()
    for item in spec.split(","):
        match = re.fullmatch(r"([0-9]+)(?:\s*-\s*([0-9]+))?", item.strip())
        if not match:
            raise ValueError("Use one-based pages, e.g. --pages 1,3,5-7")
        start = int(match[1])
        end = int(match[2] or match[1])
        if not 1 <= start <= end <= count:
            raise ValueError(f"Invalid range {item!r} for {count} pages")
        selected.update(range(start, end + 1))
    return sorted(selected)


def run(command):
    result = subprocess.run(command, capture_output=True, timeout=120,
                            env=dict(os.environ, LC_ALL="C"))
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace").strip()
                           or f"{command[0]} failed ({result.returncode})")
    return result.stdout


def poppler_count(binary, source, temp):
    info = shutil.which("pdfinfo")
    if info:
        match = re.search(rb"^Pages:\s+(\d+)", run([info, source]), re.M)
        if match:
            return int(match[1])
    # A minimal Poppler install may only provide pdftoppm.
    run([binary, "-scale-to", "1", source, temp / "count"])
    return sum(1 for _ in temp.glob("count-*.ppm"))


@contextmanager
def backend(source, dpi, temp):
    try:
        import pymupdf as fitz
    except (ImportError, OSError):
        try:
            import fitz
        except (ImportError, OSError, RuntimeError):
            fitz = None
    if hasattr(fitz, "open") and hasattr(fitz, "Matrix"):
        with fitz.open(str(source)) as doc:
            if doc.needs_pass:
                raise ValueError("PDF requires a password")

            def render(number, path):
                scale = dpi / 72
                pix = doc[number - 1].get_pixmap(matrix=fitz.Matrix(scale, scale))
                pix.save(str(path))

            yield "pymupdf", len(doc), render
        return
    try:
        import pypdfium2 as pdfium
        from PIL import Image
    except (ImportError, OSError):
        pdfium = Image = None
    if pdfium and Image:
        doc = pdfium.PdfDocument(str(source))
        try:
            def render(number, path):
                page = doc[number - 1]
                try:
                    bitmap = page.render(scale=dpi / 72)
                    try:
                        with bitmap.to_pil() as image:
                            image.save(path, format="PNG")
                    finally:
                        bitmap.close()
                finally:
                    page.close()

            yield "pypdfium2", len(doc), render
        finally:
            doc.close()
        return
    binary = shutil.which("pdftoppm")
    if not binary:
        raise RuntimeError("No PDF renderer. Install one / 未找到 PDF 渲染工具，请安装 "
                           "python3 -m pip install pymupdf 或 brew install poppler")

    def render(number, path):
        run([binary, "-f", str(number), "-l", str(number), "-r", str(dpi),
             "-png", "-singlefile", source, path.with_suffix("")])

    yield "pdftoppm", poppler_count(binary, source, temp), render


def dimensions(path):
    with path.open("rb") as file:
        header = file.read(24)
    if len(header) != 24 or not header.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        raise ValueError(f"Invalid PNG: {path.name}")
    width, height = struct.unpack(">II", header[16:])
    if not width or not height:
        raise ValueError(f"Invalid image dimensions: {path.name}")
    return width, height


def convert(args):
    if args.dpi <= 0:
        raise ValueError("DPI must be positive")
    source = args.input.resolve(strict=True)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out_dir) as directory:
        temp = Path(directory)
        with backend(source, args.dpi, temp) as (name, count, render):
            targets = {n: args.out_dir / f"page-{n:03d}.png"
                       for n in pages(args.pages, count)}
            for path in targets.values():
                if (path.exists() or path.is_symlink()) and not args.overwrite:
                    raise FileExistsError(f"{path} exists. Use --overwrite to replace")
                if source == path.resolve():
                    raise ValueError("Refusing to overwrite the source")
            output = []
            for number, path in targets.items():
                staged = temp / path.name
                render(number, staged)
                width, height = dimensions(staged)
                output.append(dict(page=number, path=str(path), width=width, height=height))
            for path in targets.values():
                staged = temp / path.name
                if args.overwrite:
                    staged.replace(path)
                else:
                    with staged.open("rb") as src, path.open("xb") as dest:
                        shutil.copyfileobj(src, dest)
    return dict(ok=True, backend=name, dpi=args.dpi, pages=output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=250)
    parser.add_argument("--pages", help="Example: 1,3,5-7")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = convert(args)
    except Exception as exc:  # Backends raise different PDF and filesystem errors.
        if args.json:
            print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{result['backend']} at {args.dpi} dpi")
        for page in result["pages"]:
            print("{path} ({width} x {height} px)".format(**page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
