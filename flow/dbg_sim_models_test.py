"""Test of the open simulation models of `ofx debug capture --via sim` (ofx/sim/*.v + Yosys's cells_sim.v).

  python3 flow/dbg_sim_models_test.py [--out DIR] [--cycles N] [--neg-cycles N] [--no-negctl]

1. Each memory of flow/dbg_sim_models_test.v is synthesized with synth_xilinx (block RAM) and simulated twice in
   iverilog with the same random stimulus: the RTL, and the netlist with the models `ofx debug` uses (no vendor
   library). Every output must agree on every cycle (once the RTL output is defined), and the netlists together
   must cover the block RAM configurations listed in CONFIG["expect"]. The inputs change between clock edges
   (2.5 ns after / before an edge of clk; the second clock rclk has no edge in common with clk or the stimulus), so
   positive-edge, negative-edge and two-clock memories see no race between stimulus and clock.
2. flow/dbg_sim_models_ref.v runs RAMB18E1 / RAMB36E1 instances directly next to a reference model, for the modes
   synth_xilinx never emits: output register (DO*_REG = 1, REGCE, RSTREG, both RSTREG_PRIORITY values), RSTRAM /
   SRVAL, INIT_A / INIT_B, NO_CHANGE, IS_*_INVERTED and two independent port clocks.
3. Refusals: a cell with no open model, and a block RAM with an unknown WRITE_MODE.
4. Negative control: broken copies of ofx/sim/ofx_bram.v (CONFIG["negctl"]: parity, data, address, write modes,
   output register, pin inversion, RSTRAM; one fault per copy) are run through 2. and 1. with the same netlists;
   each copy must fail at least one memory, else the test is too weak to notice that fault.
Exit status 1 on any failure."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import debug

CONFIG = {
    "src": Path(__file__).resolve().with_suffix(".v"),
    "ref": Path(__file__).resolve().parent / "dbg_sim_models_ref.v",
    "cycles": 20000,
    "neg_cycles": 3000,
    "expect": [
        ("m_tdp18", "RAMB18E1", ['RAM_MODE("TDP")', "READ_WIDTH_A(32'd18)", "READ_WIDTH_B(32'd18)"]),
        ("m_sdp36", "RAMB18E1", ['RAM_MODE("SDP")', "READ_WIDTH_A(32'd36)", "WRITE_WIDTH_B(32'd36)"]),
        ("m_sdp72", "RAMB36E1", ['RAM_MODE("SDP")', "READ_WIDTH_A(32'd72)", "WRITE_WIDTH_B(32'd72)"]),
        ("m_w4", "RAMB18E1", ["READ_WIDTH_A(32'd4)"]),
        ("m_wf9", "RAMB18E1", ['WRITE_MODE_A("WRITE_FIRST")', "WRITE_WIDTH_A(32'd9)"]),
        ("m_be32", "RAMB36E1", ["WRITE_WIDTH_A(32'd36)"]),
        ("m_w1", "RAMB18E1", ["READ_WIDTH_B(32'd1)"]),
        ("m_srst", "RAMB18E1", [r"re:SRVAL_[AB]\(\d+'h0*[1-9a-f]", r"re:\.RSTRAM(ARSTRAM|B)\((?!1'h0)"]),
        ("m_srst36", "RAMB18E1", ['RAM_MODE("SDP")', r"re:SRVAL_[AB]\(\d+'h0*[1-9a-f]",
                                  r"re:\.RSTRAM(ARSTRAM|B)\((?!1'h0)"]),
        ("m_init", "RAMB18E1", [r"re:INIT_[AB]\(\d+'h0*[1-9a-f]"]),
        ("m_nc", "RAMB18E1", [r're:WRITE_MODE_[AB]\("NO_CHANGE"\)']),
        ("m_w2", "RAMB18E1", [r"re:READ_WIDTH_[AB]\(32'd2\)", r"re:WRITE_WIDTH_[AB]\(32'd2\)"]),
        ("m_neg", "RAMB18E1", [r"re:\bINV\b"]),
        ("m_be18", "RAMB18E1", [r"re:WRITE_WIDTH_[AB]\(32'd18\)"]),
    ],
    "two_clocks": ["m_2clk"],
    "origin": {"RAMB18E1": "ofx_bram.v", "RAMB36E1": "ofx_bram.v", "BSCANE2": "ofx_jtag.v",
               "FDRE": "yosys cells_sim.v", "LUT6": "yosys cells_sim.v", "RAM32M": "yosys cells_sim.v",
               "MMCME2_ADV": "ofx_clkgen.v", "FIFO36E1": "ofx_fifo.v", "PCIE_2_1": None},
    "addr": {("m_tdp18", "aa"): "{$random} % 64 * 2", ("m_tdp18", "ab"): "{$random} % 64 * 2 + 1"},
    "clk2": "rclk",
    "negctl": {
        "parity": [("memp[woff / 8 + j] <= dinp[j];", "memp[woff / 8 + j] <= ~dinp[j];")],
        "data": [("mem[woff + i] <= din[i];", "mem[woff + i] <= din[i] ^ (i == 1);")],
        "address": [("loc = roff + i;", "loc = (roff ^ (rd * 2)) + i;")],
        "write_first": [('hit = wr && wmode == "WRITE_FIRST"', "hit = 1'b0")],
        "no_change": [('end else if (wr && wmode == "NO_CHANGE") begin', "end else if (1'b0) begin")],
        "out_register": [('if (doreg && (prio == "RSTREG" ? (rstreg || regce) : regce)) begin',
                          "if (doreg && regce) begin")],
        "inversion": [(".ena(ENARDEN ^ IS_ENARDEN_INVERTED)", ".ena(ENARDEN)")],
        "rstram": [("if (rstram) begin", "if (1'b0) begin")],
    },
}


def ports(hdr):
    ins, outs = [], []
    for m in re.finditer(r"(input|output reg|output)\s*(?:\[(\d+):0\])?\s*([\w ,]+?)(?=,\s*(?:input|output)|$)",
                         hdr.strip()):
        for n in [x.strip() for x in m[3].split(",") if x.strip()]:
            (ins if m[1] == "input" else outs).append((n, int(m[2]) + 1 if m[2] else 1))
    return ins, outs


def tb(name, ins, outs, cycles):
    clocks = ("clk", CONFIG["clk2"])
    L = ["`timescale 1ns/1ps", "module tb;", "  reg clk = 0;"]
    L += [f"  reg [{w - 1}:0] {n} = 0;" for n, w in ins if n != "clk"]
    L += [f"  wire [{w - 1}:0] {n}_r, {n}_n;" for n, w in outs]
    conn = lambda sfx: ", ".join([f".{n}({n})" for n, _ in ins] + [f".{n}({n}_{sfx})" for n, _ in outs])
    L += [f"  {name} u_rtl ({conn('r')});", f"  {name}_net u_net ({conn('n')});", "  always #5 clk = ~clk;"]
    if CONFIG["clk2"] in dict(ins):
        L.append(f"  initial begin #3.3; forever begin {CONFIG['clk2']} = ~{CONFIG['clk2']}; #7; end end")
    L += ["  integer c, bad = 0, cmp = 0;", "  initial begin", "    #2.5;",
          f"    for (c = 0; c < {cycles}; c = c + 1) begin"]
    for n, w in outs:
        L.append(f"      if (^{n}_r !== 1'bx) begin cmp = cmp + 1; if ({n}_r !== {n}_n) begin bad = bad + 1; "
                 f"if (bad < 5) $display(\"MISMATCH cycle %0d {n}: rtl %h netlist %h\", c, {n}_r, {n}_n); end end")
    for n, w in ins:
        if n in clocks:
            continue
        if (name, n) in CONFIG["addr"]:
            L.append(f"      {n} = {CONFIG['addr'][(name, n)]};")
        elif n == "rst":
            L.append(f"      {n} = ($random % 16) == 0;")
        elif n in ("a", "wa", "ra") and w > 6:
            L.append(f"      {n} = {{$random}} % 200;")
        else:
            L.append(f"      {n} = {{$random, $random, $random}};")
    L += ["      #10;", "    end", f"    $display(\"RESULT {name} compared %0d mismatches %0d\", cmp, bad);",
          "    $finish;", "  end", "endmodule", ""]
    return "\n".join(L)


def run_sim(tag, top, files, own, lib, out, plus=()):
    """iverilog + vvp; returns (stdout of vvp or the compile error, {result name: (compared, mismatches)})."""
    vvp = out / f"{tag}.vvp"
    r = subprocess.run([str(debug.CONFIG["iverilog"]), "-g2012", "-o", str(vvp), "-s", top] + [str(f) for f in files]
                       + [str(f) for f in own] + ["-l", str(lib)], capture_output=True, text=True)
    if r.returncode:
        return f"iverilog failed\n{r.stdout[-1500:]}{r.stderr[-1500:]}", {}
    r = subprocess.run([str(debug.CONFIG["vvp"]), "-n", str(vvp)] + list(plus), capture_output=True, text=True)
    res = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"RESULT (\w+) compared (\d+) mismatches (\d+)", r.stdout)}
    return r.stdout, res


def run_all(mems, own, lib, out, netdir, cycles, first_fail=False, report=None):
    """The direct reference check (all its instances), then every memory. Returns [(name, mismatches)] of the
    failed ones (mismatches -1: no result, e.g. a compile error); with first_fail the memories stop at the first
    one with mismatches. report(name, ok, text, stdout) is called per result."""
    failed = []
    text, res = run_sim("ref", "tb_ref", [CONFIG["ref"]], own, lib, out, [f"+cycles={cycles}"])
    if not res:
        res = {"ref": (0, -1)}
    for n, (cmp, bad) in sorted(res.items()):
        ok = cmp > cycles and bad == 0 and "ERROR" not in text
        if report:
            report(n, ok, f"{cmp} outputs compared, {bad} mismatches", text)
        if not ok:
            failed.append((n, bad))
    for name, (ins, outs) in mems.items():
        (out / f"tb_{name}.v").write_text(tb(name, ins, outs, cycles))
        text, res = run_sim(name, "tb", [out / f"tb_{name}.v", CONFIG["src"], netdir / f"{name}_net.v"], own, lib, out)
        cmp, bad = res.get(name, (0, -1))
        ok = cmp > cycles // 2 and bad == 0 and "ERROR" not in text
        if report:
            report(name, ok, f"{cmp} outputs compared, {bad} mismatches" if name in res else "no result", text)
        if not ok:
            failed.append((name, bad))
            if first_fail and bad > 0:
                return failed
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "build" / "dbg_sim_models_test"))
    ap.add_argument("--cycles", type=int, default=CONFIG["cycles"])
    ap.add_argument("--neg-cycles", type=int, default=CONFIG["neg_cycles"])
    ap.add_argument("--no-negctl", action="store_true", help="skip the negative control")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    own, lib, origin = debug.sim_models(out)
    fails = 0
    nets, mems = {}, {}
    for name, hdr in re.findall(r"^module (\w+) \((.*?)\);", CONFIG["src"].read_text(), re.M | re.S):
        mems[name] = ports(hdr)
        ys = out / f"{name}.ys"
        ys.write_text(f"read_verilog {CONFIG['src']}\nsynth_xilinx -flatten -top {name}\nsetundef -zero -params {name}\n"
                      f"rename {name} {name}_net\nwrite_verilog -noattr {out / (name + '_net.v')}\n")
        subprocess.run([str(debug.CONFIG["yosys"]), "-q", "-s", str(ys)], check=True)
        nets[name] = (out / f"{name}_net.v").read_text()

    def report(name, ok, msg, text):
        cells = sorted(set(re.findall(r"^\s+(RAMB\w+)\s", nets.get(name, ""), re.M)))
        where = (f" ({', '.join(cells) or 'no block RAM'}, {', '.join(origin.get(c, '?') for c in cells)})"
                 if name in nets else " (RAMB18E1 / RAMB36E1 against flow/dbg_sim_models_ref.v)")
        print(f"{'PASS' if ok else 'FAIL'} {name}{where}: {msg}")
        for ln in text.splitlines():
            if ln.startswith(("MISMATCH", "ERROR", "iverilog")):
                print("    " + ln)

    fails += len(run_all(mems, own, lib, out, out, a.cycles, report=report))
    for name, cell, needles in CONFIG["expect"]:
        t = nets.get(name, "")
        miss = [n for n in [cell] + needles if not (re.search(n[3:], t) if n.startswith("re:") else n in t)]
        print(f"{'PASS' if not miss else 'FAIL'} {name} covers {cell} {' '.join(needles)}"
              + (f" (missing {miss})" if miss else ""))
        fails += bool(miss)
    for name in CONFIG["two_clocks"]:
        t = nets.get(name, "")
        ca, cb = re.search(r"\.CLKARDCLK\(([^)]*)\)", t), re.search(r"\.CLKBWRCLK\(([^)]*)\)", t)
        ok = bool(ca and cb and ca[1] != cb[1] and "1'h" not in ca[1] + cb[1])
        print(f"{'PASS' if ok else 'FAIL'} {name} covers two port clocks: CLKARDCLK {ca and ca[1]}, "
              f"CLKBWRCLK {cb and cb[1]}")
        fails += not ok
    for cell, want in CONFIG["origin"].items():
        ok = origin.get(cell) == want
        print(f"{'PASS' if ok else 'FAIL'} model of {cell}: {origin.get(cell, 'none')} (expected {want or 'none'})")
        fails += not ok
    fake = out / "refusal.json"
    fake.write_text(json.dumps({"modules": {"top": {"cells": {"a": {"type": "LUT2"}, "b": {"type": "PCIE_2_1"},
                                                               "c": {"type": "$scopeinfo"}}}}}))
    got = debug.sim_cells(fake, "top", origin)
    print(f"{'PASS' if got == ['PCIE_2_1'] else 'FAIL'} cells with no open model reported: {got}")
    fails += got != ["PCIE_2_1"]
    bad_mode = out / "refusal_wmode.v"
    bad_mode.write_text("module tb_wmode;\n  RAMB18E1 #(.READ_WIDTH_A(18), .WRITE_WIDTH_A(18), .WRITE_MODE_A(\"READFIRST\"))"
                        " u ();\n  initial #1 $display(\"RAN ON\");\nendmodule\n")
    text, _ = run_sim("refusal_wmode", "tb_wmode", [bad_mode], own, lib, out)
    ok = "ERROR: RAMB18E1" in text and "WRITE_MODE" in text and "RAN ON" not in text
    print(f"{'PASS' if ok else 'FAIL'} unknown WRITE_MODE refused: "
          + next((ln.strip() for ln in text.splitlines() if "ERROR" in ln or "iverilog" in ln), "no ERROR line"))
    fails += not ok

    if not a.no_negctl:
        bram = next(f for f in own if f.name == "ofx_bram.v")
        for neg, subs in CONFIG["negctl"].items():
            d = out / "negctl" / neg
            d.mkdir(parents=True, exist_ok=True)
            t = bram.read_text()
            missing = [x for x, _ in subs if x not in t]
            for x, y in subs:
                t = t.replace(x, y)
            (d / bram.name).write_text(t)
            mown = [d / bram.name if f == bram else f for f in own]
            failed = [] if missing else run_all(mems, mown, lib, d, out, a.neg_cycles, first_fail=True)
            ref = [f"{n} ({b})" for n, b in failed if n not in mems and b > 0]
            rtl = [f"{n} ({b})" for n, b in failed if n in mems and b > 0]
            err = [n for n, b in failed if b <= 0]
            ok = bool(ref or rtl) and not err
            print(f"{'PASS' if ok else 'FAIL'} negative control {neg}: "
                  + (f"fault text not in ofx_bram.v: {missing}" if missing else
                     f"mismatches in reference instances {', '.join(ref) or 'none'}; first memory against RTL with "
                     f"mismatches: {rtl[0] if rtl else 'none'}" + (f"; no result from {', '.join(err)}" if err else "")))
            fails += not ok
    print(f"dbg_sim_models_test: {'PASSED' if not fails else f'{fails} FAILED'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
