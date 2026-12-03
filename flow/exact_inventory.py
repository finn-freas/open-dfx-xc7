"""Which placed cells of a nextpnr run the exact export places (flow/xroute.py), per cell type, in the default mode
and with xroute.CONFIG["lutram_full"] (flow/exact_lr.py), and how many of Vivado's leaf cells are left to Vivado's own
place_design in each mode (docs/wip/exact-import-fix.md "LUT-RAM complete").

usage: exact_inventory.py ROUTED_JSON...   (a nextpnr run dir's <top>_routed.json; its status.json names the netlist)
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xroute

VIVADO_SUBCELLS = {"RAM32M": 8, "RAM64M": 4, "RAM64X1S": 1, "RAM64X1D": 2, "RAM32X1S": 1, "RAM32X1D": 2,
                   "RAM128X1S": 3, "RAM128X1D": 6, "RAM256X1S": 7, "RAM16X1S": 1}


def where(nl, nname, c):
    yc, kind = nl.cmap[nname]
    bel = c["attributes"].get("NEXTPNR_BEL")
    t = c["attributes"].get("X_ORIG_TYPE") or c["type"]
    if kind == "skip" and c["type"] in xroute.CONFIG["skip_types"]:
        return t, "not a cell in Vivado (port / constant)", "-"
    if kind == "skip":
        return t, "IO buffer, nextpnr-made name: not exported (XDC pin)", "xdc"
    if c["type"] in xroute.CONFIG["io_types"]:
        return t, "IO buffer: XDC pin (io_lr.txt checks the site)", "xdc"
    if not bel:
        return t, "unplaced in nextpnr", "-"
    b = bel.split("/")[1]
    if kind == "macro":
        mt = nl.ycells[yc]["type"]
        if mt in xroute.CONFIG["lutram_macros"] and re.match(r"^[A-D][56]LUT$", b):
            return f"{mt}:{t}", "macros.txt", "ours"
        rule = xroute.CONFIG["lutram_macros_full"].get(mt, {})
        ml = re.match(r"^[A-D](6LUT)$", b)
        if (ml and ml.group(1) in rule) or b in rule:
            return f"{mt}:{t}", "macros_lr.txt (lutram_full only)", "lr"
        return f"{mt}:{t}", "NOT exported", "vivado"
    return t, "place.txt", "ours"


def main():
    for rj in sys.argv[1:]:
        rj = Path(rj)
        st = json.loads((rj.parent / "status.json").read_text())
        syn = st["cmd"][st["cmd"].index("--json") + 1]
        top = rj.name[:-len("_routed.json")]
        y = json.loads(Path(syn).read_text())
        if top not in y["modules"]:
            top = max(y["modules"], key=lambda m: len(y["modules"][m].get("cells", {})))
        nl = xroute.Netlist(syn, rj, top)
        rows = Counter()
        for nname, c in nl.ncells.items():
            t, w, _ = where(nl, nname, c)
            rows[(t, w)] += 1
        macros = Counter(c["type"] for c in nl.ycells.values() if c["type"] in VIVADO_SUBCELLS)
        left_default = sum(n * VIVADO_SUBCELLS[t] for t, n in macros.items()
                           if t not in xroute.CONFIG["lutram_macros"])
        left_full = sum(n * VIVADO_SUBCELLS[t] for t, n in macros.items()
                        if t not in xroute.CONFIG["lutram_macros"] and t not in xroute.CONFIG["lutram_macros_full"])
        leaf = sum(1 for c in nl.ycells.values() if c["type"] not in VIVADO_SUBCELLS and c["type"] != "$scopeinfo") + \
            sum(n * VIVADO_SUBCELLS[t] for t, n in macros.items())
        print(f"== {rj}")
        print(f"   yosys LUT-RAM / SRL macros: {dict(macros)}; SRL: "
              f"{dict(Counter(c['type'] for c in nl.ycells.values() if c['type'].startswith('SRL')))}")
        print(f"   Vivado leaf cells of LUT-RAM macros left to Vivado: default {left_default}, lutram_full {left_full} "
              f"(of ~{leaf} yosys leaf cells before nextpnr-made cells)")
        for (t, w), n in sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            print(f"   {n:6d}  {t:28s} {w}")


if __name__ == "__main__":
    main()
