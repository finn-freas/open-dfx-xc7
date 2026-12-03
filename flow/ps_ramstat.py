"""LUT-RAM packing: SLICEM sites used by LUT-RAM, LUTs per used site, SLICEM fill of the LUT-RAM box.
usage: ramstat.py SYNTH.json LABEL=json:ROUTED.json|viv:DIR ...   (SLICEM columns from every Vivado cells.txt given)"""
import json, re, sys, collections, statistics
from pathlib import Path

SL = re.compile(r"SLICE_X(\d+)Y(\d+)")
syn = json.load(open(sys.argv[1]))
m = max(syn["modules"].values(), key=lambda v: len(v.get("cells", {})))
ramcells = {n for n, c in m["cells"].items() if c["type"].startswith("RAM")}
runs = []
slicem_x = set()
for spec in sys.argv[2:]:
    lab, src = spec.split("=", 1)
    kind, path = src.split(":", 1)
    sites = collections.Counter()
    if kind == "viv":
        for ln in open(Path(path) / "cells.txt"):
            f = ln.rstrip("\n").split("\t")
            if len(f) < 4:
                continue
            mm = SL.match(f[2])
            if not mm:
                continue
            if f[3].startswith("SLICEM"):
                slicem_x.add(int(mm.group(1)))
            if f[1].startswith("RAM"):
                sites[(int(mm.group(1)), int(mm.group(2)))] += 1
    else:
        mod = next(iter(json.load(open(path))["modules"].values()))
        for n, c in mod["cells"].items():
            if n.split("/")[0] in ramcells:
                mm = SL.match(c.get("attributes", {}).get("NEXTPNR_BEL", ""))
                if mm:
                    sites[(int(mm.group(1)), int(mm.group(2)))] += 1
    runs.append((lab, sites))
print("| run | LUT-RAM bels | SLICEM sites used | per site | SLICEM columns used | rows (2-98 %) | SLICEM fill of the LUT-RAM box |")
print("|---|---|---|---|---|---|---|")
for lab, sites in runs:
    xs = sorted(x for x, _ in sites)
    ys = sorted(y for _, y in sites)
    q = lambda v, p: v[int(round(p * (len(v) - 1)))]
    x0, x1, y0, y1 = q(xs, .02), q(xs, .98), q(ys, .02), q(ys, .98)
    cols = [x for x in slicem_x if x0 <= x <= x1]
    avail = len(cols) * (y1 - y0 + 1)
    inbox = sum(1 for (x, y) in sites if x0 <= x <= x1 and y0 <= y <= y1)
    print(f"| {lab} | {sum(sites.values())} | {len(sites)} | {sum(sites.values()) / len(sites):.2f} | "
          f"{len({x for x, _ in sites})} | {y0}-{y1} | {inbox / max(1, avail):.2f} ({inbox} of {avail}) |")
