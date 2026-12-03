"""Completed full import (our placement, pins and routes, timed by Vivado; vivado/build_rrt.tcl through
flow/rrt_vq.sh, results in build/<root>) of the rrt variants against cb_all2's on the same seed.
usage: rrt_cmp.py VARIANT... [--root rrt2] [--seeds 1 2 3]"""
import argparse
import json
import math
import statistics
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")
R = Path(__file__).resolve().parent.parent
DESIGNS = ["rv_soc", "bram", "rv_big", "rv_mul"]


def kv(f):
    return dict(l.rstrip("\r").split(None, 1) for l in f.read_text().splitlines() if " " in l) if f.exists() else {}


def fmax(root, name):
    exact_mode.seen(W / root / name)
    try:
        return 1000.0 / (5.0 - float(kv(W / root / name / "slack.txt")["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def ours(root, name):
    """nets on our pips / nets Vivado had to route itself"""
    f = W / root / name / "route_log.txt"
    if not f.exists():
        return ""
    lines = f.read_text().replace("\r", "").splitlines()
    fixed = next((l.split()[2] for l in lines if l.startswith("final fixed")), "?")
    viv = len({l.split(" ")[1] for l in lines if l.startswith(("vivado ", "unfixed "))})
    return f"{fixed}/{viv}"


def pnr_s(variant, d, s):
    try:
        st = json.loads((R / f"build/qor/oxc7/{variant}/{d}_p5/s{s}/status.json").read_text())
        return st["pnr"]["seconds"]
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--root", default="rrt2")
    ap.add_argument("--base", default="ua_dxy", help="ua_dxy = cb_all2; cb2_cdi = cb_all2 on the carry-DI chipdb")
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    a = ap.parse_args()
    print(f"| design seed | {a.base} exact | {a.base} full (ours/Vivado nets) | " +
          " | ".join(f"{v} full | pnr s (base)" for v in a.variants) + " |")
    print("|---" * (3 + 2 * len(a.variants)) + "|")
    gains = {v: {} for v in a.variants}
    for d in DESIGNS:
        dq = "_dq" if d == "rv_mul" else ""
        for s in a.seeds:
            base = f"{d}_p5_{a.base}{dq}_s{s}"
            bf = fmax(a.root, base + "_full_exact")
            if not bf:
                continue
            be = fmax("exact", base + "_exact")
            row = [f"{d} s{s}", f"{be:.1f}" if be else "-",
                   f"{bf:.1f} ({100 * (bf / be - 1):+.1f} %; {ours(a.root, base + '_full_exact')})" if be else f"{bf:.1f}"]
            for v in a.variants:
                f = fmax(a.root, f"{d}_p5_{v}{dq}_s{s}_full_exact")
                row.append(f"{f:.1f} ({100 * (f / bf - 1):+.1f} %)" if f else "-")
                t, tb = pnr_s(v + dq, d, s), pnr_s(a.base + dq, d, s)
                row.append(f"{t:.0f} ({tb:.0f})" if t and tb else "-")
                if f:
                    gains[v].setdefault(d, []).append(100 * (f / bf - 1))
            print("| " + " | ".join(row) + " |")
    for v in a.variants:
        allg = [g for gs in gains[v].values() for g in gs]
        if not allg:
            continue
        m = statistics.mean(allg)
        t = m / (statistics.stdev(allg) / math.sqrt(len(allg))) if len(allg) > 1 and statistics.stdev(allg) > 0 else float("nan")
        per = ", ".join(f"{d} {statistics.mean(g):+.1f}" for d, g in gains[v].items())
        print(f"{v}: mean {m:+.2f} % (t {t:.1f}, n {len(allg)}); per design: {per}")


if __name__ == "__main__":
    main()
