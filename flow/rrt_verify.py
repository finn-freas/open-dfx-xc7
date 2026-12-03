"""Which nets of a completed full import really carry our pips? Compares the export (routes.txt: tile/src/dst per
pip) with Vivado's route dump of the import (routes_dump.txt, RRT_DUMP=1): a net is "ours" when every pip's
tile/dst is a downhill node of the dumped net and the dump has no other interconnect node.

usage: rrt_verify.py NAME_full_exact ... [--root rrt2] [--top 50] [--list]"""
import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rrt_loss as L

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")
SITE = re.compile(r"^(CLBL[LM]|BRAM|DSP|LIOI|RIOI|LIOB|RIOB|CLK|HCLK|CMT|CFG)")


def dump_nets(path):
    """net -> (set of downhill node names, sink pins)"""
    nets = {}
    cur = None
    for ln in path.read_text().splitlines():
        t = ln.rstrip("\r").split("\t")
        if t[0] == "N":
            cur = nets.setdefault(t[1], (set(), set()))
        elif t[0] == "P" and cur is not None and len(t) > 2:
            cur[0].add(t[2])
        elif t[0] == "S" and cur is not None and len(t) > 1:
            cur[1].add(t[1])
    return nets


def check(full, root, top, show):
    exact = full.replace("_full_exact", "_exact")
    src = L.Src(exact)
    dn = dump_nets(W / root / full / "routes_dump.txt")
    pin_net = {}
    for n, (_, sinks) in dn.items():
        for p in sinks:
            pin_net[p] = n
    res = {}
    for bit, pips in src.route_of_bit.items():
        mine = set()
        for p in pips:
            tile, _, dst = p.split("/")
            mine.add(f"{tile}/{dst}")
        net = next((pin_net[p] for p, b in src.pinbit.items() if b == bit and p in pin_net), None)
        if net is None:
            continue
        down = dn[net][0]
        int_down = {x for x in down if x.startswith("INT")}
        int_mine = {x for x in mine if x.startswith("INT")}
        res[bit] = (int_mine == int_down, len(int_mine - int_down), len(int_down - int_mine), net)
    ours = sum(1 for r in res.values() if r[0])
    L.CONFIG["full_out"] = W / root
    P = L.paths(full, top)
    hops = bad = 0
    badnets = set()
    for _, _, _, pins in P:
        for a, b in L.hops_of(pins):
            bit = src.pinbit.get(b, src.pinbit.get(a))
            if bit in res:
                hops += 1
                if not res[bit][0]:
                    bad += 1
                    badnets.add(res[bit][3])
    print(f"{full}: {len(res)} routed nets matched, {ours} on our pips exactly, {len(res) - ours} not "
          f"({100 * (len(res) - ours) / max(1, len(res)):.1f} %); worst {top} paths: {bad} of {hops} hops on nets "
          f"not on our pips ({bad / top:.2f} per path, {len(badnets)} nets)")
    if show:
        for bit, r in res.items():
            if not r[0]:
                print(f"   {r[3]}: {r[1]} of our interconnect nodes missing, {r[2]} foreign")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--root", default="rrt2")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    for n in a.names:
        if (W / a.root / n / "routes_dump.txt").exists():
            check(n, a.root, a.top, a.list)
        else:
            print(f"{n}: no routes_dump.txt")


if __name__ == "__main__":
    main()
