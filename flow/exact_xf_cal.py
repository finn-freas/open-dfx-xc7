"""Calibration of the placement-complete exact import (flow/exact_xf.sh) against the old exact import.
usage: cal.py [VARIANT ...]   (default sk_crp sk_cr); prints per run old / new Fmax and refused counts, then
variant B vs A (first two variants) on the old and on the new import."""
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
DES = {"rv_soc": (5, ""), "bram": (5, ""), "rv_big": (5, ""), "rv_mul": (5, "_dq"), "hft_tick": (4, "")}


def nm(d, v, s):
    p, dq = DES[d]
    return f"{d}_p{p}_{v}{dq}_s{s}_exact", p


def fmax(n, p):
    st, sl = OUT / n / "status.txt", OUT / n / "slack.txt"
    want = "xf" if n.startswith("xf_") else "old"
    got = exact_mode.mode(OUT / n)[0]
    if got not in (None, want):
        sys.exit(f"ERROR exact_xf_cal: {n} was imported in mode {got}, this calibration needs {want} (plain names "
                 f"made from 2026-11-15 on are xr: exact_src.py --mode old for an old side)")
    if not st.exists() or st.read_text().split("\n", 1)[0].strip() != "rc 0" or not sl.exists():
        return None
    kv = dict(l.split(None, 1) for l in sl.read_text().splitlines() if " " in l)
    return 1000.0 / (p - float(kv["wns_noicap"]))


def refused(n):
    f = OUT / n / "place_log.txt"
    if not f.exists():
        return None
    m = re.search(r"placed \d+ failed (\d+)", f.read_text())
    return int(m.group(1)) if m else None


def moved(n):
    f = OUT / n / "verify_place.txt"
    if not f.exists():
        return None
    m = re.search(r"SUMMARY moved (\d+)", f.read_text())
    return int(m.group(1)) if m else None


def stat(xs):
    if len(xs) < 2:
        return f"n {len(xs)}"
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return f"{m:+.2f} % (sd {sd:.2f}, t {m / (sd / math.sqrt(len(xs))) if sd else 0:.1f}, n {len(xs)})"


def pct(a, b):
    return 100 * (a / b - 1) if a and b else None


def main():
    vs = sys.argv[1:] or ["sk_crp", "sk_cr"]
    print("| run | old MHz [refused] | new MHz [refused/moved] | new vs old |")
    print("|---|---|---|---|")
    per = {}
    dd = {}
    for v in vs:
        for d in DES:
            for s in (1, 2, 3):
                n, p = nm(d, v, s)
                fo, fn = fmax(n, p), fmax("xf_" + n, p)
                per[(v, d, s)] = (fo, fn, refused(n), refused("xf_" + n), moved("xf_" + n))
                x = pct(fn, fo)
                if x is not None:
                    dd.setdefault(d, []).append(x)
                print(f"| {d} {v} s{s} | {fo or 0:.1f} [{refused(n)}] | {fn or 0:.1f} [{refused('xf_' + n)}/{moved('xf_' + n)}] | "
                      + ("-" if x is None else f"{x:+.1f} %") + " |")
    print()
    for d, xs in dd.items():
        print(f"{d}: new vs old {stat(xs)}")
    print(f"all: new vs old {stat([x for xs in dd.values() for x in xs])}")
    if len(vs) >= 2:
        a, b = vs[0], vs[1]
        for imp, k in (("old", 0), ("new", 1)):
            allp, rows = [], []
            for d in DES:
                r = []
                for s in (1, 2, 3):
                    x = pct(per[(b, d, s)][k], per[(a, d, s)][k])
                    r.append(x)
                    if x is not None:
                        allp.append(x)
                rows.append(f"{d} " + " ".join("-" if x is None else f"{x:+.1f}" for x in r))
            print(f"{b} vs {a}, {imp} import: " + " | ".join(rows) + f" | mean {stat(allp)}")


if __name__ == "__main__":
    main()
