"""Apply register-retiming moves to a yosys JSON netlist (synth_xilinx output), strictly (docs/wip/retiming.md).

  retime_apply.py IN.json MOVES.txt OUT.json [--report OUT.txt]

MOVES.txt, one per line:
  bwd <ff>          backward: flip-flop <ff> (FDRE / FDSE) moves from the output of the LUT on its D to every input
                    of that LUT (one new flip-flop per non-constant input). The LUT must drive <ff>'s D only.
  fwd <ff> <lut>    forward: the flip-flops on every non-constant input of <lut> (<ff> among them, one clock, enable
                    and reset net) move to <lut>'s output (one new flip-flop); a flip-flop left without loads is removed.

Initial and reset values are solved exactly from the LUT function and the old values (an INIT of 'x' is the value the
device powers up with: FDRE 0, FDSE 1); a move with no solution, or with a LUT whose INIT has x bits, is refused.
New flip-flops with the same D, clock, enable, reset, type and INIT are merged. Every refusal is reported; nothing
is applied partially (a refused move leaves the netlist as it was).
"""
import argparse
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retime_scan as rs


class Editor:
    def __init__(self, path):
        self.j = json.loads(Path(path).read_text())
        mods = self.j["modules"]
        self.top = [m for m, v in mods.items() if v.get("attributes", {}).get("top")][0]
        self.m = mods[self.top]
        self.cells = self.m["cells"]
        self.maxbit = 1
        for c in self.cells.values():
            for bits in c["connections"].values():
                for b in bits:
                    if not isinstance(b, str):
                        self.maxbit = max(self.maxbit, b)
        for p in self.m["ports"].values():
            for b in p["bits"]:
                if not isinstance(b, str):
                    self.maxbit = max(self.maxbit, b)
        for n in self.m.get("netnames", {}).values():
            for b in n["bits"]:
                if not isinstance(b, str):
                    self.maxbit = max(self.maxbit, b)
        self.serial = 0
        for n in list(self.cells) + list(self.m.get("netnames", {})):
            if n.startswith("$rt$"):
                try:
                    self.serial = max(self.serial, int(n.rsplit("$", 1)[1]))
                except ValueError:
                    pass
        self.reindex()

    def reindex(self):
        self.drv = {}
        self.sinks = defaultdict(list)
        for name, c in self.cells.items():
            dirs = c.get("port_directions", {})
            for p, bits in c["connections"].items():
                for i, b in enumerate(bits):
                    if isinstance(b, str):
                        continue
                    if dirs.get(p) == "output":
                        self.drv[b] = (name, p)
                    else:
                        self.sinks[b].append((name, p, i))
        self.top_out = set()
        for p, v in self.m["ports"].items():
            for b in v["bits"]:
                if isinstance(b, str):
                    continue
                if v["direction"] == "output":
                    self.top_out.add(b)
                else:
                    self.drv[b] = ("$top", p)

    def new_bit(self, name):
        self.maxbit += 1
        b = self.maxbit
        self.m.setdefault("netnames", {})[name] = {"hide_name": 1, "bits": [b], "attributes": {}}
        return b

    def new_name(self, base):
        self.serial += 1
        return "$rt$%s$%d" % (base, self.serial)

    def replace_bit(self, old, new, skip_cell=None):
        for name, c in self.cells.items():
            if name == skip_cell:
                continue
            dirs = c.get("port_directions", {})
            for p, bits in c["connections"].items():
                if dirs.get(p) == "output":
                    continue
                c["connections"][p] = [new if b == old else b for b in bits]
        for p in self.m["ports"].values():
            if p["direction"] == "output":
                p["bits"] = [new if b == old else b for b in p["bits"]]

    def pin(self, cell, port):
        return self.cells[cell]["connections"].get(port, ["x"])[0]

    def add_ff(self, typ, clk, ce, rst, d, q, init, src):
        name = self.new_name("ff")
        assert name not in self.cells, name
        rport = "R" if typ == "FDRE" else "S"
        self.cells[name] = {
            "hide_name": 1, "type": typ,
            "parameters": {"INIT": str(init)},
            "attributes": {"retimed_from": src},
            "port_directions": {"C": "input", "CE": "input", rport: "input", "D": "input", "Q": "output"},
            "connections": {"C": [clk], "CE": [ce], rport: [rst], "D": [d], "Q": [q]},
        }
        return name


def lut_fn(cell):
    return lambda vals: rs.lut_eval(cell, vals)


def solve(cell, target, consts, n):
    for bits in itertools.product((0, 1), repeat=n):
        if any(bits[i] != v for i, v in consts.items()):
            continue
        r = rs.lut_eval(cell, list(bits))
        if r is None:
            return "xinit"
        if r == target:
            return list(bits)
    return None


def reset_net(ed, ff):
    c = ed.cells[ff]
    return c["connections"]["R" if c["type"] == "FDRE" else "S"][0]


def apply_bwd(ed, e, nl_check=True):
    nl = rs.Netlist.__new__(rs.Netlist)
    c = ed.cells.get(e)
    if c is None or c["type"] not in ("FDRE", "FDSE"):
        return "not FDRE/FDSE"
    d = ed.pin(e, "D")
    if isinstance(d, str) or d not in ed.drv:
        return "D undriven/const"
    lut, lport = ed.drv[d]
    if lut == "$top":
        return "D from I/O"
    lc = ed.cells[lut]
    if lc["type"] not in ("LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "INV"):
        return "D not from a LUT"
    if len(ed.sinks[d]) != 1 or d in ed.top_out:
        return "LUT drives more than the flip-flop"
    q = ed.pin(e, "Q")
    if q in ed.top_out or len(ed.sinks[q]) > 20:
        return "Q fanout / I/O"
    clk, ce, rst = ed.pin(e, "C"), ed.pin(e, "CE"), reset_net(ed, e)
    if q in (ce, rst) or d in (ce, rst):
        return "enable / reset of the flip-flop is its own Q or D net"
    ins = rs.lut_inputs(lc)
    consts = {}
    for k, p in enumerate(ins):
        b = ed.pin(lut, p)
        if isinstance(b, str):
            if b not in "01":
                return "LUT input x"
            consts[k] = int(b)
        else:
            sd = ed.drv.get(b)
            if sd is None or sd[0] == "$top" or ed.cells[sd[0]]["type"] in ("IBUF",):
                return "LUT input from I/O"
            if ed.cells[sd[0]]["type"] in rs.FF_TYPES and ed.pin(sd[0], "C") != clk:
                return "LUT input from another clock"
    init = rs.ff_init(c)
    v = solve(lc, init, consts, len(ins))
    if v in (None, "xinit"):
        return "INIT unsolvable" if v is None else "LUT INIT has x"
    rst_used = rst != "0"
    if rst_used:
        w = solve(lc, rs.ff_srval(c), consts, len(ins))
        if w in (None, "xinit"):
            return "reset value unsolvable"
    new = []
    for k, p in enumerate(ins):
        if k in consts:
            continue
        b = ed.pin(lut, p)
        nq = ed.new_bit(ed.new_name("q"))
        typ = ("FDSE" if w[k] else "FDRE") if rst_used else "FDRE"
        ff = ed.add_ff(typ, clk, ce, rst if rst_used else "0", b, nq, v[k], "bwd " + e)
        lc["connections"][p] = [nq]
        new.append(ff)
    del ed.cells[e]
    ed.replace_bit(q, d)
    ed.reindex()
    return new


def apply_fwd(ed, s, lut):
    lc = ed.cells.get(lut)
    if lc is None or lc["type"] not in ("LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "INV"):
        return "not a LUT"
    c = ed.cells.get(s)
    if c is None or c["type"] not in ("FDRE", "FDSE"):
        return "not FDRE/FDSE"
    clk, ce, rst = ed.pin(s, "C"), ed.pin(s, "CE"), reset_net(ed, s)
    ins = rs.lut_inputs(lc)
    regs = []
    vals_init, vals_sr = [], []
    for p in ins:
        b = ed.pin(lut, p)
        if isinstance(b, str):
            if b not in "01":
                return "LUT input x"
            vals_init.append(int(b))
            vals_sr.append(int(b))
            regs.append(None)
            continue
        sd = ed.drv.get(b)
        if sd is None or sd[0] == "$top" or sd[1] != "Q" or ed.cells[sd[0]]["type"] not in ("FDRE", "FDSE"):
            return "LUT input not from a FDRE/FDSE"
        r = sd[0]
        if (ed.pin(r, "C"), ed.pin(r, "CE"), reset_net(ed, r)) != (clk, ce, rst):
            return "control sets differ"
        if ed.cells[r].get("attributes", {}).keys() & rs.BAD_ATTRS:
            return "attribute"
        regs.append(r)
        vals_init.append(rs.ff_init(ed.cells[r]))
        vals_sr.append(rs.ff_srval(ed.cells[r]))
    if s not in regs:
        return "flip-flop is not on the LUT"
    o = ed.pin(lut, "O")
    if o in (ce, rst):
        return "enable / reset of the registers is the LUT's output"
    if o in ed.top_out:
        return "LUT drives I/O"
    for sn, sp, _ in ed.sinks[o]:
        if ed.cells[sn]["type"] in ("OBUF", "OBUFT"):
            return "LUT drives I/O"
    init = rs.lut_eval(lc, vals_init)
    if init is None:
        return "LUT INIT has x"
    rst_used = rst != "0"
    typ = "FDRE"
    if rst_used:
        srv = rs.lut_eval(lc, vals_sr)
        if srv is None:
            return "LUT INIT has x"
        typ = "FDSE" if srv else "FDRE"
    m = ed.new_bit(ed.new_name("q"))
    ed.replace_bit(o, m)
    ff = ed.add_ff(typ, clk, ce, rst if rst_used else "0", o, m, init, "fwd " + s)
    ed.reindex()
    for p, r in zip(ins, regs):
        if r is None:
            continue
        lc["connections"][p] = [ed.pin(r, "D")]
    ed.reindex()
    removed = []
    for r in set(x for x in regs if x is not None):
        q = ed.pin(r, "Q")
        if not ed.sinks[q] and q not in ed.top_out:
            del ed.cells[r]
            removed.append(r)
    ed.reindex()
    return [ff]


def merge(ed):
    """merge new flip-flops that are identical (same type, D, clock, enable, reset, INIT)"""
    groups = defaultdict(list)
    for n, c in ed.cells.items():
        if n.startswith("$rt$ff$"):
            k = (c["type"], ed.pin(n, "D"), ed.pin(n, "C"), ed.pin(n, "CE"), reset_net(ed, n), c["parameters"]["INIT"])
            groups[k].append(n)
    merged = 0
    for k, ns in groups.items():
        keep = ns[0]
        for n in ns[1:]:
            q = ed.pin(n, "Q")
            del ed.cells[n]
            ed.replace_bit(q, ed.pin(keep, "Q"))
            merged += 1
    ed.reindex()
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("moves")
    ap.add_argument("out")
    ap.add_argument("--report")
    a = ap.parse_args()
    ed = Editor(a.inp)
    lines = []
    ok = bad = 0
    for line in Path(a.moves).read_text().splitlines():
        f = line.split()
        if not f or f[0].startswith("#"):
            continue
        snap = json.dumps(ed.m)
        try:
            r = apply_bwd(ed, f[1]) if f[0] == "bwd" else apply_fwd(ed, f[1], f[2])
        except KeyError as ex:
            r = "missing " + str(ex)
        if isinstance(r, str):
            ed.m.clear()
            ed.m.update(json.loads(snap))
            ed.cells = ed.m["cells"]
            ed.reindex()
            lines.append("REFUSED %s: %s" % (line.strip(), r))
            bad += 1
        else:
            lines.append("APPLIED %s -> %d new flip-flop(s)" % (line.strip(), len(r)))
            ok += 1
    mg = merge(ed)
    lines.append("applied %d, refused %d, merged %d identical new flip-flops" % (ok, bad, mg))
    Path(a.out).write_text(json.dumps(ed.j))
    txt = "\n".join(lines) + "\n"
    if a.report:
        Path(a.report).write_text(txt)
    sys.stdout.write(txt)


if __name__ == "__main__":
    main()
