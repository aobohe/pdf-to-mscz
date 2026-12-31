#!/usr/bin/env python3
"""Render selected one-based PDF pages as PNGs (with optional margin trim and system split)."""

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


def _require_pil():
    try:
        from PIL import Image
        return Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required for --trim-margins / --split-systems "
            "(python3 -m pip install pillow)"
        ) from exc


def _ink_profiles(gray_image, threshold=165):
    """Compute row/col ink presence without blurring thin vertical system barlines."""
    from PIL import ImageFilter
    w, h = gray_image.size
    # MinFilter(3) dilates 1-2 px dark barlines before downsampling so system brackets stay intact.
    darkened = gray_image.filter(ImageFilter.MinFilter(3))
    sw = min(w, 600)
    sh = max(1, int(round(h * (sw / w))))
    small = darkened.resize((sw, sh))
    data = small.tobytes()
    row_counts = [0] * sh
    col_counts = [0] * sw
    for y in range(sh):
        off = y * sw
        rc = 0
        for x in range(sw):
            if data[off + x] < threshold:
                rc += 1
                col_counts[x] += 1
        row_counts[y] = rc
    return row_counts, col_counts, sw, sh


def trim_margins_inplace(path, threshold=165, pad_frac=0.015):
    Image = _require_pil()
    with Image.open(path) as raw:
        im = raw.convert("RGB")
    w, h = im.size
    row_counts, col_counts, sw, sh = _ink_profiles(im.convert("L"), threshold=threshold)
    ys = [y for y, c in enumerate(row_counts) if c >= 2]
    xs = [x for x, c in enumerate(col_counts) if c >= 2]
    if not ys or not xs:
        return w, h
    sx, sy = w / sw, h / sh
    pad_x = int(w * pad_frac)
    pad_y = int(h * pad_frac)
    left = max(0, int(xs[0] * sx) - pad_x)
    right = min(w, int((xs[-1] + 1) * sx) + pad_x)
    top = max(0, int(ys[0] * sy) - pad_y)
    bottom = min(h, int((ys[-1] + 1) * sy) + pad_y)
    if right > left and bottom > top:
        im.crop((left, top, right, bottom)).save(path, format="PNG")
        return right - left, bottom - top
    return w, h


def _staff_cluster_cuts(gray_im, expected_systems=None):
    """Split systems by clustering detected five-line staves; survives scan bleed-through."""
    try:
        import numpy as np
        import staff_hints
    except ImportError:
        return None
    arr = np.asarray(gray_im)
    h = arr.shape[0]
    staves = list(staff_hints.staff_lines(arr))
    if len(staves) < 2:
        return None
    groups = staff_hints.cluster_systems(arr, staves)
    if expected_systems is not None and len(groups) != expected_systems:
        if expected_systems > 0 and len(staves) % expected_systems == 0:
            per = len(staves) // expected_systems
            groups = [staves[i * per:(i + 1) * per] for i in range(expected_systems)]
        else:
            return None
    if len(groups) < 2:
        return None
    cuts = [0]
    for prev_g, next_g in zip(groups, groups[1:]):
        y_bot = round(prev_g[-1][0])
        y_top = round(next_g[0][0] - 4 * next_g[0][1])
        gap = y_top - y_bot
        if gap < 6:
            return None
        lo = min(h - 1, max(0, y_bot + max(2, int(gap * 0.15))))
        hi = min(h, max(lo + 1, y_top - max(2, int(gap * 0.15))))
        # Cut through the lightest horizontal row between the two systems.
        darkness = (arr[lo:hi, :] < 180).mean(axis=1)
        best = lo + int(np.argmin(darkness))
        cuts.append(best)
    cuts.append(h)
    return cuts


def split_systems_from_page(page_path, stage_dir, page_num, threshold=165, expected_systems=None):
    """Split a rendered score page into horizontal system crops."""
    Image = _require_pil()
    with Image.open(page_path) as raw:
        im = raw.convert("RGB")
    w, h = im.size
    gray = im.convert("L")
    cuts = _staff_cluster_cuts(gray, expected_systems=expected_systems)
    if cuts is None:
        rows, _, sw, sh = _ink_profiles(gray, threshold=threshold)

        # Anchor cuts on staff-like bands, never on title or lyric height.
        # Only split through blank space. When uncertain keep the entire page.
        anchors = []
        start = None
        for y, ink in enumerate(rows + [0]):
            if ink and start is None:
                start = y
            elif not ink and start is not None:
                if sum(c >= 0.30 * sw for c in rows[start:y]) >= 5:
                    anchors.append((start, y))
                start = None

        cuts = [0]
        for (_, end), (start, _) in zip(anchors, anchors[1:]):
            gap = best = midpoint = 0
            for y in range(end, start):
                gap = gap + 1 if not rows[y] else 0
                if gap > best:
                    best = gap
                    midpoint = y + 1 - gap // 2
            if best >= max(4, int(sh * 0.012)):
                cuts.append(round(midpoint * h / sh))
        cuts.append(h)

    # Tile the full, untrimmed page so no marginalia or short staves disappear.
    crops = []
    for idx, (cy0, cy1) in enumerate(zip(cuts, cuts[1:]), 1):
        name = f"page-{page_num:03d}-sys-{idx:02d}.png"
        staged = stage_dir / name
        im.crop((0, cy0, w, cy1)).save(staged, format="PNG")
        cw, ch = dimensions(staged)
        crops.append((idx, name, staged, cw, ch))
    return crops


def _publish(staged, dest, overwrite):
    if overwrite:
        staged.replace(dest)
    else:
        with staged.open("rb") as src, dest.open("xb") as out:
            shutil.copyfileobj(src, out)


def convert(args):
    if args.dpi <= 0:
        raise ValueError("DPI must be positive")
    source = args.input.resolve(strict=True)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out_dir) as directory:
        temp = Path(directory)
        with backend(source, args.dpi, temp) as (name, count, render):
            selected = list(pages(args.pages, count))
            targets = {n: args.out_dir / f"page-{n:03d}.png" for n in selected}
            for path in targets.values():
                if (path.exists() or path.is_symlink()) and not args.overwrite:
                    raise FileExistsError(f"{path} exists. Use --overwrite to replace")
                if source == path.resolve():
                    raise ValueError("Refusing to overwrite the source")
            output = []
            systems_out = []
            staged_systems = []
            for number, path in targets.items():
                staged = temp / path.name
                render(number, staged)
                if args.split_systems:
                    top = 0
                    exp = getattr(args, "expected_systems", None)
                    for s_idx, s_name, s_staged, sw, sh in split_systems_from_page(
                            staged, temp, number, expected_systems=exp):
                        s_dest = args.out_dir / s_name
                        if (s_dest.exists() or s_dest.is_symlink()) and not args.overwrite:
                            raise FileExistsError(f"{s_dest} exists. Use --overwrite to replace")
                        staged_systems.append((s_staged, s_dest))
                        systems_out.append(dict(page=number, system=s_idx, path=str(s_dest),
                                                width=sw, height=sh, top=top, bottom=top + sh))
                        top += sh
                if args.trim_margins:
                    width, height = trim_margins_inplace(staged)
                else:
                    width, height = dimensions(staged)
                output.append(dict(page=number, path=str(path), width=width, height=height))
            for path in targets.values():
                _publish(temp / path.name, path, args.overwrite)
            for s_staged, s_dest in staged_systems:
                _publish(s_staged, s_dest, args.overwrite)
    res = dict(ok=True, backend=name, dpi=args.dpi, pages=output)
    if args.split_systems:
        res["systems"] = systems_out
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=250)
    parser.add_argument("--pages", help="Example: 1,3,5-7")
    parser.add_argument("--trim-margins", action="store_true",
                        help="Crop excess outer whitespace around rendered pages")
    parser.add_argument("--split-systems", action="store_true",
                        help="Also export per-system cropped PNGs (page-NNN-sys-MM.png)")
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
        for item in result.get("systems", []):
            print("  sys {system}: {path} ({width} x {height} px)".format(**item))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
