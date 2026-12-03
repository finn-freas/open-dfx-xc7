"""Timer accuracy, step 3: path-level and Fmax error of nextpnr's timer against Vivado's on the same routed design,
without and with a correction model (flow/tmr_model.py), on identical routes.

  tmr_eval.py [--model M.json] [-k 50] TAG:ROOT:NAME ...

Per design: Fmax ours / Vivado; over Vivado's K worst paths whose every net is on our pips ("clean" paths; with an
old full import the others carry Vivado estimates): ours along the same pins - Vivado, and our worst arrival at the
path's endpoint - Vivado (what a slack report would show). ps; positive = we are pessimistic."""
import argparse, json, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T
import tmr_cmp as C


def line(v):
    if not v:
        return "n 0"
    a = sorted(v)
    q = lambda f: a[int(f * (len(a) - 1))]
    return (f"n {len(v)} mean {statistics.mean(v):+.0f} sd {statistics.pstdev(v):.0f} MAE {statistics.mean(abs(x) for x in v):.0f} "
            f"min {a[0]:+.0f} p10 {q(0.1):+.0f} med {q(0.5):+.0f}; ours faster {100 * sum(1 for x in v if x < 0) / len(v):.0f} % "
            f"(mean of those {statistics.mean([x for x in v if x < 0] or [0]):+.0f})")


def our_paths(tag, root, name, k, model):
    """Net delay error along OUR K worst endpoints' critical paths (ours - Vivado's per-sink net delay, summed over
    the path's routed arcs), for the paths whose every routed arc Vivado timed on our pips. Needs no clean Vivado
    path, so it also works where Vivado's own worst paths run over nets it re-routed."""
    d = T.Design(tag, T.exact_name(name))
    v = T.Viv(root, name, d)
    if not v.ok:
        return None
    nd = None
    if model:
        import tmr_model
        nd = tmr_model.callbacks(model, d)[0]
    ndf = nd or (lambda kk, a: a.total)
    inv = {}
    for pin, kk in d.pinmap.items():
        if pin in v.net:
            inv.setdefault(kk, pin)
    ends = d.sta(net_delay=nd, skip=lambda i: "ICAP" in i.upper())
    out, tried = [], 0
    for e in sorted(ends, key=ends.get, reverse=True)[:k]:
        tried += 1
        err, n, ok = 0.0, 0, True
        for node in d.trace(e):
            a = d.arcs.get(node)
            if a is None or a.site_only or a.ovr:
                continue
            pin = inv.get(node)
            if pin is None or not v.ours(pin, a):
                ok = False
                break
            err += ndf(node, a) - v.net[pin]
            n += 1
        if ok and n:
            out.append((err, n))
    return tried, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("specs", nargs="+")
    ap.add_argument("--model")
    ap.add_argument("-k", type=int, default=50)
    ap.add_argument("--json")
    ap.add_argument("--ourpaths", type=int, default=0, help="also: net error along our own K worst endpoints' paths")
    a = ap.parse_args()
    model = json.loads(Path(a.model).read_text()) if a.model else None
    pa, pe, fm, out, dec = [], [], [], [], []
    print("| design | import | Fmax ours | Fmax Vivado | ours/Vivado | clean paths | along path: mean / sd / MAE | endpoint: mean / sd | ours faster (endpoint) | worst optimism |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for s in a.specs:
        tag, root, name = s.split(":")
        r = C.analyse(tag, root, name, a.k, model)
        if r is None:
            print(f"| {name} | no Vivado result |")
            continue
        P = [p for p in r["paths"] if p["nbad"] == 0]
        dec.append((name.replace("_full_exact", "").replace("_tmrf_exact", ""), P))
        al = [p["n_T"] - p["v_T"] for p in P]
        en = [p["n_end"] - p["v_T"] for p in P if p["n_end"] is not None]
        pa += al
        pe += en
        fo, fv = 1e6 / r["n_T"], 1e6 / r["v_T"]
        if r["completed"]:
            fm.append((fo, fv, name))
        short = name.replace("_full_exact", "").replace("_tmrf_exact", "")
        out.append({"name": name, "fmax_ours": fo, "fmax_vivado": fv, "completed": r["completed"], "along": al, "end": en})
        if al and en:
            print(f"| {short} | {'completed' if r['completed'] else 'old'} | {fo:.1f} | {fv:.1f} | {fo / fv:.3f} | {len(P)} | "
                  f"{statistics.mean(al):+.0f} / {statistics.pstdev(al):.0f} / {statistics.mean(abs(x) for x in al):.0f} | "
                  f"{statistics.mean(en):+.0f} / {statistics.pstdev(en):.0f} | {100 * sum(1 for x in en if x < 0) / len(en):.0f} % | {min(en):+.0f} |")
        else:
            print(f"| {short} | {'completed' if r['completed'] else 'old'} | {fo:.1f} | {fv:.1f} | {fo / fv:.3f} | 0 | | | | |")
    print()
    print("Decomposition on the clean paths (mean ps per path; nets against Vivado's per-sink net delays, cells = the rest of")
    print("Vivado's data path, which is how the two sum to the path: its report moves delay between a net and the next cell):")
    print("| design | paths | levels | total | routed nets | cells + site nets | setup + clock | share nets / cells / end |")
    print("|---|---|---|---|---|---|---|---|")
    tot = [0.0, 0.0, 0.0, 0.0, 0]
    for name, P in dec:
        if not P:
            continue
        m = lambda f: statistics.mean(f(p) for p in P)
        n, c, e = m(lambda p: p["d_net_ours"]), m(lambda p: p["d_logic"] - p["v_net_gap"]), m(lambda p: p["d_rest"])
        s = n + c + e
        for i, x in enumerate((n, c, e)):
            tot[i] += x * len(P)
        tot[4] += len(P)
        print(f"| {name} | {len(P)} | {m(lambda p: p['levels']):.1f} | {s:+.0f} | {n:+.0f} | {c:+.0f} | {e:+.0f} | "
              f"{100 * n / s:.0f} / {100 * c / s:.0f} / {100 * e / s:.0f} % |" if abs(s) > 1 else f"| {name} | {len(P)} | | {s:+.0f} | {n:+.0f} | {c:+.0f} | {e:+.0f} | |")
    if tot[4]:
        n, c, e = (tot[i] / tot[4] for i in range(3))
        s = n + c + e
        print(f"| pooled | {tot[4]} | | {s:+.0f} | {n:+.0f} | {c:+.0f} | {e:+.0f} | {100 * n / s:.0f} / {100 * c / s:.0f} / {100 * e / s:.0f} % |")
    print()
    print("pooled, along Vivado's path:", line(pa))
    print("pooled, our endpoint arrival:", line(pe))
    if fm:
        e = [100 * (o / v - 1) for o, v, _ in fm]
        print(f"Fmax on completed imports (n {len(fm)}): ours/Vivado - 1 mean {statistics.mean(e):+.1f} %, mean |error| {statistics.mean(abs(x) for x in e):.1f} %, "
              f"range {min(e):+.1f} .. {max(e):+.1f} %; ours above Vivado on {sum(1 for x in e if x > 0)}")
    if a.ourpaths:
        print()
        print(f"Net delay along OUR {a.ourpaths} worst endpoints' critical paths (paths with every routed arc on our pips), ours - Vivado:")
        print("| design | paths | routed arcs per path | per path mean / sd | per arc | ours faster |")
        print("|---|---|---|---|---|---|")
        allp = []
        for s in a.specs:
            tag, root, name = s.split(":")
            r = our_paths(tag, root, name, a.ourpaths, model)
            if not r or not r[1]:
                print(f"| {name} | 0 | | | | |")
                continue
            e = [x for x, _ in r[1]]
            n = statistics.mean(c for _, c in r[1])
            allp += e
            print(f"| {name.replace('_full_exact', '').replace('_tmrf_exact', '')} | {len(e)} of {r[0]} | {n:.1f} | {statistics.mean(e):+.0f} / {statistics.pstdev(e):.0f} | "
                  f"{statistics.mean(e) / n:+.0f} | {100 * sum(1 for x in e if x < 0) / len(e):.0f} % |")
        if allp:
            print("pooled:", line(allp))
    if a.json:
        Path(a.json).write_text(json.dumps(out))


main()
