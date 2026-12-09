"""Tests of [build] reset_fold (ofx/defaults.py rfold_cmds / rfold_split / options).

  python3 flow/reset_fold_test.py [--yosys BIN] [--keep DIR]
      key checks (reset_fold_ce alone and reset_fold + ctl2d are refused, bad values refused, key absent gives no
      script change) and a synthesis of an edge design with reset_fold = 1 and 4: flip-flops with ASYNC_REG, keep
      or dont_touch, the stage after an ASYNC_REG flip-flop and the head of a shift chain keep their set / reset pin;
      logic-driven set / reset of other flip-flops is folded; the SRL count does not change.
Exit status 1 on any failure."""
import argparse
import collections
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import defaults as D

EDGE = r"""
module e(input clk, input clk2, input a, b, c, d, en, input [3:0] x, output [17:0] o);
  reg s_x;      always @(posedge clk) if (a & b) s_x <= 1'b1; else s_x <= c;
  reg r_1 = 1;  always @(posedge clk) if (a | c) r_1 <= 1'b0; else r_1 <= d;
  reg re = 0;   always @(posedge clk) if (b & c) re <= 1'b0; else if (en) re <= d ^ a;
  reg n2 = 0;   always @(negedge clk2) if (c & d & x[2]) n2 <= 1'b1; else n2 <= a;
  (* keep *) reg kp = 0; always @(posedge clk) if (a & d & x[0]) kp <= 1'b0; else kp <= b;
  (* dont_touch = "true" *) reg dt = 0; always @(posedge clk) if (b & d & x[1]) dt <= 1'b0; else dt <= c;
  reg [3:0] sh = 4'b0110; always @(posedge clk) begin if (x == 4'h9) sh[0] <= 1'b0; else sh[0] <= a; sh[3:1] <= sh[2:0]; end
  (* ASYNC_REG = "TRUE" *) reg s1 = 0; always @(posedge clk) if (b & x[0] & ~d) s1 <= 1'b0; else s1 <= a;
  reg s2 = 0;   always @(posedge clk) if (c & x[1] & ~a) s2 <= 1'b0; else s2 <= s1;
  reg q = 0;    always @(posedge clk) q <= a ^ c;
  reg fq = 0;   always @(posedge clk) if (q) fq <= 1'b0; else fq <= b | d;
  reg [1:0] sw; always @(posedge clk) if (a & ~b & x[3]) sw <= 2'b11; else sw <= {c, d};
  reg [1:0] mx; always @(posedge clk) if (b & c & ~x[2]) mx <= 2'b01; else if (en) mx <= {a, d};
  assign o = {fq, s2, s1, sh[3], dt, kp, n2, re, r_1, s_x, q, sw, mx, 2'b0};
endmodule
"""
KEPT = ("kp", "dt", "s1", "s2", "sh", "fq")
FOLDED = ("s_x", "r_1", "n2")


def fails(msg, bad):
    print(("FAIL " if bad else "ok   ") + msg)
    return bool(bad)


def key_cases():
    bad = 0
    for raw, ok in (({"reset_fold": 1}, True), ({"reset_fold": 1, "reset_fold_ce": True}, True),
                    ({"reset_fold_ce": True}, False), ({"reset_fold": 0, "reset_fold_ce": True}, False),
                    ({"reset_fold": 1, "ctl2d": True}, False), ({"reset_fold": 0, "ctl2d": True}, True),
                    ({"reset_fold": True}, False), ({"reset_fold": -1}, False), ({"reset_fold": "1"}, False)):
        try:
            D.options(raw)
            got = True
        except D.DefaultsError:
            got = False
        bad += fails(f"options({raw}) {'accepted' if ok else 'refused'}", got != ok)
    base = "read_verilog x.v; synth_xilinx -flatten -abc9 -arch xc7 -top t -run begin:; write_json x.json"
    s = D.rfold_split(base, D.rfold_cmds(1))
    bad += fails("rfold_split splits at map_ffs once", s.count("-run begin:map_ffs;") != 1 or
                 s.count("-run map_ffs:;") != 1)
    return bad


def ff_census(path):
    m = json.loads(Path(path).read_text())["modules"]["e"]
    names = collections.defaultdict(list)
    for n, w in m["netnames"].items():
        if not n.startswith("$"):
            for b in w["bits"]:
                names[b].append(n.split("[")[0])
    types = collections.Counter(c["type"] for c in m["cells"].values())
    srpin, init = {}, {}
    bitname = {}
    for n, w in m["netnames"].items():
        if not n.startswith("$"):
            for i, b in enumerate(w["bits"]):
                bitname.setdefault(b, f"{n}[{i}]")
    for c in m["cells"].values():
        if c["type"].startswith("FD") and c["type"][2] in "RS":
            pin = c["connections"]["R" if c["type"][2] == "R" else "S"]
            for n in names.get(c["connections"]["Q"][0], []):
                srpin[n] = pin != ["0"] and pin != ["1"]
                init[n] = str(c["parameters"].get("INIT", "x"))[-1:]
            bn = bitname.get(c["connections"]["Q"][0], "")
            if bn.startswith("mx["):
                srpin[bn] = pin != ["0"] and pin != ["1"]
                init[bn] = str(c["parameters"].get("INIT", "x"))[-1:]
    return types, srpin, init


def synth_cases(yosys, work):
    bad = 0
    (work / "e.v").write_text(EDGE)
    srl = {}
    for n in (0, 1, 4):
        base = "read_verilog e.v; synth_xilinx -flatten -abc9 -arch xc7 -top e -run begin:"
        scr = (D.rfold_split(base, D.rfold_cmds(n)) if n else base) + f"; write_json o{n}.json"
        r = subprocess.run([yosys, "-q", "-p", scr], cwd=work, capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return fails(f"yosys reset_fold = {n}", True)
        types, sr, init = ff_census(work / f"o{n}.json")
        srl[n] = sum(v for k, v in types.items() if k.startswith("SRL"))
        if n == 0:
            bad += fails("OFF: every test flip-flop has a set / reset pin",
                         [k for k in KEPT + FOLDED + ("sw",) if not sr.get(k)])
            bad += fails("OFF: s_x and sw have an undefined INIT", [k for k in ("s_x", "sw") if init.get(k) != "x"])
            continue
        bad += fails(f"reset_fold = {n}: guarded flip-flops keep set / reset", [k for k in KEPT if not sr.get(k)])
        bad += fails(f"reset_fold = {n}: other logic-driven set / reset folded", [k for k in FOLDED if sr.get(k)])
        bad += fails(f"reset_fold = {n}: folded set flip-flop s_x powers up at 1", init.get("s_x") != "1")
        bad += fails(f"reset_fold = {n}: mx[1] (reset bit beside a set bit of one wire) keeps INIT x",
                     init.get("mx[1]") != "x")
        bad += fails(f"reset_fold = {n}: mx[0] (set bit) INIT {'x' if n == 1 else '1'}",
                     init.get("mx[0]") != ("x" if n == 1 else "1"))
        want = ("x", True) if n == 1 else ("1", False)
        bad += fails(f"reset_fold = {n}: sw (set net on 2 flip-flops) INIT {want[0]}, set pin {want[1]}",
                     (init.get("sw"), sr.get("sw")) != want)
        bad += fails(f"reset_fold = {n}: SRL count unchanged ({srl[0]} -> {srl[n]})", srl[n] != srl[0])
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yosys", default=str(ROOT / "toolchain" / "oss-cad-suite" / "bin" / "yosys"))
    ap.add_argument("--keep")
    a = ap.parse_args()
    bad = key_cases()
    work = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="rfold_test_"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        bad += synth_cases(a.yosys, work)
    finally:
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
    print("FAILED" if bad else "PASSED", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
