"""
LUT-RAM / SRL timing arcs (docs/wip/lutram-arcs.md): reads nextpnr's -o lutram-timing-dump files and
  (1) summarises the timing class of every LUT-RAM / SRL port (how many are untimed, before / after), and
  (2) with --json, checks every arc nextpnr uses against the generator input it was made from (the Vivado values of
      the cell's configuration and LUT position): clock-to-out and setup at the slow-corner maximum, in ns.
usage: lram_compare.py DUMP... [--json lutram-timing.json] [--label TEXT]
"""
import argparse
import json
import re
from collections import Counter, defaultdict

ARC_RE = re.compile(r"(setup|clk_q)\((posedge|negedge) (\w+)\)=(-?[0-9.]+)(?: hold=(-?[0-9.]+))?|comb\((->|<-) (\w+)\)=(-?[0-9.]+)")


def parse(paths):
    rows = []
    for p in paths:
        for line in open(p):
            t = line.rstrip("\n").split("\t")
            if len(t) < 7:
                continue
            name, orig, bel, variant, port, d, cls = t[:7]
            arcs = t[7] if len(t) > 7 else ""
            rows.append({"cell": name, "orig": orig, "bel": bel, "variant": variant, "port": port, "dir": d,
                         "cls": cls, "arcs": ARC_RE.findall(arcs), "raw": arcs.strip()})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dumps", nargs="+")
    ap.add_argument("--json")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    rows = parse(a.dumps)
    print(f"== {a.label} {len({r['cell'] for r in rows})} LUT-RAM / SRL cells, {len(rows)} connected ports")
    summary = Counter()
    for r in rows:
        timed = "untimed" if not r["arcs"] and r["cls"] not in ("CLOCK_INPUT",) else ""
        summary[(r["orig"], r["port"], r["cls"], timed)] += 1
    for (orig, port, cls, timed), n in sorted(summary.items()):
        print(f"  {n:6d}  {orig:8s} {port:5s} {cls:16s} {timed}")
    untimed_in = sum(n for (o, p, c, t), n in summary.items() if t and c != "CLOCK_INPUT" and p.startswith(("DI", "W")))
    no_clkq = sum(1 for r in rows if r["dir"] == "out" and not any(x[0] == "clk_q" for x in r["arcs"]))
    setup_in = sum(1 for r in rows if r["dir"] == "in" and any(x[0] == "setup" for x in r["arcs"]))
    print(f"  data / write inputs without a setup check: {untimed_in}; with one: {setup_in}; "
          f"outputs without clock-to-out: {no_clkq}")
    sl = defaultdict(list)
    for r in rows:
        m = re.search(r"slack=(-?[0-9.]+)", r["raw"])
        if m:
            grp = "write/data inputs" if r["port"].startswith(("DI", "WA", "WE")) else \
                  "read address inputs" if r["port"].startswith("A") else \
                  "outputs" if r["dir"] == "out" else "other"
            sl[grp].append((float(m.group(1)), r["cell"], r["port"]))
    for grp, v in sorted(sl.items()):
        w = min(v)
        print(f"  worst setup slack through LUT-RAM / SRL {grp}: {w[0]:.3f} ns ({w[1]}.{w[2]}; {len(v)} ports "
              f"on constrained paths)")
    if not a.json:
        return
    ref = json.load(open(a.json))["variants"]
    ok, bad, missing = 0, [], 0
    for r in rows:
        m = re.match(r"SLICE_LUTX_(\w+?)_([A-DX])(_N)?$", r["variant"])
        if not m:
            missing += 1
            continue
        kind, pos, neg = m.group(1), m.group(2), bool(m.group(3))
        v = ref[kind][pos]
        want_q = {(c, to): hi for c, to, lo, hi in v["clk_q"]}
        want_s = {(pin, c): (shi, hhi) for pin, c, slo, shi, hlo, hhi in v["setup_hold"]}
        for kind_arc, edge, clk, val, hold, cdir, other, cval in r["arcs"]:
            if kind_arc == "clk_q":
                w = want_q.get((clk, r["port"]))
            elif kind_arc == "setup":
                w = want_s.get((r["port"], clk), (None,))[0]
            else:
                continue
            if (edge == "negedge") != neg:
                bad.append((r["cell"], r["port"], kind_arc, "edge", edge))
            elif w is None:
                bad.append((r["cell"], r["port"], kind_arc, "not in the input", val))
            elif abs(float(val) * 1000 - w) > 1:
                bad.append((r["cell"], r["port"], kind_arc, f"{float(val) * 1000:.0f} != {w}", r["variant"]))
            else:
                ok += 1
    print(f"  arcs equal to the generator input (Vivado values): {ok}; different: {len(bad)}; "
          f"cells without a LUT-RAM variant: {missing}")
    for b in bad[:20]:
        print("   ", b)


if __name__ == "__main__":
    main()
