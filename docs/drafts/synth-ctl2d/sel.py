"""Pin-aware endpoint model and the selection for the s3.unmap prototype (control signal back into D).

Endpoint figure = synth_depth's model arrival + a pin setup difference against D, taken from Vivado's reports of our
routed builds (xf_sh_ofxn_*: Setup_fdre_C_D +0.109, C_CE -0.205, Setup_fdse_C_S -0.429 ns): CE +0.31, S / R +0.54.

  python3 build/syn3/sel.py summary DESIGN RECIPE                 pin-aware worst / worst-50, endpoints by pin
  python3 build/syn3/sel.py select DESIGN RECIPE OUT [--margin M]  FFs whose S/R or CE pin is the binding one and within
                                                                  M ns of the design's worst pin-aware endpoint
"""
import argparse
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3trace as tr
import meas
sd, sg = tr.sd, tr.sg
PEN = {"D": 0.0, "CE": 0.31, "S": 0.54, "R": 0.54}


def qnames(m):
    """FF cell -> (wire name, bit index) of a public name of its Q net (deepest hierarchy first)."""
    names = {}
    for nm, nn in m["netnames"].items():
        if nm.startswith("$") or nn.get("hide_name"):
            continue
        off = nn.get("offset", 0)
        for i, b in enumerate(nn["bits"]):
            if isinstance(b, int):
                names.setdefault(b, []).append((nm.lstrip("\\"), i + off))
    out = {}
    for n, c in m["cells"].items():
        if sd.FF_RE.match(c["type"]):
            q = c["connections"].get("Q", [None])[0]
            if q in names:
                out[n] = sorted(names[q], key=lambda x: (-x[0].count("."), len(x[0])))[0]
    return out


def pin_ends(js):
    m, ends, driver, pred = tr.analyse(js)
    per = defaultdict(dict)
    for e in ends:
        cell, pin = e[5].rsplit("/", 1)
        if not sd.FF_RE.match(e[6]):
            continue
        a = e[0] + PEN.get(pin, 0.0)
        if pin not in per[cell] or a > per[cell][pin][0]:
            per[cell][pin] = (a, e)
    return m, per


def summary(js, n=50):
    m, per = pin_ends(js)
    worst = sorted(((max(v.values(), key=lambda x: x[0])[0], c, max(v, key=lambda p: v[p][0])) for c, v in per.items()),
                   reverse=True)
    top = worst[:n]
    return {"worst": top[0][0], "top": statistics.mean(x[0] for x in top), "pins": Counter(x[2] for x in top),
            "ctrl_top": sum(1 for x in top if x[2] != "D")}


def select(js, margin):
    m, per = pin_ends(js)
    qn = qnames(m)
    worst = max(max(x[0] for x in v.values()) for v in per.values())
    pick = defaultdict(set)
    for c, v in per.items():
        bind = max(v, key=lambda p: v[p][0])
        a = v[bind][0]
        if bind == "D" or a < worst - margin or c not in qn:
            continue
        d = v.get("D", (0,))[0]
        kind = "srst" if bind in ("S", "R") else "ce"
        pick[kind].add(qn[c][0])
        for p2 in ("CE", "S", "R"):
            if p2 != bind and p2 in v and v[p2][0] >= worst - margin:
                pick["srst" if p2 in ("S", "R") else "ce"].add(qn[c][0])
    return worst, pick


def esc(name):
    return re.sub(r"([\[\]*?\\])", r"\\\1", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["summary", "select"])
    ap.add_argument("design")
    ap.add_argument("recipe")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--margin", type=float, default=0.6)
    a = ap.parse_args()
    js = sd.netlist(a.design, a.recipe)
    if a.cmd == "summary":
        s = summary(js)
        print(f"{a.design} {a.recipe}: pin-aware worst {s['worst']:.2f}, worst-50 {s['top']:.2f}, pins {dict(s['pins'])}")
        return
    worst, pick = select(js, a.margin)
    lines = [f"{k} {esc(n)}" for k in ("srst", "ce") for n in sorted(pick[k])]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(lines) + "\n")
    print(f"{a.design} {a.recipe}: worst {worst:.2f}, margin {a.margin}: srst {len(pick['srst'])} wires, ce {len(pick['ce'])} wires -> {a.out}")
    for ln in lines[:20]:
        print("  " + ln)


if __name__ == "__main__":
    main()
