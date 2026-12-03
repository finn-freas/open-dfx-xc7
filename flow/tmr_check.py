"""Timer accuracy: checks of a replay on a generated chipdb against the offline model and of the SDF fix.

  tmr_check.py MODEL.json GUARD NAME...     (replays of NAME under tags rel and cal2)

1. every net arc of the cal2 replay against the model applied to the rel replay's arcs (+ GUARD per imux / byp /
   ctrl pip): the generated chipdb is what was fitted
2. SDF INTERCONNECT against the timer's routed delay (the LUT-input bug), rel and cal2
3. cell arcs and setup values that changed"""
import json, re, statistics, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T
import tmr_model
import tmr_fit as F


def sdf_inter(d):
    ic = re.compile(r"^\(INTERCONNECT (\S+) (\S+) (\([^)]*\)) (\([^)]*\))\)$")
    inter = {}
    for line in open(d.dir / "npr.sdf"):
        m = ic.match(line.strip())
        if m:
            bi, bp = T.unesc(m.group(2)).rsplit("/", 1)
            inter[(bi, bp)] = max(T.tmax(m.group(3)), T.tmax(m.group(4)))
    return inter


def main():
    model = json.loads(Path(sys.argv[1]).read_text())
    guard = float(sys.argv[2])
    model.setdefault("cell", {})["margin"] = 0
    for name in sys.argv[3:]:
        en = T.exact_name(name)
        a, b = T.Design("rel", en), T.Design("cal2", en)
        nd = tmr_model.callbacks(model, a)[0]
        diff, worst = [], Counter()
        for k, x in a.arcs.items():
            y = b.arcs.get(k)
            if y is None or x.ovr:
                continue
            g = guard * sum(1 for nm, _, _ in x.pips if F.pip_class(nm.split("/", 1)[1].partition("/")[0]) in ("imux", "byp", "ctrl")
                            and "." not in nm.split("/", 1)[1].partition("/")[2])
            e = y.total - (nd(k, x) + (g if not x.site_only else 0))
            diff.append(e)
            if abs(e) > 2:
                worst[(k[1][:2], x.site_only, round(e))] += 1
        print(f"{en}: cal2 arc - model(rel arc): n {len(diff)} mean {statistics.mean(diff):+.2f} max |d| {max(abs(x) for x in diff):.0f}; "
              f"arcs off by > 2 ps: {sum(worst.values())} {worst.most_common(6)}")
        for tag, d in (("rel", a), ("cal2", b)):
            inter = sdf_inter(d)
            lut = [inter[k] - x.total for k, x in d.arcs.items() if k in inter and x.phys]
            oth = [inter[k] - x.total for k, x in d.arcs.items() if k in inter and not x.phys and not x.ovr]
            print(f"  {tag}: SDF interconnect - routed delay: LUT inputs n {len(lut)} mean {statistics.mean(lut):+.0f}, differing {sum(1 for v in lut if abs(v) > 0.5)}; "
                  f"other sinks n {len(oth)} differing {sum(1 for v in oth if abs(v) > 0.5)}")
        ch = Counter()
        for k, v in a.iopath.items():
            w = b.iopath.get(k)
            if w is not None and w != v:
                ch[(re.sub(r"\d", "N", k[1]) + ">" + re.sub(r"\d", "N", k[2]), v, w)] += 1
        for k, v in a.setup.items():
            w = b.setup.get(k)
            if w is not None and w != v:
                ch[("setup " + re.sub(r"\d+", "N", k[1]), v, w)] += 1
        print("  cell values rel -> cal2:", [(k[0], k[1], k[2], n) for k, n in ch.most_common(8)])
        ea, eb = a.sta(), b.sta()
        print(f"  Fmax (Python STA, no uncertainty) rel {1e6 / max(ea.values()):.2f} cal2 {1e6 / max(eb.values()):.2f}; nextpnr report cal2 "
              f"{json.loads((b.dir / 'done.json').read_text())['fmax']}")


main()
