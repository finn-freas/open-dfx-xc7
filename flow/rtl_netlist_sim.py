"""Function check of a synthesized netlist against its RTL in a second, independent simulator
(docs/sv-frontend.md): the RTL runs in Verilator (its own SystemVerilog front end, not yosys or slang), the yosys
netlist in Icarus Verilog with yosys' xc7 cell models (block RAM: Xilinx's unisim models from the local Vivado
install, as flow/netlist_randsim.py), both from the same stimulus file: every input except the clock gets a random
value each cycle (resets asserted for the first --reset-cycles cycles, --hold ports fixed), and every output is
written each cycle just before the rising clock edge. Undefined values are 0 on both sides: Verilator runs
with --x-initial 0 --x-assign 0, the netlist gets setundef -zero -params (flip-flop INIT x and don't-care constants
become 0). The two traces must be identical after --skip cycles (unisim's
glbl holds GSR for the first 100 ns).

  rtl_netlist_sim.py --top T --netlist NET.json --rtl F ... [--incdir D ...] [--define X ...] [--clock clk]
      [--reset name ...] [--hold name=value ...] [--cycles 20000] [--seed 1] --out DIR [--run]
--reset: a port held at its active level (low for names ending in n / n_i / ni / _b, else high) for the first
--reset-cycles cycles, inactive afterwards; --hold name=value: a port held at value all the time.
"""
import argparse
import json
import random
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {
    "bin": ROOT / "toolchain/oss-cad-suite/bin",
    "yosys": ROOT / "toolchain/oss-cad-suite/bin/yosys",
    "cells": ROOT / "toolchain/oss-cad-suite/share/yosys/xilinx/cells_sim.v",
    "unisim": Path("/mnt/c/AMDDesignTools/2025.2/Vivado/data/verilog/src"),
    "unisim_cells": ["RAMB18E1", "RAMB36E1"],
    "active_low": r"(_n|_ni|n_i|_b|_rn|rst_n|resetn|rstn)$",
    "verilator_flags": ["--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--x-assign", "0",
                        "--x-initial", "0", "-O2", "--Mdir"],
    "dry_run": True,
}


def ports_of(js, top):
    j = json.loads(Path(js).read_text())
    m = j["modules"][top]
    return [(p, v["direction"], len(v["bits"])) for p, v in m["ports"].items()]


def active_level(name, w):
    return 0 if re.search(CONFIG["active_low"], name) else (1 << w) - 1


def stimulus(ports, a):
    rnd = random.Random(a.seed)
    ins = [(p, w) for p, d, w in ports if d == "input" and p != a.clock]
    hold = dict(h.split("=", 1) for h in a.hold)
    lines = []
    for c in range(a.cycles):
        word = 0
        for p, w in ins:
            if p in hold:
                v = int(hold[p], 0)
            elif p in a.reset:
                v = active_level(p, w) if c < a.reset_cycles else ((1 << w) - 1) ^ active_level(p, w)
            else:
                v = rnd.getrandbits(w)
            word = (word << w) | (v & ((1 << w) - 1))
        lines.append(f"{word:x}")
    return ins, lines


def testbench(top, ins, outs, a, nlines):
    win = sum(w for _, w in ins)
    wout = sum(w for _, w in outs)
    conn = [f".{a.clock}(clk)"]
    pos = win
    decl = []
    for p, w in ins:
        pos -= w
        conn.append(f".{p}(stim_cur[{pos + w - 1}:{pos}])")
    for p, w in outs:
        decl.append(f"  wire [{w - 1}:0] o_{p};")
        conn.append(f".{p}(o_{p})")
    cat = "{" + ", ".join(f"o_{p}" for p, _ in outs) + "}"
    return f"""`timescale 1ns/1ps
module tb;
  reg clk = 0;
  reg [{win - 1}:0] stim [0:{nlines - 1}];
  reg [{win - 1}:0] stim_cur;
  wire [{wout - 1}:0] outs;
{chr(10).join(decl)}
  {top} dut({", ".join(conn)});
  assign outs = {cat};
  integer i, fd;
  initial begin
    $readmemh("stim.hex", stim);
    fd = $fopen("trace.txt", "w");
    stim_cur = stim[0];
    for (i = 0; i < {nlines}; i = i + 1) begin
      #4 $fdisplay(fd, "%0d %h", i, outs);
      #1 clk = 1;
      #1 stim_cur = (i + 1 < {nlines}) ? stim[i + 1] : stim[i];
      #4 clk = 0;
    end
    $fclose(fd);
    $finish;
  end
endmodule
"""


def run(cmd, log, cwd, env=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace", cwd=cwd, env=env)
    Path(log).write_text(r.stdout + r.stderr)
    return r.returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", required=True)
    ap.add_argument("--netlist", required=True)
    ap.add_argument("--rtl", nargs="+", required=True)
    ap.add_argument("--incdir", nargs="*", default=[])
    ap.add_argument("--define", nargs="*", default=[])
    ap.add_argument("--clock", default="clk")
    ap.add_argument("--reset", nargs="*", default=[])
    ap.add_argument("--reset-cycles", type=int, default=20)
    ap.add_argument("--hold", nargs="*", default=[])
    ap.add_argument("--cycles", type=int, default=20000)
    ap.add_argument("--skip", type=int, default=64)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--negctl", type=int, default=0, help="negative control: also simulate the netlist with the INIT "
                    "of this many LUTs inverted; it must mismatch, else the result is FAIL")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if CONFIG["dry_run"] and not a.run:
        print(f"[dry] {a.top}: RTL (Verilator) vs {a.netlist} (Icarus), {a.cycles} cycles -> {out}")
        return
    ports = ports_of(a.netlist, a.top)
    ins, lines = stimulus(ports, a)
    outs = [(p, w) for p, d, w in ports if d == "output"]
    tb = testbench(a.top, ins, outs, a, len(lines))
    res = {}
    for side in ("gold", "gate"):
        d = out / side
        d.mkdir(parents=True, exist_ok=True)
        (d / "stim.hex").write_text("\n".join(lines) + "\n")
        (d / "tb.v").write_text(tb)
        (d / "trace.txt").unlink(missing_ok=True)
    env = {"PATH": f"{CONFIG['bin']}:/usr/bin:/bin", "HOME": str(Path.home())}
    g = out / "gold"
    vflags = [f"-I{x}" for x in a.incdir] + [f"-D{x}" for x in a.define]
    rc = run([CONFIG["bin"] / "verilator"] + CONFIG["verilator_flags"] + [g / "obj", "--top-module", "tb"] + vflags
             + [g / "tb.v"] + a.rtl, g / "verilator.log", g, env)
    if rc == 0:
        rc = run([g / "obj" / "Vtb"], g / "sim.log", g, env)
    res["gold"] = rc
    res["gate"] = gate_sim(Path(a.netlist).resolve(), a.top, out / "gate", env)
    summary = compare(out / "gold", out / "gate", a, res)
    summary["inputs_random"] = len([p for p, _ in ins if p not in a.reset
                                    and p not in dict(x.split("=", 1) for x in a.hold)])
    if a.negctl:
        mut = out / "negctl" / "mutated.json"
        (out / "negctl").mkdir(parents=True, exist_ok=True)
        (out / "negctl" / "stim.hex").write_text("\n".join(lines) + "\n")
        (out / "negctl" / "tb.v").write_text(tb)
        names = mutate(Path(a.netlist), mut, a.top, a.negctl)
        rn = {"gold": res["gold"], "gate": gate_sim(mut, a.top, out / "negctl", env)}
        nc = compare(out / "gold", out / "negctl", a, rn)
        summary["negctl"] = {"luts_inverted": names, "mismatches": nc["mismatches"],
                             "detected": nc["mismatches"] > 0 and rn["gate"] == 0}
        if not summary["negctl"]["detected"]:
            summary["result"] = "FAIL"
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary))
    sys.exit(0 if summary["result"] == "PASS" else 1)


def gate_sim(netlist, top, h, env):
    """The netlist in Icarus: write_verilog after setundef -zero -params, yosys cells_sim.v, unisim block RAM."""
    gv = h / "netlist.v"
    (h / "trace.txt").unlink(missing_ok=True)
    rc = run([CONFIG["yosys"], "-q", "-p", f"read_json {netlist}; hierarchy -top {top}; setundef -zero -params; "
              f"write_verilog -noattr -selected {gv}"], h / "yosys.log", h)
    if rc:
        return rc
    cells = h / "cells.v"
    txt, skip = [], False
    for ln in CONFIG["cells"].read_text().splitlines():
        if any(re.match(rf"module {c}\b", ln) for c in CONFIG["unisim_cells"]):
            skip = True
        if not skip:
            txt.append(ln)
        elif ln.startswith("endmodule"):
            skip = False
    cells.write_text("\n".join(txt) + "\n")
    uni = [CONFIG["unisim"] / "unisims" / f"{c}.v" for c in CONFIG["unisim_cells"]]
    rc = run(["iverilog", "-g2012", "-o", h / "sim.vvp", "-s", "tb", "-s", "glbl", h / "tb.v", gv, cells]
             + uni + [CONFIG["unisim"] / "glbl.v"], h / "iverilog.log", h, env)
    if rc:
        return rc
    return run(["vvp", "-n", h / "sim.vvp"], h / "sim.log", h, env)


def compare(gold, gate, a, res):
    tr = {s: (d / "trace.txt").read_text().splitlines() if (d / "trace.txt").exists() else []
          for s, d in (("gold", gold), ("gate", gate))}
    n = min(len(tr["gold"]), len(tr["gate"]))
    mism = [i for i in range(a.skip, n) if tr["gold"][i] != tr["gate"][i]]
    xs = sum(1 for ln in tr["gate"][a.skip:n] if re.search(r"[xzXZ]", ln.split()[-1]))
    ok = res["gold"] == 0 and res["gate"] == 0 and n == a.cycles and not mism
    return {"top": a.top, "cycles": a.cycles, "compared": max(0, n - a.skip), "mismatches": len(mism),
            "first_mismatches": [(i, tr["gold"][i], tr["gate"][i]) for i in mism[:3]],
            "gate_x_cycles": xs, "distinct_output_words": len(set(ln.split()[-1] for ln in tr["gold"][a.skip:n])),
            "rc": res, "result": "PASS" if ok else "FAIL"}


def mutate(src, dst, top, n):
    """Negative control: the netlist with the INIT of n LUTs (spread over the design) inverted."""
    j = json.loads(src.read_text())
    cells = j["modules"][top]["cells"]
    luts = sorted(k for k, c in cells.items() if c["type"].startswith("LUT") and c["type"] != "LUT1")
    pick = luts[::max(1, len(luts) // n)][:n]
    for k in pick:
        init = cells[k]["parameters"]["INIT"]
        cells[k]["parameters"]["INIT"] = "".join({"0": "1", "1": "0"}.get(b, b) for b in init)
    dst.write_text(json.dumps(j))
    return pick


if __name__ == "__main__":
    main()
