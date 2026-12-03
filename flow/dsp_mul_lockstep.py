"""Lockstep simulation of rv_mul / rv_big with a firmware that MULTIPLIES (docs/wip/dsp-pipeline-default.md).

The bench firmware (build/qor/src/<d>_p5/main.hex, used by flow/qor_area_sim.sh and flow/retime_check.py --sim) has
no RV32M instruction: it never reaches picorv32's fast multiplier, so its lockstep runs say nothing about the DSP48E1s.
This bench swaps in a hand-assembled firmware (no RISC-V toolchain needed) that runs MUL, MULH, MULHSU and MULHU on
corner operands (0x80000000, 0xffffffff, 0, 1, 0x7fffffff) and then on two xorshift32 streams, and writes every
32-bit result nibble by nibble to the LED register. The design is synthesized twice with ofx's yosys script
(this tree's ofx/defaults.py, the yosys and the plugins of the install --prefix, synth_depth "auto" decided as `ofx
build` does): dsp_pipeline off (gold) and on (gate); both netlists run in lockstep from power-up (Icarus and yosys
cells_sim.v of the install, flip-flops without INIT at their configured value) and led / uart are compared on every
cycle from the first. Also a self-check: the RTL with the same firmware against the gold netlist, and the products
the RTL computes against Python's. Netlists and simulations go to --out (default build/dq/mulfw<tag>; a netlist
already there is reused).

  python3 flow/dsp_mul_lockstep.py [--designs rv_mul rv_big] [--cycles 300000] [--prefix DIR] [--plugins DIR]
                                   [--out DIR] [--tag TAG]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flow"))
sys.path.insert(0, str(ROOT))
from ofx import defaults

PREFIX = Path(os.environ.get("OFX_PREFIX", str(Path.home() / "ofx-test" / "prefix")))
YOSYS = BIN = CELLS_SIM = None


def use_prefix(prefix):
    """the yosys, Icarus and cells_sim.v of the install's oss-cad-suite"""
    global YOSYS, BIN, CELLS_SIM
    ocs = Path(prefix) / "opt" / "oss-cad-suite"
    YOSYS = ocs / "bin" / "yosys"
    BIN = ocs / "bin"
    CELLS_SIM = ocs / "share" / "yosys" / "xilinx" / "cells_sim.v"
    for p in (YOSYS, BIN / "iverilog", BIN / "vvp", CELLS_SIM):
        if not p.exists():
            sys.exit(f"{p} missing: --prefix {prefix} is not an ofx install with its oss-cad-suite")


PRIMS = [ROOT / "designs/rv_soc/tb/gl_ramb36e1.v", ROOT / "designs/rv_soc/tb/icape2_model.v"]
TOP = {"rv_mul": "qor_rv_mul", "rv_big": "qor_rv_big"}
REG = {"zero": 0, "t0": 5, "t1": 6, "s0": 8, "a0": 10, "a1": 11}
CORNERS = [0x80000000, 0xFFFFFFFF, 0, 1, 0x7FFFFFFF, 0x0001FFFF, 0xFFFE0000]


def r_type(f7, rs2, rs1, f3, rd, op=0x33):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def i_type(imm, rs1, f3, rd, op=0x13):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def lui(rd, imm20):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | 0x37


def sw(rs2, rs1, imm):
    return (((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (2 << 12) | ((imm & 0x1F) << 7) | 0x23


def jal(rd, off):
    o = off & 0x1FFFFF
    return (((o >> 20) & 1) << 31) | (((o >> 1) & 0x3FF) << 21) | (((o >> 11) & 1) << 20) | (((o >> 12) & 0xFF) << 12) | (rd << 7) | 0x6F


def li(rd, v):
    v &= 0xFFFFFFFF
    hi = ((v + 0x800) >> 12) & 0xFFFFF
    lo = v - ((hi << 12) & 0xFFFFFFFF)
    lo = ((lo + 0x800) & 0xFFF) - 0x800
    return [lui(rd, hi), i_type(lo, rd, 0, rd)]


def products(a, b):
    sa = a - (1 << 32) if a >> 31 else a
    sb = b - (1 << 32) if b >> 31 else b
    return [(a * b) & 0xFFFFFFFF, ((sa * sb) >> 32) & 0xFFFFFFFF, ((sa * b) >> 32) & 0xFFFFFFFF, ((a * b) >> 32) & 0xFFFFFFFF]


def body():
    """the four products of a0, a1 written nibble by nibble to the LED register (s0 = 0x10000000)"""
    w = []
    for f3 in (0, 1, 2, 3):
        w.append(r_type(1, REG["a1"], REG["a0"], f3, REG["t1"]))
        for _ in range(8):
            w.append(sw(REG["t1"], REG["s0"], 0))
            w.append(i_type(4, REG["t1"], 5, REG["t1"]))
    return w


def xorshift(rd):
    t0 = REG["t0"]
    return [i_type(13, rd, 1, t0), r_type(0, t0, rd, 4, rd), i_type(17, rd, 5, t0), r_type(0, t0, rd, 4, rd),
            i_type(5, rd, 1, t0), r_type(0, t0, rd, 4, rd)]


def firmware():
    """word 0: lui s0; word 1: jump over the subroutine; subroutine `body; ret`; main: corner pairs, then the loop"""
    sub = body() + [i_type(0, 1, 0, 0, op=0x67)]
    w = [lui(REG["s0"], 0x10000), jal(0, (2 + len(sub) - 1) * 4)] + sub
    call = lambda: jal(1, (2 - len(w)) * 4)
    for a in CORNERS:
        for b in CORNERS:
            w += li(REG["a0"], a) + li(REG["a1"], b)
            w.append(call())
    w += li(REG["a0"], 0x12345678) + li(REG["a1"], 0x9ABCDEF1)
    loop = len(w)
    w += xorshift(REG["a0"]) + xorshift(REG["a1"]) + xorshift(REG["a1"])
    w.append(call())
    w.append(jal(0, (loop - len(w)) * 4))
    assert len(w) <= 2048, len(w)
    return w + [0x00000013] * (2048 - len(w))


def expected_leds(n):
    """the LED nibble sequence the firmware writes (first n values)"""
    out = []

    def emit(a, b):
        for p in products(a, b):
            for k in range(8):
                out.append((p >> (4 * k)) & 0xF)
    for a in CORNERS:
        for b in CORNERS:
            emit(a, b)
    x, y = 0x12345678, 0x9ABCDEF1

    def xs(v):
        v ^= (v << 13) & 0xFFFFFFFF
        v ^= v >> 17
        v ^= (v << 5) & 0xFFFFFFFF
        return v
    while len(out) < n:
        x = xs(x)
        y = xs(xs(y))
        emit(x, y)
    return out[:n]


def synth(src, top, out, dsp, plugins):
    js, v = out / "net.json", out / "net.v"
    if v.exists():
        return v
    out.mkdir(parents=True, exist_ok=True)
    opts = dict(defaults.CONFIG["defaults"], dsp_pipeline=dsp)
    xdc = src / "constraints.xdc"
    auto = defaults.auto_scripts(opts, xdc, plugins)
    files = " ".join(sorted(f.name for f in src.glob("*.v")))

    def run(s, mapping="first"):
        dst = out / f"net.{mapping}.json"
        ys = f"read_verilog -sv {files}; {(s or defaults.SYNTH).replace('{top}', top)}; write_json {dst}"
        r = subprocess.run([str(YOSYS), "-p", ys], capture_output=True, text=True, cwd=str(src))
        (out / f"yosys.{mapping}.log").write_text(r.stdout + r.stderr)
        if r.returncode != 0:
            sys.exit(f"yosys failed {out} ({mapping})")
        return dst
    first = run(auto["synth"])
    chosen, _, mapping, why = defaults.auto_mapping(auto, defaults.netlist_info(first, top)["types"], top, first, run)
    shutil.copyfile(chosen, js)
    (out / "why.txt").write_text(f"{mapping}: {why}\n")
    side = "gate" if dsp else "gold"
    r = subprocess.run([str(YOSYS), "-q", "-p", f"read_json {js}; delete t:$scopeinfo; rename {top} {side}_top; "
                        f"write_verilog -noattr {out / 'raw.v'}"], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"write_verilog failed {out}: {r.stderr[-500:]}")
    t = (out / "raw.v").read_text()

    def fix(m):
        one = m.group(1).startswith(("FDSE", "FDPE"))
        return re.sub(r"\.INIT\(1'hx\)", ".INIT(1'h%d)" % one, m.group(0))
    v.write_text(re.sub(r"\b(FD[RSCP]E(?:_1)?) #\((.*?)\)", fix, t, flags=re.S))
    return v


TB = """`timescale 1ns / 1ps
module tb;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    wire tx_a, tx_b; wire [3:0] led_a, led_b;
    gold_top g(.clk(clk), .uart_txd_in(1'b1), .uart_rxd_out(tx_a), .led(led_a));
    gate_top h(.clk(clk), .uart_txd_in(1'b1), .uart_rxd_out(tx_b), .led(led_b));
    integer cyc = 0, mism = 0, writes = 0, f;
    reg [3:0] led_q = 4'd0;
    initial f = $fopen("LEDS", "w");
    always @(negedge clk) begin
        cyc = cyc + 1;
        if (tx_a !== tx_b || led_a !== led_b) begin
            mism = mism + 1;
            if (mism <= 5) $display("LOCKSTEP-MISMATCH cycle %0d tx %b %b led %h %h", cyc, tx_a, tx_b, led_a, led_b);
        end
        if (g.io_en && g.io_wr && g.mem_addr[4:2] == 3'd0) begin
            writes = writes + 1;
            $fwrite(f, "%h\\n", g.mem_wdata[3:0]);
        end
        if (cyc == CYCLES) begin
            $display("LOCKSTEP cycles %0d mismatches %0d led_writes %0d", cyc, mism, writes);
            $fclose(f);
            $finish;
        end
    end
endmodule
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--designs", nargs="*", default=["rv_mul", "rv_big"])
    ap.add_argument("--cycles", type=int, default=300000)
    ap.add_argument("--prefix", default=str(PREFIX), help="the ofx install whose yosys, plugins and Icarus are used")
    ap.add_argument("--plugins", help="yosys plugin directory (default: the --prefix's)")
    ap.add_argument("--out", help="work directory (default build/dq/mulfw<tag>)")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    prefix = Path(a.prefix).resolve()
    use_prefix(prefix)
    plugins = Path(a.plugins or prefix / defaults.CONFIG["plugins"]).resolve()
    out = Path(a.out).resolve() if a.out else ROOT / "build" / "dq" / f"mulfw{a.tag}"
    print(f"defaults {Path(defaults.__file__).resolve()}, yosys {YOSYS}, plugins {plugins}, out {out}", flush=True)
    fw = firmware()
    ok_all = True
    for d in a.designs:
        base = out / d
        src = base / "src"
        if not src.exists():
            shutil.copytree(ROOT / "build" / "qor" / "src" / f"{d}_p5", src,
                            ignore=shutil.ignore_patterns("*.txt", "*.aig"))
            (src / "top.txt").write_text(TOP[d] + "\n")
            (src / "main.hex").write_text("".join(f"{x:08x}\n" for x in fw))
        vg = synth(src, TOP[d], base / "off", False, plugins)
        vh = synth(src, TOP[d], base / "on", True, plugins)
        res = {}
        for gold, gate in ((vg, vh),):
            lib = base / "cells_sim_lib.v"
            if not lib.exists():
                over = [re.search(r"^module (\w+)", p.read_text(), re.M).group(1) for p in PRIMS]
                txt, keep, skip = CELLS_SIM.read_text().splitlines(), [], False
                for ln in txt:
                    m = re.match(r"^module (\w+)", ln)
                    if m and m.group(1) in over:
                        skip = True
                    if not skip:
                        keep.append(ln)
                    if skip and ln.startswith("endmodule"):
                        skip = False
                lib.write_text("\n".join(keep) + "\n")
            rtl_gold = base / "rtl_gold.v"
            rtl = "".join((src / f).read_text() for f in sorted(p.name for p in src.glob("*.v")))
            rtl_gold.write_text(rtl.replace(f"module {TOP[d]} ", "module rtl_top "))
            runs = {}
            for tag2, gmod, hmod, files in (("rtl_vs_off", "rtl_top", "gold_top", [rtl_gold, gold]),
                                             ("off_vs_on", "gold_top", "gate_top", [gold, gate])):
                t = TB.replace("CYCLES", str(a.cycles)).replace("LEDS", str(base / f"leds_{tag2}.txt"))
                t = t.replace("gold_top g(", f"{gmod} g(").replace("gate_top h(", f"{hmod} h(")
                if gmod != "rtl_top":
                    t = t.replace("if (g.io_en && g.io_wr && g.mem_addr[4:2] == 3'd0) begin", "if (1'b0) begin")
                tbf = base / f"tb_{tag2}.v"
                tbf.write_text(t)
                vvp = base / f"{tag2}.vvp"
                cmd = [str(BIN / "iverilog"), "-g2012", "-o", str(vvp), "-s", "tb", str(tbf)] + [str(x) for x in files] + \
                      [str(lib)] + [str(p) for p in PRIMS]
                r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(src))
                if r.returncode:
                    sys.exit(f"iverilog {tag2}: {r.stdout[-1500:]}{r.stderr[-1500:]}")
                r = subprocess.run([str(BIN / "vvp"), "-n", str(vvp)], capture_output=True, text=True, cwd=str(src))
                (base / f"{tag2}.log").write_text(r.stdout + r.stderr)
                vvp.unlink(missing_ok=True)
                m = re.search(r"LOCKSTEP cycles (\d+) mismatches (\d+) led_writes (\d+)", r.stdout)
                runs[tag2] = {"cycles": int(m.group(1)), "mismatches": int(m.group(2)), "led_writes": int(m.group(3))} if m \
                    else {"error": r.stdout[-500:] + r.stderr[-500:]}
            got = [int(x, 16) for x in (base / "leds_rtl_vs_off.txt").read_text().split()] \
                if (base / "leds_rtl_vs_off.txt").exists() else []
            exp = expected_leds(len(got))
            runs["rtl_products_vs_python"] = {"compared_nibbles": len(got), "products": len(got) // 8,
                                              "equal": got == exp}
            res = runs
        ok = all(r.get("mismatches", 1) == 0 for k, r in res.items() if k != "rtl_products_vs_python") and \
            res["rtl_products_vs_python"]["equal"] and res["rtl_products_vs_python"]["products"] > 100
        ok_all &= ok
        (base / "result.json").write_text(json.dumps(res, indent=1) + "\n")
        print(f"{'PASS' if ok else 'FAIL'} {d}: {json.dumps(res)}", flush=True)
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
