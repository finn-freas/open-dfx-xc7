import hashlib
import json
import os
import re
from pathlib import Path

from . import ROOT, ctl2d

SYNTH = "synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
MAP_DSP_XC7 = ("memory_dff; alumacc -macc-only; maccmap -unmap; opt_clean; techmap -map +/mul2dsp.v -map +/xilinx/xc7_dsp_map.v "
               "-D DSP_A_MAXWIDTH=25 -D DSP_B_MAXWIDTH=18 -D DSP_A_MAXWIDTH_PARTIAL=18 -D DSP_A_MINWIDTH=2 -D DSP_B_MINWIDTH=2 "
               "-D DSP_Y_MINWIDTH=9 -D DSP_SIGNEDONLY=1 -D DSP_NAME=$__MUL25X18; select a:mul2dsp; setattr -unset mul2dsp; "
               "opt_expr -fine; wreduce; select -clear; {xilinx_dsp}; chtype -set $mul t:$__soft_mul")

CONFIG = {
    "toolchain": ROOT / "toolchain" / "openxc7",
    "release_file": "share/ofx/VERSION",
    "plugins": "share/ofx/yosys-plugins",
    "cal_chipdb": "share/nextpnr/himbaechel/xilinx/cal/chipdb-{fabric}.bin",
    "ofx_chipdb": "share/nextpnr/himbaechel/xilinx/ofx/chipdb-{fabric}.bin",
    "tuned_chipdb": "share/nextpnr/himbaechel/xilinx/tuned/chipdb-{fabric}.bin",
    "cal_parts": r"^xc7a(35|50)t\w*-1$",
    "placer_tuning_args": ["--placer-static-anchor-init", "20", "--placer-static-ip-wait", "0.5",
                           "--placer-static-target-util", "1.0",
                           "-o", "sa-refine=t0=0.01:quant=0.002:exp=8:rmin=3:pcent=0.6:site=750:tile=850:alpha=313:beta=1.235",
                           "-o", "lut-a6-perm", "-o", "lut6-first", "-o", "static-delay=816,40,40,18,18"],
    "crit_replace_key": "crp=8",
    "crit_bel_repair_args": ["-o", "crit-bel-repair"],
    "hold_fix_args": ["-o", "hold-model", "-o", "hold-fix"],
    "hold_fix_search_args": ["-o", "hold-fix-search"],
    "hold_fix_search_needle": b"hold-fix-search",
    "hold_strict_args": ["-o", "hold-strict"],
    "hold_warn_args": ["-o", "hold-warn"],
    "hold_budget_needle": b"hold-fix-budget",
    "hold_warn_needle": b"hold-warn",
    "hold_strict_needle": b"hold-strict",
    "hold_fix_parts": r"^xc7a(35|50)t\w*-1$",
    "crit_reroute_args": ["--router2-opt", "critReroute=3"],
    "o5_exit_arg": "o5-exit={mode}",
    "o5_exit_patches": ("0069-xilinx-opt-in-o-o5-exit", "0071-xilinx-o5-exit-the-hard-strict-marks",
                        "0072-timing-o5-exit-the-setup-only-charge", "0075-xilinx-o5-exit-strict-capacity-guard"),
    "o5_exit_needle": b"o5-exit",
    "o5_exit_guard_needle": b"o5-exit-guard",
    "static_max_cells": None,
    "defaults": {
        "hardblock_timing": True,
        "dsp_cascade": True,
        "dsp_pipeline": True,
        "dsp_init": True,
        "async_reg": True,
        "clkbuf_keep_buffer_inputs": True,
        "carry_di_bypass": False,
        "cell_timing": "stub",
        "placer": "auto",
        "placer_tuning": True,
        "crit_replace": True,
        "crit_bel_repair": True,
        "crit_reroute": True,
        "o5_exit": "strict",
        "synth_depth": "auto",
    },
    "all_off": {
        "synth_depth": False,
        "hardblock_timing": False,
        "dsp_cascade": False,
        "dsp_pipeline": False,
        "dsp_init": False,
        "async_reg": False,
        "clkbuf_keep_buffer_inputs": False,
        "carry_di_bypass": False,
        "cell_timing": "stub",
        "placer": "heap",
        "placer_tuning": False,
        "crit_replace": False,
        "crit_bel_repair": False,
        "crit_reroute": False,
        "o5_exit": "off",
    },
    "optin": ("hold_fix", "dsp_pipeline_cascade", "ctl2d", "hold_strict", "hold_fix_budget", "dsp_pipeline_deep_move",
              "reset_fold", "reset_fold_ce"),
    "dsp_pipeline_gate_needle": b"-pipeline-cascade",
    "dsp_pipeline_move_needle": b"-pipeline-deep-move",
    "choices": {"cell_timing": ("auto", "stub"), "placer": ("auto", "static", "heap"),
                "synth_depth": ("auto", True, False, "timing"), "hold_fix": (True, False, "warn"),
                "o5_exit": ("off", "report", "soft", "hard", "strict")},
    "xadc_cell": "XADC",
    "synth_depth_dir": Path(__file__).resolve().parent / "synth_depth",
    "synth_depth_cmds": ["opt_expr -mux_undef -noclkinv", "read_verilog -icells -lib -specify +/xilinx/abc9_model.v",
                         "read_verilog -lib -specify -overwrite {sd}/lut_flat200.v",
                         "scratchpad -set abc9.script {sd}/abc_depth.abc", "abc9 -W 450", "clean",
                         "xilinx_srl -fixed -minlen 3",
                         "techmap -map +/xilinx/lut_map.v -map +/xilinx/cells_map.v -D LUT_WIDTH=6",
                         "xilinx_dffopt", "opt_lut_ins -tech xilinx"],
    "synth_timing_cmds": ["opt_expr -mux_undef -noclkinv", "read_verilog -icells -lib -specify +/xilinx/abc9_model.v",
                          "read_verilog -lib -specify -overwrite {sd}/lut_flat200.v",
                          "scratchpad -set abc9.script {sd}/abc_timing.abc",
                          "read_verilog -lib -specify {sd}/ramdly_lib.v",
                          "chtype -map RAMB18E1 $__SD_RAMB18E1", "chtype -map RAMB36E1 $__SD_RAMB36E1",
                          "techmap -map {sd}/ramdly_map.v t:$__SD_RAMB18E1 t:$__SD_RAMB36E1", "clean",
                          "abc9 -W 700 -maxlut 6",
                          "techmap -map {sd}/ramdly_unmap.v t:SD_RAMDLY", "script {sd}/ramdly_restore.ys", "clean",
                          "xilinx_srl -fixed -minlen 3",
                          "techmap -map +/xilinx/lut_map.v -map +/xilinx/cells_map.v -D LUT_WIDTH=6",
                          "xilinx_dffopt", "opt_lut_ins -tech xilinx"],
    "synth_gate_ns": 0.05,
    "synth_gate_worst": 50,
    "default_plugins": {"dsp_init": "xilinx_dsp_init.so", "clkbuf_keep_buffer_inputs": "clkbufmap_gapfix.stock-names"},
    "dsp_pipeline_marker": "xilinx_dsp_qor.default-safe",
    "dsp_init_marker": "xilinx_dsp_init.default-safe",
    "stock_dsp_warning": ("WARNING: {why}: yosys' stock xilinx_dsp maps the multipliers, and it miscompiles some "
                          "DSP48E1 mappings (a pre-adder whose AD register also feeds other logic; a register of the "
                          "other clock edge packed into the DSP). Simulate designs with "
                          "DSP48E1 or use an ofx release install with dsp_init on"),
    "optin_nextpnr_options": {"hold_fix": b"hold-model"},
    "default_nextpnr_options": {"carry_di_bypass": b"carry-di-bypass",
                                "placer_tuning": (b"placer-static-anchor-init", b"sa-refine", b"lut-a6-perm",
                                                  b"lut6-first", b"static-delay"),
                                "crit_replace": b"crpwin",
                                "crit_bel_repair": b"crit-bel-repair",
                                "crit_reroute": b"critReroute"},
    "nextpnr_bin": "bin/nextpnr-himbaechel",
    "build_info": "share/ofx/openxc7-BUILD-INFO.json",
    "dfx_release_patches": ("0039-placer_static-place-clusters-pinned-in-part",
                            "0041-xilinx-A6-permutation-pip-closed-in-routing-contain"),
    "dfx_release_args": ["--router2-region-keep-out"],
    "dfx_auto_needs": b"system-jitter",
    "dfx_auto_modes": ("anchors", "auto"),
    "dfx_hold_fix_warning": ("WARNING: [build] hold_fix = true is NOT applied to ofx dfx builds: the hold fix is not "
                             "region-aware, so the static and module builds are made without the hold model and "
                             "without the fix; check the hold timing of a DFX design in Vivado"),
    "dfx_dsp_pipeline_note": ("NOTE: [build] dsp_pipeline is not applied to ofx dfx builds: the static design and the "
                              "modules map multipliers with xilinx_dsp_init (no register moved into DSP48E1 stages)"),
}


class DefaultsError(Exception):
    pass


def release(toolchain=None):
    f = Path(toolchain or CONFIG["toolchain"]) / CONFIG["release_file"]
    return f.read_text().strip() if f.exists() else None


def file_sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def slang_plugin(env=None):
    """The yosys-slang plugin file flow/build_openxc7.py loads (its slang_plugin): OFX_SLANG_PLUGIN when it is a path
    (build_openxc7.py runs in ROOT), else <name>.so in the plugin directory of the yosys it runs (toolchain/openxc7,
    else toolchain/oss-cad-suite)."""
    p = (env if env is not None else os.environ).get("OFX_SLANG_PLUGIN") or "slang"
    if "/" in p:
        return (ROOT / p).resolve()
    for tc in ("openxc7", "oss-cad-suite"):
        ys = ROOT / "toolchain" / tc / "bin" / "yosys"
        if ys.exists():
            return ys.resolve().parent.parent / "share" / "yosys" / "plugins" / f"{p}.so"
    return None


def slang_sha256(env=None):
    """sha256 of the yosys-slang plugin a build would load, or None without a readable one."""
    try:
        so = slang_plugin(env)
        return file_sha256(so) if so else None
    except OSError:
        return None


def plugin_marker(plugins, so, marker):
    """Whether <plugins>/<marker> vouches for <plugins>/<so>: "ok" when its first word is the sha256 of the plugin file
    (install.sh plugin_markers), "missing" without the marker (an install before it), "stale" when it names another
    sha256 (the plugin was replaced after the install, or the marker predates the sha256) or when the marker or the
    plugin cannot be read (a directory, no permission)."""
    m = Path(plugins) / marker
    if not m.exists():
        return "missing"
    try:
        words = m.read_text(errors="replace").split()
        if not words or words[0] != file_sha256(Path(plugins) / so):
            return "stale"
    except OSError:
        return "stale"
    return "ok"


def stale_dsp_init(plugins, mark):
    so = Path(plugins) / CONFIG["default_plugins"]["dsp_init"]
    why = ("has no marker: it is an install before the pre-adder and clock-edge fixes (install/patches/yosys-dsp-init "
           "0002-0003)" if mark == "missing" else f"does not match the sha256 in {CONFIG['dsp_init_marker']}")
    return (f"WARNING: {so} {why}; such a plugin miscompiles some DSP48E1 mappings (a pre-adder whose AD register also "
            f"feeds other logic; a register of the other clock edge packed into the DSP). "
            f"Rerun install/install.sh")


def options(raw):
    opts = dict(CONFIG["defaults"])
    for k, v in (raw or {}).items():
        if k not in opts and k not in CONFIG["optin"]:
            raise DefaultsError(f"[build] unknown key {k!r}; known: {sorted(list(opts) + list(CONFIG['optin']))}")
        if k in CONFIG["choices"]:
            if not any(v is c or (isinstance(c, str) and v == c) for c in CONFIG["choices"][k]):
                raise DefaultsError(f"[build] {k} must be one of {CONFIG['choices'][k]}, not {v!r}")
        elif k == "reset_fold":
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise DefaultsError(f"[build] reset_fold must be a number of flip-flops >= 0 (0 = off), not {v!r}")
        elif k == "hold_fix_budget":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise DefaultsError(f"[build] hold_fix_budget must be a number of seconds >= 0 (0 = none), not {v!r}")
        elif not isinstance(v, bool):
            raise DefaultsError(f"[build] {k} must be true or false, not {v!r}")
        opts[k] = v
    if opts.get("reset_fold_ce") and not opts.get("reset_fold"):
        raise DefaultsError("[build] reset_fold_ce needs reset_fold = N > 0 (it folds clock enables of at most N "
                            "flip-flops); it does nothing on its own")
    if opts.get("reset_fold") and opts.get("ctl2d"):
        raise DefaultsError("[build] reset_fold and ctl2d cannot be combined: both fold set / reset into D at "
                            "synth_xilinx's map_ffs step, and ctl2d finds nothing left to select after reset_fold; "
                            "use one of them")
    return opts


def synth_script(opts, xdc, plugins):
    loads = []
    parts = []
    start = "begin"
    if opts["async_reg"] or opts["dsp_pipeline"] or opts["dsp_init"]:
        parts.append(f"{SYNTH} -run begin:map_dsp")
        start = "map_dsp"
        if opts["async_reg"]:
            loads.append(plugins / "xilinx_asyncreg.so")
            parts.append(f"xilinx_asyncreg -xdc {xdc}")
        if opts["dsp_pipeline"]:
            loads.append(plugins / "xilinx_dsp_qor.so")
            casc = (" -pipeline-cascade" if opts.get("dsp_pipeline_cascade") else "") + \
                (" -pipeline-deep-move" if opts.get("dsp_pipeline_deep_move") else "")
            parts.append(MAP_DSP_XC7.format(xilinx_dsp="xilinx_dsp_qor -family xc7 -pipeline" + casc))
            start = "coarse"
        elif opts["dsp_init"]:
            loads.append(plugins / "xilinx_dsp_init.so")
            parts.append(MAP_DSP_XC7.format(xilinx_dsp="xilinx_dsp_init -family xc7"))
            start = "coarse"
    if opts["synth_depth"]:
        sd = CONFIG["synth_depth_dir"]
        parts = ["scratchpad -set abc9.xaiger 1"] + parts + [f"{SYNTH} -run {start}:map_luts"]
        cmds = CONFIG["synth_timing_cmds"] if opts["synth_depth"] == "timing" else CONFIG["synth_depth_cmds"]
        parts += [c.replace("{sd}", str(sd)) for c in cmds]
        start = "finalize"
    if opts["clkbuf_keep_buffer_inputs"]:
        loads.append(plugins / "clkbufmap_gapfix.so")
        parts += [f"{SYNTH} -run {start}:finalize", "clkbufmap_gapfix -buf BUFG O:I; clean"]
        start = "check"
    if not parts and not opts.get("reset_fold"):
        return None, []
    parts.append(f"{SYNTH} -run {start}:")
    script = "; ".join([f"plugin -i {p}" for p in loads] + parts)
    if opts.get("reset_fold"):
        script = rfold_split(script, rfold_cmds(opts["reset_fold"], opts.get("reset_fold_ce", False)))
    return script, loads


RFOLD_LABELS = ["begin", "prepare", "map_dsp", "coarse", "map_memory", "map_ffram", "fine", "map_cells", "map_ffs",
                "map_luts", "finalize", "check", "edif", "blif", "json"]
RFOLD_LEGAL = "dfflegalize -cell $_DFFE_?P?P_ 01 -cell $_SDFFE_?P?P_ 01 -cell $_DLATCH_?P?_ 01"


RFOLD_FF = "t:$_*FF*_"
RFOLD_AR = "a:ASYNC_REG a:async_reg %u"
RFOLD_KEEP = "a:ASYNC_REG a:async_reg a:keep a:dont_touch a:DONT_TOUCH %u %u %u %u"


def rfold_guard():
    ff = RFOLD_FF
    return [f"select -set ofx_rf_ar {RFOLD_AR} {ff} %i {RFOLD_AR} w:* %i %ci1:+[Q] {ff} %i %u",
            f"select -set ofx_rf_no {RFOLD_KEEP} {ff} %i {RFOLD_KEEP} w:* %i %ci1:+[Q] {ff} %i %u "
            f"@ofx_rf_ar %co1:+[Q] w:* %i %co1:+[D] {ff} %i %u",
            f"select -set ofx_rf_no @ofx_rf_no {ff} %ci1:+[D] w:* %i %ci1:+[Q] {ff} %i %u"]


def rfold_cmds(n, ce=False):
    seq = "t:$_*FF*_ t:$_DLATCH*_ t:$_SR_*_ %u %u"
    cmds = rfold_guard() + [
        f"select -set ofx_rf_comb t:$_*_ {seq} %d t:CARRY4 %u",
        "select -set ofx_rf_good @ofx_rf_comb %co1 w:* %i",
        "select -set ofx_rf_bad t:* @ofx_rf_comb %d %co1 w:* %i i:* %u",
        "select -set ofx_rf_sr @ofx_rf_good %co1:+[R] t:$_SDFF* %i @ofx_rf_bad %co1:+[R] %d @ofx_rf_no %d",
        "select -set ofx_rf_set @ofx_rf_sr t:$_SDFF_??1_ t:$_SDFFE_??1?_ t:$_SDFFCE_??1?_ %u %u %i",
        f"{RFOLD_LEGAL} -minsrst {n + 1} @ofx_rf_sr",
        "select -set ofx_rf_set @ofx_rf_set @ofx_rf_set %ci1:+[R] w:* %i %co1:+[R] %d",
        "setundef -one -init @ofx_rf_set"]
    if ce:
        cmds += rfold_guard() + [
            "select -set ofx_rf_comb t:$_*_ " + seq + " %d t:CARRY4 %u",
            "select -set ofx_rf_good @ofx_rf_comb %co1 w:* %i",
            "select -set ofx_rf_bad t:* @ofx_rf_comb %d %co1 w:* %i i:* %u",
            "select -set ofx_rf_ce @ofx_rf_good %co1:+[E] t:$_DFFE_* t:$_SDFFE_* t:$_SDFFCE_* %u %u %i "
            "@ofx_rf_bad %co1:+[E] %d @ofx_rf_no %d",
            f"{RFOLD_LEGAL} -mince {n + 1} @ofx_rf_ce"]
    return cmds + ["select -clear"]


def rfold_split(script, cmds):
    """The synthesis script with cmds run right before synth_xilinx's map_ffs step: the one `synth_xilinx ... -run A:B`
    call whose range holds map_ffs is split there."""
    hits = []
    for mm in re.finditer(r"(synth_xilinx -flatten -abc9 -arch xc7 -top \S+) -run (\w*):(\w*)", script):
        a, b = mm.group(2) or "begin", mm.group(3)
        ia, ib = RFOLD_LABELS.index(a), (RFOLD_LABELS.index(b) if b else len(RFOLD_LABELS))
        if ia <= RFOLD_LABELS.index("map_ffs") < ib:
            hits.append(mm)
    if len(hits) != 1:
        raise DefaultsError(f"reset_fold: no single synth_xilinx step range holds map_ffs in the script ({len(hits)})")
    mm = hits[0]
    return (script[:mm.start()] + f"{mm.group(1)} -run {mm.group(2)}:map_ffs; " + "; ".join(cmds)
            + f"; {mm.group(1)} -run map_ffs:{mm.group(3)}" + script[mm.end():])


def nextpnr_args(opts):
    args = []
    if opts["hardblock_timing"]:
        args += ["-o", "hardblock-timing"]
    if opts["dsp_cascade"]:
        args += ["-o", "dsp-cascade-place"]
    if opts.get("carry_di_bypass"):
        args += ["-o", "carry-di-bypass"]
    if opts.get("hold_fix"):
        args += CONFIG["hold_fix_args"]
    return args


def nextpnr_has(binary, needle):
    """Whether this nextpnr knows an option: its name is in the binary. A gate wrapper script
    (OFX_NEXTPNR_BIN=<path> ... exec npwait.sh) is followed to the binary it runs."""
    p = Path(binary)
    for _ in range(3):
        if not p.is_file():
            return False
        if p.stat().st_size < 4096:
            m = re.search(r"OFX_NEXTPNR_BIN=(\S+)", p.read_text(errors="replace"))
            if not m:
                return False
            p = Path(m.group(1).strip("'\""))
            continue
        with open(p, "rb") as f:
            tail = b""
            while True:
                chunk = f.read(1 << 22)
                if not chunk:
                    return False
                if needle in tail + chunk:
                    return True
                tail = chunk[-len(needle):]
    return False


def plan(proj, xdc, toolchain=None):
    tc = Path(toolchain or CONFIG["toolchain"])
    rel = release(tc)
    opts = options(proj.build_opts)
    out = {"release": rel, "options": opts, "synth": None, "nextpnr_args": [], "chipdb": None, "xadc_chipdb": None,
           "tuned_chipdb": None, "placer": None, "notes": []}
    if rel is None:
        out["notes"].append(f"{tc} is not an ofx release install ({CONFIG['release_file']} missing): the release "
                            f"defaults are off and the build is the plain openXC7 flow")
        out["notes"].append(CONFIG["stock_dsp_warning"].format(why="no ofx release install"))
        if opts.get("ctl2d"):
            out["notes"].append("ctl2d: not applied (it works on the release synthesis script)")
        return out
    plugins = tc / CONFIG["plugins"]
    for k, so in CONFIG["default_plugins"].items():
        if opts[k] and k not in (proj.build_opts or {}) and not (plugins / so).exists():
            opts[k] = False
            out["notes"].append(f"{k}: default off, {so} is not in this install (it predates the option; rerun "
                                f"install/install.sh)")
    mark = plugin_marker(plugins, "xilinx_dsp_qor.so", CONFIG["dsp_pipeline_marker"]) if opts["dsp_pipeline"] else "ok"
    if mark != "ok" and "dsp_pipeline" not in (proj.build_opts or {}):
        opts["dsp_pipeline"] = False
        out["notes"].append(f"dsp_pipeline: default off, {plugins / CONFIG['dsp_pipeline_marker']} "
                            f"{'is missing' if mark == 'missing' else 'does not hold the sha256 of xilinx_dsp_qor.so'} "
                            f"(the plugin of this install predates install/patches/yosys 0004-0007; rerun "
                            f"install/install.sh)")
    elif mark != "ok":
        m = plugins / CONFIG["dsp_pipeline_marker"]
        raise DefaultsError(f"[build] dsp_pipeline = true needs the fixed xilinx_dsp_qor plugin (install/patches/yosys "
                            f"0004-0007; " + (f"marker {m} missing" if mark == "missing" else
                                              f"{m} does not hold the sha256 of {plugins / 'xilinx_dsp_qor.so'}") +
                            f"): the plugin of this install miscompiles some multipliers under it, or may. Rerun "
                            f"install/install.sh, or set dsp_pipeline = false")
    gate = mark == "ok" and opts["dsp_pipeline"] and nextpnr_has(plugins / "xilinx_dsp_qor.so",
                                                                  CONFIG["dsp_pipeline_gate_needle"])
    if opts["dsp_pipeline"] and not gate and "dsp_pipeline" not in (proj.build_opts or {}):
        opts["dsp_pipeline"] = False
        out["notes"].append(f"dsp_pipeline: default off, {plugins / 'xilinx_dsp_qor.so'} predates install/patches/yosys "
                            f"0008 (-pipeline-cascade); rerun install/install.sh")
    move_gate = gate and nextpnr_has(plugins / "xilinx_dsp_qor.so", CONFIG["dsp_pipeline_move_needle"])
    if opts["dsp_pipeline"] and gate and not move_gate and "dsp_pipeline" not in (proj.build_opts or {}):
        opts["dsp_pipeline"] = False
        gate = False
        out["notes"].append(f"dsp_pipeline: default off, {plugins / 'xilinx_dsp_qor.so'} predates install/patches/yosys "
                            f"0009 (-pipeline-deep-move); rerun install/install.sh")
    if opts.get("dsp_pipeline_deep_move") and not (opts["dsp_pipeline"] and move_gate):
        raise DefaultsError("[build] dsp_pipeline_deep_move = true needs dsp_pipeline and an xilinx_dsp_qor.so with "
                            "install/patches/yosys 0009 (-pipeline-deep-move); rerun install/install.sh, or remove it")
    if opts.get("dsp_pipeline_cascade") and not (opts["dsp_pipeline"] and gate):
        raise DefaultsError("[build] dsp_pipeline_cascade = true needs dsp_pipeline and an xilinx_dsp_qor.so with "
                            "install/patches/yosys 0008 (-pipeline-cascade); rerun install/install.sh, or remove it")
    so = CONFIG["default_plugins"]["dsp_init"]
    if opts["dsp_init"] and not opts["dsp_pipeline"] and (plugins / so).exists():
        mark = plugin_marker(plugins, so, CONFIG["dsp_init_marker"])
        if mark != "ok":
            out["notes"].append(stale_dsp_init(plugins, mark))
    npnr = tc / CONFIG["nextpnr_bin"]
    for k, needles in CONFIG["default_nextpnr_options"].items():
        needles = needles if isinstance(needles, tuple) else (needles,)
        if opts[k] and k not in (proj.build_opts or {}) and not all(nextpnr_has(npnr, n) for n in needles):
            opts[k] = False
            out["notes"].append(f"{k}: default off, {npnr} predates the option (rerun install/install.sh)")
    if opts["o5_exit"] != "off":
        has_opt = nextpnr_has(npnr, CONFIG["o5_exit_needle"])
        if "o5_exit" not in (proj.build_opts or {}):
            lack = [p for p in CONFIG["o5_exit_patches"] if not any(h.startswith(p) for h in install_patches(tc))]
            if not has_opt or lack or not nextpnr_has(npnr, CONFIG["o5_exit_guard_needle"]):
                opts["o5_exit"] = "off"
                out["notes"].append(f"o5_exit: default off, {npnr} predates -o o5-exit=strict with its capacity "
                                    f"guard (nextpnr patches 0069, 0071, 0072 and 0075; rerun install/install.sh)")
        elif not has_opt:
            raise DefaultsError(f"[build] o5_exit = {opts['o5_exit']!r} needs a nextpnr with -o o5-exit ({npnr} "
                                f"predates it; rerun install/install.sh), or set o5_exit = \"off\"")
    if "hold_fix" not in (proj.build_opts or {}):
        if not re.match(CONFIG["hold_fix_parts"], proj.part):
            out["notes"].append(f"hold_fix: default off on {proj.part} (the hold model is measured for xc7a35t-1 / "
                                f"xc7a50t-1 only)")
        elif not (nextpnr_has(npnr, CONFIG["hold_warn_needle"]) and nextpnr_has(npnr, b"hold-model")):
            out["notes"].append(f"hold_fix: default off, {npnr} predates -o hold-warn (rerun install/install.sh)")
        else:
            opts["hold_fix"] = "warn"
    if opts.get("hold_fix") == "warn" and not nextpnr_has(npnr, CONFIG["hold_warn_needle"]):
        raise DefaultsError(f"[build] hold_fix = \"warn\" needs a nextpnr with -o hold-warn ({npnr} predates it; rerun "
                            f"install/install.sh)")
    for k, needle in CONFIG["optin_nextpnr_options"].items():
        if opts.get(k) and not nextpnr_has(npnr, needle):
            raise DefaultsError(f"[build] {k} = true needs a nextpnr with -o {needle.decode()} ({npnr} predates it; "
                                f"rerun install/install.sh), or set {k} = false")
    if opts.get("hold_fix") and not re.match(CONFIG["hold_fix_parts"], proj.part):
        raise DefaultsError(f"[build] hold_fix = true: the hold model is measured for xc7a35t-1 / xc7a50t-1 only, not "
                            f"{proj.part}; there every hold check would be reported unmodelled and the build fail")
    if opts["crit_bel_repair"] and not opts["crit_replace"]:
        opts["crit_bel_repair"] = False
        if "crit_bel_repair" in (proj.build_opts or {}):
            out["notes"].append("crit_bel_repair: off, it runs only after crit_replace (alone it measured below the "
                                "stack with both)")
    if opts["placer_tuning"]:
        tuned = tc / CONFIG["tuned_chipdb"].format(fabric=proj.device["fabric"])
        if re.match(CONFIG["cal_parts"], proj.part) and tuned.exists():
            out["tuned_chipdb"] = str(tuned)
        else:
            opts["placer_tuning"] = False
            why = (f"{tuned} is not in this install (it predates the option; rerun install/install.sh)"
                   if re.match(CONFIG["cal_parts"], proj.part) else
                   f"tuned for xc7a35t-1 / xc7a50t-1 only (calibrated chipdb), not {proj.part}")
            out["notes"].append(f"placer_tuning: off, {why}")
    if not opts["placer_tuning"]:
        if (proj.build_opts or {}).get("o5_exit", "off") != "off":
            out["notes"].append("o5_exit: not applied, it is passed with placer_tuning only (static placer on a "
                                "calibrated part)")
        opts["o5_exit"] = "off"
    if not opts["dsp_init"] and not opts["dsp_pipeline"]:
        out["notes"].append(CONFIG["stock_dsp_warning"].format(
            why="dsp_init = false" if "dsp_init" in (proj.build_opts or {}) else
            f"dsp_init off ({CONFIG['default_plugins']['dsp_init']} is not in this install)"))
    synth, loads = synth_script(opts, xdc, plugins)
    missing = [str(p) for p in loads if not p.exists()]
    if missing:
        raise DefaultsError(f"yosys plugins missing in the toolchain: {missing}")
    out["synth"] = synth
    try:
        out["plugin_sha256"] = {p.name: file_sha256(p) for p in loads}
    except OSError as e:
        raise DefaultsError(f"yosys plugin unreadable: {e}")
    a = auto_scripts(opts, xdc, plugins)
    out.update({k: a[k] for k in ("synth_fallback", "synth_timing", "synth_gate") if k in a})
    if opts.get("ctl2d"):
        out["ctl2d"] = {"rule": ctl2d.RULE, "model": ctl2d.MODEL}
    out["nextpnr_args"] = nextpnr_args(opts)
    if opts.get("hold_fix") and nextpnr_has(npnr, CONFIG["hold_fix_search_needle"]):
        out["nextpnr_args"] += CONFIG["hold_fix_search_args"]
    if opts.get("hold_strict") and opts.get("hold_fix") is not True:
        raise DefaultsError("[build] hold_strict = true needs hold_fix = true (it sets the failing verdict of the hold "
                            "fix)")
    if opts.get("hold_fix") == "warn":
        out["nextpnr_args"] += CONFIG["hold_warn_args"]
    if opts.get("hold_fix_budget"):
        if not opts.get("hold_fix"):
            raise DefaultsError("[build] hold_fix_budget needs the hold fix (hold_fix unset on a measured part, "
                                "\"warn\" or true)")
        if not nextpnr_has(npnr, CONFIG["hold_budget_needle"]):
            raise DefaultsError(f"[build] hold_fix_budget needs a nextpnr with -o hold-fix-budget ({npnr} predates "
                                f"it; rerun install/install.sh)")
        out["nextpnr_args"] += ["-o", f"hold-fix-budget={opts['hold_fix_budget']:g}"]
    if opts.get("hold_strict") and nextpnr_has(npnr, CONFIG["hold_strict_needle"]):
        out["nextpnr_args"] += CONFIG["hold_strict_args"]
    cal = tc / CONFIG["cal_chipdb"].format(fabric=proj.device["fabric"])
    ofx_db = tc / CONFIG["ofx_chipdb"].format(fabric=proj.device["fabric"])
    if opts["cell_timing"] == "auto" and re.match(CONFIG["cal_parts"], proj.part) and cal.exists():
        out["chipdb"] = str(cal)
    else:
        if opts["cell_timing"] == "auto":
            out["notes"].append(f"no calibrated cell timing for {proj.part} (measured for xc7a35t-1 / xc7a50t-1 only); stub cell timing")
        if ofx_db.exists():
            out["xadc_chipdb"] = str(ofx_db)
    out["placer"] = opts["placer"]
    out["tuning_args"] = tuning_args(opts) if opts["placer_tuning"] else []
    return out


def auto_scripts(opts, xdc, plugins):
    """The scripts synth_depth = "auto" chooses between, as plan() puts them in the plan (and so in the build key) and as
    the helpers that mirror `ofx build` (flow/ofx_netlist.py, dsp_pipeline_check.py, dsp_mul_lockstep.py) use them:
    synth (the first synthesis: depth mapping), synth_fallback (synth_redo's stock mapping), synth_timing and
    synth_gate (the gate that may replace the kept depth netlist: model, its delay constants, count, threshold).
    Without "auto" only synth (synth_fallback None)."""
    out = {"options": opts, "synth": synth_script(opts, xdc, plugins)[0], "synth_fallback": None}
    if opts["synth_depth"] == "auto":
        from . import depth_model
        out["synth_fallback"] = synth_script(dict(opts, synth_depth=False), xdc, plugins)[0] or ""
        out["synth_timing"] = synth_script(dict(opts, synth_depth="timing"), xdc, plugins)[0]
        out["synth_gate"] = {"model": "depth_model.worst_mean", "constants": dict(depth_model.MODEL),
                             "worst": CONFIG["synth_gate_worst"], "ns": CONFIG["synth_gate_ns"]}
    return out


def auto_mapping(p, types, top, first_json, run, recorded=None):
    """synth_depth = "auto" after the first synthesis (p["synth"], netlist first_json with cell types `types`): the
    ONE decision of the final netlist, used by cli.py and the helpers that mirror `ofx build`. Order: synth_redo (the
    stock mapping where there is no block RAM, or DSP48E1 while dsp_pipeline is off), then the gate (the timing
    mapping where the depth mapping is kept, if the depth model gains more than synth_gate_ns).
    run(script, mapping) synthesizes with script into a new JSON (first_json stays) and returns its path.
    recorded: the mapping a record of the caller vouches first_json for (an unchanged build): nothing runs.
    Returns (JSON path of the netlist kept, its script, its mapping or None without "auto", why lines)."""
    if p.get("synth_fallback") is None:
        return first_json, p["synth"], None, []
    scripts = {"stock": p["synth_fallback"], "depth": p["synth"], "timing": p.get("synth_timing")}
    if recorded is not None and scripts.get(recorded) is not None:
        return first_json, scripts[recorded], recorded, [f"synth_depth: auto, the {recorded} mapping (kept before "
                                                         f"in this build directory)"]
    redo, why = synth_redo(p, types)
    if redo is not None:
        return run(redo, "stock"), redo, "stock", [why]
    if not gate_applies(p, types):
        return first_json, p["synth"], "depth", [why]
    tjs = run(p["synth_timing"], "timing")
    keep, gwhy = synth_gate(tjs, first_json, top)
    return (tjs, p["synth_timing"], "timing", [why, gwhy]) if keep else (first_json, p["synth"], "depth", [why, gwhy])


def tuning_args(opts):
    """placer_tuning_args, with the crit_replace key appended to the sa-refine argument when crit_replace is on,
    crit_bel_repair_args appended when crit_bel_repair is on too (never without crit_replace), and crit_reroute_args
    appended when crit_reroute is on."""
    args = list(CONFIG["placer_tuning_args"])
    if opts.get("crit_replace"):
        args = [a + ":" + CONFIG["crit_replace_key"] if a.startswith("sa-refine=") else a for a in args]
        if opts.get("crit_bel_repair"):
            args += CONFIG["crit_bel_repair_args"]
    if opts.get("crit_reroute"):
        args += CONFIG["crit_reroute_args"]
    if opts.get("o5_exit", "off") not in ("off", False, None):
        args += ["-o", CONFIG["o5_exit_arg"].format(mode=opts["o5_exit"])]
    return args


def install_patches(tc):
    """The nextpnr patch file names the install's BUILD-INFO lists (empty without one)."""
    info = Path(tc) / CONFIG["build_info"]
    try:
        return json.loads(info.read_text()).get("nextpnr-patches", "").split() if info.exists() else []
    except (OSError, ValueError):
        return []


def needs_netlist(p):
    return p["placer"] == "auto" or bool(p["xadc_chipdb"]) or p.get("synth_fallback") is not None or "ctl2d" in p


def synth_redo(p, types):
    """synth_depth = "auto" after the yosys stage: (script to synthesize again with, or None; why). The script ""
    is the plain synth_xilinx (build_openxc7.py's default). Kept when the netlist has block RAM (the gain is the LUT
    cone behind the RAM outputs: rv_soc +16.3 %, rv_mul +9.0 %, bram +0.7 %) and no DSP48E1, or DSP48E1 with
    dsp_pipeline (rv_big +7.7 % over dsp_pipeline alone; without it -4.7 %: the unpipelined multiplier stays the
    critical path). Without block RAM nothing measured gains (hft_tick: wide compares on carry chains, the logic
    depth of the worst paths does not change, Fmax -1.8 %), so those netlists keep the stock mapping."""
    if p.get("synth_fallback") is None:
        return None, None
    ram = any(t in types for t in ("RAMB36E1", "RAMB18E1"))
    dsp = "DSP48E1" in types
    if not ram:
        return p["synth_fallback"], "synth_depth: auto, no block RAM in the netlist: synthesized again with the stock LUT mapping"
    if dsp and not p["options"]["dsp_pipeline"]:
        return p["synth_fallback"], ("synth_depth: auto, the netlist has DSP48E1 and dsp_pipeline is off: "
                                     "synthesized again with the stock LUT mapping (dsp_pipeline = true keeps it)")
    return None, "synth_depth: auto, on (block RAM" + (", DSP48E1 with dsp_pipeline)" if dsp else ", no DSP48E1)")


def gate_applies(p, types):
    """synth_depth = "auto": whether the timing mapping competes with the netlist synth_redo kept, i.e. part (1) of the
    gate: "auto" keeps the depth mapping (block RAM, and no DSP48E1 or dsp_pipeline on). Never with an explicit
    synth_depth (no synth_timing in the plan)."""
    return bool(p.get("synth_timing")) and synth_redo(p, types)[0] is None and \
        any(t in types for t in ("RAMB36E1", "RAMB18E1"))


def synth_gate(timing_json, depth_json, top):
    """Part (2) of the gate: (keep the timing netlist, why). Kept when the depth model (depth_model.py) puts the mean
    arrival of the 50 worst endpoints of the timing netlist more than synth_gate_ns earlier than the depth netlist's;
    otherwise the depth netlist (today's) stays, byte for byte."""
    from . import depth_model
    n = CONFIG["synth_gate_worst"]
    try:
        t, d = depth_model.worst_mean(timing_json, top, n), depth_model.worst_mean(depth_json, top, n)
    except Exception as e:
        return False, f"synth_depth: auto, depth model failed ({e}): the depth mapping is kept"
    if t is None or d is None:
        return False, "synth_depth: auto, no register endpoints: the depth mapping is kept"
    keep = t < d - CONFIG["synth_gate_ns"]
    return keep, (f"synth_depth: auto, depth model (mean of the {n} worst endpoints) timing mapping {t:.2f} ns, depth "
                  f"mapping {d:.2f} ns: the " + ("timing" if keep else "depth") + " mapping is kept")


def netlist_info(json_file, top):
    j = json.loads(Path(json_file).read_text())
    cells = j["modules"][top]["cells"]
    return {"cells": len(cells), "types": sorted({c["type"] for c in cells.values()})}


def dfx_dsp_init(toolchain=None):
    """The xilinx_dsp_init plugin flow/build_pr_native.py synthesizes DFX builds with (its CONFIG["dsp_init_plugin"]),
    or None when the toolchain has none: the DFX build then maps multipliers with the stock xilinx_dsp."""
    so = Path(toolchain or CONFIG["toolchain"]) / CONFIG["plugins"] / CONFIG["default_plugins"]["dsp_init"]
    return so if so.exists() else None


def dfx_notes(toolchain=None):
    """Lines `ofx dfx build` prints about its DSP mapping."""
    so = dfx_dsp_init(toolchain)
    if so is None:
        return [CONFIG["stock_dsp_warning"].format(why=f"DFX build without {CONFIG['default_plugins']['dsp_init']}")]
    mark = plugin_marker(so.parent, so.name, CONFIG["dsp_init_marker"])
    return [] if mark == "ok" else [stale_dsp_init(so.parent, mark)]


def dfx_ignored(proj):
    """Lines `ofx dfx build` prints about [build] keys it does not apply."""
    b = proj.build_opts or {}
    return ([CONFIG["dfx_hold_fix_warning"]] if b.get("hold_fix") else
            ["note: the default hold fix (warnings only) is not applied to ofx dfx builds"] if "hold_fix" not in b else
            []) + \
        ([CONFIG["dfx_dsp_pipeline_note"]] if b.get("dsp_pipeline") is True else []) + \
        (["WARNING: [build] ctl2d = true is NOT applied to ofx dfx builds (ofx build only)"] if b.get("ctl2d") else []) + \
        ([f"note: [build] o5_exit = {b['o5_exit']!r} is not applied to ofx dfx builds (ofx build only)"]
         if b.get("o5_exit", "off") != "off" else [])


def dfx_release(proj, toolchain=None):
    """The build_pr_native variant for `ofx dfx` on the release placer stack: (variant, chipdb, None), or
    (None, None, why) when this install or project cannot use it."""
    tc = Path(toolchain or CONFIG["toolchain"])
    if release(tc) is None:
        return None, None, f"{tc} is not an ofx release install ({CONFIG['release_file']} missing)"
    opts = options(proj.build_opts)
    if not opts["placer_tuning"] or opts["placer"] == "heap":
        return None, None, "[build] placer_tuning = false or placer = \"heap\": the release stack is the static placer with placer_tuning"
    if not re.match(CONFIG["cal_parts"], proj.part):
        return None, None, f"the release placer stack is tuned for xc7a35t-1 / xc7a50t-1 only (calibrated chipdb), not {proj.part}"
    tuned = tc / CONFIG["tuned_chipdb"].format(fabric=proj.device["fabric"])
    if not tuned.exists():
        return None, None, f"{tuned} is not in this install (rerun install/install.sh)"
    npnr = tc / CONFIG["nextpnr_bin"]
    if not all(nextpnr_has(npnr, n) for n in CONFIG["default_nextpnr_options"]["placer_tuning"]):
        return None, None, f"{npnr} predates the placer_tuning options (rerun install/install.sh)"
    info = tc / CONFIG["build_info"]
    have = json.loads(info.read_text()).get("nextpnr-patches", "").split() if info.exists() else []
    missing = [p for p in CONFIG["dfx_release_patches"] if not any(h.startswith(p) for h in have)]
    if missing:
        return None, None, f"this install's nextpnr lacks {missing} (rerun install/install.sh)"
    crp_old = not nextpnr_has(npnr, CONFIG["default_nextpnr_options"]["crit_replace"])
    if opts["crit_replace"] and "crit_replace" not in (proj.build_opts or {}) and crp_old:
        opts["crit_replace"] = False
    cbr_old = not nextpnr_has(npnr, CONFIG["default_nextpnr_options"]["crit_bel_repair"])
    if opts["crit_bel_repair"] and "crit_bel_repair" not in (proj.build_opts or {}) and cbr_old:
        opts["crit_bel_repair"] = False
    crr_old = not nextpnr_has(npnr, CONFIG["default_nextpnr_options"]["crit_reroute"])
    if opts["crit_reroute"] and "crit_reroute" not in (proj.build_opts or {}) and crr_old:
        opts["crit_reroute"] = False
    args = CONFIG["dfx_release_args"] + ["--placer", "static"] + nextpnr_args(dict(opts, hold_fix=False)) + \
        tuning_args(dict(opts, o5_exit="off"))
    return {"nextpnr": str(npnr), "contain_routing": True, "args": args}, str(tuned), None


def dfx_auto(proj, mode, toolchain=None):
    """[dfx] stack = "auto": (True, why) when this project builds on the release stack, (False, why) otherwise."""
    if mode not in CONFIG["dfx_auto_modes"]:
        return False, f"partpins = {mode!r} is not measured on the release stack"
    try:
        vdef, _, why = dfx_release(proj, toolchain)
    except DefaultsError as e:
        return False, str(e)
    if vdef is None:
        return False, why
    if not nextpnr_has(vdef["nextpnr"], CONFIG["dfx_auto_needs"]):
        return False, f"{vdef['nextpnr']} predates the cal2 timer (patch 0045; rerun install/install.sh)"
    return True, "the release placer stack is available"


def placer_args(p, cells=None):
    choice = p["placer"]
    if choice == "auto":
        limit = CONFIG["static_max_cells"]
        if limit is None:
            return ["--placer", "static"], "placer: static (auto: static at every size)"
        if cells is None:
            return None, "placer: auto (static up to %d cells, else heap; decided after synthesis)" % limit
        choice = "static" if cells <= limit else "heap"
        why = f"placer: {choice} ({cells} cells, static up to {limit})"
    else:
        why = f"placer: {choice} (set in [build])"
    return (["--placer", "static"] if choice == "static" else []), why


def chipdb_choice(p, types=None):
    if p["chipdb"]:
        return p["chipdb"], f"chipdb: {p['chipdb']} (calibrated cell timing)"
    if not p["xadc_chipdb"]:
        return None, "chipdb: the default one"
    if types is None:
        return None, "chipdb: the default one, or the XADC one if the netlist has an XADC (decided after synthesis)"
    if CONFIG["xadc_cell"] in types:
        return p["xadc_chipdb"], f"chipdb: {p['xadc_chipdb']} (the netlist has an XADC)"
    return None, "chipdb: the default one (no XADC in the netlist)"


def decide(p, net=None):
    pargs, pwhy = placer_args(p, net["cells"] if net else None)
    if p.get("tuned_chipdb") and pargs == ["--placer", "static"]:
        targs = p.get("tuning_args") or CONFIG["placer_tuning_args"]
        return {"nextpnr_args": pargs + targs, "chipdb": p["tuned_chipdb"],
                "why": [pwhy + "; placer_tuning: " + " ".join(targs),
                        f"chipdb: {p['tuned_chipdb']} (placer_tuning: cell + route calibration, LUT A6 pins)"]}
    chipdb, cwhy = chipdb_choice(p, net["types"] if net else None)
    if p.get("tuned_chipdb"):
        pwhy += "; placer_tuning: not applied (static placer only)"
    return {"nextpnr_args": pargs or [], "chipdb": chipdb, "why": [pwhy, cwhy]}
