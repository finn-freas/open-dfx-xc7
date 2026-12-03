"""Wire by wire: our route against Vivado's for the same connection (same placement, same pins), on the worst paths
of the completed full import. Both sides come from Vivado route dumps (routes_dump.txt, RRT_DUMP=1 of
flow/rrt_vq.sh): build/<full-root>/<name>_full_exact = our pips, build/<exact-root>/<name>_exact = Vivado's routes.

usage: rrt_wires.py NAME_exact ... [--full-root rrt2] [--exact-root rrt] [--top 50] [--show 8]"""
import argparse
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route_arcs as ra
import rrt_loss as L

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")


def load(root, name):
    ra.CONFIG["root"] = W / root
    L.CONFIG["out"] = W / root
    return ra.load_dump(name), L.delays(name)


def short(nodes):
    return " ".join(n.split("/")[-1] for n in nodes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--full-root", default="rrt2")
    ap.add_argument("--exact-root", default="rrt")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--show", type=int, default=8)
    a = ap.parse_args()
    for name in a.names:
        full = name.replace("_exact", "_full_exact")
        A, dA = load(a.full_root, full)
        P = L.paths(full, a.top)
        B, dB = load(a.exact_root, name)
        import rrt_clean
        src, _, not_ours = rrt_clean.ours_bits(full, a.full_root)
        L.CONFIG["out"] = W / a.exact_root
        rows = {}
        skipped = 0
        for rank, (_, _, _, pins) in enumerate(P, 1):
            for drv, snk in L.hops_of(pins):
                if src.pinbit.get(snk, src.pinbit.get(drv)) in not_ours:
                    skipped += 1
                    continue
                if snk in A and snk in B and snk in dA and snk in dB and snk not in rows:
                    rows[snk] = (rank, A[snk], B[snk], dA[snk], dB[snk])
        if not rows:
            print(f"== {name}: no data")
            continue
        tot = sum(r[3] - r[4] for r in rows.values())
        print(f"\n== {name}: {len(rows)} connections on the worst {a.top} paths; ours {statistics.mean(r[3] for r in rows.values()):.0f} ps, "
              f"Vivado {statistics.mean(r[4] for r in rows.values()):.0f} ps, sum of differences {tot:+.0f} ps")
        groups = defaultdict(list)
        cls = Counter()
        for snk, (rank, x, y, da, db) in rows.items():
            ca, na, ta, ma = ra.feats(x)
            cb, nb, tb, mb = ra.feats(y)
            for c in set(ca) | set(cb):
                cls[(c, "ours")] += ca[c]
                cls[(c, "viv")] += cb[c]
            keys = []
            if ra.lut_routethru(x["nodes"]):
                keys.append("ours through an unused LUT")
            if ca["long"] > cb["long"]:
                keys.append("ours more long lines")
            if ca["bounce"] > cb["bounce"]:
                keys.append("ours more bounces")
            if ta > tb + 2:
                keys.append("ours detour (>2 tiles more travel)")
            if na > nb + 1:
                keys.append("ours >= 2 more wires")
            if x["branch"] > y["branch"] + 2:
                keys.append("ours on a more branched tree")
            if x["nodes"] == y["nodes"]:
                keys = ["identical wires"]
            if not keys:
                keys.append("same shape, other wires")
            for k in keys:
                groups[k].append(da - db)
        print("   wires per connection (ours / Vivado): " + ", ".join(
            f"{c} {cls[(c, 'ours')] / len(rows):.2f}/{cls[(c, 'viv')] / len(rows):.2f}" for c in sorted({c for c, _ in cls})))
        print("   difference ours - Vivado by feature: feature | connections | sum ps | mean ps")
        for k, v in sorted(groups.items(), key=lambda kv: -sum(kv[1])):
            print(f"     {k} | {len(v)} | {sum(v):+.0f} | {statistics.mean(v):+.0f}")
        print(f"   {a.show} connections where ours loses most:")
        for snk, (rank, x, y, da, db) in sorted(rows.items(), key=lambda kv: kv[1][4] - kv[1][3])[:a.show]:
            print(f"     {da - db:+.0f} ps (ours {da:.0f}, Vivado {db:.0f}) rank {rank} fanout {x['fanout']} {snk}")
            print(f"       ours:   {short(x['nodes'])}")
            print(f"       vivado: {short(y['nodes'])}")


if __name__ == "__main__":
    main()
