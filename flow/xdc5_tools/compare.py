#!/usr/bin/env python3
"""Compare two run tags of build/xdc5/run: FASM (comment lines aside), final timing lines, warnings.
usage: compare.py [A B] (default base new); prints one line per design and the differing lines of those that differ."""
import re
import sys
from pathlib import Path

ROOT = Path.home() / "open-dfx-xc7"
A, B = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else ("base", "new")
VERBOSE = "-v" in sys.argv
TIMING = re.compile(r"(Max frequency for|Max delay for|Min delay \()")


def fasm(p):
    return [ln for ln in p.read_text().splitlines() if ln.strip() and not ln.startswith("#")] if p.exists() else None


def strip(ln):
    return re.sub(r"^(Info|Warning|ERROR): ", "", ln.strip())


def timing(log):
    """the timing lines of the last analysis in the log"""
    lines = log.read_text(errors="replace").splitlines()
    idx = [i for i, ln in enumerate(lines) if TIMING.search(ln)]
    if not idx:
        return []
    keep = [idx[-1]]
    for i in reversed(idx[:-1]):
        if keep[-1] - i > 40:
            break
        keep.append(i)
    return [strip(lines[i]) for i in sorted(keep)]


def warnings(log):
    return sorted({strip(ln) for ln in log.read_text(errors="replace").splitlines()
                   if ln.startswith("Warning") and not TIMING.search(ln)})


same = fasm_diff = other = 0
rows = []
for d in sorted(p.name for p in (ROOT / "designs/xdc").iterdir()):
    pa, pb = ROOT / f"build/xdc5/run/{A}/{d}", ROOT / f"build/xdc5/run/{B}/{d}"
    if not (pa / "done").exists() or not (pb / "done").exists():
        rows.append((d, "MISSING", []))
        continue
    rca, rcb = (pa / "done").read_text().strip(), (pb / "done").read_text().strip()
    fa, fb = fasm(pa / f"{d}.fasm"), fasm(pb / f"{d}.fasm")
    ta, tb = timing(pa / "nextpnr.log"), timing(pb / "nextpnr.log")
    wa, wb = warnings(pa / "nextpnr.log"), warnings(pb / "nextpnr.log")
    notes = []
    if rca != rcb:
        notes.append(f"rc {rca} -> {rcb}")
    f_same = fa == fb
    if not f_same:
        notes.append("FASM differs" if fa is not None and fb is not None else "FASM missing")
    if ta != tb:
        notes.append("timing lines differ")
    if wa != wb:
        notes.append("warnings differ")
    detail = []
    if ta != tb:
        detail += [f"    - {x}" for x in ta if x not in tb] + [f"    + {x}" for x in tb if x not in ta]
    if wa != wb:
        detail += [f"    - W {x}" for x in wa if x not in wb] + [f"    + W {x}" for x in wb if x not in wa]
    if not notes:
        same += 1
    elif f_same:
        other += 1
    else:
        fasm_diff += 1
    rows.append((d, "identical" if not notes else "; ".join(notes), detail))
for d, st, detail in rows:
    if st != "identical" or VERBOSE:
        print(f"{d}: {st}")
        for ln in detail:
            print(ln[:330])
print(f"\n{len(rows)} designs: {same} identical (FASM, final timing lines, warnings), {other} FASM identical with "
      f"report changes, {fasm_diff} FASM differs, {sum(1 for r in rows if r[1] == 'MISSING')} missing")
