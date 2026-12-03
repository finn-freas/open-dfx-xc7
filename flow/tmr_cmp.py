"""Timer accuracy, step 1: nextpnr's timer against Vivado's on the same placed and routed design, arc by arc and
path by path (docs/wip/timer-accuracy.md).

  tmr_cmp.py TAG ROOT NAME... [-k 50] [--json FILE] [--model FILE]

TAG = replay tag (build/tmr/replay/TAG/<name>_exact), ROOT = Vivado result root under the Windows build directory
(exact = old full import, rrt2 / tmr = completed full import), NAME = <design>_p<ns>_<variant>_s<seed>_full_exact.
--model applies a correction model (flow/tmr_model.py JSON) to nextpnr's arcs before comparing.
All delays in ps; error = ours - Vivado (positive = we are pessimistic)."""
import argparse, json, re, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T


def sink_kind(a, k):
    p = k[1]
    if re.fullmatch(r"A[1-6]", p):
        return "lut_" + p
    if p == "D":
        return "ff_D_x" if a.entry == "x" else ("ff_D_site" if a.site_only else "ff_D_other")
    if p in ("CE", "SR"):
        return "ff_" + p
    if re.fullmatch(r"S[0-3]|DI[0-3]|CYINIT|CIN", p):
        g = re.sub(r"\d", "", p)
        return "carry_" + g + ("_site" if a.site_only else "")
    if re.match(r"^(WA|WE|DI|A)\d*$", p) or p in ("WE", "CLK"):
        return "lutram"
    if re.match(r"^(ADDR|DI|WE|EN|RST|REG)", p):
        return "bram"
    return "other"


def out_kind(a):
    if a.out:
        return a.out
    if a.site_only:
        return "site"
    return "hard" if a.cls.get("hard") else "other"


def analyse(tag, root, name, k, model=None):
    en = T.exact_name(name)
    d = T.Design(tag, en)
    v = T.Viv(root, name, d)
    if not v.ok:
        return None
    nd = cd = ldl = sdl = None
    if model:
        import tmr_model
        nd, cd, ldl, sdl = tmr_model.callbacks(model, d)
    ends = d.sta(net_delay=nd, cell_delay=cd, launch_delay=ldl, setup_delay=sdl, skip=lambda i: "ICAP" in i.upper())
    ndf = nd or (lambda kk, a: a.total)
    cdf = cd or (lambda inst, a, b, dd: dd)
    ldf = ldl or (lambda inst, b, dd, clk: dd)
    sdf = sdl or (lambda inst, port, dd: dd)
    res = {"name": name, "period": d.period, "completed": v.completed, "bad_nets": len(v.bad_vnets),
           "check": v.check, "changed": len(v.changed)}
    worst = max(ends.values())
    res["n_T"] = worst
    res["v_T"] = d.period - v.wns
    rows = []
    for pin, vd in v.net.items():
        kk = d.pinmap.get(pin)
        a = d.arcs.get(kk) if kk else None
        if a is None or a.ovr:
            continue
        if kk[0] in d.clkports and kk[1] in d.clkports[kk[0]]:
            continue
        pin_ps = a.pips[0][1] if (a.phys and a.pips) else 0
        rows.append({"n": ndf(kk, a), "v": vd, "ours": v.ours(pin, a), "sink": sink_kind(a, kk), "out": out_kind(a),
                     "fo": a.fo, "cls": dict(a.cls), "hops": sum(a.cls.values()), "pin": pin_ps, "site": a.site_only})
    res["nets"] = rows
    prow = []
    miss = Counter()
    for p in v.paths[:k]:
        pins = p["pins"]
        pm = [d.pinmap.get(x) for x in pins]
        if any(x is None for x in pm):
            miss["pin"] += 1
            continue
        c0, q0 = pm[0]
        la = [dd for (inst, b, dd, clk) in d.launch if inst == c0 and b == q0]
        if not la:
            miss["launch"] += 1
            continue
        n_logic = max(ldf(c0, q0, dd, clk) for (inst, b, dd, clk) in d.launch if inst == c0 and b == q0)
        n_net = n_pin = 0.0
        v_net_ours = v_net_bad = n_net_ours = n_net_bad = 0.0
        by_out = Counter()
        by_sink = Counter()
        nb = 0
        ok = True
        for i in range(len(pins) - 1):
            a, b = pm[i], pm[i + 1]
            if a[0] == b[0] and (a[0], a[1], b[1]) in d.iopath:
                n_logic += cdf(a[0], a[1], b[1], d.iopath[(a[0], a[1], b[1])])
                continue
            arc = d.arcs.get(b)
            if arc is None or (arc.dc, arc.dp) != a:
                miss["net_arc" if a[0] != b[0] else "cell_arc"] += 1
                ok = False
                break
            nv = ndf(b, arc)
            vv = v.net.get(pins[i + 1], 0.0)
            n_net += nv
            if arc.phys and arc.pips:
                n_pin += arc.pips[0][1]
            if not v.ours(pins[i + 1], arc):
                n_net_bad += nv
                v_net_bad += vv
                nb += 1
            else:
                n_net_ours += nv
                v_net_ours += vv
                by_out[out_kind(arc)] += nv - vv
                by_sink[sink_kind(arc, b)] += nv - vv
        if not ok:
            continue
        e = pm[-1]
        su = [s for (inst, port, clk), s in d.setup.items() if inst == e[0] and port == e[1]]
        if not su:
            miss["setup"] += 1
            continue
        n_setup = sdf(e[0], e[1], max(su))
        v_T = d.period - p["slack"]
        prow.append({"v_T": v_T, "n_T": n_logic + n_net + n_setup, "n_end": ends.get(e), "d_logic": n_logic - p["logic"],
                     "d_net": n_net - p["net"], "d_net_ours": n_net_ours - v_net_ours, "d_net_bad": n_net_bad - v_net_bad,
                     "n_pin": n_pin, "d_rest": n_setup - (v_T - p["logic"] - p["net"]), "nbad": nb,
                     "v_net_gap": p["net"] - v_net_ours - v_net_bad, "by_out": dict(by_out), "by_sink": dict(by_sink),
                     "levels": (len(pins) - 1) // 2})
    res["paths"] = prow
    res["miss"] = dict(miss)
    cells = []
    for p in v.detailed():
        st = p["steps"]
        for i, s in enumerate(st):
            if s[0] != "cell":
                continue
            ref, kind, vd, opin = s[1], s[2], s[3] * 1000, s[4]
            o = d.pinmap.get(opin)
            if not o:
                continue
            if i == 0:
                la = [ldf(inst, b, dd, clk) for (inst, b, dd, clk) in d.launch if (inst, b) == o]
                if la:
                    cells.append({"ref": ref, "kind": kind, "v": vd, "n": max(la), "drv": None, "phys": None})
                continue
            ipin = st[i - 1][4] if st[i - 1][0] == "net" else None
            ip = d.pinmap.get(ipin) if ipin else None
            if not ip or (ip[0], ip[1], o[1]) not in d.iopath:
                continue
            arc = d.arcs.get(ip)
            cells.append({"ref": ref, "kind": kind, "v": vd, "n": cdf(ip[0], ip[1], o[1], d.iopath[(ip[0], ip[1], o[1])]),
                          "drv": out_kind(arc) if arc else None, "phys": ip[1], "opin": o[1],
                          "site": arc.site_only if arc else None})
        if "setup" in p and st and st[-1][0] == "net":
            e = d.pinmap.get(st[-1][4])
            su = [s for (inst, port, clk), s in d.setup.items() if e and inst == e[0] and port == e[1]]
            if su:
                cells.append({"ref": p["setup"][0], "kind": p["setup"][1], "v": p["setup"][2] * 1000,
                              "n": sdf(e[0], e[1], max(su)), "drv": None, "phys": e[1]})
        res.setdefault("clock", []).append({"skew": p.get("skew"), "unc": p.get("unc"), "cpr": p.get("cpr")})
    res["cells"] = cells
    return res


def summary(res, verbose=True):
    P = res["paths"]
    if not P:
        print(res["name"], "no paths", res["miss"])
        return
    m = lambda key: statistics.mean(p[key] for p in P)
    print(f"## {res['name']} ({'completed' if res['completed'] else 'old'} import, {res['bad_nets']} nets not on our pips)")
    print(f"Fmax ours {1e6 / res['n_T']:.1f} Vivado {1e6 / res['v_T']:.1f} MHz (ours/Vivado {res['v_T'] / res['n_T']:.3f}); "
          f"worst path {res['n_T'] / 1000:.2f} vs {res['v_T'] / 1000:.2f} ns")
    print(f"worst {len(P)} Vivado paths, ours along the same pins, mean ps: total {m('n_T') - m('v_T'):+.0f} = logic {m('d_logic'):+.0f} "
          f"+ net {m('d_net'):+.0f} (on our pips {m('d_net_ours'):+.0f}, not on our pips {m('d_net_bad'):+.0f}, "
          f"Vivado path net minus per-sink sum {-m('v_net_gap'):+.0f}) + setup/clock {m('d_rest'):+.0f}; "
          f"LUT pin delay booked in our nets {m('n_pin'):.0f}; levels {m('levels'):.1f}; arcs not on our pips {m('nbad'):.2f}/path; skipped {res['miss']}")
    ne = [p["n_end"] - p["v_T"] for p in P if p["n_end"] is not None]
    print(f"endpoint arrival ours (worst path to the endpoint) - Vivado: {T.stat(ne)}; ours faster on {sum(1 for x in ne if x < 0)}/{len(ne)}")
    if not verbose:
        return
    for key in ("by_out", "by_sink"):
        c = Counter()
        for p in P:
            c.update(p[key])
        print(f"  net error on our pips per path {key}: " + ", ".join(f"{a} {b / len(P):+.0f}" for a, b in sorted(c.items(), key=lambda x: -abs(x[1]))))


def group_table(rows, key, title, minn=20):
    g = defaultdict(list)
    for r in rows:
        g[key(r)].append(r["n"] - r["v"])
    print(f"### {title}")
    for kk in sorted(g, key=lambda x: str(x)):
        if len(g[kk]) >= minn:
            print(f"  {str(kk):22s} {T.stat(g[kk])}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("root")
    ap.add_argument("names", nargs="+")
    ap.add_argument("-k", type=int, default=50)
    ap.add_argument("--json")
    ap.add_argument("--model")
    ap.add_argument("--brief", action="store_true")
    a = ap.parse_args()
    model = json.loads(Path(a.model).read_text()) if a.model else None
    allres = []
    for n in a.names:
        r = analyse(a.tag, a.root, n, a.k, model)
        if r is None:
            print(n, "no Vivado result")
            continue
        allres.append(r)
        summary(r, not a.brief)
    if a.json:
        Path(a.json).write_text(json.dumps(allres))
    if a.brief or not allres:
        return
    nets = [r for res in allres for r in res["nets"] if r["ours"]]
    bad = [r for res in allres for r in res["nets"] if not r["ours"]]
    print(f"\n## net arcs pooled, ours - Vivado (ps): on our pips {T.stat([r['n'] - r['v'] for r in nets])}; "
          f"not on our pips {T.stat([r['n'] - r['v'] for r in bad])}")
    group_table(nets, lambda r: r["sink"], "by sink pin")
    group_table(nets, lambda r: r["out"], "by driver output")
    group_table([r for r in nets if not r["site"]], lambda r: min(r["hops"], 8), "by number of interconnect pips (routed arcs)")
    group_table([r for r in nets if not r["site"]], lambda r: (1 if r["fo"] == 1 else 2 if r["fo"] <= 3 else 4 if r["fo"] <= 8 else 9 if r["fo"] <= 20 else 21), "by net fanout (1, 2-3, 4-8, 9-20, >20)")
    cells = [c for res in allres for c in res["cells"]]
    g = defaultdict(list)
    for c in cells:
        kind = re.sub(r"\[\d\]", "", c["kind"])
        g[(c["ref"], kind)].append(c)
    print("\n## cell arcs on the detailed paths (ours, Vivado, ours - Vivado)")
    for kk in sorted(g):
        cc = g[kk]
        if len(cc) < 5:
            continue
        print(f"  {kk[0]:9s} {kk[1]:26s} ours {statistics.mean(c['n'] for c in cc):6.0f} Vivado {statistics.mean(c['v'] for c in cc):6.0f} "
              f"({min(c['v'] for c in cc):.0f}..{max(c['v'] for c in cc):.0f})  {T.stat([c['n'] - c['v'] for c in cc])}")
    ck = [c for res in allres for c in res.get("clock", []) if c.get("skew") is not None]
    if ck:
        print(f"\n## clocking on the detailed paths (Vivado; ours has none): skew mean {1000 * statistics.mean(c['skew'] for c in ck):+.0f} ps "
              f"(min {1000 * min(c['skew'] for c in ck):+.0f}, max {1000 * max(c['skew'] for c in ck):+.0f}), "
              f"uncertainty {1000 * statistics.mean(c['unc'] for c in ck):.0f} ps, CPR {1000 * statistics.mean(c.get('cpr') or 0 for c in ck):.0f} ps")


if __name__ == "__main__":
    main()
