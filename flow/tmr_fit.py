"""Timer accuracy, step 2: fit additive corrections to nextpnr's routed net delays against Vivado's per-sink net
delays (get_net_delays SLOW_MAX) on arcs that Vivado timed on OUR pips (accepted nets of a full import), in terms the
chipdb generator can express: one constant per pip class (regex on a tile pip's destination wire), one per physical
LUT pin (permutation pip), one for the stub site pips. Fit on some designs, report on others.

  tmr_fit.py TAG --train ROOT:NAME ... --test ROOT:NAME ... [--out MODEL.json] [--drop CLASS,...]

Model JSON: {"classes": [[name, regex], ...], "add": {class: ps}, "pin": {"A1": ps, ...}, "site": ps per stub site pip,
"cell": {...}} - "cell" is filled by hand / flow/tmr_vcells.py (LUT, setup) and read by flow/tmr_model.py."""
import argparse, json, re, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T
import tmr_cmp as C

CLASSES = [
    ["single", r"^(NN|SS|EE|WW|NE|NW|SE|SW|NL|NR|SL|SR|EL|ER|WL|WR)1BEG"],
    ["double", r"^(NN|SS|EE|WW|NE|NW|SE|SW)2BEG"],
    ["quad", r"^(NN|SS|EE|WW|NE|NW|SE|SW)4BEG"],
    ["hex", r"^(NN|SS|EE|WW|NE|NW|SE|SW)6BEG"],
    ["long", r"^(LH|LV|LVB)(_L)?\d+$"],
    ["bounce", r"^(BYP_ALT|FAN_ALT|BYP_BOUNCE|FAN_BOUNCE|GFAN)"],
    ["imux", r"^IMUX(_L)?\d+$"],
    ["byp", r"^BYP(_L)?\d+$"],
    ["ctrl", r"^(FAN(_L)?\d+|CTRL(_L)?\d+)$"],
    ["hard_out", r"^(BRAM|DSP|INT_INTERFACE|IO_INT_INTERFACE|BRAM_INT_INTERFACE)_.*LOGIC_OUTS"],
    ["bram_in", r"^BRAM_"],
    ["out_q", r"^CLBL[LM]_LOGIC_OUTS[0-7]$"],
    ["out_direct", r"^CLBL[LM]_LOGIC_OUTS(8|9|1[0-5])$"],
    ["out_mux", r"^CLBL[LM]_LOGIC_OUTS(1[6-9]|2[0-3])$"],
    ["cout", r"^CLBL[LM]_(L|LL|M)_COUT_N$"],
    ["clb_ce", r"^CLBL[LM]_(L|LL|M)_CE$"],
    ["clb_sr", r"^CLBL[LM]_(L|LL|M)_SR$"],
    ["clb_x", r"^CLBL[LM]_(L|LL|M)_[A-D]X$"],
    ["clb_we", r"^CLBL[LM]_(L|LL|M)_WE$"],
    ["clb_lut", r"^CLBL[LM]_(L|LL|M)_[A-D][1-6]$"],
]
CRE = [(n, re.compile(p)) for n, p in CLASSES]


def pip_class(dst):
    for n, r in CRE:
        if r.match(dst):
            return n
    return None


LOAD = False


def features(a):
    """Counter of fit features for an Arc: tile-pip classes, the physical LUT pin, stub site pips; with --load also
    the other pips of the net on each wire of the path (tap_<class of the pip driving the wire>)."""
    f = Counter()
    dsts = [name.split("/", 1)[1].partition("/")[0] for name, _, _ in a.pips]
    for i, ((name, intr, tot), br) in enumerate(zip(a.pips, a.branch)):
        dst, _, src = name.split("/", 1)[1].partition("/")
        if LOAD and "." not in dst and "." not in src and br:
            up = pip_class(dsts[i + 1]) if i + 1 < len(dsts) and "." not in dsts[i + 1] else None
            f["tap_" + (up or "x")] += br
        if "." in dst or "." in src:
            if a.phys and T.LUTPIN.match(src):
                f["pin_" + a.phys] += 1
            else:
                f["site"] += 1
            continue
        c = pip_class(dst)
        if c:
            f[c] += 1
        else:
            f["unclassed"] += 1
    return f


def load(tag, spec):
    root, name = spec.split(":")
    d = T.Design(tag, T.exact_name(name))
    v = T.Viv(root, name, d)
    rows = []
    if not v.ok:
        print("no Vivado result", spec)
        return rows
    for pin, vd in v.net.items():
        k = d.pinmap.get(pin)
        a = d.arcs.get(k) if k else None
        if a is None or a.ovr or a.site_only or not v.ours(pin, a):
            continue
        if k[0] in d.clkports and k[1] in d.clkports[k[0]]:
            continue
        rows.append((vd - a.total, features(a), C.sink_kind(a, k), C.out_kind(a), name, a.total, vd, k, a))
    return rows


def report(title, rows, model):
    import tmr_model
    nd = tmr_model.callbacks(model, None)[0]
    e0 = [r[5] - r[6] for r in rows]
    e1 = [nd(r[7], r[8]) - r[6] for r in rows]
    mae = lambda e: statistics.mean(abs(x) for x in e)
    print(f"{title}: n {len(rows)}  ours - Vivado before: mean {statistics.mean(e0):+.0f} sd {statistics.pstdev(e0):.0f} MAE {mae(e0):.0f}"
          f"  after: mean {statistics.mean(e1):+.0f} sd {statistics.pstdev(e1):.0f} MAE {mae(e1):.0f}"
          f"  ours faster than Vivado: {100 * sum(1 for x in e0 if x < 0) / len(e0):.0f} % -> {100 * sum(1 for x in e1 if x < 0) / len(e1):.0f} %"
          f" (by more than 100 ps: {100 * sum(1 for x in e1 if x < -100) / len(e1):.1f} %)")
    return e0, e1


def to_model(w, train, margin=0):
    return {"classes": CLASSES, "add": {k: round(v, 1) for k, v in w.items() if not k.startswith("pin_") and k not in ("site", "unclassed")},
            "pin": {k[4:]: round(v, 1) for k, v in w.items() if k.startswith("pin_")}, "train": train, "cell": {"margin": margin}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--test", nargs="*", default=[])
    ap.add_argument("--out")
    ap.add_argument("--drop", default="")
    ap.add_argument("--by", action="store_true")
    ap.add_argument("--load", action="store_true", help="also fit tap-load terms (evaluation only, not in the chipdb)")
    ap.add_argument("--margin", type=float, default=0.0, help="ps added to every routed arc after the fit (pessimism guard)")
    a = ap.parse_args()
    drop = set(a.drop.split(",")) - {""}
    global LOAD
    LOAD = a.load
    tr = [r for s in a.train for r in load(a.tag, s)]
    te = {s: load(a.tag, s) for s in a.test}
    cnt = Counter()
    for r in tr:
        cnt.update(r[1])
    feats = sorted(k for k in cnt if cnt[k] >= 30 and k not in drop)
    lb = {}
    for r in tr:
        a_ = r[8]
        for name, intr, tot in a_.pips:
            dst, _, src = name.split("/", 1)[1].partition("/")
            if "." in dst or "." in src:
                k = "pin_" + a_.phys if (a_.phys and T.LUTPIN.match(src)) else "site"
            else:
                k = pip_class(dst) or "unclassed"
            lb[k] = max(lb.get(k, -1e9), -intr) if k in lb else -intr
    fixed = {}
    y0 = [r[0] for r in tr]
    for _ in range(len(feats)):
        free = [k for k in feats if k not in fixed]
        X = [[r[1].get(k, 0) for k in free] for r in tr]
        y = [yy - sum(fixed[k] * r[1].get(k, 0) for k in fixed) for r, yy in zip(tr, y0)]
        w = dict(zip(free, T.lstsq(X, y, ridge=1.0)))
        bad = [(w[k] - lb[k], k) for k in free if k in lb and not k.startswith("tap_") and w[k] < lb[k] - 0.05]
        if not bad:
            break
        k = min(bad)[1]
        fixed[k] = lb[k]
    w.update(fixed)
    if fixed:
        print("held at their lower bound (pip delay 0):", {k: round(v, 1) for k, v in fixed.items()})
    print("fitted adds (ps; Vivado - ours per pip of the class), pips in the training arcs:")
    for k in feats:
        print(f"  {k:12s} {w[k]:+7.1f}   n {cnt[k]}")
    print("not fitted:", {k: cnt[k] for k in cnt if k not in feats})
    model = to_model(w, a.train, a.margin)
    if a.out and Path(a.out).exists():
        model["cell"].update({k: v for k, v in json.loads(Path(a.out).read_text()).get("cell", {}).items() if k != "margin"})
    report("train", tr, model)
    for s, rows in te.items():
        if rows:
            report("test " + s.split(":")[1].replace("_full_exact", "").replace("_tmrf_exact", ""), rows, model)
    allte = [r for rows in te.values() for r in rows]
    if allte:
        e0, e1 = report("test pooled", allte, model)
        if a.by:
            for idx, nm in ((2, "sink"), (3, "driver output")):
                g = defaultdict(lambda: ([], []))
                for r, x0, x1 in zip(allte, e0, e1):
                    g[r[idx]][0].append(x0)
                    g[r[idx]][1].append(x1)
                print(f"  test pooled by {nm}: before -> after (mean, sd)")
                for k in sorted(g):
                    if len(g[k][0]) >= 30:
                        print(f"    {k:14s} n {len(g[k][0]):6d}  {statistics.mean(g[k][0]):+5.0f} sd {statistics.pstdev(g[k][0]):4.0f}  ->  {statistics.mean(g[k][1]):+5.0f} sd {statistics.pstdev(g[k][1]):4.0f}")
    if a.out:
        Path(a.out).write_text(json.dumps(model, indent=1) + chr(10))


if __name__ == "__main__":
    main()
