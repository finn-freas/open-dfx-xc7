"""Compose a faithful timing from two full imports of one source that impose complementary subtrees of the split nets
(a 6LUT output that nextpnr takes out through both the direct and the xMUX pin; Vivado binds one output site pin per
net and site, so one subtree of such a net is always Vivado-routed, docs/wip/full-import.md cause 3,
docs/wip/hft-faithful-import.md for the probe):
  A = default (direct subtree ours), B = FIMP_SPLIT=xmux (xMUX subtree ours), both FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1.
Every interconnect sink of a split net is ours in exactly one of them. A path's delay is Vivado's sum of cell and net
arcs; cells, pins and every other net are identical in A and B, so a path of A with Vivado-routed sinks q is re-timed
  setup slack = slack_A - sum_q (d_B(q) - d_A(q))      (slow max)
  hold slack  = slack_A + sum_q (d_B(q) - d_A(q))      (fast min)
with d_B(q) the delay of OUR route to q (B). A sink marked Vivado-routed in both with the same delay in both (inside
the slice, e.g. O6 -> CARRY4 S) gets no correction. Unseen paths: a path without such sinks is exact, so the clean
bound is the 5th path of its endpoint / the window edge; a path through such sinks is bounded by the 10th path of the
through-query of its endpoint / its window edge minus the largest correction a path can get. Check: composing from
B's side must agree.

usage: fimp_compose.py A_DIR B_DIR [--period 4]
prints the composed WNS / WHS, Fmax, and FAITHFUL_COMPOSED or INVALID_COMPOSED with the reason. The setup value is
also subject to the split-net rule (flow/fimp_splitrule.py)."""
import argparse
import sys
from collections import defaultdict
from pathlib import Path


def sinks(d):
    out = {}
    for l in (d / "split_sinks.txt").read_text(errors="replace").splitlines():
        f = l.rstrip("\r").split("\t")
        if len(f) >= 5:
            num = [float(x) if x not in ("", "-") else None for x in f[3:5]]
            out[f[2]] = (f[0], num[0], num[1], f[1])
    return out


_STRUCT = {}


def struct_co(routed_json, pinmap, loss):
    """per Vivado pin q with a loss: the largest sum of losses of OTHER such pins that can lie on one combinational path
    with q, from the netlist (nextpnr routed json, every non-register cell taken as fully combinational: an
    over-approximation). After the checker's build/check/scripts/s16c2.py (item 16)."""
    import json
    import re
    import sys
    sys.setrecursionlimit(100000)
    key = (str(routed_json), str(pinmap))
    if key not in _STRUCT:
        _STRUCT[key] = (json.loads(Path(pinmap).read_text()), json.loads(Path(routed_json).read_text()))
    pm, j = _STRUCT[key]
    mod = max(j["modules"].values(), key=lambda m: len(m["cells"]))
    cells = mod["cells"]
    seq = lambda t: ("FF" in t) or t.startswith("BUFG") or "PAD" in t or "IOB" in t or "PSEUDO" in t
    drv, users = {}, defaultdict(list)
    for cn, c in cells.items():
        for port, bits in c["connections"].items():
            d = c["port_directions"].get(port, "input")
            for b in bits:
                if isinstance(b, int):
                    if d == "output":
                        drv[b] = (cn, port)
                    else:
                        users[b].append((cn, port))
    cl, qpin = {}, {}
    for vp, l in loss.items():
        cp = pm.get(vp)
        if cp is None:
            m = re.match(r"^(.*)/SP/(WE|I)$", vp)
            if m and (m.group(1) + "/ADDR") in cells:
                cp = [m.group(1) + "/ADDR", "WE" if m.group(2) == "WE" else "DI1"]
                if cp[1] not in cells[cp[0]]["connections"]:
                    cp = None
        if cp is None:
            continue
        qpin[vp] = tuple(cp)
        cl[tuple(cp)] = max(cl.get(tuple(cp), 0.0), l)
    inbits = lambda cn, port: [b for b in cells[cn]["connections"].get(port, []) if isinstance(b, int)]
    upm, onstack = {}, set()

    def up(bit):
        if bit in upm:
            return upm[bit]
        if bit in onstack:
            return 0.0
        onstack.add(bit)
        best = 0.0
        d = drv.get(bit)
        if d and not seq(cells[d[0]]["type"]):
            for port, dirn in cells[d[0]]["port_directions"].items():
                if dirn != "output":
                    for b in inbits(d[0], port):
                        best = max(best, cl.get((d[0], port), 0.0) + up(b))
        onstack.discard(bit)
        upm[bit] = best
        return best
    dnm, onst2 = {}, set()

    def down(cn, port):
        k = (cn, port)
        if k in dnm:
            return dnm[k]
        if k in onst2:
            return 0.0
        onst2.add(k)
        best = 0.0
        if not seq(cells[cn]["type"]):
            for op, dirn in cells[cn]["port_directions"].items():
                if dirn == "output":
                    for b in inbits(cn, op):
                        for u, upo in users.get(b, []):
                            best = max(best, cl.get((u, upo), 0.0) + down(u, upo))
        onst2.discard(k)
        dnm[k] = best
        return best
    out = {}
    for vp, cp in qpin.items():
        out[vp] = max((up(b) for b in inbits(cp[0], cp[1])), default=0.0) + down(cp[0], cp[1])
    return out, len(loss) - len(qpin)


def paths(d):
    ps = defaultdict(list)
    lim = {}
    for l in (d / "split_paths.txt").read_text(errors="replace").splitlines():
        f = l.rstrip("\r").split("\t")
        if f[0] == "LIMIT":
            lim[f[1]] = (float(f[2]), int(f[3]))
        elif f[0] in ("setup", "hold", "tsetup", "thold", "isetup", "ihold"):
            bad = f[4].replace("{", "").replace("}", "").split() if len(f) > 4 else []
            ps[f[0]].append((float(f[1]), f[2], bad, f[5] if len(f) > 5 else ""))
        elif f[0] in ("psetup", "phold") and f[1] != "none":
            ps[f[0]].append((float(f[1]), f[2], [], ""))
        elif f[0] in ("csetup", "chold") and f[1] != "none":
            ps[f[0]].append((float(f[1]), f[2], [], f[3]))
    return ps, lim


def conflicts(sa, sb, k):
    """sinks OURS in both imports with different delays (more than 5 ps): one import timed it over a route that is not
    ours (a two-root net classed OURS by node sets, checker item 16). The import where the sink's net is split is
    taken as the reference; the composition is refused while any is left (imports made before the pip-level check)."""
    split_a = {v[3] for v in sa.values() if v[0] == "VIVADO"}
    split_b = {v[3] for v in sb.values() if v[0] == "VIVADO"}
    out = []
    for p, v in sa.items():
        w = sb.get(p)
        if v[0] == "OURS" and w and w[0] == "OURS" and v[k] is not None and w[k] is not None and abs(w[k] - v[k]) > 5.0:
            kind = ("A misclassed" if v[3] in split_b and v[3] not in split_a else
                    "B misclassed" if v[3] in split_a and v[3] not in split_b else
                    "site-internal tolerance" if v[3] in split_a and v[3] in split_b and abs(w[k] - v[k]) <= 30.0 else
                    "unresolved")
            out.append((p, v[3], kind, v[k], w[k]))
    return out


def deltas(sa, sb, k):
    delta, unknown = {}, set()
    for p, v in sa.items():
        if v[0] != "VIVADO":
            continue
        w = sb.get(p)
        if w and v[k] is not None and w[k] is not None and (w[0] == "OURS" or abs(w[k] - v[k]) <= 5.0):
            delta[p] = (w[k] - v[k]) / 1000.0 if w[0] == "OURS" else 0.0
        else:
            unknown.add(p)
    return delta, unknown


def compose(da, db, struct=None):
    sa, sb = sinks(da), sinks(db)
    ps, lim = paths(da)
    res = {}
    for typ, sign, k in (("setup", -1.0, 1), ("hold", 1.0, 2)):
        delta, unknown = deltas(sa, sb, k)
        conf = conflicts(sa, sb, k)
        cos_all, nunm_all = None, 0
        if struct:
            cos_all, nunm_all = struct_co(struct[0], struct[1], {q: max(0.0, -sign * v) for q, v in delta.items()})
        per_end = defaultdict(list)
        per_pair = {}
        worst, unk, maxcorr, maxbad = None, [], 0.0, 0
        for src in (typ, "t" + typ):
            for s, end, bad, start in ps.get(src, []):
                if any(q not in delta for q in bad):
                    unk.append((s, end, bad))
                    continue
                corr = sum(delta[q] for q in bad)
                c = s + sign * corr
                maxcorr = max(maxcorr, -sign * corr)
                maxbad = max(maxbad, len(bad))
                per_end[end].append(c)
                if start:
                    per_pair[(start, end)] = min(c, per_pair.get((start, end), c))
                worst = c if worst is None else min(worst, c)
        losses = sorted((max(0.0, -sign * v) for v in delta.values()), reverse=True)
        dmax = sum(losses[:max(1, maxbad)])
        floors = []
        through = ("t" + typ) in lim
        persink = bool(ps.get("p" + typ))
        if typ in lim:
            floors.append(("window (paths without split sinks)" if through else "window", lim[typ][0] - (0 if through else dmax)))
        if persink:
            co = defaultdict(float)
            for src in (typ, "t" + typ):
                for s, end, bad, _ in ps.get(src, []):
                    if len(bad) > 1 and all(x in delta for x in bad):
                        for q in bad:
                            co[q] = max(co[q], sum(max(0.0, -sign * delta[r]) for r in bad if r != q))
            extra = max(co.values(), default=0.0)
            cos, nunmapped = (cos_all, nunm_all) if struct else (None, 0)
            lmax = losses[0] if losses else 0.0
            thr = []
            if cos is not None:
                sq = {}
                for s, q, _, _ in ps["p" + typ]:
                    sq[q] = min(s, sq.get(q, s))
                vals = sorted(sq.values())
                grid = sorted({vals[int(i * (len(vals) - 1) / 15)] for i in range(16)}) if vals else []
                for t in grid:
                    lt, _ = struct_co(struct[0], struct[1], {q: max(0.0, -sign * v) for q, v in delta.items()
                                                             if sq.get(q, float("-inf")) <= t})
                    thr.append((t, lt))
            worstq = None
            for s, q, _, _ in ps["p" + typ]:
                if q in delta:
                    c = cos.get(q, extra) if cos is not None else co.get(q, 0.0)
                    b = s + sign * delta[q] - c
                    if thr:
                        terms, prev = [], float("-inf")
                        for t, lt in thr:
                            if t >= s:
                                terms.append(max(s, prev) + sign * delta[q] - lt.get(q, extra))
                            prev = t
                        terms.append(max(s, prev) + sign * delta[q] - c)
                        b = min(terms)
                    lab = f"paths over sink {q}"
                elif q in unknown:
                    c = cos.get(q, extra) if cos is not None else extra
                    b = s - lmax - c
                    lab = f"paths over sink {q} (Vivado-routed in both, bound uses the largest loss seen)"
                else:
                    continue
                if cos is not None:
                    floors.append((lab, b))
                if worstq is None or b < worstq[1]:
                    worstq = (lab, b)
            if cos is not None:
                worstq = None
            if worstq and extra == 0.0:
                if worst is None or worstq[1] < worst:
                    worst = worstq[1]
                    print(f"  ({typ}: worst composed value from the per-sink path of {worstq[0][15:]})")
            elif worstq:
                floors.append(worstq)
        cf = da / "split_clean.txt"
        clean_exact = None
        if cf.exists():
            for l in cf.read_text(errors="replace").splitlines():
                f = l.rstrip("\r").split("\t")
                if f[0] == "clean" + typ and f[1] != "none" and len(f) > 4:
                    if f[4] == "0":
                        clean_exact = float(f[1])
                    else:
                        floors.append((f"clean paths (worst non-disabled path ends over a split sink: {f[2]})", float(f[1])))
        if clean_exact is not None:
            floors = [x for x in floors if not x[0].startswith("window")]
            if worst is None or clean_exact < worst:
                worst = clean_exact
                print(f"  ({typ}: worst composed value is the worst clean path of the design, split_clean.txt)")
        cl = {} if clean_exact is not None else {end: (s, st) for s, end, _, st in ps.get("c" + typ, [])}
        for end, (s, st) in cl.items():
            if st == "clean":
                if worst is None or s < worst:
                    worst = s
                    print(f"  ({typ}: worst composed value is the clean path to {end})")
            else:
                cfl = max((x[1] for x in floors if x[0].startswith("clean paths (worst non-disabled")), default=None)
                floors.append((f"clean paths to {end} (beyond the search depth)", s if cfl is None else max(s, cfl)))
        for src, cap, dm in (() if clean_exact is not None and persink else ((typ, 5, 0 if through else dmax),)) + \
                ((() if persink else (("t" + typ, 10, dmax),))):
            cnt = defaultdict(list)
            for s, end, bad, _ in ps.get(src, []):
                cnt[end].append((s, bool(bad)))
            for end, v in cnt.items():
                if len(v) >= cap and not (src == typ and persink and (end in cl or not all(b for _, b in v))):
                    floors.append((f"{src} endpoint {end}", max(x for x, _ in v) - dm))
        icap = None
        if ("i" + typ) not in lim and not any("ICAPE2" in p.read_text(errors="replace") for p in da.glob("*.edf")):
            icap = dict(worst=None, floors=[], n=0, dmax=0.0, kind="no ICAPE2 in the netlist")
        elif ("i" + typ) in lim:
            pos = {q: max(0.0, -sign * v) for q, v in delta.items()}
            lmax_all = max(pos.values(), default=0.0)
            if cos_all is not None:
                tot = sum(pos.values())
                dmax_i = max((pos[q] + cos_all.get(q, tot - pos[q]) for q in pos), default=0.0)
                ikind = "netlist structure"
            else:
                mb = max([maxbad] + [len(b) for _, _, b, _ in ps.get("i" + typ, [])])
                dmax_i = sum(losses[:max(1, mb)])
                ikind = "largest losses seen (inferred)"
            iworst, ifl, cnt = None, [], defaultdict(list)
            for s, end, bad, _ in ps.get("i" + typ, []):
                cnt[end].append(s)
                if any(q not in delta for q in bad):
                    ifl.append((f"ICAP path to {end} over a sink Vivado-routed in both", s - dmax_i - lmax_all))
                    continue
                cval = s + sign * sum(delta[q] for q in bad)
                iworst = cval if iworst is None else min(iworst, cval)
            ifl.append(("ICAP paths outside the window", lim["i" + typ][0] - dmax_i))
            for end, v in cnt.items():
                if len(v) >= 10:
                    ifl.append((f"ICAP endpoint {end} (10 listed)", max(v) - dmax_i))
            icap = dict(worst=iworst, floors=ifl, n=len(ps.get("i" + typ, [])), dmax=dmax_i, kind=ikind)
        res[typ] = dict(icap=icap, worst=worst, per_end={e: min(v) for e, v in per_end.items()}, per_pair=per_pair, unknown=unk, floors=floors,
                        dmax=dmax, maxbad=maxbad, nunknown_pins=len(unknown), ndelta=len(delta), maxcorr=maxcorr,
                        npaths=sum(len(ps.get(x, [])) for x in (typ, "t" + typ)), through=through, conf=conf,
                        struct=struct is not None)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a", type=Path)
    ap.add_argument("b", type=Path)
    ap.add_argument("--period", type=float, default=4.0)
    ap.add_argument("--json", help="nextpnr routed json of the build (structural co-loss bound, with --pinmap)")
    ap.add_argument("--pinmap", help="pinmap.json of the export (Vivado pin -> nextpnr cell, port)")
    o = ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import exact_mode
    global fimp_splitrule
    import fimp_splitrule
    tok, tnote = exact_mode.tcl_pair_check(o.a, o.b)
    if not tok:
        print("REFUSED: the A and B imports sourced " + tnote)
        sys.exit(3)
    if tnote:
        print(tnote)
    st = (o.json, o.pinmap) if o.json and o.pinmap else None
    ra, rb = compose(o.a, o.b, st), compose(o.b, o.a, st)
    okt = {"setup": True, "hold": True}
    full_ok = {}
    print("bounds of unseen paths over split sinks: " + ("netlist structure (rigorous)" if st else
          "co-occurrence seen on listed paths (inferred; pass --json/--pinmap for the structural bound)"))
    for typ in ("setup", "hold"):
        r = ra[typ]
        w = r["worst"]
        tol = [x for x in r["conf"] if x[2] == "site-internal tolerance"]
        hard = [x for x in r["conf"] if x[2] != "site-internal tolerance"]
        if tol:
            tmax = max(abs(x[4] - x[3]) for x in tol) / 1000.0
            pins = {x[0] for x in tol}
            near = None
            if typ == "setup" and w is not None:
                pn = [l.split("\t") for l in (o.a / "paths_noicap.txt").read_text(errors="replace").splitlines()]
                pn = [f for f in pn if len(f) >= 4]
                near = [f[0] for f in pn if float(f[0]) < w + tmax and pins & set(f[3].split())]
                if near or (pn and float(pn[-1][0]) < w + tmax):
                    okt[typ] = False
            print(f"{typ}: {len(tol)} sinks inside the driver's slice of nets split in both imports differ by up to "
                  f"{tmax * 1000:.0f} ps ({', '.join(sorted(pins))[:200]})"
                  + ("" if typ != "setup" else (f"; on a worst path within that of the value: {near}" if near else
                                                 "; none on a worst path within that of the value")))
        if hard:
            okt[typ] = False
            kinds = defaultdict(int)
            for x in hard:
                kinds[x[2]] += 1
            print(f"{typ}: REFUSED: {len(hard)} sinks OURS in both imports with different delays "
                  f"({dict(kinds)}; e.g. {hard[0][0]} {hard[0][3]:.0f} vs {hard[0][4]:.0f} ps): "
                  f"re-import with the pip-level check")
        print(f"{typ}: {r['npaths']} paths of A (through-query {'yes' if r['through'] else 'no'}), {r['ndelta']} "
              f"Vivado-routed split sinks re-timed from B, {r['nunknown_pins']} not ours in B either, "
              f"{len(r['unknown'])} paths over those; largest slack loss of a path {r['maxcorr']:.3f} ns, "
              f"at most {r['maxbad']} such sinks on one path, unseen-path loss bound {r['dmax']:.3f} ns")
        if w is None:
            print("  no composed value")
            okt[typ] = False
            continue
        fl = min(r["floors"], key=lambda x: x[1]) if r["floors"] else None
        print(f"  composed {'WNS' if typ == 'setup' else 'WHS'} {w:.3f} ns"
              + (f" = {1000.0 / (o.period - w):.2f} MHz" if typ == "setup" else "")
              + (f"; lowest bound of unseen paths {fl[1]:.3f} ({fl[0]})" if fl else ""))
        wu = min((s for s, _, _ in r["unknown"]), default=None)
        if wu is not None:
            print(f"  paths not composable: worst A slack {wu:.3f}")
            if wu - r["dmax"] < w:
                okt[typ] = False
                print("  -> not certified: a non-composable path may be the worst")
        if typ == "setup":
            sc = fimp_splitrule.classify(o.a)
            if "error" in sc:
                okt[typ] = False
                print(f"  -> not certified: split rule cannot be applied ({sc['error']})")
            else:
                fu = next((x for x in sc["rows"] if not x[2]), None)
                if fu is not None and fu[0] <= w + fimp_splitrule.MARGIN:
                    okt[typ] = False
                    nc = sc["next_clean"]
                    print(f"  -> not certified (split rule): a path of A through a split net has slack {fu[0]:.3f}, "
                          f"within {fimp_splitrule.MARGIN} ns of {w:.3f}; worst listed path through no split net "
                          + (f"{nc:.3f}" if nc is not None else "none"))
        if fl and fl[1] < w:
            okt[typ] = False
            print(f"  -> not certified: unseen paths bounded at {fl[1]:.3f} < {w:.3f}; the value lies in "
                  f"[{fl[1]:.3f}, {w:.3f}]" + (f" = [{1000.0 / (o.period - fl[1]):.2f}, {1000.0 / (o.period - w):.2f}] MHz"
                                               if typ == "setup" else ""))
        pp = set(r["per_pair"]) & set(rb[typ]["per_pair"])
        if pp:
            dif = sorted(((abs(r["per_pair"][x] - rb[typ]["per_pair"][x]), x) for x in pp), reverse=True)
            print(f"  same start/end pair composed from A and from B: {len(pp)} pairs, max |diff| {dif[0][0]:.3f} ns, "
                  f"median {dif[len(dif) // 2][0]:.3f}, within 0.010: {sum(1 for d, _ in dif if d <= 0.010)}")
        both = set(r["per_end"]) & set(rb[typ]["per_end"])
        if both:
            d = [rb[typ]["per_end"][e] - r["per_end"][e] for e in both]
            print(f"  A-side vs B-side on {len(both)} common endpoints: equal within 0.010 ns {sum(1 for x in d if abs(x) <= 0.010)}, "
                  f"B-side higher {sum(1 for x in d if x > 0.010)}, B-side lower {sum(1 for x in d if x < -0.010)} "
                  f"(min {min(d):+.3f}, max {max(d):+.3f}); B-side worst "
                  + (f"{rb[typ]['worst']:.3f}" if rb[typ]["worst"] is not None else "none (only bounds)"))
        ic = r["icap"]
        if ic is None:
            full_ok[typ] = False
            print(f"  full {'WNS' if typ == 'setup' else 'WHS'}: no ICAP dump in A (import before the ICAP split queries)")
            continue
        full = w if ic["worst"] is None else min(w, ic["worst"])
        ifl = min(ic["floors"], key=lambda x: x[1]) if ic["floors"] else None
        cert = okt[typ] and (ifl is None or ifl[1] >= full)
        full_ok[typ] = cert
        print(f"  full {'WNS' if typ == 'setup' else 'WHS'} (ICAP paths included) {full:.3f} ns"
              + (f" = {1000.0 / (o.period - full):.2f} MHz" if typ == "setup" else "")
              + (f"; {ic['kind']}" if ic["kind"].startswith("no ICAPE2") else
                 f"; {ic['n']} ICAP paths listed, worst composed "
                 + (f"{ic['worst']:.3f}" if ic["worst"] is not None else "none"))
              + (f"; lowest bound of unseen ICAP paths {ifl[1]:.3f} ({ifl[0]}; loss bound {ic['dmax']:.3f} ns, {ic['kind']})" if ifl else "")
              + ("" if cert else " -> full value NOT certified"))
    print(f"full WNS {'certified' if full_ok.get('setup') else 'not certified'}; "
          f"full WHS {'certified' if full_ok.get('hold') else 'not certified'}")
    print(f"composed WNS {'certified' if okt['setup'] else 'not certified'}; "
          f"composed WHS {'certified' if okt['hold'] else 'not certified'}")
    ok = okt["setup"] and okt["hold"]
    print("note: composed values are no longer certified (one measured case 98 ps optimistic); superseded by a "
          "single import in the default class")
    print("FAITHFUL_COMPOSED" if ok else "INVALID_COMPOSED")


if __name__ == "__main__":
    main()
