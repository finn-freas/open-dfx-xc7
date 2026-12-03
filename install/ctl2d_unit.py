"""ctl2d selection unit cases on hand-made netlists (no bench netlist has such flip-flops): a flip-flop whose enable
comes late through a LUT chain is selected for the CE fold; the same flip-flop with async_reg (on the cell or on its
Q wire), keep, dont_touch or IOB is not; an FDCE with the same late enable is not selected for the CE fold.
Exit 0 when every case holds.   python3 install/ctl2d_unit.py [REPO]"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ofx import ctl2d


def netlist(ff_type="FDRE", cell_attr=None, wire_attr=None):
    """input port a (bit 2) -> 6 LUT1 in a chain -> CE of one flip-flop (Q = wire sync_q, bit 20); D from the port"""
    cells, bit = {}, 2
    for i in range(6):
        cells[f"lut{i}"] = {"type": "LUT1", "parameters": {"INIT": "10"}, "attributes": {},
                            "port_directions": {"I0": "input", "O": "output"},
                            "connections": {"I0": [bit], "O": [10 + i]}}
        bit = 10 + i
    rst = "CLR" if ff_type in ("FDCE", "FDPE") else "R"
    cells["ff"] = {"type": ff_type, "parameters": {"INIT": "0"}, "attributes": dict(cell_attr or {}),
                   "port_directions": {"C": "input", "CE": "input", "D": "input", rst: "input", "Q": "output"},
                   "connections": {"C": [3], "CE": [bit], "D": [2], rst: ["0"], "Q": [20]}}
    nets = {"a": {"hide_name": 0, "bits": [2], "attributes": {}}, "clk": {"hide_name": 0, "bits": [3], "attributes": {}},
            "sync_q": {"hide_name": 0, "bits": [20], "attributes": dict(wire_attr or {})}}
    return {"modules": {"t": {"attributes": {"top": "00000000000000000000000000000001"},
                              "ports": {"a": {"direction": "input", "bits": [2]}, "clk": {"direction": "input", "bits": [3]},
                                        "q": {"direction": "output", "bits": [20]}},
                              "cells": cells, "netnames": nets}}}


def picked(j):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "n.json"
        p.write_text(json.dumps(j))
        return ctl2d.Netlist(p, "t").select()


ok = True
cases = [("plain FDRE, late CE", netlist(), True),
         ("FDRE with async_reg on the cell", netlist(cell_attr={"ASYNC_REG": "TRUE"}), False),
         ("FDRE with async_reg on its Q wire", netlist(wire_attr={"async_reg": "00000000000000000000000000000001"}), False),
         ("FDRE with keep", netlist(cell_attr={"keep": "00000000000000000000000000000001"}), False),
         ("FDRE with dont_touch", netlist(cell_attr={"DONT_TOUCH": "true"}), False),
         ("FDRE with IOB", netlist(cell_attr={"IOB": "TRUE"}), False),
         ("FDCE, late CE (no proven CE fold on asynchronous flip-flops)", netlist("FDCE"), False)]
for what, j, want in cases:
    got = "sync_q" in picked(j)["ce"]
    good = got == want
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} ctl2d selection: {what}: CE fold {'selected' if got else 'not selected'}")
sys.exit(0 if ok else 1)
