import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qor_bench
import synth_timing
import synth_timing_noop
from build_openxc7 import tool

ROOT = qor_bench.ROOT

CONFIG = {
    "out": ROOT / "build" / "qor" / "synx" / "equiv",
    "dry_run": True,
    "ulimit_kb": 6_000_000,
    "timeout_s": 3600,
    "pdr_s": 300,
    "regcorr_cex": False,
    "seq": 8,
    "hard": ["RAMB36E1", "RAMB18E1", "RAM32M", "RAM64M", "RAM32X1D", "RAM64X1D", "RAM128X1D", "RAM256X1S", "RAM32X1S",
             "RAM64X1S", "RAM128X1S", "ICAPE2", "DSP48E1", "IDELAYE2", "ODELAYE2", "ISERDESE2",
             "OSERDESE2", "IDELAYCTRL", "MMCME2_ADV", "PLLE2_ADV", "BUFGCTRL", "IOBUF", "OBUFT",
             "IBUFDS", "OBUFDS", "IOBUFDS", "IOBUFDS_INTERMDISABLE", "IOBUF_INTERMDISABLE", "STARTUPE2", "DNA_PORT", "XADC"],
    "hw_init": {"FDRE": "0", "FDCE": "0", "FDSE": "1", "FDPE": "1"},
    "flat": ["LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "INV", "CARRY4", "MUXF7", "MUXF8", "FDRE", "FDSE", "FDCE", "FDPE", "BUFG",
             "SRL16E", "SRLC32E", "IBUF", "OBUF"],
    "sim_script": ROOT / "flow" / "qor_area_sim.sh",
    "sim_designs": ["rv_soc", "rv_mul", "rv_big"],
    "sim_nvec": 11,
}


def run(cmd, log, cwd=ROOT):
    shell = f"ulimit -v {CONFIG['ulimit_kb']}; exec " + " ".join(synth_timing._q(c) for c in cmd)
    with open(log, "w") as f:
        try:
            return subprocess.run(["bash", "-c", shell], stdout=f, stderr=subprocess.STDOUT, cwd=cwd,
                                  timeout=CONFIG["timeout_s"]).returncode
        except subprocess.TimeoutExpired:
            return "timeout"


def hw_init(js, dst, public=()):
    """INIT of every flip-flop without one = the device power-up value; cells of the types in `public` get public
    names (expose -evert leaves cells with internal $-names alone): "$x" -> "pub$x", the same on both sides"""
    j = json.loads(Path(js).read_text())
    n = 0
    for m in j["modules"].values():
        if public and "cells" in m:
            m["cells"] = {("pub" + k if c["type"] in public and k.startswith("$") else k): c for k, c in m["cells"].items()}
        for c in m.get("cells", {}).values():
            if c["type"] in public:
                c["hide_name"] = 0
            v = CONFIG["hw_init"].get(c["type"])
            if v is None:
                continue
            init = c.get("parameters", {}).get("INIT")
            if init is None or set(str(init)) <= {"x", "X"}:
                c.setdefault("parameters", {})["INIT"] = v
                n += 1
    dst.write_text(json.dumps(j))
    return n


def prep_side(js, side, out, cut_extra=()):
    """yosys JSON -> RTLIL module named `side`: hard cells (and the cell types in cut_extra) cut at their ports,
    the rest mapped to its cells_sim model, every flip-flop with its INIT or the device power-up value"""
    il = out / f"{side}.il"
    if il.exists():
        return il
    other = sorted({c["type"] for c in _top(json.loads(Path(js).read_text())).get("cells", {}).values()
                    if not c["type"].startswith("$")} - set(CONFIG["flat"]) - set(CONFIG["hard"]) - set(cut_extra))
    cut = CONFIG["hard"] + list(cut_extra) + other
    hard = " ".join(f"t:{t}" for t in cut)
    flat = " ".join(f"t:{t}" for t in CONFIG["flat"] if t not in cut_extra)
    js_hw = out / f"{side}.hw.json"
    n = hw_init(js, js_hw, set(cut))
    (out / f"{side}.hw_init.txt").write_text(f"{n} flip-flops without INIT given the device power-up value\n")
    js = js_hw
    ys = (f"read_json {js}; hierarchy -auto-top; rename -top {side}; select -set hard {hard}; expose -evert @hard; select -clear; "
          f"read_verilog -lib +/xilinx/cells_xtra.v; techmap -autoproc -map +/xilinx/cells_sim.v {flat}; "
          f"proc; opt_clean; select {side}; write_rtlil -selected {il}")
    rc = run([tool("yosys"), "-p", ys], out / f"{side}.prep.log")
    if rc != 0:
        sys.exit(f"prep {side} failed: {out / (side + '.prep.log')}")
    return il


def check_struct(out, gold, gate):
    """yosys equiv_make / equiv_simple / equiv_induct on name-matched signals. Not a power-up proof: equiv_induct
    has no base case (it shows the sides cannot diverge after agreeing for `seq` cycles; the initial values are
    not compared), so a flipped INIT passes. For a proof from power-up use check_seq or check_regcorr."""
    log = out / "struct.log"
    if not log.exists() or "Equivalence" not in log.read_text(errors="replace"):
        ys = (f"read_rtlil {gold}; read_rtlil {gate}; async2sync; equiv_make gold gate equiv; hierarchy -top equiv; "
              f"equiv_struct; equiv_simple -seq {CONFIG['seq']}; equiv_induct -seq {CONFIG['seq']}; equiv_status")
        run([tool("yosys"), "-p", ys], log)
    t = log.read_text(errors="replace")
    m = re.search(r"Found (\d+) \$equiv cells.*?Of those cells (\d+) are proven and (\d+) are unproven", t, re.S)
    ok = "Equivalence successfully proven" in t
    return {"proven": ok, "equiv_cells": int(m.group(1)) if m else None, "unproven": int(m.group(3)) if m else None,
            "log": str(log.relative_to(ROOT))}


def _rel(p):
    p = Path(p)
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def _top(j):
    def is_top(m):
        v = str(m.get("attributes", {}).get("top", "0"))
        try:
            return int(v, 2) != 0 if set(v) <= {"0", "1"} else int(v) != 0
        except ValueError:
            return False
    mods = j["modules"]
    tops = [m for m in mods.values() if is_top(m)]
    return tops[0] if tops else next(iter(mods.values()))


def _hw_json(il):
    """prep_side's {side}.hw.json next to its {side}.il (the netlist after hw_init, before the hard cells are cut)"""
    p = Path(il)
    return p.with_name(p.name[:-3] + ".hw.json") if p.name.endswith(".il") else None


def netlist_facts(js, cut_extra=()):
    """What the AIGER miter cannot see in one prepared side: the cut cells (type + parameters, by name), every bit
    the miter ties to 0 (setundef -zero: x / z on connections of modelled cells, of cut cells and on outputs; x in the
    INIT of a modelled cell), and the flip-flop clocks (the miter has one implicit clock)."""
    j = json.loads(Path(js).read_text())
    m = _top(j)
    flat = set(CONFIG["flat"]) - set(cut_extra)
    ffs = set(CONFIG["hw_init"]) | {"SRL16E", "SRLC32E"}
    drv = {}
    for n, c in m.get("cells", {}).items():
        for p, bits in c.get("connections", {}).items():
            if c.get("port_directions", {}).get(p) == "output":
                for b in bits:
                    drv[b] = (n, c)
    names = {}
    for n, w in m.get("netnames", {}).items():
        for b in w.get("bits", []):
            if not isinstance(b, str) and (b not in names or w.get("hide_name")):
                names.setdefault(b, n)
    for n, pt in m.get("ports", {}).items():
        for i, b in enumerate(pt.get("bits", [])):
            if not isinstance(b, str):
                names[b] = n if len(pt["bits"]) == 1 else f"{n}[{i}]"
    cut, xconn, xinit, clocks, inverted = {}, [], [], {}, 0
    for n, c in sorted(m.get("cells", {}).items()):
        t = c["type"]
        if t.startswith("$"):
            continue
        dirs = c.get("port_directions", {})
        for p, bits in c.get("connections", {}).items():
            if dirs.get(p) != "output" and any(b in ("x", "z") for b in bits):
                xconn.append(f"{n}.{p} ({t})")
        if t not in flat:
            cut[n] = {"type": t, "parameters": c.get("parameters", {})}
            continue
        init = str(c.get("parameters", {}).get("INIT", ""))
        if set(init) & {"x", "X", "z", "Z"}:
            xinit.append(f"{n} ({t})")
        if t in ffs:
            for b in c.get("connections", {}).get("C" if t.startswith("FD") else "CLK", []):
                root = b
                for _ in range(4):
                    d = drv.get(root)
                    if not d or d[1]["type"] not in ("BUFG", "IBUF"):
                        break
                    root = d[1]["connections"]["I"][0]
                key = names.get(root, str(root))
                clocks[key] = clocks.get(key, 0) + 1
            if str(c.get("parameters", {}).get("IS_C_INVERTED", c.get("parameters", {}).get("IS_CLK_INVERTED", "0"))).strip("0"):
                inverted += 1
    for n, pt in m.get("ports", {}).items():
        if pt.get("direction") in ("output", "inout") and any(b in ("x", "z") for b in pt.get("bits", [])):
            xconn.append(f"port {n}")
    return {"cut": cut, "x_conn": xconn, "x_init": xinit, "clocks": clocks, "clk_inverted": inverted}


def compare_cut(fg, fh):
    """Cut cells must be the same cells on both sides: same names (the miter matches their ports by name), same type,
    same parameters (block RAM contents, INIT_A / SRVAL, output registers, widths: none of that reaches the miter)."""
    diff = []
    for n in sorted(set(fg) | set(fh)):
        a, b = fg.get(n), fh.get(n)
        if a is None or b is None:
            diff.append(f"{n}: only in {'gate' if a is None else 'gold'}")
        elif a["type"] != b["type"]:
            diff.append(f"{n}: type {a['type']} vs {b['type']}")
        else:
            for k in sorted(set(a["parameters"]) | set(b["parameters"])):
                va, vb = str(a["parameters"].get(k)), str(b["parameters"].get(k))
                if va != vb:
                    if len(va) > 40 and len(va) == len(vb):
                        nb = sum(x != y for x, y in zip(va, vb))
                        diff.append(f"{n}: {k} differs in {nb} of {len(va)} bits")
                    else:
                        diff.append(f"{n}: {k} {va} vs {vb}")
    return diff


def miter_aig(out, gold, gate, tag, unsound_ignore_gold_zero=False):
    """The sequential miter as AIGER, every output compared in every cycle from the power-up state. Returns (aig,
    error). The command is stored next to the AIGER; a cached AIGER is used only when it was made by this command."""
    out, gold, gate = Path(out).resolve(), Path(gold).resolve(), Path(gate).resolve()
    aig, cmdf = out / f"miter_{tag}.aig", out / f"miter_{tag}.cmd"
    flag = " -ignore_gold_x" if unsound_ignore_gold_zero else ""
    gm, hm = Path(gold).stem, Path(gate).stem
    ys = (f"read_rtlil {gold}; read_rtlil {gate}; async2sync; miter -equiv -flatten{flag} {gm} {hm} miter; "
          f"hierarchy -top miter; flatten; opt_clean; dffunmap; simplemap; opt_clean; zinit; setundef -zero; aigmap; "
          f"write_aiger -zinit -map {out / f'miter_{tag}.map'} {aig}")
    same = cmdf.exists() and cmdf.read_text() == ys
    if aig.exists() and same:
        return aig, None
    if not same:
        for f in [*out.glob(f"seq_{tag}*.log"), *out.glob(f"bmc_{tag}_*.log"), *out.glob(f"sim_{tag}_*.log"), *out.glob("cex_*.log")]:
            f.unlink()
    aig.unlink(missing_ok=True)
    rc = run([tool("yosys"), "-p", ys], out / f"miter_{tag}.log")
    if rc != 0 or not aig.exists():
        return None, f"miter failed ({out / f'miter_{tag}.log'})"
    cmdf.write_text(ys)
    return aig, None


def abc_verdict(t):
    """(proven, failed, cex frame) from ABC's dprove / bmc3 / sim3 output; dprove prints UNSATISFIABLE /
    SATISFIABLE instead of "Networks are ..." when the miter is combinational after its first reductions"""
    ok = bool(re.search(r"Networks are equivalent|Property proved|^UNSATISFIABLE", t, re.M))
    bad = bool(re.search(r"Networks are not equivalent|NOT EQUIVALENT|was asserted in frame|^SATISFIABLE", t,
                         re.I | re.M)) and not ok
    m = re.search(r"was asserted in frame (\d+)", t)
    return ok, bad, (int(m.group(1)) if m else None)


def check_seq(out, gold, gate, UNSOUND_ignore_gold_zero=False):
    """Sequential equivalence from power-up, for every cycle (ABC dprove on the miter of the two prepared sides).

    Strict (default): every flip-flop starts at a defined value on both sides (the netlist INIT, else hw_init's device
    power-up value: on a 7-series FPGA every flip-flop is loaded from INIT by the configuration's GSR, so there is no
    unknown register state to leave free), and every output plus every input pin of a cut hard cell is compared in
    every cycle, with no exception for x. Hard-cell outputs are free inputs shared by both sides (an
    over-approximation: equal inputs in every cycle + equal parameters = equal behaviour), so the cut cells must match
    by name, type and parameters (checked here; the AIGER does not carry them). Bits that are still x after hw_init
    (x / z on cell inputs or outputs) are tied to 0 on both sides; they are counted in the result.

    UNSOUND_ignore_gold_zero=True is the pre-2026-11-11 check (`miter -ignore_gold_x` + `setundef -zero`): it ignores
    every cycle in which a gold output is 0, so it misses each mismatch with gold 0 / gate 1. For comparisons only.
    """
    out = Path(out).resolve()
    tag = "UNSOUND_ignore_gold_zero" if UNSOUND_ignore_gold_zero else "strict"
    res = {"mode": tag, "proven": False, "failed": False}
    gj, hj = _hw_json(gold), _hw_json(gate)
    if gj and hj and gj.exists() and hj.exists():
        fg, fh = netlist_facts(gj), netlist_facts(hj)
        res["cut_cells"] = len(fg["cut"])
        res["cut_diff"] = compare_cut(fg["cut"], fh["cut"])
        res["x_tied_zero"] = {"gold": fg["x_conn"][:20], "gate": fh["x_conn"][:20],
                              "n": [len(fg["x_conn"]), len(fh["x_conn"])]}
        res["x_init"] = [len(fg["x_init"]), len(fh["x_init"])]
        res["clocks"] = {"gold": fg["clocks"], "gate": fh["clocks"]}
        res["clk_inverted"] = [fg["clk_inverted"], fh["clk_inverted"]]
        if len(fg["clocks"]) > 1 or len(fh["clocks"]) > 1 or fg["clk_inverted"] or fh["clk_inverted"]:
            res["caveat_clock"] = ("more than one flip-flop clock (or an inverted one): the miter treats every clock as "
                                   "one; a register moved to another clock domain would not be seen")
    else:
        res["cut_diff"] = None
    aig, err = miter_aig(out, gold, gate, tag, UNSOUND_ignore_gold_zero)
    if err:
        res["error"] = err
        return res
    log = out / f"seq_{tag}.log"
    if not log.exists() or not re.search(r"Networks are|was asserted|SATISFIABLE", log.read_text(errors="replace")):
        rc = run([tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats; dprove -v"], log, cwd=out)
        if rc == "timeout":
            res["timeout"] = True
    t = log.read_text(errors="replace")
    ok, bad, frame = abc_verdict(t)
    if not ok and not bad and CONFIG["pdr_s"]:
        plog = out / f"seq_{tag}_pdr.log"
        if not plog.exists() or not re.search(r"Property proved|was asserted|Reached", plog.read_text(errors="replace")):
            run([tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats; pdr -T {CONFIG['pdr_s']}"], plog, cwd=out)
        ok, bad, frame = abc_verdict(plog.read_text(errors="replace"))
        res["pdr_log"] = _rel(plog)
    res.update({"dprove_equivalent": ok, "failed": bad or bool(res.get("cut_diff")), "cex_frame": frame,
                "undecided": not ok and not bad, "log": _rel(log)})
    res["proven"] = ok and res["cut_diff"] == []
    if bad and not UNSOUND_ignore_gold_zero:
        res["cex"] = diagnose(out, gold, gate, frame)
    return res


REG_TYPES = ["FDRE", "FDSE", "FDCE", "FDPE", "SRL16E", "SRLC32E"]
FF_PINS = {"FDRE": ("R", 0), "FDSE": ("S", 1), "FDCE": ("CLR", 0), "FDPE": ("PRE", 1)}


def nextstate_json(js, dst):
    """Every FDRE / FDSE / FDCE / FDPE of the top module replaced by its next-state function: the Q net driven by a new
    input port rcq_<cell>, a LUT4 computing reset ? value : CE ? D : Q (with the cell's IS_*_INVERTED) on a new output
    port rcn_<cell>, and the clock net on a new output port rcc_<cell>. The asynchronous CLR / PRE are taken as
    synchronous, as async2sync does in check_seq. Returns the number of flip-flops replaced."""
    j = json.loads(Path(js).read_text())
    m = _top(j)
    nxt = 1 + max([b for c in m.get("cells", {}).values() for bb in c.get("connections", {}).values() for b in bb
                   if not isinstance(b, str)] + [b for p in m.get("ports", {}).values() for b in p.get("bits", [])
                                                 if not isinstance(b, str)] + [1])
    n = 0
    for name in sorted(m.get("cells", {})):
        c = m["cells"][name]
        if c["type"] not in FF_PINS:
            continue
        rpin, rval = FF_PINS[c["type"]]
        p, con = c.get("parameters", {}), c["connections"]
        inv = lambda k: str(p.get(k, "0")).strip("0") != ""
        inv_d, inv_r = inv("IS_D_INVERTED"), inv(f"IS_{rpin}_INVERTED")
        bits = ""
        for idx in range(15, -1, -1):
            d, ce, r, q = idx & 1, (idx >> 1) & 1, (idx >> 2) & 1, (idx >> 3) & 1
            d ^= inv_d
            r ^= inv_r
            bits += str(rval if r else (d if ce else q))
        safe = re.sub(r"[^A-Za-z0-9_]", "_", name)
        q = con["Q"]
        m["ports"][f"rcq_{safe}"] = {"direction": "input", "bits": q}
        m["ports"][f"rcn_{safe}"] = {"direction": "output", "bits": [nxt]}
        m["ports"][f"rcc_{safe}"] = {"direction": "output", "bits": con["C"]}
        m["cells"][f"rcl_{safe}"] = {"hide_name": 0, "type": "LUT4", "parameters": {"INIT": bits}, "attributes": {},
                                     "port_directions": {"I0": "input", "I1": "input", "I2": "input", "I3": "input", "O": "output"},
                                     "connections": {"I0": con["D"], "I1": con["CE"], "I2": con[rpin], "I3": q, "O": [nxt]}}
        del m["cells"][name]
        nxt += 1
        n += 1
    Path(dst).write_text(json.dumps(j))
    return n


def check_regcorr(out, gold_js, gate_js):
    """Unbounded sequential equivalence for two netlists with the same flip-flops (synthesis variants that only remap
    the logic between them, e.g. synth_depth). Each flip-flop is replaced by its next-state function (nextstate_json:
    its Q a free input shared by name, reset ? value : CE ? D : Q and its clock net compared outputs); SRLs and hard
    cells are cut at their pins. The flip-flops must be the same cells by name, type and parameters (INIT incl.
    hw_init's power-up value, pin inversions). The combinational miter then shows: for every state and input, equal
    outputs, equal next states, equal clocks and equal SRL / hard-cell inputs; with equal initial states that gives
    equal outputs in every cycle from power-up, by induction over the cycles. A flip-flop set that differs (retiming,
    merged or duplicated flip-flops) is reported as not applicable; a mismatch for some state is inconclusive (the
    state may be unreachable); use check_seq for both."""
    out = Path(out).resolve()
    res = {"mode": "regcorr", "proven": False, "failed": False}
    srl = [t for t in REG_TYPES if t not in FF_PINS]
    sides = {}
    for side, js in (("gold_ns", gold_js), ("gate_ns", gate_js)):
        src = out / f"{side}.src.json"
        if not src.exists():
            hw_init(js, src)
        ns = out / f"{side}.ns.json"
        if not ns.exists():
            nextstate_json(src, ns)
        sides[side] = (src, prep_side(ns, side, out, srl))
    g, h = sides["gold_ns"][1], sides["gate_ns"][1]
    fg, fh = netlist_facts(sides["gold_ns"][0], REG_TYPES), netlist_facts(sides["gate_ns"][0], REG_TYPES)
    regs = lambda f: {k for k, v in f["cut"].items() if v["type"] in REG_TYPES}
    res["registers"] = [len(regs(fg)), len(regs(fh))]
    res["cut_cells"] = len(fg["cut"])
    res["cut_diff"] = compare_cut(fg["cut"], fh["cut"])
    res["x_tied_zero"] = {"gold": fg["x_conn"][:20], "gate": fh["x_conn"][:20], "n": [len(fg["x_conn"]), len(fh["x_conn"])]}
    if regs(fg) != regs(fh):
        res["not_applicable"] = f"register sets differ ({len(regs(fg) - regs(fh))} only in gold, {len(regs(fh) - regs(fg))} only in gate)"
        return res
    if res["cut_diff"]:
        res["failed"] = True
        return res
    aig, err = miter_aig(out, g, h, "regcorr")
    if err:
        res["error"] = err
        return res
    log = out / "seq_regcorr.log"
    if not log.exists() or not re.search(r"Networks are|was asserted|SATISFIABLE", log.read_text(errors="replace")):
        st = out / "seq_regcorr.stats"
        run([tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats"], st, cwd=out)
        nlat = re.search(r"lat\s*=\s*(\d+)", st.read_text(errors="replace"))
        cmd = "&get -n; &cec -m -v" if nlat and nlat.group(1) == "0" else "dprove -v"
        if run([tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats; {cmd}"], log, cwd=out) == "timeout":
            res["timeout"] = True
    t = log.read_text(errors="replace")
    lat = re.search(r"lat\s*=\s*(\d+)", t)
    ok, bad, frame = abc_verdict(t)
    res.update({"latches_left": int(lat.group(1)) if lat else None, "dprove_equivalent": ok,
                "mismatch_some_state": bad, "undecided": not ok and not bad, "proven": ok, "log": _rel(log)})
    if bad:
        res["inconclusive"] = "register inputs or outputs differ for some register state (maybe unreachable): use check_seq"
        if CONFIG["regcorr_cex"]:
            res["cex_any_state"] = diagnose(out, g, h, frame or 0)
    return res


LATCH_TYPES = ("LDCE", "LDPE")
ASYNC_FF = ("FDCE", "FDPE")


def _public_bit_names(m):
    names = {}
    for n, w in m.get("netnames", {}).items():
        if w.get("hide_name") or n.startswith("$"):
            continue
        for i, b in enumerate(w.get("bits", [])):
            if not isinstance(b, str):
                names.setdefault(b, set()).add(f"{n}[{i}]" if len(w["bits"]) > 1 else n)
    return names


def pair_by_q_name(mg, mh, types):
    """Cells of `types` paired across two modules by the public name of their Q net: 1-to-1 only, same type and same
    parameters (so the same INIT). Returns [(gold cell, gate cell, shared name)]."""
    ng, nh = _public_bit_names(mg), _public_bit_names(mh)

    def index(m, names):
        by = {}
        for c, cell in m["cells"].items():
            if cell["type"] in types:
                for nm in names.get(cell["connections"]["Q"][0], ()):
                    by.setdefault(nm, set()).add(c)
        return by
    bg, bh = index(mg, ng), index(mh, nh)
    pairs, used = [], set()
    for c, cell in sorted(mg["cells"].items()):
        if cell["type"] not in types:
            continue
        nms = ng.get(cell["connections"]["Q"][0], set())
        cand = set().union(*[bh.get(n, set()) for n in nms]) if nms else set()
        if len(cand) != 1:
            continue
        h = next(iter(cand))
        hc = mh["cells"][h]
        hn = nh.get(hc["connections"]["Q"][0], set())
        back = set().union(*[bg.get(n, set()) for n in hn])
        if back != {c} or h in used or hc["type"] != cell["type"] or hc.get("parameters", {}) != cell.get("parameters", {}):
            continue
        used.add(h)
        pairs.append((c, h, sorted(nms & hn)[0]))
    return pairs


def _cut_ff_pairs(m, cells):
    """the flip-flops `cells` (name -> key) replaced by nextstate_json's LUT4 next-state function, with the ports
    rcq_<key> (Q, input), rcn_<key> (next state, output) and rcc_<key> (clock net, output)"""
    nxt = 1 + max([b for c in m["cells"].values() for bb in c.get("connections", {}).values() for b in bb
                   if not isinstance(b, str)] + [b for p in m["ports"].values() for b in p.get("bits", [])
                                                 if not isinstance(b, str)] + [1])
    for name, key in cells.items():
        c = m["cells"][name]
        rpin, rval = FF_PINS[c["type"]]
        p, con = c.get("parameters", {}), c["connections"]
        inv = lambda k: str(p.get(k, "0")).strip("0") != ""
        inv_d, inv_r = inv("IS_D_INVERTED"), inv(f"IS_{rpin}_INVERTED")
        bits = ""
        for idx in range(15, -1, -1):
            d, ce, r, q = idx & 1, (idx >> 1) & 1, (idx >> 2) & 1, (idx >> 3) & 1
            d ^= inv_d
            r ^= inv_r
            bits += str(rval if r else (d if ce else q))
        q = con["Q"]
        m["ports"][f"rcq_{key}"] = {"direction": "input", "bits": q}
        m["ports"][f"rcn_{key}"] = {"direction": "output", "bits": [nxt]}
        m["ports"][f"rcc_{key}"] = {"direction": "output", "bits": con["C"]}
        m["cells"][f"rcl_{key}"] = {"hide_name": 0, "type": "LUT4", "parameters": {"INIT": bits}, "attributes": {},
                                    "port_directions": {"I0": "input", "I1": "input", "I2": "input", "I3": "input",
                                                        "O": "output"},
                                    "connections": {"I0": con["D"], "I1": con["CE"], "I2": con[rpin], "I3": q, "O": [nxt]}}
        del m["cells"][name]
        nxt += 1


def clock_roots(m):
    """({clock net name: users}, [cells with an inverted clock]) over every flip-flop and every DSP48E1 that has a
    register, the clock net followed back through BUFG / IBUF"""
    drv = {}
    for c in m["cells"].values():
        for p, bb in c.get("connections", {}).items():
            if c.get("port_directions", {}).get(p) == "output":
                for b in bb:
                    drv[b] = c
    names = _public_bit_names(m)
    regs = ("AREG", "BREG", "ACASCREG", "BCASCREG", "CREG", "DREG", "ADREG", "MREG", "PREG", "OPMODEREG", "ALUMODEREG",
            "INMODEREG", "CARRYINREG", "CARRYINSELREG")
    out, inv = {}, []
    for n, c in m["cells"].items():
        pin = "C" if c["type"] in FF_PINS else "CLK" if c["type"] == "DSP48E1" else None
        if not pin or (c["type"] == "DSP48E1" and not any(str(c["parameters"].get(k, "0")).strip("0") for k in regs)):
            continue
        b = c["connections"][pin][0]
        for _ in range(4):
            d = drv.get(b)
            if not d or d["type"] not in ("BUFG", "IBUF"):
                break
            b = d["connections"]["I"][0]
        k = ",".join(sorted(names.get(b, {str(b)})))
        out[k] = out.get(k, 0) + 1
        p = c.get("parameters", {})
        if str(p.get("IS_C_INVERTED", p.get("IS_CLK_INVERTED", "0"))).strip("0"):
            inv.append(n)
    return out, inv


def lower_words(il):
    """the word-level cells of a prepared side (the DSP48E1 model's $mul) lowered to gates, written to lowered/<name>
    next to it with its hw files (the AIGER writer has no $mul)"""
    il = Path(il)
    if "$mul" not in il.read_text(errors="replace"):
        return il
    dst = il.parent / "lowered" / il.name
    if not dst.exists():
        dst.parent.mkdir(exist_ok=True)
        if run([tool("yosys"), "-p", f"read_rtlil {il}; techmap; opt_clean; write_rtlil {dst}"],
               il.parent / f"{il.stem}.lower.log") != 0:
            sys.exit(f"lowering {il} failed")
        for f in il.parent.glob(f"{il.stem}.hw*"):
            (dst.parent / f.name).write_bytes(f.read_bytes())
    return dst


def check_pcorr(out, gold_js, gate_js, model=("DSP48E1",)):
    """Unbounded sequential equivalence from power-up for two netlists that share most but not all flip-flops (a
    synthesis option that moves registers into DSP48E1 stages: dsp_pipeline): partial register correspondence on the
    strict miter of check_seq.

    Flip-flops are paired by the public name of their Q net (pair_by_q_name: 1-to-1, same type and parameters after
    hw_init, so equal power-up values); each pair is replaced on BOTH sides by its next-state function (Q a free input
    shared by name, next state and clock net compared outputs, as in check_regcorr). Every other flip-flop and the
    registers of the cell types in `model` (cells_sim.v models, power-up 0, word-level cells lowered) stay state.
    Latches (cut cells) are paired by Q name the same way and get one name on both sides. check_seq then compares every
    output, every cut-cell input, every paired next state and clock in every cycle from power-up (ABC dprove, pdr).

    Sound: the miter over-approximates the paired registers (any value in any cycle, the same on both sides); a proof
    gives equal outputs and equal paired next states for every input sequence, and since the paired registers start
    equal they stay equal in the real circuits, by induction over the cycles. A mismatch may be spurious (a paired-value
    sequence the circuits never make): "failed" is not a counterexample of the designs. One implicit clock: "proven"
    also needs a single, non-inverted clock on both sides (clock_roots). Synchronous flip-flops only: a netlist with
    FDCE / FDPE is refused ("refused", never proven)."""
    out = Path(out).resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    res = {"mode": "pcorr", "proven": False, "failed": False}
    sides = {}
    for side, js in (("gold", gold_js), ("gate", gate_js)):
        src = out / f"{side}.src.json"
        hw_init(js, src)
        j = json.loads(src.read_text())
        sides[side] = (j, _top(j))
    mg, mh = sides["gold"][1], sides["gate"][1]
    ck = {s: clock_roots(sides[s][1]) for s in sides}
    res["clocks"] = {s: ck[s][0] for s in sides}
    res["inverted_clocks"] = [len(ck[s][1]) for s in sides]
    res["one_clock"] = (len(ck["gold"][0]) == 1 and ck["gold"][0].keys() == ck["gate"][0].keys() and
                        not ck["gold"][1] and not ck["gate"][1])
    asyn = [sum(1 for c in m["cells"].values() if c["type"] in ASYNC_FF) for m in (mg, mh)]
    if any(asyn):
        res["refused"] = f"asynchronous flip-flops (FDCE / FDPE: gold {asyn[0]}, gate {asyn[1]}): not modelled"
        return res
    pairs = pair_by_q_name(mg, mh, tuple(FF_PINS))
    keys = {"gold": {}, "gate": {}}
    for i, (g, h, nm) in enumerate(pairs):
        k = f"p{i}_" + re.sub(r"[^A-Za-z0-9_]", "_", nm)[-60:]
        keys["gold"][g], keys["gate"][h] = k, k
    lpairs = pair_by_q_name(mg, mh, LATCH_TYPES)
    for i, (g, h, nm) in enumerate(lpairs):
        new = f"lat{i}_" + re.sub(r"[^A-Za-z0-9_]", "_", nm)[-60:]
        for m, old in ((mg, g), (mh, h)):
            m["cells"][new] = m["cells"].pop(old)
            m["cells"][new]["hide_name"] = 0
    count = lambda m, t: sum(1 for c in m["cells"].values() if c["type"] in t)
    res["flipflops"] = [count(mg, FF_PINS), count(mh, FF_PINS)]
    res["paired"] = len(pairs)
    res["latches"] = [count(mg, LATCH_TYPES), count(mh, LATCH_TYPES)]
    res["latches_paired"] = len(lpairs)
    for side in ("gold", "gate"):
        j, m = sides[side]
        _cut_ff_pairs(m, keys[side])
        (out / f"{side}.pc.json").write_text(json.dumps(j))
    hard, flat = list(CONFIG["hard"]), list(CONFIG["flat"])
    try:
        CONFIG["hard"] = [t for t in hard if t not in model]
        CONFIG["flat"] = flat + [t for t in model if t not in flat]
        g = lower_words(prep_side(out / "gold.pc.json", "gold", out))
        h = lower_words(prep_side(out / "gate.pc.json", "gate", out))
        r = check_seq(out, g, h)
    finally:
        CONFIG["hard"], CONFIG["flat"] = hard, flat
    for k in ("cut_cells", "cut_diff", "x_init", "x_tied_zero", "dprove_equivalent", "undecided", "cex_frame", "cex",
              "timeout", "log", "pdr_log", "error"):
        if k in r:
            res[k] = r[k]
    res["proven"] = bool(r.get("proven")) and res["one_clock"]
    res["failed"] = bool(r.get("failed"))
    return res


def check_seq_bounded(out, gold, gate, frames, timeout_s=None, sim_frames=0, sim_words=64, sim_rounds=200):
    """Bounded form of the strict check for miters dprove cannot close: ABC bmc3 over `frames` cycles from power-up
    (every output, every cycle, all input sequences) and, with sim_frames, random simulation of the same miter
    (sim3: sim_words * 32 random input sequences of sim_frames cycles per round, sim_rounds rounds)."""
    out = Path(out).resolve()
    res = {"mode": "strict_bounded"}
    aig, err = miter_aig(out, gold, gate, "strict")
    if err:
        return dict(res, error=err)
    log = out / f"bmc_strict_{frames}.log"
    to = timeout_s or CONFIG["timeout_s"]
    if not log.exists() or "Runtime:" not in log.read_text(errors="replace"):
        run([tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats; bmc3 -F {frames} -T {to} -v"], log)
    t = log.read_text(errors="replace")
    _, bad, frame = abc_verdict(t)
    complete = "Explored all reachable states" in t
    m = re.search(r"No output asserted in (\d+) frames", t)
    done = [int(x) for x in re.findall(r"^\s*(\d+)\s+\+\s+:", t, re.M)]
    clean = frames if complete else int(m.group(1)) if m else (done[-1] if done else 0)
    res["bmc"] = {"frames_requested": frames, "frames_clean": None if bad else clean, "all_states_explored": complete,
                  "failed": bad, "cex_frame": frame, "log": _rel(log)}
    if sim_frames:
        slog = out / f"sim_strict_{sim_frames}x{sim_words}x{sim_rounds}.log"
        if not slog.exists() or "Simulation" not in slog.read_text(errors="replace"):
            run([tool("yosys-abc"), "-c", f"read_aiger {aig}; sim3 -F {sim_frames} -W {sim_words} -R {sim_rounds} -N 7 -v"], slog)
        s = slog.read_text(errors="replace")
        _, sbad, sframe = abc_verdict(s)
        res["sim"] = {"frames": sim_frames, "sequences": sim_words * 32 * sim_rounds, "failed": sbad,
                      "cex_frame": sframe, "log": _rel(slog), "tail": s.strip().splitlines()[-1:]}
    return res


def diagnose(out, gold, gate, frame, timeout=900):
    """The first differing output of a failed strict miter: yosys sat over frame + 1 cycles from the same power-up
    state, both sides' outputs shown (miter -make_outputs). Returns {cycle, signal, gold, gate, driver cells}."""
    if frame is None:
        return None
    out, gold, gate = Path(out).resolve(), Path(gold).resolve(), Path(gate).resolve()
    k = frame + 1
    log = out / f"cex_{k}.log"
    ys = (f"read_rtlil {gold}; read_rtlil {gate}; async2sync; "
          f"miter -equiv -flatten -make_outputs {Path(gold).stem} {Path(gate).stem} miter; "
          f"hierarchy -top miter; flatten; opt_clean; dffunmap; simplemap; opt_clean; zinit; setundef -zero; "
          f"sat -seq {k} -set-init-zero -prove trigger 0 -show-outputs -timeout {timeout} miter")
    run([tool("yosys"), "-p", ys], log)
    t = log.read_text(errors="replace")
    vals = {}
    for step, sig, val in re.findall(r"^\s+(\d+)\s+\\?(gold_\S+|gate_\S+)\s+\S+\s+\S+\s+([01x]+)\s*$", t, re.M):
        vals[(int(step), sig)] = val
    diffs = []
    for (step, sig), v in sorted(vals.items()):
        if sig.startswith("gold_"):
            w = vals.get((step, "gate_" + sig[5:]))
            if w is not None and w != v:
                diffs.append({"cycle": step - 1, "signal": sig[5:], "gold": v, "gate": w})
    if not diffs:
        return {"log": _rel(log), "note": "no differing output parsed"}
    d = dict(diffs[0], n_diffs=len(diffs), log=_rel(log))
    for side, il in (("gold", gold), ("gate", gate)):
        hj = _hw_json(il)
        if hj and hj.exists():
            m = _top(json.loads(hj.read_text()))
            sig = d["signal"].replace("\\", "")
            bits = m.get("ports", {}).get(sig.split("[")[0], {}).get("bits", [])
            if not bits and "." in sig:
                cn, pn = sig.rsplit(".", 1)
                bits = [b for b in m.get("cells", {}).get(cn, {}).get("connections", {}).get(pn, []) if not isinstance(b, str)]
            d[f"{side}_driver"] = sorted({f"{n} ({c['type']})" for n, c in m.get("cells", {}).items()
                                          for p, bb in c.get("connections", {}).items()
                                          if c.get("port_directions", {}).get(p) == "output" and set(bb) & set(bits)})[:4]
    return d


def check_sim(design, out, ref, gate):
    if design not in CONFIG["sim_designs"]:
        return {"skipped": "no firmware testbench"}
    sim_out = out / "sim"
    log = sim_out / design / "sim.log"
    if not log.exists() or "LOCKSTEP cycles" not in log.read_text(errors="replace"):
        env = {"DRY_RUN": "0", "DESIGNS": design, "OUT": str(sim_out.relative_to(ROOT)), "GOLD_JSON": str(ref),
               "GATE_JSON": str(gate), "NVEC": str(CONFIG["sim_nvec"])}
        subprocess.run(["bash", "-c", " ".join(f"{k}={synth_timing._q(v)}" for k, v in env.items()) + " bash " +
                        synth_timing._q(CONFIG["sim_script"])], cwd=ROOT, timeout=CONFIG["timeout_s"])
    t = log.read_text(errors="replace") if log.exists() else ""
    lock = re.search(r"LOCKSTEP cycles (\d+) mismatches (\d+) tx_edges (\d+)", t)
    done = re.search(r"^DONE .*$", t, re.M)
    if not lock:
        return {"passed": False, "error": "no LOCKSTEP line", "log": str(log.relative_to(ROOT))}
    cyc, mism, edges = (int(x) for x in lock.groups())
    return {"passed": mism == 0 and edges > 0 and bool(done) and " fails=0 " in done.group(0), "cycles": cyc, "mismatches": mism, "tx_edges": edges,
            "done": done.group(0) if done else None, "log": str(log.relative_to(ROOT))}


def main():
    ap = argparse.ArgumentParser(description="Equivalence of a synth_timing variant's netlist against the default yosys netlist: "
                                             "struct (equiv_make/simple/induct, matching registers) and seq (miter + ABC dprove, "
                                             "for retiming); hard blocks are cut as free inputs/outputs")
    ap.add_argument("--designs", nargs="+", default=["rv_soc"])
    ap.add_argument("--variants", nargs="+", default=["t_cal"])
    ap.add_argument("--checks", nargs="+", default=["struct", "seq", "sim"])
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    dry = CONFIG["dry_run"] and not a.run
    resf = CONFIG["out"] / "results.json"
    res = json.loads(resf.read_text()) if resf.exists() else {}
    for d in a.designs:
        ref = synth_timing_noop.ref_json(d, dry)
        for v in a.variants:
            r = synth_timing.synth(d, v, dry)
            out = CONFIG["out"] / d / f"{v}_{r.get('key')}"
            if dry:
                print(f"[dry] {d} {v}: {ref} vs {r['json']} -> {out.relative_to(ROOT)} ({' '.join(a.checks)})")
                continue
            out.mkdir(parents=True, exist_ok=True)
            gold = prep_side(ref, "gold", out)
            gate = prep_side(r["json"], "gate", out)
            rec = res.get(f"{d}/{v}", {})
            rec.update({"gold": str(ref), "gate": r["json"], "key": r.get("key")})
            if "struct" in a.checks:
                rec["struct"] = check_struct(out, gold, gate)
            if "seq" in a.checks:
                rec["seq"] = check_seq(out, gold, gate)
            if "sim" in a.checks:
                rec["sim"] = check_sim(d, out, ref, r["json"])
            res[f"{d}/{v}"] = rec
            print(d, v, json.dumps({k: rec.get(k) for k in ("struct", "seq", "sim")}), flush=True)
            resf.parent.mkdir(parents=True, exist_ok=True)
            resf.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
