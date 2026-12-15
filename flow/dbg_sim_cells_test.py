"""Test of ofx's own cell models for `ofx debug capture --via sim`: clock buffers (ofx/sim/ofx_clkbuf.v), DDR
registers (ofx_ddr.v), differential I/O buffers (ofx_diffio.v) and MMCM / PLL (ofx_clkgen.v).

  python3 flow/dbg_sim_cells_test.py [--out DIR] [--no-negctl]

1. Directed self-checking simulations (flow/dbg_sim_cells_test.v, every module t_*): BUFGCE / BUFGCE_1 / BUFMRCE
   enable timing, BUFGMUX / BUFGMUX_1 / BUFGMUX_CTRL switching (directed waveform, glitch check over random select
   changes, CLK_SEL_TYPE ASYNC), BUFR every BUFR_DIVIDE with CE and CLR, BUFIO / BUFMR / BUFH; IDDR in the three
   DDR_CLK_EDGE modes, IDDR_2CLK and ODDR in both modes against a reference with random D / CE / R / S (SYNC and
   ASYNC, INIT, pin inversions), R and S together; the differential buffers' truth tables; MMCME2_ADV / _BASE and
   PLLE2_ADV / _BASE with 7 parameter sets (fractional multiply and divide, DIVCLK_DIVIDE 2, CLKFBOUT_PHASE,
   output phases and duty cycles, CLKIN1_PERIOD 0 = measured, a 2 % input period mismatch): period, phase and high
   time of every output edge, LOCKED time, RST / PWRDWN, missing or wrong feedback, a stopped input clock.
   Every RESULT line must show 0 errors; CONFIG["expect"] lists model messages a test must print.
2. Refusals: every r_* module uses a feature the models do not simulate; it must stop with an ERROR line naming
   the cell and the feature (CONFIG["refuse"]) and must not run on. ofx/debug.py sim_features must name the same
   MMCM / PLL features from a netlist before the simulation, and accept the plain use.
3. Where each cell's model comes from (CONFIG["origin"]; None: still refused by `--via sim`).
4. Netlist binding: n_cells is synthesized as `ofx debug` does (synth_xilinx, JSON netlist, Verilog again, real
   parameters restored) and simulated next to its RTL with the same models; every output must agree.
5. Negative control: broken copies of the model files (CONFIG["negctl"], one fault each) must fail at least one
   test of their family with a failed check (a compile error does not count).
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
    "family": {"ofx_clkbuf.v": "t_buf", "ofx_ddr.v": "t_ddr", "ofx_diffio.v": "t_diffio",
               "ofx_clkgen.v": ("t_mmcm", "t_pll")},
    "expect": {
        "t_mmcm_inv": ["WARNING: MMCME2_ADV", "CLKIN1 period measured 10.2000 ns"],
        "t_pll_meas": ["NOTE: PLLE2_ADV", "measured period 25.0000 ns"],
        "t_mmcm_nofb": ["CLKFBIN shows no rising edge", "CLKFBIN must carry CLKFBOUT"],
        "t_mmcm_stop": ["CLKIN1 stopped"],
        "t_ddr_rs": ["WARNING: IDDR", "WARNING: ODDR"],
        "t_mmcm_rstx": ["WARNING: MMCME2_BASE", "RST or PWRDWN is x"],
        "t_mmcm_advrstx": ["WARNING: MMCME2_ADV", "RST or PWRDWN is x"],
    },
    "once": {"t_mmcm_rstx": "RST or PWRDWN is x", "t_mmcm_advrstx": "RST or PWRDWN is x"},
    "refuse": {
        "r_mmcm_den": ("MMCME2_ADV", "dynamic reconfiguration"),
        "r_mmcm_psen": ("MMCME2_ADV", "dynamic phase shift"),
        "r_mmcm_clkinsel": ("MMCME2_ADV", "CLKINSEL"),
        "r_mmcm_fineps": ("MMCME2_ADV", "fine phase shift"),
        "r_mmcm_ss": ("MMCME2_ADV", "spread spectrum"),
        "r_mmcm_cascade": ("MMCME2_BASE", "cascade"),
        "r_mmcm_mult": ("MMCME2_BASE", "CLKFBOUT_MULT"),
        "r_mmcm_vco": ("MMCME2_BASE", "VCO"),
        "r_mmcm_fracduty": ("MMCME2_BASE", "fractional CLKOUT0_DIVIDE_F"),
        "r_pll_den": ("PLLE2_ADV", "dynamic reconfiguration"),
        "r_bufr": ("BUFR", "BUFR_DIVIDE"),
        "r_iddr": ("IDDR", "DDR_CLK_EDGE"),
        "r_pll_fracmult": ("PLLE2_BASE", "CLKFBOUT_MULT 10.500000 must be an integer"),
        "r_pll_fracdiv": ("PLLE2_BASE", "CLKOUT0_DIVIDE 2.500000 must be an integer"),
        "r_pll_fracdivclk": ("PLLE2_ADV", "DIVCLK_DIVIDE 1.500000 must be an integer"),
        "r_mmcm_fracdiv1": ("MMCME2_BASE", "CLKOUT1_DIVIDE 2.500000 must be an integer"),
        "r_mmcm_fracdivclk": ("MMCME2_BASE", "DIVCLK_DIVIDE 1.500000 must be an integer"),
        "r_mmcm_step0": ("MMCME2_BASE", "CLKOUT0_DIVIDE_F 7.300000 outside"),
        "r_mmcm_stepmult": ("MMCME2_BASE", "CLKFBOUT_MULT_F 10.300000 outside"),
        "r_mmcm_fineps_yes": ("MMCME2_ADV", "CLKOUT1_USE_FINE_PS \"YES\" is not a recognised value"),
        "r_mmcm_compen": ("MMCME2_ADV", "COMPENSATION \"FOO\" is not a recognised value"),
        "r_mmcm_cascade_lc": ("MMCME2_BASE", "CLKOUT4_CASCADE \"true\" is not a recognised value"),
        "r_mmcm_ss_yes": ("MMCME2_ADV", "SS_EN \"YES\" is not a recognised value"),
        "r_pll_bw": ("PLLE2_BASE", "BANDWIDTH \"FOO\" is not a recognised value"),
        "r_bufgce_type": ("BUFGCE", "CE_TYPE \"FOO\" is not a recognised value"),
        "r_bufgmux_type": ("BUFGMUX", "CLK_SEL_TYPE \"FOO\" is not a recognised value"),
        "r_bufmrce_type": ("BUFMRCE", "CE_TYPE \"FOO\" is not a recognised value"),
        "r_iddr_srtype": ("IDDR", "SRTYPE \"sync\" is not a recognised value"),
        "r_oddr_srtype": ("ODDR", "SRTYPE \"FOO\" is not a recognised value"),
        "r_mmcm_den_x": ("MMCME2_ADV", "DEN is x"),
        "r_mmcm_psen_x": ("MMCME2_ADV", "PSEN is x"),
        "r_mmcm_clkinsel_x": ("MMCME2_ADV", "CLKINSEL is x"),
        "r_pll_clkinsel_x": ("PLLE2_ADV", "CLKINSEL is x"),
        "r_pll_den_x": ("PLLE2_ADV", "DEN is x"),
        "r_oddr": ("ODDR", "DDR_CLK_EDGE"),
    },
    "features": [
        ("MMCME2_ADV", {}, {"DEN": ["0"], "CLKINSEL": ["1"], "PSEN": ["0"]}, None),
        ("MMCME2_ADV", {"IS_CLKINSEL_INVERTED": "1"}, {"DEN": ["0"], "CLKINSEL": ["0"]}, None),
        ("MMCME2_ADV", {}, {"DEN": [17], "CLKINSEL": ["1"]}, "dynamic reconfiguration"),
        ("MMCME2_ADV", {}, {"DEN": ["0"], "CLKINSEL": [18]}, "input clock switching"),
        ("MMCME2_ADV", {}, {"DEN": ["0"], "CLKINSEL": ["1"], "PSEN": [19]}, "dynamic phase shift"),
        ("MMCME2_ADV", {"CLKOUT2_USE_FINE_PS": "TRUE"}, {}, "fine phase shift (CLKOUT2_USE_FINE_PS TRUE)"),
        ("MMCME2_ADV", {"SS_EN": "TRUE"}, {}, "spread spectrum"),
        ("MMCME2_BASE", {"CLKOUT4_CASCADE": "TRUE"}, {}, "cascade"),
        ("PLLE2_ADV", {}, {"DEN": ["1"], "CLKINSEL": ["1"]}, "dynamic reconfiguration"),
        ("PLLE2_BASE", {}, {"RST": [20]}, None),
        ("MMCME2_ADV", {"CLKOUT1_USE_FINE_PS": "YES"}, {}, "CLKOUT1_USE_FINE_PS \"YES\" is not a recognised value"),
        ("MMCME2_ADV", {"COMPENSATION": "FOO"}, {}, "COMPENSATION \"FOO\" is not a recognised value"),
        ("MMCME2_ADV", {"COMPENSATION": "BUF_IN", "BANDWIDTH": "LOW", "SS_EN": "FALSE"}, {}, None),
        ("MMCME2_BASE", {"CLKOUT4_CASCADE": "FOO"}, {}, "CLKOUT4_CASCADE \"FOO\" is not a recognised value"),
        ("PLLE2_BASE", {"BANDWIDTH": "FOO"}, {}, "BANDWIDTH \"FOO\" is not a recognised value"),
        ("PLLE2_ADV", {"COMPENSATION": "INTERNAL"}, {"CLKINSEL": ["1"], "DEN": ["0"]}, None),
        ("MMCME2_ADV", {"CLKOUT1_DIVIDE": "2.5"}, {}, "CLKOUT1_DIVIDE 2.5 must be an integer"),
        ("MMCME2_ADV", {"CLKOUT0_DIVIDE_F": "7.3"}, {}, "CLKOUT0_DIVIDE_F 7.3 is not a multiple of 0.125"),
        ("MMCME2_ADV", {"CLKOUT0_DIVIDE_F": "7.375", "CLKFBOUT_MULT_F": "10.125"}, {}, None),
        ("PLLE2_ADV", {"CLKFBOUT_MULT": "10.5"}, {}, "CLKFBOUT_MULT 10.5 must be an integer"),
        ("PLLE2_BASE", {"DIVCLK_DIVIDE": "1.5"}, {}, "DIVCLK_DIVIDE 1.5 must be an integer"),
        ("MMCME2_ADV", {"CLKOUT0_DIVIDE_F": "x"}, {}, "CLKOUT0_DIVIDE_F x is not a number"),
    ],
    "origin": {"BUFG": "yosys cells_sim.v", "BUFGCTRL": "yosys cells_sim.v", "BUFHCE": "yosys cells_sim.v",
               "BUFGCE": "ofx_clkbuf.v", "BUFGCE_1": "ofx_clkbuf.v", "BUFGMUX": "ofx_clkbuf.v",
               "BUFGMUX_1": "ofx_clkbuf.v", "BUFGMUX_CTRL": "ofx_clkbuf.v", "BUFR": "ofx_clkbuf.v",
               "BUFIO": "ofx_clkbuf.v", "BUFMR": "ofx_clkbuf.v", "BUFMRCE": "ofx_clkbuf.v", "BUFH": "ofx_clkbuf.v",
               "IDDR": "ofx_ddr.v", "IDDR_2CLK": "ofx_ddr.v", "ODDR": "ofx_ddr.v",
               "IBUFDS": "ofx_diffio.v", "IBUFGDS": "ofx_diffio.v", "IBUFDS_DIFF_OUT": "ofx_diffio.v",
               "IBUFGDS_DIFF_OUT": "ofx_diffio.v", "OBUFDS": "ofx_diffio.v", "OBUFTDS": "ofx_diffio.v",
               "IOBUFDS": "ofx_diffio.v", "IOBUFDS_DIFF_OUT": "ofx_diffio.v",
               "MMCME2_ADV": "ofx_clkgen.v", "MMCME2_BASE": "ofx_clkgen.v", "PLLE2_ADV": "ofx_clkgen.v",
               "PLLE2_BASE": "ofx_clkgen.v"},
    "bind": {"top": "n_cells", "length": 4000, "step": 0.25},
    "negctl": {
        "gate_comb": ("ofx_clkbuf.v", [("if (i === INIT_OUT[0])\n            en = ce;", "en = ce;")]),
        "mux_at_once": ("ofx_clkbuf.v", [("assign o = (s !== 1'b0 && s !== 1'b1) ? 1'bx : ASYNC ? (s ? i1 : i0) : on ? "
                                          "(cur ? i1 : i0) : INIT_OUT[0];", "assign o = s ? i1 : i0;")]),
        "mux_x": ("ofx_clkbuf.v", [("(s !== 1'b0 && s !== 1'b1) ? 1'bx : ", "")]),
        "bufr_clrx": ("ofx_clkbuf.v", [("end else if (CLR !== 1'b0 && CLR !== 1'bz) begin", "end else if (1'b0) begin")]),
        "mmcm_rstx": ("ofx_clkgen.v", [("wire hold = rst !== 1'b0 || pwrdwn !== 1'b0;",
                                        "wire hold = rst === 1'b1 || pwrdwn === 1'b1;")]),
        "adv_warn_t0": ("ofx_clkgen.v", [("if ($realtime >= 0.001) judge_x;", "judge_x;")]),
        "psen_z": ("ofx_clkgen.v", [(".pin((PSEN === 1'bz ? 1'b0 : PSEN) ^ IS_PSEN_INVERTED)", ".pin(PSEN ^ IS_PSEN_INVERTED)")]),
        "bufr_period": ("ofx_clkbuf.v", [("c = (c == N - 1) ? 4'd0 : c + 4'd1;", "c = (c == N) ? 4'd0 : c + 4'd1;")]),
        "bufr_clr": ("ofx_clkbuf.v", [("if (CLR === 1'b1) begin\n                c = 4'd0;",
                                       "if (1'b0) begin\n                c = 4'd0;")]),
        "iddr_same_edge": ("ofx_ddr.v", [("q1 <= d;\n                q2 <= fq;", "q1 <= d;\n                q2 <= d;")]),
        "iddr_pipelined": ("ofx_ddr.v", [("q1 <= rq;", "q1 <= d;")]),
        "oddr_same_edge": ("ofx_ddr.v", [('Q <= DDR_CLK_EDGE == "SAME_EDGE" ? d2r : d2;', "Q <= d2;")]),
        "oddr_ce": ("ofx_ddr.v", [("end else if (CE) begin\n            Q <= d1;", "end else if (1'b1) begin\n            Q <= d1;")]),
        "iddr_sync_reset": ("ofx_ddr.v", [("wire ra = ASYNC ? r : 1'b0;", "wire ra = r;")]),
        "ibufds_ib": ("ofx_diffio.v", [("assign o = (i === 1'b1 && ib === 1'b0) ? 1'b1 : (i === 1'b0 && ib === 1'b1) ? "
                                        "1'b0 : 1'bx;", "assign o = i;")]),
        "obuftds_t": ("ofx_diffio.v", [("assign O = T === 1'b0 ? I : T === 1'b1 ? 1'bz : 1'bx;", "assign O = I;")]),
        "fb_phase_sign": ("ofx_clkgen.v", [("- FB_PHASE / 360.0 * per[7]", "+ FB_PHASE / 360.0 * per[7]")]),
        "duty": ("ofx_clkgen.v", [("hi[n] = per[n] * duty_of(n);", "hi[n] = per[n] * 0.5;")]),
        "divclk": ("ofx_clkgen.v", [("pvco = pin * DIVCLK / MULT;", "pvco = pin / MULT;")]),
        "phase": ("ofx_clkgen.v", [("wrap(phase_of(n) / 360.0 * per[n]", "wrap(phase_of(n) / 180.0 * per[n]")]),
        "lock_time": ("ofx_clkgen.v", [("if (n_lock >= lock_cycles && fb_ok && !fb_stop)",
                                        "if (n_lock >= lock_cycles - 1 && fb_ok && !fb_stop)")]),
        "rst_lock": ("ofx_clkgen.v", [("        run = 1'b0;\n        lk = 1'b0;\n        in_stop = 1'b0;",
                                       "        run = 1'b0;\n        in_stop = 1'b0;")]),
        "feedback": ("ofx_clkgen.v", [("fb_ok = dfb <= 1.01 * per[7] && dfb >= 0.99 * per[7];", "fb_ok = 1'b1;")]),
        "input_warning": ("ofx_clkgen.v", [("(dt > 1.01 * CLKIN_PERIOD || dt < 0.99 * CLKIN_PERIOD)",
                                            "(dt > 1.05 * CLKIN_PERIOD || dt < 0.95 * CLKIN_PERIOD)")]),
        "input_stop": ("ofx_clkgen.v", [("if (run && $realtime - t_in > 2.0 * pin) begin", "if (1'b0) begin")]),
    },
}


def run_sim(tag, top, files, own, lib, out, timeout=600):
    """iverilog + vvp; returns (output text, compiled, {RESULT name: (checks, errors)})."""
    vvp = out / f"{tag}.vvp"
    r = subprocess.run([str(debug.CONFIG["iverilog"]), "-g2012", "-o", str(vvp), "-s", top] + [str(f) for f in files]
                       + [str(f) for f in own] + ["-l", str(lib)], capture_output=True, text=True)
    if r.returncode:
        return f"iverilog failed\n{r.stdout[-1500:]}{r.stderr[-1500:]}", False, {}
    r = subprocess.run([str(debug.CONFIG["vvp"]), "-n", str(vvp)], capture_output=True, text=True, timeout=timeout)
    res = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"^RESULT (\w+) checks (\d+) errors (\d+)", r.stdout, re.M)}
    return r.stdout + r.stderr, True, res


def judge(name, text, compiled, res):
    """(ok, failed check: True when a check failed / an expected line is missing, message)."""
    if not compiled:
        return False, False, "no result (compile error)"
    bad = {n: v for n, v in res.items() if v[1] or v[0] < 2}
    miss = [e for e in CONFIG["expect"].get(name, []) if e not in text]
    err = [ln for ln in text.splitlines() if ln.startswith("ERROR")]
    warn = [] if name in CONFIG["expect"] else [ln for ln in text.splitlines() if ln.startswith("WARNING")]
    once = CONFIG["once"].get(name)
    if once and text.count(once) != 1:
        miss.append(f"{once} exactly once (seen {text.count(once)})")
    ok = bool(res) and not bad and not miss and not err and not warn
    msg = (f"{len(res)} checkers, {sum(c for c, _ in res.values())} checks, "
           f"{sum(e for _, e in res.values())} errors" + (f"; failed {sorted(bad)}" if bad else "")
           + (f"; missing output {miss}" if miss else "") + (f"; {err[0]}" if err else "") + (f"; unexpected {warn[0]}" if warn else ""))
    return ok, bool(bad or miss or warn or not res), msg


def binding(own, lib, out):
    """n_cells through synthesis and the JSON netlist round trip of `ofx debug`, against its RTL."""
    b = CONFIG["bind"]
    top = b["top"]
    m = re.search(rf"^module {top}\b.*?^endmodule\n", CONFIG["src"].read_text(), re.M | re.S)
    src = out / f"{top}.v"
    src.write_text("`timescale 1ns/1ps\n" + m[0])
    ys = out / "bind.ys"
    ys.write_text(f"read_verilog {src}\nhierarchy -top {top}\nsynth_xilinx -flatten -top {top}\n"
                  f"setundef -zero -params {top}\nwrite_json {out / 'bind_a.json'}\ndesign -reset\n"
                  f"read_json {out / 'bind_a.json'}\nrename {top} {top}_net\nwrite_verilog -noattr {out / 'bind_net.v'}\n")
    r = subprocess.run([str(debug.CONFIG["yosys"]), "-q", "-s", str(ys)], capture_output=True, text=True)
    if r.returncode:
        return False, f"yosys failed: {r.stderr[-800:]}"
    net = (out / "bind_net.v").read_text()
    reals = len(re.findall(r'\.\w+\("-?\d+\.\d+"\)', net))
    net = debug.real_params(net)
    (out / "bind_net.v").write_text(net)
    cells = sorted(set(re.findall(r"^\s+(MMCME2_ADV|ODDR|IDDR|BUFGMUX|BUFR|OBUFDS|IBUFDS)\s", net, re.M)))
    outs = ["o", "q1", "q2", "lk", "c1", "m", "r3", "op", "on", "dfo"]
    conn = lambda sfx: ", ".join([f".{n}({n})" for n in ("clk", "d", "s", "clr", "dp", "dn")] +
                                 [f".{n}({n}_{sfx})" for n in outs])
    tb = ["`timescale 1ns/1ps", "module tb_bind;", "  reg clk = 0, d = 0, s = 0, clr = 0, dp = 0, dn = 1;",
          "  always #5 clk = ~clk;"] + [f"  wire {n}_r, {n}_n;" for n in outs] + [
          f"  {top} u_r ({conn('r')});", f"  {top}_net u_n ({conn('n')});",
          "  integer cmp = 0, bad = 0, k;",
          "  initial begin #0.0137; forever begin #7.0011; d = $random; k = {$random} % 64; s = k < 3 ? ~s : s;",
          "    clr = k == 5; dp = $random; dn = (k == 7) ? dp : ~dp; end end",
          f"  initial begin #0.1; repeat ({int(b['length'] / b['step'])}) begin"]
    for n in outs:
        tb.append(f"    cmp = cmp + 1; if ({n}_r !== {n}_n) begin bad = bad + 1; if (bad < 5) "
                  f"$display(\"MISMATCH %0t {n}: rtl %b netlist %b\", $time, {n}_r, {n}_n); end")
    tb += [f"    #{b['step']}; end", "    $display(\"RESULT bind checks %0d errors %0d\", cmp, bad);", "    $finish;",
           "  end", "endmodule", ""]
    (out / "tb_bind.v").write_text("\n".join(tb))
    text, compiled, res = run_sim("bind", "tb_bind", [out / "tb_bind.v", src, out / "bind_net.v"], own, lib, out)
    ok = compiled and res.get("bind", (0, 1))[1] == 0 and res["bind"][0] > 0 and "ERROR" not in text
    want = {"MMCME2_ADV", "ODDR", "IDDR", "BUFGMUX", "BUFR", "OBUFDS", "IBUFDS"}
    ok = ok and set(cells) == want and reals > 0
    msg = (f"netlist cells {', '.join(cells)}; {reals} real parameters written as strings by the JSON round trip, "
           f"restored; " + (f"{res['bind'][0]} outputs compared, {res['bind'][1]} mismatches" if "bind" in res
                            else "no result"))
    for ln in text.splitlines():
        if ln.startswith(("MISMATCH", "ERROR", "iverilog")):
            msg += "\n    " + ln
    return ok, msg


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "build" / "dbg_sim_cells_test"))
    ap.add_argument("--no-negctl", action="store_true", help="skip the negative control")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    own, lib, origin = debug.sim_models(out)
    src = CONFIG["src"].read_text()
    tests = re.findall(r"^module (t_\w+)", src, re.M)
    refusals = re.findall(r"^module (r_\w+)", src, re.M)
    fails = 0
    nres = 0

    def run_tests(names, models, d):
        done = {}
        for t in names:
            text, compiled, res = run_sim(t, t, [CONFIG["src"]], models, lib, d)
            done[t] = (judge(t, text, compiled, res), text)
        return done

    for t, ((ok, _, msg), text) in run_tests(tests, own, out).items():
        nres += len(re.findall(r"^RESULT ", text, re.M))
        print(f"{'PASS' if ok else 'FAIL'} {t}: {msg}")
        if not ok:
            for ln in text.splitlines():
                if ln.startswith(("FAIL", "ERROR", "iverilog", "   ")):
                    print("    " + ln)
        fails += not ok
    print(f"     {len(tests)} directed tests, {nres} RESULT lines")

    for r in refusals:
        cell, feat = CONFIG["refuse"].get(r, ("?", "?"))
        text, compiled, _ = run_sim(r, r, [CONFIG["src"]], own, lib, out)
        line = next((ln for ln in text.splitlines() if ln.startswith("ERROR")), "")
        ok = compiled and line.startswith(f"ERROR: {cell} ") and feat in line and "RAN ON" not in text
        print(f"{'PASS' if ok else 'FAIL'} refusal {r}: {line or 'no ERROR line'}")
        fails += not ok
    missing = sorted(set(CONFIG["refuse"]) - set(refusals))
    if missing:
        print(f"FAIL refusal modules missing from {CONFIG['src'].name}: {missing}")
        fails += 1

    for i, (typ, par, conn, want) in enumerate(CONFIG["features"]):
        fake = out / f"features_{i}.json"
        fake.write_text(json.dumps({"modules": {"top": {"cells": {"u_clk": {"type": typ, "parameters": par,
                                                                             "connections": conn}}}}}))
        got = debug.sim_features(fake, "top")
        ok = (not got) if want is None else (len(got) == 1 and got[0].startswith(f"{typ} u_clk: ") and want in got[0])
        print(f"{'PASS' if ok else 'FAIL'} sim_features {typ} {par or ''} {conn or ''}: {got or 'accepted'}")
        fails += not ok
    fake = out / "diff_pairs.json"
    fake.write_text(json.dumps({"modules": {"top": {"ports": {"clk_p": {"direction": "input", "bits": [2]},
                                                              "clk_n": {"direction": "input", "bits": [3]},
                                                              "d": {"direction": "input", "bits": [4, 5]}},
                                                    "cells": {"b": {"type": "IBUFDS", "connections": {
                                                        "I": [2], "IB": [3], "O": [6]}}}}}}))
    got = debug.diff_pairs(fake, "top")
    ok = got == [(("clk_p", 0), ("clk_n", 0))]
    print(f"{'PASS' if ok else 'FAIL'} differential input pair found for the testbench: {got}")
    fails += not ok

    for cell, want in CONFIG["origin"].items():
        ok = origin.get(cell) == want
        print(f"{'PASS' if ok else 'FAIL'} model of {cell}: {origin.get(cell, 'none')} (expected {want or 'none'})")
        fails += not ok

    ok, msg = binding(own, lib, out)
    print(f"{'PASS' if ok else 'FAIL'} netlist binding n_cells: {msg}")
    fails += not ok

    if not a.no_negctl:
        for neg, (fname, subs) in CONFIG["negctl"].items():
            d = out / "negctl" / neg
            d.mkdir(parents=True, exist_ok=True)
            f = next(x for x in own if x.name == fname)
            t = f.read_text()
            missing = [x for x, _ in subs if x not in t]
            for x, y in subs:
                t = t.replace(x, y)
            (d / fname).write_text(t)
            fam = CONFIG["family"][fname]
            names = [n for n in tests if n.startswith(fam)]
            done = {} if missing else run_tests(names, [d / fname if x == f else x for x in own], d)
            caught = [n for n, ((ok, failed, _), _) in done.items() if failed and not ok]
            noresult = [n for n, ((ok, failed, m), _) in done.items() if m.startswith("no result")]
            ok = bool(caught) and not noresult
            print(f"{'PASS' if ok else 'FAIL'} negative control {neg} ({fname}): "
                  + (f"fault text not in {fname}: {missing}" if missing else
                     f"caught by {', '.join(caught) or 'none'} of {len(names)} tests"
                     + (f"; no result from {', '.join(noresult)}" if noresult else "")))
            fails += not ok
    print(f"dbg_sim_cells_test: {'PASSED' if not fails else f'{fails} FAILED'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
