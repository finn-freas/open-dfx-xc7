"""High-fanout flip-flops that feed carry chains: where they sit relative to the chains, their other loads and their
own drivers, per placement stage, against the placement Vivado made of the same netlist.

  cmac_hifo.py arcs DESIGN TAG...            TAG = seed number of our placement (cb_all2) or V
      flip-flop -> carry-LUT arcs by fanout class: slice distance and routed net delay (Vivado runs)
  cmac_hifo.py stages DESIGN SEED [--gp build/pk/gp/<design>_s<seed>.txt] [--variant ua_dxy] [--min-fo 13] [--list N]
      per stage (S solver position before legalisation, L legalised, F final after sa-refine, V Vivado), in
      tilegrid units (dx + dy, and dx / dy apart): driver -> carry-LUT sinks, driver -> all sinks, driver -> centroid
      of its sinks, spread of the sinks, driver -> the cell driving its D input and -> that cell's own input drivers ("D cone").
The gp file is the `-o gp-dump` output of the experiment binaries (name, type, solver x, y, legal x, y, z, bel).
"""
import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cmac_stat as cs
import dpl_metrics
import pk_mix

ROOT = Path(__file__).resolve().parent.parent


def q(v, f):
    v = sorted(v)
    return v[min(len(v) - 1, int(f * len(v)))]


def names(design, seed, variant="ua_dxy"):
    dq = "_dq" if design == "rv_mul" else ""
    return f"{design}_p5_{variant}{dq}_s{seed}_exact", f"{design}_p5_vref{dq}_exact"


def net_delays(run):
    f = pk_mix.CONFIG["out"] / run / "net_delays.txt"
    if not f.exists():
        return {}
    return {a: int(b) for a, b in (ln.split("\t") for ln in f.read_text().splitlines() if ln.count("\t") == 1)}


def arcs(a):
    for tag in a.tags:
        seed = "1" if tag == "V" else tag
        nname, vname = names(a.design, seed, a.variant)
        base = pk_mix.CONFIG["src"] / nname
        nl = dpl_metrics.Netlist(base / "netlist.json")
        if tag == "V":
            run = vname
            P, _ = pk_mix.read_v(pk_mix.CONFIG["out"] / run / "cells.txt")
        else:
            P, _ = pk_mix.read_n(base)
            free = f"{a.design}_p5_pknfree_s{seed}_exact"
            use_free = a.variant == "ua_dxy" and (pk_mix.CONFIG["out"] / free / "net_delays.txt").exists()
            run = free if use_free else nname
        nd = net_delays(run)
        _, _, feeder, _ = cs.structure(nl)
        for lo, hi in ((1, 4), (5, 12), (13, 9999)):
            ds, dl, seen = [], [], set()
            for _, fc, t in feeder:
                if not (lo <= t["fo"] <= hi) or t["kind"] != "FF" or (fc, t["lut"]) in seen:
                    continue
                seen.add((fc, t["lut"]))
                _, d = cs.klass(cs.xy(P, fc), cs.xy(P, t["lut"]))
                if d is None:
                    continue
                ds.append(d)
                for ip, ib in nl.cells[t["lut"]]["connections"].items():
                    if ip.startswith("I") and not isinstance(ib[0], str) and nl.drv.get(ib[0], (None,))[0] == fc:
                        x = nd.get(f"{t['lut']}/{ip}")
                        if x is not None:
                            dl.append(x)
            if not ds:
                continue
            s = f"{a.design} {tag:2s} FF fanout {lo}-{hi} -> carry LUT: arcs {len(ds)}, slice distance mean " \
                f"{statistics.mean(ds):5.1f} med {q(ds, .5)} p90 {q(ds, .9)} max {max(ds)}"
            if dl:
                s += f" | routed mean {statistics.mean(dl):5.0f} p90 {q(dl, .9)} max {max(dl)} ps ({run})"
            print(s)


def stages(a):
    nname, vname = names(a.design, a.seed, a.variant)
    base = pk_mix.CONFIG["src"] / nname
    nl = dpl_metrics.Netlist(base / "netlist.json")
    grid = dpl_metrics.grid()
    N, _ = pk_mix.read_n(base)
    V, _ = pk_mix.read_v(pk_mix.CONFIG["out"] / vname / "cells.txt")
    nm = json.loads((base / "names.json").read_text())
    pos = {"S": {}, "L": {}, "F": {}, "V": {}}
    gp = Path(a.gp or ROOT / "build" / "pk" / "gp" / f"{a.design}_s{a.seed}.txt")
    for ln in gp.read_text().splitlines():
        p = ln.split("\t")
        if len(p) >= 6:
            n = nm.get(p[0], p[0])
            pos["S"].setdefault(n, (float(p[2]) - 0.5, float(p[3]) - 0.5))
            pos["L"].setdefault(n, (float(p[4]), float(p[5])))
    for tag, P in (("F", N), ("V", V)):
        for c, (s, _) in P.items():
            if s in grid:
                pos[tag][c.split("/")[0] if c not in nl.cells else c] = tuple(map(float, grid[s]))
    _, _, feeder, _ = cs.structure(nl)
    carry_sinks = defaultdict(set)
    for _, fc, t in feeder:
        if t["kind"] == "FF" and t["fo"] >= a.min_fo:
            carry_sinks[fc].add(t["lut"])
    print(f"{a.design} seed {a.seed}: {len(carry_sinks)} flip-flops with fanout >= {a.min_fo} feeding carry LUTs; "
          f"tilegrid units; gp {gp}")
    moved = sum(1 for c in pos["L"] if c in pos["F"] and pos["L"][c] != pos["F"][c])
    print(f"  check: {len(pos['S'])} cells in the dump, {moved} moved between L and F")
    rows = defaultdict(lambda: defaultdict(list))
    per = []
    for ff, cl in carry_sinks.items():
        qb = nl.port_bit(ff, "Q")
        sinks = sorted({s for s, _ in nl.sinks.get(qb, [])})
        db = nl.port_bit(ff, "D")
        ddrv = nl.drv[db][0] if db in nl.drv else None
        rec = {"ff": ff, "fo": len(nl.sinks.get(qb, [])), "ncarry": len(cl),
               "ddrv": nl.cells[ddrv]["type"] if ddrv else "-",
               "dfo": len(nl.sinks.get(db, [])) if db is not None else 0}
        for tag, P in pos.items():
            if ff not in P:
                continue
            x, y = P[ff]
            cpts = [P[s] for s in cl if s in P]
            apts = [P[s] for s in sinks if s in P]
            if not cpts or not apts:
                continue
            r = rows[tag]
            for name, pts in (("carry", cpts), ("all", apts)):
                r[f"{name} dx"].append(statistics.mean(abs(px - x) for px, _ in pts))
                r[f"{name} dy"].append(statistics.mean(abs(py - y) for _, py in pts))
            cx, cy = statistics.mean(p[0] for p in apts), statistics.mean(p[1] for p in apts)
            ccx, ccy = statistics.mean(p[0] for p in cpts), statistics.mean(p[1] for p in cpts)
            r["to centroid all"].append(abs(cx - x) + abs(cy - y))
            r["to centroid carry"].append(abs(ccx - x) + abs(ccy - y))
            r["sink bbox w"].append(max(p[0] for p in apts) - min(p[0] for p in apts))
            r["sink bbox h"].append(max(p[1] for p in apts) - min(p[1] for p in apts))
            r["carry bbox w"].append(max(p[0] for p in cpts) - min(p[0] for p in cpts))
            r["carry bbox h"].append(max(p[1] for p in cpts) - min(p[1] for p in cpts))
            r["sinks to own centroid"].append(statistics.mean(abs(px - cx) + abs(py - cy) for px, py in apts))
            if ddrv in P:
                r["to D driver"].append(abs(P[ddrv][0] - x) + abs(P[ddrv][1] - y))
                cone = [P[nl.drv[b[0]][0]] for ip, b in nl.cells[ddrv]["connections"].items()
                        if ip.startswith("I") and not isinstance(b[0], str) and b[0] in nl.drv
                        and nl.drv[b[0]][0] in P and nl.drv[b[0]][0] != ff]
                if cone:
                    r["to D cone dx"].append(statistics.mean(abs(px - x) for px, _ in cone))
                    r["to D cone dy"].append(statistics.mean(abs(py - y) for _, py in cone))
            rec[tag] = (statistics.mean(abs(px - x) + abs(py - y) for px, py in cpts),
                        abs(cx - x) + abs(cy - y),
                        abs(P[ddrv][0] - x) + abs(P[ddrv][1] - y) if ddrv in P else -1)
        per.append(rec)
    keys = ["carry dx", "carry dy", "all dx", "all dy", "to centroid carry", "to centroid all", "sinks to own centroid",
            "carry bbox w", "carry bbox h", "sink bbox w", "sink bbox h", "to D driver", "to D cone dx", "to D cone dy"]
    print(f"  {'mean over the flip-flops':24s}" + "".join(f"{t:>8s}" for t in "SLFV"))
    for k in keys:
        print(f"  {k:24s}" + "".join(f"{statistics.mean(rows[t][k]) if rows[t][k] else float('nan'):8.1f}" for t in "SLFV"))
    kinds = defaultdict(int)
    for r in per:
        kinds[(r["ddrv"], "fo1" if r["dfo"] == 1 else "fo>1")] += 1
    print("  D-input drivers: " + ", ".join(f"{k[0]} {k[1]}: {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))
    if a.list:
        print("  worst by final distance to the carry sinks: ff, fanout, carry sinks, (to carry sinks, to centroid of "
              "all sinks, to D driver) at S / L / F / V")
        for r in sorted(per, key=lambda r: -r.get("F", (0,))[0])[:a.list]:
            print(f"    {r['ff'][-28:]:28s} fo {r['fo']:3d} carry {r['ncarry']:2d} D<-{r['ddrv']}  " + "  ".join(
                f"{t} {r[t][0]:5.1f} {r[t][1]:5.1f} {r[t][2]:5.1f}" if t in r else f"{t} -" for t in "SLFV"))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("arcs")
    p.add_argument("design")
    p.add_argument("tags", nargs="+")
    p.add_argument("--variant", default="ua_dxy")
    p = sub.add_parser("stages")
    p.add_argument("design")
    p.add_argument("seed", type=int)
    p.add_argument("--gp")
    p.add_argument("--variant", default="ua_dxy")
    p.add_argument("--min-fo", type=int, default=13)
    p.add_argument("--list", type=int, default=0)
    a = ap.parse_args()
    {"arcs": arcs, "stages": stages}[a.cmd](a)


if __name__ == "__main__":
    main()
