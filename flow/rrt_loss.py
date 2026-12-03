"""Routing loss of a nextpnr implementation under Vivado's timer: the full import (our placement, our LUT pins, our
routes; build/exact/<name>_full_exact) against the exact import (same placement and pins, Vivado routes;
build/exact/<name>_exact), connection by connection on the worst paths of the full import.

usage: rrt_loss.py NAME_exact ... [--top 50] [--worst 12]
Reads only existing Vivado outputs (slack.txt, paths_noicap.txt, net_delays.txt, route_log.txt) and the export in
build/exact/src/<NAME_exact> (netlist.json, place.txt, macros.txt, routes.txt)."""
import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

CONFIG = {
    "out": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact"),
    "src": Path(__file__).resolve().parent.parent / "build" / "exact" / "src",
    "tilegrid": Path(__file__).resolve().parent.parent
    / "toolchain/openxc7/share/nextpnr/external/prjxray-db/artix7/xc7a50t/tilegrid.json",
    "period": 5.0,
    "buckets": [(0, 0), (1, 2), (3, 5), (6, 10), (11, 20), (21, 999)],
    "ranks": [(1, 10), (11, 25), (26, 50), (51, 200)],
}
OUTPIN = re.compile(r"/(O|O5|O6|Q|CO\[\d\]|O\[\d\]|DO\w*\[\d+\]|P\[\d+\]|DOA|DOB|DOC|DOD|MC31|Q15|Q31)$")
XY = re.compile(r"_X(\d+)Y(\d+)$")
TOK = re.compile(r"\{([^}]*)\}|(\S+)")


def toks(line):
    return [a or b for a, b in TOK.findall(line)]


def kv(path):
    d = {}
    if path.exists():
        for ln in path.read_text().splitlines():
            k, _, v = ln.partition(" ")
            d[k] = v.strip()
    return d


def root(name):
    return CONFIG["full_out"] if name.endswith("_full_exact") and CONFIG.get("full_out") else CONFIG["out"]


def fmax(name):
    s = kv(root(name) / name / "slack.txt")
    exact_mode.seen(root(name) / name)
    try:
        return 1000.0 / (CONFIG["period"] - float(s["wns_noicap"])), float(s["wns_noicap"])
    except (KeyError, ValueError):
        return None, None


def delays(name):
    d = {}
    for ln in (root(name) / name / "net_delays.txt").read_text().splitlines():
        p, _, v = ln.rstrip("\r").partition("\t")
        try:
            d[p] = float(v)
        except ValueError:
            pass
    return d


def paths(name, k):
    out = []
    for ln in (root(name) / name / "paths_noicap.txt").read_text().splitlines()[:k]:
        t = ln.rstrip("\r").split("\t")
        out.append((float(t[0]), float(t[1]), float(t[2]), t[3].split()))
    return out


_site_xy = None


def site_xy():
    global _site_xy
    if _site_xy is None:
        _site_xy = {}
        for tile, t in json.loads(CONFIG["tilegrid"].read_text()).items():
            m = XY.search(tile)
            if not m:
                continue
            for s in t.get("sites", {}):
                _site_xy[s] = (int(m.group(1)), int(m.group(2)))
    return _site_xy


class Src:
    def __init__(self, name):
        d = CONFIG["src"] / name
        mod = list(json.loads((d / "netlist.json").read_text())["modules"].values())[-1]
        self.pinbit = {}
        for cn, c in mod["cells"].items():
            for port, bits in c["connections"].items():
                for i, b in enumerate(bits):
                    self.pinbit[f"{cn}/{port}[{i}]"] = b
                    if len(bits) == 1:
                        self.pinbit[f"{cn}/{port}"] = b
        self.bitnames = defaultdict(set)
        for nn, n in mod["netnames"].items():
            for i, b in enumerate(n["bits"]):
                self.bitnames[b].add(f"{nn}[{i}]" if len(n["bits"]) > 1 else nn)
                self.bitnames[b].add(nn)
        self.loc = {}
        for ln in (d / "place.txt").read_text().splitlines():
            t = toks(ln)
            if len(t) >= 2:
                self.loc[t[0]] = t[1]
        for ln in (d / "macros.txt").read_text().splitlines():
            t = toks(ln)
            for sub, loc in zip(t[1::2], t[2::2]):
                self.loc[f"{t[0]}/{sub}"] = loc
        self.route_of_bit = {}
        self.route_name = {}
        for ln in (d / "routes.txt").read_text().splitlines():
            t = toks(ln)
            b = self.pinbit.get(t[0])
            if b is not None:
                self.route_of_bit[b] = t[2:]
                self.route_name[b] = t[1]

    def xy(self, pin):
        loc = self.loc.get(pin.rsplit("/", 1)[0])
        if not loc:
            return None
        return site_xy().get(loc.split("/")[0])

    def bel(self, pin):
        return self.loc.get(pin.rsplit("/", 1)[0], "?")


def partial_names(name):
    f = root(name) / name / "route_log.txt"
    s = set()
    for ln in f.read_text().splitlines():
        t = ln.rstrip("\r").split(" ")
        if t[0] in ("partial", "vivado", "unfixed") and len(t) > 1:
            s.add(t[1])
    return s


def hops_of(pins):
    """(driver pin, sink pin) of every net hop on a path's pin list."""
    out = []
    for a, b in zip(pins, pins[1:]):
        if OUTPIN.search(a) and not OUTPIN.search(b):
            out.append((a, b))
    return out


def bucket(d):
    for lo, hi in CONFIG["buckets"]:
        if lo <= d <= hi:
            return f"{lo}-{hi}" if hi < 999 else f"{lo}+"
    return "?"


def analyse(name, top, nworst):
    full = name.replace("_exact", "_full_exact")
    fe, we = fmax(name)
    ff, wf = fmax(full)
    if not fe or not ff:
        print(f"== {name}: missing slack ({fe}, {ff})")
        return None
    src = Src(name)
    dE, dF = delays(name), delays(full)
    part = partial_names(full)
    pbits = {b for b, ns in src.bitnames.items() if ns & part}
    P = paths(full, 200)
    PE = paths(name, 200)
    print(f"\n== {name}: Fmax exact {fe:.1f} MHz (wns {we:.3f}), full {ff:.1f} MHz (wns {wf:.3f}): "
          f"{100 * (ff / fe - 1):+.1f} %, {1000 * (we - wf):+.0f} ps on the worst path")
    print(f"   full import: {len(part)} nets not on our pips (old import: not accepted, estimated; completed import: Vivado-routed) (matched to netlist: "
          f"{len(pbits)}); route_design -preserve then {'FAILED' if (root(full) / full / "route_error.txt").exists() else 'ok'}")
    common = [p for p in dF if p in dE]
    if common:
        allF = statistics.mean(dF[p] for p in common)
        allE = statistics.mean(dE[p] for p in common)
        print(f"   all {len(common)} connections: mean net delay full {allF:.0f} ps, exact {allE:.0f} ps ({allF - allE:+.0f})")
    rows = []
    seen = {}
    per_path = []
    for rank, (slack, netd, logd, pins) in enumerate(P, 1):
        tot = 0.0
        npart = 0
        hs = hops_of(pins)
        for a, b in hs:
            if b not in dF or b not in dE:
                continue
            dlt = dF[b] - dE[b]
            tot += dlt
            bit = src.pinbit.get(b, src.pinbit.get(a))
            isp = bit in pbits
            npart += isp
            pa, pb = src.xy(a), src.xy(b)
            dist = abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]) if pa and pb else -1
            r = {"rank": rank, "drv": a, "sink": b, "full": dF[b], "exact": dE[b], "d": dlt, "dist": dist,
                 "partial": isp, "bit": bit}
            rows.append(r)
            seen.setdefault(b, r)
        per_path.append((rank, slack, netd, tot, len(hs), npart))
    topp = [p for p in per_path if p[0] <= top]
    print(f"   worst {top} paths of the full import: routing delta (full - exact, summed over the path's hops) mean "
          f"{statistics.mean(p[3] for p in topp):+.0f} ps, median {statistics.median(p[3] for p in topp):+.0f}, "
          f"min {min(p[3] for p in topp):+.0f}, max {max(p[3] for p in topp):+.0f}; path 1: {topp[0][3]:+.0f} ps; "
          f"mean net delay per path {1000 * statistics.mean(p[2] for p in topp):.0f} ps "
          f"({100 * statistics.mean(p[3] for p in topp) / (1000 * statistics.mean(p[2] for p in topp)):+.1f} % of net delay)")
    print(f"   hops per path {statistics.mean(p[4] for p in topp):.1f}, of which on not-accepted nets "
          f"{statistics.mean(p[5] for p in topp):.2f}")
    print("   by slack rank (path-weighted hops): rank | hops | mean full | mean exact | mean delta | delta per path")
    for lo, hi in CONFIG["ranks"]:
        rr = [r for r in rows if lo <= r["rank"] <= hi]
        pp = [p for p in per_path if lo <= p[0] <= hi]
        if rr:
            print(f"     {lo}-{hi} | {len(rr)} | {statistics.mean(r['full'] for r in rr):.0f} | "
                  f"{statistics.mean(r['exact'] for r in rr):.0f} | {statistics.mean(r['d'] for r in rr):+.0f} | "
                  f"{statistics.mean(p[3] for p in pp):+.0f}")
    uniq = [r for r in seen.values() if r["rank"] <= top]
    print(f"   unique connections on the worst {top} paths: {len(uniq)}; by distance (|dx|+|dy| tiles): "
          "bucket | n | mean full | mean exact | mean delta | sum delta")
    for lo, hi in CONFIG["buckets"]:
        bk = bucket(lo)
        rr = [r for r in uniq if r["dist"] >= 0 and bucket(r["dist"]) == bk]
        if rr:
            print(f"     {bk} | {len(rr)} | {statistics.mean(r['full'] for r in rr):.0f} | "
                  f"{statistics.mean(r['exact'] for r in rr):.0f} | {statistics.mean(r['d'] for r in rr):+.0f} | "
                  f"{sum(r['d'] for r in rr):+.0f}")
    for lab, sel in (("accepted (our pips timed)", False), ("not on our pips", True)):
        rr = [r for r in uniq if r["partial"] == sel]
        if rr:
            print(f"     nets {lab}: {len(rr)} conns, mean full {statistics.mean(r['full'] for r in rr):.0f}, exact "
                  f"{statistics.mean(r['exact'] for r in rr):.0f}, delta {statistics.mean(r['d'] for r in rr):+.0f}, "
                  f"sum {sum(r['d'] for r in rr):+.0f}")
    pos = sorted((r["d"] for r in uniq if r["d"] > 0), reverse=True)
    neg = [r["d"] for r in uniq if r["d"] < 0]
    sp = sum(pos)
    k10 = max(1, len(uniq) // 10)
    print(f"   concentration: {len(pos)} of {len(uniq)} slower in ours (sum {sp:+.0f} ps), {len(neg)} faster (sum "
          f"{sum(neg):+.0f}); the worst {k10} connections (10 %) carry {100 * sum(pos[:k10]) / sp if sp else 0:.0f} % "
          f"of the slower sum; > +100 ps: {sum(1 for x in pos if x > 100)}, > +200 ps: {sum(1 for x in pos if x > 200)}; "
          f"stdev {statistics.pstdev(r['d'] for r in uniq):.0f} ps")
    print(f"   {nworst} connections where ours loses most (rank = first path it is on):")
    for r in sorted(uniq, key=lambda r: -r["d"])[:nworst]:
        print(f"     {r['d']:+5.0f} ps (ours {r['full']:.0f}, vivado {r['exact']:.0f}) dist {r['dist']} rank {r['rank']} "
              f"{'PARTIAL ' if r['partial'] else ''}{src.bel(r['drv'])} -> {src.bel(r['sink'])}  {r['sink']}")
    print(f"   worst path endpoint full {P[0][3][0]} -> {P[0][3][-1]}; exact {PE[0][3][0]} -> {PE[0][3][-1]}")
    return {"name": name, "fe": fe, "ff": ff, "ps_path": statistics.mean(p[3] for p in topp), "uniq": uniq, "src": src}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--worst", type=int, default=12)
    ap.add_argument("--full-root", help="build/<root> holding the full imports (flow/rrt_vq.sh: rrt2); default build/exact")
    a = ap.parse_args()
    if a.full_root:
        CONFIG["full_out"] = CONFIG["out"].parent / a.full_root
    for n in a.names:
        analyse(n, a.top, a.worst)


if __name__ == "__main__":
    main()
