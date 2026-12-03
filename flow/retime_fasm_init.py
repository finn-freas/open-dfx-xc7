"""Check the power-up value of every flip-flop the retiming added, in the FASM (docs/wip/retiming.md).

  retime_fasm_init.py ROUTED.json OUT.fasm

For each cell named $rt$ff$* on a SLICE flip-flop bel: INIT 0 must have the bel's ZINI bit, INIT 1 must not
(fasm.cc: ZINI = power-up 0); FDRE must have ZRST, FDSE must not. Exit 1 on any mismatch.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import region


def main():
    grid = region.load_grid()
    site_tile = {}
    for tname, t in grid.items():
        sl = sorted((s for s, ty in t.get("sites", {}).items() if s.startswith("SLICE_")),
                    key=lambda s: int(re.match(r"SLICE_X(\d+)", s).group(1)))
        for i, s in enumerate(sl):
            site_tile[s] = (tname, t["sites"][s], i)
    rj = json.load(open(sys.argv[1]))
    cells = rj["modules"][list(rj["modules"])[0]]["cells"]
    lines = set(l.strip() for l in open(sys.argv[2]) if l.strip() and not l.startswith("#"))
    ok = bad = 0
    for n, c in cells.items():
        if not n.startswith("$rt$ff$"):
            continue
        bel = c["attributes"].get("NEXTPNR_BEL", "")
        site, b = bel.split("/")
        tname, stype, i = site_tile[site]
        pre = "%s.%s_X%d.%s." % (tname, stype, i, b)
        zini = (pre + "ZINI") in lines
        zrst = (pre + "ZRST") in lines
        init = str(c["parameters"].get("INIT", "x"))[-1]
        typ = c["attributes"].get("X_ORIG_TYPE")
        if zini != (init == "0") or zrst != (typ == "FDRE"):
            print("MISMATCH", n, bel, pre, "INIT", init, typ, "ZINI", zini, "ZRST", zrst)
            bad += 1
        else:
            ok += 1
    print("new flip-flops: %d with power-up value and reset type as in the netlist, %d mismatches" % (ok, bad))
    sys.exit(1 if bad or not ok else 0)


if __name__ == "__main__":
    main()
