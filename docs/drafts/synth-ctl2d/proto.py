"""Prototype "ctl2d" (control signal back into D where it is the binding late pin), two passes + a per-wire keep check.

  python3 build/syn3/proto.py DESIGN BASE_RECIPE [--margin 1.0]

pass 1 = BASE_RECIPE; selection = sel.select(margin); pass 2 = BASE + s3.unmap(selection); per Q wire, the pin-aware
worst figure (sel.PEN) before / after; wires that got worse by > 0.05 ns are dropped and pass 3 runs with the rest.
Prints the recipe name of the final netlist (or BASE when nothing is kept).
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3
import sel as S

sd = s3.sd


def per_wire(js):
    m, per = S.pin_ends(js)
    qn = S.qnames(m)
    out = defaultdict(float)
    for c, v in per.items():
        if c in qn:
            a = max(x[0] for x in v.values())
            w = qn[c][0]
            out[w] = max(out[w], a)
    return out


def hw_inits(js, names):
    """wire -> power-up bits (MSB first) of the flip-flops driving it in netlist js: INIT if 0 / 1, else the
    primitive default (FDSE / FDPE 1, FDRE / FDCE 0); x where a bit has no flip-flop driver."""
    m = sd.top_module(js)
    ff = {}
    for c in m["cells"].values():
        if sd.FF_RE.match(c["type"]):
            q = c["connections"].get("Q", [None])[0]
            v = str(c.get("parameters", {}).get("INIT", "x"))[-1:]
            ff[q] = v if v in "01" else ("1" if c["type"].startswith(("FDSE", "FDPE")) else "0")
    out = {}
    for n in names:
        nn = m["netnames"].get(n) or m["netnames"].get("\\" + n)
        if nn:
            out[n] = "".join(ff.get(b, "x") for b in reversed(nn["bits"]))
    return out


def run(design, base, margin, tag):
    js0 = sd.netlist(design, base) or Path(sd.synth(design, base, False)["json"])
    worst, pick = S.select(js0, margin)
    sel = [(k, n) for k in ("srst", "ce") for n in sorted(pick[k])]
    if not sel:
        print(f"{design}: nothing selected -> {base}")
        return base
    r2, f2 = s3.recipe_for(base, design, tag + "p2")
    f2.parent.mkdir(parents=True, exist_ok=True)
    inits = hw_inits(js0, {n for _, n in sel})
    f2.write_text("".join(f"{k} {S.esc(n)}\n" for k, n in sel)
                  + "".join(f"init {S.esc(n)} {b}\n" for n, b in sorted(inits.items())))
    s3.register(r2, base, f2)
    rec = sd.synth(design, r2, False)
    assert rec.get("ok"), rec
    before, after = per_wire(js0), per_wire(rec["json"])
    keep = []
    for k, n in sel:
        b, a = before.get(n, 0), after.get(n, 0)
        print(f"  {k:4s} {n:40s} {b:.2f} -> {a:.2f} {'keep' if a < b - 0.05 else 'drop'}")
        if a < b - 0.05:
            keep.append((k, n))
    if len(keep) == len(sel):
        return r2
    if not keep:
        print(f"{design}: no wire improved -> {base}")
        return base
    r3, f3 = s3.recipe_for(base, design, tag + "p3")
    f3.write_text("".join(f"{k} {S.esc(n)}\n" for k, n in keep)
                  + "".join(f"init {S.esc(n)} {inits[n]}\n" for n in sorted({n for _, n in keep}) if n in inits))
    s3.register(r3, base, f3)
    rec = sd.synth(design, r3, False)
    assert rec.get("ok"), rec
    return r3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("base")
    ap.add_argument("--margin", type=float, default=1.0)
    ap.add_argument("--tag", default="c10")
    a = ap.parse_args()
    r = run(a.design, a.base, a.margin, a.tag)
    s0 = S.summary(sd.netlist(a.design, a.base))
    cands = []
    for rr in dict.fromkeys([r, s3.recipe_for(a.base, a.design, a.tag + "p2")[0]] if r != a.base else []):
        if rr == a.base or rr not in sd.RECIPES or not sd.netlist(a.design, rr):
            continue
        s = S.summary(sd.netlist(a.design, rr))
        ok = s["worst"] <= s0["worst"] + 1e-9 and s["top"] <= s0["top"] + 0.05
        print(f"  gate {rr}: worst {s['worst']:.2f} (base {s0['worst']:.2f}), worst-50 {s['top']:.2f} (base {s0['top']:.2f}) "
              f"-> {'pass' if ok else 'fail'}")
        if ok:
            cands.append((s["top"], rr))
    r = min(cands)[1] if cands else a.base
    js = sd.netlist(a.design, r)
    s1 = S.summary(js)
    print(f"RESULT {a.design} {a.base} -> {r}: pin-aware worst {s0['worst']:.2f} -> {s1['worst']:.2f}, worst-50 "
          f"{s0['top']:.2f} -> {s1['top']:.2f}, ctrl pins in worst-50 {s0['ctrl_top']} -> {s1['ctrl_top']}; json {js}")


if __name__ == "__main__":
    main()
