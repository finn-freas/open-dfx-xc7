"""Regression of [build] reset_fold on random designs: each through the shipped synthesis script (ofx synth_script
with the install's plugins) with reset_fold off, 1 and 4, and with three broken folds.

  python3 flow/reset_fold_fuzz.py [--seeds 2-31] [--ns 1,4] [-j 4] [--keep DIR]

Per design (4-10 registers of 1-2 bits: synchronous set / reset active high or low, reset over enable and enable over
reset, set + reset, asynchronous preset / clear, INIT none / 0 / 1, rising and falling edge and a second clock,
shift chains, keep / ASYNC_REG, shared and register-driven resets):
- reset_fold = N: where something folds, the in-build check of the fold step (flow/rfold.py) must prove it (where
  nothing folds the build synthesizes the netlist again without the fold step: nothing to check); the mapped netlist
  must be proven equal from power-up to the one without the fold (flow/ctl2d_equiv.py, falling-edge flip-flops
  included) and co-simulate equal (iverilog, cells_sim.v, hardware power-up values, no reset at start, random
  stimulus; an x of the netlist without the fold matches any value); the checker's controls (--mutant init,
  --negctl) must give NOT PROVEN, NO CONTROL (no rewritten flip-flop, or none with a live pin) or INVALID CONTROL (the
  dropped term or flipped power-up value is redundant in that design; counted in the summary): the fold itself is
  judged by the proof, the co-simulation and the broken folds.
- broken folds at the first N (power-up 0 on a folded set flip-flop, enable over reset instead of reset over
  enable, swapped reset polarity): wherever the broken netlist differs from the correct one, the in-build check must
  not prove it, unless the broken netlist is still proven and simulated equal to the one without the fold (the break
  hit nothing live).
Prints one JSON line per design and a summary; exit status 1 on any failure."""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
from ofx import defaults as D
import ctl2d_equiv
import reset_fold_test as T
import rfold
import synth_timing_equiv as ste

OCS = ROOT / "toolchain" / "oss-cad-suite"
YS, IV, VVP = (str(OCS / "bin" / t) for t in ("yosys", "iverilog", "vvp"))
SIM = OCS / "share" / "yosys" / "xilinx" / "cells_sim.v"
PLUG = ROOT / "toolchain" / "openxc7" / D.CONFIG["plugins"]


def gen(seed):
    R = random.Random(seed)
    n = R.randint(4, 10)
    W = [R.choice([1, 1, 1, 2]) for _ in range(n)]
    ins = [f"a[{i}]" for i in range(8)]

    def rg():
        return f"r{R.randrange(n)}[0]"

    def lit(allow_reg=True):
        s = R.choice(ins + ([rg()] if allow_reg and R.random() < .4 else []))
        return ("~" if R.random() < .3 else "") + s

    def comb(k=None, allow_reg=True):
        k = k or R.randint(2, 3)
        ops = [R.choice(["&", "|", "^"]) for _ in range(k - 1)]
        e = lit(allow_reg)
        for o in ops:
            e = f"({e} {o} {lit(allow_reg)})"
        return e
    L = []
    for i in range(n):
        attr = ""
        x = R.random()
        if x < .07:
            attr = "(* keep *) "
        elif x < .12:
            attr = '(* ASYNC_REG = "TRUE" *) '
        init = R.choice(["", "", f" = {W[i]}'b" + "".join(R.choice("01") for _ in range(W[i]))])
        L.append(f"  {attr}reg [{W[i]-1}:0] r{i}{init};")
    nw = R.randint(1, 4)
    for k in range(nw):
        src = R.choice(["comb", "comb", "comb", "comb", "port", "reg"])
        e = comb() if src == "comb" else (R.choice(ins) if src == "port" else rg())
        L.append(f"  wire w{k} = {e};")
    for i in range(n):
        w = W[i]
        clk = R.choice(["posedge clk"] * 6 + ["negedge clk", "posedge clk2"])
        rw = f"w{R.randrange(nw)}"
        cond = (f"!{rw}" if R.random() < .3 else rw)
        v = f"{w}'b" + "".join(R.choice("01") for _ in range(w))
        if R.random() < .25 and i > 0:
            d = f"r{i-1}[{w-1}:0]" if W[i - 1] >= w else f"{{{w}{{r{i-1}[0]}}}}"
        else:
            d = "{" + ", ".join(comb(R.randint(4, 7)) for _ in range(w)) + "}"
        en = comb(2) if R.random() < .5 else R.choice(ins)
        kind = R.choice(["V1", "V1", "V2", "V3", "V4", "V5", "VA"])
        if kind == "V1":
            body = f"if ({cond}) r{i} <= {v}; else r{i} <= {d};"
        elif kind == "V2":
            body = f"if ({cond}) r{i} <= {v}; else if ({en}) r{i} <= {d};"
        elif kind == "V3":
            body = f"if ({en}) begin if ({cond}) r{i} <= {v}; else r{i} <= {d}; end"
        elif kind == "V4":
            c2 = f"w{R.randrange(nw)}"
            body = f"if ({cond}) r{i} <= {w}'b{'0'*w}; else if ({c2}) r{i} <= {w}'b{'1'*w}; else r{i} <= {d};"
        elif kind == "V5":
            body = f"r{i} <= {d};"
        else:
            p = R.choice(ins).replace("a[", "ar[")
            L.append(f"  always @({clk} or posedge {p}) if ({p}) r{i} <= {v}; else r{i} <= {d};")
            continue
        L.append(f"  always @({clk}) {body}")
    o = ", ".join(f"r{i}" for i in reversed(range(n)))
    tw = sum(W)
    return (f"module f(input clk, input clk2, input [7:0] a, input [7:0] ar, output [{tw-1}:0] o);\n" + "\n".join(L) +
            f"\n  assign o = {{{o}}};\nendmodule\n"), tw


def gen_h(seed, n_min=6, n_max=14):
    R = random.Random(seed)
    n = R.randint(n_min, n_max)
    ins = [f"a[{i}]" for i in range(8)]

    def lit():
        return ("~" if R.random() < .3 else "") + R.choice(ins + [f"q{R.randrange(n)}"] * (1 if R.random() < .3 else 0))

    def comb(k):
        e = lit()
        for _ in range(k - 1):
            e = f"({e} {R.choice(['&', '|', '^'])} {lit()})"
        return e
    mods, L = [], []
    for i in range(n):
        init = R.choice(["", " = 1'b1", " = 1'b0", " = 1'b1"])
        v = R.choice(["1'b1", "1'b1", "1'b0"])
        kind = R.choice(["A", "B", "C"])
        if kind == "A":
            body = f"if (s) r <= {v}; else r <= d;"
        elif kind == "B":
            body = f"if (s) r <= {v}; else if (e) r <= d;"
        else:
            body = f"if (e) begin if (s) r <= {v}; else r <= d; end"
        mods.append(f"module m{i}(input clk, input s, input e, input d, output reg r{init});\n"
                    f"  always @(posedge clk) {body}\nendmodule\n")
        L.append(f"  wire q{i}, Q_N{i};")
    for i in range(n):
        s = R.choice(ins) if R.random() < .2 else comb(R.randint(2, 3))
        L.append(f"  m{i} u{i}(.clk(clk), .s({s}), .e({comb(2)}), .d({comb(R.randint(4, 6))}), .r(Q_N{i}));")
        L.append(f"  assign q{i} = Q_N{i};")
    o = ", ".join(f"q{i}" for i in range(n))
    return ("".join(mods) + f"module f(input clk, input clk2, input [7:0] a, input [7:0] ar, output [{n - 1}:0] o);\n"
            + "\n".join(L) + f"\n  assign o = {{{o}}};\nendmodule\n"), n


INIT_SRC = r"""
module sreg(input clk, input s, input e, input d, output reg r = 1'b1);
  always @(posedge clk) if (s) r <= 1'b1; else if (e) r <= d;
endmodule
module sregx(input clk, input s, input d, output reg r);
  always @(posedge clk) if (s) r <= 1'b1; else r <= d;
endmodule
module sreg0(input clk, input s, input d, output reg r = 1'b0);
  always @(posedge clk) if (s) r <= 1'b1; else r <= d;
endmodule
module rreg0(input clk, input s, input e, input d, output reg r = 1'b0);
  always @(posedge clk) if (e) begin if (s) r <= 1'b0; else r <= d; end
endmodule
module rreg1(input clk, input s, input d, output reg r = 1'b1);
  always @(posedge clk) if (s) r <= 1'b0; else r <= d;
endmodule
module f(input clk, input clk2, input [7:0] a, input [7:0] ar, output [9:0] o);
  wire [9:0] EMPTY_N;
  sreg  u0(.clk(clk), .s(a[0] & a[1]), .e(a[2] | a[7]), .d(a[3] ^ a[4] ^ a[5] ^ a[6]), .r(EMPTY_N[0]));
  sreg  u1(.clk(clk), .s(a[2] & ~a[3]), .e(a[1] ^ a[6]), .d(a[0] ^ a[5] ^ a[7] ^ EMPTY_N[0]), .r(EMPTY_N[1]));
  sregx u2(.clk(clk), .s(a[4] & a[5]), .d(a[0] ^ a[1] ^ a[2] ^ a[7] ^ EMPTY_N[1]), .r(EMPTY_N[2]));
  sregx u3(.clk(clk), .s(~a[6] & a[0]), .d(a[3] ^ a[2] ^ a[5] ^ a[1]), .r(EMPTY_N[3]));
  sreg0 u4(.clk(clk), .s(a[7] & a[3]), .d(a[4] ^ a[6] ^ a[0] ^ a[2]), .r(EMPTY_N[4]));
  sreg0 u5(.clk(clk), .s(a[1] & a[5] & a[6]), .d(a[7] ^ a[3] ^ a[4] ^ EMPTY_N[4]), .r(EMPTY_N[5]));
  rreg0 u6(.clk(clk), .s(a[2] & a[4]), .e(a[0] | a[3]), .d(a[1] ^ a[5] ^ a[6] ^ a[7]), .r(EMPTY_N[6]));
  rreg0 u7(.clk(clk), .s(a[5] & ~a[7]), .e(a[2] ^ a[4]), .d(a[0] ^ a[3] ^ a[6] ^ EMPTY_N[6]), .r(EMPTY_N[7]));
  rreg1 u8(.clk(clk), .s(a[6] & a[1]), .d(a[2] ^ a[3] ^ a[4] ^ a[0]), .r(EMPTY_N[8]));
  rreg1 u9(.clk(clk), .s(a[3] & a[0] & ~a[2]), .d(a[5] ^ a[7] ^ a[1] ^ EMPTY_N[8]), .r(EMPTY_N[9]));
  assign o = EMPTY_N;
endmodule
"""
INIT_CASES = {"initmix": (INIT_SRC, 10), "h238": gen_h(238), "h286": gen_h(286)}


TB = """`timescale 1ns/1ps
module tb;
  reg clk = 0, clk2 = 0; reg [7:0] a = 0, ar = 0; wire [%d:0] o;
  f dut(.clk(clk), .clk2(clk2), .a(a), .ar(ar), .o(o));
  integer s, i;
  always #5 clk = ~clk;
  always #7 clk2 = ~clk2;
  initial begin
    s = %d; a = $random(s); ar = 0;
    for (i = 0; i < 600; i = i + 1) begin
      #3; a = $random(s); if (($random(s) & 31) == 0) ar = $random(s) & ($random(s)); else ar = 0;
      #1; $display("%%0d %%b", $time, o);
      #6; $display("%%0d %%b", $time, o);
    end
    $finish;
  end
endmodule
"""


def synth(wd, tag, n, sab=None):
    script = D.synth_script(D.options({"reset_fold": n} if n else {}), wd / "e.xdc", PLUG)[0]
    if sab:
        script = T.sabotage(script, sab)
    o = wd / tag
    o.mkdir(exist_ok=True)
    script = script.replace("{top}", "f").replace("{out}", str(o))
    js = o / "f.json"
    r = subprocess.run([YS, "-q", "-p", f"read_verilog -sv f.v; {script}; write_json {js}"], cwd=wd,
                       capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(f"yosys {tag}: {r.stderr[-500:]} {r.stdout[-500:]}")
    rec = rfold.finish(o, "f", script, YS) if n else None
    return js, rec


def cosim(wd, js, tw, seed):
    tag = js.parent.name
    hj = wd / f"{tag}.hw.json"
    ste.hw_init(js, hj)
    v = wd / f"{tag}.v"
    subprocess.run([YS, "-q", "-p", f"read_json {hj.name}; write_verilog -noattr {v.name}"], cwd=wd, check=True,
                   capture_output=True, timeout=300)
    (wd / "tb.v").write_text(TB % (tw - 1, seed))
    exe = wd / f"{tag}.vvp"
    r = subprocess.run([IV, "-g2012", "-o", str(exe), "tb.v", v.name, str(SIM)], cwd=wd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"iverilog {tag}: {r.stderr[-800:]}")
    out = subprocess.run([VVP, "-n", str(exe)], cwd=wd, capture_output=True, text=True, timeout=300).stdout
    return [ln for ln in out.splitlines() if ln[:1].isdigit()]


def neg_folded(js):
    m = json.loads(Path(js).read_text())["modules"]["f"]
    return sum(1 for c in m["cells"].values() if c["type"] in ("FDRE_1", "FDSE_1") and
               c["connections"]["R" if c["type"] == "FDRE_1" else "S"] in (["0"], ["1"]))


def sim_eq(ref, got):
    if len(ref) != len(got):
        return False
    for a, b in zip(ref, got):
        (ta, va), (tb, vb) = a.split(), b.split()
        if ta != tb or len(va) != len(vb) or any(x != "x" and x != y for x, y in zip(va, vb)):
            return False
    return True


def prove(wd, gold, gate, **k):
    o = wd / f"eq_{gate.parent.name}_{'_'.join(f'{a}{b}' for a, b in k.items())}"
    try:
        return ctl2d_equiv.prove(gold, gate, o, **k)["verdict"]
    finally:
        shutil.rmtree(o, ignore_errors=True)


def one(seed, ns, base, keep, case=None):
    wd = base / (case or str(seed))
    shutil.rmtree(wd, ignore_errors=True)
    wd.mkdir(parents=True)
    src, tw = INIT_CASES[case] if case else gen(seed)
    (wd / "f.v").write_text(src)
    (wd / "e.xdc").write_text("")
    rec, bad = ({"case": case} if case else {"seed": seed}), []
    try:
        off, _ = synth(wd, "off", 0)
        ref = cosim(wd, off, tw, seed)
        for i, n in enumerate(ns):
            on, rf = synth(wd, f"on{n}", n)
            same = off.read_bytes() == on.read_bytes()
            r = {"folded": rf["folded"], "neg_folded": neg_folded(on) - neg_folded(off), "check": rf["check"]["verdict"],
                 "same": same}
            if rf["folded"] == 0:
                r["build_netlist"] = "unfolded (synthesized again without the fold step)"
                rec[f"n{n}"] = r
                if case:
                    bad.append(f"N={n}: the INIT case folds nothing")
                continue
            if case:
                r["init"] = rf["check"].get("init")
            if rf["folded"] and (rf["check"]["verdict"] != "proven" or rf["fallback"]):
                bad.append(f"N={n}: correct fold not proven in-build ({rf['check'].get('why')})")
            r["proof"] = "IDENTICAL" if same else prove(wd, off, on)
            r["sim"] = "match" if same or sim_eq(ref, cosim(wd, on, tw, seed)) else "MISMATCH"
            if r["proof"] not in ("IDENTICAL", "PROVEN") or r["sim"] != "match":
                bad.append(f"N={n}: post-map {r['proof']} / sim {r['sim']}")
            if not same and rf["folded"]:
                r["mut_init"] = prove(wd, off, on, mutant="init")
                r["negctl"] = prove(wd, off, on, negctl=True)
                if not all(r[k] == "NOT PROVEN" or r[k].startswith(("NO CONTROL", "INVALID CONTROL"))
                           for k in ("mut_init", "negctl")):
                    bad.append(f"N={n}: controls init {r['mut_init']} / negctl {r['negctl']}")
            if i == 0 and rf["folded"]:
                for s in ("init0", "prio", "pol"):
                    sj, srf = synth(wd, f"on{n}_{s}", n, s)
                    if sj.read_bytes() == on.read_bytes() and srf["check"]["verdict"] == "proven":
                        r[s] = "n/a"
                        continue
                    if srf["check"]["verdict"] != "proven":
                        r[s] = f"caught ({srf['check']['verdict']})"
                        if not srf["fallback"]:
                            bad.append(f"{s}: not proven but no fallback")
                        continue
                    p = prove(wd, off, sj)
                    m = "match" if sim_eq(ref, cosim(wd, sj, tw, seed)) else "MISMATCH"
                    r[s] = f"proven in-build, harmless ({p}/{m})"
                    if p != "PROVEN" or m != "match":
                        bad.append(f"{s}: MISSED by the in-build check ({p}/{m})")
            rec[f"n{n}"] = r
    except Exception as e:
        bad.append(f"error: {e}")
    rec["bad"] = bad
    if not keep:
        shutil.rmtree(wd, ignore_errors=True)
    return rec


def seeds_arg(s):
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=seeds_arg, default=seeds_arg("2-31"))
    ap.add_argument("--ns", default="1,4")
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--keep")
    ap.add_argument("--no-init-cases", action="store_true", help="leave out the fixed INIT cases (INIT_CASES)")
    ap.add_argument("--without", choices=["init"], help="init: the per-wire power-up compare and no INIT guard (the "
                    "older check); the INIT cases must then FAIL")
    a = ap.parse_args()
    if a.without == "init":
        rfold.CONFIG["init_alias"] = False
        rfold.CONFIG["init_skip"] = False
    ste.CONFIG["hw_init"].update({"FDRE_1": "0", "FDCE_1": "0", "FDSE_1": "1", "FDPE_1": "1"})
    ns = [int(x) for x in a.ns.split(",")]
    base = Path(a.keep).resolve() if a.keep else Path(tempfile.mkdtemp(prefix="rfold_fuzz_"))
    base.mkdir(parents=True, exist_ok=True)
    recs = []
    jobs = [(None, s) for s in a.seeds] + ([] if a.no_init_cases else [(c, 1) for c in INIT_CASES])
    with ThreadPoolExecutor(a.j) as ex:
        for rec in ex.map(lambda j: one(j[1], ns, base, bool(a.keep), j[0]), jobs):
            print(json.dumps(rec), flush=True)
            recs.append(rec)
    if not a.keep:
        shutil.rmtree(base, ignore_errors=True)
    folded = {n: sum(1 for r in recs if r.get(f"n{n}", {}).get("folded")) for n in ns}
    neg = sum(1 for r in recs for n in ns if r.get(f"n{n}", {}).get("neg_folded"))
    caught = {s: sum(1 for r in recs if str(r.get(f"n{ns[0]}", {}).get(s, "")).startswith("caught")) for s in
              ("init0", "prio", "pol")}
    nbad = sum(1 for r in recs if r["bad"])
    vac = sum(1 for r in recs for n in ns for k in ("mut_init", "negctl")
              if str(r.get(f"n{n}", {}).get(k, "")).startswith("INVALID"))
    print(f"SUMMARY designs {len(recs)}, runs with a fold per N {folded}, broken folds caught {caught}, "
          f"runs with a folded falling-edge flip-flop {neg}, vacuous checker controls {vac}, designs failing {nbad}" +
          (f" ({[r.get('case') or r['seed'] for r in recs if r['bad']]})" if nbad else ""))
    ic = [r for r in recs if r.get("case")]
    if ic:
        print("INIT cases: " + "; ".join(
            f"{r['case']}: " + ", ".join(f"N={n} folded {r.get(f'n{n}', {}).get('folded')} check "
                                         f"{r.get(f'n{n}', {}).get('check')}" for n in ns)
            + (" FAIL" if r["bad"] else " ok") for r in ic))
    print("FAILED" if nbad else "PASSED")
    return 1 if nbad else 0


if __name__ == "__main__":
    sys.exit(main())
