import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
from ofx import defaults as D
import ctl2d_equiv
import rfold

EDGE = r"""
module e(input clk, input clk2, input a, b, c, d, en, input [3:0] x, output [17:0] o);
  reg s_x;      always @(posedge clk) if (a & b) s_x <= 1'b1; else s_x <= c ^ d ^ x[0] ^ x[1] ^ x[2] ^ x[3];
  reg r_1 = 1;  always @(posedge clk) if (a | c) r_1 <= 1'b0; else r_1 <= d ^ b ^ x[0] ^ x[1] ^ x[2] ^ en;
  reg re = 0;   always @(posedge clk) if (b & c) re <= 1'b0; else if (en) re <= d ^ a ^ x[0] ^ x[1] ^ x[3] ^ x[2];
  reg n2 = 0;   always @(negedge clk2) if (c & d & x[2]) n2 <= 1'b1; else n2 <= a ^ b ^ x[0] ^ x[1] ^ x[3] ^ en;
  (* keep *) reg kp = 0; always @(posedge clk) if (a & d & x[0]) kp <= 1'b0; else kp <= b ^ c ^ x[1] ^ x[2] ^ x[3] ^ en;
  (* dont_touch = "true" *) reg dt = 0; always @(posedge clk) if (b & d & x[1]) dt <= 1'b0; else dt <= c ^ a ^ x[0] ^ x[2] ^ x[3] ^ en;
  reg [3:0] sh = 4'b0110; always @(posedge clk) begin if (x == 4'h9) sh[0] <= 1'b0; else sh[0] <= a ^ b ^ c ^ x[0] ^ x[1] ^ x[2]; sh[3:1] <= sh[2:0]; end
  (* ASYNC_REG = "TRUE" *) reg s1 = 0; always @(posedge clk) if (b & x[0] & ~d) s1 <= 1'b0; else s1 <= a ^ c ^ x[1] ^ x[2] ^ x[3] ^ en;
  reg s2 = 0;   always @(posedge clk) if (c & x[1] & ~a) s2 <= 1'b0; else s2 <= s1;
  reg q = 0;    always @(posedge clk) q <= a ^ c;
  reg fq = 0;   always @(posedge clk) if (q) fq <= 1'b0; else fq <= b | d;
  reg [1:0] sw; always @(posedge clk) if (a & ~b & x[3]) sw <= 2'b11; else sw <= {c ^ a ^ x[0] ^ x[1] ^ x[2] ^ en, d ^ b ^ x[1] ^ x[2] ^ x[3] ^ en};
  reg [1:0] mx; always @(posedge clk) if (b & c & ~x[2]) mx <= 2'b01; else if (en) mx <= {a ^ c ^ x[0] ^ x[1] ^ x[3] ^ d, d ^ b ^ x[0] ^ x[3] ^ x[1] ^ c};
  assign o = {fq, s2, s1, sh[3], dt, kp, n2, re, r_1, s_x, q, sw, mx, 2'b0};
endmodule
"""
KEPT = ("kp", "dt", "s1", "s2", "sh", "fq")
FOLDED = ("s_x", "r_1", "n2")

EDGE2 = r"""
module g(input clk, input a, b, c, d, en, input din, input [5:0] x, output [12:0] o);
  reg pr_re = 0; always @(posedge clk) if (a & b) pr_re <= 1'b0; else if (en) pr_re <= c ^ d ^ x[4] ^ x[5];
  reg pr_en = 0; always @(posedge clk) if (en) begin if (a & c) pr_en <= 1'b0; else pr_en <= b ^ d ^ x[3] ^ x[5]; end
  reg al = 0;    always @(posedge clk) if (!(b & d)) al <= 1'b0; else al <= a ^ c ^ x[2] ^ x[4] ^ x[5] ^ x[0];
  reg al1;       always @(posedge clk) if (!(a | x[0])) al1 <= 1'b1; else al1 <= (b & c) ^ x[1] ^ x[5] ^ x[3] ^ x[2];
  reg ng = 0;    always @(negedge clk) if (c & d & x[1]) ng <= 1'b1; else ng <= a ^ x[3] ^ x[4] ^ x[0];
  (* IOB = "TRUE" *) reg io_a = 0; always @(posedge clk) if (a & b & x[2]) io_a <= 1'b0; else io_a <= din ^ c ^ x[5] ^ x[4] ^ x[3] ^ d;
  reg io_d = 0;  always @(posedge clk) if (a & c & x[3]) io_d <= 1'b0; else io_d <= din;
  (* KEEP = "TRUE" *) reg ku = 0; always @(posedge clk) if (b & c & ~x[0]) ku <= 1'b0; else ku <= a ^ d ^ x[3] ^ x[4];
  (* Keep *) reg km = 0; always @(posedge clk) if (b & d & ~x[1]) km <= 1'b0; else km <= (a | c) ^ x[2] ^ x[5];
  wire rst_th = c & ~d & x[2];
  reg th = 0;    always @(posedge clk) if (rst_th) th <= 1'b0; else th <= a ^ b ^ x[3] ^ x[1];
  reg fo = 0;    always @(posedge clk) if (a & ~c & x[3]) fo <= 1'b0; else fo <= b ^ d ^ x[0] ^ x[4];
  assign o = {fo, th, km, ku, io_d, io_a, ng, al1, al, pr_en, pr_re, 2'b0};
endmodule
"""
EDGE2_XDC = "create_clock -period 10.000 -name clk [get_ports clk]\nset_max_delay 4.0 -through \\\n    [get_nets rst_th]\n"
FOLDED2 = ("pr_re", "pr_en", "al", "al1", "ng", "fo")
GUARD2 = {"iob": ("io_a", "io_d"), "keep": ("ku", "km"), "xdc": ("th",)}
EDGE3 = r"""
module s(input clk, input clk2, input a, b, c, d, din, input [5:0] x, output [3:0] o);
  reg z0 = 0; always @(posedge clk2) z0 <= a ^ b ^ c;
  reg z1 = 0; always @(posedge clk) z1 <= z0;
  reg z2 = 0; always @(posedge clk) if (b & ~d & x[5]) z2 <= 1'b0; else z2 <= z1;
  reg v1 = 0; always @(posedge clk) v1 <= din;
  reg v2 = 0; always @(posedge clk) if (a & c & x[1]) v2 <= 1'b0; else v2 <= v1;
  reg f = 0;  always @(posedge clk) if (a & ~c & x[3]) f <= 1'b0; else f <= b ^ d ^ x[0] ^ x[4];
  assign o = {f, v2, z2, 1'b0};
endmodule
"""
EDGE3_XDC = "create_clock -period 10.000 -name clk [get_ports clk]\ncreate_clock -period 7.000 -name clk2 [get_ports clk2]\n"
GUARD3 = ("z2", "v2")
NOFOLD = r"""
module z(input clk, input rst, input [3:0] x, output [3:0] o);
  reg [3:0] r = 0; reg q = 0;
  always @(posedge clk) q <= x[0] ^ x[1];
  always @(posedge clk) if (rst) r <= 4'h0; else r <= {r[2:0], x[2] ^ x[3]} ^ x;
  always @(posedge clk) if (q) r[3] <= 1'b1;
  assign o = r;
endmodule
"""


def fails(msg, bad):
    print(("FAIL " if bad else "ok   ") + msg, flush=True)
    return bool(bad)


def without(guard):
    if guard == "iob":
        orig = D.rfold_guard
        D.rfold_guard = lambda: [c if not c.startswith("select -set ofx_rf_iob ") else
                                 "select -set ofx_rf_iob t:ofx_no_such_type" for c in orig()]
    elif guard == "keep":
        D.RFOLD_KEEP = "a:ASYNC_REG a:async_reg a:keep a:dont_touch a:DONT_TOUCH %u %u %u %u"
    elif guard == "xdc":
        D.xdc_through = lambda xdc: ([], [])
    elif guard == "negedge":
        orig = ctl2d_equiv.prove
        ctl2d_equiv.prove = lambda *x, **k: orig(*x, **{**k, "negedge_map": False})
    elif guard == "xdcjoin":
        D.xdc_commands = lambda text: [ln.split("#", 1)[0] for ln in text.splitlines()]
    elif guard == "sync":
        D.CONFIG["reset_fold_sync_guard"] = 0
    elif guard == "init":
        rfold.CONFIG["init_alias"] = False
        rfold.CONFIG["init_skip"] = False


INIT_IL = """module \\t
  wire input 1 \\clk
  wire input 2 \\d
  wire input 3 \\s
  {qi}wire output 4 \\q
  {ri}wire \\r
  cell $_SDFF_PP1_ \\ff
    connect \\C \\clk
    connect \\D \\d
    connect \\R \\s
    connect \\Q \\r
  end
  connect \\q \\r
end
"""


def init_unit_cases(yosys, work):
    bad = 0
    for name, pre, post, want in (("moved", ("attribute \\init 1'1\n  ", ""), ("", "attribute \\init 1'1\n  "), "proven"),
                                  ("changed", ("attribute \\init 1'1\n  ", ""), ("", "attribute \\init 1'0\n  "),
                                   "failed")):
        d = work / f"init_{name}"
        d.mkdir(parents=True, exist_ok=True)
        (d / rfold.CONFIG["files"]["pre"]).write_text(INIT_IL.format(qi=pre[0], ri=pre[1]))
        (d / rfold.CONFIG["files"]["post"]).write_text(INIT_IL.format(qi=post[0], ri=post[1]))
        (d / rfold.CONFIG["files"]["cells"]).write_text(
            "module \\t\n  cell $_SDFF_PP1_ \\ff\n    connect \\R \\s\n    connect \\Q \\r\n  end\nend\n")
        c = rfold.check(d, "t", yosys, 60)
        tag = "[init] " if name == "moved" else ""
        bad += fails(f"{tag}power-up compare, init value {name} between the aliases of a Q net: {c['verdict']} (want "
                     f"{want}; {c.get('why', '')})", c["verdict"] != want)
        if name == "changed":
            sk = (c.get("init") or {}).get("skip")
            bad += fails(f"[init] INIT guard input: the folded flip-flop whose power-up value changed ({sk})",
                         rfold.CONFIG["init_skip"] and sk != ["ff"])
    return bad


def key_cases(plugins):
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
    bad += fails("the script without the fold step is the script before rfold_split (bare)",
                 rfold.unfolded(s) != base or D.rfold_unsplit(s) != base)
    xdc = Path(tempfile.mkdtemp(prefix="rfold_x_")) / "x.xdc"
    xdc.write_text("")
    for extra in ({}, {"synth_depth": False}, {"synth_depth": "timing"}, {"dsp_pipeline": True},
                  {"clkbuf_keep_buffer_inputs": False}):
        off = D.synth_script(dict(D.options({}), **extra), xdc, plugins)[0]
        for n, ce in ((1, False), (4, False), (2, True)):
            on = D.synth_script(dict(D.options({"reset_fold": n, "reset_fold_ce": ce}), **extra), xdc, plugins)[0]
            bad += fails(f"{extra} N={n} ce={ce}: script without the fold step == script without reset_fold",
                         rfold.unfolded(on) != off or not rfold.in_script(on) or rfold.fold_n(on) != n)
        bad += fails(f"{extra}: reset_fold absent: no fold step", rfold.in_script(off))
    bad += fails("default switch off: options({}) has no reset_fold", "reset_fold" in D.options({})
                 or D.CONFIG["reset_fold_default"] != 0)
    old = D.CONFIG["reset_fold_default"]
    try:
        D.CONFIG["reset_fold_default"] = 1
        bad += fails("default switch 1: options({}) folds N=1", D.options({}).get("reset_fold") != 1)
        bad += fails("default switch 1: reset_fold = 0 stays off", D.options({"reset_fold": 0}).get("reset_fold") != 0)
        bad += fails("default switch 1: ctl2d keeps its own fold (no reset_fold, no clash)",
                     bool(D.options({"ctl2d": True}).get("reset_fold")))
    finally:
        D.CONFIG["reset_fold_default"] = old
    xdc.write_text("set_max_delay 3 -through [get_nets {rst_a u/rst_b}] -to [get_cells q_reg]\n"
                   "set_false_path -through [get_pins u_x/q_reg/R]\n"
                   "set_multicycle_path 2 -through [get_nets -hierarchical r_c[3]]\n"
                   "# set_false_path -through [get_nets commented]\n"
                   "set_false_path -through [get_nets -of_objects [get_cells z]]\n"
                   "set_max_delay 4.0 -through \\\n    [get_nets rst_bc]\n"
                   "set_false_path -through \\ # a comment after the backslash\r\n  [get_nets {rst_cc}] -to \\\n"
                   "  [get_cells q_reg]\n")
    names, unread = D.xdc_through(xdc)
    bad += fails(f"xdc_through names {names}", [n for n in names if n not in ("rst_bc", "rst_cc")] !=
                 ["r_c", "rst_a", "u/rst_b", "u_x/q_reg"])
    bad += fails(f"[xdcjoin] xdc_through joins backslash continuations as nextpnr does (rst_bc, rst_cc in {names})",
                 "rst_bc" not in names or "rst_cc" not in names)
    bad += fails(f"xdc_through unread {unread}", len(unread) != 1 or "-of_objects" not in unread[0])
    ce = D.synth_script(D.options({"reset_fold": 1, "reset_fold_ce": True}), xdc, plugins)[0]
    on = D.synth_script(D.options({"reset_fold": 1}), xdc, plugins)[0]
    st = rfold.stop(on)
    bad += fails("early stop: one select -assert-any on the fold list, right after it is read; none with "
                 "reset_fold_ce; the script without the fold step unchanged",
                 st.count(rfold.CONFIG["stop_cmd"]) != 1 or rfold.stop(ce) != ce or rfold.unfolded(st) != rfold.unfolded(on)
                 or f"/{rfold.CONFIG['files']['do']}; {rfold.CONFIG['stop_cmd']}; " not in st)
    sync = [c for c in D.rfold_guard() if "ofx_rf_s1" in c]
    bad += fails(f"[sync] H3 guard in the fold step (knob {D.CONFIG['reset_fold_sync_guard']})", len(sync) != 2)
    shutil.rmtree(xdc.parent, ignore_errors=True)
    return bad


def ff_census(path, mod):
    m = json.loads(Path(path).read_text())["modules"][mod]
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
    return types, srpin, init, set(m["netnames"])


def synth_cases(yosys, work):
    bad = 0
    (work / "e.v").write_text(EDGE)
    srl = {}
    for n in (0, 1, 4):
        base = "read_verilog e.v; synth_xilinx -flatten -abc9 -arch xc7 -top e -run begin:"
        o = work / f"bare{n}"
        o.mkdir(exist_ok=True)
        scr = (D.rfold_split(base, D.rfold_cmds(n)).replace("{out}", str(o)) if n else base) + f"; write_json o{n}.json"
        r = subprocess.run([yosys, "-q", "-p", scr], cwd=work, capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return fails(f"yosys reset_fold = {n}", True)
        types, sr, init, _ = ff_census(work / f"o{n}.json", "e")
        srl[n] = sum(v for k, v in types.items() if k.startswith("SRL"))
        if n == 0:
            bad += fails("OFF: every test flip-flop has a set / reset pin",
                         [k for k in KEPT + FOLDED + ("sw",) if not sr.get(k)])
            bad += fails("OFF: s_x and sw have an undefined INIT", [k for k in ("s_x", "sw") if init.get(k) != "x"])
            continue
        rec = rfold.finish(o, "e", scr, yosys)
        logged = {re.split(r"[ \[]", f)[0] for f in rec["flip_flops"]}
        bad += fails(f"reset_fold = {n}: the fold log names no guarded flip-flop", sorted(logged & set(KEPT)))
        if n == 1:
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
        bad += fails(f"reset_fold = {n}: in-build check of the bare script proven ({rec['check'].get('why', '')})",
                     rec["check"]["verdict"] != "proven" or rec["fallback"])
    return bad


def shipped(n, xdc, plugins):
    return D.synth_script(D.options({"reset_fold": n} if n else {}), xdc, plugins)[0]


def shipped_cases(yosys, work, plugins, guard):
    bad = 0
    (work / "g.v").write_text(EDGE2)
    xdc = work / "g.xdc"
    xdc.write_text(EDGE2_XDC)
    nets = {}
    for n in (0, 1):
        o = work / f"g{n}"
        o.mkdir(exist_ok=True)
        scr = shipped(n, xdc, plugins).replace("{top}", "g").replace("{out}", str(o))
        r = subprocess.run([yosys, "-q", "-p", f"read_verilog -sv g.v; {scr}; write_json {o / 'g.json'}"], cwd=work,
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return fails(f"yosys shipped script reset_fold = {n}", True)
        types, sr, init, nets[n] = ff_census(o / "g.json", "g")
        if n == 0:
            bad += fails("shipped OFF: every test flip-flop has a set / reset pin",
                         [k for k in FOLDED2 + sum(GUARD2.values(), ()) if not sr.get(k)])
            continue
        bad += fails("shipped N=1: reset over enable, enable over reset, active-low reset / set, falling edge, "
                     "control: folded", [k for k in FOLDED2 if sr.get(k)])
        bad += fails("shipped N=1: folded active-low set al1 (INIT x) powers up at 1", init.get("al1") != "1")
        for g, ffs in GUARD2.items():
            bad += fails(f"[{g}] shipped N=1: {', '.join(ffs)} keep their set / reset pin",
                         [k for k in ffs if not sr.get(k)])
        bad += fails("[xdc] shipped N=1: the -through net rst_th survives (as without the fold)",
                     ("rst_th" in nets[0]) and "rst_th" not in nets[1])
        rec = rfold.finish(o, "g", scr, yosys)
        bad += fails(f"shipped N=1: in-build check proven ({rfold.line(rec)})",
                     rec["check"]["verdict"] != "proven" or rec["fallback"] or rec["folded"] != len(FOLDED2))
        bad += fails("[xdc] shipped N=1: the fold log counts the XDC exclusion", rec["xdc_excluded"] < 1)
        bad += fails("[iob] shipped N=1: the fold log counts the input-register guard", rec["iob_guarded"] < 2)
        for ctl, want in ((None, "PROVEN"), ("negctl", "NOT PROVEN"), ("init", "NOT PROVEN")):
            res = ctl2d_equiv.prove(work / "g0" / "g.json", o / "g.json", work / f"eq_{ctl}", negctl=ctl == "negctl",
                                    mutant="init" if ctl == "init" else None)
            tag = "[negedge] " if ctl is None else ""
            bad += fails(f"{tag}post-map proof OFF vs N=1 {ctl or 'proof'}: {res['verdict']} (want {want}; "
                         f"{res.get('negedge_ff_mapped')} falling-edge flip-flops mapped)", res["verdict"] != want)
    return bad


def sync_cases(yosys, work, plugins):
    bad = 0
    (work / "s.v").write_text(EDGE3)
    xdc = work / "s.xdc"
    xdc.write_text(EDGE3_XDC)
    sr = {}
    for n in (0, 1):
        o = work / f"s{n}"
        o.mkdir(exist_ok=True)
        scr = shipped(n, xdc, plugins).replace("{top}", "s").replace("{out}", str(o))
        r = subprocess.run([yosys, "-q", "-p", f"read_verilog -sv s.v; {scr}; write_json {o / 's.json'}"], cwd=work,
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return fails(f"yosys sync design reset_fold = {n}", True)
        sr[n] = ff_census(o / "s.json", "s")[1]
        if n:
            rec = rfold.finish(o, "s", scr, yosys)
            bad += fails(f"sync design N=1: in-build check proven ({rfold.line(rec)})",
                         rec["check"]["verdict"] != "proven" or rec["fallback"])
    bad += fails("sync design OFF: z2, v2, f have a set / reset pin", [k for k in GUARD3 + ("f",) if not sr[0].get(k)])
    bad += fails("sync design N=1: the control f is folded", sr[1].get("f"))
    bad += fails(f"[sync] sync design N=1: synchroniser stage 2 {', '.join(GUARD3)} keeps its set / reset pin",
                 [k for k in GUARD3 if not sr[1].get(k)])
    return bad


def bound_cases():
    bad = 0
    d = Path(tempfile.mkdtemp(prefix="rfold_b_"))
    try:
        old = rfold.CONFIG["wall_factor"]
        rfold.CONFIG["wall_factor"] = 1000
        try:
            with open(d / "l", "w") as fh:
                rc, cpu, why = rfold.run_cpu_bounded([sys.executable, "-c", "while True: pass"], fh, d, 0.5)
        finally:
            rfold.CONFIG["wall_factor"] = old
        bad += fails(f"CPU bound 0.5 s: a busy process is ended by the CPU bound (rc {rc}, {cpu:.2f} s CPU, {why})",
                     rc is not None or why is not None or cpu < 0.5)
        old = rfold.CONFIG["wall_factor"]
        rfold.CONFIG["wall_factor"] = 4
        try:
            with open(d / "l", "w") as fh:
                rc, cpu, why = rfold.run_cpu_bounded(["sleep", "30"], fh, d, 0.5)
        finally:
            rfold.CONFIG["wall_factor"] = old
        bad += fails(f"CPU bound 0.5 s, wall 2 s: an idle process is ended by the wall bound, not counted as a timeout "
                     f"(rc {rc}, {cpu:.2f} s CPU, {why})", why != "wall" or rc is None)
        with open(d / "l", "w") as fh:
            rc, cpu, why = rfold.run_cpu_bounded(["true"], fh, d, 5)
        bad += fails(f"CPU bound: a short process exits normally (rc {rc}, {why})", rc != 0 or why is not None)
        pre = d / rfold.CONFIG["files"]["pre"]
        got = []
        for mb in (0, 14.6, 90.6, 500):
            with open(pre, "wb") as fh:
                fh.truncate(int(mb * 1e6))
            got.append(rfold.bound(d)[0])
        want = [120.0, 266.0, 1026.0, 1800.0]
        bad += fails(f"CPU bound scales with the design: 0 / 14.6 / 90.6 / 500 MB -> {got} s (want {want}, "
                     f"{rfold.bound(d)[1]})", any(abs(x - y) > 0.5 for x, y in zip(got, want)))
        old = rfold.CONFIG["timeout_s"]
        rfold.CONFIG["timeout_s"] = 7.0
        try:
            ov = rfold.bound(d)
        finally:
            rfold.CONFIG["timeout_s"] = old
        bad += fails(f"CPU bound: OFX_RFOLD_CHECK_S overrides it ({ov})", ov[0] != 7.0 or "OFX_RFOLD_CHECK_S" not in ov[1])
        wl = [rfold.wall(x) for x in (120.0, 1026.0, 1800.0)]
        bad += fails(f"wall bound: 10 x the CPU bound, at most the CPU bound + 1200 s: 120 / 1026 / 1800 s -> {wl}",
                     wl != [1200.0, 2226.0, 3000.0])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return bad


def sabotage(script, kind):
    n = rfold.fold_n(script)
    legal = f"{D.RFOLD_LEGAL} -minsrst {n + 1} @ofx_rf_do"
    if kind == "init0":
        s = script.replace("setundef -one -init @ofx_rf_set", "setundef -zero -init @ofx_rf_set")
    elif kind == "prio":
        s = script.replace(legal, "chtype " + " ".join(f"-map $_SDFFE_{c}{p}{v}{e}_ $_SDFFCE_{c}{p}{v}{e}_"
                                                       for c in "PN" for p in "PN" for v in "01" for e in "PN")
                           + " @ofx_rf_do; " + legal)
    else:
        pols = []
        for t, k in (("SDFF", 0), ("SDFFE", 1), ("SDFFCE", 1)):
            for c in "PN":
                for v in "01":
                    for e in (["P", "N"] if k else [""]):
                        pols.append((f"$_{t}_{c}P{v}{e}_", f"$_{t}_{c}N{v}{e}_"))
        s = script.replace(legal, "chtype " + " ".join(f"-map {a} {b} -map {b} {a}" for a, b in pols)
                           + " @ofx_rf_do; " + legal)
    assert s != script, kind
    return s


WRAP = ("import os, sys, runpy; sys.argv = sys.argv[1:]; sys.path.insert(0, os.path.dirname(sys.argv[0])); import rfold\n"
        "k = os.environ.get('RFT_KILL')\n"
        "if k: setattr(rfold, k, lambda *a, **kw: os._exit(137))\n"
        "if os.environ.get('RFT_NO_TRUST'): rfold.trusted = lambda *a, **kw: True\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')")


def build_cases(work, plugins, guard=None):
    bad = 0
    py = sys.executable
    (work / "z.v").write_text(NOFOLD)
    (work / "z.xdc").write_text("create_clock -period 10.000 -name clk [get_ports clk]\n")
    (work / "g.xdc").write_text(EDGE2_XDC)
    (work / "g.v").write_text(EDGE2)
    base_env = {"RFT_NO_TRUST": "1"} if guard == "trust" else {"RFT_NO_INIT_GUARD": "1"} if guard == "init" else {}

    def build(top, script, name, env=None, fresh=True):
        out = work / "b" / name
        if fresh:
            shutil.rmtree(out, ignore_errors=True)
        cmd = [py, "-c", WRAP, str(ROOT / "flow" / "build_openxc7.py"), str(work), "--top", top, "--xdc",
               str(work / f"{top}.xdc"), "--out", str(out), "--rtl", f"{top}.v", "--stop-after", "yosys", "--run"]
        cmd += ["--synth", script] if script else []
        r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **base_env, **(env or {})})
        return out, r
    zx = work / "z.xdc"
    off, r0 = build("z", shipped(0, zx, plugins), "z_off")
    on, r1 = build("z", shipped(1, zx, plugins), "z_on")
    rec = rfold.read(on)
    bad += fails(f"nothing folds: rfold.json folded 0, check skipped, synthesized again ({rfold.line(rec)})",
                 r0.returncode or r1.returncode or not rec or rec["folded"] != 0 or rec["check"]["verdict"] != "skipped"
                 or not rec.get("resynth") or rec["netlist"] != "unfolded")
    bad += fails("nothing folds: the folded run stopped at the fold decision (no full folded synthesis)",
                 not rec or not rec.get("stopped_early") or not rfold.stopped(on / "yosys.folded.log"))
    bad += fails("nothing folds: netlist byte-identical to the build without reset_fold",
                 not (on / "z.json").exists() or (off / "z.json").read_bytes() != (on / "z.json").read_bytes())
    gx = work / "g.xdc"
    goff, r0 = build("g", shipped(0, gx, plugins), "g_off")
    gon, r1 = build("g", shipped(1, gx, plugins), "g_on")
    rec = rfold.read(gon)
    bad += fails(f"build: folded and proven ({rfold.line(rec)})", r1.returncode or not rec or
                 rec.get("netlist") != "folded" or (gon / "g.json").read_bytes() == (goff / "g.json").read_bytes())
    offb, onb = (goff / "g.json").read_bytes(), (gon / "g.json").read_bytes()
    g1 = sabotage(shipped(1, gx, plugins), "pol")
    k, r = build("g", g1, "g_kill", {"RFT_KILL": "check"})
    bad += fails(f"[trust] F1 killed at the check (broken fold): g.json left, no record (rc {r.returncode})",
                 r.returncode != 137 or not (k / "g.json").exists() or (k / "rfold.json").exists())
    k, r = build("g", g1, "g_kill", fresh=False)
    rec = rfold.read(k)
    bad += fails(f"[trust] F1 same command again: yosys redone, check {rec and rec['check']['verdict']}, netlist "
                 f"without the fold", r.returncode or "[redo] yosys" not in r.stdout or "[skip] yosys" in r.stdout or
                 not (k / "g.json").exists() or (k / "g.json").read_bytes() != offb)
    k, r = build("g", g1, "g_kill", fresh=False)
    bad += fails("F1 third run: the vouched netlist is kept ([skip] yosys, no redo)",
                 r.returncode or "[skip] yosys" not in r.stdout or "[redo]" in r.stdout or
                 (k / "g.json").read_bytes() != offb)
    k, r = build("g", g1, "g_killv", {"RFT_KILL": "vouch"})
    k, r2 = build("g", g1, "g_killv", fresh=False)
    bad += fails(f"[trust] F1 killed after the resynthesis, before the record vouched: redone, netlist without the "
                 f"fold (rc {r.returncode}, {r2.returncode})", r.returncode != 137 or r2.returncode or
                 "[redo] yosys" not in r2.stdout or (k / "g.json").read_bytes() != offb)
    (gon / "g.json").write_bytes(offb)
    _, r = build("g", shipped(1, gx, plugins), "g_on", fresh=False)
    bad += fails("[trust] F1 another file as g.json beside a proven record: redone, the folded netlist again",
                 r.returncode or "[redo] yosys" not in r.stdout or (gon / "g.json").read_bytes() != onb)
    b, r = build("g", sabotage(shipped(1, gx, plugins), "init0"), "g_initguard")
    rec = rfold.read(b)
    skipped = (rec or {}).get("init_skipped") or []
    bad += fails(f"[init] INIT guard: {len(skipped)} folded flip-flop(s) left out for their power-up value, the rest "
                 f"folded and proven ({rec and rfold.line(rec)}), build rc {r.returncode}",
                 r.returncode != 0 or not rec or len(skipped) != 1 or rec["check"]["verdict"] != "proven" or
                 rec.get("netlist") != "folded" or rec.get("folded") != len(FOLDED2) - 1 or
                 "INIT guard" not in r.stdout or (b / "g.json").read_bytes() in (offb, onb))
    if guard:
        return bad
    b, r = build("g", shipped(1, gx, plugins), "g_starved", {"OFX_RFOLD_WALL_FACTOR": "0.0000001"})
    rec = rfold.read(b)
    bad += fails(f"F4 starved check: verdict {rec and rec['check']['verdict']} recorded, WARNING, netlist without the "
                 f"fold, build rc {r.returncode}", r.returncode != 0 or not rec or rec["check"]["verdict"] != "starved"
                 or rec["netlist"] != "unfolded" or "WARNING: in-build check STARVED" not in r.stdout or
                 not (b / "g.json").exists() or (b / "g.json").read_bytes() != offb)
    for kind in ("prio", "pol", "timeout"):
        scr = shipped(1, gx, plugins) if kind == "timeout" else sabotage(shipped(1, gx, plugins), kind)
        b, r = build("g", scr, f"g_{kind}", {"OFX_RFOLD_CHECK_S": "0.01", "OFX_RFOLD_WALL_FACTOR": "100000"}
                     if kind == "timeout" else None)
        rec = rfold.read(b)
        same = (b / "g.json").exists() and (b / "g.json").read_bytes() == (goff / "g.json").read_bytes()
        bad += fails(f"G1 {kind}: check {rec and rec['check']['verdict']} -> netlist without the fold "
                     f"(byte-identical {same}), build rc {r.returncode}",
                     r.returncode != 0 or not rec or rec["check"]["verdict"] == "proven" or not rec["fallback"] or
                     rec["netlist"] != "unfolded" or not same or "the unfolded netlist is kept" not in r.stdout)
        if kind == "timeout":
            c = rec["check"] if rec else {}
            bad += fails(f"F4 timeout logged clearly as a CPU-time bound ({c.get('why')})",
                         c.get("verdict") != "timeout" or c.get("bound") != "cpu" or "TIMED OUT" not in r.stdout
                         or "CPU-time bound" not in r.stdout)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yosys", default=str(ROOT / "toolchain" / "oss-cad-suite" / "bin" / "yosys"))
    ap.add_argument("--plugins", default=str(ROOT / "toolchain" / "openxc7" / D.CONFIG["plugins"]))
    ap.add_argument("--keep")
    ap.add_argument("--without", choices=["iob", "keep", "xdc", "negedge", "xdcjoin", "sync", "trust", "init"])
    a = ap.parse_args()
    if a.without:
        without(a.without)
    plugins = Path(a.plugins)
    bad = key_cases(plugins)
    if not a.without:
        bad += bound_cases()
    work = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="rfold_test_"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        if a.without == "init":
            bad += init_unit_cases(a.yosys, work)
            bad += build_cases(work, plugins, a.without)
        elif a.without == "trust":
            bad += build_cases(work, plugins, a.without)
        else:
            bad += synth_cases(a.yosys, work)
            bad += shipped_cases(a.yosys, work, plugins, a.without)
            bad += sync_cases(a.yosys, work, plugins)
            bad += init_unit_cases(a.yosys, work)
            if not a.without:
                bad += build_cases(work, plugins)
    finally:
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
    print("FAILED" if bad else "PASSED", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
