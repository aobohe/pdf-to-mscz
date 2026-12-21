#!/usr/bin/env python3
"""Convert MusicXML with a local MuseScore CLI and verify the resulting MSCZ."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


def find_mscore(explicit):
    candidates = [
        explicit, os.environ.get("MSCORE_BIN"), "mscore4", "mscore", "musescore4",
        "musescore", "mscore4portable",
        "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
        "~/Applications/MuseScore 4.app/Contents/MacOS/mscore",
        r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
    ]
    for candidate in candidates:
        if candidate:
            binary = shutil.which(os.path.expanduser(candidate))
            if binary:
                return binary
    raise FileNotFoundError(
        "MuseScore CLI not found. Set --mscore or MSCORE_BIN. "
        "也可在 MuseScore Studio 中选择 文件 → 打开 .musicxml，再选 文件 → 另存为 .mscz")


def export(binary, source, target):
    env = os.environ.copy()
    if sys.platform.startswith("linux") and not env.get("DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run([binary, "-o", str(target.absolute()), str(source.absolute())],
                            capture_output=True, env=env, timeout=120)
    if result.returncode:
        detail = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise RuntimeError(f"MuseScore exit {result.returncode}: {detail}")


def verify(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("MuseScore did not produce a non-empty MSCZ")
    with zipfile.ZipFile(path) as archive:
        damaged = archive.testzip()
        if damaged is not None:
            raise ValueError(f"Damaged ZIP member: {damaged}")
        if "META-INF/container.xml" not in archive.namelist():
            raise ValueError("Missing META-INF/container.xml")
        scores = [name for name in archive.namelist() if name.lower().endswith(".mscx")]
        if not scores:
            raise ValueError("Missing .mscx score in archive")
        for name in scores:
            ET.fromstring(archive.read(name))
    return scores


def check_target(path, source, force):
    if path.resolve() == source or (path.exists() and path.samefile(source)):
        raise ValueError("Refusing to replace the input score")
    if path.is_dir():
        raise IsADirectoryError(str(path))
    if not force and (path.exists() or path.is_symlink()):
        raise FileExistsError(f"{path} exists. Use --force to replace")


def publish(staged, path, force):
    if force:
        staged.replace(path)
    else:
        with staged.open("rb") as src, path.open("xb") as dest:
            shutil.copyfileobj(src, dest)


def convert(args):
    source = args.input.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Input must be a file")
    target = args.output
    if target.suffix.lower() != ".mscz":
        raise ValueError("Output name must end in .mscz")
    check_target(target, source, args.force)
    binary = find_mscore(args.mscore)
    target.parent.mkdir(parents=True, exist_ok=True)
    images = []
    # Keep a previous working score intact even if conversion or export fails.
    with ExitStack() as stack:
        work = stack.enter_context(tempfile.TemporaryDirectory(dir=target.parent))
        score = Path(work) / target.name
        export(binary, source, score)
        scores = verify(score)
        if args.export_png:
            folder = args.export_png
            folder.mkdir(parents=True, exist_ok=True)
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=folder)))
            export(binary, score, stage / "page.png")
            images = sorted(stage.glob("page*.png"))
            if not images:
                raise ValueError("MuseScore did not export any PNG files")
            for image in images:
                with image.open("rb") as file:
                    if file.read(8) != b"\x89PNG\r\n\x1a\n":
                        raise ValueError(f"Invalid PNG: {image.name}")
                check_target(folder / image.name, source, args.force)
        publish(score, target, args.force)
        for image in images:
            publish(image, args.export_png / image.name, args.force)
    return dict(ok=True, mscore=binary, output=str(target), mscx=scores,
                pngs=[str(args.export_png / image.name) for image in images])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--force", action="store_true",
                        help="Replace existing output score and matching PNG files")
    parser.add_argument("--export-png", type=Path, metavar="DIR")
    parser.add_argument("--mscore", metavar="PATH")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = convert(args)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, ET.ParseError,
            subprocess.TimeoutExpired) as exc:
        if args.json:
            print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"Verified {result['output']} ({', '.join(result['mscx'])})")
        for path in result["pngs"]:
            print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
