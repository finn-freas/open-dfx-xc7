"""Routed worst paths (Vivado timer, exact import of our placement) classified against our netlist JSON.

  python3 build/syn3/routed.py RUN_DIR NETLIST.json [-n 50]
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--json", required=True)
    ap.add_argument("-n", type=int, default=50)
    ap.add_argument("-v", type=int, default=0)
    ap.add_argument("--whatif", nargs=2, metavar=("END_REGEX", "NS"), help="slack + NS on matching end/pin")
    ap.add_argument("--period", type=float, default=5.0)
    a = ap.parse_args()
    m = sd.top_module(a.json)
    cells = m["cells"]
    vkeys = set(sg.viv_ff_keys(sd.top_module(sd.vref_json(a.runs[0].split("/")[-1].split("_")[3] if False else "rv_soc"))).values()) if False else set()
    keys = meas.ff_keys_all(m, vkeys)
    fam = defaultdict(list)
    allrows = []
    for run in a.runs:
        p = Path(run) / "paths_noicap.txt"
        seen = set()
        rows = []
        for ln in p.read_text().splitlines():
            f = ln.split("\t")
            if len(f) < 4:
                continue
            sl, route, logic = float(f[0]), float(f[1]), float(f[2])
            pins = f[3].split()
            end = pins[-1].rsplit("/", 1)
            if end[0] in seen:
                continue
            seen.add(end[0])
            seq = []
            pinsof = defaultdict(list)
            for x in pins:
                c, pn = x.rsplit("/", 1)
                pinsof[c].append(pn)
                if not seq or seq[-1] != c:
                    seq.append(c)

            def ty(c):
                if c in cells:
                    return cells[c]["type"]
                ps = pinsof[c]
                if any(q.startswith(("S[", "CI", "CO[", "DI[", "CYINIT")) for q in ps):
                    return "CARRY4"
                if any(re.match(r"I\d$", q) for q in ps):
                    return "LUT6"
                return "?"
            types = [ty(c) for c in seq]
            sh = tr.shape([(c, t, None, None, "") for c, t in zip(seq, types)])
            idx = [i for i, t in enumerate(types) if t == "CARRY4"]
            lac = sum(1 for t in types[idx[-1] + 1:-1] if sd.LUT_RE.match(t)) if idx else None
            inv = sum(1 for t in types if t == "INV")
            sk = keys.get(seq[0], cells.get(seq[0], {}).get("type", "?") + ":" + seq[0][-20:])
            ek = keys.get(seq[-1], seq[-1][-30:])
            r = dict(sl=sl, route=route, logic=logic, nets=len(seq) - 1, shape=sh, lac=lac, inv=inv,
                     start=meas.base(sk), end=meas.base(ek), pin=end[1], run=run)
            rows.append(r)
            if len(rows) >= a.n:
                break
        allrows += rows
        if a.whatif:
            rx, dl = re.compile(a.whatif[0]), float(a.whatif[1])
            wns = min(r["sl"] for r in rows)
            w1 = min(r["sl"] + (dl if rx.search(r["end"] + "/" + r["pin"]) else 0) for r in rows)
            print(f"  what-if {a.whatif[0]} +{dl}: WNS {wns:.3f} -> {w1:.3f}, Fmax +{100 * ((a.period - wns) / (a.period - w1) - 1):.2f} %")
        w = rows[0]
        print(f"{Path(run).name}: worst slack {w['sl']:.3f} ({w['start']} -> {w['end']}/{w['pin']}, {w['shape']}, route {w['route']:.2f} logic {w['logic']:.2f})")
    print(f"\nall runs, worst {a.n} distinct endpoints each: n {len(allrows)}")
    print(f"  mean route {statistics.mean(r['route'] for r in allrows):.2f} ns, logic {statistics.mean(r['logic'] for r in allrows):.2f} ns, "
          f"nets {statistics.mean(r['nets'] for r in allrows):.2f}, route per net {statistics.mean(r['route'] / r['nets'] for r in allrows):.2f}")
    print(f"  paths with a LUT after the last carry: {sum(1 for r in allrows if r['lac'])}; with an INV cell: {sum(1 for r in allrows if r['inv'])}; "
          f"with carry: {sum(1 for r in allrows if r['lac'] is not None)}")
    g = defaultdict(list)
    for r in allrows:
        g[(r["start"], r["end"], r["pin"])].append(r)
    print("| start | end | pin | paths | runs with it in the worst 5 | shapes | mean slack | route / logic |")
    print("|---|---|---|---|---|---|---|---|")
    for k, rs in sorted(g.items(), key=lambda kv: -len(kv[1]))[:a.v or 15]:
        top5 = set()
        for run in a.runs:
            rr = [r for r in allrows if r["run"] == run][:5]
            if any((r["start"], r["end"], r["pin"]) == k for r in rr):
                top5.add(run)
        sh = Counter(r["shape"] for r in rs).most_common(2)
        print(f"| {k[0]} | {k[1]} | {k[2]} | {len(rs)} | {len(top5)} | {'; '.join(f'{s} x{c}' for s, c in sh)} | "
              f"{statistics.mean(r['sl'] for r in rs):.3f} | {statistics.mean(r['route'] for r in rs):.2f} / {statistics.mean(r['logic'] for r in rs):.2f} |")


if __name__ == "__main__":
    main()
