import argparse
import filecmp
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import defaults

CONFIG = {
    "dry_run": True,
    "prefix": Path(os.environ.get("OFX_PREFIX", Path.home() / ".local" / "ofx")),
    "out": ROOT / "build" / "defaults_noop",
    "designs": {
        "blinky": {"top": "blinky", "recorded": "build/patched/baseline/blinky_stock/blinky.json",
                   "changed_by": ["carry_di_bypass"]},
        "rv_soc": {"top": "rv_soc", "recorded": "build/patched/baseline/rv_soc_stock/rv_soc.json",
                   "rtl": ["rv_soc.v", "uart.v", "picorv32.v", "pr/rm_stub.v"],
                   "changed_by": ["hardblock_timing", "carry_di_bypass"]},
        "fir": {"top": "qor_fir", "dir": "designs/qor/qor_fir",
                "recorded": "build/qor/synth/fir/3b84a4562f8f4000/qor_fir.json",
                "changed_by": ["hardblock_timing", "dsp_cascade"],
                "base_args": ["-o", "dsp-cascade-place"]},
    },
    "part": "xc7a35tcsg324-1",
    "max_nextpnr": int(os.environ.get("OFX_MAX_NEXTPNR", 2)),
    "plain_synth": "synth_xilinx -flatten -abc9 -arch xc7 -top {top}",
    "equiv_timeout_s": 1800,
    "npwait": ROOT / "ofx" / "npwait.sh",
    "candidates": {
        "hardblock_timing": {"noop_pnr": ["blinky"]},
        "clkbuf_keep_buffer_inputs": {"noop_synth": ["blinky", "rv_soc"], "fixes": ["bufr", "bufio_iddr", "oserdes"]},
        "static_all_sizes": {"placer_rule": [100, 3000, 3001, 30000]},
    },
    "gap_dir": "designs/gap",
    "crit_replace": {"unchanged": ["blinky", "fir"], "changed": ["rv_soc"]},
    "crit_bel_repair": {"unchanged": ["blinky", "fir", "rv_soc"], "changed": []},
    "crit_reroute": {"unchanged": ["blinky"], "changed": ["fir", "rv_soc"]},
    "o5_exit": {"changed": ["blinky", "fir", "rv_soc"]},
    "dsp_cases": ["preadd_shared", "xneg_inv", "clkpol_inv", "clkpol_neg_inv", "clkpol_rise", "inv_dsp", "init1_slice"],
    "dsp_pipeline": {"unchanged": ["blinky", "rv_soc", "fir"], "changed": []},
}

results = []


def result(ok, text):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {text}", flush=True)


def paths(prefix):
    return {"yosys": prefix / "opt" / "oss-cad-suite" / "bin" / "yosys",
            "nextpnr": prefix / "bin" / "nextpnr-himbaechel",
            "chipdb": prefix / "share" / "nextpnr" / "himbaechel" / "xilinx" / "chipdb-xc7a50t.bin",
            "db": prefix / "share" / "nextpnr" / "external" / "prjxray-db",
            "plugins": prefix / "share" / "ofx" / "yosys-plugins",
            "tuned_chipdb": prefix / "share" / "nextpnr" / "himbaechel" / "xilinx" / "tuned" / "chipdb-xc7a50t.bin"}


def run(cmd, log, dry, env=None):
    print(f"[{'dry' if dry else 'run'}] {' '.join(str(c) for c in cmd)}", flush=True)
    if dry:
        return 0
    log.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(log, "w") as f:
        r = subprocess.run([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT, cwd=ROOT,
                           env=dict(os.environ, **(env or {})))
    print(f"        {time.time() - t0:.0f}s exit {r.returncode}", flush=True)
    return r.returncode


def auto_name(line):
    return re.sub(r"\$auto\$[A-Za-z0-9_]+\.cc:\d+:", "$auto$", line)


def json_body(p):
    return [l for l in Path(p).read_text().splitlines() if '"creator":' not in l]


def synth(name, d, script, out, p, dry, src=None):
    js = out / f"{d['top']}.json"
    if js.exists() and js.stat().st_size:
        return js
    src = src or ROOT / "designs" / name
    rtl = ([str(src / x) for x in d["rtl"]] if d.get("rtl") else
           sorted(str(x) for x in src.glob("*.v")) + sorted(str(x) for x in src.glob("*.sv")))
    ys = f"read_verilog -sv {' '.join(rtl)}; {script.replace('{top}', d['top'])}; write_json {js}"
    out.mkdir(parents=True, exist_ok=True)
    if run([p["yosys"], "-p", ys], out / "yosys.log", dry) and not dry:
        js.unlink(missing_ok=True)
    return js


def pnr(name, d, args, out, p, dry, json_file=None, xdc=None, chipdb=None):
    frames = out / f"{d['top']}.frames"
    if frames.exists() and frames.stat().st_size:
        return frames
    if out.exists() and not dry:
        subprocess.run(["rm", "-rf", str(out)])
    cmd = [sys.executable, ROOT / "flow" / "build_openxc7.py", name, "--top", d["top"],
           "--json", json_file or ROOT / d["recorded"]] + (["--xdc", xdc] if xdc else []) + [
        "--nextpnr", CONFIG["npwait"], "--chipdb", chipdb or p["chipdb"], "--db-root", p["db"], "--out", out, "--run"]
    cmd += [f"--nextpnr-arg={a}" for a in args]
    env = {"OFX_NEXTPNR_BIN": str(p["nextpnr"]), "OFX_MAX_NEXTPNR": str(CONFIG["max_nextpnr"])}
    if run(cmd, out.parent / f"{out.name}.log", dry, env) and not dry:
        frames.unlink(missing_ok=True)
    return frames


def built(f):
    return f.exists() and f.stat().st_size > 0


def kept_cells(js, top):
    """Cells synth_depth must leave alone: everything but LUTs, MUXF7/8 and CARRY4 (flip-flops, memories, DSPs, I/O,
    clock buffers), as a multiset of type + parameters."""
    j = json.loads(Path(js).read_text())
    m = j["modules"][top]
    out = {}
    for c in m["cells"].values():
        if re.match(r"^(LUT[1-6]|INV|MUXF[78]|CARRY4|\$scopeinfo)$", c["type"]):
            continue
        k = c["type"] + " " + json.dumps(c.get("parameters", {}), sort_keys=True)
        out[k] = out.get(k, 0) + 1
    return out


def equiv_selftest(out):
    """flow/equiv_seq_check.py: the sequential equivalence checks themselves fail known non-equivalent pairs (a flipped
    INIT, a LUT bit only reachable when a register is 0, block RAM contents) and prove the equivalent ones"""
    r = subprocess.run([sys.executable, str(ROOT / "flow" / "equiv_seq_check.py"), "--run", "--out", str(out)],
                       capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["no output"])[-1]
    result(r.returncode == 0, f"sequential equivalence checker self-test (flow/equiv_seq_check.py): {last}")


def dsp_check(prefix, p, out):
    """flow/dsp_pipeline_check.py on the cases of the DSP fixes (install/patches/yosys-dsp-init 0002-0003 in the
    default path, install/patches/yosys 0004-0007 under dsp_pipeline; docs/wip/synth-release.md): RTL, default netlist
    and dsp_pipeline netlist simulated from power-up, strict off-vs-on check with the DSP48E1 modelled. Every case
    failed with the plugins of release 0047"""
    cmd = [sys.executable, str(ROOT / "flow" / "dsp_pipeline_check.py"), "--prefix", str(prefix), "--plugins",
           str(p["plugins"]), "--out", str(out), "--cases"] + CONFIG["dsp_cases"]
    import shutil
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "check.log").write_text(r.stdout + r.stderr)
    for line in r.stdout.splitlines():
        m = re.match(r"^(\w+)\s+(PASS|FAIL|SIM-ONLY) ", line)
        if m:
            result(m.group(2) == "PASS", f"dsp_pipeline_check {m.group(1)}: {m.group(2)} "
                                         f"{' '.join(line.split()[2:])[:300]}")
    result(r.returncode == 0, f"flow/dsp_pipeline_check.py on {len(CONFIG['dsp_cases'])} cases: exit {r.returncode} "
                              f"({out / 'check.log'})")


def check_dsp_pipeline_gate(p, out):
    """[build] dsp_pipeline = true: ofx refuses it without the marker of the fixed xilinx_dsp_qor plugin, and with a
    marker that names another sha256 than the plugin's, and accepts it with the install's marker; the option stays off
    by default. xilinx_dsp_init.so (default path): a WARNING note without its marker or with a wrong one, none with the
    install's marker. The prefix's own markers must match its plugins."""
    import shutil
    from types import SimpleNamespace
    marker, imarker = defaults.CONFIG["dsp_pipeline_marker"], defaults.CONFIG["dsp_init_marker"]
    wrong = "0" * 64 + "  wrong sha256 (gate test)\n"
    got = {}
    pipe = "xilinx_dsp_qor -family xc7 -pipeline"
    casc = "-pipeline-cascade"
    needle = defaults.CONFIG["dsp_pipeline_gate_needle"]
    deep = "-pipeline-deep-move"
    mneedle = defaults.CONFIG["dsp_pipeline_move_needle"]
    for tag, mk in (("without", None), ("wrong", wrong), ("with", "link"), ("nogate", "nogate"), ("nomove", "nomove")):
        tc = out / f"tc_{tag}"
        shutil.rmtree(tc, ignore_errors=True)
        plug = tc / defaults.CONFIG["plugins"]
        plug.mkdir(parents=True)
        (tc / defaults.CONFIG["release_file"]).write_text("gate-test\n")
        for f in p["plugins"].iterdir():
            if mk in ("nogate", "nomove") and f.name == "xilinx_dsp_qor.so":
                nd = needle if mk == "nogate" else mneedle
                (plug / f.name).write_bytes(f.read_bytes().replace(nd, b"-" + b"x" * (len(nd) - 1)))
            elif mk in ("nogate", "nomove") and f.name == marker:
                continue
            elif f.name not in (marker, imarker) or mk in ("link", "nogate", "nomove"):
                (plug / f.name).symlink_to(f)
            elif mk:
                (plug / f.name).write_text(mk)
        if mk in ("nogate", "nomove") and not (plug / marker).exists():
            (plug / marker).write_text(f"{defaults.file_sha256(plug / 'xilinx_dsp_qor.so')}  xilinx_dsp_qor.so\n")
        for side, opts in (("pipe", {"dsp_pipeline": True}), ("default", None), ("init", {"dsp_pipeline": False}),
                           ("cascade", {"dsp_pipeline": True, "dsp_pipeline_cascade": True}),
                           ("deep", {"dsp_pipeline": True, "dsp_pipeline_deep_move": True})):
            proj = SimpleNamespace(build_opts=opts, part=CONFIG["part"], device={"fabric": "xc7a50t"})
            try:
                pl = defaults.plan(proj, Path("x.xdc"), toolchain=tc)
                s = pl["synth"] or ""
                if side == "pipe":
                    got[tag, side] = (f"accepted, xilinx_dsp_qor -pipeline in the script{' WITH ' + casc if casc in s else ''}"
                                      if pipe in s else f"accepted WITHOUT the pipeline pass: {s!r}")
                elif side == "cascade":
                    got[tag, side] = (f"accepted, {casc} in the script" if f"{pipe} {casc}" in s else
                                      f"accepted WITHOUT {casc}: {s!r}")
                elif side == "deep":
                    got[tag, side] = (f"accepted, {deep} in the script" if f"{pipe} {deep}" in s else
                                      f"accepted WITHOUT {deep}: {s!r}")
                elif side == "default":
                    note = [n for n in pl["notes"] if n.startswith("dsp_pipeline: default off")]
                    got[tag, side] = ("on, xilinx_dsp_qor -pipeline in the script" + (f" WITH {casc}" if casc in s else "")
                                      if pipe in s else
                                      "off with a note" if note and "xilinx_dsp_init -family xc7" in s
                                      else f"off WITHOUT a note or without xilinx_dsp_init: {s!r}")
                else:
                    w = [n for n in pl["notes"] if n.startswith("WARNING") and "xilinx_dsp_init" in n]
                    got[tag, side] = f"warned ({w[0][:70]}...)" if w else "no warning"
            except defaults.DefaultsError as e:
                got[tag, side] = f"refused ({str(e)[:80]}...)"
        shutil.rmtree(tc, ignore_errors=True)
    own = {m: defaults.plugin_marker(p["plugins"], so, m) for m, so in ((marker, "xilinx_dsp_qor.so"),
                                                                        (imarker, "xilinx_dsp_init.so"))}
    result(got["nomove", "default"] == "off with a note" and got["with", "deep"] == f"accepted, {deep} in the script"
           and got["nomove", "deep"].startswith("refused") and got["without", "deep"].startswith("refused") and
           deep not in got["with", "default"],
           f"dsp_pipeline one-adder move (install/patches/yosys 0009): by default with a plugin without it: "
           f"{got['nomove', 'default']}; with the install's: {got['with', 'default']}; dsp_pipeline_deep_move "
           f"(opt-in): with the install's plugin: {got['with', 'deep']}; without 0009: {got['nomove', 'deep']}; "
           f"without the marker: {got['without', 'deep']}")
    result(defaults.CONFIG["defaults"]["dsp_pipeline"] is True and got["without", "pipe"].startswith("refused") and
           got["wrong", "pipe"].startswith("refused") and got["with", "pipe"] == "accepted, xilinx_dsp_qor -pipeline in "
           "the script" and got["without", "default"] == "off with a note" and
           got["wrong", "default"] == "off with a note" and got["with", "default"] == "on, xilinx_dsp_qor -pipeline in "
           "the script" and got["nogate", "default"] == "off with a note" and own[marker] == "ok",
           f"dsp_pipeline gate: default on; by default without {marker}: {got['without', 'default']}, with a wrong "
           f"sha256: {got['wrong', 'default']}, with the install's: {got['with', 'default']}, with a plugin without "
           f"patch 0008: {got['nogate', 'default']}; dsp_pipeline = true set without {marker}: {got['without', 'pipe']}; "
           f"with a wrong sha256: {got['wrong', 'pipe']}; with the install's: {got['with', 'pipe']}; this prefix's "
           f"marker: {own[marker]}")
    result(got["with", "cascade"] == f"accepted, {casc} in the script" and got["nogate", "cascade"].startswith("refused")
           and got["without", "cascade"].startswith("refused"),
           f"dsp_pipeline_cascade (opt-in): with the install's plugin: {got['with', 'cascade']}; with a plugin without "
           f"patch 0008: {got['nogate', 'cascade']}; without the marker: {got['without', 'cascade']}")
    result(got["without", "init"].startswith("warned") and got["wrong", "init"].startswith("warned") and
           got["with", "init"] == "no warning" and own[imarker] == "ok",
           f"xilinx_dsp_init marker: without {imarker}: {got['without', 'init']}; with a wrong sha256: "
           f"{got['wrong', 'init']}; with the install's: {got['with', 'init']}; this prefix's marker: {own[imarker]}")


def check_dfx_dsp_script(p):
    """DFX builds (flow/build_pr_native.py) map multipliers with xilinx_dsp_init as `ofx build` does with dsp_init:
    its synth_xilinx script with the plugin present equals ofx/defaults.py synth_script with only dsp_init on"""
    sys.path.insert(0, str(ROOT / "flow"))
    import build_pr_native as bpn
    so = p["plugins"] / defaults.CONFIG["default_plugins"]["dsp_init"]
    want = defaults.synth_script(dict(defaults.CONFIG["all_off"], dsp_init=True), None, p["plugins"])[0]
    keep = bpn.CONFIG["dsp_init_plugin"]
    bpn.CONFIG["dsp_init_plugin"] = str(so)
    got = bpn.synth_xilinx("{top}")
    bpn.CONFIG["dsp_init_plugin"] = keep
    result(so.exists() and got == want, f"DFX synthesis script with {so.name} = ofx build's with dsp_init "
                                         f"(plugin present: {so.exists()}; {got if got != want else 'equal'})")


def depth_equiv(j0, j1, out):
    """The synth_depth netlist against plain synth_xilinx's, from power-up, every output and every cycle:
    flow/synth_timing_equiv.py check_regcorr (same flip-flops by name: next-state functions, unbounded), else the
    strict sequential miter check_seq (ABC dprove). (ok, how)"""
    sys.path.insert(0, str(ROOT / "flow"))
    import shutil
    import synth_timing_equiv as eq
    import ctl2d_equiv
    eq.CONFIG.update(dry_run=False, timeout_s=CONFIG["equiv_timeout_s"], pdr_s=0)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    n = ctl2d_equiv.prove(j0, j1, out / "norm")
    if n.get("verdict") == "PROVEN":
        r = n["result"]
        return True, (f"register correspondence, {r['registers'][0]} flip-flops, {r['cut_cells']} cut cells equal "
                      f"({n['ff_normalized']} flip-flops normalized, {n['ramb_x_ports_dropped']} RAMB x ports dropped)")
    r = eq.check_regcorr(out, j0, j1)
    if r.get("proven"):
        return True, f"register correspondence, {r['registers'][0]} flip-flops, {r['cut_cells']} cut cells equal"
    if r.get("failed"):
        return False, f"cut cells differ: {r.get('cut_diff', [])[:3]}"
    s = eq.check_seq(out, eq.prep_side(Path(j0), "gold", out), eq.prep_side(Path(j1), "gate", out))
    if s.get("proven"):
        return True, "strict sequential miter, ABC dprove"
    return False, (f"NOT equivalent: {s.get('cex') or s.get('cut_diff')}" if s.get("failed") else
                   f"not proven (regcorr: {r.get('inconclusive') or r.get('not_applicable') or r.get('error')}; "
                   f"dprove {'timeout' if s.get('timeout') else 'undecided'}; {s.get('log')})")


def check_dsp_pipeline(name, d, j_off, script_on, out, p, src):
    """dsp_pipeline on vs off with the rest of the default synthesis (synth_depth off): identical yosys JSON on the
    "unchanged" designs; on the "changed" ones a different netlist proven equivalent from power-up, every output every
    cycle (flow/synth_timing_equiv.py check_pcorr, DSP48E1 modelled)"""
    spec = CONFIG["dsp_pipeline"]
    j_on = synth(name, d, script_on, out / "synth_dsp_pipeline", p, False, src=src)
    if not (built(j_off) and built(j_on)):
        result(False, f"{name}: dsp_pipeline: yosys failed ({j_off}, {j_on})")
        return
    same = json_body(j_off) == json_body(j_on)
    if name in spec["unchanged"]:
        result(same, f"{name}: dsp_pipeline on: yosys JSON identical to the default synthesis without it (creator line "
                     f"aside)")
        return
    if name not in spec["changed"]:
        return
    sys.path.insert(0, str(ROOT / "flow"))
    import synth_timing_equiv as eq
    eq.CONFIG.update(dry_run=False, timeout_s=CONFIG["equiv_timeout_s"], pdr_s=300)
    r = eq.check_pcorr(out / "dsp_pipeline_equiv", j_off, j_on)
    ffs = lambda js: sum(1 for c in json.loads(Path(js).read_text())["modules"][d["top"]]["cells"].values()
                         if c["type"] in ("FDRE", "FDSE", "FDCE", "FDPE"))
    result(not same and r.get("proven"),
           f"{name}: dsp_pipeline on: netlist changed on purpose (flip-flops {ffs(j_off)} -> {ffs(j_on)}), equivalent "
           f"to the default synthesis without it from power-up, every output every cycle: "
           f"{'PROVEN' if r.get('proven') else 'NOT proven'} (partial register correspondence, {r.get('paired')} "
           f"flip-flops paired, DSP48E1 modelled, one clock {r.get('one_clock')}; {r.get('log')})")


def check_synth_gate(prefix, p, out, dry):
    """synth_depth = "auto" with the two-part timing gate (ofx/cli.py run_gate, defaults.gate_applies / synth_gate):
    - plan: an explicit synth_depth (true / false / "timing") has no timing gate; a netlist without block RAM, or with
      DSP48E1 while dsp_pipeline = false, never gets it (synth_redo's stock mapping stays, as before the gate);
    - bram: the gate keeps the depth netlist (today's, byte for byte: cli.py renames the files, nothing is rewritten);
    - hft_tick: no block RAM, so the gate never runs and the stock netlist stays;
    - [build] ctl2d absent: no ctl2d step in the plan (the netlist is the one without the key)."""
    from types import SimpleNamespace
    xdc = Path("x.xdc")

    def plan(opts, x=xdc):
        proj = SimpleNamespace(build_opts=opts, part=CONFIG["part"], device={"fabric": "xc7a50t"})
        return defaults.plan(proj, x, toolchain=prefix)
    ram, ram_dsp, plain = ["RAMB36E1", "FDRE"], ["RAMB18E1", "DSP48E1", "FDRE"], ["FDRE", "LUT6"]
    base = plan(None)
    got = {"default_ram": defaults.gate_applies(base, ram), "default_ram_dsp": defaults.gate_applies(base, ram_dsp),
           "default_plain": defaults.gate_applies(base, plain),
           "dsp_pipeline_false_ram_dsp": defaults.gate_applies(plan({"dsp_pipeline": False}), ram_dsp)}
    for v in (True, False, "timing"):
        got[f"explicit_{v}"] = any(defaults.gate_applies(plan({"synth_depth": v}), t) for t in (ram, ram_dsp, plain))
    want = {"default_ram": True, "default_ram_dsp": True, "default_plain": False, "dsp_pipeline_false_ram_dsp": False,
            "explicit_True": False, "explicit_False": False, "explicit_timing": False}
    result(got == want, f"synth_depth auto gate: applies only where the depth mapping is kept, never with an explicit "
                        f"synth_depth or with dsp_pipeline = false on DSP48E1 ({got})")
    result("ctl2d" not in base and "ctl2d" in plan({"ctl2d": True}),
           "ctl2d: absent key -> no ctl2d step in the plan (netlist = the one without the key); ctl2d = true adds it")
    designs = {"bram": {"top": "qor_bram", "dir": "designs/qor/qor_bram"},
               "hft_tick": {"top": "hft_tick", "dir": "designs/hft/hft_tick"}}
    for name, d in designs.items():
        src = ROOT / d["dir"]
        dp = plan(None, next(src.glob("*.xdc")))
        j_depth = synth(name, d, dp["synth"], out / name / "depth", p, dry, src=src)
        if dry:
            continue
        types = defaults.netlist_info(j_depth, d["top"])["types"]
        if not defaults.gate_applies(dp, types):
            redo, _ = defaults.synth_redo(dp, types)
            result(name == "hft_tick" and redo is not None,
                   f"{name}: no timing gate (types {types}); synth_redo's mapping stays as before the gate")
            continue
        j_tim = synth(name, d, dp["synth_timing"], out / name / "timing", p, dry, src=src)
        keep, why = defaults.synth_gate(j_tim, j_depth, d["top"])
        result(name == "bram" and not keep, f"{name}: {why} -> netlist byte-identical to the depth (pre-gate) one")


def check_all_off(p):
    off = dict(defaults.CONFIG["all_off"])
    s, loads = defaults.synth_script(off, "x.xdc", p["plugins"])
    npa = defaults.nextpnr_args(off)
    pl, _ = defaults.placer_args({"placer": off["placer"]})
    cd, _ = defaults.chipdb_choice({"chipdb": None, "xadc_chipdb": "ofx/chipdb.bin"}, ["FDRE", "LUT6"])
    cx, _ = defaults.chipdb_choice({"chipdb": None, "xadc_chipdb": "ofx/chipdb.bin"}, ["XADC"])
    result(s is None and not loads and npa == [] and pl == [] and cd is None,
           f"all options off is the plain flow: synth script {s!r}, nextpnr args {npa + (pl or [])}, chipdb {cd or 'default'}")
    result(cx == "ofx/chipdb.bin", f"a netlist with an XADC gets the XADC chipdb ({cx})")


def crp_moves(out):
    for log in [out / "nextpnr.log", out.parent / f"{out.name}.log"] + sorted(out.glob("*.log")):
        if log.exists():
            m = re.findall(r"critical-cell re-placement done: (\d+) moves kept", log.read_text(errors="replace"))
            if m:
                return int(m[-1])
    return None


def cbr_counts(out):
    """(critical cells, positions breaking a rule, positions repaired) from the crit-bel-repair log lines, or None."""
    for log in [out / "nextpnr.log", out.parent / f"{out.name}.log"] + sorted(out.glob("*.log")):
        if log.exists():
            t = log.read_text(errors="replace")
            m = re.findall(r"crit-bel-repair: worst slack \S+ ns, critical below \S+ ns: (\d+) of \d+ LUTs, (\d+) of", t)
            r = re.findall(r"crit-bel-repair: (\d+) positions break a rule .*?: (\d+) moved to the primary bel, (\d+) "
                           r"swapped halves, (\d+) moved away", t)
            if m and r:
                return (int(m[-1][0]) + int(m[-1][1]), int(r[-1][0]), sum(int(x) for x in r[-1][1:]))
    return None


def check_crit_replace(p, out, dry, names=None):
    on = dict(defaults.CONFIG["defaults"], crit_bel_repair=False, crit_reroute=False, o5_exit="off")
    off = dict(on, crit_replace=False)
    t_on, t_off = defaults.tuning_args(on), defaults.tuning_args(off)
    key = defaults.CONFIG["crit_replace_key"]
    diff = [(a, b) for a, b in zip(t_off, t_on) if a != b]
    result(t_off == defaults.CONFIG["placer_tuning_args"] and len(t_on) == len(t_off) and len(diff) == 1 and
           diff[0][0].startswith("sa-refine=") and diff[0][1] == diff[0][0] + ":" + key,
           f"crit_replace = false gives placer_tuning_args unchanged; on appends :{key} to the sa-refine argument only")
    result(defaults.CONFIG["all_off"]["crit_replace"] is False, "crit_replace is off with every option off")
    spec = CONFIG["crit_replace"]
    for name in spec["unchanged"] + spec["changed"]:
        if names and name not in names:
            continue
        d = CONFIG["designs"][name]
        src = ROOT / d.get("dir", f"designs/{name}")
        pxdc = next(src.glob("*.xdc")) if d.get("dir") else None
        stack = d.get("base_args", []) + ["--placer", "static", "--timing-allow-fail"] + defaults.nextpnr_args(on)
        f0 = pnr(name, d, stack + t_off, out / name / "stack_off", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        f1 = pnr(name, d, stack + t_on, out / name / "stack_crp", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        if dry:
            continue
        n0, n = crp_moves(out / name / "stack_off"), crp_moves(out / name / "stack_crp")
        same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
        if name in spec["unchanged"]:
            result(same and n0 is None, f"crit_replace {name}: release placer stack .frames identical with and "
                                        f"without :{key} ({n} moves kept)")
        else:
            result(built(f0) and built(f1) and n0 is None and n is not None,
                   f"crit_replace {name}: release placer stack builds with and without :{key}; the pass kept {n} "
                   f"moves, .frames {'identical' if same else 'differ'} (changed on purpose)")


def check_crit_bel_repair(p, out, dry, names=None):
    on = dict(defaults.CONFIG["defaults"], crit_reroute=False, o5_exit="off")
    off = dict(on, crit_bel_repair=False)
    t_on, t_off = defaults.tuning_args(on), defaults.tuning_args(off)
    extra = defaults.CONFIG["crit_bel_repair_args"]
    crp_only = defaults.tuning_args(dict(on, crit_replace=False))
    result(t_on == t_off + extra and t_off == defaults.tuning_args(dict(off, crit_replace=True)) and
           crp_only == defaults.CONFIG["placer_tuning_args"],
           f"crit_bel_repair = false gives the crit_replace stack unchanged; on appends {' '.join(extra)}; with "
           f"crit_replace = false neither pass runs")
    result(defaults.CONFIG["all_off"]["crit_bel_repair"] is False, "crit_bel_repair is off with every option off")
    spec = CONFIG["crit_bel_repair"]
    for name in spec["unchanged"] + spec["changed"]:
        if names and name not in names:
            continue
        d = CONFIG["designs"][name]
        src = ROOT / d.get("dir", f"designs/{name}")
        pxdc = next(src.glob("*.xdc")) if d.get("dir") else None
        stack = d.get("base_args", []) + ["--placer", "static", "--timing-allow-fail"] + defaults.nextpnr_args(on)
        f0 = pnr(name, d, stack + t_off, out / name / "stack_crp", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        f1 = pnr(name, d, stack + t_on, out / name / "stack_cbr", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        if dry:
            continue
        c0, c = cbr_counts(out / name / "stack_crp"), cbr_counts(out / name / "stack_cbr")
        same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
        what = (f"{c[0]} critical cells, {c[1]} positions break a rule, {c[2]} repaired" if c else "no repair log line")
        if name in spec["unchanged"]:
            result(same and c0 is None and c is not None and c[1] == 0,
                   f"crit_bel_repair {name}: release placer stack with crp, .frames identical with and without "
                   f"{' '.join(extra)} ({what})")
        else:
            result(built(f0) and built(f1) and c0 is None and c is not None,
                   f"crit_bel_repair {name}: release placer stack with crp builds with and without {' '.join(extra)}; "
                   f"{what}, .frames {'identical' if same else 'differ'} (changed on purpose)")


def crr_counts(out):
    """(connections searched, re-routes kept, pass reverted) from the critical re-route log lines, or None."""
    for log in [out / "nextpnr.log", out.parent / f"{out.name}.log"] + sorted(out.glob("*.log")):
        if log.exists():
            t = log.read_text(errors="replace")
            r = re.findall(r"round \d+: \d+ connections taken, (\d+) searched, (\d+) faster", t)
            if r and "critical re-route took" in t:
                return (sum(int(a) for a, _ in r), sum(int(b) for _, b in r), "critical re-route: " in t and
                        ", reverting" in t)
    return None


def check_crit_reroute(p, out, dry, names=None):
    on = dict(defaults.CONFIG["defaults"], o5_exit="off")
    off = dict(on, crit_reroute=False)
    t_on, t_off = defaults.tuning_args(on), defaults.tuning_args(off)
    extra = defaults.CONFIG["crit_reroute_args"]
    no_crp = defaults.tuning_args(dict(on, crit_replace=False))
    result(t_on == t_off + extra and no_crp == defaults.CONFIG["placer_tuning_args"] + extra,
           f"crit_reroute = false gives the crit_replace + crit_bel_repair stack unchanged; on appends "
           f"{' '.join(extra)} (also with crit_replace = false)")
    result(defaults.CONFIG["all_off"]["crit_reroute"] is False, "crit_reroute is off with every option off")
    spec = CONFIG["crit_reroute"]
    for name in spec["unchanged"] + spec["changed"]:
        if names and name not in names:
            continue
        d = CONFIG["designs"][name]
        src = ROOT / d.get("dir", f"designs/{name}")
        pxdc = next(src.glob("*.xdc")) if d.get("dir") else None
        stack = d.get("base_args", []) + ["--placer", "static", "--timing-allow-fail"] + defaults.nextpnr_args(on)
        f0 = pnr(name, d, stack + t_off, out / name / "stack_cbr", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        f1 = pnr(name, d, stack + t_on, out / name / "stack_crr", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        if dry:
            continue
        c0, c = crr_counts(out / name / "stack_cbr"), crr_counts(out / name / "stack_crr")
        same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
        what = (f"{c[0]} connections searched, {c[1]} re-routes kept{', pass reverted' if c[2] else ''}" if c else
                "no re-route log line")
        if name in spec["unchanged"]:
            result(same and c0 is None and c is not None and (c[1] == 0 or c[2]),
                   f"crit_reroute {name}: release placer stack with crp + repair, .frames identical with and without "
                   f"{' '.join(extra)} ({what})")
        else:
            result(built(f0) and built(f1) and c0 is None and c is not None and c[1] > 0 and not c[2] and not same,
                   f"crit_reroute {name}: release placer stack with crp + repair builds with and without "
                   f"{' '.join(extra)}; {what}, .frames {'identical' if same else 'differ'} (changed on purpose)")


def o5x_counts(out):
    """(LUTs marked, LUT candidates, flip-flops marked, FF candidates) from the o5-exit mark line, or None."""
    for log in [out / "nextpnr.log", out.parent / f"{out.name}.log"] + sorted(out.glob("*.log")):
        if log.exists():
            m = re.findall(r"o5-exit: (\d+) of (\d+) LUTs and (\d+) of (\d+) flip-flops that drive a LUT input",
                           log.read_text(errors="replace"))
            if m:
                return tuple(int(x) for x in m[-1])
    return None


def check_o5_exit(p, out, dry, names=None):
    on = dict(defaults.CONFIG["defaults"])
    off = dict(on, o5_exit="off")
    t_on, t_off = defaults.tuning_args(on), defaults.tuning_args(off)
    extra = ["-o", defaults.CONFIG["o5_exit_arg"].format(mode=on["o5_exit"])]
    result(on["o5_exit"] == "strict" and t_on == t_off + extra and
           defaults.tuning_args(dict(off, crit_reroute=False)) == defaults.tuning_args(dict(on, crit_reroute=False))[:-2],
           f"o5_exit = \"off\" gives the crp + repair + re-route stack unchanged; the default appends {' '.join(extra)}")
    result(defaults.CONFIG["all_off"]["o5_exit"] == "off", "o5_exit is off with every option off")
    modes = [m for m in defaults.CONFIG["choices"]["o5_exit"] if m != "off"]
    result(all(defaults.tuning_args(dict(on, o5_exit=m))[-2:] == ["-o", f"o5-exit={m}"] for m in modes),
           f"o5_exit = {modes}: -o o5-exit=<mode> appended")
    spec = CONFIG["o5_exit"]
    for name in spec["changed"]:
        if names and name not in names:
            continue
        d = CONFIG["designs"][name]
        src = ROOT / d.get("dir", f"designs/{name}")
        pxdc = next(src.glob("*.xdc")) if d.get("dir") else None
        stack = d.get("base_args", []) + ["--placer", "static", "--timing-allow-fail"] + defaults.nextpnr_args(on)
        f0 = pnr(name, d, stack + t_off, out / name / "stack_crr", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        f1 = pnr(name, d, stack + t_on, out / name / "stack_o5x", p, dry, xdc=pxdc, chipdb=p["tuned_chipdb"])
        if dry:
            continue
        c0, c = o5x_counts(out / name / "stack_crr"), o5x_counts(out / name / "stack_o5x")
        same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
        what = (f"{c[0]} of {c[1]} LUTs and {c[2]} of {c[3]} flip-flops under the rule" if c else "no o5-exit log line")
        result(built(f0) and built(f1) and c0 is None and c is not None,
               f"o5_exit {name}: release placer stack with crp + repair + re-route builds with and without "
               f"{' '.join(extra)}; {what}, .frames {'identical' if same else 'differ'}")


def check_o5_exit_plan(p, out):
    """o5_exit through plan() / dfx_release() on fake toolchains built from this prefix: the default is strict only
    with patches 0069, 0071, 0072, 0075 in BUILD-INFO and -o o5-exit-guard in the binary (else off with a note);
    an explicit mode on a nextpnr without -o o5-exit is refused; o5_exit = "off" passes nothing; with placer_tuning
    off the plan records "off"; ofx dfx builds never get the option."""
    import shutil
    from types import SimpleNamespace
    info0 = p["nextpnr"].parent.parent / defaults.CONFIG["build_info"]
    base_info = json.loads(info0.read_text()) if info0.exists() else {}
    have = [h for h in base_info.get("nextpnr-patches", "").split() if not h.startswith("0075-")]
    p75 = defaults.CONFIG["o5_exit_patches"][-1] + "-o-o5-exit-guard.patch"
    real = p["nextpnr"].read_bytes()
    guard, opt = defaults.CONFIG["o5_exit_guard_needle"], defaults.CONFIG["o5_exit_needle"]
    bins = {"guard": real if guard in real else real + b"\0" + guard + b"\0",
            "noguard": real.replace(guard, b"x" * len(guard)),
            "noopt": real.replace(opt, b"x" * len(opt))}
    infos = {"guard": have + [p75], "noguard": have, "noopt": have}
    got = {}
    for tag in bins:
        tc = out / f"tc_{tag}"
        shutil.rmtree(tc, ignore_errors=True)
        (tc / defaults.CONFIG["plugins"]).parent.mkdir(parents=True)
        (tc / defaults.CONFIG["plugins"]).symlink_to(p["plugins"])
        (tc / defaults.CONFIG["release_file"]).write_text("o5-exit plan test\n")
        nb = tc / defaults.CONFIG["nextpnr_bin"]
        nb.parent.mkdir(parents=True)
        nb.write_bytes(bins[tag])
        nb.chmod(0o755)
        tuned = tc / defaults.CONFIG["tuned_chipdb"].format(fabric="xc7a50t")
        tuned.parent.mkdir(parents=True, exist_ok=True)
        tuned.symlink_to(p["tuned_chipdb"])
        (tc / defaults.CONFIG["build_info"]).write_text(json.dumps(dict(base_info, **{"nextpnr-patches":
                                                                                         " ".join(infos[tag])})))
        for side, opts in (("default", None), ("off", {"o5_exit": "off"}), ("strict", {"o5_exit": "strict"}),
                           ("notune", {"placer_tuning": False}), ("notune_strict", {"placer_tuning": False,
                                                                                    "o5_exit": "strict"})):
            proj = SimpleNamespace(build_opts=opts, part=CONFIG["part"], device={"fabric": "xc7a50t"})
            try:
                pl = defaults.plan(proj, Path("x.xdc"), toolchain=tc)
                args = pl["tuning_args"] + pl["nextpnr_args"]
                o5 = [a for a in args if a.startswith("o5-exit")]
                note = [n for n in pl["notes"] if n.startswith("o5_exit")]
                got[tag, side] = (pl["options"]["o5_exit"], o5, bool(note))
            except defaults.DefaultsError as e:
                got[tag, side] = ("refused", str(e)[:60], True)
        try:
            v, _, why = defaults.dfx_release(SimpleNamespace(build_opts={"o5_exit": "strict"}, part=CONFIG["part"],
                                                             device={"fabric": "xc7a50t"}), toolchain=tc)
            got[tag, "dfx"] = ("dfx", [a for a in (v or {}).get("args", []) if a.startswith("o5-exit")], v is not None)
        except defaults.DefaultsError as e:
            got[tag, "dfx"] = ("refused", str(e)[:60], False)
        shutil.rmtree(tc, ignore_errors=True)
    result(got["guard", "default"] == ("strict", ["o5-exit=strict"], False),
           f"o5_exit plan: default with 0075 and the guard: {got['guard', 'default']}")
    result(got["noguard", "default"] == ("off", [], True) and got["noopt", "default"] == ("off", [], True),
           f"o5_exit plan: default without 0075 / the guard: {got['noguard', 'default']}; without the option: "
           f"{got['noopt', 'default']} (off with a note)")
    result(got["noguard", "strict"] == ("strict", ["o5-exit=strict"], False) and got["noopt", "strict"][0] == "refused",
           f"o5_exit plan: explicit strict on a nextpnr with the option but no guard: {got['noguard', 'strict']}; "
           f"without the option: {got['noopt', 'strict']}")
    result(got["guard", "off"] == ("off", [], False),
           f"o5_exit plan: o5_exit = \"off\" passes nothing: {got['guard', 'off']}")
    result(got["guard", "notune"] == ("off", [], False) and got["guard", "notune_strict"] == ("off", [], True),
           f"o5_exit plan: placer_tuning = false records off: default {got['guard', 'notune']}, explicit strict "
           f"{got['guard', 'notune_strict']} (with a note)")
    result(got["guard", "dfx"][0] == "dfx" and got["guard", "dfx"][1] == [] and got["guard", "dfx"][2],
           f"o5_exit plan: ofx dfx (release stack, explicit strict) passes no -o o5-exit: {got['guard', 'dfx']}")


def check_candidates(names, p, out, dry):
    base = dict(defaults.CONFIG["defaults"])
    for opt in names:
        spec = CONFIG["candidates"][opt]
        on = dict(base, **{opt: True}) if opt in base else dict(base)
        print(f"== candidate {opt}: on top of the defaults", flush=True)
        for name in spec.get("noop_synth", []):
            d = CONFIG["designs"][name]
            xdc = next((ROOT / d.get("dir", f"designs/{name}")).glob("*.xdc"))
            s0, _ = defaults.synth_script(base, xdc, p["plugins"])
            s1, _ = defaults.synth_script(on, xdc, p["plugins"])
            j0 = synth(name, d, s0 or CONFIG["plain_synth"], out / name / "synth_defaults", p, dry)
            j1 = synth(name, d, s1, out / name / f"synth_{opt}", p, dry)
            if dry:
                continue
            if not (built(j0) and built(j1)):
                result(False, f"{opt} {name}: yosys failed ({j0}, {j1})")
                continue
            b0, b1 = json_body(j0), json_body(j1)
            if b0 == b1:
                result(True, f"{opt} {name}: yosys JSON identical to the defaults' (creator line aside)")
                continue
            names_only = [auto_name(l) for l in b0] == [auto_name(l) for l in b1]
            args = defaults.nextpnr_args(base)
            f0 = pnr(name, d, args, out / name / "pnr_synth_defaults", p, dry, json_file=j0, xdc=xdc)
            f1 = pnr(name, d, args, out / name / f"pnr_synth_{opt}", p, dry, json_file=j1, xdc=xdc)
            same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
            result(same, f"{opt} {name}: yosys JSON differs "
                         f"{'only in $auto$ cell/net names' if names_only else 'in structure'}; .frames after P&R "
                         f"(release nextpnr, {' '.join(args)}) {'identical' if same else 'differ'}")
        for name in spec.get("noop_pnr", []):
            d = CONFIG["designs"][name]
            a0, a1 = defaults.nextpnr_args(base), defaults.nextpnr_args(on)
            f0 = pnr(name, d, a0, out / name / "pnr_on", p, dry)
            f1 = pnr(name, d, a1, out / name / f"pnr_{opt}", p, dry)
            if not dry:
                result(built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False),
                       f"{opt} {name}: .frames with {' '.join(a1)} identical to the defaults' ({' '.join(a0)})")
        for cells in spec.get("placer_rule", []):
            old = ["--placer", "static"] if cells <= 3000 else []
            new, why = defaults.placer_args({"placer": "auto"}, cells)
            if cells <= 3000:
                result(new == old, f"{opt} {cells} cells: nextpnr placer arguments {new} = the 3000-cell rule's {old}")
            else:
                print(f"INFO {opt} {cells} cells: {new} instead of the 3000-cell rule's {old or 'HeAP'} ({why}); "
                      f"evidence: Vivado-timer runs", flush=True)
        for name in spec.get("fixes", []):
            src = ROOT / CONFIG["gap_dir"] / name
            d = {"top": name}
            xdc = next(src.glob("*.xdc"))
            got = {}
            for tag, o in (("defaults", base), (opt, on)):
                script, _ = defaults.synth_script(o, xdc, p["plugins"])
                j = synth(name, d, script or CONFIG["plain_synth"], out / "gap" / name / f"synth_{tag}", p, dry, src=src)
                f = pnr(name, d, defaults.nextpnr_args(o), out / "gap" / name / f"pnr_{tag}", p, dry, json_file=j, xdc=xdc)                     if dry or built(j) else None
                got[tag] = "bitstream" if f is not None and built(f) and any((f.parent).glob("*.bit")) else                     ("no yosys netlist" if not built(j) else "nextpnr/bitstream failed")
            if not dry:
                result(got[opt] == "bitstream", f"{opt} fixes {name}: {got[opt]} with it, {got['defaults']} with the "
                                                f"defaults only")


def main():
    ap = argparse.ArgumentParser(description="ofx release defaults: default-on options are no-ops on designs they must "
                                             "not change; all options off is the plain flow")
    ap.add_argument("--prefix", default=str(CONFIG["prefix"]))
    ap.add_argument("--out", default=str(CONFIG["out"]))
    ap.add_argument("--designs", nargs="+", default=list(CONFIG["designs"]))
    ap.add_argument("--candidates", nargs="*", default=None, choices=list(CONFIG["candidates"]),
                    help="instead of the defaults checks, check these opt-in options for the defaults (no name: all)")
    ap.add_argument("--plugins", default=None, help="yosys plugin directory instead of the prefix's")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    dry = CONFIG["dry_run"] and not a.run
    p = paths(Path(a.prefix).resolve())
    if a.plugins:
        p["plugins"] = Path(a.plugins).resolve()
    out = Path(a.out).resolve()
    on = dict(defaults.CONFIG["defaults"])
    print(f"== defaults: {json.dumps(on, sort_keys=True)}")
    if a.candidates is not None:
        check_candidates(a.candidates or list(CONFIG["candidates"]), p, out / "candidates", dry)
        if not dry:
            print(f"== {sum(results)}/{len(results)} checks pass")
            sys.exit(0 if all(results) else 1)
        return
    check_all_off(p)
    if on.get("synth_depth") == "auto":
        check_synth_gate(Path(a.prefix).resolve(), p, out / "synth_gate", dry)
    if not dry and on.get("synth_depth"):
        equiv_selftest(out / "equiv_seq_check")
    if not dry:
        check_dsp_pipeline_gate(p, out / "dsp_gate")
        check_dfx_dsp_script(p)
        dsp_check(Path(a.prefix).resolve(), p, out / "dsp_pipeline_check")
    check_crit_replace(p, out / "crit_replace", dry, a.designs)
    check_crit_bel_repair(p, out / "crit_replace", dry, a.designs)
    check_crit_reroute(p, out / "crit_replace", dry, a.designs)
    check_o5_exit(p, out / "crit_replace", dry, a.designs)
    check_o5_exit_plan(p, out / "o5_exit_plan")
    for name in a.designs:
        d = CONFIG["designs"][name]
        on_args = defaults.nextpnr_args(dict(on, **{k: False for k in d.get("changed_by", [])}))
        src = ROOT / d.get("dir", f"designs/{name}")
        xdc = next(src.glob("*.xdc"))
        on_np = dict(on, dsp_pipeline=False)
        script, _ = defaults.synth_script(dict(on_np, synth_depth=False), xdc, p["plugins"])
        j0 = synth(name, d, CONFIG["plain_synth"], out / name / "synth_plain", p, dry, src=src)
        if script:
            j1 = synth(name, d, script, out / name / "synth_defaults", p, dry, src=src)
            if not dry:
                same = built(j0) and built(j1) and json_body(j0) == json_body(j1)
                result(same, f"{name}: yosys JSON with the default synthesis, synth_depth off ({script}) identical "
                             f"to plain synth_xilinx (creator line aside)")
        if on.get("synth_depth"):
            sd, _ = defaults.synth_script(on_np, xdc, p["plugins"])
            j2 = synth(name, d, sd, out / name / "synth_depth", p, dry, src=src)
            if not dry and on.get("synth_depth") == "auto" and built(j2):
                auto = defaults.auto_scripts(on_np, xdc, p["plugins"])

                def run_m(s, mapping):
                    return synth(name, d, s or CONFIG["plain_synth"], out / name / f"synth_auto_{mapping}", p, dry,
                                 src=src)
                j2, _, mapping, whys = defaults.auto_mapping(auto, defaults.netlist_info(j2, d["top"])["types"],
                                                             d["top"], j2, run_m)
                print(f"   {name}: synth_depth auto keeps the {mapping} mapping ({'; '.join(w for w in whys if w)})")
            if not dry:
                same = built(j0) and built(j2) and kept_cells(j0, d["top"]) == kept_cells(j2, d["top"])
                result(same, f"{name}: synth_depth = {on['synth_depth']!r} keeps every cell but LUT / MUXF7/8 / CARRY4 "
                             f"of plain synth_xilinx (type + parameters)")
                if built(j0) and built(j2):
                    ok, how = depth_equiv(j0, j2, out / name / "synth_depth_equiv")
                    result(ok, f"{name}: synth_depth = {on['synth_depth']!r} netlist equivalent to plain synth_xilinx's "
                               f"from power-up, every output every cycle ({how})")
        if on.get("dsp_pipeline") and script and not dry:
            check_dsp_pipeline(name, d, j1, defaults.synth_script(dict(on, synth_depth=False), xdc, p["plugins"])[0],
                               out / name, p, src)
        if on_args:
            base_args = d.get("base_args", [])
            pxdc = xdc if d.get("dir") else None
            f0 = pnr(name, d, base_args, out / name / "pnr_off", p, dry, xdc=pxdc)
            f1 = pnr(name, d, base_args + on_args, out / name / "pnr_on", p, dry, xdc=pxdc)
            if not dry:
                same = built(f0) and built(f1) and filecmp.cmp(f0, f1, shallow=False)
                result(same, f"{name}: release nextpnr with {' '.join(on_args)} gives .frames identical to without "
                             f"(recorded netlist {d['recorded']}{', both with ' + ' '.join(base_args) if base_args else ''})")
    if dry:
        return
    print(f"== {sum(results)}/{len(results)} checks pass")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
