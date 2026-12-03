#!/usr/bin/env python3
"""Count the clocked cells of yosys JSON netlists whose clock is inverted at the cell:
- flip-flops: FD*_1, IS_C_INVERTED = 1, or an inverter (INV, LUT1 INIT 01) on C that the packer folds;
- SRL / LUT-RAM with IS_CLK_INVERTED / IS_WCLK_INVERTED;
- block RAM with an IS_CLK*_INVERTED parameter set;
- DSP48E1 with IS_CLK_INVERTED;
- I/O logic (IDDR, ODDR, ISERDESE2, OSERDESE2) with IS_C_INVERTED / IS_CLK_INVERTED / IS_CLKDIV_INVERTED;
- latches (LDCE, LDPE) with IS_G_INVERTED.
usage: negedge_count.py [--affected] NETLIST.json...   (one line per netlist module; --affected prints only those
with a non-zero inverted count; the last line gives the totals)"""
import json
import sys
from pathlib import Path

FF = {"FDRE", "FDSE", "FDCE", "FDPE"}
FF_N = {"FDRE_1", "FDSE_1", "FDCE_1", "FDPE_1"}
IOL = {"IDDR", "ODDR", "ISERDESE2", "OSERDESE2", "IDDR_2CLK"}


def truthy(v):
    if isinstance(v, int):
        return v != 0
    s = str(v).strip()
    return s not in ("", "FALSE", "false") and "1" in s.split("'")[-1].lstrip("bdh")


def count(path):
    j = json.loads(Path(path).read_text())
    if not isinstance(j, dict) or "modules" not in j:
        return []
    rows = []
    for name, m in j["modules"].items():
        cells = m.get("cells", {})
        if m.get("attributes", {}).get("blackbox") or m.get("attributes", {}).get("whitebox"):
            continue
        if not any(c["type"] in FF | FF_N or c["type"].startswith(("RAMB", "DSP48")) for c in cells.values()):
            continue
        inv_out = set()
        for c in cells.values():
            init = str(c.get("parameters", {}).get("INIT", ""))
            if c["type"] == "INV" or (c["type"] == "LUT1" and init in ("01", "1")):
                inv_out.update(b for b in c["connections"].get("O", []) if isinstance(b, int))
        n = dict(ff=0, ff_neg=0, ff_inv=0, srl=0, srl_neg=0, ram=0, ram_neg=0, bram=0, bram_neg=0, dsp=0, dsp_neg=0,
                 iol=0, iol_neg=0, latch=0, latch_neg=0)
        for c in cells.values():
            t, p = c["type"], c.get("parameters", {})
            if t in FF | FF_N:
                n["ff"] += 1
                clk = c["connections"].get("C", [None])[0]
                n["ff_neg"] += t in FF_N or truthy(p.get("IS_C_INVERTED", 0))
                n["ff_inv"] += clk in inv_out
            elif t.startswith("SRL"):
                n["srl"] += 1
                n["srl_neg"] += truthy(p.get("IS_CLK_INVERTED", 0))
            elif t.startswith("RAMB"):
                n["bram"] += 1
                n["bram_neg"] += any(truthy(v) for k, v in p.items() if k.startswith("IS_CLK") and k.endswith("_INVERTED"))
            elif t.startswith("RAM"):
                n["ram"] += 1
                n["ram_neg"] += truthy(p.get("IS_WCLK_INVERTED", p.get("IS_CLK_INVERTED", 0)))
            elif t.startswith("DSP48"):
                n["dsp"] += 1
                n["dsp_neg"] += truthy(p.get("IS_CLK_INVERTED", 0))
            elif t in IOL:
                n["iol"] += 1
                n["iol_neg"] += any(truthy(p.get(k, 0)) for k in ("IS_C_INVERTED", "IS_CLK_INVERTED", "IS_CLKDIV_INVERTED"))
            elif t in ("LDCE", "LDPE"):
                n["latch"] += 1
                n["latch_neg"] += truthy(p.get("IS_G_INVERTED", 0))
        rows.append((name, n))
    return rows


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--affected"]
    if len(args) == 1 and args[0].startswith("@"):
        args = Path(args[0][1:]).read_text().split()
    only = "--affected" in sys.argv
    print("netlist | module | FF (falling-edge, inverter on C) | SRL (inv) | LUT-RAM (inv) | BRAM (inv) | DSP (inv) | "
          "I/O logic (inv) | latch (inv gate)")
    total = hit = bad = 0
    for f in args:
        try:
            rows = count(f)
        except Exception:
            bad += 1
            continue
        for name, n in rows:
            total += 1
            inv = (n["ff_neg"] + n["ff_inv"] + n["srl_neg"] + n["ram_neg"] + n["bram_neg"] + n["dsp_neg"] + n["iol_neg"] +
                   n["latch_neg"])
            hit += inv > 0
            if only and inv == 0:
                continue
            print(f"{f} | {name} | {n['ff']} ({n['ff_neg']}, {n['ff_inv']}) | {n['srl']} ({n['srl_neg']}) | "
                  f"{n['ram']} ({n['ram_neg']}) | {n['bram']} ({n['bram_neg']}) | {n['dsp']} ({n['dsp_neg']}) | "
                  f"{n['iol']} ({n['iol_neg']}) | {n['latch']} ({n['latch_neg']})")
    print(f"{total} netlist module(s) in {len(args)} file(s) ({bad} unreadable), {hit} with an inverted clock pin")
