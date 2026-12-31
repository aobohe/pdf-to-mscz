#!/usr/bin/env python3
"""Compile a compact JSON score specification into validated MusicXML 4.0."""

import argparse
from contextlib import contextmanager
from fractions import Fraction
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from xml.dom import minidom

DEFAULT_DIVISIONS = 24

DUR_QUARTER = {
    "w.":  (Fraction(6, 1),    "whole",   1, None),
    "w":   (Fraction(4, 1),    "whole",   0, None),
    "h.":  (Fraction(3, 1),    "half",    1, None),
    "h":   (Fraction(2, 1),    "half",    0, None),
    "q.":  (Fraction(3, 2),    "quarter", 1, None),
    "q":   (Fraction(1, 1),    "quarter", 0, None),
    "8.":  (Fraction(3, 4),    "eighth",  1, None),
    "8":   (Fraction(1, 2),    "eighth",  0, None),
    "16.": (Fraction(3, 8),    "16th",    1, None),
    "16":  (Fraction(1, 4),    "16th",    0, None),
    "32.": (Fraction(3, 16),   "32nd",    1, None),
    "32":  (Fraction(1, 8),    "32nd",    0, None),
    "ht":  (Fraction(4, 3),    "half",    0, (3, 2)),
    "qt":  (Fraction(2, 3),    "quarter", 0, (3, 2)),
    "8t":  (Fraction(1, 3),    "eighth",  0, (3, 2)),
    "16t": (Fraction(1, 6),    "16th",    0, (3, 2)),
}

KEY_FIFTHS_ORDER_SHARPS = ("F", "C", "G", "D", "A", "E", "B")
KEY_FIFTHS_ORDER_FLATS = ("B", "E", "A", "D", "G", "C", "F")

ALTER_TO_ACC = {
    -2: "flat-flat",
    -1: "flat",
     0: "natural",
     1: "sharp",
     2: "double-sharp",
}

PITCH_RE = re.compile(r"^(~?)([A-G])(bb|##|b|#|n?)([0-9])(!?)(~?)$")


def load_spec(path):
    """Load any JSON document, rejecting repeated keys before they discard data."""
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"{path}: duplicate JSON key {key!r}")
            obj[key] = value
        return obj

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


@contextmanager
def _at(where):
    try:
        yield
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError) as exc:
        detail = f"missing or invalid key {exc}" if isinstance(exc, KeyError) else str(exc)
        raise ValueError(f"{where}: {detail}") from exc


def _fields(obj, allowed):
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    extra = obj.keys() - set(allowed.split() if isinstance(allowed, str) else allowed)
    if extra:
        raise ValueError(f"Unknown field(s): {', '.join(sorted(map(str, extra)))}")
    if isinstance(obj.get("tempo"), dict):
        _fields(obj["tempo"], "unit dot bpm sound_tempo")


def key_alters(fifths):
    if not -7 <= fifths <= 7:
        raise ValueError(f"Key fifths must be in [-7, 7], got {fifths}")
    if fifths > 0:
        return {step: 1 for step in KEY_FIFTHS_ORDER_SHARPS[:fifths]}
    if fifths < 0:
        return {step: -1 for step in KEY_FIFTHS_ORDER_FLATS[:-fifths]}
    return {}


def parse_pitch(token):
    """Parse sounding pitch token like 'Bb4', '~F#3~', 'En4', 'F#3!'.
    Returns (step, alter, octave, tie_stop, tie_start, force_acc).
    Always write actual sounding accidentals (e.g. 'Bb4' = B-flat, 'B4' = B-natural).
    """
    match = PITCH_RE.fullmatch(token.strip())
    if not match:
        raise ValueError(f"Invalid pitch token: {token!r}")
    t_stop, step, acc, oct_s, force_s, t_start = match.groups()
    alter = {"bb": -2, "b": -1, "": 0, "n": 0, "#": 1, "##": 2}[acc]
    force = bool(force_s) or (acc == "n")
    return step, alter, int(oct_s), bool(t_stop), bool(t_start), force


def normalize_event(item):
    """Expand compact string shorthand into an event dict.
    Supported shorthands:
      'wr'              -> full-measure rest
      'r:q'             -> rest of duration 'q'
      'fwd:q'           -> forward of duration 'q'
      'G4:q'            -> single note
      'C4+E4+G4:h'      -> chord
    """
    if isinstance(item, dict):
        e = dict(item)
        if e.get("p") == "r" and e.get("d") == "wr":
            e["p"] = "wr"
            e["d"] = "w"
        elif e.get("p") == "wr" and "d" not in e:
            e["d"] = "w"
        elif isinstance(e.get("p"), str) and "+" in e["p"]:
            e["p"] = [p.strip() for p in e["p"].split("+")]
        return e
    if not isinstance(item, str):
        raise ValueError(f"Event must be dict or str, got {type(item).__name__}")
    text = item.strip()
    if text == "wr":
        return {"p": "wr", "d": "w"}
    if ":" not in text:
        raise ValueError(f"Shorthand event requires '<pitch|r|fwd>:<dur>', got {text!r}")
    head, dur = text.rsplit(":", 1)
    head, dur = head.strip(), dur.strip()
    if head in ("r", "fwd"):
        return {"p": head, "d": dur}
    if "+" in head:
        return {"p": [p.strip() for p in head.split("+")], "d": dur}
    return {"p": head, "d": dur}


def duration_ticks(dur_code, divisions):
    if dur_code not in DUR_QUARTER:
        raise ValueError(f"Unknown duration code: {dur_code!r}")
    quarters, note_type, dots, time_mod = DUR_QUARTER[dur_code]
    scaled = quarters * divisions
    if scaled.denominator != 1:
        raise ValueError(
            f"Duration {dur_code!r} ({quarters} quarters) is not an integer with divisions={divisions}"
        )
    return scaled.numerator, note_type, dots, time_mod


def _add_clef(parent, clef_code, number=None):
    clef = ET.SubElement(parent, "clef")
    if number is not None:
        clef.set("number", str(number))
    table = {
        "G2": ("G", "2", None),
        "G2-8": ("G", "2", "-1"),
        "G2+8": ("G", "2", "1"),
        "F4": ("F", "4", None),
        "F4-8": ("F", "4", "-1"),
        "C3": ("C", "3", None),
        "C4": ("C", "4", None),
        "percussion": ("percussion", "2", None),
    }
    if clef_code not in table:
        raise ValueError(f"Unknown clef code: {clef_code!r}")
    sign, line, oct_change = table[clef_code]
    ET.SubElement(clef, "sign").text = sign
    ET.SubElement(clef, "line").text = line
    if oct_change is not None:
        ET.SubElement(clef, "clef-octave-change").text = oct_change


def _add_direction(measure_el, ev_dict, staff_num=None, default_placement="above"):
    placement = ev_dict.get("placement", default_placement)

    if "rehearsal" in ev_dict:
        d = ET.SubElement(measure_el, "direction", placement="above")
        dt = ET.SubElement(d, "direction-type")
        r = ET.SubElement(dt, "rehearsal", enclosure="square")
        r.set("font-weight", "bold")
        r.set("font-size", "13")
        r.text = str(ev_dict["rehearsal"])
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)

    if "tempo" in ev_dict:
        tempo = ev_dict["tempo"]
        if isinstance(tempo, dict):
            unit = tempo.get("unit", "quarter")
            dot = bool(tempo.get("dot", False))
            bpm = tempo["bpm"]
            quarter_bpm = tempo.get("sound_tempo")
            if quarter_bpm is None:
                unit_q = {"whole": 4, "half": 2, "quarter": 1, "eighth": 0.5}[unit]
                quarter_bpm = bpm * unit_q * (1.5 if dot else 1.0)
        else:
            unit, dot, bpm, quarter_bpm = "quarter", False, tempo, tempo
        d = ET.SubElement(measure_el, "direction", placement="above")
        dt = ET.SubElement(d, "direction-type")
        met = ET.SubElement(dt, "metronome")
        ET.SubElement(met, "beat-unit").text = unit
        if dot:
            ET.SubElement(met, "beat-unit-dot")
        ET.SubElement(met, "per-minute").text = str(bpm)
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)
        sound_str = str(int(quarter_bpm)) if float(quarter_bpm).is_integer() else f"{quarter_bpm:g}"
        ET.SubElement(d, "sound", tempo=sound_str)

    if "words" in ev_dict:
        d = ET.SubElement(measure_el, "direction", placement=placement)
        dt = ET.SubElement(d, "direction-type")
        w = ET.SubElement(dt, "words")
        txt = str(ev_dict["words"])
        if any(k in txt.lower() for k in ("cresc", "dim", "rit", "rall", "a tempo", "poco", "molto", "accel")):
            w.set("font-style", "italic")
        w.text = txt
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)

    if "dyn" in ev_dict:
        dyn_place = ev_dict.get("dyn_placement", default_placement)
        d = ET.SubElement(measure_el, "direction", placement=dyn_place)
        dt = ET.SubElement(d, "direction-type")
        dy = ET.SubElement(dt, "dynamics")
        ET.SubElement(dy, str(ev_dict["dyn"]))
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)

    if "wedge" in ev_dict:
        wtype = ev_dict["wedge"]
        w_map = {"cresc": "crescendo", "dim": "diminuendo", "stop": "stop"}
        if wtype not in w_map:
            raise ValueError(f"Unknown wedge type: {wtype!r}")
        d = ET.SubElement(measure_el, "direction", placement=placement)
        dt = ET.SubElement(d, "direction-type")
        ET.SubElement(dt, "wedge", type=w_map[wtype])
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)

    if "octave_shift" in ev_dict:
        os_val = ev_dict["octave_shift"]
        d = ET.SubElement(measure_el, "direction", placement="above")
        dt = ET.SubElement(d, "direction-type")
        if os_val == "8va":
            ET.SubElement(dt, "octave-shift", type="down", size="8")
        elif os_val == "8vb":
            ET.SubElement(dt, "octave-shift", type="up", size="8")
        elif os_val == "stop":
            ET.SubElement(dt, "octave-shift", type="stop", size="8")
        else:
            raise ValueError(f"Unknown octave_shift: {os_val!r}")
        if staff_num is not None:
            ET.SubElement(d, "staff").text = str(staff_num)


def _emit_voice(measure_el, raw_events, voice_num, staff_num, measure_ticks,
                divisions, key_fifths, acc_state, open_lyric_lines,
                part_id, m_num, multi_staff=False, open_syllables=None):
    ticks = 0
    default_place = "below" if (multi_staff and staff_num == 1) else "above"
    key_map = key_alters(key_fifths)

    for index, raw in enumerate(raw_events, 1):
        with _at(f"event {index}"):
            e = normalize_event(raw)
            _fields(e, "p d clef placement rehearsal tempo words dyn dyn_placement wedge "
                    "octave_shift tuplet fermata tie grace slash stem slur arpeggiate staccato "
                    "accent tenuto breath caesura lyric extend post_wedge post_octave_shift")
            if not e["p"]:
                raise ValueError("Empty pitch or chord")
            if e.get("tie") not in (None, "stop", "start", "both"):
                raise ValueError("Use tie start, stop or both")
            if "clef" in e:
                attrs = ET.SubElement(measure_el, "attributes")
                _add_clef(attrs, e["clef"], number=staff_num if multi_staff else None)
            _add_direction(measure_el, e, staff_num=staff_num if multi_staff else None,
                           default_placement=default_place)
            p = e["p"]
            if p != "wr":
                dur_ticks, note_type, dots, time_mod = duration_ticks(e["d"], divisions)
            if p in ("r", "fwd", "wr") and ("lyric" in e or "extend" in e or "tie" in e):
                raise ValueError("A rest or forward cannot carry lyric, extend or tie")
        if p == "wr":
            note = ET.SubElement(measure_el, "note")
            ET.SubElement(note, "rest", measure="yes")
            ET.SubElement(note, "duration").text = str(measure_ticks)
            ET.SubElement(note, "voice").text = str(voice_num)
            if multi_staff:
                ET.SubElement(note, "staff").text = str(staff_num)
            ticks += measure_ticks
            continue

        if p == "fwd":
            fwd = ET.SubElement(measure_el, "forward")
            ET.SubElement(fwd, "duration").text = str(dur_ticks)
            ET.SubElement(fwd, "voice").text = str(voice_num)
            if multi_staff:
                ET.SubElement(fwd, "staff").text = str(staff_num)
            ticks += dur_ticks
            continue

        if p == "r":
            note = ET.SubElement(measure_el, "note")
            ET.SubElement(note, "rest")
            ET.SubElement(note, "duration").text = str(dur_ticks)
            ET.SubElement(note, "voice").text = str(voice_num)
            ET.SubElement(note, "type").text = note_type
            for _ in range(dots):
                ET.SubElement(note, "dot")
            if time_mod:
                tm = ET.SubElement(note, "time-modification")
                ET.SubElement(tm, "actual-notes").text = str(time_mod[0])
                ET.SubElement(tm, "normal-notes").text = str(time_mod[1])
            if multi_staff:
                ET.SubElement(note, "staff").text = str(staff_num)
            if e.get("tuplet") or e.get("fermata"):
                nots = ET.SubElement(note, "notations")
                if e.get("tuplet"):
                    ET.SubElement(nots, "tuplet", type=e["tuplet"])
                if e.get("fermata"):
                    ET.SubElement(nots, "fermata")
            ticks += dur_ticks
            continue

        pitches = p if isinstance(p, (list, tuple)) else [p]
        ev_tie = e.get("tie")
        is_grace = bool(e.get("grace"))

        for ci, tok in enumerate(pitches):
            with _at(f"event {index}"):
                step, alter, octave, p_stop, p_start, force_acc = parse_pitch(tok)
            tie_stop = p_stop or ev_tie in ("stop", "both")
            tie_start = p_start or ev_tie in ("start", "both")

            note = ET.SubElement(measure_el, "note")
            if is_grace:
                g_attrs = {"slash": "yes"} if e.get("slash", True) else {}
                ET.SubElement(note, "grace", **g_attrs)
            if ci > 0:
                ET.SubElement(note, "chord")
            pitch_el = ET.SubElement(note, "pitch")
            ET.SubElement(pitch_el, "step").text = step
            if alter != 0:
                ET.SubElement(pitch_el, "alter").text = str(alter)
            ET.SubElement(pitch_el, "octave").text = str(octave)
            if not is_grace:
                ET.SubElement(note, "duration").text = str(dur_ticks)

            if tie_stop:
                ET.SubElement(note, "tie", type="stop")
            if tie_start:
                ET.SubElement(note, "tie", type="start")

            ET.SubElement(note, "voice").text = str(voice_num)
            ET.SubElement(note, "type").text = note_type
            for _ in range(dots):
                ET.SubElement(note, "dot")

            acc_key = (staff_num, step, octave)
            current_alter = acc_state.get(acc_key, key_map.get(step, 0))
            if force_acc or (alter != current_alter and not tie_stop):
                acc_el = ET.SubElement(note, "accidental")
                if force_acc and alter == current_alter:
                    acc_el.set("cautionary", "yes")
                acc_el.text = ALTER_TO_ACC[alter]
                acc_state[acc_key] = alter
            elif not tie_stop:
                acc_state[acc_key] = alter

            if time_mod:
                tm = ET.SubElement(note, "time-modification")
                ET.SubElement(tm, "actual-notes").text = str(time_mod[0])
                ET.SubElement(tm, "normal-notes").text = str(time_mod[1])

            if e.get("stem"):
                ET.SubElement(note, "stem").text = e["stem"]

            if multi_staff:
                ET.SubElement(note, "staff").text = str(staff_num)

            nots_items = []
            if tie_stop:
                nots_items.append(("tied", {"type": "stop"}))
            if tie_start:
                nots_items.append(("tied", {"type": "start"}))
            if ci == 0:
                slur = e.get("slur")
                if slur:
                    slurs = slur if isinstance(slur, (list, tuple)) else [slur]
                    for s in slurs:
                        if s == "both":
                            nots_items.append(("slur", {"type": "stop", "number": "1"}))
                            nots_items.append(("slur", {"type": "start", "number": "1"}))
                        elif ":" in s:
                            st, sn = s.split(":", 1)
                            nots_items.append(("slur", {"type": st, "number": sn}))
                        else:
                            nots_items.append(("slur", {"type": s, "number": "1"}))
                if e.get("tuplet"):
                    nots_items.append(("tuplet", {"type": e["tuplet"]}))
                if e.get("fermata"):
                    nots_items.append(("fermata", {}))
            if e.get("arpeggiate"):
                nots_items.append(("arpeggiate", {}))

            arts = []
            if ci == 0:
                for key_art, tag_art in (
                    ("staccato", "staccato"),
                    ("accent", "accent"),
                    ("tenuto", "tenuto"),
                    ("breath", "breath-mark"),
                    ("caesura", "caesura"),
                ):
                    if e.get(key_art):
                        arts.append(tag_art)

            if nots_items or arts:
                nots = ET.SubElement(note, "notations")
                for tag, attrs_d in nots_items:
                    ET.SubElement(nots, tag, **attrs_d)
                if arts:
                    art_el = ET.SubElement(nots, "articulations")
                    for a in arts:
                        ET.SubElement(art_el, a)

            if ci == 0 and ("lyric" in e or "extend" in e):
                lyr = e.get("lyric")
                ext = e.get("extend")
                lkey = (staff_num, voice_num)
                if lyr is not None:
                    lines = lyr if isinstance(lyr, (list, tuple)) else [lyr]
                    active_nums = []
                    for idx_l, txt_l in enumerate(lines, 1):
                        if not txt_l:
                            continue
                        active_nums.append(idx_l)
                        ly_el = ET.SubElement(note, "lyric", number=str(idx_l))
                        raw_txt = str(txt_l)
                        skey = (staff_num, voice_num, idx_l)
                        cont = open_syllables.get(skey, False) if open_syllables is not None else False
                        starts_dash = len(raw_txt) > 1 and raw_txt.startswith("-")
                        ends_dash = len(raw_txt) > 1 and raw_txt.endswith("-")
                        clean_txt = raw_txt[1:] if starts_dash else raw_txt
                        clean_txt = clean_txt[:-1] if ends_dash else clean_txt
                        if cont or starts_dash:
                            syllabic = "middle" if ends_dash else "end"
                        elif ends_dash:
                            syllabic = "begin"
                        else:
                            syllabic = "single"
                        if open_syllables is not None:
                            open_syllables[skey] = ends_dash
                        ET.SubElement(ly_el, "syllabic").text = syllabic
                        ET.SubElement(ly_el, "text").text = clean_txt
                        if ext:
                            ET.SubElement(ly_el, "extend", type=ext if isinstance(ext, str) else "start")
                    if ext is True or ext == "start":
                        open_lyric_lines[lkey] = active_nums or [1]
                    elif ext == "stop":
                        open_lyric_lines.pop(lkey, None)
                elif ext:
                    target_nums = open_lyric_lines.get(lkey, [1])
                    for idx_l in target_nums:
                        ly_el = ET.SubElement(note, "lyric", number=str(idx_l))
                        ET.SubElement(ly_el, "extend", type=str(ext))
                    if ext == "stop":
                        open_lyric_lines.pop(lkey, None)

        if not is_grace:
            ticks += dur_ticks

        if "post_wedge" in e:
            _add_direction(measure_el, {"wedge": e["post_wedge"]},
                           staff_num=staff_num if multi_staff else None,
                           default_placement=default_place)
        if "post_octave_shift" in e:
            _add_direction(measure_el, {"octave_shift": e["post_octave_shift"]},
                           staff_num=staff_num if multi_staff else None,
                           default_placement="above")

    return ticks


def _add_barline(measure_el, location, style=None, repeat=None, ending=None):
    bl = ET.SubElement(measure_el, "barline", location=location)
    if style:
        ET.SubElement(bl, "bar-style").text = style
    if ending:
        e_attrs = {"number": str(ending["number"]), "type": ending["type"]}
        el = ET.SubElement(bl, "ending", **e_attrs)
        if ending.get("text"):
            el.text = str(ending["text"])
    if repeat:
        r_attrs = {"direction": repeat}
        ET.SubElement(bl, "repeat", **r_attrs)


def _check_layout(parts, measures):
    ids = set()
    for index, part in enumerate(parts, 1):
        with _at(f"part {index}"):
            _fields(part, "id name abbr group group_symbol midi_channel midi_program staves clef clefs")
            pid = str(part["id"])
            if not pid.strip() or pid in ids:
                raise ValueError(f"Empty or duplicate part id {pid!r}")
            ids.add(pid)
            staves = int(part.get("staves", 1))
            if staves < 1 or ("clefs" in part and len(part["clefs"]) != staves):
                raise ValueError(f"{pid}: check staves and initial clefs")

    keys = set("num parts break_before implicit partial key time barline_left repeat_left ending_start "
               "rehearsal tempo barline_right repeat_right ending_stop".split())
    for index, m in enumerate(measures, 1):
        with _at(f"measure {index}"):
            number = m["num"]
        with _at(f"m.{number}"):
            if "parts" in m:
                _fields(m, keys)
                _fields(m["parts"], ids)
            else:
                _fields(m, keys | ids)
            for flag in ("partial", "implicit"):
                if flag in m and not isinstance(m[flag], bool):
                    raise ValueError(f"{flag} must be true or false")
            for ending in ("ending_start", "ending_stop"):
                if m.get(ending):
                    _fields(m[ending], "number type text")
            for pid in sorted(ids):
                if m.get("parts", m).get(pid) is None:
                    raise ValueError(f"{pid} missing. Use explicit rests only if shown by the source")


def _voices(data, staves):
    if staves == 1:
        if isinstance(data, list):
            return [(1, 1, data)]
        keys = [k for k in data if re.fullmatch(r"v[1-9][0-9]*", k)]
        _fields(data, keys + ["clef"])
        items = [(int(k[1:]), 1, data[k]) for k in sorted(keys)]
    else:
        _fields(data, "rh rh2 lh lh2 voices rh_clef lh_clef clefs")
        if "clefs" in data:
            _fields(data["clefs"], {str(i) for i in range(1, staves + 1)})
        items = [(v, s, data[k]) for k, v, s in (
            ("rh", 1, 1), ("rh2", 2, 1), ("lh", 5, 2), ("lh2", 6, 2)
        ) if k in data]
        for item in data.get("voices", []):
            _fields(item, "voice staff events")
            items.append((int(item["voice"]), int(item["staff"]), item["events"]))
    if {s for v, s, events in items} != set(range(1, staves + 1)):
        raise ValueError(f"Expected all staves 1..{staves}, use explicit rests for silent staves")
    voices = [v for v, s, events in items]
    if min(voices) < 1 or len(set(voices)) != len(voices):
        raise ValueError("Voice numbers must be positive and distinct within a part")
    return items


def build_musicxml(spec):
    """Build UTF-8 MusicXML 4.0 text from a score spec dictionary."""
    _fields(spec, "divisions parts measures title composer lyricist arranger lyric_font "
            "lyric_font_size rehearsal_parts key time")
    divisions = int(spec.get("divisions", DEFAULT_DIVISIONS))
    if divisions <= 0:
        raise ValueError("divisions must be a positive integer")
    parts_spec = spec.get("parts") or []
    measures = spec.get("measures") or []
    if not parts_spec:
        raise ValueError("Score spec requires at least one part in 'parts'")
    if not measures:
        raise ValueError("Score spec requires at least one measure in 'measures'")

    _check_layout(parts_spec, measures)
    partial_lengths = {}
    root = ET.Element("score-partwise", version="4.0")
    title = str(spec.get("title") or "").strip()
    if title:
        work = ET.SubElement(root, "work")
        ET.SubElement(work, "work-title").text = title

    ident = ET.SubElement(root, "identification")
    if spec.get("composer"):
        c = ET.SubElement(ident, "creator", type="composer")
        c.text = str(spec["composer"])
    if spec.get("lyricist"):
        ly = ET.SubElement(ident, "creator", type="lyricist")
        ly.text = str(spec["lyricist"])
    if spec.get("arranger"):
        ar = ET.SubElement(ident, "creator", type="arranger")
        ar.text = str(spec["arranger"])
    enc = ET.SubElement(ident, "encoding")
    ET.SubElement(enc, "software").text = "pdf-to-mscz build_musicxml.py"

    defaults = ET.SubElement(root, "defaults")
    lf = ET.SubElement(defaults, "lyric-font")
    lf.set("font-family", str(spec.get("lyric_font", "PingFang SC")))
    lf.set("font-size", str(spec.get("lyric_font_size", 11)))

    # Emit part-list with optional bracket groups.
    part_list = ET.SubElement(root, "part-list")
    open_group = None
    group_num = 0
    for idx, ps in enumerate(parts_spec, 1):
        grp = ps.get("group")
        if grp != open_group:
            if open_group is not None:
                ET.SubElement(part_list, "part-group", type="stop", number=str(group_num))
                open_group = None
            if grp is not None:
                group_num += 1
                sg = ET.SubElement(part_list, "part-group", type="start", number=str(group_num))
                ET.SubElement(sg, "group-symbol").text = str(ps.get("group_symbol", "bracket"))
                ET.SubElement(sg, "group-barline").text = "yes"
                open_group = grp
        pid = str(ps["id"])
        pname = str(ps.get("name", pid))
        sp = ET.SubElement(part_list, "score-part", id=pid)
        ET.SubElement(sp, "part-name").text = pname
        if ps.get("abbr"):
            ET.SubElement(sp, "part-abbreviation").text = str(ps["abbr"])
        si = ET.SubElement(sp, "score-instrument", id=f"{pid}-I1")
        ET.SubElement(si, "instrument-name").text = pname
        mi = ET.SubElement(sp, "midi-instrument", id=f"{pid}-I1")
        ET.SubElement(mi, "midi-channel").text = str(ps.get("midi_channel", idx))
        default_prog = 1 if int(ps.get("staves", 1)) >= 2 else 53
        ET.SubElement(mi, "midi-program").text = str(ps.get("midi_program", default_prog))
    if open_group is not None:
        ET.SubElement(part_list, "part-group", type="stop", number=str(group_num))

    rehearsal_parts = set(spec.get("rehearsal_parts") or [parts_spec[0]["id"]])
    errors = []

    for p_idx, ps in enumerate(parts_spec):
        pid = str(ps["id"])
        staves = int(ps.get("staves", 1))
        multi_staff = staves > 1
        init_clefs = ps.get("clefs") or ([ps.get("clef", "G2")] * staves)
        part_el = ET.SubElement(root, "part", id=pid)
        cur_key = int(spec.get("key", 0))
        cur_time = tuple(spec.get("time", (4, 4)))
        open_lyric_lines = {}
        open_syllables = {}

        for mi, m in enumerate(measures):
            m_num = str(m["num"])
            m_el = ET.SubElement(part_el, "measure", number=m_num)
            if "break_before" in m:
                if m["break_before"] not in ("page", "system"):
                    raise ValueError(f"m.{m_num}: break_before requires page or system")
                ET.SubElement(m_el, "print", {"new-" + m["break_before"]: "yes"})
            partial = bool(m.get("partial") or m.get("implicit") or m_num == "0")
            if partial:
                m_el.set("implicit", "yes")

            pdata = m.get("parts", m)[pid]
            with _at(f"m.{m_num} {pid}"):
                voice_items = _voices(pdata, staves)
                has_key = "key" in m
                has_time = "time" in m
                if has_key:
                    cur_key = int(m["key"])
                if has_time:
                    cur_time = tuple(m["time"])
                if len(cur_time) != 2 or any(n <= 0 for n in cur_time):
                    raise ValueError("Expected time [beats, beat-type]")
                length = Fraction(4 * cur_time[0], cur_time[1]) * divisions
                if length <= 0 or length.denominator != 1:
                    raise ValueError("Meter requires a positive integral tick count. Check divisions")
                measure_ticks = length.numerator

            clef_changes = {}
            if multi_staff and isinstance(pdata, dict):
                if "rh_clef" in pdata:
                    clef_changes[1] = pdata["rh_clef"]
                if "lh_clef" in pdata:
                    clef_changes[2] = pdata["lh_clef"]
                for s_k, c_val in (pdata.get("clefs") or {}).items():
                    clef_changes[int(s_k)] = c_val
            elif not multi_staff and isinstance(pdata, dict) and "clef" in pdata:
                clef_changes[1] = pdata["clef"]

            if mi == 0 or has_key or has_time or clef_changes:
                attrs = ET.SubElement(m_el, "attributes")
                if mi == 0:
                    ET.SubElement(attrs, "divisions").text = str(divisions)
                if mi == 0 or has_key:
                    k_el = ET.SubElement(attrs, "key")
                    ET.SubElement(k_el, "fifths").text = str(cur_key)
                if mi == 0 or has_time:
                    t_el = ET.SubElement(attrs, "time")
                    ET.SubElement(t_el, "beats").text = str(cur_time[0])
                    ET.SubElement(t_el, "beat-type").text = str(cur_time[1])
                if mi == 0:
                    if multi_staff:
                        ET.SubElement(attrs, "staves").text = str(staves)
                        for s_num in range(1, staves + 1):
                            _add_clef(attrs, clef_changes.get(s_num, init_clefs[s_num - 1]), number=s_num)
                    else:
                        _add_clef(attrs, clef_changes.get(1, init_clefs[0]))
                else:
                    for s_num in sorted(clef_changes):
                        _add_clef(attrs, clef_changes[s_num], number=s_num if multi_staff else None)

            if any(k in m for k in ("barline_left", "repeat_left", "ending_start")):
                _add_barline(m_el, "left", style=m.get("barline_left"),
                             repeat=m.get("repeat_left"), ending=m.get("ending_start"))

            if "rehearsal" in m and pid in rehearsal_parts:
                _add_direction(m_el, {"rehearsal": m["rehearsal"]},
                               staff_num=1 if multi_staff else None)
            if "tempo" in m and p_idx == 0:
                _add_direction(m_el, {"tempo": m["tempo"]})

            acc_state = {}
            prev_ticks = 0
            for vi, (vnum, snum, evs) in enumerate(voice_items):
                if vi > 0 and prev_ticks > 0:
                    bk = ET.SubElement(m_el, "backup")
                    ET.SubElement(bk, "duration").text = str(prev_ticks)
                location = f"m.{m_num} {pid} s{snum}.v{vnum}"
                with _at(location):
                    if not isinstance(evs, list) or not evs:
                        raise ValueError("Expected a nonempty list of events")
                    tks = _emit_voice(
                        m_el, evs, vnum, snum, measure_ticks, divisions,
                        cur_key, acc_state, open_lyric_lines, pid, m_num,
                        multi_staff=multi_staff, open_syllables=open_syllables,
                    )
                expected = measure_ticks
                if partial and 0 < tks <= measure_ticks:
                    expected = partial_lengths.setdefault(mi, tks)
                if tks != expected:
                    errors.append(f"{location}: got {tks} ticks, expected {expected}")
                prev_ticks = tks

            if any(k in m for k in ("barline_right", "repeat_right", "ending_stop")):
                _add_barline(m_el, "right", style=m.get("barline_right"),
                             repeat=m.get("repeat_right"), ending=m.get("ending_stop"))

    if errors:
        raise ValueError("Measure duration mismatch:\n" + "\n".join(errors))

    rough = ET.tostring(root, encoding="utf-8")
    pretty = minidom.parseString(rough).toprettyxml(indent="  ", encoding="UTF-8").decode("utf-8")
    lines = pretty.splitlines()
    out_lines = [
        lines[0],
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">',
    ] + lines[1:]
    return "\n".join(out_lines) + "\n"


def convert(args):
    source = args.input.resolve(strict=True)
    target = args.output
    if target.resolve() == source:
        raise ValueError("Refusing to overwrite input JSON")
    if (target.exists() or target.is_symlink()) and not args.overwrite:
        raise FileExistsError(f"{target} exists. Use --overwrite to replace")
    spec = load_spec(source)
    xml_text = build_musicxml(spec)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        staged = Path(work) / target.name
        staged.write_text(xml_text, encoding="utf-8")
        if args.overwrite:
            staged.replace(target)
        else:
            with staged.open("rb") as src, target.open("xb") as dest:
                shutil.copyfileobj(src, dest)
    return {
        "ok": True,
        "output": str(target),
        "parts": len(spec.get("parts", [])),
        "measures": len(spec.get("measures", [])),
        "bytes": len(xml_text.encode("utf-8")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Compact JSON score specification")
    parser.add_argument("output", type=Path, help="Output .musicxml path")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = convert(args)
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"Built {result['output']} (parts={result['parts']} measures={result['measures']} bytes={result['bytes']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
