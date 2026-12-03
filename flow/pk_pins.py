"""LUT pin assignment policies on one of our placements, for the Vivado timer (exact import: Vivado routes to the
locked pins). Rewrites lockpins.txt of an exact source; sites and bels stay.

  pk_pins.py DESIGN SEED --policy sortn|sortv [--variant ua_dxy]

  sortn : every LUT that is alone on its letter (no 5LUT + 6LUT pair, not a LUT RAM) gets its inputs ordered by
          nextpnr's own post-route setup slack (build/pk/psd/<design>_s<seed>.txt, `-o pin-slack-dump`), the most
          critical input on A6, then A5, A4, A3, A2, A1 (A6 only on a 6LUT bel). LUTs sharing a letter keep our pins.
  sortv : the same with the slack Vivado reports for the pin-lock-free hybrid of the same placement
          (lut_pins.txt of <design>_p5_pknfree_s<seed>_exact) - an oracle for how far ordering by slack can go.
Output: designs/exact/<design>_p5_pk<policy>_s<seed>_exact
"""
import argparse
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pk_mix

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {
    "order": ["A6", "A5", "A4", "A3", "A2", "A1"],
    "psd": ROOT / "build" / "pk" / "psd",
}


def nextpnr_slack(base, design, seed):
    psd = {}
    for ln in (CONFIG["psd"] / f"{design}_s{seed}.txt").read_text().splitlines():
        c, p, s = ln.split("\t")
        psd[(c, p)] = float(s)
    pinmap = json.loads((base / "pinmap.json").read_text())
    out = {}
    for epin, (nc, np_) in pinmap.items():
        if (nc, np_) in psd:
            out[epin] = psd[(nc, np_)]
    return out


def vivado_slack(run):
    out = {}
    for ln in (pk_mix.CONFIG["out"] / run / "lut_pins.txt").read_text().splitlines():
        p = ln.split("\t")
        if len(p) == 4 and p[3]:
            out[f"{p[0]}/{p[1]}"] = float(p[3])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("--policy", required=True, choices=["sortn", "sortv"])
    ap.add_argument("--variant", default="ua_dxy")
    a = ap.parse_args()
    dq = "_dq" if a.design == "rv_mul" else ""
    nname = f"{a.design}_p5_{a.variant}{dq}_s{a.seed}_exact"
    base = pk_mix.CONFIG["src"] / nname
    P, locks = pk_mix.read_n(base)
    locks = {c: dict(x.split(":") for x in lp.split()) for c, lp in locks.items()}
    slack = nextpnr_slack(base, a.design, a.seed) if a.policy == "sortn" else \
        vivado_slack(f"{a.design}_p5_pknfree_s{a.seed}_exact")
    letters = defaultdict(list)
    for c, (s, b) in P.items():
        if b and b.endswith("LUT") and len(b) == 5:
            letters[(s, b[0])].append(c)
    k = Counter()
    new = {}
    for c, lp in locks.items():
        new[c] = dict(lp)
        if c not in P or len(letters[(P[c][0], P[c][1][0])]) != 1 or "/" in c:
            k["kept (shared letter / macro)"] += 1
            continue
        known = [p for p in lp if f"{c}/{p}" in slack]
        if not known:
            k["kept (no slack)"] += 1
            continue
        pins = [x for x in CONFIG["order"] if not (x == "A6" and P[c][1][1] == "5")]
        ins = sorted(lp, key=lambda p: (slack.get(f"{c}/{p}", 1e9), p))
        ass = dict(zip(ins, pins))
        if ass != lp:
            k["LUTs changed"] += 1
            k["inputs moved"] += sum(1 for p in lp if ass[p] != lp[p])
        else:
            k["LUTs already in order"] += 1
        new[c] = ass
    name = f"{a.design}_p5_pk{a.policy}_s{a.seed}_exact"
    dst = pk_mix.CONFIG["src"] / name
    if (pk_mix.CONFIG["out"] / name / "status.txt").exists():
        print("timed already:", name)
        return
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("netlist.edf", "top.txt", "constraints.xdc", "place.txt", "macros.txt"):
        shutil.copy(base / f, dst / f)
    (dst / "mode.txt").write_text("fixed\n")
    (dst / "routes.txt").write_text("")
    (dst / "const_routes.txt").write_text("")
    (dst / "dump.flag").write_text("")
    (dst / "lockpins.txt").write_text("".join(
        "{%s} {%s}\n" % (c, " ".join(f"{p}:{x}" for p, x in lp.items())) for c, lp in new.items()))
    (dst / "pk_info.json").write_text(json.dumps(dict(k, policy=a.policy, slack_pins=len(slack))) + "\n")
    print(name, dict(k), "slack pins", len(slack))


if __name__ == "__main__":
    main()
