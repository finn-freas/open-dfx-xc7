import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
import build_openxc7 as B
import rfold
from ofx import cli, defaults

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
seed = a[a.index("--seed") + 1]
net = "f" if "fold_member" in a[a.index("--json") + 1] else "p"
spec = json.loads(os.environ["FAKE_SPEC"]).get(seed + net)
open(os.environ["FAKE_LOG"], "a").write(seed + net + "\n")
mhz, rc = spec
open(a[a.index("--write") + 1], "w").write(f"routed {seed}{net}\n")
fasm = [x.split("=", 1)[1] for x in a if x.startswith("fasm=")][0]
open(fasm, "w").write(f"fasm {seed}{net}\n")
open(a[a.index("--report") + 1], "w").write("{}\n")
st = "PASS" if mhz >= 100 else "FAIL"
print(f"{'Info' if st == 'PASS' else 'ERROR'}: Max frequency for clock 'clk': {mhz:.2f} MHz ({st} at 100.00 MHz)")
print("Info: Program finished normally.")
sys.exit(rc)
'''
R = []
WITHOUT = None


def check(name, cond, info=""):
    print(f"{'ok  ' if cond else 'FAIL'} {name}" + (f"  {info}" if not cond else ""), flush=True)
    R.append(bool(cond))
    return cond


def bos(spec, n=3, auto=True, fmax=False, member="ok", keep_best=None, par=False, fold=None, mem=None):
    work = Path(tempfile.mkdtemp(prefix="fmt_"))
    out = work / "impl"
    out.mkdir()
    fake = work / "np"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    (out / "t.json").write_text('{"plain": 1}')
    os.environ["FAKE_SPEC"] = json.dumps(spec)
    os.environ["FAKE_LOG"] = str(work / "ran.txt")
    made = []
    fd = out / "fold_member"

    def fake_fold():
        made.append(1)
        fd.mkdir(exist_ok=True)
        rec = {"folded": 4 if member == "ok" else 0, "netlist": "folded" if member == "ok" else "unfolded",
               "n": 1, "check": {"verdict": "proven" if member == "ok" else "skipped", "cpu_s": 1.0,
                                 "timeout_s": 130.0}}
        rfold.write(fd, rec)
        fake_fold.state["rec"] = rec
        if member != "ok":
            return None, "nothing folds"
        (fd / "t.json").write_text('{"folded": 1}')
        return fd / "t.json", None
    fake_fold.state = {}
    fn = fold(out) if fold else fake_fold
    if member == "off" or (WITHOUT == "member" and not fold):
        fn = None
    a = argparse.Namespace(keep_best_seeds=keep_best, seed=1, seeds=n, seeds_auto=auto, part="xc7a50tcsg324-1",
                           freq=100, seeds_parallel=par, fmax_mode=fmax, bitstream_on_miss=True)
    if keep_best:
        a.seeds, a.seeds_auto = len(keep_best), False
    exited = None
    old = B.mem_available_kb
    if mem is not None:
        B.mem_available_kb = lambda: mem
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            B.best_of_seeds(a, str(fake), out / "t.json", work / "t.xdc", "t", out, [], None, False, None, fn)
    except SystemExit as e:
        exited = str(e)
    except Exception as e:
        exited = f"exception {type(e).__name__}: {e}"
    finally:
        B.mem_available_kb = old
    ran = (work / "ran.txt").read_text().split() if (work / "ran.txt").exists() else []
    sj = json.loads((out / "seeds.json").read_text()) if (out / "seeds.json").exists() else {}
    res = {"ran": ran, "kept": sj.get("kept"), "kept_netlist": sj.get("kept_netlist", "plain"),
           "fasm": (out / "t.fasm").read_text().split()[-1] if (out / "t.fasm").exists() else None,
           "json": json.loads((out / "t.json").read_text()), "made": len(made), "sj": sj, "exit": exited,
           "unf": json.loads((fd / "t.unfolded.json").read_text()) if (fd / "t.unfolded.json").exists() else None,
           "installed": (rfold.read(fd) or {}).get("installed"), "log": buf.getvalue(),
           "seeddirs": sorted(p.name for p in (out / "seeds").iterdir()) if (out / "seeds").exists() else []}
    shutil.rmtree(work)
    return res


def strip(sj):
    return {k: v for k, v in sj.items() if k != "fold_member"}


def a_cases():
    S = {"1p": (110, 0), "1f": (120, 0), "2p": (130, 0), "3p": (90, 1)}
    r, m = bos(S), bos(S, member="off")
    check("A1 auto, seed 1 meets: 1 run, the member is never made, seeds.json equal to the switch off",
          r["ran"] == ["1p"] and r["made"] == 0 and r["sj"] == m["sj"] and r["ran"] == m["ran"] and
          "fold_member" not in r["sj"] and r["json"] == {"plain": 1}, (r, m))
    S = {"1p": (95, 1), "1f": (104, 0), "2p": (101, 0), "3p": (130, 0)}
    r = bos(S)
    check("A2 [member] auto miss: members 1p / 1f / 2p (3p not run), the folded member kept and installed",
          sorted(r["ran"]) == ["1f", "1p", "2p"] and r["kept"] == 1 and r["kept_netlist"] == "folded" and
          r["fasm"] == "1f" and r["json"] == {"folded": 1} and r["unf"] == {"plain": 1} and
          r["installed"] == "folded" and r["exit"] is None and "s1f" in r["seeddirs"], r)
    check("A2 [member] seeds.json: one folded run, fold_member record (applied, kept)",
          sum(1 for x in r["sj"].get("runs", []) if x.get("netlist") == "folded") == 1 and
          r["sj"].get("fold_member", {}).get("applied") is True and r["sj"]["fold_member"].get("kept") is True,
          r["sj"])
    S = {"1p": (95, 1), "1f": (99, 1), "2p": (103, 0), "3p": (130, 0)}
    r = bos(S)
    check("A3 auto miss, seed 2 kept: the build's netlist stays, nothing installed",
          r["kept"] == 2 and r["kept_netlist"] == "plain" and r["json"] == {"plain": 1} and r["installed"] is None
          and (r["sj"].get("fold_member") or {}).get("kept") is False, r)
    S = {"1p": (95, 1), "2p": (99, 1), "3p": (101, 0)}
    r, m = bos(S, member="none"), bos(S, member="off")
    check("A4 member unusable (nothing folds): seeds 1 / 2 / 3 as without the switch, runs and seeds.json (but the "
          "fold_member note) equal",
          sorted(r["ran"]) == ["1p", "2p", "3p"] and r["kept"] == 3 and strip(r["sj"]) == m["sj"] and
          r["seeddirs"] == m["seeddirs"] and (r["sj"].get("fold_member") or {}).get("why_not") == "nothing folds",
          (r, m))
    S = {"1p": (120, 0), "1f": (120, 0), "2p": (110, 0)}
    r = bos(S, fmax=True)
    check("A5 [member] fmax mode: 1p / 1f / 2p all run, a tie keeps the build's netlist",
          sorted(r["ran"]) == ["1f", "1p", "2p"] and r["kept"] == 1 and r["kept_netlist"] == "plain" and
          r["json"] == {"plain": 1} and r["made"] == 1, r)
    r = bos({"1p": (120, 1), "1f": (125, 1), "2p": (110, 1)}, fmax=True)
    check("A6 [member] fmax mode, the folded member fastest: kept and installed", r["kept_netlist"] == "folded" and
          r["fasm"] == "1f" and r["json"] == {"folded": 1}, r)
    r = bos({"1p": (101, 0), "1f": (99, 1), "2p": (105, 0)}, auto=False)
    check("A7 [member] seeds = 3 (all run): members 1p / 1f / 2p, best (2p) kept",
          sorted(r["ran"]) == ["1f", "1p", "2p"] and r["kept"] == 2, r)
    r = bos({"1p": (95, 1), "2p": (99, 1), "3p": (101, 0)}, keep_best=[1, 2, 3])
    check("A8 keep_best seeds: no folded member", sorted(r["ran"]) == ["1p", "2p", "3p"] and r["made"] == 0, r)
    for n in (2, 3, 4):
        spec = {f"{s}{u}": (90 + s, 1) for s in range(1, 6) for u in "pf"}
        r = bos(spec, n=n)
        want = ["1p", "1f"] + [f"{s}p" for s in range(2, n)]
        check(f"A9 [member] seeds = auto ({n}), all miss: {n} runs = {want}", sorted(r["ran"]) == sorted(want),
              r["ran"])
        r, m = bos(spec, n=n, member="none"), bos(spec, n=n, member="off")
        check(f"A10 seeds = auto ({n}), all miss, member unusable: the runs of the switch off",
              sorted(r["ran"]) == sorted(m["ran"]) and strip(r["sj"]) == m["sj"], (r["ran"], m["ran"]))
    r = bos({"1p": (95, 1), "1f": (97, 1), "2p": (96, 1)})
    check("A11 [member] every member misses: the folded member (best) installed, no failure with bitstream_on_miss",
          r["kept_netlist"] == "folded" and r["fasm"] == "1f" and r["json"] == {"folded": 1} and r["exit"] is None, r)
    S = {"1p": (110, 0), "1f": (120, 0), "2p": (130, 0)}
    base = 3 * B.seed_mem_kb(Path("/nonexistent")) + B.CONFIG["seed_mem_reserve_kb"]
    r = bos(S, par=True, mem=base + 512 * 1024)
    m = bos(S, par=True, mem=base + 512 * 1024, member="off")
    check("A12 seeds_parallel: MemAvailable enough for the seeds but not for the member's synthesis too -> seed 1 "
          "alone first (meets: 1 run); without the member the same memory starts all seeds",
          r["ran"] == ["1p"] and "runs alone first" in r["log"] and sorted(m["ran"]) == ["1p", "2p", "3p"], (r, m))
    r = bos(S, par=True, mem=base + 4 * 1024 * 1024)
    check("A13 [member] seeds_parallel with memory for the member too: all members at once",
          sorted(r["ran"]) == ["1f", "1p", "2p"] and r["kept"] == 1 and r["kept_netlist"] == "plain", r)


def e_cases():
    def boom(out):
        a = argparse.Namespace(rtl_root=None)
        fn = B.fold_member(a, lambda fe, sargs, quiet=False: (None, []), "builtin", [], "t",
                           "synth_xilinx -top {top} -run begin:map_ffs; log ofx_rfold: end; select -assert-any "
                           "@ofx_rf_do", out, [])
        return fn
    old = B.yosys_script

    def full(*_a, **_k):
        raise OSError(28, "No space left on device")
    B.yosys_script = full
    try:
        r = bos({"1p": (95, 1), "2p": (99, 1), "3p": (101, 0)}, fold=boom)
    finally:
        B.yosys_script = old
    fm = r["sj"].get("fold_member") or {}
    check("E1 [catch] an OSError while the member is made: the build goes on, the member is the plain seed 3, the "
          "reason in seeds.json",
          r["exit"] is None and sorted(r["ran"]) == ["1p", "2p", "3p"] and r["kept"] == 3 and
          "No space left" in (fm.get("why_not") or "") and fm.get("check") == "error" and
          "reset_fold member" in r["log"], r)


SRC = r"""
module f(input clk, input [7:0] a, output [7:0] o);
  reg [7:0] r;
  initial begin r[1] = 1'b1; r[4] = 1'b0; r[6] = 1'b1; end
  always @(posedge clk) begin
    if (a[0] & a[1]) r[1:0] <= 2'b11; else r[1:0] <= {r[0] ^ a[5], a[2] ^ r[7]};
    if (a[3] & ~a[4]) r[3:2] <= 2'b01; else r[3:2] <= {r[2] ^ a[6], r[1] ^ a[0]};
    if (a[5] & a[6]) r[5:4] <= 2'b10; else if (a[7]) r[5:4] <= {r[4] ^ a[1], r[3] ^ a[2]};
    if (~a[2] & a[7]) r[7:6] <= 2'b11; else r[7:6] <= {r[6] ^ a[3], r[5] ^ a[4]};
  end
  assign o = r;
endmodule
"""


def s_cases(plugins):
    w = Path(tempfile.mkdtemp(prefix="fmt_stale_"))
    try:
        (w / "f.v").write_text(SRC)
        (w / "e.xdc").write_text("create_clock -period 10.000 -name clk [get_ports clk]\n")
        fake = w / "np"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        script = defaults.synth_script(defaults.options({}), w / "e.xdc", plugins)[0]
        out = w / "impl"
        old = defaults.CONFIG["reset_fold_member2"]

        def build(n, tag):
            defaults.CONFIG["reset_fold_member2"] = n
            try:
                ms = defaults.fold_member_script({}, script, w / "e.xdc")
            finally:
                defaults.CONFIG["reset_fold_member2"] = old
            env = {**os.environ, "FAKE_SPEC": json.dumps({"1p": [90, 1], "1f": [95, 1], "2p": [80, 1],
                                                          "3p": [85, 1]}),
                   "FAKE_LOG": str(w / f"ran_{tag}.txt"), "OFX_SEED_JOBS": "1"}
            r = subprocess.run([sys.executable, str(ROOT / "flow" / "build_openxc7.py"), "x", "--top", "f", "--xdc",
                                str(w / "e.xdc"), "--part", "xc7a35tcsg324-1", "--seed", "1", "--out", str(out),
                                "--nextpnr", str(fake), "--seeds", "3", "--seeds-auto", "--synth", script,
                                "--fold-member-synth", ms, "--run", "--rtl", str(w / "f.v")],
                               capture_output=True, text=True, env=env, cwd=w)
            rec = rfold.read(out / "fold_member") or {}
            sj = json.loads((out / "seeds.json").read_text()) if (out / "seeds.json").exists() else {}
            ran = (w / f"ran_{tag}.txt").read_text().split() if (w / f"ran_{tag}.txt").exists() else []
            return r.stdout + r.stderr, rec, sj, ran
        log1, rec1, sj1, ran1 = build(4, "n4a")
        check(f"S1 member at N = 4: folds, proven, made and kept ({rec1.get('folded')} folds)",
              (rec1.get("folded") or 0) > 0 and rec1.get("n") == 4 and "1f" in ran1 and
              sj1.get("kept_netlist") == "folded" and bool(rec1.get("member_key")), (ran1, rec1, log1[-1500:]))
        log2, rec2, sj2, ran2 = build(4, "n4b")
        check("S2 the same member again (N = 4): reused, no new synthesis",
              "[skip] yosys (folded member)" in log2 and "1f" in ran2 and (sj2.get("fold_member") or {}).get("n") == 4,
              (ran2, log2[-1500:]))
        log3, rec3, sj3, ran3 = build(1, "n1a")
        check("S3 [key] the member script changes (N = 1, which folds nothing here): made again, not the stale N = 4 "
              "netlist; seed 3 runs instead",
              "1f" not in ran3 and sorted(ran3) == ["1p", "2p", "3p"] and rec3.get("n") == 1 and
              (sj3.get("fold_member") or {}).get("n") == 1 and "N = 4" not in log3, (ran3, rec3, log3[-1500:]))
        log4, rec4, sj4, ran4 = build(1, "n1b")
        check("S4 the same N = 1 member again: its verdict (nothing folds) reused without a new synthesis",
              "the same member was made before" in log4 and sorted(ran4) == ["1p", "2p", "3p"] and
              "yosys (folded member)" not in log4.replace("[skip] yosys (folded member)", ""), (ran4, log4[-1500:]))
    finally:
        shutil.rmtree(w, ignore_errors=True)


def d_cases():
    xd = Path(tempfile.mkdtemp(prefix="fmt_x_"))
    x = xd / "x.xdc"
    x.write_text("create_clock -period 10 [get_ports clk]\n")
    o0 = defaults.options({})
    s = defaults.fold_member_script(o0, "plugin -i a.so; synth_xilinx -flatten -abc9 -arch xc7 -top {top} -run "
                                        "begin:", x)
    check("D1 default options: the member script is the build's script with the fold step",
          s is not None and rfold.in_script(s) and s.startswith("plugin -i a.so; ") and
          rfold.fold_n(s) == defaults.CONFIG["reset_fold_member2"], s)
    check("D2 script None: the plain synth_xilinx call with the fold step",
          rfold.in_script(defaults.fold_member_script(o0, None, x) or ""))
    check("D3 reset_fold = 0 in [build]: no member",
          defaults.fold_member_script(defaults.options({"reset_fold": 0}), None, x) is None)
    check("D4 reset_fold = 4 in [build]: no member (the build's own fold)",
          defaults.fold_member_script(defaults.options({"reset_fold": 4}), None, x) is None)
    check("D5 ctl2d: no member", defaults.fold_member_script(defaults.options({"ctl2d": True}), None, x) is None)
    why = []
    check("D6 a script without a synth_xilinx range that holds map_ffs: no member, and why",
          defaults.fold_member_script(o0, "synth_xilinx -top {top} -run begin:coarse; abc", x, why) is None and
          bool(why), why)

    class Proj:
        pass
    p = Proj()
    p.keep_best, p.seeds = None, 3
    dp = {"release": "0055", "options": o0}
    old = defaults.CONFIG["reset_fold_member2"]
    defaults.CONFIG["reset_fold_member2"] = 0
    try:
        check("D7 switch 0: no member, cli passes nothing", defaults.fold_member_script(o0, None, x) is None and
              cli.fold_member_args(p, dp, None, x) == [])
    finally:
        defaults.CONFIG["reset_fold_member2"] = old
    fa = cli.fold_member_args(p, dp, None, x)
    check("D8 switch 1, seeds 3: --fold-member-synth", fa[:1] == ["--fold-member-synth"] and rfold.in_script(fa[1]),
          fa)
    p.seeds = 1
    check("D9 seeds = 1: nothing", cli.fold_member_args(p, dp, None, x) == [])
    p.seeds, p.keep_best = 3, {"seeds": [1, 2]}
    check("D10 keep_best: nothing", cli.fold_member_args(p, dp, None, x) == [])
    p.keep_best = None
    check("D11 no release defaults: nothing", cli.fold_member_args(p, {"release": None, "options": o0}, None, x) == [])
    check("D12 no XDC (select_dual without --xdc): nothing", cli.fold_member_args(p, dp, None, None) == [])
    check("D13 the shipped switch value adds nothing to the build key",
          defaults.CONFIG["reset_fold_member2"] == defaults.CONFIG["reset_fold_member2_keyfree"])
    shutil.rmtree(xd)


def c_cases():
    o = Path(tempfile.mkdtemp(prefix="fmt_c_"))
    (o / "t.json").write_text('{"folded": 1}')
    (o / "synth_auto.txt").write_text(f"{'0' * 64} depth 3.0\n")
    (o / "fold_member").mkdir()
    rfold.write(o / "fold_member", {"folded": 4, "netlist": "folded", "installed": "folded"})
    cli.fold_sync(o, "t")
    w = (o / "synth_auto.txt").read_text().split()
    check("C1 fold_sync: synth_auto.txt names the installed folded member's netlist",
          w == [defaults.file_sha256(o / "t.json"), "depth", "3.0"], w)
    (o / "seeds.json").write_text(json.dumps({"kept": 1, "fold_member": {"folded": 4, "applied": True}}))
    (o / "ofx_defaults.json").write_text(json.dumps({"release": "x"}))
    cli.fold_member_record(o)
    check("C2 fold_member_record: ofx_defaults.json reset_fold_member",
          json.loads((o / "ofx_defaults.json").read_text()).get("reset_fold_member") == {"folded": 4,
                                                                                         "applied": True})
    (o / "seeds.json").write_text(json.dumps({"kept": 1}))
    (o / "ofx_defaults.json").write_text(json.dumps({"release": "x"}))
    cli.fold_member_record(o)
    check("C3 no member ran: ofx_defaults.json unchanged",
          json.loads((o / "ofx_defaults.json").read_text()) == {"release": "x"})
    rfold.write(o, {"folded": 3, "netlist": "unfolded", "check": {"verdict": "timeout", "why": "past 266 s CPU"}})
    fr = cli.fold_result(o, (3, "unfolded"))
    check("C4 fold_result: a fold not applied says why", fr.get("check") == "timeout" and
          "266" in (fr.get("fold_not_applied") or ""), fr)
    d = o / "arm"
    (d / "seeds" / "s1f").mkdir(parents=True)
    (d / "seeds" / "s1").mkdir(parents=True)
    (d / "seeds.json").write_text(json.dumps({"kept": None, "runs": [
        {"seed": 1, "ok": False, "score": 0.7, "rc": 1}, {"seed": 1, "ok": False, "score": 0.9, "rc": 1,
                                                          "netlist": "folded"},
        {"seed": 2, "ok": False, "score": 0.8, "rc": 1}]}))
    lg, rc, seed, inst = cli.arm_result(d, 1)
    check("C5 select_dual's fallback (no run installed) reads the folded member's run directory",
          lg == d / "seeds" / "s1f" / "nextpnr.log" and seed == 1 and inst is False, lg)
    shutil.rmtree(o)


def main():
    global WITHOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--plugins", default=str(ROOT / "toolchain" / "openxc7" / defaults.CONFIG["plugins"]))
    ap.add_argument("--without", choices=["member", "key", "catch"])
    a = ap.parse_args()
    WITHOUT = a.without
    if a.without == "key":
        os.environ["RFT_NO_FMKEY"] = "1"
        B.CONFIG["fold_member_key"] = False
    if a.without == "catch":
        B.CONFIG["fold_member_catch"] = False
    a_cases()
    e_cases()
    s_cases(Path(a.plugins))
    d_cases()
    c_cases()
    nbad = R.count(False)
    print("FAILED" if nbad else "PASSED", f"{len(R) - nbad} of {len(R)} ok")
    return 1 if nbad else 0


if __name__ == "__main__":
    sys.exit(main())
