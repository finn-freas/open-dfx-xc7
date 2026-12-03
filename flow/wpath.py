"""Cells of a run's worst Vivado paths (exact import, paths_noicap.txt) with their bel in that run and in others.
usage: python3 flow/wpath.py RUN [OTHER ...] [--top N]     (names without _exact, e.g. hft_tick_p4_c2_all2_s1)
Flags a cell on a secondary bel (A5LUT..D5LUT, A5FF..D5FF), the positions the repair works on."""
import re
import sys
from pathlib import Path

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado")
args = [a for a in sys.argv[1:] if not a.startswith("--")]
top = 1
if "--top" in sys.argv:
    top = int(sys.argv[sys.argv.index("--top") + 1])
    args = [a for a in args if a != str(top)]


def place(run):
    m = {}
    for ln in (W / "designs/exact" / f"{run}_exact" / "place.txt").read_text().splitlines():
        mm = re.match(r"^\{(.*)\} (\S+)$", ln)
        if mm:
            m[mm.group(1)] = mm.group(2)
    return m


runs = args
pl = {r: place(r) for r in runs}
lines = (W / "build/exact" / f"{runs[0]}_exact" / "paths_noicap.txt").read_text().splitlines()[:top]
for k, ln in enumerate(lines):
    f = ln.split("\t")
    print(f"path {k + 1}: slack {f[0]} net {f[1]} logic {f[2]}")
    seen = []
    for pin in f[3].split():
        c = pin.rsplit("/", 1)[0]
        if c in seen:
            continue
        seen.append(c)
        b = [pl[r].get(c, "-") for r in runs]
        sec = "  <-- secondary" if re.search(r"/[A-D]5(LUT|FF)$", b[0]) else ""
        print(f"  {c[-58:]:58s} " + " | ".join(b) + sec)
