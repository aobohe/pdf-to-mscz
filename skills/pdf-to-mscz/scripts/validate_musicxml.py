#!/usr/bin/env python3
"""Check a UTF-8 partwise MusicXML score without a schema or network access."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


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


class Validator:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.parts = self.measures = 0
        self.part = self.bar = self.voice = None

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

    def check_part(self, part):
        self.part = part.get("id", "").strip()
        self.bar = self.voice = None
        self.divisions = self.expected = None
        self.reported_divisions = False
        self.seen_time = False
        self.staves = 1
        self.ties = {}
        bars = part.findall("measure")
        self.measures += len(bars)
        if not bars:
            self.issue("empty_part", "Part contains no measures")
        for i, bar in enumerate(bars, 1):
            self.bar = bar.get("number", str(i))
            self.measure(bar, final=i == len(bars))
        for (staff, self.voice, pitch), self.bar in self.ties.items():
            self.issue("unclosed_tie", f"Unclosed tie on staff {staff}, {pitch}")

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
        time = attrs.find("time")
        if time is not None:
            self.seen_time = True
            self.expected = None
            if time.find("senza-misura") is None:
                self.expected = meter(time)
                if not self.expected:
                    self.issue("time", "Invalid beats or beat-type")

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
        for lyric in note.findall("lyric"):
            texts = lyric.findall("text")
            if not len(lyric) or any(not (t.text or "").strip() for t in texts):
                self.issue("empty_lyric", "Empty lyric text", warning=True)
            if any(re.search(r"[\x00-\x1f\x7f-\x9f]", t.text or "") for t in texts):
                self.issue("lyric_control", "Control character in lyric", warning=True)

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
