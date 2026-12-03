"""LUT pairing (5LUT + 6LUT of one letter both used) and x5FF use, whole design and on the worst Vivado-timed paths.
Ours = an exact-import source (place.txt / macros.txt) + its Vivado result; Vivado = the vref run (cells.txt).
usage: pair_stat.py [--top 50] [--variant ua_dxy] [--seed 1] DESIGN...   (markdown table on stdout)"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pk_mix


def letters(P):
    """-> {(site, letter): {'5LUT': cell, '6LUT': cell, 'FF': cell, '5FF': cell}}"""
    L = defaultdict(dict)
    for c, (site, bel) in P.items():
        if not site.startswith("SLICE_") or not bel or bel[0] not in "ABCD":
            continue
        for k in ("5LUT", "6LUT", "5FF", "FF"):
            if bel[1:] == k:
                L[(site, bel[0])][k] = c
    return L


def stat(P, paths_file, top, nin):
    L = letters(P)
    where = {}
    for key, d in L.items():
        for k, c in d.items():
            where[c] = (key, k)
    r = {"slices": len({s for s, _ in L}), "luts": sum(("5LUT" in d) + ("6LUT" in d) for d in L.values()),
         "phys": sum(1 for d in L.values() if "5LUT" in d or "6LUT" in d),
         "pairs": sum(1 for d in L.values() if "5LUT" in d and "6LUT" in d),
         "lone5": sum(1 for d in L.values() if "5LUT" in d and "6LUT" not in d),
         "ff5": sum(1 for d in L.values() if "5FF" in d),
         "ff5lone": sum(1 for d in L.values() if "5FF" in d and "FF" not in d)}

    def paired(c):
        key, k = where[c]
        return k in ("5LUT", "6LUT") and "5LUT" in L[key] and "6LUT" in L[key]

    npath = 0
    acc = defaultdict(int)
    uniq = defaultdict(set)
    if paths_file.exists():
        for ln in paths_file.read_text().splitlines()[:top]:
            p = ln.split("\t")
            if len(p) < 4:
                continue
            npath += 1
            cells = []
            for pin in p[3].split(" "):
                c = pin.rsplit("/", 1)[0]
                if not cells or cells[-1] != c:
                    cells.append(c)
            for i, c in enumerate(cells):
                if c not in where:
                    continue
                key, k = where[c]
                if k in ("5LUT", "6LUT"):
                    acc["lut"] += 1
                    uniq["lut"].add(c)
                    if nin.get(c, 0) >= 6:
                        uniq["lut6in"].add(c)
                    if paired(c):
                        acc["paired"] += 1
                        uniq["paired"].add(c)
                    if k == "5LUT":
                        acc["on5"] += 1
                        uniq["on5"].add(c)
                else:
                    acc["ff"] += 1
                    uniq["ff"].add(c)
                    if k == "5FF":
                        acc["ff5"] += 1
                        uniq["ff5"].add(c)
                        if i == 0:
                            acc["ff5_start"] += 1
    r["pairable"] = sum(1 for c, (key, k) in where.items() if k.endswith("LUT") and nin.get(c, 0) and nin[c] <= 5)
    r["pairable_paired"] = sum(1 for c, (key, k) in where.items() if k.endswith("LUT") and nin.get(c, 0) and nin[c] <= 5 and paired(c))
    r["npath"] = npath
    r["p"] = {k: v / max(1, npath) for k, v in acc.items()}
    r["u"] = {k: len(v) for k, v in uniq.items()}
    return r


ap = argparse.ArgumentParser()
ap.add_argument("designs", nargs="+")
ap.add_argument("--top", type=int, default=50)
ap.add_argument("--variant", default="ua_dxy")
ap.add_argument("--seed", type=int, default=1)
a = ap.parse_args()
print(f"| design | placement | slices | LUT cells | physical LUTs | shared (5LUT+6LUT) | lone 5LUT | x5FF (lone) | "
      f"worst {a.top}: LUTs/path | paired/path | on 5LUT/path | x5FF/path (start) | unique LUTs | of them 6-input | unique paired (of <= 5-input) | design-wide paired share of <= 5-input LUTs | unique x5FF |")
print("|---" * 17 + "|")
for d in a.designs:
    dq = "_dq" if d == "rv_mul" else ""
    nname = f"{d}_p5_{a.variant}{dq}_s{a.seed}_exact"
    vname = f"{d}_p5_vref{dq}_exact"
    N, _ = pk_mix.read_n(pk_mix.CONFIG["src"] / nname)
    nin = {}
    for ln in (pk_mix.CONFIG["out"] / vname / "cells.txt").read_text().splitlines():
        q = ln.split("	")
        if len(q) >= 2 and q[1].startswith("LUT") and q[1][3:4].isdigit():
            nin[q[0].replace("\\\\", "\\")] = int(q[1][3])
    V, _ = pk_mix.read_v(pk_mix.CONFIG["out"] / vname / "cells.txt")
    for tag, P, run in ((f"ours {a.variant} s{a.seed}", N, nname), ("Vivado vref", V, vname)):
        r = stat(P, pk_mix.CONFIG["out"] / run / "paths_noicap.txt", a.top, nin)
        p, u = r["p"], r["u"]
        g = lambda m, k: m.get(k, 0)
        print(f"| {d} | {tag} | {r['slices']} | {r['luts']} | {r['phys']} | {r['pairs']} | {r['lone5']} | {r['ff5']} ({r['ff5lone']}) | "
              f"{g(p, 'lut'):.2f} | {g(p, 'paired'):.2f} ({100 * g(p, 'paired') / max(1e-9, g(p, 'lut')):.0f} %) | {g(p, 'on5'):.2f} | "
              f"{g(p, 'ff5'):.2f} ({g(p, 'ff5_start'):.2f}) | {g(u, 'lut')} | {g(u, 'lut6in')} | {g(u, 'paired')} of {g(u, 'lut') - g(u, 'lut6in')} | {100 * r['pairable_paired'] / max(1, r['pairable']):.0f} % | {g(u, 'ff5')} |")
