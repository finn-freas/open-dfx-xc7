"""Task B tables (docs/wip/cal2-release.md): exact import under Vivado's timer, paired on the seed, with a validity
exclusion (refused placements differ from the control's by more than LIM) and the syn2 vrefs for the full stack.
usage: python3 flow/tableB.py VARIANT:CTL ...   (sk_full on hft_tick = sk_cr: the auto netlist is the default)
MHz table: python3 flow/tableB.py --mhz VARIANT ...
--maxref N: also exclude a pair when either side has more than N refused placements (rv_big s1 / s3: 17-20)."""
import math
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
DES = ["rv_soc", "bram", "rv_big", "rv_mul", "hft_tick"]
LIM = 5
MAXREF = None
if "--maxref" in sys.argv:
    i = sys.argv.index("--maxref")
    MAXREF = int(sys.argv[i + 1])
    del sys.argv[i:i + 2]
VREF = {"rv_soc": "rv_soc_p5_vref_exact", "bram": "bram_p5_vref_exact", "rv_big": "rv_big_p5_vref_exact",
        "rv_mul": "rv_mul_p5_vref_dq_exact", "hft_tick": "hft_tick_p4_vref_exact"}
VREF_FULL = {"rv_soc": "rv_soc_p5_vref_syn2_exact", "bram": "bram_p5_vref_syn2_exact",
             "rv_big": "rv_big_p5_vref_sd_dq_syn2_exact", "rv_mul": "rv_mul_p5_vref_syn2_exact",
             "hft_tick": "hft_tick_p4_vref_exact"}


def per(d):
    return 4.0 if d == "hft_tick" else 5.0


def name(d, v, s):
    if d == "hft_tick" and v == "ua_dxy":
        v = "cb_all2"
    if d == "hft_tick" and v == "sk_full":
        v = "sk_cr"
    dq = "_dq" if d == "rv_mul" else ""
    return f"{d}_p{per(d):g}_{v}{dq}_s{s}_exact"


def fmax(n, p):
    f = OUT / n / "slack.txt"
    exact_mode.seen(OUT / n)
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (p - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def refused(n):
    f = OUT / n / "place_log.txt"
    if not f.exists():
        return None
    return sum(int(x) for x in re.findall(r"failed ([0-9]+)", f.read_text()))


def tstat(xs):
    n = len(xs)
    if n < 2:
        return (xs[0] if xs else 0.0), 0.0, 0.0
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m, sd, (m / (sd / math.sqrt(n)) if sd else 0.0)


def mhz(vs):
    print("| design | " + " | ".join(f"{v} s1 / s2 / s3 (refused)" for v in vs) + " | vref | vref syn2 |")
    print("|---" * (len(vs) + 3) + "|")
    for d in DES:
        cells = []
        for v in vs:
            fs = [fmax(name(d, v, s), per(d)) for s in (1, 2, 3)]
            rs = [refused(name(d, v, s)) for s in (1, 2, 3)]
            cells.append(" / ".join("-" if f is None else f"{f:.2f}" for f in fs) + " ("
                         + "/".join("-" if r is None else str(r) for r in rs) + ")")
        r1, r2 = fmax(VREF[d], per(d)), fmax(VREF_FULL[d], per(d))
        print(f"| {d} | " + " | ".join(cells) + f" | {r1:.2f} | {r2:.2f} |")


def cmp(args):
    excl = []
    print("| comparison | " + " | ".join(DES) + " | mean % (sd, t, n) valid pairs | seed means (valid) "
          "| mean all pairs (t, n) | share of vref |")
    print("|---" * (len(DES) + 5) + "|")
    for arg in args:
        v, c = arg.split(":")
        allp, valid, cells, dm, share = [], [], [], [], []
        for d in DES:
            xs, got = [], []
            for s in (1, 2, 3):
                nv, nc = name(d, v, s), name(d, c, s)
                f, b = fmax(nv, per(d)), fmax(nc, per(d))
                if not (f and b):
                    xs.append("-")
                    continue
                p = 100 * (f / b - 1)
                allp.append(p)
                rv, rc = refused(nv), refused(nc)
                if rv is None or rc is None or abs(rv - rc) > LIM or (MAXREF is not None and max(rv, rc) > MAXREF):
                    excl.append(f"{v} vs {c} {d} s{s}: refused {rv} vs {rc} ({p:+.1f} %)")
                    xs.append(f"({p:+.1f})")
                else:
                    valid.append(p)
                    got.append(p)
                    xs.append(f"{p:+.1f}")
            cells.append(" ".join(xs))
            dm.append(f"{sum(got) / len(got):+.1f}" if got else "-")
            r = fmax((VREF_FULL if v == "sk_full" else VREF)[d], per(d))
            allf = [x for x in (fmax(name(d, v, s), per(d)) for s in (1, 2, 3)) if x]
            share.append(f"{100 * sum(allf) / len(allf) / r:.0f}" if allf and r else "-")
        m, sd, t = tstat(valid)
        ma, _, ta = tstat(allp)
        print(f"| {v} vs {c} | " + " | ".join(cells) + f" | {m:+.2f} ({sd:.1f}, {t:.2f}, {len(valid)}) | "
              f"{' / '.join(dm)} | {ma:+.2f} ({ta:.2f}, {len(allp)}) | {' / '.join(share)} % |")
    print()
    for e in excl:
        print("excluded:", e)


if __name__ == "__main__":
    if sys.argv[1] == "--mhz":
        mhz(sys.argv[2:])
    else:
        cmp(sys.argv[1:])
