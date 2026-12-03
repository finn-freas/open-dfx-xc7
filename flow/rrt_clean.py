"""Paired comparison of two completed full imports (same placement, base and variant) restricted to what Vivado
really timed on OUR routes. A net counts as ours when the route dump of the import (RRT_DUMP=1) has exactly the
interconnect nodes of our export (one differing node name is tolerated as an alias). A path of the 200 worst
(one per endpoint) is clean when every hop is on such a net.

usage: rrt_clean.py BASE_full_exact VARIANT_full_exact [--root rrt2] [--vroot ROOT]
Prints, per run: nets ours, clean paths among the 200 worst, the worst clean path (rank, slack, Fmax); and for the
endpoints that have a clean path in both runs the slack change."""
import argparse
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rrt_loss as L
from rrt_verify import W, dump_nets

PERIOD = 5.0


def ours_bits(full, root):
    src = L.Src(full.replace("_full_exact", "_exact"))
    dn = dump_nets(W / root / full / "routes_dump.txt")
    pin_net = {p: n for n, (_, sinks) in dn.items() for p in sinks}
    bit_pins = defaultdict(list)
    for p, b in src.pinbit.items():
        bit_pins[b].append(p)
    ok, bad = set(), set()
    for bit, pips in src.route_of_bit.items():
        net = next((pin_net[p] for p in bit_pins[bit] if p in pin_net), None)
        if net is None:
            continue
        mine = {"/".join((p.split("/")[0], p.split("/")[2])) for p in pips}
        mine = {x for x in mine if x.startswith("INT")}
        down = {x for x in dn[net][0] if x.startswith("INT")}
        (ok if len(mine - down) <= 1 and len(down - mine) <= 1 else bad).add(bit)
    return src, ok, bad


def clean_paths(full, root, src, bad):
    L.CONFIG["full_out"] = W / root
    out = []
    for rank, (slack, netd, logd, pins) in enumerate(L.paths(full, 200), 1):
        dirty = sum(1 for a, b in L.hops_of(pins) if src.pinbit.get(b, src.pinbit.get(a)) in bad)
        out.append((rank, slack, pins[-1], dirty))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("variant")
    ap.add_argument("--root", default="rrt2")
    ap.add_argument("--vroot")
    a = ap.parse_args()
    rows = {}
    for tag, name, root in (("base", a.base, a.root), ("variant", a.variant, a.vroot or a.root)):
        src, ok, bad = ours_bits(name, root)
        cp = clean_paths(name, root, src, bad)
        clean = [c for c in cp if c[3] == 0]
        w = clean[0] if clean else None
        f1 = 1000.0 / (PERIOD - cp[0][1])
        print(f"{tag} {name}: nets ours {len(ok)}, not ours {len(bad)}; Fmax all paths {f1:.1f} MHz (slack {cp[0][1]:.3f}); "
              f"clean paths {len(clean)} of {len(cp)}" +
              (f", worst clean: rank {w[0]}, slack {w[1]:.3f}, {1000.0 / (PERIOD - w[1]):.1f} MHz" if w else ""))
        rows[tag] = (cp, clean)
    if rows["base"][1] and rows["variant"][1]:
        fb = 1000.0 / (PERIOD - rows["base"][1][0][1])
        fv = 1000.0 / (PERIOD - rows["variant"][1][0][1])
        print(f"   worst clean path: {fb:.1f} -> {fv:.1f} MHz ({100 * (fv / fb - 1):+.1f} %)")
        eb = {c[2]: c[1] for c in rows["base"][1]}
        ev = {c[2]: c[1] for c in rows["variant"][1]}
        common = [e for e in eb if e in ev]
        if common:
            d = [1000 * (ev[e] - eb[e]) for e in common]
            print(f"   {len(common)} endpoints with a clean worst path in both: slack change mean {statistics.mean(d):+.0f} ps, "
                  f"median {statistics.median(d):+.0f}, better {sum(1 for x in d if x > 1)}, worse {sum(1 for x in d if x < -1)}; "
                  f"worst of them {min(eb[e] for e in common):.3f} -> {min(ev[e] for e in common):.3f} ns")


if __name__ == "__main__":
    main()
