#!/usr/bin/env python3
"""Check a UTF-8 partwise MusicXML score without a schema or network access."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

STEP_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# Generous sounding MIDI bounds per clef to flag obvious octave-transcription errors.
CLEF_MIDI_BOUNDS = {
    ("G", "2", -1): (33, 74),   # Tenor G2-8: A1 .. D5 (flags octave-too-high C5-G5 bugs)
    ("F", "4",  0): (21, 72),   # Bass F4: A0 .. C5
    ("G", "2",  0): (43, 108),  # Treble G2: G2 .. C8
}


def positive(text):
    value = (text or "").strip()
    if re.fullmatch(r"\+?[0-9]+", value):
        try:
            return int(value) or None
        except ValueError:
            pass
    return None


def decimal(text):
    value = (text or "").strip()
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
        try:
            return Fraction(value)
        except ValueError:
            pass
    return None


def signed_int(text, default=0):
    value = (text or "").strip()
    if not value:
        return default
    if re.fullmatch(r"[+-]?[0-9]+", value):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def meter(time):
    """Sum additive and composite meters, in quarter notes."""
    beats, units = time.findall("beats"), time.findall("beat-type")
    if not beats or len(beats) != len(units):
        return None
    length = Fraction()
    for count, unit in zip(beats, units):
        groups = [positive(n) for n in (count.text or "").split("+")]
        denominator = positive(unit.text)
        if not denominator or not all(groups):
            return None
        length += Fraction(4 * sum(groups), denominator)
    return length


def pitch_midi(step, octave, alter):
    if step not in STEP_SEMITONE or not re.fullmatch("[0-9]", octave) or alter is None:
        return None
    return (int(octave) + 1) * 12 + STEP_SEMITONE[step] + float(alter)


class Validator:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.parts = self.measures = 0
        self.part = self.bar = self.voice = None
        self.part_summaries = []

    def issue(self, code, message, *, warning=False):
        target = self.warnings if warning else self.errors
        target.append(dict(part=self.part, measure=self.bar, voice=self.voice,
                           code=code, message=message))

    def ids(self, elements, tag):
        counts = Counter(e.get("id", "").strip() for e in elements)
        for self.part, count in counts.items():
            if not self.part:
                self.issue("missing_id", f"<{tag}> requires an id")
            elif count > 1:
                self.issue("duplicate_id", f"Duplicate <{tag}> id")
        return set(counts)

    def validate(self, text):
        if "<!ENTITY" in text.upper() or "\x00" in text:
            self.issue("unsafe_xml", "Entity declarations and NUL bytes are forbidden")
            return
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            self.issue("invalid_xml", str(exc))
            return
        # Accept scores with a default namespace as well as unqualified scores.
        if root.tag.startswith("{"):
            prefix = root.tag.split("}")[0] + "}"
            for elem in root.iter():
                elem.tag = elem.tag.removeprefix(prefix)
        if root.tag != "score-partwise":
            self.issue("root", f"Expected <score-partwise>, found <{root.tag}>")
            return
        parts = root.findall("part")
        self.parts = len(parts)
        if not parts:
            self.issue("no_parts", "Score has no parts")
        if len(root.findall("part-list")) != 1:
            self.issue("part_list", "Expected exactly one <part-list>")
        declared = self.ids(root.findall("part-list/score-part"), "score-part")
        actual = self.ids(parts, "part")
        for self.part in sorted(declared - actual):
            self.issue("missing_part", "Declared part has no matching <part>")
        for self.part in sorted(actual - declared):
            self.issue("extra_part", "Part has no matching <score-part>")
        for part in parts:
            self.check_part(part)
        self.check_cross_part()

    def check_part(self, part):
        self.part = part.get("id", "").strip()
        self.bar = self.voice = None
        self.divisions = self.expected = None
        self.reported_divisions = False
        self.seen_time = False
        self.staves = 1
        self.ties = {}
        self.slurs = {}
        self.slur_notes = {}
        self.wedges = {}
        self.octave_shifts = {}
        self.lyric_extends = {}
        self.clefs = {}
        self.clef_range_warns = Counter()
        self.key_fifths = None
        self.has_transpose = False
        timeline = []

        bars = part.findall("measure")
        self.measures += len(bars)
        if not bars:
            self.issue("empty_part", "Part contains no measures")
        for i, bar in enumerate(bars, 1):
            self.bar = bar.get("number", str(i))
            actual = self.measure(bar, final=i == len(bars))
            timeline.append((self.bar, self.key_fifths, self.expected, actual))

        self.voice = None
        for (staff, self.voice, pitch), self.bar in self.ties.items():
            self.issue("unclosed_tie", f"Unclosed tie on staff {staff}, {pitch}")
        self.voice = None
        for (staff, num), self.bar in self.slurs.items():
            self.issue("unclosed_slur", f"Unclosed slur {num} on staff {staff}", warning=True)
        for (staff, num), self.bar in self.wedges.items():
            self.issue("unclosed_wedge", f"Unclosed wedge {num} on staff {staff}", warning=True)
        for (staff, num), self.bar in self.octave_shifts.items():
            self.issue("unclosed_octave_shift", f"Unclosed octave-shift {num} on staff {staff}",
                       warning=True)
        for (staff, self.voice, num), self.bar in self.lyric_extends.items():
            self.issue("unclosed_lyric_extend",
                       f"Unclosed lyric extend (line {num}) on staff {staff}", warning=True)

        self.part_summaries.append({
            "part": self.part,
            "count": len(bars),
            "transposing": self.has_transpose,
            "timeline": timeline,
        })

    def check_cross_part(self):
        if len(self.part_summaries) < 2:
            return
        self.voice = None
        ref = self.part_summaries[0]
        for other in self.part_summaries[1:]:
            self.part = other["part"]
            if other["count"] != ref["count"]:
                self.bar = None
                self.issue(
                    "measure_count_mismatch",
                    f"Part has {other['count']} measures, expected {ref['count']} (matching {ref['part']})",
                )
            limit = min(len(ref["timeline"]), len(other["timeline"]))
            for idx in range(limit):
                r_bar, r_key, r_meter, r_end = ref["timeline"][idx]
                o_bar, o_key, o_meter, o_end = other["timeline"][idx]
                self.bar = o_bar
                if r_meter is not None and o_meter is not None and r_meter != o_meter:
                    self.issue(
                        "meter_mismatch",
                        f"Measure length {o_meter} quarters differs from {ref['part']} ({r_meter})",
                        warning=True,
                    )
                elif r_end is not None and o_end is not None and r_end != o_end:
                    self.issue(
                        "measure_end_mismatch",
                        f"Actual end {o_end} quarters differs from {ref['part']} m.{r_bar} ({r_end})",
                    )
                if (not ref["transposing"] and not other["transposing"]
                        and r_key is not None and o_key is not None and r_key != o_key):
                    self.issue(
                        "key_mismatch",
                        f"Key fifths={o_key} differs from {ref['part']} (fifths={r_key})",
                        warning=True,
                    )

    def attributes(self, attrs):
        if attrs.find("divisions") is not None:
            self.divisions = positive(attrs.findtext("divisions"))
            self.reported_divisions = not self.divisions
            if not self.divisions:
                self.issue("divisions", "Expected positive integer divisions")
        if attrs.find("staves") is not None:
            self.staves = positive(attrs.findtext("staves"))
            if not self.staves:
                self.issue("staves", "Expected positive integer staves")
        if attrs.find("transpose") is not None:
            self.has_transpose = True
        key = attrs.find("key")
        if key is not None and key.find("fifths") is not None:
            fifths = signed_int(key.findtext("fifths"), default=None)
            if fifths is not None:
                self.key_fifths = fifths
        for clef in attrs.findall("clef"):
            s_num = positive(clef.get("number", "1")) or 1
            sign = (clef.findtext("sign") or "").strip()
            line = (clef.findtext("line") or "").strip()
            oct_ch = signed_int(clef.findtext("clef-octave-change"), default=0)
            if sign and oct_ch is not None:
                self.clefs[s_num] = (sign, line, oct_ch)
        time = attrs.find("time")
        if time is not None:
            self.seen_time = True
            self.expected = None
            if time.find("senza-misura") is None:
                self.expected = meter(time)
                if not self.expected:
                    self.issue("time", "Invalid beats or beat-type")

    def check_direction(self, direction):
        staff = positive(direction.findtext("staff", "1")) or 1
        for dt in direction.findall("direction-type"):
            wedge = dt.find("wedge")
            if wedge is not None:
                wtype = (wedge.get("type") or "").strip()
                num = (wedge.get("number") or "1").strip()
                key = (staff, num)
                if wtype in ("crescendo", "diminuendo"):
                    self.wedges[key] = self.bar
                elif wtype == "stop":
                    if self.wedges.pop(key, None) is None:
                        self.issue("unmatched_wedge",
                                   f"Wedge stop {num} without start on staff {staff}", warning=True)
            oshift = dt.find("octave-shift")
            if oshift is not None:
                otype = (oshift.get("type") or "").strip()
                num = (oshift.get("number") or "1").strip()
                key = (staff, num)
                if otype in ("up", "down"):
                    self.octave_shifts[key] = self.bar
                elif otype == "stop":
                    if self.octave_shifts.pop(key, None) is None:
                        self.issue("unmatched_octave_shift",
                                   f"Octave-shift stop {num} without start on staff {staff}",
                                   warning=True)

    def pitch(self, note):
        if sum(len(note.findall(t)) for t in ("pitch", "unpitched", "rest")) != 1:
            self.issue("note_content", "Expected exactly one pitch, unpitched or rest")
            return None
        if note.find("rest") is not None:
            return None
        unpitched = note.find("unpitched")
        if unpitched is not None:
            instrument = note.find("instrument")
            return ("unpitched", unpitched.findtext("display-step"),
                    unpitched.findtext("display-octave"),
                    instrument.get("id") if instrument is not None else None)
        step = note.findtext("pitch/step", "").strip()
        octave = note.findtext("pitch/octave", "").strip()
        alter = decimal(note.findtext("pitch/alter", "0"))
        if not re.fullmatch("[A-G]", step):
            self.issue("step", "Pitch step must be A through G")
        if not re.fullmatch("[0-9]", octave):
            self.issue("octave", "Expected octave 0 through 9")
        if alter is None:
            self.issue("alter", "Alter must be numeric")
        return step, octave, alter

    def check_note(self, note, staff):
        pitch = self.pitch(note)
        # Clef-vs-pitch octave sanity check (skip when octave-shift is active).
        if (pitch is not None and len(pitch) == 3 and staff in self.clefs
                and not any(s == staff for s, _ in self.octave_shifts)):
            bounds = CLEF_MIDI_BOUNDS.get(self.clefs[staff])
            if bounds:
                midi = pitch_midi(*pitch)
                if midi is not None and not bounds[0] <= midi <= bounds[1]:
                    if self.clef_range_warns[staff] < 3:
                        self.clef_range_warns[staff] += 1
                        sign, line, oct_ch = self.clefs[staff]
                        self.issue(
                            "clef_range",
                            f"Pitch {pitch[0]}{pitch[1]} (MIDI {midi:g}) outside typical range "
                            f"for clef {sign}{line} (octave-change={oct_ch}); check sounding octave",
                            warning=True,
                        )

        playback = {e.get("type") for e in note.findall("tie")}
        visual = {e.get("type") for e in note.findall("notations/tied")}
        for kind in ("stop", "start"):
            if (kind in playback) != (kind in visual):
                self.issue("tie_notation", f"Playback and printed {kind} disagree",
                           warning=True)
            if kind not in playback:
                continue
            key = staff, self.voice, pitch
            if pitch is None:
                self.issue("tie_pitch", "Tie requires a pitched or unpitched note")
            elif kind == "stop":
                if self.ties.pop(key, None) is None:
                    self.issue("unmatched_tie", f"No tie start on staff {staff}, {pitch}")
            elif key in self.ties:
                self.issue("duplicate_tie", f"Tie already open on staff {staff}, {pitch}")
            else:
                self.ties[key] = self.bar

        is_chord = note.find("chord") is not None
        is_grace = note.find("grace") is not None
        if not is_chord and not is_grace:
            for skey, info in list(self.slur_notes.items()):
                if skey[0] == staff and info[0] == self.voice:
                    self.slur_notes[skey] = (info[0], info[1], info[2], info[3] + 1)

        for slur in note.findall("notations/slur"):
            stype = (slur.get("type") or "").strip()
            snum = (slur.get("number") or "1").strip()
            skey = (staff, snum)
            if stype == "start":
                if skey in self.slurs:
                    self.issue("duplicate_slur", f"Slur {snum} already open on staff {staff}",
                               warning=True)
                self.slurs[skey] = self.bar
                if pitch is not None and len(pitch) == 3 and not is_chord and not is_grace:
                    self.slur_notes[skey] = (self.voice, self.bar, pitch, 0)
            elif stype == "stop":
                if self.slurs.pop(skey, None) is None:
                    self.issue("unmatched_slur", f"Slur {snum} stop without start on staff {staff}",
                               warning=True)
                start_info = self.slur_notes.pop(skey, None)
                if (start_info and pitch is not None and len(pitch) == 3
                        and not is_chord and not is_grace and "stop" not in playback
                        and start_info[0] == self.voice and start_info[3] == 1
                        and start_info[2] == pitch):
                    self.issue(
                        "same_pitch_slur",
                        f"Slur {snum} spans two consecutive identical pitches "
                        f"({pitch[0]}{pitch[1]}) from m.{start_info[1]} to m.{self.bar}; "
                        f"verify if this should be a tie (~)",
                        warning=True,
                    )

        for lyric in note.findall("lyric"):
            lnum = (lyric.get("number") or "1").strip()
            texts = lyric.findall("text")
            if not len(lyric) or any(not (t.text or "").strip() for t in texts):
                self.issue("empty_lyric", "Empty lyric text", warning=True)
            if any(re.search(r"[\x00-\x1f\x7f-\x9f]", t.text or "") for t in texts):
                self.issue("lyric_control", "Control character in lyric", warning=True)
            ext = lyric.find("extend")
            etype = (ext.get("type") or "").strip() if ext is not None else ""
            lkey = (staff, self.voice, lnum)
            if texts and lkey in self.lyric_extends and etype != "stop":
                open_bar = self.lyric_extends.pop(lkey)
                self.issue(
                    "unclosed_lyric_extend",
                    f"Lyric extend opened at m.{open_bar} (line {lnum}) not closed before new text",
                    warning=True,
                )
            if etype == "start":
                self.lyric_extends[lkey] = self.bar
            elif etype == "stop":
                self.lyric_extends.pop(lkey, None)

    def measure(self, bar, final):
        # Normalize events immediately, so a divisions change cannot rescale
        # earlier notes. MusicXML duration already includes any tuplet factor.
        cursor = Fraction()
        totals, ends = {}, {}
        previous = None
        timed = False
        for event in bar:
            self.voice = None
            tag = event.tag
            if tag == "attributes":
                self.attributes(event)
            elif tag == "direction":
                self.check_direction(event)
            if tag not in ("note", "backup", "forward"):
                continue
            if tag != "backup":
                self.voice = event.findtext("voice", "1").strip() or "1"
                staff = positive(event.findtext("staff", "1"))
                if not staff or (self.staves and staff > self.staves):
                    self.issue("staff", "Staff number outside declared staves")
            if tag == "note":
                self.check_note(event, staff)
                if event.find("grace") is not None:
                    continue
            timed = True
            duration = decimal(event.findtext("duration"))
            if not self.divisions and not self.reported_divisions:
                self.issue("missing_divisions", f"Set divisions before <{tag}>")
                self.reported_divisions = True
            if not duration or duration <= 0:
                self.issue("duration", f"<{tag}> needs a positive duration")
                continue
            if not self.divisions:
                continue
            duration /= self.divisions
            if tag == "note" and event.find("chord") is not None:
                if previous is None or previous[0] != self.voice:
                    self.issue("orphan_chord", "No preceding timed note in this voice")
                elif duration > previous[1]:
                    self.issue("chord_duration", "Chord tone outlasts its leading note")
                continue
            previous = (self.voice, duration) if tag == "note" else None
            if tag == "backup":
                cursor -= duration
                if cursor < 0:
                    self.issue("negative_cursor", "Backup goes before measure start")
                    cursor = Fraction()
                continue
            if cursor < ends.get(self.voice, 0):
                self.issue("overlap", "Overlapping events in one voice")
            cursor += duration
            totals[self.voice] = totals.get(self.voice, 0) + duration
            ends[self.voice] = max(ends.get(self.voice, 0), cursor)

        self.voice = None
        if not timed:
            self.issue("empty_measure", "Measure has no timed events")
        if self.expected is None:
            if not self.seen_time:
                self.issue("missing_time", "No meter specified, bar length unchecked",
                           warning=True)
            return
        partial = final or self.bar == "0" or bar.get("implicit") == "yes"
        for self.voice, total in totals.items():
            end = ends[self.voice]
            message = (f"Expected {self.expected} quarter notes, "
                       f"voice totals {total}, ends at {end}")
            if max(total, end) > self.expected:
                self.issue("overfilled", message)
            elif total < self.expected:
                self.issue("underfilled", message, warning=partial)
        return max(ends.values(), default=None)

    def report(self, path, as_json):
        counts = dict(parts=self.parts, measures=self.measures,
                      errors=len(self.errors), warnings=len(self.warnings))
        if as_json:
            print(json.dumps(dict(file=str(path), ok=not self.errors, summary=counts,
                                  errors=self.errors, warnings=self.warnings),
                             ensure_ascii=False))
        else:
            print(path, " ".join(f"{k}={v}" for k, v in counts.items()))
            for level, issues in (("ERROR", self.errors), ("WARNING", self.warnings)):
                for item in issues:
                    print(level, "part={part} measure={measure} voice={voice} "
                          "{code} {message}".format(**item))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    check = Validator()
    try:
        check.validate(args.score.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        check.issue("encoding", f"Expected UTF-8: {exc}")
    except OSError as exc:
        check.issue("file", str(exc))
        check.report(args.score, args.json)
        return 2
    check.report(args.score, args.json)
    return int(bool(check.errors))


if __name__ == "__main__":
    raise SystemExit(main())
