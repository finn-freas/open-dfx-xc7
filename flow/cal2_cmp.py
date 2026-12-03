"""Tables of docs/wip/cal2-qor.md: Vivado-timed exact imports (Vivado routes and times our placement) of cal2-built
variants against cb_all2 on the same seed, and nextpnr's own Fmax (the timer the build ran with) against Vivado's.

  cal2_cmp.py VARIANT... [--ctl ua_dxy] [--seeds 1 2 3] [--agree]

Control: the ua_dxy exact imports (= cb_all2 arguments) for rv_soc / bram / rv_big / rv_mul (_dq), cb_all2 for
hft_tick (4 ns). --ctl cb2_cdi pairs with the release-timing chipdb's builds instead (no hft_tick runs there).
Share of Vivado = variant mean Fmax / Vivado placing the same netlist itself (vref exact import, LUT pins locked by
our export in the variant, i.e. the pin-locked form).
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

ROOT = Path(__file__).resolve().parent.parent
OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
QOR = ROOT / "build/qor/oxc7"
DESIGNS = ["rv_soc", "bram", "rv_big", "rv_mul", "hft_tick"]
PERIOD = {"hft_tick": 4.0}
VREF = {"rv_soc": "rv_soc_p5_vref_exact", "bram": "bram_p5_vref_exact", "rv_big": "rv_big_p5_vref_exact",
        "rv_mul": "rv_mul_p5_vref_dq_exact", "hft_tick": "hft_tick_p4_vref_exact"}


def per(d):
    return PERIOD.get(d, 5.0)


def vfmax(name, period):
    f = OUT / name / "slack.txt"
    exact_mode.seen(OUT / name)
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (period - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def vname(d, v):
    if d == "hft_tick" and v == "ua_dxy":
        v = "cb_all2"
    return v + ("_dq" if d == "rv_mul" else "")


def exact(d, v, s):
    return f"{d}_p{per(d):g}_{vname(d, v)}_s{s}_exact"


def nfmax(d, v, s):
    st = QOR / vname(d, v) / f"{d}_p{per(d):g}" / f"s{s}" / "status.json"
    if not st.exists():
        return None
    return json.loads(st.read_text()).get("result", {}).get("fmax")


def tstat(xs):
    n = len(xs)
    if n < 2:
        return (xs[0] if xs else 0.0), 0.0, 0.0
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m, sd, (m / (sd / math.sqrt(n)) if sd else 0.0)


def ranks(xs):
    o = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and xs[o[j + 1]] == xs[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2.0
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    if n < 3:
        return float("nan")
    ma, mb = sum(a) / n, sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((x - mb) ** 2 for x in b))
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else float("nan")


def spearman(a, b):
    return pearson(ranks(a), ranks(b))


def qor(variants, ctl, seeds):
    print(f"| variant | " + " | ".join(DESIGNS) + " | mean % (sd, t, n) | design means | share of vref (pin-locked) |")
    print("|---" * (len(DESIGNS) + 4) + "|")
    for v in variants:
        ps, cells, dm, share = [], [], [], []
        for d in DESIGNS:
            x, fs = [], []
            for s in seeds:
                f, b = vfmax(exact(d, v, s), per(d)), vfmax(exact(d, ctl, s), per(d))
                if f and b:
                    x.append(100 * (f / b - 1))
                    fs.append(f)
                else:
                    x.append(None)
            got = [p for p in x if p is not None]
            ps += got
            cells.append(" / ".join("-" if p is None else f"{p:+.1f}" for p in x))
            dm.append(f"{sum(got) / len(got):+.1f}" if got else "-")
            r = vfmax(VREF[d], per(d))
            share.append(f"{100 * sum(fs) / len(fs) / r:.0f}" if fs and r else "-")
        m, sd, t = tstat(ps)
        print(f"| {v} vs {ctl} | " + " | ".join(cells) + f" | {m:+.2f} ({sd:.1f}, {t:.2f}, {len(ps)}) | "
              f"{' / '.join(dm)} | {' / '.join(share)} % |")
    print()
    print("| design | " + " | ".join(f"{v} MHz s{s}" for v in [ctl] + variants for s in seeds) + " | vref MHz |")
    print("|---" * (1 + len(seeds) * (1 + len(variants)) + 1) + "|")
    for d in DESIGNS:
        row = [vfmax(exact(d, v, s), per(d)) for v in [ctl] + variants for s in seeds]
        r = vfmax(VREF[d], per(d))
        print(f"| {d} | " + " | ".join("-" if x is None else f"{x:.2f}" for x in row) + f" | {r:.2f} |")


def agree(variants, seeds):
    print("| run | nextpnr Fmax (own build, own timer) | Vivado exact-import Fmax | ours / Vivado |")
    print("|---|---|---|---|")
    pool_n, pool_v, per_d = [], [], {}
    for v in variants:
        for d in DESIGNS:
            for s in seeds:
                n, x = nfmax(d, v, s), vfmax(exact(d, v, s), per(d))
                if n is None or x is None:
                    continue
                print(f"| {d} {vname(d, v)} s{s} | {n:.2f} | {x:.2f} | {n / x:.3f} |")
                per_d.setdefault(d, []).append((n, x))
    print()
    print("| design | runs | ours / Vivado mean (min..max) | Spearman | Pearson |")
    print("|---|---|---|---|---|")
    for d, rows in per_d.items():
        n = [a for a, _ in rows]
        x = [b for _, b in rows]
        q = [a / b for a, b in rows]
        mn, mx = sum(n) / len(n), sum(x) / len(x)
        pool_n += [a / mn for a in n]
        pool_v += [b / mx for b in x]
        print(f"| {d} | {len(rows)} | {sum(q) / len(q):.3f} ({min(q):.3f}..{max(q):.3f}) | {spearman(n, x):.2f} | {pearson(n, x):.2f} |")
    print(f"| pooled (each design normalised to its mean) | {len(pool_n)} | | {spearman(pool_n, pool_v):.2f} | "
          f"{pearson(pool_n, pool_v):.2f} |")


def ctl_cal2(d, s):
    """nextpnr's Fmax of the control build re-timed with the cal2 chipdb on its own placement and routing
    (flow/cal2_estfit.py replay ctl ...)."""
    cv = "cb_all2" if d == "hft_tick" else vname(d, "ua_dxy")
    f = ROOT / "build/cal2q/replay/ctl" / f"{d}_p{per(d):g}_{cv}_s{s}" / "done.json"
    return max(json.loads(f.read_text())["fmax"].values()) if f.exists() else None


def npr(variants, seeds):
    """Same comparison as qor() on nextpnr's own cal2 timer: variant build (own report) against the control build
    re-timed with cal2, next to Vivado's % on the same pair."""
    print("| variant | design | per seed: nextpnr cal2 timer % / Vivado exact % | nextpnr mean | Vivado mean |")
    print("|---|---|---|---|---|")
    for v in variants:
        alln, allv, pn, pv = [], [], [], []
        for d in DESIGNS:
            cells, dn, dv = [], [], []
            for s in seeds:
                a, b = nfmax(d, v, s), ctl_cal2(d, s)
                x, y = vfmax(exact(d, v, s), per(d)), vfmax(exact(d, "ua_dxy", s), per(d))
                n_ = 100 * (a / b - 1) if a and b else None
                v_ = 100 * (x / y - 1) if x and y else None
                cells.append(("-" if n_ is None else f"{n_:+.1f}") + " / " + ("-" if v_ is None else f"{v_:+.1f}"))
                if n_ is not None:
                    dn.append(n_)
                if v_ is not None:
                    dv.append(v_)
                if n_ is not None and v_ is not None:
                    pn.append(n_)
                    pv.append(v_)
            alln += dn
            allv += dv
            f = lambda xs: f"{sum(xs) / len(xs):+.1f}" if xs else "-"
            print(f"| {v} | {d} | {' ; '.join(cells)} | {f(dn)} | {f(dv)} |")
        mn, sdn, tn = tstat(alln)
        mv, sdv, tv = tstat(allv)
        print(f"| {v} | all | paired runs {len(pn)}: Spearman of the two % columns {spearman(pn, pv):.2f}, Pearson "
              f"{pearson(pn, pv):.2f} | {mn:+.2f} (t {tn:.2f}, n {len(alln)}) | {mv:+.2f} (t {tv:.2f}, n {len(allv)}) |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--ctl", default="ua_dxy")
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--agree", action="store_true")
    ap.add_argument("--npr", action="store_true", help="the same pairs on nextpnr's own cal2 timer")
    a = ap.parse_args()
    if a.npr:
        npr(a.variants, a.seeds)
    elif a.agree:
        agree(a.variants, a.seeds)
    else:
        qor(a.variants, a.ctl, a.seeds)


main()
