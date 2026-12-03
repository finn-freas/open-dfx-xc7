"""3-seed tables of the packing agent, five designs, Vivado timer.

  pk_t3.py full VARIANT [CONTROL]   full import (nextpnr's own routes): variant and control against cb_all2's own
                                    routing on the same seed, and variant against control
  pk_t3.py exact VARIANT...         exact import: variant against cb_all2 on the same seed
  PK_MODE=xr|xf (PK_XF=1 = xf): read the xr_ / xf_ imports on both sides (docs/wip/exact-import-fix.md)
"""
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
DESIGNS = {"rv_soc": (5, "ua_dxy", ""), "bram": (5, "ua_dxy", ""), "rv_big": (5, "ua_dxy", ""),
           "rv_mul": (5, "ua_dxy", "_dq"), "hft_tick": (4, "cb_all2", "")}
SEEDS = (1, 2, 3)
MODE = os.environ.get("PK_MODE") or ("xf" if os.environ.get("PK_XF") == "1" else "plain")
if MODE not in ("plain", "xf", "xr"):
    sys.exit(f"pk_t3.py: PK_MODE={MODE!r}, expected plain, xf or xr")
XF = "" if MODE == "plain" else MODE + "_"


SAME = Path(__file__).resolve().parent.parent / "build" / "pk" / "same_as_base.txt"
SAME_SET = set(SAME.read_text().split()) if SAME.exists() else set()


def import_ok(name):
    st = OUT / name / "status.txt"
    return st.exists() and st.read_text().split("\n", 1)[0].strip() == "rc 0"


def fmax(name, period):
    f = OUT / name / "slack.txt"
    exact_mode.seen(OUT / name)
    if not f.exists() or not import_ok(name):
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (period - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def name(d, v, s, full):
    period, base, dq = DESIGNS[d]
    if v == "base":
        v = base
    return f"{XF}{d}_p{period}_{v}{dq}_s{s}{'_full' if full else ''}_exact", period


def stat(ps):
    if not ps:
        return "-"
    m = sum(ps) / len(ps)
    sd = math.sqrt(sum((p - m) ** 2 for p in ps) / (len(ps) - 1)) if len(ps) > 1 else 0
    t = m / (sd / math.sqrt(len(ps))) if sd else 0
    return f"{m:+.1f} % (t {t:.1f}, n {len(ps)})"


def pct(a, b):
    return 100 * (a / b - 1) if a and b else None


def cell(xs):
    return " ".join("-" if x is None else f"{x:+.1f}" for x in xs)


def full(variant, control=None):
    cols = [f"{variant} vs cb_all2"] + ([f"{control} vs cb_all2", f"{variant} vs {control}"] if control else [])
    print("| design | cb_all2 full MHz (s1 s2 s3) | " + " | ".join(cols) + " |")
    print("|---" * (2 + len(cols)) + "|")
    allp = [[] for _ in cols]
    for d in DESIGNS:
        b, v, c = [], [], []
        for s in SEEDS:
            n, per = name(d, "base", s, True)
            b.append(fmax(n, per))
            vn = name(d, variant, s, True)[0]
            if vn in SAME_SET:
                b[-1] = b[-1] or 1.0
                v.append(b[-1])
            else:
                v.append(fmax(vn, per))
            c.append(fmax(name(d, control, s, True)[0], per) if control else None)
        rows = [[pct(x, y) for x, y in zip(v, b)]]
        if control:
            rows += [[pct(x, y) for x, y in zip(c, b)], [pct(x, y) for x, y in zip(v, c)]]
        for i, r in enumerate(rows):
            allp[i] += [x for x in r if x is not None]
        print(f"| {d} | " + " ".join("-" if x is None else ("(=)" if x == 1.0 else f"{x:.1f}") for x in b) + " | " + " | ".join(cell(r) for r in rows) + " |")
    print("| mean | | " + " | ".join(stat(p) for p in allp) + " |")


def exact(variants):
    print("| variant | " + " | ".join(DESIGNS) + " | mean |")
    print("|---" * (len(DESIGNS) + 2) + "|")
    for v in variants:
        allp, cells = [], []
        for d in DESIGNS:
            r = []
            for s in SEEDS:
                n, per = name(d, "base", s, False)
                r.append(pct(fmax(name(d, v, s, False)[0], per), fmax(n, per)))
            allp += [x for x in r if x is not None]
            cells.append(cell(r))
        print(f"| {v} | " + " | ".join(cells) + f" | {stat(allp)} |")


if __name__ == "__main__":
    if sys.argv[1] == "full":
        full(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        exact(sys.argv[2:])
