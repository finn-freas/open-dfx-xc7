"""Tests of the SystemVerilog front-end choice (flow/build_openxc7.py --frontend, ofx [project] frontend;
docs/sv-frontend.md). Each case synthesizes a small design up to yosys; exit status 1 on any failure.

  python3 flow/frontend_test.py [--out DIR] [-k NAME]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import defaults
from ofx import project as P

PLAIN = """module plain(input clk, input [7:0] a, output reg [7:0] q);
  always @(posedge clk) q <= q + a;
endmodule
"""
SV = """package sv_pkg;
  typedef struct packed { logic [3:0] hi; logic [3:0] lo; } pair_t;
  localparam pair_t INIT = '{hi: 4'h3, lo: 4'h5};
endpackage
module sv_only import sv_pkg::*; (input logic clk, input logic [7:0] a, output logic [7:0] q);
  pair_t r = INIT;
  always_ff @(posedge clk) r <= pair_t'(a ^ r);
  assign q = {r.hi, r.lo};
endmodule
"""
DEFS = """module defs(output logic [1:0] o);
  typedef struct packed { logic a; logic b; } s_t;
  localparam s_t K = '{a: 1'b1, b: 1'b0};
  logic [7:0] tbl [2];
  logic unused_k;
  assign unused_k = K.a ^ K.b;
`ifdef YOSYS
  assign o[0] = 1'b1;
`else
  assign o[0] = 1'b0;
`endif
`ifdef SYNTHESIS
  assign o[1] = 1'b1;
`else
  assign o[1] = 1'b0;
`endif
  always_comb begin
    for (int i = 0; i < 2; i++) tbl[i] = 8'(i);
  end
endmodule
"""
XDC = "create_clock -period 10.000 -name clk [get_ports clk]\n"


def build(out, name, text, frontend=None, ext=".sv", extra=(), impl="impl", src="src", keep=False, dname=None):
    d = out / (dname or name)
    (d / src).mkdir(parents=True, exist_ok=True)
    f = d / src / f"{name}{ext}"
    if not f.exists() or f.read_text() != text:
        f.write_text(text)
    (d / "c.xdc").write_text(XDC)
    o = d / impl
    if o.exists() and not keep:
        shutil.rmtree(o)
    cmd = [sys.executable, str(ROOT / "flow" / "build_openxc7.py"), str(d / src), "--top", name, "--xdc",
           str(d / "c.xdc"), "--out", str(o), "--stop-after", "yosys", "--run"]
    cmd += (["--frontend", frontend] if frontend else []) + list(extra) + ["--rtl", f.name]
    r = subprocess.run(cmd, capture_output=True, text=True)
    js = o / f"{name}.json"
    rec = o / "frontend.json"
    try:
        recd = json.loads(rec.read_text())
    except (OSError, ValueError):
        recd = None
    return {"rc": r.returncode, "out": r.stdout + r.stderr, "json": js if js.exists() else None, "rec": recd,
            "ys": (o / "yosys.log").read_text(errors="replace") if (o / "yosys.log").exists() else ""}


def note(r):
    return next((ln for ln in r["out"].splitlines() if ln.startswith("frontend:")), None)


def t_plain_auto_is_builtin(out):
    a, b = build(out, "plain", PLAIN, "auto", ".v"), build(out, "plain", PLAIN, None, ".v", impl="impl_default")
    assert a["rc"] == 0 and b["rc"] == 0, (a["out"][-500:], b["out"][-500:])
    assert a["rec"]["frontend"] == "builtin", a["rec"]
    assert note(a) and "read_verilog -sv" in note(a), note(a)
    assert note(b) is None, "no --frontend: no note, output as before"
    assert a["json"].read_bytes() == b["json"].read_bytes(), "auto must give the builtin netlist byte for byte"
    assert "read_slang" not in a["ys"]


def t_sv_auto_falls_back(out):
    r = build(out, "sv_only", SV, "auto")
    assert r["rc"] == 0, r["out"][-800:]
    assert r["rec"]["frontend"] == "slang", r["rec"]
    assert "built-in parser fails" in note(r) and "yosys-slang" in note(r), note(r)
    assert "read_slang" in r["ys"] and "-DYOSYS" in r["ys"], "fallback reads with slang, YOSYS defined"
    assert (out / "sv_only" / "impl" / "yosys_builtin.log").exists()


def t_explicit_builtin_wins(out):
    r = build(out, "sv_only", SV, "builtin")
    assert r["rc"] != 0, "--frontend builtin must not fall back"
    assert r["rec"] is None and "read_slang" not in r["ys"]
    assert "--frontend builtin" in note(r), note(r)


def t_explicit_slang(out):
    r = build(out, "plain", PLAIN, "slang", ".v")
    assert r["rc"] == 0 and "read_slang" in r["ys"], r["out"][-500:]
    assert "-DYOSYS" not in r["ys"], "explicit slang: only the user's --slang-arg"
    assert "--frontend slang" in note(r)


def t_fallback_defines(out):
    r = build(out, "defs", DEFS, "auto")
    assert r["rc"] == 0, r["out"][-800:]
    assert r["rec"]["frontend"] == "slang", r["rec"]
    p = subprocess.run([str(ROOT / "toolchain" / "oss-cad-suite" / "bin" / "yosys"), "-q", "-p",
                        f"read_json {r['json']}; read_verilog -overwrite +/xilinx/cells_sim.v; hierarchy -top defs; flatten; "
                        "opt; sat -prove o 2'b11 -verify"], capture_output=True, text=True)
    assert p.returncode == 0, "YOSYS and SYNTHESIS both defined in the fallback, as in read_verilog -sv: " + p.stdout[-400:]


def t_rerun_keeps_choice(out):
    r = build(out, "sv_only", SV, "auto")
    d = out / "sv_only"
    cmd = [sys.executable, str(ROOT / "flow" / "build_openxc7.py"), str(d / "src"), "--top", "sv_only", "--xdc",
           str(d / "c.xdc"), "--out", str(d / "impl"), "--stop-after", "yosys", "--run", "--frontend", "auto",
           "--rtl", "sv_only.sv"]
    r2 = subprocess.run(cmd, capture_output=True, text=True)
    assert r2.returncode == 0 and "[skip] yosys" in r2.stdout, r2.stdout
    assert "yosys-slang" in next(ln for ln in r2.stdout.splitlines() if ln.startswith("frontend:"))
    assert r["rc"] == 0
    (d / "impl" / "sv_only.json").unlink()
    (d / "impl" / "yosys_builtin.log").unlink()
    r3 = subprocess.run(cmd, capture_output=True, text=True)
    assert r3.returncode == 0 and not (d / "impl" / "yosys_builtin.log").exists(), \
        "same sources, netlist removed (ofx re-synthesis): straight to yosys-slang"
    assert r3.stdout.count("[run] yosys") == 1, r3.stdout


def t_late_failure_no_fallback(out):
    r = build(out, "plain", PLAIN, "auto", ".v", extra=["--synth", "synth_xilinx -top {top}; no_such_command"],
              impl="impl_late")
    assert r["rc"] != 0, "a failure after reading the design is not hidden by a second front end"
    assert "not a front-end failure" in r["out"], r["out"][-400:]
    assert r["rec"] is None and "read_slang" not in r["ys"]


MEDGE = """module medge(input clk, input a, input b, output reg q);
  always @(posedge clk or posedge a or posedge b) q <= a;
endmodule
"""
MISSING = """module missing(input clk, input a, output q);
  missing_mod u (.clk(clk), .a(a), .q(q));
endmodule
"""


def t_error_in_path_not_frontend(out):
    """A source path containing the word ERROR (yosys echoes it) does not make a failure in proc a front-end failure
    (checker's scenario: build/check/scripts/v7.sh, case A)."""
    for src in ("ERROR_CORR", "src"):
        r = build(out, "medge", MEDGE, "auto", ".v", src=src, impl=f"impl_{src}")
        o = out / "medge" / f"impl_{src}"
        assert r["rc"] != 0, (src, r["out"][-400:])
        assert "yosys failed after reading the design (not a front-end failure)" in r["out"], (src, r["out"][-400:])
        assert "Executing PROC_DFF" in r["ys"] and "read_slang" not in r["ys"], src
        assert not (o / "yosys_builtin.log").exists() and r["json"] is None and r["rec"] is None, src


DISPLAY_MEDGE = """module dmedge(input clk, input a, input b, output reg q);
  initial $display("ERROR: dmedge elaborated");
  always @(posedge clk or posedge a or posedge b) q <= a;
endmodule
"""
DISPLAY_OK = """module dok(input clk, input [7:0] a, output reg [7:0] q);
  initial $display("ERROR: dok elaborated");
  always @(posedge clk) q <= q + a;
endmodule
"""


def t_display_error_not_frontend(out):
    """A design whose $display("ERROR: ...") yosys prints while it reads the sources: a later failure (proc) is not a
    front-end failure, and a design that synthesizes stays with the built-in parser."""
    r = build(out, "dmedge", DISPLAY_MEDGE, "auto", ".v")
    o = out / "dmedge" / "impl"
    assert "ERROR: dmedge elaborated" in r["ys"] and "Executing PROC_DFF" in r["ys"], r["ys"][-600:]
    assert r["rc"] != 0, r["out"][-400:]
    assert "yosys failed after reading the design (not a front-end failure)" in r["out"], r["out"][-400:]
    assert "read_slang" not in r["ys"] and not (o / "yosys_builtin.log").exists() and r["rec"] is None
    r = build(out, "dok", DISPLAY_OK, "auto", ".v")
    assert r["rc"] == 0 and r["rec"]["frontend"] == "builtin" and "ERROR: dok elaborated" in r["ys"], r["out"][-400:]


def t_error_path_frontend_failure_falls_back(out):
    r = build(out, "sv_only", SV, "auto", src="ERROR_CORR", dname="sv_err")
    assert r["rc"] == 0 and r["rec"]["frontend"] == "slang", r["out"][-800:]
    n = note(r)
    assert ": ERROR: " in n and "Running command" not in n and "Parsing" not in n, n


def t_hierarchy_failure_falls_back(out):
    """A module missing from the sources fails in the hierarchy pass: a front-end failure, so yosys-slang reads the
    design too (and fails); the build fails with no netlist left behind."""
    r = build(out, "missing", MISSING, "auto", ".v")
    o = out / "missing" / "impl"
    assert r["rc"] != 0 and (o / "yosys_builtin.log").exists(), r["out"][-600:]
    assert "ERROR: Module `\\missing_mod'" in note(r), note(r)
    assert "read_slang" in r["ys"] and "unknown module 'missing_mod'" in r["ys"], r["ys"][-600:]
    assert r["json"] is None and r["rec"]["frontend"] == "slang"


def t_error_lines(out):
    sys.path.insert(0, str(ROOT / "flow"))
    import build_openxc7 as bo
    import svtests_run as st
    yes = ["ERROR: Multiple edge sensitive events found for this signal!",
           "/x/ERROR_CORR/top.sv:7: ERROR: syntax error, unexpected TOK_DEFAULT",
           "../fe/C/top.sv:6: ERROR: unknown module 'BUFG'", "ERROR: Design elaboration failed; see full log for details",
           "a.sv:3:5: error: unknown module 'x'", "top.v:4.2-4.9: ERROR: x"]
    no = ["-- Running command `read_verilog -sv /x/ERROR_CORR/top.v; synth_xilinx -top top' --",
          "Parsing SystemVerilog input from `/x/ERROR_CORR/top.v' to AST representation.",
          "Creating decoders for process `\\top.$/x/ERROR_CORR/top.v:2$proc$1'.",
          "  BUFG g(.I(clk), .O(cb));", "../a.sv:6: NOTE: asynchronous load", "Warning: ERROR: in a message",
          "Build failed: 1 error, 0 warnings", "Executing ERROR_CORR pass"]
    for ln in yes:
        assert bo.is_error_line(ln) and re.match(st.ERROR_RE, ln), ln
    for ln in no:
        assert not bo.is_error_line(ln) and not re.match(st.ERROR_RE, ln), ln
    late = "\n".join(["-- Running command `read_verilog -sv /x/ERROR_CORR/top.v; synth_xilinx -top top' --",
                      "1. Executing Verilog-2005 frontend: /x/ERROR_CORR/top.v",
                      "Parsing SystemVerilog input from `/x/ERROR_CORR/top.v' to AST representation.",
                      "2.4.9. Executing PROC_DFF pass (convert process syncs to FFs).",
                      "ERROR: Multiple edge sensitive events found for this signal!",
                      "Creating register for signal `\\top.\\q' using process `\\top.$/x/ERROR_CORR/top.v:2$proc$1'."])
    early = "\n".join(["-- Running command `read_verilog -sv /x/ERROR_CORR/top.sv; synth_xilinx -top top' --",
                       "1. Executing Verilog-2005 frontend: /x/ERROR_CORR/top.sv",
                       "/x/ERROR_CORR/top.sv:7: ERROR: syntax error, unexpected TOK_DEFAULT",
                       "Parsing SystemVerilog input from `/x/ERROR_CORR/top.sv' to AST representation."])
    display = "\n".join(["1. Executing Verilog-2005 frontend: dmsg.v",
                         "Generating RTLIL representation for module `\\dmsg'.",
                         "ERROR: dmsg elaborated",
                         "2. Executing SYNTH_XILINX pass.",
                         "2.4.9. Executing PROC_DFF pass (convert process syncs to FFs).",
                         "ERROR: Multiple edge sensitive events found for this signal!"])
    for f in (bo.failed_in_frontend, st.failed_in_frontend):
        assert not f(late) and f(early) and not f(display), f
    assert bo.first_error(late) == "ERROR: Multiple edge sensitive events found for this signal!"
    assert bo.first_error(early).startswith("/x/ERROR_CORR/top.sv:7: ERROR: syntax error")
    assert st.first_error(late) == bo.first_error(late)


def t_frontend_record_unusable(out):
    """frontend.json unreadable or of an older layout: no traceback; with a netlist there, it is synthesized again
    and the place and route outputs of the old netlist go (re-synthesize rather than trust)."""
    r = build(out, "plain", PLAIN, "auto", ".v", impl="impl_rec")
    assert r["rc"] == 0, r["out"][-400:]
    o = out / "plain" / "impl_rec"
    pnr = [o / "plain.fasm", o / "plain.bit", o / "nextpnr.rc"]
    for bad in ('{"frontend": "slang"', '{"frontend": "slang", "why": "old"}', "[1]"):
        (o / "frontend.json").write_text(bad)
        for p in pnr:
            p.write_text("0\n")
        r = build(out, "plain", PLAIN, "auto", ".v", impl="impl_rec", keep=True)
        assert r["rc"] == 0 and "Traceback" not in r["out"], (bad, r["out"][-600:])
        assert "[redo] yosys" in r["out"] and "[run] yosys" in r["out"], (bad, r["out"][-600:])
        assert not any(p.exists() for p in pnr), bad
        assert r["rec"]["frontend"] == "builtin" and "sources" in r["rec"], (bad, r["rec"])
    (o / "plain.json").unlink()
    (o / "frontend.json").write_text('{"frontend": "slang"')
    r = build(out, "plain", PLAIN, "auto", ".v", impl="impl_rec", keep=True)
    assert r["rc"] == 0 and "Traceback" not in r["out"] and "[redo] yosys" not in r["out"], r["out"][-600:]
    assert r["rec"]["frontend"] == "builtin", r["rec"]


def proj(out, extra="", name="p"):
    d = out / "proj" / name
    if d.exists():
        shutil.rmtree(d)
    (d / "src").mkdir(parents=True)
    (d / "src" / "plain.v").write_text(PLAIN)
    (d / "c.xdc").write_text(XDC)
    (d / "ofx.toml").write_text(f'[project]\nname = "p"\ntop = "plain"\npart = "xc7a35tcsg324-1"\n'
                                f'sources = ["src/plain.v"]\nconstraints = ["c.xdc"]\n{extra}')
    return d


def ofx_cmd(d, *args):
    r = subprocess.run([sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(d), "build"] + list(args),
                       capture_output=True, text=True)
    line = next((ln for ln in r.stdout.splitlines() if "build_openxc7.py" in ln), "")
    return r, line


def t_ofx_default_auto(out):
    r, line = ofx_cmd(proj(out))
    assert r.returncode == 0, r.stderr
    assert "--frontend auto" in line, line


def t_ofx_project_setting(out):
    _, line = ofx_cmd(proj(out, 'frontend = "builtin"\nslang_args = ["--ignore-initial"]\n'))
    assert "--frontend builtin" in line and "--slang-arg=--ignore-initial" in line, line


def t_ofx_cli_wins(out):
    _, line = ofx_cmd(proj(out, 'frontend = "builtin"\n'), "--frontend", "slang")
    assert "--frontend slang" in line and "--frontend builtin" not in line, line


INC_TOP = """`include "widths.svh"
module inc_top(input logic clk, input logic [`W-1:0] a, output logic [`W-1:0] q);
`ifdef DOUBLE
  logic [`W-1:0] r;
  always_ff @(posedge clk) begin r <= a; q <= r; end
`else
  always_ff @(posedge clk) q <= a;
`endif
endmodule
"""


def t_include_dirs_defines(out):
    d = out / "inc"
    (d / "hdr").mkdir(parents=True, exist_ok=True)
    (d / "hdr" / "widths.svh").write_text("`define W 6\n")
    for fe in ("builtin", "slang"):
        r = build(out, "inc_top", INC_TOP, fe, extra=[f"--incdir={d / 'hdr'}", "--define=DOUBLE"], impl=f"impl_{fe}")
        assert r["rc"] == 0, (fe, r["out"][-600:])
        p = subprocess.run([str(ROOT / "toolchain" / "oss-cad-suite" / "bin" / "yosys"), "-q", "-p",
                            f"read_json {r['json']}; read_verilog -overwrite +/xilinx/cells_sim.v; select -assert-count 12 t:FDRE"], capture_output=True, text=True)
        assert p.returncode == 0, (fe, "2 x 6-bit registers: W from the include file, DOUBLE defined", p.stdout[-300:])
    _, line = ofx_cmd(proj(out, 'include_dirs = ["hdr"]\ndefines = ["DOUBLE", "N=3"]\n'))
    assert "--incdir=" in line and line.split("--incdir=")[1].split()[0].endswith("/hdr"), line
    assert "--define=DOUBLE" in line and "--define=N=3" in line, line


RR_TOP = """`include "w.svh"
package rr_pkg;
  typedef struct packed { logic [3:0] hi; logic [3:0] lo; } pair_t;
  localparam pair_t INIT = '{hi: 4'h3, lo: 4'h5};
endpackage
module rr_top import rr_pkg::*; (input logic clk, input logic [1:0] a, output logic [`W-1:0] q);
  logic [`W-1:0] mem [0:3];
  initial $readmemh("m.hex", mem);
  pair_t r = INIT;
  always_ff @(posedge clk) begin r <= pair_t'(r + 8'd1); q <= mem[a] ^ {r.hi, r.lo}; end
endmodule
"""


def rr_build(out, shadow):
    """rr_top (the built-in parser fails, yosys-slang reads it) with an include and a $readmemh file next to it,
    built with --rtl-root src from a separate working directory; shadow: that directory holds another m.hex."""
    d = out / ("rr_shadow" if shadow else "rr")
    if d.exists():
        shutil.rmtree(d)
    (d / "src").mkdir(parents=True)
    (d / "run").mkdir()
    (d / "src" / "rr_top.sv").write_text(RR_TOP)
    (d / "src" / "w.svh").write_text("`define W 8\n")
    (d / "src" / "m.hex").write_text("11\n22\n33\n44\n")
    if shadow:
        (d / "run" / "m.hex").write_text("aa\nbb\ncc\ndd\n")
    (d / "c.xdc").write_text(XDC)
    cmd = [sys.executable, str(ROOT / "flow" / "build_openxc7.py"), str(d / "src"), "--top", "rr_top", "--xdc",
           str(d / "c.xdc"), "--out", str(d / "impl"), "--stop-after", "yosys", "--run", "--frontend", "auto",
           "--rtl-root", str(d / "src"), "--rtl", "rr_top.sv"]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=d / "run")
    return d, r


def t_rtl_root_check_per_frontend(out):
    d, r = rr_build(out, False)
    assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
    o = d / "impl"
    assert json.loads((o / "frontend.json").read_text())["frontend"] == "slang"
    assert "rtl root" not in r.stdout, "built-in fails on both sides (quiet), yosys-slang elaborates the same design"
    assert (o / "rtl_root_check_slang" / "root.log").exists(), "the check ran with yosys-slang"
    assert (o / "yosys.cwd").read_text().strip() == str(d / "src"), "yosys-slang ran in the rtl root"
    assert "read_slang" in (o / "yosys.log").read_text() and " rr_top.sv" in (o / "yosys.log").read_text()
    d2, r2 = rr_build(out, True)
    assert r2.returncode == 0, (r2.stdout + r2.stderr)[-800:]
    o2 = d2 / "impl"
    line = next((ln for ln in r2.stdout.splitlines() if ln.startswith("rtl root")), "")
    assert "elaborates another design" in line, r2.stdout[-800:]
    assert (o2 / "yosys.cwd").read_text().strip() == str(d2 / "run"), "shadowed m.hex: the old resolution is kept"
    assert str(d2 / "src" / "rr_top.sv") in (o2 / "yosys.log").read_text(), "absolute path read"


def t_ofx_slang_plugin_stale(out):
    sv = ROOT / "toolchain" / "oss-cad-suite" / "share" / "yosys" / "plugins" / "slang.so"
    assert defaults.slang_plugin({}) == sv.resolve(), defaults.slang_plugin({})
    r = build(out, "sv_only", SV, "auto")
    assert r["rc"] == 0 and r["rec"]["slang_plugin_sha256"] == defaults.slang_sha256({}), \
        "build_openxc7.py and ofx/defaults.py name the same plugin bytes"
    assert defaults.slang_plugin({"OFX_SLANG_PLUGIN": "build/x/slang.so"}) == (ROOT / "build" / "x" / "slang.so").resolve()
    d = proj(out)
    impl = P.Project(d / "ofx.toml").build / "impl"
    for fe, sha, stale in (("slang", "0" * 64, True), ("slang", defaults.slang_sha256({}), False),
                           ("builtin", None, False)):
        impl.mkdir(parents=True, exist_ok=True)
        (impl / "frontend.json").write_text(json.dumps({"frontend": fe, "slang_plugin_sha256": sha}))
        rr, _ = ofx_cmd(d)
        assert rr.returncode == 0, rr.stderr[-400:]
        assert ("yosys-slang plugin changed" in rr.stdout) == stale, (fe, sha, rr.stdout[-600:])
    _, line = ofx_cmd(d, "--frontend", "slang")
    assert "--frontend slang" in line


def t_ofx_bad_value(out):
    try:
        P.Project(proj(out, 'frontend = "verific"\n') / "ofx.toml")
    except P.ProjectError as e:
        assert "frontend must be one of" in str(e)
    else:
        raise AssertionError("frontend = \"verific\" accepted")


DFX_RM_SV = """package rm_pkg;
  typedef struct packed { logic [31:0] a; logic [31:0] b; } pair_t;
endpackage
module rm_core import rm_pkg::*; (input logic valid, input logic [9:0] funct, input logic [31:0] rs1,
                                  input logic [31:0] rs2, output logic [31:0] rd, output logic ready);
  pair_t p;
  assign p = '{a: rs1, b: rs2};
  assign rd = funct[0] ? (p.a | ~p.b) : (p.a & ~p.b);
  assign ready = valid;
endmodule
"""


def dfx_build(out, name, rm_sv=False, frontend=None, prep=None):
    d = out / "dfx" / name
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(ROOT / "examples" / "dfx_a50", d, ignore=shutil.ignore_patterns("build"))
    if rm_sv:
        (d / "rm" / "rm_core_andn.v").write_text(DFX_RM_SV)
    if prep:
        prep(d)
    if frontend:
        t = (d / "ofx.toml").read_text().replace("seed = 1\n", f'seed = 1\nfrontend = "{frontend}"\n')
        (d / "ofx.toml").write_text(t)
    r = subprocess.run([sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(d), "dfx", "build", "--run"],
                       capture_output=True, text=True)
    return d, r, d / "build" / "dfx" / "router"


def norm(p, d):
    return p.read_text().replace(str(d), "X")


def t_dfx_auto_identity(out):
    da, ra, oa = dfx_build(out, "auto")
    db, rb, ob = dfx_build(out, "builtin", frontend="builtin")
    assert ra.returncode == 0 and rb.returncode == 0, (ra.stdout[-600:], rb.stdout[-600:])
    rec = json.loads((oa / "frontend_dfx.json").read_text())["sets"]
    assert len(rec) == 3 and all(v["frontend"] == "builtin" for v in rec.values()), rec
    assert "read_slang" not in (oa / "static_synth.log").read_text()
    for f in ("static_synth.json", "rm_xor_synth.json", "rm_andn_synth.json", "cfg_xor_linked.json",
              "cfg_andn_linked.json", "xor_n/dfx_a50.fasm", "andn_n/dfx_a50.fasm"):
        assert norm(oa / f, da) == norm(ob / f, db), f"auto and builtin differ in {f}"


def t_dfx_sv_fallback(out):
    d, r, o = dfx_build(out, "sv_rm", rm_sv=True)
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    rec = {Path(k.split()[-1]).name: v["frontend"] for k, v in json.loads((o / "frontend_dfx.json").read_text())["sets"].items()}
    assert rec == {"stub_rm_slot.v": "builtin", "rm_core_xor.v": "builtin", "rm_core_andn.v": "slang"}, rec
    assert "read_slang" in (o / "rm_andn_synth.log").read_text()
    assert "read_slang" not in (o / "rm_xor_synth.log").read_text()
    assert "read_slang" not in (o / "static_synth.log").read_text()
    assert "yosys-slang for rm_shell_native.v, rm_core_andn.v" in r.stdout, r.stdout[-800:]
    assert (o / "andn_n" / "dfx_a50.bit").exists() and (o / "xor_n" / "dfx_a50.bit").exists()


def t_dfx_forced_builtin_fails(out):
    d, r, o = dfx_build(out, "sv_rm_builtin", rm_sv=True, frontend="builtin")
    assert r.returncode != 0 and not (o / "rm_andn_synth.json").exists(), "builtin cannot read the SV RM"


def t_dfx_missing_source_no_fallback(out):
    def prep(d):
        (d / "rm" / "rm_core_andn.v").unlink()
        old = d / "build" / "dfx" / "router"
        old.mkdir(parents=True)
        (old / "rm_xor_synth.json").write_text("{}")
    d, r, o = dfx_build(out, "missing_src", prep=prep)
    txt = r.stdout + r.stderr
    assert r.returncode != 0 and "read_slang" not in txt and "frontend: yosys-slang" not in txt, txt[-600:]
    assert "rm_core_andn.v" in txt, txt[-600:]
    assert not (o / "rm_andn_synth.json").exists() and not (o / "static_synth.json").exists(), "nothing synthesized"


def t_dfx_plugin_stale(out):
    d, r, o = dfx_build(out, "stale", rm_sv=True)
    assert r.returncode == 0, r.stdout[-600:]
    f = o / "frontend_dfx.json"
    rec = json.loads(f.read_text())
    assert rec["slang_plugin_sha256"] == defaults.slang_sha256({}), rec
    marker = o / "marker"
    marker.write_text("x")
    for sha, stale in ((defaults.slang_sha256({}), False), ("0" * 64, True)):
        rec["slang_plugin_sha256"] = sha
        f.write_text(json.dumps(rec))
        rr = subprocess.run([sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(d), "dfx", "build"],
                            capture_output=True, text=True)
        assert ("the yosys-slang plugin changed" in rr.stdout) == stale, (sha, rr.stdout[-600:], rr.stderr[-300:])
        if stale:
            break


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build" / "frontend_test"))
    ap.add_argument("-k", help="run only tests whose name contains this")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tests = [(n, f) for n, f in globals().items() if n.startswith("t_") and (not a.k or a.k in n)]
    bad = 0
    for n, f in tests:
        try:
            f(out)
            print(f"PASS {n}", flush=True)
        except Exception:
            bad += 1
            print(f"FAIL {n}\n{traceback.format_exc()}", flush=True)
    print(f"{len(tests) - bad} of {len(tests)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
