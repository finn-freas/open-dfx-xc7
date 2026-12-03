"""flow/ctl2d_equiv.py shift-register pass, unit cases on hand-made netlists (checker items 63 / 76): a 3-flip-flop
chain on the gold side against one SRL16E (address 2) named like a chain flip-flop on the gate side must prove; the
same with the SRL shortened by one (--mutant srl) must not; the pass must refuse (UNPROVEN) a non-constant address,
a chain of another length, and an SRLC32E with address 31 whose Q31 is used.
Exit 0 when every case holds.   python3 install/ctl2d_equiv_unit.py [REPO]"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "flow"))
import ctl2d_equiv as ce

TOP = {"top": "00000000000000000000000000000001"}
PORTS = {"a": {"direction": "input", "bits": [2]}, "clk": {"direction": "input", "bits": [3]},
         "en": {"direction": "input", "bits": [4]}, "q": {"direction": "output", "bits": [5]},
         "q31": {"direction": "output", "bits": [6]}}
NETS = {n: {"hide_name": 0, "bits": p["bits"], "attributes": {}} for n, p in PORTS.items()}


def ff(d, q, init="0"):
    return {"type": "FDRE", "parameters": {"INIT": init}, "attributes": {},
            "port_directions": {"C": "input", "CE": "input", "D": "input", "R": "input", "Q": "output"},
            "connections": {"C": [3], "CE": [4], "D": [d], "R": ["0"], "Q": [q]}}


def gold(n=3, inits="010"):
    """a -> ff0 -> ff1 -> ... -> q, enable en, INIT per stage"""
    cells, d = {}, 2
    for i in range(n):
        q = 5 if i == n - 1 else 20 + i
        cells[f"ff{i}"] = ff(d, q, inits[i])
        d = q
    nets = dict(NETS)
    for i in range(n - 1):
        nets[f"s{i}"] = {"hide_name": 0, "bits": [20 + i], "attributes": {}}
    return {"modules": {"t": {"attributes": TOP, "ports": {k: v for k, v in PORTS.items() if k != "q31"},
                              "cells": cells, "netnames": {k: v for k, v in nets.items() if k != "q31"}}}}


def srl16(addr, inits="010", name="ff0"):
    """the gate side: one SRL16E named like the gold head flip-flop; INIT bit i = stage i"""
    init = "".join(reversed(inits)).rjust(16, "0")
    abits = [str((addr >> i) & 1) for i in range(4)] if isinstance(addr, int) else [2, "0", "0", "0"]
    c = {"type": "SRL16E", "parameters": {"INIT": init}, "attributes": {},
         "port_directions": {"CLK": "input", "CE": "input", "D": "input", "A0": "input", "A1": "input",
                             "A2": "input", "A3": "input", "Q": "output"},
         "connections": {"CLK": [3], "CE": [4], "D": [2], "Q": [5],
                         **{f"A{i}": [abits[i]] for i in range(4)}}}
    return {"modules": {"t": {"attributes": TOP, "ports": {k: v for k, v in PORTS.items() if k != "q31"},
                              "cells": {name: c}, "netnames": {k: v for k, v in NETS.items() if k != "q31"}}}}


def srlc32_q31(addr):
    """SRLC32E with Q31 used (output q31) and Q on q; the gold side for the refusal only needs the same name"""
    c = {"type": "SRLC32E", "parameters": {"INIT": "0" * 32}, "attributes": {},
         "port_directions": {"CLK": "input", "CE": "input", "D": "input", "A": "input", "Q": "output", "Q31": "output"},
         "connections": {"CLK": [3], "CE": [4], "D": [2], "A": [str((addr >> i) & 1) for i in range(5)], "Q": [5],
                         "Q31": [6]}}
    return {"modules": {"t": {"attributes": TOP, "ports": PORTS, "cells": {"ff0": c}, "netnames": NETS}}}


def run(tag, g, h, want, **kw):
    with tempfile.TemporaryDirectory() as d:
        gp, hp = Path(d) / "g.json", Path(d) / "h.json"
        gp.write_text(json.dumps(g))
        hp.write_text(json.dumps(h))
        rec = ce.prove(gp, hp, Path(d) / "out", **kw)
    v = rec["verdict"]
    ok = v.startswith(want)
    print(f"{'PASS' if ok else 'FAIL'} {tag}: {v[:150]} (want {want})")
    return ok


def main():
    res = [
        run("3-FF chain vs SRL16E address 2 proves", gold(), srl16(2), "PROVEN"),
        run("the same, SRL shortened by one (--mutant srl) does not prove", gold(), srl16(2), "NOT PROVEN", mutant="srl"),
        run("INIT bit of stage 1 changed on the SRL side does not prove", gold(), srl16(2, "000"), "NOT PROVEN"),
        run("non-constant SRL address is refused", gold(), srl16(None), "UNPROVEN"),
        run("chain of 3 against an SRL of length 4 is refused", gold(), srl16(3), "UNPROVEN"),
        run("SRLC32E address 31 with Q31 used is refused", gold(1), srlc32_q31(31), "UNPROVEN"),
    ]
    print(f"== ctl2d_equiv SRL unit: {sum(res)} of {len(res)} hold")
    sys.exit(0 if all(res) else 1)


if __name__ == "__main__":
    main()
