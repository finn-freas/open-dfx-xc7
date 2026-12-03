"""Carry-chain neighbourhood statistics: our placement (N, an exact-import source) against the placement Vivado made
of the same netlist (V, cells.txt of the vref run).

  cmac_stat.py DESIGN SEED [--variant ua_dxy] [--paths NAME ...] [--top 50]

For every CARRY4:
  direct   drivers of S / DI that are not constants (LUTs, flip-flops, other carries)
  feeder   drivers of the inputs of the LUTs that drive S / DI ("input stage": one level before the carry LUTs)
  load     cells on O / CO (the CO[3] -> CI link is left out) ("output stage")
each classed by where it sits relative to the carry's slice: same slice / adjacent (|dx| <= 1 and |dy| <= 1 in
slice coordinates) / further, with the Manhattan distance in slice coordinates. "excl" = every sink of the driving
net is a carry or a carry LUT of the same chain.
With --paths (names under build/exact of the Vivado project; default: the lock-free and the locked import of N and
vref for V) the worst TOP paths of paths_noicap.txt are scanned for hops into and out of a chain and their routed
net delay (net_delays.txt).
"""
import argparse
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dpl_metrics
import pk_mix

SITE = re.compile(r"SLICE_X(\d+)Y(\d+)")


def xy(place, c):
    p = place.get(c)
    if not p:
        return None
    m = SITE.match(p[0])
    return (int(m.group(1)), int(m.group(2))) if m else None


def klass(a, b):
    if a is None or b is None:
        return "unplaced", None
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    if dx == 0 and dy == 0:
        return "same", 0
    if dx <= 1 and dy <= 1:
        return "adj", dx + dy
    return "far", dx + dy


class Acc:
    def __init__(self):
        self.k = Counter()
        self.d = []

    def add(self, k, d):
        self.k[k] += 1
        if d is not None:
            self.d.append(d)

    def row(self):
        n = sum(self.k.values()) or 1
        d = sorted(self.d) or [0]
        q = lambda f: d[min(len(d) - 1, int(f * len(d)))]
        return (f"n {n:5d}  same {100 * self.k['same'] / n:5.1f} %  adj {100 * self.k['adj'] / n:5.1f} %  "
                f"far {100 * self.k['far'] / n:5.1f} %  dist mean {statistics.mean(d):5.2f} med {q(.5):3d} "
                f"p75 {q(.75):3d} p90 {q(.9):3d} max {d[-1]:3d}")


def chain_ids(nl):
    """carry -> chain head (through CO[3] -> CI)"""
    prev = {}
    for n, c in nl.cells.items():
        if c["type"] != "CARRY4":
            continue
        b = nl.port_bit(n, "CI")
        if b is not None and b in nl.drv and nl.cells[nl.drv[b][0]]["type"] == "CARRY4":
            prev[n] = nl.drv[b][0]
    head = {}
    for n, c in nl.cells.items():
        if c["type"] == "CARRY4":
            h = n
            while h in prev:
                h = prev[h]
            head[n] = h
    return head


def kind(t):
    if t.startswith("LUT"):
        return "LUT"
    if t.startswith("FD"):
        return "FF"
    if t == "CARRY4":
        return "CARRY"
    return "other"


def structure(nl):
    """-> lists of (carry, other cell, tag dict) for direct / feeder / load"""
    head = chain_ids(nl)
    direct, feeder, load = [], [], []
    carry_lut = defaultdict(set)
    for n in head:
        for port, bits in nl.cells[n]["connections"].items():
            if port[:1] not in ("S", "D"):
                continue
            b = bits[0]
            if isinstance(b, str) or b not in nl.drv:
                continue
            d = nl.drv[b][0]
            if nl.cells[d]["type"].startswith("LUT") and len(nl.sinks[b]) <= 2:
                carry_lut[head[n]].add(d)
    for n in head:
        h = head[n]
        for port, bits in nl.cells[n]["connections"].items():
            b = bits[0]
            if isinstance(b, str):
                continue
            if port[:1] in ("S", "D") and port != "CYINIT" and b in nl.drv:
                d = nl.drv[b][0]
                t = nl.cells[d]["type"]
                direct.append((n, d, {"pin": port[0] if port[0] == "S" else "DI", "kind": kind(t),
                                      "fo": len(nl.sinks[b])}))
                if d in carry_lut[h]:
                    for ip, ib in nl.cells[d]["connections"].items():
                        if not ip.startswith("I") or isinstance(ib[0], str) or ib[0] not in nl.drv:
                            continue
                        f = nl.drv[ib[0]][0]
                        if f == n:
                            continue
                        sk = nl.sinks[ib[0]]
                        excl = all((s in carry_lut[h]) or (head.get(s) == h) for s, _ in sk)
                        feeder.append((n, f, {"kind": kind(nl.cells[f]["type"]), "fo": len(sk), "excl": excl,
                                              "lut": d, "via": "S" if port[0] == "S" else "DI"}))
            if port[:1] == "O" or port.startswith("CO"):
                for s, sp in nl.sinks.get(b, []):
                    if sp == "CI" and nl.cells[s]["type"] == "CARRY4":
                        continue
                    if s in carry_lut[h]:
                        continue
                    load.append((n, s, {"pin": "O" if port[0] == "O" else "CO", "kind": kind(nl.cells[s]["type"]),
                                        "fo": len(nl.sinks[b]), "spin": sp}))
    return head, direct, feeder, load


def report(tag, place, nl, st):
    head, direct, feeder, load = st
    print(f"== {tag}: {len(head)} CARRY4 in {len(set(head.values()))} chains")
    groups = [
        ("direct S, LUT", direct, lambda t: t["pin"] == "S" and t["kind"] == "LUT"),
        ("direct S, other", direct, lambda t: t["pin"] == "S" and t["kind"] != "LUT"),
        ("direct DI, LUT", direct, lambda t: t["pin"] == "DI" and t["kind"] == "LUT"),
        ("direct DI, FF", direct, lambda t: t["pin"] == "DI" and t["kind"] == "FF"),
        ("direct DI, other", direct, lambda t: t["pin"] == "DI" and t["kind"] not in ("LUT", "FF")),
        ("direct DI, fanout 1-2", direct, lambda t: t["pin"] == "DI" and t["fo"] <= 2),
        ("feeder all", feeder, lambda t: True),
        ("feeder via S LUT", feeder, lambda t: t["via"] == "S"),
        ("feeder via DI LUT", feeder, lambda t: t["via"] == "DI"),
        ("feeder fo 1", feeder, lambda t: t["fo"] == 1),
        ("feeder fo 2", feeder, lambda t: t["fo"] == 2),
        ("feeder LUT fo<=4", feeder, lambda t: t["fo"] <= 4 and t["kind"] == "LUT"),
        ("feeder FF fo<=4", feeder, lambda t: t["fo"] <= 4 and t["kind"] == "FF"),
        ("feeder excl", feeder, lambda t: t["excl"]),
        ("feeder excl LUT", feeder, lambda t: t["excl"] and t["kind"] == "LUT"),
        ("feeder excl FF", feeder, lambda t: t["excl"] and t["kind"] == "FF"),
        ("feeder shared fo<=4", feeder, lambda t: not t["excl"] and t["fo"] <= 4),
        ("feeder shared fo>4", feeder, lambda t: not t["excl"] and t["fo"] > 4),
        ("load all", load, lambda t: True),
        ("load O -> FF", load, lambda t: t["pin"] == "O" and t["kind"] == "FF"),
        ("load O -> FF, fo 1", load, lambda t: t["pin"] == "O" and t["kind"] == "FF" and t["fo"] == 1),
        ("load O -> LUT", load, lambda t: t["pin"] == "O" and t["kind"] == "LUT"),
        ("load O -> LUT, fo 1", load, lambda t: t["pin"] == "O" and t["kind"] == "LUT" and t["fo"] == 1),
        ("load CO -> any", load, lambda t: t["pin"] == "CO"),
    ]
    for name, lst, f in groups:
        a = Acc()
        seen = set()
        for n, o, t in lst:
            if not f(t) or (n, o) in seen:
                continue
            seen.add((n, o))
            a.add(*klass(xy(place, n), xy(place, o)))
        print(f"  {name:22s} {a.row()}")


def paths(tag, run, place, nl, top):
    d = pk_mix.CONFIG["out"] / run
    f = d / "paths_noicap.txt"
    if not f.exists():
        print(f"  {tag}: no paths ({run})")
        return
    nd = {}
    for ln in (d / "net_delays.txt").read_text().splitlines():
        p = ln.split("\t")
        if len(p) == 2:
            nd[p[0]] = int(p[1])
    types = {n: c["type"] for n, c in nl.cells.items()}
    tot = Counter()
    dly = defaultdict(list)
    npath = 0
    through = 0
    comp = Counter()
    worst = {}
    for ln in f.read_text().splitlines()[:top]:
        p = ln.split("\t")
        if len(p) < 4:
            continue
        npath += 1
        pins = p[3].split(" ")
        prev = None
        has = False
        cells = [x.rsplit("/", 1)[0] for x in pins]
        for i, pin in enumerate(pins):
            cell = cells[i]
            if prev is not None and cell != prev:
                tp, tc = types.get(prev, "?"), types.get(cell, "?")
                k = None
                if tc == "CARRY4" and tp != "CARRY4":
                    k = "in:direct"
                elif tc.startswith("LUT") and i + 2 < len(pins) and types.get(cells[i + 2]) == "CARRY4" \
                        and pins[i + 2].rsplit("/", 1)[1][:1] in ("S", "D"):
                    k = "in:via carry LUT"
                elif tp == "CARRY4" and tc != "CARRY4":
                    k = "out"
                if k:
                    has = True
                    kl, dist = klass(xy(place, prev), xy(place, cell))
                    tot[(k, kl)] += 1
                    dly[(k, kl)].append(nd.get(pin, 0))
                    dly[(k, "dist")].append(dist or 0)
                    dly[(k, "all")].append(nd.get(pin, 0))
            prev = cell
        through += has
        ck = (kind(types.get(cells[0], "?")) if types.get(cells[0], "?")[:3] not in ("RAM", "DSP") else types[cells[0]][:4],
              kind(types.get(cells[-1], "?")) if types.get(cells[-1], "?")[:3] not in ("RAM", "DSP") else types[cells[-1]][:4],
              "chain" if has else "no chain")
        comp[ck] += 1
        worst.setdefault(ck[2], float(p[0]))
    wns = f.read_text().split("\t", 1)[0]
    print(f"  {tag} ({run}): worst slack {wns}, {npath} paths, {through} touch a chain")
    print("    composition (start, end, chain): " + ", ".join(f"{a}>{b} {c}: {v}" for (a, b, c), v in comp.most_common()))
    print("    worst slack by class: " + ", ".join(f"{k} {v}" for k, v in worst.items()))
    for k in ("in:direct", "in:via carry LUT", "out"):
        n = sum(v for (a, _), v in tot.items() if a == k)
        if not n:
            continue
        s = "  ".join(f"{kl} {tot[(k, kl)]:3d} ({statistics.mean(dly[(k, kl)]) if dly[(k, kl)] else 0:4.0f} ps)"
                      for kl in ("same", "adj", "far"))
        print(f"    {k:17s} hops {n:3d} = {n / npath:4.2f}/path  {s}  | mean dist {statistics.mean(dly[(k, 'dist')]):4.1f}"
              f"  mean net {statistics.mean(dly[(k, 'all')]):4.0f} ps  sum/path {sum(dly[(k, 'all')]) / npath:5.0f} ps")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("--variant", default="ua_dxy")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--paths", nargs="*")
    a = ap.parse_args()
    dq = "_dq" if a.design == "rv_mul" else ""
    nname = f"{a.design}_p5_{a.variant}{dq}_s{a.seed}_exact"
    vname = f"{a.design}_p5_vref{dq}_exact"
    base = pk_mix.CONFIG["src"] / nname
    N, _ = pk_mix.read_n(base)
    V, _ = pk_mix.read_v(pk_mix.CONFIG["out"] / vname / "cells.txt")
    nl = dpl_metrics.Netlist(base / "netlist.json")
    st = structure(nl)
    report(f"N {nname}", N, nl, st)
    report(f"V {vname}", V, nl, st)
    print(f"== worst {a.top} paths (Vivado timer)")
    for run in a.paths or [nname, f"{a.design}_p5_pknfree_s{a.seed}_exact"]:
        paths("N", run, N, nl, a.top)
    paths("V", vname, V, nl, a.top)


if __name__ == "__main__":
    main()
