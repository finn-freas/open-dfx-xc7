"""% Fmax of variants against cb_all2 (= ua_dxy runs) on the same seed, Vivado timer, exact import; nfree = the same
with pk_mix's pin-lock-free hybrid as the variant. usage: cmp.py VARIANT... (e.g. pk_pc600 pk_xa5 nfree)"""
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
DESIGNS = ["rv_soc", "bram", "rv_big", "rv_mul"]
VREF = {"rv_soc": 148.8, "bram": 164.1, "rv_big": 110.9, "rv_mul": 159.2}


def fmax(name):
    f = OUT / name / "slack.txt"
    exact_mode.seen(OUT / name)
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (5.0 - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def name(d, v, s):
    if v in ("nfree", "vpNg", "npVg", "nloc", "vpSg", "npN2g", "vpins", "sortn", "sortv"):
        return f"{d}_p5_pk{v}_s{s}_exact"
    return f"{d}_p5_{v}{'_dq' if d == 'rv_mul' else ''}_s{s}_exact"


print("| variant | " + " | ".join(DESIGNS) + " | mean (t, n) | share of Vivado |")
print("|---" * (len(DESIGNS) + 3) + "|")
for v in sys.argv[1:]:
    ps, cells, share = [], [], []
    for d in DESIGNS:
        x, fs = [], []
        for s in (1, 2, 3):
            f, b = fmax(name(d, v, s)), fmax(name(d, "ua_dxy", s))
            if f and b:
                x.append(100 * (f / b - 1))
                fs.append(f)
        ps += x
        cells.append(" ".join(f"{p:+.1f}" for p in x) if x else "-")
        share.append(f"{100 * sum(fs) / len(fs) / VREF[d]:.0f}" if fs else "-")
    m = sum(ps) / len(ps) if ps else 0
    sd = math.sqrt(sum((p - m) ** 2 for p in ps) / (len(ps) - 1)) if len(ps) > 2 else 0
    t = m / (sd / math.sqrt(len(ps))) if sd else 0
    print(f"| {v} | " + " | ".join(cells) + f" | {m:+.1f} ({t:.1f}, {len(ps)}) | {'/'.join(share)} % |")
