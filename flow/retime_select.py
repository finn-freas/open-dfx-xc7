"""Moves for one retiming pass, chosen on a routed build's slack dump (docs/wip/retiming.md).

  retime_select.py DESIGN SEED OUT_MOVES.txt [--win 0.5] [--min-gain 0.2] [--max-moves 100] [--no-fwd] [--no-bwd]
                   [--dir build/rt/scan/scan/<design>_s<seed>]

Endpoints within --win ns of the worst slack; a backward move when the flip-flop's output side has at least
2 x --min-gain more slack than its input side, a forward move at the start flip-flop of the endpoint's worst path
when its input side has that much more slack than its output side (flow/retime_scan.py legality).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import retime_b as rb
import retime_scan as rs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("out")
    ap.add_argument("--win", type=float, default=0.5)
    ap.add_argument("--min-gain", type=float, default=0.2)
    ap.add_argument("--max-moves", type=int, default=100)
    ap.add_argument("--no-fwd", action="store_true")
    ap.add_argument("--no-bwd", action="store_true")
    ap.add_argument("--dir")
    ap.add_argument("--netlist", help="netlist the --dir run was built from (default: the sk_crp netlist)")
    a = ap.parse_args()
    ref = Path(a.dir) if a.dir else rb.ROOT / f"build/rt/scan/scan/{a.design}_s{a.seed}"
    st = json.loads(rb.ctl_status(a.design, a.seed).read_text())
    synth = st["cmd"][st["cmd"].index("--json") + 1]
    nl = rs.Netlist(a.netlist or synth)
    wns, moves = rb.select(nl, ref / "slack.tsv", ref / "routed.json", a.win, a.min_gain, a.max_moves,
                           not a.no_fwd, not a.no_bwd)
    Path(a.out).write_text("".join(m + "\n" for v, m in moves))
    print("%s s%d: WNS %d ps, %d moves (%d bwd, %d fwd)" % (a.design, a.seed, wns, len(moves),
          sum(m.startswith("bwd") for v, m in moves), sum(m.startswith("fwd") for v, m in moves)))


if __name__ == "__main__":
    main()
