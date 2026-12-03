"""Vivado-routed delay of the arcs into LUT inputs by sink / driver bel class (lone 6LUT, shared 6LUT, shared 5LUT,
lone 5LUT; driver on 6LUT / 5LUT / xFF / x5FF), as the residual against lone-6LUT sinks driven from a 6LUT or xFF at
the same Manhattan distance. Inter-slice arcs only. Reads net_delays.txt of exact-import results.
usage: pair_arcs.py NAME... | V:DESIGN   (NAME = exact source name; its result must exist)"""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dpl_metrics
import pk_mix

grid = dpl_metrics.grid()
tot = defaultdict(lambda: [0.0, 0])
for name in sys.argv[1:]:
    if name.startswith("V:"):
        d = name[2:]
        run = f"{d}_p5_vref{'_dq' if d == 'rv_mul' else ''}_exact"
        P, _ = pk_mix.read_v(pk_mix.CONFIG["out"] / run / "cells.txt")
        src = next(pk_mix.CONFIG["src"].glob(f"{d}_p5_ua_dxy*_s1_exact"))
    else:
        run = name
        src = pk_mix.CONFIG["src"] / name
        P, _ = pk_mix.read_n(src)
        if not (src / "netlist.json").exists():
            d = name.split("_p5_")[0]
            src = next(pk_mix.CONFIG["src"].glob(f"{d}_p5_ua_dxy*_s1_exact"))
    f = pk_mix.CONFIG["out"] / run / "net_delays.txt"
    if not f.exists():
        print(name, "no net_delays")
        continue
    nl = dpl_metrics.Netlist(src / "netlist.json")
    occ = {(s, b) for s, b in P.values() if b}

    def cls(c):
        s, b = P[c]
        if not b or b[0] not in "ABCD":
            return None
        k = b[1:]
        if k == "6LUT":
            return "6sh" if (s, b[0] + "5LUT") in occ else "6"
        if k == "5LUT":
            return "5sh" if (s, b[0] + "6LUT") in occ else "5"
        if k in ("FF", "5FF"):
            return k
        return None

    drv_of = {}
    for b, sinks in nl.sinks.items():
        if b in nl.drv:
            for c, p in sinks:
                drv_of[(c, p)] = nl.drv[b][0]
    arcs = []
    for ln in f.read_text().splitlines():
        p = ln.split("\t")
        if len(p) != 2:
            continue
        c, _, pin = p[0].rpartition("/")
        if not (pin.startswith("I") and pin[1:].isdigit()) or c not in P:
            continue
        dr = drv_of.get((c, pin))
        if dr is None or dr not in P or P[dr][0] == P[c][0]:
            continue
        a, b = P[dr][0], P[c][0]
        if a not in grid or b not in grid:
            continue
        sc, dc = cls(c), cls(dr)
        if sc is None or dc is None or sc in ("FF", "5FF"):
            continue
        arcs.append((sc, dc, min(30, dpl_metrics.dist(grid[a], grid[b])), float(p[1])))
    base = defaultdict(list)
    for sc, dc, dd, dl in arcs:
        if sc == "6" and dc in ("6", "FF"):
            base[dd].append(dl)
    bm = {k: sum(v) / len(v) for k, v in base.items() if len(v) >= 5}
    res = defaultdict(lambda: [0.0, 0])
    for sc, dc, dd, dl in arcs:
        if dd not in bm:
            continue
        for key in (("sink", sc), ("drv", "5LUT" if dc.startswith("5") and dc != "5FF" else ("6LUT" if dc.startswith("6") else dc))):
            if key[0] == "sink" and dc not in ("6", "6sh", "FF"):
                continue
            if key[0] == "drv" and sc != "6":
                continue
            res[key][0] += dl - bm[dd]
            res[key][1] += 1
            tot[(name.startswith("V:"),) + key][0] += dl - bm[dd]
            tot[(name.startswith("V:"),) + key][1] += 1
    print(name, "arcs", len(arcs), "| " + ", ".join(f"{k[0]} {k[1]}: {v[0] / v[1]:+.0f} ps (n {v[1]})" for k, v in sorted(res.items())))
print("pooled:")
for k, v in sorted(tot.items()):
    print(f"  {'Vivado' if k[0] else 'ours  '} {k[1]} {k[2]}: {v[0] / v[1]:+.0f} ps (n {v[1]})")
