"""Vivado-timed results of the retiming experiments (docs/wip/retiming.md): exact imports, Fmax excl. ICAPE2.

  retime_table.py

Per design and seed: the release default (sk_crp, the control), the replay of its placement with the unchanged
netlist (rt_c1f / rt_ctlf: what the retimed replay is paired with), the retimed replay, and the two flows built
from them: "ungated" (every selected move kept) and "gated" (a pass kept only when nextpnr's routed worst slack
improved over the replay control; otherwise the build stays the sk_crp build). A run without legal moves is the
sk_crp build itself in both flows.
"""
import json
import math
import re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
ROOT = Path(__file__).resolve().parent.parent
DES = ["rv_soc", "bram", "rv_big", "rv_mul", "hft_tick"]

RUNS = {
    ("rv_soc", 1): ("rt_ctlf", "rt_m14f", -3821, -2962, 14),
    ("rv_soc", 2): ("rt_c1f", "rt_p1f", -3233, -3173, 7),
    ("rv_soc", 3): ("rt_c1f", "rt_p1f", -2997, -3131, 16),
    ("rv_mul", 1): ("rt_c1f", "rt_p1g", -3223, -3432, 9),
    ("rv_big", 3): ("rt_c1f", "rt_p1g", -5380, -5359, 1),
    ("hft_tick", 1): ("rt_c1f", "rt_p1u", -5684, -5988, 2),
}


def name(d, v, s):
    per = 4 if d == "hft_tick" else 5
    return f"{d}_p{per}_{v}{'_dq' if d == 'rv_mul' else ''}_s{s}_exact"


def mhz(n, d):
    f = W / n / "slack.txt"
    exact_mode.seen(W / n)
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    per = 4.0 if d == "hft_tick" else 5.0
    return 1000.0 / (per - float(kv["wns_noicap"]))


def failed(n):
    f = W / n / "place_log.txt"
    if not f.exists():
        return None
    m = re.search(r"failed (\d+)", f.read_text())
    return int(m.group(1)) if m else None


def tstat(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0
    t = m / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return m, sd, t, n


def main():
    print("| design s | moves | sk_crp MHz | replay control | retimed replay | retimed vs control | failed N (sk_crp / ctl / rt) | nextpnr routed WNS ctl -> rt (ps) | gate |")
    print("|---|---|---|---|---|---|---|---|---|")
    ung, gat, bnd, pair = {}, {}, {}, []
    for s in (1, 2, 3):
        for d in DES:
            base = mhz(name(d, "sk_crp", s), d)
            r = RUNS.get((d, s))
            if r is None:
                ung[(d, s)] = gat[(d, s)] = bnd[(d, s)] = (base, base)
                print(f"| {d} s{s} | 0 | {base:.2f} | - | - | - | {failed(name(d, 'sk_crp', s))} | - | - |")
                continue
            c = mhz(name(d, r[0], s), d)
            t = mhz(name(d, r[1], s), d)
            acc = r[3] > r[2]
            ung[(d, s)] = (base, t)
            gat[(d, s)] = (base, t if acc else base)
            sj = ROOT / f"build/rt/scan/{d}_s{s}.json"
            bound = json.loads(sj.read_text())["summary"]["fmax_bound_pct"] if sj.exists() else 0
            bnd[(d, s)] = (base, t if bound > 0 else base)
            if c and t:
                pair.append(100 * (t / c - 1))
            fs = "%s / %s / %s" % (failed(name(d, "sk_crp", s)), failed(name(d, r[0], s)), failed(name(d, r[1], s)))
            print(f"| {d} s{s} | {r[4]} | {base:.2f} | {c and '%.2f' % c} | {t and '%.2f' % t} | "
                  f"{'%+.1f %%' % (100 * (t / c - 1)) if c and t else '-'} | {fs} | {r[2]} -> {r[3]} | {'keep' if acc else 'reject'} |")
    print()
    for label, res in (("ungated", ung), ("gated on nextpnr routed WNS", gat),
                       ("gated on the worst endpoint being movable (bound > 0; post hoc)", bnd)):
        xs = [100 * (b[1] / b[0] - 1) for b in res.values() if b[0] and b[1]]
        m, sd, t, n = tstat(xs)
        dm = {d: sum(100 * (res[(d, s)][1] / res[(d, s)][0] - 1) for s in (1, 2, 3) if res[(d, s)][1]) / 3 for d in DES}
        print(f"{label} vs sk_crp: mean {m:+.2f} %, sd {sd:.2f}, t {t:.2f}, n {n}; design means " +
              ", ".join(f"{d} {v:+.2f}" for d, v in dm.items()))
    if pair:
        m, sd, t, n = tstat(pair)
        print(f"retimed replay vs replay control (runs with moves): mean {m:+.2f} %, sd {sd:.2f}, t {t:.2f}, n {n}")


if __name__ == "__main__":
    main()
