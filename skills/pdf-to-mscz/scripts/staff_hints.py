"""Optional visual landmarks for regular, horizontal five-line staves. No score edits."""
from bisect import bisect
import re

SHARPS = ("F", "C", "G", "D", "A", "E", "B")
FLATS = ("B", "E", "A", "D", "G", "C", "F")


def staff_lines(page):
    import numpy as np
    rows = np.flatnonzero((page < 175).mean(axis=1) > .30)
    lines = [g.mean() for g in np.split(rows,np.where(np.diff(rows)>1)[0]+1) if len(g)]
    i = 0
    while i+4 < len(lines):
        spacing = (lines[i+4]-lines[i])/4
        if spacing >= 8 and max(abs(np.diff(lines[i:i+5])-spacing)) <= spacing*.14:
            yield float(lines[i+4]), float(spacing)
            i += 5
        else:
            i += 1


def _is_time_sig_digit(page, bottom, gap, x, step, keep):
    """Reject oval loops of stacked time-signature digits (e.g. 8 in 6/8, 3/8, 9/8, 12/8)."""
    if not 0 <= step <= 8:
        return False
    x0 = max(0, round(x - .5 * gap))
    x1 = min(page.shape[1], round(x + .5 * gap))
    y_top = max(0, round(bottom - 4 * gap))
    y_mid = max(0, round(bottom - 2 * gap))
    y_bot = min(page.shape[0], round(bottom))
    if x1 <= x0 or y_mid <= y_top or y_bot <= y_mid:
        return False
    upper = (page[y_top:y_mid, x0:x1] < 150).mean()
    lower = (page[y_mid:y_bot, x0:x1] < 150).mean()
    if upper <= .40 or lower <= .40:
        return False
    same_col = [s for _, u, s, _ in keep if abs(u - x) < .8 * gap]
    if step <= 3:
        return not any(s >= 4 for s in same_col)
    return not any(s <= 3 for s in same_col)


def heads(page, bottom, gap):
    import numpy as np
    # A lattice step is half a staff space. Compare dark/white samples either
    # side of the line, ignoring the horizontal stroke through the note centre.
    xs = np.arange(-.8,.81,.10)
    ys = np.array([-.38,-.26,-.15,.15,.26,.38])
    x,y = np.meshgrid(xs,ys)
    outer = ((x+.33*y)/.63)**2+(y/.49)**2
    half = ((x+.95*y)/.46)**2+(y/.28)**2
    whole = (x/.76)**2+(y/.51)**2
    hole = ((x-.15*y)/.36)**2+(y/.37)**2
    types = {"half":(outer<=1)&(half>1), "whole":(whole<=1)&(hole>1),
             "filled":outer<=1}
    # Similarity thresholds, not probabilities. Favour omissions over false notes.
    thresholds = {"half":.82, "whole":.85, "filled":.895}
    dx = np.rint(xs*gap).astype(int)
    lo,hi=int(gap*1.1),page.shape[1]-int(gap*1.1)
    blocks=[]
    for step in range(-6,15):
        pos=bottom-step*gap/2
        dy=np.rint(pos+ys*gap).astype(int)
        if min(dy)<0 or max(dy)>=len(page):continue
        mask=page[dy,:]<150
        data=np.stack([mask[:,lo+d:hi+d] for d in dx],axis=1)
        for name,t in types.items():
            vals=(data==t[:,:,None]).mean(axis=(0,1))
            for k in np.flatnonzero((vals>thresholds[name])&(vals>=np.roll(vals,1))&(vals>np.roll(vals,-1))):
                blocks.append((round(float(vals[k]),3),int(k+lo),step,name))
    keep=[]
    for v,x,s,t in sorted(blocks,reverse=True):
        if not any(abs(x-u)<.77*gap and abs(s-r)<2 for _,u,r,_ in keep):
            keep.append((v,x,s,t))
    keep = [item for item in keep
            if item[3] != "whole" or not _is_time_sig_digit(page, bottom, gap, item[1], item[2], keep)]
    return sorted(keep,key=lambda item:item[1])


def staff_names(parts, incoming):
    result = {}
    for part in parts:
        count = int(part.get("staves",1))
        clefs = part.get("clefs") or [part.get("clef", "G2")]*count
        for num,clef in enumerate(clefs,1):
            staff = f"{part['id']}.{num}"
            result[staff] = incoming.get("clefs",{}).get(staff,clef)
    return result


def pitch(clef, step, fifths=0):
    # Diatonic staff position with optional active key signature spelling.
    base = {"G2":30, "G2-8":23, "G2+8":37, "F4":18, "F4-8":11, "C3":24, "C4":22}
    octave, name = divmod(base[clef]+step,7)
    letter = "CDEFGAB"[name]
    acc = ""
    if isinstance(fifths, int) and -7 <= fifths <= 7:
        if fifths > 0 and letter in SHARPS[:fifths]:
            acc = "#"
        elif fifths < 0 and letter in FLATS[:-fifths]:
            acc = "b"
    return f"{letter}{acc}{octave}"


def cluster_systems(page, staves):
    """Group detected five-line staves into systems using left connecting barlines."""
    if not staves:
        return []
    groups = [[staves[0]]]
    x_lim = max(1, int(page.shape[1] * .30))
    for prev, curr in zip(staves, staves[1:]):
        y0 = round(prev[0]) + 2
        y1 = round(curr[0] - 4 * curr[1]) - 2
        connected = False
        if y1 > y0:
            band = page[y0:y1, :x_lim] < 180
            if band.shape[1] >= 3:
                dil = band[:, :-2] | band[:, 1:-1] | band[:, 2:]
                connected = float(dil.mean(axis=0).max()) >= .65
            elif band.size:
                connected = float(band.mean(axis=0).max()) >= .65
        if connected:
            groups[-1].append(curr)
        else:
            groups.append([curr])
    return groups


def _staff_bar_cols(page, y, d):
    band = page[round(y - 4 * d):round(y), :] < 185
    if band.shape[1] >= 3:
        dil = band.copy()
        dil[:, 1:-1] = band[:, :-2] | band[:, 1:-1] | band[:, 2:]
        return dil.mean(axis=0) > .92
    return band.mean(axis=0) > .92


def _clean_barline(page, lines, lo_x, hi_x):
    """Reject vertical tangents inside dense stacked glyphs such as time signatures."""
    flanks = []
    width = page.shape[1]
    for y, d in lines:
        top, bot = round(y - 4 * d), round(y)
        pad = max(2, round(.15 * d))
        span = max(2, round(.25 * d))
        l0, l1 = max(0, lo_x - pad - span), max(0, lo_x - pad)
        r0, r1 = min(width, hi_x + pad), min(width, hi_x + pad + span)
        if l1 > l0:
            flanks.append(float((page[top:bot, l0:l1] < 180).mean()))
        if r1 > r0:
            flanks.append(float((page[top:bot, r0:r1] < 180).mean()))
    return not flanks or (sum(flanks) / len(flanks)) < .35


def landmarks(page, lines, names, numbers, fifths=0):
    import numpy as np
    if any(c not in ("G2","G2-8","G2+8","F4","F4-8","C3","C4") for c in names.values()):
        return None
    bands = [heads(page,y,d) for y,d in lines]
    xs = [x for band in bands for _,x,_,_ in band]
    if not xs:
        return None
    # Only attach measure numbers when shared barlines agree with the plan.
    bars = np.flatnonzero(np.logical_and.reduce([
        _staff_bar_cols(page, y, d) for y, d in lines]))
    cuts = []
    for g in np.split(bars,np.where(np.diff(bars)>lines[0][1])[0]+1):
        if len(g) and min(xs) < g.mean() < max(xs) and _clean_barline(page, lines, int(g[0]), int(g[-1])):
            cuts.append(float(g.mean()))
    if len(cuts) != len(numbers)-1:
        return None
    result = []
    for (name,clef),band,(_,gap) in zip(names.items(),bands,lines):
        groups = []
        for _,x,step,kind in band:
            dx = x - groups[-1][0] if groups else 0
            second_offset = (bool(groups) and dx <= 1.35 * gap
                             and any(abs(step - s) == 1 and k == kind for s, k in groups[-1][1]))
            if not groups or (dx > .40 * gap and not second_offset):
                groups.append((x,[]))
            groups[-1][1].append((step,kind))
        bars = [[] for _ in numbers]
        for x,tones in groups:
            pitches = "+".join(pitch(clef,step,fifths) for step,_ in sorted(tones))
            kinds = {k for _,k in tones}
            suffix = {"whole":":w?", "half":":h?", "filled":":•"}.get(tones[0][1],":?") if len(kinds)==1 else ":?"
            bars[bisect(cuts,x)].append(pitches+suffix)
        result.append((name,[" ".join(events) or "?" for events in bars]))
    return dict(result)


def suggest(path, systems, line, parts, incoming):
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    names = staff_names(parts,incoming)
    with Image.open(path) as img:
        page = np.asarray(img.convert("L"))
    staves = list(staff_lines(page))
    n = len(names)
    if not n or not staves:
        return None
    groups = cluster_systems(page, staves)
    if len(groups) == len(systems):
        row = groups[line - 1]
        if len(row) != n:
            return None
    elif len(staves) == n * len(systems):
        row = staves[(line - 1) * n:line * n]
    else:
        return None
    fifths = incoming.get("key", 0) if isinstance(incoming, dict) else 0
    return landmarks(page, row, names, systems[line - 1], fifths=fifths)


def differences(xml, start, suggestions):
    """Flag diatonic pitch discrepancies. Staff-relative shapes cannot check alterations."""
    from xml.etree import ElementTree as ET
    root = ET.fromstring(xml)
    result = []
    for part in root.findall("part"):
        for staff, sequence in (suggestions or {}).items():
            part_id, num = staff.rsplit(".",1)
            if part.get("id") != part_id:
                continue
            for measure, hints in zip(part.findall("measure")[start:],sequence):
                expected = [re.sub(r"[#b]", "", event.partition(":")[0]) for event in hints.split()]
                tones = []
                for note in measure.findall("note"):
                    if note.findtext("staff","1") != num or note.find("pitch") is None:
                        continue
                    if note.find("chord") is None or not tones:
                        tones.append([])
                    tones[-1].append(note.findtext("pitch/step")+note.findtext("pitch/octave"))
                if hints.strip() == "?" and not tones:
                    continue
                if [sorted(t.split("+")) for t in expected] != [sorted(t) for t in tones]:
                    result.append(dict(staff=staff, num=measure.get("number"),
                                       image=hints, xml=" ".join("+".join(t) for t in tones)))
    return result
