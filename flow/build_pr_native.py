import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device

CONFIG = {
    "root": Path(__file__).resolve().parent.parent,
    "dry_run": True,
    "src": "rv_soc",
    "top": "rv_soc",
    "rm_dir": "rv_soc/pr",
    "static_rtl": ["rv_soc.v", "uart.v", "picorv32.v", "pr/rm_stub.v"],
    "rm_shell": "rm_shell.v",
    "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v", "rot": "rm_core_rot.v",
            "popc": "rm_core_popc.v", "minmax": "rm_core_minmax.v"},
    "default_rms": ["xor", "andn"],
    "rm_inst": "u_rm",
    "rm_ports": ["clk", "valid", r"funct\[\d+\]", r"rs1\[\d+\]", r"rs2\[\d+\]", r"rd\[\d+\]", "ready"],
    "region": "SLICE_X12Y100:SLICE_X15Y149",
    "out": "build/patched/rv_pr_native",
    "design": "rv_pr",
    "designs": {
        "rv_pr": {},
        "rv_b": {"region": "SLICE_X12Y0:SLICE_X15Y49", "shell_spec": "ports.json", "out": "build/patched/rv_b_native",
                 "default_rms": ["xor", "andn", "add"]},
        "rv_c": {"region": "SLICE_X12Y75:SLICE_X15Y124", "shell_spec": "ports.json", "out": "build/patched/rv_c_native",
                 "default_rms": ["xor", "andn", "add"], "shared_frame_pblock": True},
        "rv_m": {"region": "SLICE_X8Y100:SLICE_X11Y149,RAMB36_X0Y20:RAMB36_X0Y29,DSP48_X0Y40:DSP48_X0Y59",
                 "shell_spec": "ports_clk.json", "out": "build/patched/rv_m_native",
                 "rms": {"tbl": "rm_core_tbl.v", "tbl2": "rm_core_tbl2.v", "xorc": "rm_core_xorc.v"},
                 "default_rms": ["tbl", "tbl2", "xorc"], "shared_frame_pblock": True, "variant": "replay"},
        "rv2": {"src": "rv_soc2", "static_rtl": ["rv_soc.v", "uart.v", "picorv32.v", "pr/rm_stub.v"],
                "shell_spec": "ports.json", "out": "build/patched/rv2_native", "variant": "rtkeep",
                "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v", "grey": "rm_core_grey.v"},
                "partitions": [
                    {"name": "rp1", "inst": "u_rm", "module": "rm_slot", "region": "SLICE_X12Y100:SLICE_X15Y149",
                     "rms": ["xor", "andn"]},
                    {"name": "rp2", "inst": "u_rm2", "module": "rm_slot2", "region": "SLICE_X12Y0:SLICE_X15Y49",
                     "rms": ["add", "grey"]},
                ],
                "configs": [["xor", "add"], ["andn", "add"], ["xor", "grey"], ["andn", "grey"]]},
        "rv_pp": {"shell_spec": "ports.json", "out": "build/patched/rv_pp_native", "variant": "partpin",
                  "partpins": True, "pp_register": ["ready"],
                  "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v",
                          "rot": "rm_core_rot.v"},
                  "default_rms": ["xor", "andn", "add", "rot"]},
        "rv_ppa": {"shell_spec": "ports.json", "out": "build/patched/rv_ppa_native", "variant": "partpin2",
                   "partpins": "auto", "pp_register": ["ready"],
                   "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v",
                           "rot": "rm_core_rot.v"},
                   "default_rms": ["xor", "andn", "add", "rot"]},
        "rv_ppt": {"shell_spec": "ports.json", "out": "build/patched/rv_ppt_native", "variant": "partpin3",
                   "partpins": "auto", "pp_register": ["ready"],
                   "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v",
                           "rot": "rm_core_rot.v"},
                   "default_rms": ["xor", "andn", "add", "rot"],
                   "place_union": ["xor", "andn", "add", "rot"], "grey_clock_leaf": True, "fix_endpoints": True,
                   "pin_module_ends": True, "pin_w_module": 0.5, "pin_exclude_wrap_exits": True},
        "rv_ppx": {"shell_spec": "ports.json", "out": "build/patched/rv_ppx_native", "variant": "partpin3",
                   "partpins": "auto", "pp_register": ["ready"],
                   "rms": {"xor": "rm_core_xor.v", "andn": "rm_core_andn.v", "add": "rm_core_add.v",
                           "rot": "rm_core_rot.v"},
                   "default_rms": ["xor", "andn", "add", "rot"],
                   "place_union": ["xor", "andn", "add", "rot"], "grey_clock_leaf": True, "fix_endpoints": True,
                   "pin_module_ends": True, "pin_w_module": 0.5, "pin_exclude_wrap_exits": True,
                   "partpin_xdc": "designs/dfx_rv/partpin_example.xdc"},
    },
    "shared_pblock": "pblock_shared_dyn",
    "candidate_seed_step": 1000,
    "pblock": "pblock_rm",
    "variants": {
        "router": {"nextpnr": "build/nextpnr-build/router/nextpnr-himbaechel", "contain_routing": True,
                   "args": ["--router2-region-keep-out"]},
        "router_nokeepout": {"nextpnr": "build/nextpnr-build/router/nextpnr-himbaechel", "contain_routing": True,
                             "args": []},
        "pblock": {"nextpnr": "build/nextpnr-build/pblock/nextpnr-himbaechel", "contain_routing": False, "args": []},
        "replay": {"nextpnr": "build/nextpnr-build/replay/nextpnr-himbaechel", "contain_routing": True,
                   "args": ["--router2-region-keep-out"]},
        "rtkeep": {"nextpnr": "build/nextpnr-build/rtkeep/nextpnr-himbaechel", "contain_routing": True,
                   "args": ["--router2-region-keep-out"]},
        "partpin": {"nextpnr": "build/nextpnr-build/partpin/nextpnr-himbaechel", "contain_routing": True,
                    "args": ["--router2-region-keep-out"]},
        "partpin2": {"nextpnr": "build/nextpnr-build/partpin2/nextpnr-himbaechel", "contain_routing": True,
                     "args": ["--router2-region-keep-out"]},
        "partpin3": {"nextpnr": "build/nextpnr-build/partpin3/nextpnr-himbaechel", "contain_routing": True,
                     "args": ["--router2-region-keep-out"]},
        "pp3hb_t": {"nextpnr": "build/nextpnr-build/pp3hb/nextpnr-himbaechel", "contain_routing": True,
                    "args": ["--router2-region-keep-out", "-o", "hardblock-timing"]},
        "pp3hb28_t": {"nextpnr": "build/nextpnr-build/pp3hb28/nextpnr-himbaechel", "contain_routing": True,
                      "args": ["--router2-region-keep-out", "-o", "hardblock-timing"]},
        "rthb_t": {"nextpnr": "build/nextpnr-build/rthb/nextpnr-himbaechel", "contain_routing": True,
                   "args": ["--router2-region-keep-out", "-o", "hardblock-timing"]},
        "pp3pl": {"nextpnr": "build/nextpnr-build/pp3pl/nextpnr-himbaechel", "contain_routing": True,
                  "args": ["--router2-region-keep-out"]},
        "pp3pl_tu": {"nextpnr": "build/nextpnr-build/pp3pl/nextpnr-himbaechel", "contain_routing": True,
                     "args": ["--router2-region-keep-out", "--placer", "static", "-o", "hardblock-timing",
                              "--placer-static-anchor-init", "20", "--placer-static-ip-wait", "0.5",
                              "--placer-static-target-util", "1.0", "--placer-static-crit-quantile", "0.02"]},
        "pp3pl_tucdb": {"nextpnr": "build/nextpnr-build/pp3pl/nextpnr-himbaechel", "contain_routing": True,
                        "args": ["--router2-region-keep-out", "--placer", "static", "-o", "hardblock-timing",
                                 "--placer-static-anchor-init", "20", "--placer-static-ip-wait", "0.5",
                                 "--placer-static-target-util", "1.0", "--placer-static-crit-quantile", "0.02",
                                 "-o", "carry-di-bypass"]},
        "rkcrit90": {"nextpnr": "build/nextpnr-build/rkcrit/nextpnr-himbaechel", "contain_routing": True,
                     "args": ["--router2-region-keep-out", "--router2-region-keep-out-crit=0.9"]},
        "rel01": {"nextpnr": "build/nextpnr-build/rel01/nextpnr-himbaechel", "contain_routing": True,
                  "args": ["--router2-region-keep-out"], "db_root": "build/prjxray-db-prim-xadc"},
        "rel01tr": {"nextpnr": "build/nextpnr-build/rel01tr/nextpnr-himbaechel", "contain_routing": True,
                    "args": ["--router2-region-keep-out"], "db_root": "build/prjxray-db-prim-xadc"},
    },
    "variant": "router",
    "timing_allow_fail": [],
    "chipdb": f"toolchain/openxc7/share/nextpnr/himbaechel/xilinx/chipdb-{device.get('fabric')}.bin",
    "dsp_init_plugin": "toolchain/openxc7/share/ofx/yosys-plugins/xilinx_dsp_init.so",
    "map_dsp": ("memory_dff; alumacc -macc-only; maccmap -unmap; opt_clean; techmap -map +/mul2dsp.v -map "
                "+/xilinx/xc7_dsp_map.v -D DSP_A_MAXWIDTH=25 -D DSP_B_MAXWIDTH=18 -D DSP_A_MAXWIDTH_PARTIAL=18 "
                "-D DSP_A_MINWIDTH=2 -D DSP_B_MINWIDTH=2 -D DSP_Y_MINWIDTH=9 -D DSP_SIGNEDONLY=1 -D DSP_NAME=$__MUL25X18; "
                "select a:mul2dsp; setattr -unset mul2dsp; opt_expr -fine; wreduce; select -clear; "
                "xilinx_dsp_init -family xc7; chtype -set $mul t:$__soft_mul"),
}

ROOT = CONFIG["root"]
FLOW = ROOT / "flow"
sys.path.insert(0, str(FLOW))
import build_openxc7
import region


def run(name, out, cmd, dry, ok=(0,)):
    if out.exists():
        print(f"[skip] {name}: {out.name} exists")
        return
    print(f"[{'dry' if dry else 'run'}] {name}")
    if dry:
        return
    if callable(cmd):
        cmd = cmd()
    out.parent.mkdir(parents=True, exist_ok=True)
    log = out.with_suffix(".log") if out.suffix else Path(str(out) + ".log")
    with open(log, "w") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode not in ok or not out.exists():
        sys.exit(f"{name} failed, see {log}")
    if r.returncode:
        print(f"        exit {r.returncode}, see {log}")


def run_pnr(name, d, top, cmd, dry):
    """run() for the build_openxc7 build cmd in d, skipped on its bitstream. A bitstream made before build_openxc7
    kept nextpnr's exit code (no nextpnr.rc) after a nextpnr run that failed timing (an ERROR timing line in its log:
    a re-run then skipped that nextpnr on its fasm) is removed first, so build_openxc7 runs nextpnr again. Only that
    evidence counts here: an error count alone can come from an error nextpnr caught before it went on to exit 0."""
    bit = d / f"{top}.bit"
    if not dry and bit.exists() and not (d / build_openxc7.CONFIG["rc_file"]).exists() and failed_timing(d):
        print(f"[redo] {name}: {bit.name} was made from a nextpnr run that failed timing")
        bit.unlink()
    run(name, bit, cmd, dry)


def failed_timing(d):
    """Whether nextpnr.log in d has a timing miss reported as an error (a run without --timing-allow-fail: exit 1)."""
    try:
        text = (d / "nextpnr.log").read_text(errors="replace")
    except OSError:
        return False
    return any(l.startswith("ERROR") and TIMING_FAIL.match(l) for l in post_fix_lines(text))


TIMING_FAIL = re.compile(r"(?:Warning|ERROR): +((?:Max frequency for|Max delay for) .*\(FAIL at .*|Hold/min time violation.*)")
HOLD_VERDICT = re.compile(r"Info: Hold-fix verdict: (\d+) hold violation\(s\) (?:remain\.|counted;)")
HOLD_LEFT = re.compile(r"(Warning|ERROR): Hold/min time violation: \d+ remain after hold-fix")


def post_fix_lines(text):
    """The lines of a nextpnr log that carry its timing verdict: all of them, except that after a hold-fix verdict
    line the hold / min time violation lines are replaced by that verdict (one line when violations remain: a Warning
    when nextpnr logged it as one, --timing-allow-fail, otherwise an ERROR)."""
    lines = text.splitlines()
    verdicts = [HOLD_VERDICT.match(l) for l in lines]
    last = [m for m in verdicts if m]
    if not last:
        return lines
    n = int(last[-1].group(1))
    left = [m.group(1) for m in map(HOLD_LEFT.match, lines) if m]
    out = [l for l in lines if not (TIMING_FAIL.match(l) and "Hold/min time violation" in l)]
    if n:
        out.append(f"{left[-1] if left else 'ERROR'}: Hold/min time violation: {n} remain after hold-fix")
    return out


def timing_misses(d):
    """Why nextpnr would have failed the build in d without --timing-allow-fail ([] = it meets timing): the timing
    lines that option turns from errors into warnings (common/kernel/timing_log.cc: a clock or clock pair below its
    target, a max delay over its requirement, a hold / min time violation), anywhere in its nextpnr.log as nextpnr's
    own verdict counts every timing report of the run."""
    log = d / "nextpnr.log"
    if not log.exists():
        return [f"no {log.name}"]
    out = []
    for line in post_fix_lines(log.read_text(errors="replace")):
        m = TIMING_FAIL.match(line)
        if m and m.group(1).strip() not in out:
            out.append(m.group(1).strip())
    return out


def fmax_of(d):
    r = d / "report.json"
    return min(v["achieved"] for v in json.loads(r.read_text())["fmax"].values()) if r.exists() else -1.0


def pick(label, cands, allow_fail=False):
    """(the candidate build with the highest Fmax among those that meet timing, Fmax of each, timing misses of each);
    exits when none meets timing, unless allow_fail (then the fastest)."""
    scores = {c.name: fmax_of(c) for c in cands}
    misses = {c.name: timing_misses(c) for c in cands}
    if all(misses.values()) and not allow_fail:
        sys.exit(f"{label}: no candidate meets timing ("
                 + "; ".join(f"{n}: {'; '.join(m)}" for n, m in misses.items())
                 + f"), builds under {cands[0].parent}")
    return max(cands, key=lambda c: (not misses[c.name], scores[c.name], -cands.index(c))), scores, misses


def select_build(label, cands, dst, top, dry, allow_fail=False):
    """Copy the candidate build with the highest Fmax (nextpnr timer) among those that meet timing to dst; record
    the choice. Candidates are built with --timing-allow-fail, so one that misses timing does not end the flow
    before the next is built; the timing verdict is taken here, on the candidates: none meets timing -> stop
    (with allow_fail: the fastest one is taken). flow/dfx_select_test.py tests it."""
    if (dst / f"{top}.bit").exists():
        return dst
    print(f"[{'dry' if dry else 'run'}] select {label}: best of {[c.name for c in cands]} -> {dst.name}")
    if dry:
        return dst
    best, scores, misses = pick(label, cands, allow_fail)
    shutil.copytree(best, dst)
    sel = {"from": best.name, "fmax": scores}
    if any(misses.values()):
        sel["timing_misses"] = {n: m for n, m in misses.items() if m}
        print(f"[run] select {label}: {', '.join(n for n, m in misses.items() if m)} missed timing; "
              f"took {best.name}")
    (dst / "selected.json").write_text(json.dumps(sel, indent=1) + "\n")
    return dst


def write(name, out, text, dry):
    if out.exists():
        print(f"[skip] {name}: {out.name} exists")
        return
    print(f"[{'dry' if dry else 'run'}] {name}")
    if not dry:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)


def yosys(script):
    if callable(script):
        return lambda: [build_openxc7.tool("yosys"), "-p", script()]
    return [build_openxc7.tool("yosys"), "-p", script]


FRONTEND = {"mode": "auto", "cache": {}, "dir": None, "slang_args": [], "incdir": [], "define": []}


def read_srcs(files, top=None, plain=(), slang_top=True):
    """The yosys commands that read one set of design sources (the static design, or the shell and an RM file). With
    --frontend auto: the `read_verilog -sv` the flow always used when the built-in parser reads and elaborates the set;
    only when it fails in the front end (build_openxc7.failed_in_frontend) is the set read by yosys-slang with the
    options `ofx build` uses. One choice per file set, recorded in frontend_dfx.json next to the outputs. plain: files
    of the set that are always read by the built-in parser (the generated shell and the stub of the RM: they instantiate
    Xilinx primitives with parameters, which yosys-slang has no cell library for) and before the others, so that the
    design read by yosys-slang instantiates their modules."""
    files = files.split() if isinstance(files, str) else files
    files = [str(f) for f in files]
    key = (tuple(files), top)
    mode = FRONTEND["mode"]
    inc = "".join(f" -I{d}" for d in FRONTEND["incdir"]) + "".join(f" -D{d}" for d in FRONTEND["define"])
    if key not in FRONTEND["cache"]:
        sargs = list(build_openxc7.CONFIG["auto_slang_args"]) + list(FRONTEND["slang_args"])
        fe, why = "builtin", f"--frontend {mode}"
        if mode == "auto":
            for f in files:
                if not Path(f).exists():
                    sys.exit(f"ERROR: Can't open input file `{f}' for reading: No such file or directory")
            probe = f"read_verilog -sv{inc} {' '.join(files)}; hierarchy {'-top ' + top if top else '-auto-top'}"
            r = subprocess.run([build_openxc7.tool("yosys"), "-p", probe], capture_output=True, text=True)
            text = r.stdout + r.stderr
            if r.returncode == 0:
                why = "auto: the built-in parser reads the sources"
            elif r.returncode < 0 or r.returncode >= 126:
                sys.exit(f"the built-in parser probe of {', '.join(Path(f).name for f in files)} was killed or crashed "
                         f"(exit {r.returncode}, out of memory?); not falling back to yosys-slang")
            elif build_openxc7.failed_in_frontend(text):
                fe, why = "slang", f"auto: the built-in parser fails: {build_openxc7.first_error(text)}"
            else:
                sys.exit(f"yosys failed after reading the sources (not a front-end failure): {build_openxc7.first_error(text)}")
        elif mode == "slang":
            fe = "slang"
        FRONTEND["cache"][key] = (fe, sargs, why)
        print(f"frontend: {build_openxc7.CONFIG['names'][fe]} for {', '.join(Path(f).name for f in files)} ({why})",
              flush=True)
        if FRONTEND["dir"] is not None:
            rec = FRONTEND["dir"] / "frontend_dfx.json"
            try:
                d = json.loads(rec.read_text())
            except (OSError, ValueError):
                d = {}
            if not isinstance(d, dict) or "sets" not in d:
                d = {"sets": {}}
            d["slang_plugin_sha256"] = build_openxc7.slang_sha256()
            d["sets"][" ".join(files)] = {"frontend": fe, "why": why}
            rec.parent.mkdir(parents=True, exist_ok=True)
            rec.write_text(json.dumps(d, indent=1) + "\n")
    fe, sargs, _ = FRONTEND["cache"][key]
    if fe == "slang":
        so = build_openxc7.CONFIG["slang_plugin"]
        so = so if "/" not in so else build_openxc7.slang_plugin()
        pl = [f for f in files if f in [str(x) for x in plain]]
        rest = [f for f in files if f not in pl]
        sinc = [x for d in FRONTEND["incdir"] for x in ("-I", d)] + [x for d in FRONTEND["define"] for x in ("-D", d)]
        a = ["-DSYNTHESIS"] + (["--top", top] if top and slang_top else []) + sinc + sargs
        pre = f"read_verilog -sv {' '.join(pl)}; " if pl else ""
        return f"{pre}plugin -i {so}; read_slang {' '.join(a)} {' '.join(rest)}; "
    return f"read_verilog -sv{inc} {' '.join(files)}; "


def check_sources(a):
    """Every source file of the static design and of the RMs this run builds exists, before any synthesis starts: a
    missing file fails at once, not after other modules were synthesized (and never next to an old netlist)."""
    src = ROOT / "designs" / CONFIG["src"]
    rmsrc = ROOT / "designs" / CONFIG["rm_dir"]
    names = [src / f for f in CONFIG["static_rtl"]]
    if "partitions" in CONFIG:
        rms = [r for p in CONFIG["partitions"] for r in p["rms"]]
    else:
        rms = [r for r in a.rms if r in CONFIG["rms"]]
    names += [rmsrc / CONFIG["rms"][r] for r in rms if r in CONFIG["rms"]]
    missing = [str(f) for f in names if not Path(f).exists()]
    if missing:
        sys.exit("source file(s) not found: " + ", ".join(missing))


def synth_xilinx(top, flags=""):
    """synth_xilinx for the static design or an RM: with the release plugin xilinx_dsp_init in the toolchain its
    map_dsp step runs xilinx_dsp_init (CONFIG["map_dsp"]), otherwise the plain command."""
    base = f"synth_xilinx -flatten -abc9 -arch xc7{' ' + flags if flags else ''} -top {top}"
    so = ROOT / CONFIG["dsp_init_plugin"]
    if not so.exists():
        return base
    return f"plugin -i {so}; {base} -run begin:map_dsp; {CONFIG['map_dsp']}; {base} -run coarse:"


def synth_rm():
    return synth_xilinx("rm_slot", "-noiopad -noclkbuf")


def shared_slicem_sites(spec):
    grid = region.load_grid()
    sites = []
    for name in region.shared_frame_tiles(grid, spec):
        sites += [s for s, ty in grid[name].get("sites", {}).items() if ty == "SLICEM"]
    cols = {}
    for s in sites:
        x, y = map(int, re.fullmatch(r"SLICE_X(\d+)Y(\d+)", s).groups())
        cols.setdefault(x, []).append(y)
    out = []
    for x, ys in sorted(cols.items()):
        ys.sort()
        start = prev = ys[0]
        for y in ys[1:] + [None]:
            if y is not None and y == prev + 1:
                prev = y
                continue
            out.append(f"SLICE_X{x}Y{start}:SLICE_X{x}Y{prev}")
            if y is not None:
                start = prev = y
    return out, len(sites)


def pblock_xdc(base, contain):
    base = "".join(l for l in base.splitlines(True) if "HD.PARTPIN_" not in l)
    p = CONFIG["pblock"]
    lines = [f"create_pblock {p}",
             f"add_cells_to_pblock [get_pblocks {p}] [get_cells {CONFIG['rm_inst']}]",
             f"resize_pblock [get_pblocks {p}] -add {{{' '.join(region.pblock_ranges(CONFIG['region']))}}}",
             f"set_property EXCLUDE_PLACEMENT true [get_pblocks {p}]"]
    if contain:
        lines.append(f"set_property CONTAIN_ROUTING true [get_pblocks {p}]")
    if CONFIG.get("shared_frame_pblock"):
        ranges, _ = shared_slicem_sites(CONFIG["region"])
        if ranges:
            s = CONFIG["shared_pblock"]
            lines += [f"create_pblock {s}",
                      f"resize_pblock [get_pblocks {s}] -add {{{' '.join(ranges)}}}",
                      f"set_property EXCLUDE_PLACEMENT true [get_pblocks {s}]",
                      f"set_property CONTAIN_ROUTING false [get_pblocks {s}]"]
    return base + "".join(l + "\n" for l in lines)


def multi_pblock_xdc(base, contain):
    lines = []
    for p in CONFIG["partitions"]:
        n = f"pblock_{p['name']}"
        lines += [f"create_pblock {n}",
                  f"add_cells_to_pblock [get_pblocks {n}] [get_cells {p['inst']}]",
                  f"resize_pblock [get_pblocks {n}] -add {{{' '.join(region.pblock_ranges(p['region']))}}}",
                  f"set_property EXCLUDE_PLACEMENT true [get_pblocks {n}]"]
        if contain:
            lines.append(f"set_property CONTAIN_ROUTING true [get_pblocks {n}]")
    return base + "".join(l + "\n" for l in lines)


def check_partitions(parts):
    grid = region.load_grid()
    sets = []
    for p in parts:
        viol = region.pair_violations(grid, p["region"])
        if viol:
            sys.exit(f"{p['name']}: region {p['region']} splits {len(viol)} INT_L/INT_R pair(s), e.g. {viol[0]}; "
                     f"Vivado rejects such pblocks")
        tiles = region.region_tiles(grid, p["region"])
        sets.append((p, set(tiles), set(region.region_bits(tiles))))
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            (pa, ta, fa), (pb, tb, fb) = sets[i], sets[j]
            if ta & tb or fa & fb:
                sys.exit(f"{pa['name']} and {pb['name']} share {len(ta & tb)} tile(s) and {len(fa & fb)} frame(s); "
                         f"partitions that share frames are not supported")
    return {p["name"]: len(f) for p, _, f in sets}


def main_multi(a, dry, var):
    parts = CONFIG["partitions"]
    src = ROOT / "designs" / CONFIG["src"]
    rmsrc = ROOT / "designs" / CONFIG["rm_dir"]
    out = ROOT / a.out / a.variant
    py = sys.executable
    top = CONFIG["top"]
    tag = lambda cfg: "_".join(cfg)
    static = out / "static_synth.json"
    rtl = " ".join(str(src / f) for f in CONFIG["static_rtl"])
    run("synth static", static, yosys(lambda: f"{read_srcs(rtl, top, [f for f in rtl.split() if Path(f).name.startswith('stub_')])}{synth_xilinx(top)}; "
                                      f"write_json {static}"), dry)
    nframes = check_partitions(parts)
    write("region.txt", out / "region.txt", "".join(f"{p['name']} {p['inst']} {p['region']}\n" for p in parts), dry)
    synth = {}
    for p in parts:
        d = out / p["name"]
        shell_src = d / "rm_shell_gen.v"
        run(f"gen shell {p['name']}", shell_src, [py, str(FLOW / "gen_shell2.py"), str(rmsrc / CONFIG["shell_spec"]),
                                                   str(shell_src), "--region", p["region"], "--no-keepout"], dry)
        shell = d / "rm_shell_native.v"
        if shell_src.exists():
            kept = [l for l in shell_src.read_text().splitlines() if not re.search(r"\)\s*blk\d+\s*\(|\)\s*kout\d+\s*\(", l)]
            write(f"shell without blockers {p['name']}", shell, "\n".join(kept) + "\n", dry)
        ren = "" if p["module"] == "rm_slot" else f"rename rm_slot {p['module']}; "
        for rm in p["rms"]:
            rj = d / f"rm_{rm}_synth.json"
            run(f"synth {p['name']} rm {rm}", rj,
                yosys(lambda: f"{read_srcs([shell, rmsrc / CONFIG['rms'][rm]], 'rm_slot', [shell], False)}{synth_rm()}; "
                      f"rename -enumerate -pattern rmx_% rm_slot; {ren}write_json {rj}"), dry)
            synth[(p["name"], rm)] = rj
    cfg0 = tuple(p["rms"][0] for p in parts)
    configs = [tuple(c) for c in CONFIG["configs"]]
    module_cfgs = []
    for k, p in enumerate(parts):
        for rm in p["rms"][1:]:
            module_cfgs.append((k, rm, cfg0[:k] + (rm,) + cfg0[k + 1:]))
    linked = {}
    for cfg in dict.fromkeys([cfg0] + [c for _, _, c in module_cfgs] + configs):
        lj = out / f"cfg_{tag(cfg)}_linked.json"
        reads = "".join(f"read_json {synth[(p['name'], rm)]}; delete =A:blackbox; " for p, rm in zip(parts, cfg))
        run(f"link {tag(cfg)}", lj, yosys(f"read_json {static}; delete =A:blackbox; {reads}"
                                          f"read_verilog -lib +/xilinx/cells_sim.v +/xilinx/cells_xtra.v; hierarchy -top {top}; "
                                          f"flatten; select {top}; write_json -selected {lj}"), dry)
        linked[cfg] = lj
    xdc_text = next(src.glob("*.xdc")).read_text()
    pxdc = out / "pblock.xdc"
    write("pblock xdc", pxdc, multi_pblock_xdc(xdc_text, var["contain_routing"]), dry)
    npnr = ROOT / var["nextpnr"]
    chipdb = ROOT / CONFIG["chipdb"]

    def pnr(cfg, name, xdcf, opts):
        d = out / name
        cmd = [py, str(FLOW / "build_openxc7.py"), CONFIG["src"], "--top", top, "--json", str(linked[cfg]),
               "--xdc", str(xdcf), "--nextpnr", str(npnr), "--chipdb", str(chipdb), "--out", str(d), "--run"]
        cmd += ["--db-root", str(ROOT / var["db_root"])] if var.get("db_root") else []
        cmd += [x for o in opts for x in ("--opt", o)] + [f"--nextpnr-arg={x}" for x in var["args"]]
        cmd += ["--seed", str(a.seed)] if a.seed is not None else []
        run_pnr(f"pnr {name}", d, top, cmd, dry)
        return d

    def compose(name, sources, no_cells=()):
        prefix = out / name
        cmd = [py, str(FLOW / "replay_compose.py"), str(prefix)] + [x for p in parts for x in ("--region", p["region"])]
        cmd += [x for js, area, flt in sources for x in ("--source", str(js), area, flt)]
        cmd += [x for p in parts for x in ("--rp-prefix", p["inst"] + ".")] + [x for k in keep for x in ("--keep", k)]
        cmd += [x for area in no_cells for x in ("--no-cells", area)]
        run(f"compose {name}", Path(str(prefix) + ".prerouted"), cmd, dry)
        xf = out / f"{name}.xdc"
        loc = Path(str(prefix) + ".loc.xdc")
        if not dry:
            write(f"{name} xdc", xf, multi_pblock_xdc(xdc_text + (loc.read_text() if loc.exists() else ""),
                                                      var["contain_routing"]), dry)
        return [f"preplaced={prefix}.preplaced", f"prerouted={prefix}.prerouted"], xf

    keep = [rf"{p['inst']}\.{port}" for p in parts for port in CONFIG["rm_ports"]]
    da = pnr(cfg0, f"{tag(cfg0)}_a", pxdc, [])
    ra = da / f"{top}_routed.json"
    ref = out / "static"
    run("dump static", Path(str(ref) + ".prerouted"),
        [py, str(FLOW / "replay_dump.py"), str(ra), str(ref)] + [x for p in parts for x in ("--exclude", p["inst"] + ".")]
        + [x for k in keep for x in ("--keep", k)], dry)
    module_src = {(k, cfg0[k]): ra for k in range(len(parts))}
    builds = {}
    for k, rm, cfg in module_cfgs:
        p = parts[k]
        sources = [(ra, "outside", "all")] + [(ra, q["region"], "all") for j, q in enumerate(parts) if j != k]
        sources.append((ra, p["region"], "static"))
        opts, xf = compose(f"lock_{p['name']}", sources, [p["region"]])
        d = pnr(cfg, f"{p['name']}_{rm}_m", xf, opts)
        module_src[(k, rm)] = d / f"{top}_routed.json"
        builds[d.name] = (cfg, d)
    for cfg in configs:
        sources = [(ra, "outside", "all")] + [(module_src[(k, rm)], parts[k]["region"], "all") for k, rm in enumerate(cfg)]
        opts, xf = compose(f"asm_{tag(cfg)}", sources)
        d = pnr(cfg, f"{tag(cfg)}_n", xf, opts)
        builds[d.name] = (cfg, d)
    checks = out / "checks"
    for name, (cfg, d) in [(da.name, (cfg0, da))] + list(builds.items()):
        for p in parts:
            pj = checks / f"pips_{name}_{p['name']}.json"
            run(f"region pips {name} {p['name']}", pj,
                [py, str(FLOW / "region_pips.py"), str(d / f"{top}_routed.json"), "--region", p["region"],
                 "--rm-prefix", p["inst"] + ".", "--json", str(pj)], dry)
    asm = [n for n in builds if n.endswith("_n")]
    for i in range(len(asm)):
        for j in range(i + 1, len(asm)):
            (ca, dA), (cb, dB) = builds[asm[i]], builds[asm[j]]
            diff = [k for k in range(len(parts)) if ca[k] != cb[k]]
            if len(diff) != 1:
                continue
            p = parts[diff[0]]
            pj = checks / f"pr_check_{asm[i]}_{asm[j]}.json"
            run(f"pr_check {asm[i]} vs {asm[j]} ({p['name']})", pj,
                [py, str(FLOW / "pr_check.py"), str(dA / f"{top}.bit"), str(dB / f"{top}.bit"), "--region", p["region"],
                 "--json", str(pj)], dry, ok=(0, 1))
    mj = checks / "pr_check_multi.json"
    cmd = [py, str(FLOW / "pr_check_multi.py"), "--json", str(mj)] + [x for p in parts for x in ("--rp", p["name"], p["region"])]
    cmd += [x for name, (cfg, d) in [(da.name, (cfg0, da))] + list(builds.items())
            for x in ("--cfg", name, ",".join(cfg), str(d / f"{top}.bit"))]
    run("pr_check_multi", mj, cmd, dry, ok=(0, 1))
    rj = checks / "routethru.json"
    cmd = [py, str(FLOW / "routethru_scan.py"), "--json", str(rj)] + [x for p in parts for x in ("--rp", p["name"], p["region"])]
    cmd += [str(d / f"{top}_routed.json") for _, d in [(cfg0, da)] + list(builds.values())]
    run("routethru scan", rj, cmd, dry, ok=(0, 1))
    print("partitions: " + ", ".join(f"{p['name']} {p['inst']} {p['region']} ({nframes[p['name']]} frames)" for p in parts))
    print(f"builds under {out}")


def main_auto(a, dry, var):
    src = ROOT / "designs" / CONFIG["src"]
    rmsrc = ROOT / "designs" / CONFIG["rm_dir"]
    spec = rmsrc / CONFIG["shell_spec"]
    out = ROOT / a.out / a.variant
    py = sys.executable
    top = CONFIG["top"]
    inst = CONFIG["rm_inst"]
    static = out / "static_synth.json"
    rtl = " ".join(str(src / f) for f in CONFIG["static_rtl"])
    run("synth static", static, yosys(lambda: f"{read_srcs(rtl, top, [f for f in rtl.split() if Path(f).name.startswith('stub_')])}{synth_xilinx(top)}; "
                                      f"write_json {static}"), dry)
    viol = region.pair_violations(region.load_grid(), CONFIG["region"])
    if viol:
        sys.exit(f"region {CONFIG['region']} splits {len(viol)} INT_L/INT_R pair(s), e.g. {viol[0]}; Vivado rejects such pblocks")
    write("region.txt", out / "region.txt", CONFIG["region"] + "\n", dry)
    rm_shell = out / "rm_shell_pp.v"
    run("gen partition-pin shell", rm_shell,
        [py, str(FLOW / "gen_shell2.py"), str(spec), str(rm_shell), "--partpins"]
        + [x for r in CONFIG.get("pp_register", []) for x in ("--register", r)], dry)

    def link(key, rj):
        lj = out / f"cfg_{key}_linked.json"
        run(f"link {key}", lj, yosys(f"read_json {static}; delete =A:blackbox; read_json {rj}; delete =A:blackbox; "
                                     f"read_verilog -lib +/xilinx/cells_sim.v +/xilinx/cells_xtra.v; hierarchy -top {top}; "
                                     f"flatten; select {top}; write_json -selected {lj}"), dry)
        return lj

    linked = {}
    union = CONFIG.get("place_union")
    grey_flags = ["--greybox"] + (["--clock-leaf"] if CONFIG.get("grey_clock_leaf") else [])
    greys = (("grey", grey_flags),) if union else (("grey", grey_flags), ("greybuf", ["--greybox", "--buffers"]))
    for key, flags in greys:
        gv = out / f"rm_{key}.v"
        run(f"gen {key}", gv, [py, str(FLOW / "gen_shell2.py"), str(spec), str(gv)] + flags, dry)
        rj = out / f"rm_{key}_synth.json"
        run(f"read {key}", rj, yosys(f"read_verilog -lib +/xilinx/cells_sim.v; read_verilog -sv -noblackbox {gv}; "
                                     f"hierarchy -top rm_slot; select rm_slot; write_json -selected {rj}"), dry)
        linked[key] = link(key, rj)
    for rm in a.rms:
        rj = out / f"rm_{rm}_synth.json"
        run(f"synth rm {rm}", rj, yosys(lambda: f"{read_srcs([rm_shell, rmsrc / CONFIG['rms'][rm]], 'rm_slot', [rm_shell], False)}{synth_rm()}; "
                                        f"rename -enumerate -pattern rmx_% "
                                        f"rm_slot; write_json {rj}"), dry)
        linked[rm] = link(rm, rj)
    place_key, place_name = "greybuf", "greybuf_p"
    if union:
        uv = out / "rm_union_core.v"
        run("gen union core", uv, [py, str(FLOW / "gen_shell2.py"), str(spec), str(uv), "--union"] + union, dry)
        rj = out / "rm_union_synth.json"
        reads = "".join(f"read_verilog -sv {rmsrc / CONFIG['rms'][r]}; rename rm_core rm_core_{r}; " for r in union)
        run("synth union", rj, yosys(f"{reads}read_verilog -sv {rm_shell} {uv}; {synth_rm()}; "
                                     f"rename -enumerate -pattern rmx_% rm_slot; "
                                     f"write_json {rj}"), dry)
        linked["union"] = link("union", rj)
        place_key, place_name = "union", "union_p"
    xdc = next(src.glob("*.xdc"))
    pxdc = out / "pblock.xdc"
    write("pblock xdc", pxdc, pblock_xdc(xdc.read_text(), var["contain_routing"]), dry)
    npnr = ROOT / var["nextpnr"]
    chipdb = ROOT / CONFIG["chipdb"]

    def pnr(key, name, xdcf, opts, extra=(), seed=None):
        d = out / name
        cmd = [py, str(FLOW / "build_openxc7.py"), CONFIG["src"], "--top", top, "--json", str(linked[key]),
               "--xdc", str(xdcf), "--nextpnr", str(npnr), "--chipdb", str(chipdb), "--out", str(d), "--run"]
        cmd += ["--db-root", str(ROOT / var["db_root"])] if var.get("db_root") else []
        cmd += [x for o in opts for x in ("--opt", o)] + [f"--nextpnr-arg={x}" for x in list(var["args"]) + list(extra)]
        if seed is not None:
            cmd += ["--seed", str(seed)]
        elif a.seed is not None:
            cmd += ["--seed", str(a.seed)]
        run_pnr(f"pnr {name}", d, top, cmd, dry)
        return d

    def cand_seed(k):
        return (a.seed if a.seed is not None else 1) + CONFIG["candidate_seed_step"] * k

    def select(label, cands, dst, allow_fail=False):
        return select_build(label, cands, dst, top, dry, allow_fail)

    taf = ["--timing-allow-fail"]

    def replay_xdc(name, loc):
        xf = out / name
        if not dry:
            write(name, xf, pblock_xdc(xdc.read_text() + (loc.read_text() if loc.exists() else ""),
                                       var["contain_routing"]), dry)
        return xf

    dp = pnr(place_key, place_name, pxdc, [], CONFIG.get("place_args", []))
    asg = out / "static_pp_assign"
    fix_ep = CONFIG.get("fix_endpoints")
    epc = out / "static_pp_assign.endpoints"
    run("assign partition pins", Path(str(asg) + ".partpins"),
        [py, str(FLOW / "partpin_assign.py"), "assign", str(dp / f"{top}_routed.json"), str(static), str(asg),
         "--region", CONFIG["region"], "--spec", str(spec)] + (["--endpoint-cells", str(epc)] if fix_ep else [])
        + (["--module-ends", "--keep-per-net", "5000"] if CONFIG.get("pin_module_ends") else [])
        + (["--w-module", str(CONFIG["pin_w_module"])] if "pin_w_module" in CONFIG else [])
        + (["--exclude-wrap-exits"] if CONFIG.get("pin_exclude_wrap_exits") else [])
        + (["--xdc", str(ROOT / CONFIG["partpin_xdc"])] if CONFIG.get("partpin_xdc") else [])
        + (["--tile-cap", str(CONFIG["pin_tile_cap"])] if CONFIG.get("pin_tile_cap") else []), dry)
    gp = out / "grey_place"
    run("dump greybox placement", Path(str(gp) + ".preplaced"),
        [py, str(FLOW / "replay_dump.py"), str(dp / f"{top}_routed.json"), str(gp), "--exclude", inst + "."], dry)
    def grey_inputs(fix):
        if fix:
            gpe = out / "grey_place_endpoints.preplaced"
            if not dry and not gpe.exists():
                cells = set(epc.read_text().split())
                lines = [l.split("\t", 1) for l in Path(str(gp) + ".preplaced").read_text().splitlines() if "\t" in l]
                slice_of = lambda bel: bel.rsplit(".", 1)[0]
                sites = {slice_of(b) for c, b in lines if c in cells}
                kept = [f"{c}\t{b}" for c, b in lines if slice_of(b) in sites]
                write("endpoint placement", gpe, "".join(l + "\n" for l in kept), dry)
            return [f"preplaced={gpe}"], pxdc
        return [f"preplaced={gp}.preplaced"], replay_xdc("grey_s.xdc", Path(str(gp) + ".loc.xdc"))

    pin_opts = [f"partition-pins={asg}.partpins", "partition-pins-route"]
    modes = [bool(fix_ep)] + ([not fix_ep] if fix_ep and CONFIG.get("static_try_unfixed") else [])
    n_static = CONFIG.get("static_seeds", 1)
    if len(modes) == 1 and n_static == 1:
        gopts, gxdc = grey_inputs(modes[0])
        ds = pnr("grey", "grey_s", gxdc, gopts + pin_opts)
    else:
        cands = []
        for fix in modes:
            gopts, gxdc = grey_inputs(fix)
            for k in range(n_static):
                cands.append(pnr("grey", f"grey_s_c{'f' if fix else 'u'}{k}", gxdc, gopts + pin_opts, taf,
                                 seed=cand_seed(k)))
        ds = select("greybox static", cands, out / "grey_s")
    ref = out / "static"
    keep = [x for p in CONFIG["rm_ports"] for x in ("--keep", rf"{inst}\.{p}")]
    run("dump static", Path(str(ref) + ".prerouted"),
        [py, str(FLOW / "replay_dump.py"), str(ds / f"{top}_routed.json"), str(ref), "--exclude", inst + "."] + keep, dry)
    pp = out / "static_pp"
    run("export partition pins", Path(str(pp) + ".partpins"),
        [py, str(FLOW / "partpin_assign.py"), "export", str(ds / f"{top}_routed.json"), str(ref) + ".prerouted",
         str(asg) + ".json", str(pp), "--region", CONFIG["region"]], dry)
    rxdc = replay_xdc("replay.xdc", Path(str(ref) + ".loc.xdc"))
    px = out / "pp_proxy"
    run("placement proxies", Path(str(px) + ".v"),
        [py, str(FLOW / "partpin_assign.py"), "proxy", str(pp) + ".json", str(xdc), str(px), "--region", CONFIG["region"],
         "--spec", str(spec)], dry)
    builds = {}
    for rm in a.rms:
        key = f"{rm}_proxy"
        lj = out / f"cfg_{key}.json"
        run(f"link {key}", lj, yosys(f"read_json {out / f'rm_{rm}_synth.json'}; delete =A:blackbox; read_verilog {px}.v; "
                                     f"read_verilog -lib +/xilinx/cells_sim.v +/xilinx/cells_xtra.v; hierarchy -top pp_proxy; "
                                     f"flatten; select pp_proxy; write_json -selected {lj}"), dry)
        linked[key] = lj
        n_mod = CONFIG.get("module_seeds", 1)
        alts = CONFIG.get("module_place_alts", [])
        tries = [(k, ()) for k in range(n_mod)] + [(f"a{i}", tuple(x)) for i, x in enumerate(alts)]
        cands = []
        for k, pargs in tries:
            single = len(tries) == 1
            sfx = "" if single else f"_c{k}"
            seed = None if single or isinstance(k, str) else cand_seed(k)
            dpx = pnr(key, f"{rm}_p{sfx}", Path(str(px) + ".xdc"), [], tuple(pargs) + (() if single else tuple(taf)),
                      seed=seed)
            mp = out / f"{rm}_place{sfx}"
            run(f"dump {rm} placement{sfx}", Path(str(mp) + ".preplaced"),
                [py, str(FLOW / "replay_dump.py"), str(dpx / f"{top}_routed.json"), str(mp), "--exclude", "",
                 "--keep", rf"{inst}\..*"], dry)
            both = out / f"{rm}_static_place{sfx}.preplaced"
            if not dry:
                write(f"{rm} + static placement{sfx}", both, Path(str(ref) + ".preplaced").read_text()
                      + Path(str(mp) + ".preplaced").read_text(), dry)
            opts = [f"preplaced={both}", f"prerouted={pp}.prerouted", f"partition-pins={pp}.partpins"]
            cands.append(pnr(rm, f"{rm}_n{sfx}", rxdc, opts, () if single else taf, seed=seed))
        builds[rm] = cands[0] if len(cands) == 1 else select(f"module {rm}", cands, out / f"{rm}_n",
                                                             allow_fail=rm in a.timing_allow_fail)
    checks = out / "checks"
    for d in [dp, ds] + list(builds.values()):
        pj = checks / f"pips_{d.name}.json"
        run(f"region pips {d.name}", pj, [py, str(FLOW / "region_pips.py"), str(d / f"{top}_routed.json"), "--region",
                                          CONFIG["region"], "--rm-prefix", inst + ".", "--json", str(pj)], dry)
    names = [ds] + list(builds.values())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ta, tb = names[i].name, names[j].name
            pj = checks / f"pr_check_{ta}_{tb}.json"
            run(f"pr_check {ta} vs {tb}", pj, [py, str(FLOW / "pr_check.py"), str(names[i] / f"{top}.bit"),
                                               str(names[j] / f"{top}.bit"), "--region", CONFIG["region"],
                                               "--json", str(pj)], dry, ok=(0, 1))
    if CONFIG.get("grey_clock_leaf"):
        for d in builds.values():
            pj = checks / f"pr_check_hclk_{ds.name}_{d.name}.json"
            run(f"pr_check --hclk-full-column {ds.name} vs {d.name}", pj,
                [py, str(FLOW / "pr_check.py"), str(ds / f"{top}.bit"), str(d / f"{top}.bit"), "--region",
                 CONFIG["region"], "--hclk-full-column", "--json", str(pj)], dry, ok=(0, 1))
    pj = checks / "partpin_check.json"
    run("partpin_check", pj, [py, str(FLOW / "partpin_check.py"), str(pp) + ".json", str(pp) + ".prerouted"]
        + [str(d / f"{top}_routed.json") for d in builds.values()] + ["--region", CONFIG["region"], "--rm-prefix",
                                                                       inst + ".", "--json", str(pj)], dry, ok=(0, 1))
    print(f"builds under {out}")


def main():
    ap = argparse.ArgumentParser(description="PR build with in-tool region constraints (patched nextpnr: pblock XDC and router2 "
                                             "region containment) instead of blocker LUTs, rm_place, region_route and static_detour")
    ap.add_argument("--design", default=CONFIG["design"], choices=sorted(CONFIG["designs"]))
    ap.add_argument("--variant", choices=sorted(CONFIG["variants"]))
    ap.add_argument("--rms", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--timing-allow-fail", nargs="+", default=CONFIG["timing_allow_fail"],
                    help="RMs whose replay build passes --timing-allow-fail; the build is named <rm>_n_taf")
    ap.add_argument("--no-shared-frame-pblock", action="store_true",
                    help="negative control: do not close the static SLICEMs that share the region's frames")
    ap.add_argument("--seed", type=int, help="nextpnr seed for every build (default: build_openxc7's); use with --out")
    ap.add_argument("--report-paths", type=int, default=0,
                    help="pass --report-paths N to every nextpnr run (needs a nextpnr with "
                         "docs/drafts/nextpnr-timing-report.patch, e.g. --variant rel01tr); 0 = off")
    ap.add_argument("--frontend", choices=["auto", "builtin", "slang"], default="auto",
                    help="SystemVerilog front end of the static and RM synthesis: auto (default): yosys read_verilog -sv "
                         "per file set, yosys-slang for a set it fails to read or elaborate; docs/sv-frontend.md")
    ap.add_argument("--slang-arg", action="append", default=[], help="extra read_slang option")
    ap.add_argument("--incdir", action="append", default=[], help="include directory of the sources (both front ends)")
    ap.add_argument("--define", action="append", default=[], help="macro definition (both front ends)")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    FRONTEND.update(mode=a.frontend, slang_args=a.slang_arg, incdir=a.incdir, define=a.define)
    CONFIG.update(CONFIG["designs"][a.design])
    a.variant = a.variant or CONFIG["variant"]
    if a.report_paths:
        var = CONFIG["variants"][a.variant]
        var["args"] = list(var["args"]) + ["--report-paths", str(a.report_paths)]
    if a.no_shared_frame_pblock:
        CONFIG["shared_frame_pblock"] = False
    a.rms = a.rms or CONFIG["default_rms"]
    a.out = a.out or CONFIG["out"]
    FRONTEND["dir"] = ROOT / a.out / a.variant
    check_sources(a)
    if "partitions" in CONFIG:
        main_multi(a, CONFIG["dry_run"] and not a.run, CONFIG["variants"][a.variant])
        return
    bad =[r for r in a.rms + a.timing_allow_fail if r not in CONFIG["rms"]]
    if bad:
        sys.exit(f"unknown RM(s) {bad} for {a.design}; choose from {sorted(CONFIG['rms'])}")
    dry = CONFIG["dry_run"] and not a.run
    var = CONFIG["variants"][a.variant]
    if CONFIG.get("partpins") == "auto":
        main_auto(a, dry, var)
        return
    src = ROOT / "designs" / CONFIG["src"]
    rmsrc = ROOT / "designs" / CONFIG["rm_dir"]
    out = ROOT / a.out / a.variant
    py = sys.executable
    top = CONFIG["top"]
    static = out / "static_synth.json"
    rtl = " ".join(str(src / f) for f in CONFIG["static_rtl"])
    run("synth static", static, yosys(lambda: f"{read_srcs(rtl, top, [f for f in rtl.split() if Path(f).name.startswith('stub_')])}{synth_xilinx(top)}; "
                                      f"write_json {static}"), dry)
    shell = out / "rm_shell_native.v"
    shell_src = rmsrc / CONFIG["rm_shell"]
    if "shell_spec" in CONFIG:
        shell_src = out / "rm_shell_gen.v"
        run("gen shell", shell_src, [py, str(FLOW / "gen_shell2.py"), str(rmsrc / CONFIG["shell_spec"]), str(shell_src),
                                     "--region", CONFIG["region"], "--no-keepout"], dry)
    if shell_src.exists():
        text = shell_src.read_text()
        kept = [l for l in text.splitlines() if not re.search(r"\)\s*blk\d+\s*\(|\)\s*kout\d+\s*\(", l)]
        write("shell without blockers", shell, "\n".join(kept) + "\n", dry)
    pp_mode = CONFIG.get("partpins", False)
    rm_shell = shell
    if pp_mode:
        rm_shell = out / "rm_shell_pp.v"
        run("gen partition-pin shell", rm_shell,
            [py, str(FLOW / "gen_shell2.py"), str(rmsrc / CONFIG["shell_spec"]), str(rm_shell), "--partpins"]
            + [x for r in CONFIG.get("pp_register", []) for x in ("--register", r)], dry)
    viol = region.pair_violations(region.load_grid(), CONFIG["region"])
    if viol:
        sys.exit(f"region {CONFIG['region']} splits {len(viol)} INT_L/INT_R pair(s), e.g. {viol[0]}; Vivado rejects such pblocks")
    write("region.txt", out / "region.txt", CONFIG["region"] + "\n", dry)
    linked = {}
    synth_list = [(rm, rm, rm_shell) for rm in a.rms]
    if pp_mode:
        synth_list.insert(0, (a.rms[0], f"{a.rms[0]}_ref", shell))
    for rm, key, sh in synth_list:
        rj = out / f"rm_{key}_synth.json"
        run(f"synth rm {key}", rj, yosys(lambda: f"{read_srcs([sh, rmsrc / CONFIG['rms'][rm]], 'rm_slot', [sh], False)}{synth_rm()}; "
                                         f"rename -enumerate -pattern rmx_% rm_slot; "
                                         f"write_json {rj}"), dry)
        lj = out / f"cfg_{key}_linked.json"
        run(f"link {key}", lj, yosys(f"read_json {static}; delete =A:blackbox; read_json {rj}; delete =A:blackbox; "
                                     f"read_verilog -lib +/xilinx/cells_sim.v +/xilinx/cells_xtra.v; hierarchy -top {top}; "
                                     f"flatten; select {top}; write_json -selected {lj}"), dry)
        linked[key] = lj
    xdc = next(src.glob("*.xdc"))
    pxdc = out / "pblock.xdc"
    write("pblock xdc", pxdc, pblock_xdc(xdc.read_text(), var["contain_routing"]), dry)
    npnr = ROOT / var["nextpnr"]
    chipdb = ROOT / CONFIG["chipdb"]

    def pnr(rm, name, xdcf, opts, extra=()):
        d = out / name
        cmd = [py, str(FLOW / "build_openxc7.py"), CONFIG["src"], "--top", top, "--json", str(linked[rm]),
               "--xdc", str(xdcf), "--nextpnr", str(npnr), "--chipdb", str(chipdb), "--out", str(d), "--run"]
        cmd += ["--db-root", str(ROOT / var["db_root"])] if var.get("db_root") else []
        cmd += [x for o in opts for x in ("--opt", o)] + [f"--nextpnr-arg={x}" for x in list(var["args"]) + list(extra)]
        cmd += ["--seed", str(a.seed)] if a.seed is not None else []
        run_pnr(f"pnr {name}", d, top, cmd, dry)
        return d

    first = a.rms[0]
    da = pnr(f"{first}_ref" if pp_mode else first, f"{first}_a", pxdc, [])
    ref = out / "static"
    keep = [x for p in CONFIG["rm_ports"] for x in ("--keep", rf"{CONFIG['rm_inst']}\.{p}")]
    run("dump static", Path(str(ref) + ".prerouted"),
        [py, str(FLOW / "replay_dump.py"), str(da / f"{top}_routed.json"), str(ref), "--exclude", CONFIG["rm_inst"] + "."] + keep,
        dry)
    rxdc = out / "replay.xdc"
    loc = Path(str(ref) + ".loc.xdc")
    if not dry:
        write("replay xdc", rxdc, pblock_xdc(xdc.read_text() + (loc.read_text() if loc.exists() else ""),
                                             var["contain_routing"]), dry)
    replay_opts = [f"preplaced={ref}.preplaced", f"prerouted={ref}.prerouted"]
    if pp_mode:
        pp = out / "static_pp"
        run("partition pins", Path(str(pp) + ".partpins"),
            [py, str(FLOW / "partpins.py"), str(da / f"{top}_routed.json"), str(ref) + ".prerouted", str(static), str(pp),
             "--region", CONFIG["region"], "--rm-prefix", CONFIG["rm_inst"] + ".", "--rm-inst", CONFIG["rm_inst"]], dry)
        replay_opts = [f"preplaced={ref}.preplaced", f"prerouted={pp}.prerouted", f"partition-pins={pp}.partpins"]
    builds = {}
    for rm in a.rms:
        taf = rm in a.timing_allow_fail
        builds[rm] = pnr(rm, f"{rm}_n_taf" if taf else f"{rm}_n", rxdc, replay_opts,
                         ["--timing-allow-fail"] if taf else [])
    checks = out / "checks"
    for rm, d in [(first, da)] + list(builds.items()):
        tag = d.name
        run(f"region pips {tag}", checks / f"pips_{tag}.json",
            [py, str(FLOW / "region_pips.py"), str(d / f"{top}_routed.json"), "--region", CONFIG["region"],
             "--rm-prefix", CONFIG["rm_inst"] + ".", "--json", str(checks / f"pips_{tag}.json")], dry)
    names = list(builds)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ra, rb = names[i], names[j]
            ta, tb = builds[ra].name, builds[rb].name
            run(f"pr_check {ta} vs {tb}", checks / f"pr_check_{ta}_{tb}.json",
                [py, str(FLOW / "pr_check.py"), str(builds[ra] / f"{top}.bit"), str(builds[rb] / f"{top}.bit"),
                 "--region", CONFIG["region"], "--json", str(checks / f"pr_check_{ta}_{tb}.json")], dry, ok=(0, 1))
    if CONFIG.get("shared_frame_pblock"):
        _, n = shared_slicem_sites(CONFIG["region"])
        print(f"shared-frame pblock {CONFIG['shared_pblock']}: {n} SLICEM site(s) closed to static cells")
    print(f"builds under {out}")


if __name__ == "__main__":
    main()
