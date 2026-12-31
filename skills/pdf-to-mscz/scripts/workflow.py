#!/usr/bin/env python3
"""Resume a local PDF transcription. The agent reads the music and reviews each page."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from types import SimpleNamespace

import build_musicxml as builder
import render_pdf_pages as renderer
import to_mscz
import staff_hints
from validate_musicxml import Validator


def digest(path):
    with path.open("rb") as file:
        h = hashlib.sha256()
        for block in iter(lambda: file.read(65536), b""):
            h.update(block)
        return h.hexdigest()


def create(path, value):
    with path.open("x", encoding="utf-8") as out:
        json.dump(value, out, indent=2, ensure_ascii=False)
        out.write("\n")


def read(path):
    try:
        return builder.load_spec(path)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def render(pdf, folder, page=None, expected_systems=None):
    # Cache only complete renders. Interrupted staging never becomes an input.
    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            stage = Path(tmp) / "render"
            try:
                renderer._require_pil()
                split = bool(page)
            except RuntimeError:
                split = False
            result = renderer.convert(SimpleNamespace(
                input=pdf, out_dir=stage, pages=str(page) if page else None,
                dpi=250 if page else 150, trim_margins=False, split_systems=split,
                expected_systems=expected_systems, overwrite=False))
            files = result["pages"] + result.get("systems", [])
            create(stage / "files.json", [Path(item["path"]).name for item in files])
            stage.rename(folder)
    images = [folder / name for name in read(folder / "files.json")]
    for image in images:
        renderer.dimensions(image)
    return images


def split_wide_crop(crop_path, measure_count):
    """Split a wide multi-measure system crop into overlapping left/right zoom halves."""
    if crop_path is None or measure_count < 3:
        return []
    try:
        from PIL import Image
    except ImportError:
        return []
    left_p = crop_path.with_name(crop_path.stem + "-L.png")
    right_p = crop_path.with_name(crop_path.stem + "-R.png")
    if left_p.is_file() and right_p.is_file():
        return [left_p, right_p]
    with Image.open(crop_path) as raw:
        w, h = raw.size
        if w < 1400:
            return []
        rgb = raw.convert("RGB")
        mid = w // 2
        overlap = max(24, int(w * 0.08))
        rgb.crop((0, 0, min(w, mid + overlap), h)).save(left_p, format="PNG")
        rgb.crop((max(0, mid - overlap), 0, w, h)).save(right_p, format="PNG")
    return [left_p, right_p]


def build_compare_strips(run, page, groups, source_images, proof_pngs, sys_offset, total_systems):
    """Stack each source system crop above its corresponding rendered proof system."""
    if not proof_pngs or len(source_images) - 1 != len(groups):
        return []
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return []
    out_dir = run / "compare"
    expected_out = [out_dir / f"p{page:03d}-sys-{line:02d}.png" for line in range(1, len(groups) + 1)]
    if all(p.is_file() for p in expected_out):
        return expected_out
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        stage = Path(tmp)
        proof_crops = []
        for idx, p_png in enumerate(proof_pngs, 1):
            for _, _, crop_path, _, _ in renderer.split_systems_from_page(p_png, stage, idx):
                proof_crops.append(crop_path)
        if len(proof_crops) != total_systems:
            return []
        out_dir.mkdir(exist_ok=True)
        try:
            font = ImageFont.load_default(size=18)
        except TypeError:
            font = ImageFont.load_default()
        banner = 28
        strips = []
        for line, nums in enumerate(groups, 1):
            src_path = source_images[line]
            prf_path = proof_crops[sys_offset + line - 1]
            with Image.open(src_path) as s_im, Image.open(prf_path) as p_im:
                s_rgb = s_im.convert("RGB")
                p_rgb = p_im.convert("RGB")
                target_w = max(s_rgb.width, p_rgb.width)
                if s_rgb.width != target_w:
                    s_rgb = s_rgb.resize((target_w, round(s_rgb.height * target_w / s_rgb.width)))
                if p_rgb.width != target_w:
                    p_rgb = p_rgb.resize((target_w, round(p_rgb.height * target_w / p_rgb.width)))
                total_h = banner + s_rgb.height + banner + p_rgb.height
                canvas = Image.new("RGB", (target_w, total_h), (255, 255, 255))
                draw = ImageDraw.Draw(canvas)
                draw.rectangle([(0, 0), (target_w, banner)], fill=(235, 242, 252))
                draw.text((12, 5), f"SOURCE p.{page} sys.{line} (m.{nums[0]}-{nums[-1]})",
                          fill=(20, 50, 110), font=font)
                canvas.paste(s_rgb, (0, banner))
                y_mid = banner + s_rgb.height
                draw.rectangle([(0, y_mid), (target_w, y_mid + banner)], fill=(235, 248, 236))
                draw.text((12, y_mid + 5), f"PROOF (MuseScore output, m.{nums[0]}-{nums[-1]})",
                          fill=(20, 95, 40), font=font)
                canvas.paste(p_rgb, (0, y_mid + banner))
                dest = out_dir / f"p{page:03d}-sys-{line:02d}.png"
                canvas.save(dest, format="PNG")
                strips.append(dest)
        return strips


def systems(plan, count):
    if set(plan) != {"score", "pages"} or not isinstance(plan["score"], dict):
        raise ValueError("plan.json 仅含 score 对象和 pages 数组")
    score = plan["score"]
    if ("measures" in score or not score.get("parts") or not score.get("time")
            or type(score.get("key")) is not int):
        raise ValueError("score 须有 parts、time 和 key，小节另填入分段文件")
    builder._check_layout(score["parts"], [])
    pages = plan["pages"]
    if not isinstance(pages, list) or len(pages) != count:
        raise ValueError(f"pages 应有 {count} 项，每页一个数组，无谱页用 []")
    rows = []
    for page, groups in enumerate(pages, 1):
        if not isinstance(groups, list):
            raise ValueError(f"第 {page} 页需登记谱行，例 [[1,2],[3,4]]")
        for line, nums in enumerate(groups, 1):
            if not isinstance(nums, list) or not nums or not all(
                    type(n) in (int, str) and str(n).strip() for n in nums):
                raise ValueError(f"第 {page} 页第 {line} 行需填写小节号数组")
            rows.append((page, line, nums))
    if not rows:
        raise ValueError("全谱未登记小节")
    return rows


def compile_score(score, work, rows):
    try:
        return builder.build_musicxml(score)
    except ValueError as exc:
        keys = set(re.findall(r"m\.([^\s:]+)", str(exc)))
        files = [f"p{page:03d}-s{line:02d}.json" for page, line, nums in rows
                 if keys.intersection(map(str, nums))]
        hint = ", ".join(files[:3]) or "plan.json"
        raise ValueError(f"{work} / {hint} — {str(exc)[:600]}") from exc


def handoff(score, work, rows):
    """Derive pending notations and active signatures from the completed prefix."""
    state = {k: score[k] for k in ("key", "time")}
    if not score["measures"]:
        return state
    text = compile_score(score, work, rows)
    check = Validator()
    check.validate(text)
    for issue in check.errors:
        if issue["code"] != "unclosed_tie":
            raise ValueError(f"请修正已录入的分段 {issue}")
    state["open"] = [i for i in check.errors + check.warnings if i["code"].startswith("unclosed_")]
    state["clefs"] = {}
    for part in ET.fromstring(text).findall("part"):
        for clef in part.findall("measure/attributes/clef"):
            staff = part.get("id") + "." + clef.get("number", "1")
            octaves = {"-1": "-8", "1": "+8"}
            state["clefs"][staff] = (clef.findtext("sign") + clef.findtext("line")
                                      + octaves.get(clef.findtext("clef-octave-change"), ""))
    for measure in score["measures"]:
        for k in ("key", "time"):
            if k in measure:
                state[k] = measure[k]
    return state


def assemble(pdf, work, plan, rows):
    score = dict(plan["score"], measures=[])
    expected = {f"p{p:03d}-s{s:02d}.json" for p, s, _ in rows}
    extras = sorted(f.name for f in work.glob("p*-s*.json") if f.name not in expected)
    if extras:
        raise ValueError(f"有骨架外的分段，请核对 plan.json 并保留旧稿另存：{extras}")
    previous = None
    empty = {p["id"]: ({"rh": [], "lh": []} if p.get("staves") == 2 else [])
             for p in score["parts"]}
    for page, line, nums in rows:
        chunk = work / f"p{page:03d}-s{line:02d}.json"
        template = [{"num": n, "parts": empty} for n in nums]
        group = read(chunk) if chunk.exists() else template
        if group == template:
            images = render(pdf, work / f"detail-{page:03d}", page,
                            expected_systems=len(plan["pages"][page - 1]))
            state = handoff(score, work, rows)
            if not chunk.exists():
                create(chunk, template)
            hints = staff_hints.suggest(images[0], plan["pages"][page-1], line, score["parts"], state)
            crop = images[line] if len(images) - 1 == len(plan["pages"][page - 1]) else None
            zooms = split_wide_crop(crop, len(nums))
            zoom_note = "优先看 zoom_crops（左半/右半放大图，含重叠防截断）逐音核对线间，" if zooms else ""
            return dict(stage="transcribe", head_hints=hints, page=page, system=line, numbers=nums,
                        file=chunk, full_page=images[0], crop=crop, zoom_crops=zooms,
                        previous=previous, incoming=state,
                        next=f"看整页与切图。{zoom_note}head_hints 每格一小节，已按当前调号预填调内升降，未含临时记号与休止。核对临时还原/升降、行中换调、换谱号、速度、和弦各音、休止和延音。局部个别音位拿不准时先按最佳判断录入并记下疑点，待 review 对图修正，勿留空退出。填 file 后重跑。")
        previous = chunk
        if (not isinstance(group, list) or not all(isinstance(m, dict) for m in group)
                or [str(m.get("num")) for m in group] != list(map(str, nums))):
            raise ValueError(f"{chunk} 需要按原顺序填写小节 {nums}，请对照 plan.json")
        # Keep reference and proof pages aligned where the importer permits it.
        if score["measures"]:
            group[0].setdefault("break_before", "page" if line == 1 else "system")
        score["measures"].extend(group)
    return {"score": score}


def check_import(converted, text):
    source = ET.fromstring(text)
    expected = len(source.findall("part")[0].findall("measure"))
    staves = sum(int(part.findtext("measure/attributes/staves", "1"))
                 for part in source.findall("part"))
    with zipfile.ZipFile(converted["output"]) as archive:
        root = ET.fromstring(archive.read(converted["mscx"][0]))
    actual = [len(staff.findall("Measure")) for staff in root.findall("./Score/Staff")]
    if actual != [expected] * staves:
        raise ValueError(f"MSCZ 预计 {staves} 个谱表，每表 {expected} 小节，实际为 {actual}")


def export(work, pdf, text, xml_only, revision):
    # Cache by input revision, including checksums for user-editable outputs.
    for run in sorted(work.glob("run-*")):
        receipt = run / "receipt.json"
        if receipt.is_file():
            record = read(receipt)
            if record["revision"] == revision and all(
                    (run / name).is_file() and digest(run / name) == sha
                    for name, sha in record["files"].items()):
                return run, record
    run = Path(tempfile.mkdtemp(prefix="run-", dir=work))
    xml = run / (pdf.stem + ".musicxml")
    with xml.open("x", encoding="utf-8") as stream:
        stream.write(text)
    check = Validator()
    check.validate(xml.read_text(encoding="utf-8"))
    if check.errors:
        create(run / "errors.json", check.errors)
        raise ValueError(f"{run}/errors.json 共 {len(check.errors)} 项，首项 {check.errors[0]}")
    files = [xml]
    if not xml_only:
        try:
            converted = to_mscz.convert(SimpleNamespace(
                input=xml, output=xml.with_suffix(".mscz"), export_png=run / "proof",
                png_dpi=200, export_audio=None, mscore=None, force=False, transparent_png=False))
            check_import(converted, text)
        except Exception as exc:
            sandbox_tip = ""
            if "PasteBoard" in str(exc) or "exit -6" in str(exc):
                sandbox_tip = " 检测到受限沙箱环境阻止 MuseScore CLI 启动，请追加 --xml-only 继续核对并交付经校验的 MusicXML。"
            raise RuntimeError(f"MSCZ 未完成。结构校验通过的 XML 位于 {xml}。{sandbox_tip}{exc}") from exc
        files += [Path(converted["output"])] + [Path(p) for p in converted["pngs"]]
    record = dict(revision=revision, warnings=check.warnings,
                  files={str(f.relative_to(run)): digest(f) for f in files})
    if not xml_only:
        record["png_verification"] = converted["png_verification"]
    create(run / "receipt.json", record)
    return run, record


def advance(pdf, work, xml_only=False, reviewed=None):
    pdf = pdf.resolve(strict=True)
    if pdf.suffix.lower() != ".pdf":
        raise ValueError("请提供 PDF 文件，其他格式见 SKILL.md")
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    source = work / "source.json"
    identity = dict(path=str(pdf), sha256=digest(pdf))
    if not source.exists():
        if any(work.iterdir()):
            raise ValueError("首次运行请选择新的空工作目录")
        create(source, identity)
    if read(source) != identity:
        raise ValueError("原谱路径或内容已变，请保留旧稿，核对版本后换工作目录")
    overview = render(pdf, work / "overview")
    path = work / "plan.json"
    template = dict(score=dict(title="", parts=[], key=None, time=[]), pages=[None]*len(overview))
    if not path.exists():
        create(path, template)
    plan = read(path)
    if plan == template:
        return dict(stage="plan", file=path, pages=len(overview), images=overview[0].parent,
                    next="按页读图，填写 title（有标题时）、score 和每页各行的小节号，重跑原命令。")
    rows = systems(plan, len(overview))
    result = assemble(pdf, work, plan, rows)
    if "stage" in result:
        return result
    score = result["score"]
    text = compile_score(score, work, rows)
    if digest(pdf) != identity["sha256"]:
        raise ValueError("原谱在处理中发生变化，请核对版本")
    revision = hashlib.sha256(json.dumps(
        [identity, plan, text, xml_only], sort_keys=True).encode()).hexdigest()
    run, record = export(work, pdf, text, xml_only, revision)
    result = dict(folder=run, measures=len(score["measures"]), parts=len(score["parts"]),
                  errors=0, warnings=len(record["warnings"]), report=run / "receipt.json",
                  outputs=[run / f for f in record["files"] if not f.endswith(".png")])
    for page, groups in enumerate(plan["pages"], 1):
        if not groups:
            continue
        token = f"{run.name}-p{page:03d}"
        mark = run / f"review-{page:03d}.json"
        if mark.exists() and read(mark) == {"revision": revision}:
            continue
        if reviewed == token:
            create(mark, dict(revision=revision))
            reviewed = None
            continue
        if reviewed:
            raise ValueError("核对标记与当前版本或页码不符，请去掉 --reviewed 重新查看")
        images = render(pdf, work / f"detail-{page:03d}", page, expected_systems=len(groups))
        offset = sum(len(g) for prev in plan["pages"][:page-1] for g in prev)
        sys_offset = sum(len(prev) for prev in plan["pages"][:page-1])
        flags = []
        unavailable = []
        xml_root = ET.fromstring(text)
        # Compute active clefs and key entering each system on this page.
        for line, nums in enumerate(groups, 1):
            row_state = dict(key=score["key"], clefs={})
            for m in score["measures"][:offset]:
                if "key" in m:
                    row_state["key"] = m["key"]
            octaves = {"-1": "-8", "1": "+8"}
            for part in xml_root.findall("part"):
                for bar in part.findall("measure")[:offset]:
                    for clef in bar.findall("attributes/clef"):
                        staff = part.get("id") + "." + clef.get("number", "1")
                        row_state["clefs"][staff] = (clef.findtext("sign") + clef.findtext("line")
                                                     + octaves.get(clef.findtext("clef-octave-change"), ""))
            hints = staff_hints.suggest(images[0], groups, line, score["parts"], row_state)
            if hints is None:
                unavailable.append(line)
            else:
                flags.extend(staff_hints.differences(text, offset, hints))
            offset += len(nums)
        proof_pngs = sorted([run / f for f in record["files"] if f.endswith(".png")],
                            key=to_mscz._page_sort_key)
        strips = build_compare_strips(run, page, groups, images, proof_pngs, sys_offset, len(rows)) if not xml_only else []
        tempo = [m["tempo"] for m in score["measures"] if "tempo" in m]
        no_hint_note = f" 注意：第 {unavailable} 行无符头校验（no_hints），请重点放大原图与对照图逐小节精核该行。" if unavailable else ""
        strip_note = "优先逐张打开 compare_strips（上=原谱，下=成品）上下对齐核对音高、节奏与休止，" if strips else ""
        return dict(result, stage="review", source=images[0], systems=groups,
                    tempo_in_measures=tempo or "未录入小节速度，检查谱面左上角及后续变速",
                    check_by_eye=flags[:10], discrepancies=len(flags), no_hints=unavailable,
                    compare=run / "proof" if not xml_only else result["outputs"][0],
                    compare_strips=strips,
                    next=f"{strip_note}回看原谱与成品，逐项核实 check_by_eye、warnings 和速度。{no_hint_note}有未决疑点只报待核草稿，无误才追加 --reviewed {token}，有误改分段并重跑。")
    if reviewed:
        raise ValueError("本版已核对，去掉 --reviewed 查看结果")
    return dict(result, stage="ready", next="交付 outputs，报告核对范围、警告及尚未试听的内容。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--xml-only", action="store_true")
    parser.add_argument("--reviewed", help="Mark one inspected source page using its current token")
    args = parser.parse_args()
    try:
        result = advance(**vars(args))
    except Exception as exc:
        print(json.dumps(dict(stage="fix", error=str(exc), work=str(args.work),
                              next="核对对应文件或依赖，修复后重跑原命令，不加 --reviewed。"),
                         ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
