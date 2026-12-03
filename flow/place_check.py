"""Exact / full imports whose placement Vivado did not take completely (vivado/build_rte.tcl, build_rrt.tcl,
full_import.tcl write place_log.txt): a cell that place_cell refused ("fail", "macro_fail", "macro_bel", "missing")
is placed by Vivado's own place_design, so such an import does not time our placement and must not be quoted.
Typical causes (docs/wip/full-import.md): xOUTMUX contention in the site router ("Routing contention at pips element
BOUTMUX"), a flip-flop on DX of a LUT-RAM slice ("DFFMUX is not routable").

verify_all.txt (complete import, flow/exact_lr.py) decides when present: moved + unlisted + missing cells.

usage: place_check.py [ROOT ...] [--all]   ROOT = a directory under the Windows build dir (default: exact rrt rrt2 fimp)
prints every import with refused cells (and with --all the clean ones too)"""
import argparse
import re
from collections import Counter
from pathlib import Path

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")
BAD = re.compile(r"^(fail|macro_fail|macro_bel|missing|refail) ")


def check(d):
    f = d / "place_log.txt"
    if not f.exists():
        return None
    bad, why = [], Counter()
    for ln in f.read_text(errors="replace").splitlines():
        if BAD.match(ln):
            bad.append(ln)
            m = re.search(r"(Routing contention at pips element \w+|Element \S+ is not routable|\bmissing\b)", ln)
            why[re.sub(r"SLICE_X\d+Y\d+\.", "", m.group(1)) if m else ln.split()[0]] += 1
    va = d / "verify_all.txt"
    if va.exists():
        m = re.search(r"SUMMARY checked (\d+) moved (\d+) unlisted (\d+) missing (\d+)", va.read_text())
        if m:
            why = Counter({k: int(v) for k, v in zip(("moved", "unlisted", "missing"), m.groups()[1:]) if int(v)})
            return sum(why.values()), why
    v = d / "verify_place.txt"
    if v.exists():
        m = re.search(r"SUMMARY moved (\d+)", v.read_text())
        if m and int(m.group(1)) == 0:
            return 0, Counter()
    return len(bad), why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="*", default=["exact", "rrt", "rrt2", "fimp"])
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    for r in a.roots:
        for d in sorted((W / r).glob("*/")):
            res = check(d)
            if res is None:
                continue
            n, why = res
            if n or a.all:
                print(f"{r}/{d.name}: {'INVALID' if n else 'ok'} {n} cells refused" + (f" ({dict(why)})" if n else ""))


if __name__ == "__main__":
    main()
