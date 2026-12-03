"""Step 1 of syn3: our worst-50 endpoints against Vivado's netlist on the same registers.

  python3 build/syn3/meas.py DESIGN RECIPE [-n 50] [--vivado-worst] [-v]
"""
import argparse
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3trace as tr
sd, sg = tr.sd, tr.sg


def ff_keys_all(m, other_keys):
    names = {}
    for nm, nn in m["netnames"].items():
        if nm.startswith("$") or nn.get("hide_name"):
            continue
        bits = nn["bits"]
        off = nn.get("offset", 0)
        for i, b in enumerate(bits):
            if isinstance(b, int):
                names.setdefault(b, []).append(nm.lstrip("\\") + (f"[{i + off}]" if len(bits) > 1 else ""))
    out = {}
    for n, c in m["cells"].items():
        if sd.FF_RE.match(c["type"]):
            q = c["connections"].get("Q", [None])[0]
            ks = names.get(q, [])
            hit = [k for k in ks if k in other_keys]
            if hit or ks:
                out[n] = (hit or sorted(ks, key=lambda k: -k.count(".")))[0]
    return out


def base(key):
    return re.sub(r"\[\d+\]", "", key or "?")


def endpoints(js, n, ffonly=True):
    m, ends, driver, pred = tr.analyse(js)
    best = {}
    for e in ends:
        cell = e[5].rsplit("/", 1)[0]
        if ffonly and not sd.FF_RE.match(e[6]):
            continue
        if cell not in best or e[0] > best[cell][0]:
            best[cell] = e
    top = sorted(best.values(), key=lambda e: -e[0])
    return m, top, best, driver, pred


def startkey(m, keys, cell):
    if cell in keys:
        return base(keys[cell])
    t = m["cells"].get(cell, {}).get("type", "?")
    return f"{t}:{cell[-25:]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("recipe")
    ap.add_argument("-n", type=int, default=50)
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--vivado-worst", action="store_true")
    a = ap.parse_args()
    js = sd.netlist(a.design, a.recipe)
    vjs = sd.vref_json(a.design)
    mo, topo, bo, do, po = endpoints(js, a.n)
    mv, topv, bv, dv, pv = endpoints(vjs, a.n)
    kv = sg.viv_ff_keys(mv)
    ko = ff_keys_all(mo, set(kv.values()))
    inv_v = defaultdict(list)
    for c, k in kv.items():
        inv_v[k].append(c)
    inv_o = defaultdict(list)
    for c, k in ko.items():
        inv_o[k].append(c)
    src, dst, ks, ki, mbest, minv = (topo, (mv, bv, dv, pv), ko, inv_v, mo, kv) if not a.vivado_worst else \
        (topv, (mo, bo, do, po), kv, inv_o, mv, ko)
    msrc, dsrc, psrc = (mo, do, po) if not a.vivado_worst else (mv, dv, pv)
    mdst, bdst, ddst, pdst = dst
    kdst = kv if not a.vivado_worst else ko
    rows = []
    for e in src[:a.n]:
        cell = e[5].rsplit("/", 1)[0]
        k = ks.get(cell)
        p = tr.path_of(msrc, dsrc, psrc, e[7])
        r = {"key": k, "pin": e[5].rsplit("/", 1)[1], "ns": e[0], "lv": e[1] - 1, "lut": e[2], "c4": e[3],
             "shape": tr.shape(p), "start": startkey(msrc, ks, p[0][0]) if p else "?", "lac": tr.lut_after_carry(p),
             "lbc": tr.lut_before_carry(p), "cuse": tr.carry_used_as(msrc, p), "path": p}
        vc = ki.get(k, []) if k else []
        vbest = None
        for x in vc:
            ee = bdst.get(x)
            if ee and (vbest is None or ee[0] > vbest[0]):
                vbest = ee
        if vbest:
            pp = tr.path_of(mdst, ddst, pdst, vbest[7])
            r["v"] = {"ns": vbest[0], "lv": vbest[1] - 1, "lut": vbest[2], "c4": vbest[3], "pin": vbest[5].rsplit("/", 1)[1],
                      "shape": tr.shape(pp), "start": startkey(mdst, kdst, pp[0][0]) if pp else "?",
                      "lac": tr.lut_after_carry(pp), "lbc": tr.lut_before_carry(pp), "cuse": tr.carry_used_as(mdst, pp),
                      "path": pp}
        rows.append(r)
    side = "ours" if not a.vivado_worst else "Vivado"
    other = "Vivado" if not a.vivado_worst else "ours"
    print(f"## {a.design} {a.recipe}: {side}'s worst {a.n} FF endpoints, {sum(1 for r in rows if 'v' in r)} matched in {other}")
    mt = [r for r in rows if "v" in r]
    if mt:
        f = lambda x: statistics.mean(x)
        print(f"  {side}: est {f([r['ns'] for r in rows]):.2f} ns, LUT {f([r['lut'] for r in rows]):.2f}, C4 {f([r['c4'] for r in rows]):.2f}")
        print(f"  matched only: {side} est {f([r['ns'] for r in mt]):.2f} LUT {f([r['lut'] for r in mt]):.2f} | {other} est "
              f"{f([r['v']['ns'] for r in mt]):.2f} LUT {f([r['v']['lut'] for r in mt]):.2f} C4 {f([r['v']['c4'] for r in mt]):.2f}")
    cls = Counter()
    exc = defaultdict(float)
    for r in mt:
        d = r["ns"] - r["v"]["ns"]
        if d <= 0.3:
            continue
        if (r["lac"] or 0) > (r["v"]["lac"] or 0) and r["c4"] and r["v"]["c4"]:
            c = "LUT after carry"
        elif r["c4"] < r["v"]["c4"] and r["lut"] > r["v"]["lut"]:
            c = "LUTs where the other side uses carry"
        elif r["lut"] > r["v"]["lut"]:
            c = "more LUT levels, same carry use"
        else:
            c = "other (start / hard block)"
        cls[c] += 1
        exc[c] += d
    worse = sum(cls.values())
    print(f"  deeper than {other} by > 0.3 ns: {worse} of {len(mt)} matched; " +
          "; ".join(f"{c}: {n} (mean +{exc[c] / n:.2f} ns)" for c, n in cls.most_common()))
    shallower = sum(1 for r in mt if r["v"]["ns"] - r["ns"] > 0.3)
    print(f"  shallower than {other} by > 0.3 ns: {shallower}; worst endpoint {side} {rows[0]['ns']:.2f}, worst matched {other} "
          f"{max(r['v']['ns'] for r in mt):.2f}" if mt else "")
    groups = defaultdict(list)
    for r in rows:
        groups[(r["start"], base(r["key"]), r["pin"])].append(r)
    print(f"| start | endpoint | pin | n | {side} shape(s) | {side} est | {other} shape(s) | {other} est | {other} start |")
    print("|---|---|---|---|---|---|---|---|---|")
    for (s, e, pin), rs in sorted(groups.items(), key=lambda kv: -max(r["ns"] for r in kv[1])):
        sh = Counter(r["shape"] for r in rs).most_common(2)
        vs = [r["v"] for r in rs if "v" in r]
        vsh = Counter(v["shape"] + "@" + v["pin"] for v in vs).most_common(2)
        vst = Counter(v["start"] for v in vs).most_common(1)
        print(f"| {s} | {e} | {pin} | {len(rs)} | {'; '.join(f'{x} x{c}' for x, c in sh)} | {max(r['ns'] for r in rs):.2f} | "
              f"{'; '.join(f'{x} x{c}' for x, c in vsh) or '-'} | {max((v['ns'] for v in vs), default=0):.2f} | "
              f"{vst[0][0] if vst else '-'} |")
    if a.v:
        shown = set()
        for r in rows:
            g = (r["start"], base(r["key"]), r["pin"])
            if g in shown:
                continue
            shown.add(g)
            print(f"\n### {r['key']} /{r['pin']} {r['ns']:.2f} ns, carry use {r['cuse']}")
            for x in r["path"]:
                print(f"   {side[0]} {x[1]:8s} {x[0][-60:]:60s} in={x[3]} out={x[2]} {x[4][-50:]}")
            if "v" in r:
                print(f"   -- {other} {r['v']['ns']:.2f} ns, pin {r['v']['pin']}, carry use {r['v']['cuse']}")
                for x in r["v"]["path"]:
                    print(f"   {other[0]} {x[1]:8s} {x[0][-60:]:60s} in={x[3]} out={x[2]}")


if __name__ == "__main__":
    main()
