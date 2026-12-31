#!/usr/bin/env python3
"""Convert MusicXML with a local MuseScore CLI and verify the resulting MSCZ, PNGs, and optional audio."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".flac"}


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


def export(binary, source, target, extra_args=None):
    env = os.environ.copy()
    if sys.platform.startswith("linux") and not env.get("DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    cmd = [binary] + list(extra_args or []) + ["-o", str(target.absolute()), str(source.absolute())]
    result = subprocess.run(cmd, capture_output=True, env=env, timeout=180)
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


def flatten_white_bg(path):
    """Composite a transparent RGBA PNG onto an opaque white RGB background if Pillow is available."""
    try:
        from PIL import Image
    except ImportError:
        return
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as im:
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            bg.save(path, format="PNG")


def probe_audio(path):
    info = {"path": str(path), "bytes": path.stat().st_size}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        alt = Path.home() / "Library/Application Support/bilibili/ffmpeg/ffmpeg"
        if alt.is_file() and os.access(alt, os.X_OK):
            ffmpeg = str(alt)
    if ffmpeg:
        try:
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True, timeout=60,
            )
            stderr = proc.stderr or ""
            m_dur = re.search(r"Duration:\s*([0-9:.]+)", stderr)
            m_mean = re.search(r"mean_volume:\s*([-0-9.]+)\s*dB", stderr)
            m_max = re.search(r"max_volume:\s*([-0-9.]+)\s*dB", stderr)
            if m_dur:
                info["duration"] = m_dur.group(1)
            if m_mean:
                info["mean_volume_db"] = float(m_mean.group(1))
            if m_max:
                info["max_volume_db"] = float(m_max.group(1))
            return info
        except Exception:
            pass
    afinfo = shutil.which("afinfo")
    if afinfo:
        try:
            proc = subprocess.run([afinfo, str(path)], capture_output=True, text=True, timeout=30)
            m_dur = re.search(r"estimated duration:\s*([0-9.]+)\s*sec", proc.stdout or "")
            if m_dur:
                info["duration_seconds"] = float(m_dur.group(1))
        except Exception:
            pass
    return info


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


def _page_sort_key(path):
    match = re.search(r"(\d+)$", path.stem)
    return (int(match.group(1)) if match else 0, path.name)


def convert(args):
    source = args.input.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Input must be a file")
    target = args.output
    if target.suffix.lower() != ".mscz":
        raise ValueError("Output name must end in .mscz")
    if args.png_dpi < 0:
        raise ValueError("--png-dpi must be >= 0")
    check_target(target, source, args.force)

    audio_target = args.export_audio
    if audio_target is not None:
        if audio_target.suffix.lower() not in AUDIO_EXTS:
            raise ValueError(f"--export-audio extension must be one of {sorted(AUDIO_EXTS)}")
        check_target(audio_target, source, args.force)

    binary = find_mscore(args.mscore)
    target.parent.mkdir(parents=True, exist_ok=True)
    images = []
    audio_info = None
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
            png_args = ["-r", str(args.png_dpi)] if args.png_dpi > 0 else []
            export(binary, score, stage / "page.png", extra_args=png_args)
            images = sorted(stage.glob("page*.png"), key=_page_sort_key)
            if not images:
                raise ValueError("MuseScore did not export any PNG files")
            for image in images:
                with image.open("rb") as file:
                    if file.read(8) != b"\x89PNG\r\n\x1a\n":
                        raise ValueError(f"Invalid PNG: {image.name}")
                if not args.transparent_png:
                    flatten_white_bg(image)
                check_target(folder / image.name, source, args.force)

        staged_audio = None
        if audio_target is not None:
            audio_target.parent.mkdir(parents=True, exist_ok=True)
            audio_stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=audio_target.parent)))
            staged_audio = audio_stage / audio_target.name
            export(binary, score, staged_audio)
            if not staged_audio.is_file() or not staged_audio.stat().st_size:
                raise ValueError("MuseScore did not produce a non-empty audio file")

        publish(score, target, args.force)
        for image in images:
            publish(image, args.export_png / image.name, args.force)
        if staged_audio is not None:
            publish(staged_audio, audio_target, args.force)
            audio_info = probe_audio(audio_target)

    res = dict(ok=True, mscore=binary, output=str(target), mscx=scores,
               pngs=[str(args.export_png / image.name) for image in images])
    if audio_info is not None:
        res["audio"] = audio_info
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--force", action="store_true",
                        help="Replace existing output score, matching PNGs, and audio")
    parser.add_argument("--export-png", type=Path, metavar="DIR")
    parser.add_argument("--png-dpi", type=int, default=200,
                        help="Resolution for --export-png (default: 200; 0 uses MuseScore default)")
    parser.add_argument("--transparent-png", action="store_true",
                        help="Keep MuseScore's default transparent PNG background")
    parser.add_argument("--export-audio", type=Path, metavar="FILE",
                        help="Also export playback audio (.mp3, .wav, .ogg, .flac)")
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
        if "audio" in result:
            a = result["audio"]
            extra = f" duration={a['duration']}" if "duration" in a else ""
            print(f"Audio: {a['path']} ({a['bytes']} bytes{extra})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
