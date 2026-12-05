"""Formal equivalence checks with EQY (YosysHQ) for the open 7-series flow.

  synth: RTL (gold) vs the yosys netlist (gate).
  bits:  the yosys netlist (gold) vs the netlist fasm2bels decodes from the bitstream (gate).

Hard blocks (BRAM, DSP, LUTRAM, MMCM/PLL, ICAP, ...) are cut on both sides with `expose -evert`: their outputs become
free inputs and their inputs become outputs that must match, so everything around them is proven and their parameters
are compared separately.  Inferred hard blocks (memories, multipliers) are produced on the gold side by the same yosys
mapping passes so the cut points line up; those passes are trusted, everything else is proven.

usage: equiv.py synth --top T --json NET.json --read "read_verilog -sv a.v b.v" --out DIR [--log yosys.log] [--run]
       equiv.py bits  --top T --json NET.json --routed ROUTED.json --bit X.bit --xdc IN.xdc --part P --out DIR [--run]
"""
import argparse
import collections
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OCS = ROOT / "toolchain" / "oss-cad-suite"

CONFIG = {
    "dry_run": True,
    "bin": OCS / "bin",
    "jobs": int(os.environ.get("OFX_EQUIV_JOBS") or 4),
    "timeout_s": int(os.environ.get("OFX_EQUIV_TIMEOUT") or 3600),
    "mem_kb": 8_000_000,
    "sat_depth": 5,
    "hint_rounds": 3,
    "decoded_cleanup": "simplemap t:$mux; opt_expr; opt_merge; opt_expr; opt_merge; opt_expr; opt_merge; opt_expr; "
                       "opt_merge; opt_expr; opt_merge; opt_expr; opt_clean; ",
    "sim_cycles": 1500,
    "sim_min_toggles": 6,
    "sim_max_partners": 4,
    "seq_depth": 40,
    "pdr_timeout_s": int(os.environ.get("OFX_EQUIV_PDR_TIMEOUT") or 300),
    "models": ["LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "LUT6_2", "INV", "CARRY4", "MUXF7", "MUXF8", "FDRE",
               "FDSE", "FDCE", "FDPE", "LDCE", "LDPE", "SRL16", "SRLC16", "SRLC16E", "BUFG", "BUFGCTRL", "BUFHCE", "BUFH", "BUFR", "BUFIO", "IBUF",
               "IBUFG", "OBUF", "OBUFT", "IOBUF", "SRL16E", "SRLC32E", "VCC", "GND", "IBUF_INTERMDISABLE",
               "IBUF_IBUFDISABLE"],
    "why": {
        "RAMB36E1": "memory state: mapped by yosys memory_libmap on the gold side too; ports cut, parameters compared",
        "RAMB18E1": "memory state: mapped by yosys memory_libmap on the gold side too; ports cut, parameters compared",
        "LUTRAM": "memory state (LUTRAM): mapped by memory_libmap on the gold side too; ports cut, parameters compared",
        "DSP48E1": "multiplier equivalence is intractable for SAT: mapped by yosys xilinx_dsp on the gold side too; "
                   "ports cut, parameters compared",
        "FIFO": "built-in FIFO state",
        "CLOCK": "analog clock generation, no functional model",
        "CONFIG": "configuration/JTAG/system primitive, no functional model",
        "IO": "I/O delay/serdes/differential primitive, no functional model",
        "GT": "transceiver/PCIe hard block, no functional model",
        "PS": "Zynq PS7, no functional model",
    },
    "hard": {
        "RAMB36E1": "RAMB36E1", "RAMB18E1": "RAMB18E1", "DSP48E1": "DSP48E1",
        "RAM32M": "LUTRAM", "RAM64M": "LUTRAM", "RAM32X1D": "LUTRAM", "RAM64X1D": "LUTRAM", "RAM128X1D": "LUTRAM",
        "RAM256X1S": "LUTRAM", "RAM32X1S": "LUTRAM", "RAM64X1S": "LUTRAM", "RAM128X1S": "LUTRAM",
        "RAM16X1S": "LUTRAM", "RAM16X1D": "LUTRAM", "RAM16X1S_1": "LUTRAM", "RAM16X1D_1": "LUTRAM",
        "RAM32X1S_1": "LUTRAM", "RAM32X1D_1": "LUTRAM", "RAM64X1S_1": "LUTRAM", "RAM64X1D_1": "LUTRAM",
        "RAM128X1S_1": "LUTRAM",
        "RAM32X16DR8": "LUTRAM", "RAM64X8SW": "LUTRAM", "B2N_LRAM": "LUTRAM",
        "FIFO18E1": "FIFO", "FIFO36E1": "FIFO",
        "MMCME2_ADV": "CLOCK", "MMCME2_BASE": "CLOCK", "PLLE2_ADV": "CLOCK", "PLLE2_BASE": "CLOCK",
        "IDELAYCTRL": "IO", "IDELAYE2": "IO", "ODELAYE2": "IO", "ISERDESE2": "IO", "OSERDESE2": "IO", "IDDR": "IO",
        "ODDR": "IO", "IBUFDS": "IO", "OBUFDS": "IO", "IOBUFDS": "IO", "IBUFDS_GTE2": "IO", "OBUFTDS": "IO",
        "IOBUF_INTERMDISABLE": "IO", "IOBUFDS_INTERMDISABLE": "IO", "IBUFDS_INTERMDISABLE": "IO",
        "ICAPE2": "CONFIG", "BSCANE2": "CONFIG", "STARTUPE2": "CONFIG", "DNA_PORT": "CONFIG", "XADC": "CONFIG",
        "FRAME_ECCE2": "CONFIG", "USR_ACCESSE2": "CONFIG", "CAPTUREE2": "CONFIG",
        "GTPE2_CHANNEL": "GT", "GTPE2_COMMON": "GT", "GTXE2_CHANNEL": "GT", "GTXE2_COMMON": "GT", "PCIE_2_1": "GT",
        "PS7": "PS",
    },
    "gold_reads": ("read_verilog", "read_slang", "read_rtlil", "read", "plugin", "verilog_defaults", "read_liberty"),
    "skip_params": ("INIT_FILE", "SIM_COLLISION_CHECK", "SIM_DEVICE", "RAM_MODE_LOC", "IS_CLKARDCLK_INVERTED_LOC"),
    "b2n": ROOT / "flow" / "bit2netlist.sh",
    "b2n_conn_dir": ROOT / "build" / "b2n",
    "b2n_cells_re": r"^(?P<tile>[A-Z0-9_]+_X\d+Y\d+)_(?P<site>[A-Z0-9]+_X\d+Y\d+)_(?P<bel>[A-Z0-9_]+?)_?(?P<prim>FD[RSCP]E|LD[CP]E)$",
}


def tool(name):
    return str(CONFIG["bin"] / name)


def run(cmd, log, timeout=None, cwd=None):
    shell = f"ulimit -v {CONFIG['mem_kb']}; exec " + " ".join(shlex.quote(str(c)) for c in cmd)
    t0 = time.time()
    with open(log, "w") as f:
        p = subprocess.Popen(["bash", "-c", shell], stdout=f, stderr=subprocess.STDOUT, cwd=cwd, start_new_session=True,
                             env=dict(os.environ, PATH=f"{CONFIG['bin']}:{os.environ.get('PATH', '')}"))
        try:
            rc = p.wait(timeout=timeout or CONFIG["timeout_s"])
        except subprocess.TimeoutExpired:
            rc = "timeout"
        finally:
            if p.poll() is None or rc == "timeout":
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
    return rc, round(time.time() - t0, 1)


def yosys(script, out, name, cwd=None):
    ys = out / f"{name}.ys"
    ys.write_text(script.replace("; ", "\n") + "\n")
    rc, secs = run([tool("yosys"), "-q", "-l", out / f"{name}.log", "-s", ys], out / f"{name}.stdout", cwd=cwd)
    if rc != 0:
        sys.exit(f"equiv: yosys {name} failed ({out / (name + '.log')})")
    return secs


def top_module(j, strict=True):
    for name, m in j["modules"].items():
        if m.get("attributes", {}).get("top"):
            return name, m
    if len(j["modules"]) == 1:
        return next(iter(j["modules"].items()))
    if not strict:
        return None, {"cells": {}, "netnames": {}}
    sys.exit("equiv: no top module in the netlist")


def cells_of(js):
    j = json.loads(Path(js).read_text())
    _, m = top_module(j, strict=False)
    return m["cells"]


def hard_sel():
    return " ".join(f"t:{t}" for t in CONFIG["hard"])


def model_sel():
    return " ".join(f"t:{t}" for t in CONFIG["models"])


def log_command(log):
    t = Path(log).read_text(errors="replace")
    m = re.search(r"^-- Running command `(.*)' --$", t, re.M)
    if not m:
        sys.exit(f"equiv: no command line in {log}")
    return m.group(1).split("; ")


def gold_reads(log):
    """The frontend commands of a yosys run (everything before the synthesis script) from its log."""
    reads = []
    for c in log_command(log):
        if c.split()[0] not in CONFIG["gold_reads"]:
            break
        reads.append(c)
    return "; ".join(reads)


SYNTH_LABELS = ("begin", "prepare", "map_dsp", "coarse", "map_memory", "map_ffram", "fine", "map_cells", "map_ffs",
                "map_luts", "finalize", "check")


def coarse_script(log, top):
    """The synthesis run's own script (after the frontend commands) up to synth_xilinx's `fine`, as it ran: plugin
    loads, the split synth_xilinx steps and every command between them (ofx's map_dsp replacement with
    xilinx_dsp_qor -pipeline, xilinx_asyncreg, the bram_rule Tcl step); the synth_xilinx step that runs over `fine`
    is cut there. Hard blocks, FSM encodings and coarse cells then match the netlist; what follows (fine, map_cells,
    map_ffs, map_luts/abc9, finalize and any script after it) is proven."""
    cmds = log_command(log)
    i = 0
    while i < len(cmds) and cmds[i].split()[0] in CONFIG["gold_reads"]:
        i += 1
    fine = SYNTH_LABELS.index("fine")
    out = []
    for c in cmds[i:]:
        w = c.split()
        if w[0] != "synth_xilinx":
            out.append(c)
            continue
        opts, rng, skip = [], None, False
        for x in w:
            if skip:
                rng, skip = x, False
                continue
            if x == "-run":
                skip = True
                continue
            opts.append(x)
        if "-top" not in opts:
            opts += ["-top", top]
        a, b = (rng.split(":") + [""])[:2] if rng else ("", "")
        ai = SYNTH_LABELS.index(a) if a else 0
        bi = SYNTH_LABELS.index(b) if b else len(SYNTH_LABELS)
        if ai >= fine:
            break
        if bi > fine:
            out.append(" ".join(opts + ["-run", f"{a or 'begin'}:fine"]))
            return "; ".join(out)
        out.append(" ".join(opts + ["-run", f"{a}:{b}"]))
    if not any(c.split()[0] == "synth_xilinx" for c in out):
        sys.exit(f"equiv: no synth_xilinx command in {log}")
    return "; ".join(out)


def fsm_recodes(log):
    """FSMs recoded by yosys `fsm` (from the synthesis log): {state signal: [(gold code, gate code), ...]}."""
    if not log or not Path(log).exists():
        return {}
    t = Path(log).read_text(errors="replace")
    out = {}
    for m in re.finditer(r"^Recoding FSM `\$fsm\$\\(\S+?)\$\d+' from module `\\(\S+)' using `\w+' encoding:\n"
                         r"(?:  mapping .*\n)?((?:  [01]+ -> [01-]+\n)+)", t, re.M):
        rows = re.findall(r"  ([01]+) -> ([01-]+)", m.group(3))
        out[m.group(1)] = [(a, b.replace("-", "0")) for a, b in rows]
    return out


def side_json(out, name):
    return json.loads((out / f"{name}.cut.json").read_text())


def hard_cells(j):
    _, m = top_module(j, strict=False)
    return {n: c for n, c in m["cells"].items() if c["type"] in CONFIG["hard"]}


def norm_param(v):
    if isinstance(v, int):
        return v
    s = str(v).strip()
    if re.fullmatch(r"[01xz]+", s) and len(s) > 1:
        return int(s.replace("x", "0").replace("z", "0"), 2)
    m = re.fullmatch(r"(\d+)'[bB]([01_]+)", s)
    if m:
        return int(m.group(2).replace("_", ""), 2)
    m = re.fullmatch(r"(\d+)'[hH]([0-9a-fA-F_]+)", s)
    if m:
        return int(m.group(2).replace("_", ""), 16)
    if re.fullmatch(r"\d+", s):
        return int(s)
    return s.strip('"').strip()


def compare_hard(gold, gate, gate_defaults_only=()):
    """Hard cells cut on both sides: same names and types, same parameters where both sides give them."""
    g, h = hard_cells(gold), hard_cells(gate)
    res = {"cells": {}, "missing_gate": sorted(set(g) - set(h)), "missing_gold": sorted(set(h) - set(g)),
           "type_mismatch": [], "param_mismatch": [], "width_unused": 0}
    for n in sorted(set(g) & set(h)):
        if g[n]["type"] != h[n]["type"]:
            res["type_mismatch"].append([n, g[n]["type"], h[n]["type"]])
            continue
        gp, hp = g[n].get("parameters", {}), h[n].get("parameters", {})
        for k in sorted(set(gp) & set(hp)):
            if k in CONFIG["skip_params"]:
                continue
            if norm_param(gp[k]) != norm_param(hp[k]):
                if gate_defaults_only and re.fullmatch(r"(READ|WRITE)_WIDTH_[AB]", k) and norm_param(gp[k]) == 0:
                    res["width_unused"] += 1
                    continue
                res["param_mismatch"].append([n, k, str(gp[k])[:80], str(hp[k])[:80]])
    for n, c in h.items():
        res["cells"].setdefault(c["type"], 0)
        res["cells"][c["type"]] += 1
    res["ok"] = not (res["missing_gate"] or res["missing_gold"] or res["type_mismatch"] or res["param_mismatch"])
    return res


def cut_script(side, top, il, js, extra=""):
    return (f"hierarchy -top {top}; flatten; proc; opt_clean; {extra}delete t:$scopeinfo; async2sync; dffunmap; "
            f"opt_clean; "
            f"hierarchy -top {top}; select {top}; write_json -selected {js.with_suffix('.mapped.json')}; select -clear")


def hb_name(cell):
    """Port prefix of a cut hard cell: readable, EQY-pattern safe, the same on both sides."""
    s = re.sub(r"[^A-Za-z0-9_]+", "_", cell).strip("_")[-40:]
    return f"hb_{s}_{hashlib.sha1(cell.encode()).hexdigest()[:8]}"


def evert(js):
    """Cut the hard cells (yosys `expose -evert`, done here on the JSON: expose skips whitebox library cells such as
    DSP48E1): each output pin becomes a module input `<cell>.<pin>`, each input pin a module output `<cell>.<pin>`.
    Writes <js> (the cut netlist) and <js>.hard.json (the cells that were cut)."""
    j = json.loads(js.with_suffix(".mapped.json").read_text())
    name, m = top_module(j)
    hard = {}
    nb = max_bit(m)
    for cn in sorted(n for n, c in m["cells"].items() if c["type"] in CONFIG["hard"]):
        c = m["cells"].pop(cn)
        hard[cn] = c
        dirs = c.get("port_directions", {})
        for pin, bits in sorted(c["connections"].items()):
            d = dirs.get(pin)
            if d not in ("input", "output"):
                sys.exit(f"equiv: no direction for pin {pin} of {c['type']} {cn}")
            inv = norm_param(c.get("parameters", {}).get(f"IS_{pin}_INVERTED", 0))
            if d == "input" and isinstance(inv, int) and inv:
                new = []
                for i, b in enumerate(bits):
                    if (inv >> i) & 1:
                        if isinstance(b, int):
                            nb += 1
                            m["cells"][f"$eqy$pininv${nb}"] = {
                                "hide_name": 1, "type": "$_NOT_", "parameters": {}, "attributes": {},
                                "port_directions": {"A": "input", "Y": "output"}, "connections": {"A": [b], "Y": [nb]}}
                            b = nb
                        else:
                            b = {"0": "1", "1": "0"}.get(b, b)
                    new.append(b)
                bits = new
                c["parameters"][f"IS_{pin}_INVERTED"] = "0"
            pn = f"{hb_name(cn)}.{pin}"
            m["ports"][pn] = {"direction": "output" if d == "input" else "input", "bits": list(bits)}
            m["netnames"][pn] = {"hide_name": 0, "bits": list(bits), "attributes": {"eqy_cut_port": "1"}}
    js.write_text(json.dumps(j))
    js.with_suffix(".hard.json").write_text(json.dumps({"modules": {name: {"attributes": {"top": 1},
                                                                           "cells": hard, "netnames": {}}}}))
    return hard


FF_CELLS = {"$_DFF_P_": True, "$_DFF_N_": False, "$_FF_": None}


def safe_name(s, n=80):
    """A port name EQY patterns can take, the same on both sides."""
    t = re.sub(r"[^A-Za-z0-9_.]", "_", s)
    if t != s or len(t) > n:
        t = t[-n:].lstrip("._") + "_" + hashlib.sha1(s.encode()).hexdigest()[:8]
    return t


def max_bit(m):
    return max([b for w in m["netnames"].values() for b in w["bits"] if isinstance(b, int)]
               + [b for c in m["cells"].values() for v in c["connections"].values() for b in v if isinstance(b, int)]
               + [b for p in m["ports"].values() for b in p["bits"] if isinstance(b, int)] + [1])


def isolate_outputs(m):
    """Drive every output bit through its own inverter pair.  EQY cuts both designs at every net with a matched name
    and its opt_clean merges plain buffers, so an output net that also feeds other logic would become a cut point of
    the other partitions on one side only (false counterexamples)."""
    nb = max_bit(m)
    for pn, p in m["ports"].items():
        if p["direction"] != "output":
            continue
        new = []
        for b in p["bits"]:
            for _ in range(2):
                nb += 1
                m["cells"][f"$eqy$iso${nb}"] = {"hide_name": 1, "type": "$_NOT_", "parameters": {}, "attributes": {},
                                                "port_directions": {"A": "input", "Y": "output"},
                                                "connections": {"A": [b], "Y": [nb]}}
                b = nb
            new.append(b)
        p["bits"] = new
        m["netnames"][pn] = {"hide_name": 0, "bits": list(new), "attributes": {}}


def observed_bits(m):
    """The nets in the fan-in of any output port."""
    drv = {}
    for c in m["cells"].values():
        ins = [b for p, v in c["connections"].items() if c.get("port_directions", {}).get(p) != "output"
               for b in v if isinstance(b, int)]
        for p, v in c["connections"].items():
            if c.get("port_directions", {}).get(p) == "output":
                for b in v:
                    drv[b] = ins
    todo = [b for p in m["ports"].values() if p["direction"] == "output" for b in p["bits"] if isinstance(b, int)]
    seen = set(todo)
    while todo:
        for b in drv.get(todo.pop(), ()):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def reconcile_pins(mods):
    """Pins of the cut hard cells that only one side has.  A hard-cell output used on one side only is a free input
    there: nothing to compare.  A hard-cell input that one side leaves unconnected: when the other side ties it to
    constants it is listed and not compared (the primitive's default for an open pin is not modelled); a pin the gold
    side leaves open and the gate side drives is listed too (gold allows any value there); a pin the gold side drives
    and the gate side lacks, or a width difference, is a mismatch."""
    const, driven, gold_open = [], [], []
    for s, (m, o) in enumerate(((mods[0], mods[1]), (mods[1], mods[0]))):
        side = ("gold", "gate")[s]
        for pn in sorted(p for p in m["ports"] if p.startswith("hb_")):
            p = m["ports"][pn]
            if pn in o["ports"]:
                if s == 0 and len(p["bits"]) != len(o["ports"][pn]["bits"]):
                    driven.append(f"{pn}: width gold {len(p['bits'])} gate {len(o['ports'][pn]['bits'])}")
                    del m["ports"][pn], o["ports"][pn]
                continue
            if p["direction"] == "input":
                top = max_bit(o)
                bits = list(range(top + 1, top + 1 + len(p["bits"])))
                o["ports"][pn] = {"direction": "input", "bits": bits}
                o["netnames"][pn] = {"hide_name": 0, "bits": list(bits), "attributes": {"eqy_cut_port": "1"}}
                continue
            if all(not isinstance(b, int) for b in p["bits"]):
                const.append(f"{pn}={''.join(str(b) for b in p['bits'][::-1])} ({side} only)")
            elif s == 1:
                gold_open.append(pn)
            else:
                driven.append(f"{pn}: driven on the gold side, unconnected on the gate side")
            del m["ports"][pn]
    return const, driven, gold_open


def split_ffs(m):
    """Word-level $dff / $ff cells as one $_DFF_P_ / $_DFF_N_ / $_FF_ per bit."""
    for n in [n for n, c in m["cells"].items() if c["type"] in ("$dff", "$ff")]:
        c = m["cells"].pop(n)
        k = c["connections"]
        typ = "$_FF_" if c["type"] == "$ff" else \
            ("$_DFF_P_" if int(str(c["parameters"]["CLK_POLARITY"]), 2) else "$_DFF_N_")
        for i, (d, q) in enumerate(zip(k["D"], k["Q"])):
            conn = {"D": [d], "Q": [q]}
            dirs = {"D": "input", "Q": "output"}
            if typ != "$_FF_":
                conn["C"], dirs["C"] = [k["CLK"][0]], "input"
            m["cells"][f"{n}$eqy_bit${i}"] = {"hide_name": 1, "type": typ, "parameters": {}, "attributes": {},
                                              "port_directions": dirs, "connections": conn}


def state_hints(out, js, tag):
    """Proposals for registers one side has and the other lacks: what yosys opt_merge / opt_dff -sat make of that side
    (a scratch copy) - register bits that become constant, and register bits that become one.  They are only
    proposals: cut_state turns them into assumptions whose proof obligations go to EQY like every other."""
    scratch, src = out / f"{tag}.hint.json", out / f"{tag}.hint_in.json"
    j = json.loads(Path(js).read_text())
    orig = top_module(j)[1]
    split_ffs(orig)
    src.write_text(json.dumps(j))
    fraig = "techmap; abc -g AND; opt_expr; opt_dff; opt_merge -share_all; opt_clean; "
    ffq = {c["connections"]["Q"][0] for c in orig["cells"].values() if c["type"] in FF_CELLS}
    const, groups, dead, live = {}, [], None, set()
    for k, pre in enumerate(("opt_merge -share_all; opt_dff -sat; opt_clean; opt_merge -share_all; opt_dff -sat; opt_clean; ",
                             "opt_dff; opt_merge -share_all; opt_dff -sat; opt_clean; " + fraig * CONFIG["hint_rounds"])):
        yosys(f"read_json {src}; setattr -unset keep w:*; opt_expr; {pre}write_json {scratch}", out, f"hint_{tag}{k}")
        scr = top_module(json.loads(scratch.read_text()))[1]
        sffq = {b for c in scr["cells"].values() for b in c["connections"].get("Q", ())
                if c.get("port_directions", {}).get("Q") == "output"}
        by, gone = collections.defaultdict(set), set()
        for n, w in orig["netnames"].items():
            sw = scr["netnames"].get(n)
            if w.get("hide_name") or not sw or len(sw["bits"]) != len(w["bits"]):
                continue
            for b, sb in zip(w["bits"], sw["bits"]):
                if b in ffq:
                    if sb in ("0", "1"):
                        const.setdefault(b, sb)
                    elif isinstance(sb, int) and sb in sffq:
                        by[sb].add(b)
                    elif isinstance(sb, int):
                        gone.add(b)
        groups += [sorted(v) for v in by.values() if len(v) > 1]
        live |= {b for v in by.values() for b in v}
        dead = gone if dead is None else dead | gone
    return {"const": const, "alias": groups, "dead": dead - set(const) - live}


def sim_traces(out, js, tag):
    """Random simulation of one cut side (iverilog): {flip-flop Q bit: (value mask, defined mask)} over
    CONFIG['sim_cycles'] cycles.  Every input gets a pseudo-random sequence that depends only on its name, so the two
    sides see the same stimulus."""
    j = json.loads(Path(js).read_text())
    name, m = top_module(j)
    split_ffs(m)
    ffq = sorted(c["connections"]["Q"][0] for c in m["cells"].values() if c["type"] in FF_CELLS)
    if not ffq:
        return {}
    drv = {}
    for c in m["cells"].values():
        ins = [b for p, v in c["connections"].items() if c.get("port_directions", {}).get(p) != "output"
               for b in v if isinstance(b, int)]
        for p, v in c["connections"].items():
            if c.get("port_directions", {}).get(p) == "output" and c["type"] not in FF_CELLS:
                for b in v:
                    drv[b] = ins
    todo = [c["connections"]["C"][0] for c in m["cells"].values() if c["type"] in ("$_DFF_P_", "$_DFF_N_")]
    clk = set(todo)
    while todo:
        for b in drv.get(todo.pop(), ()):
            if b not in clk:
                clk.add(b)
                todo.append(b)
    m["ports"]["eqy_sig"] = {"direction": "output", "bits": ffq}
    m["netnames"]["eqy_sig"] = {"hide_name": 0, "bits": list(ffq), "attributes": {}}
    sj, sv, tb, mem = (out / f"sim_{tag}.{x}" for x in ("json", "v", "tb.v", "mem"))
    sj.write_text(json.dumps(j))
    yosys(f"read_json {sj}; maccmap; techmap t:$alu t:$macc t:$fa; techmap t:$lcu t:$fa t:$alu; write_verilog -noattr {sv}", out, f"simv_{tag}")
    n = CONFIG["sim_cycles"]
    conn, cols, w = [f".eqy_sig(sig)"], [], 0
    for pn, p in sorted(m["ports"].items()):
        if p["direction"] != "input":
            continue
        k = len(p["bits"])
        if any(b in clk for b in p["bits"]):
            conn.append(f".{vid(pn)}({{{k}{{clk}}}})")
            continue
        rnd = __import__("random").Random(hashlib.sha1(pn.encode()).hexdigest())
        v, seq = rnd.getrandbits(k), []
        for _ in range(n):
            v ^= rnd.getrandbits(k) & rnd.getrandbits(k) & rnd.getrandbits(k)
            seq.append(v)
        cols.append((k, seq))
        conn.append(f".{vid(pn)}(r[{w + k - 1}:{w}])")
        w += k
    lines = []
    for i in range(n):
        v, sh = 0, 0
        for k, seq in cols:
            v |= seq[i] << sh
            sh += k
        lines.append(f"{v:x}")
    mem.write_text("\n".join(lines) + "\n")
    tb.write_text(f"""module eqy_tb;
  reg clk = 0;
  reg [{max(w, 1) - 1}:0] stim [0:{n - 1}];
  reg [{max(w, 1) - 1}:0] r;
  wire [{len(ffq) - 1}:0] sig;
  integer i;
  {vid(name)} dut ({', '.join(conn)});
  initial begin
    $readmemh("{mem}", stim);
    for (i = 0; i < {n}; i = i + 1) begin
      r = stim[i];
      #1 clk = 1;
      #1 $display("%b", sig);
      clk = 0;
    end
    $finish;
  end
endmodule
""")
    vvp, log = out / f"sim_{tag}.vvp", out / f"sim_{tag}.log"
    rc, _ = run([tool("iverilog"), "-g2012", "-o", vvp, "-s", "eqy_tb", sv, tb], out / f"sim_{tag}.iverilog.log", 600)
    if rc == 0:
        rc, _ = run([tool("vvp"), "-n", vvp], log, 900)
    if rc != 0:
        return {}
    val, dfn = [0] * len(ffq), [0] * len(ffq)
    for ln in log.read_text().splitlines():
        if len(ln) != len(ffq) or set(ln) - set("01xz"):
            continue
        for i, ch in enumerate(reversed(ln)):
            val[i] = (val[i] << 1) | (ch == "1")
            dfn[i] = (dfn[i] << 1) | (ch in "01")
    return {b: (val[i], dfn[i]) for i, b in enumerate(ffq)}


def sim_hints(out, paths, want):
    """Proposals from simulation signatures for the register bits still without a counterpart (want[side]): other
    register bits, on either side, with the same trace wherever both are defined.  Like state_hints they are only
    proposals; a wrong one shows up as a counterexample, never as a proof."""
    tr = [sim_traces(out, paths[s], ("gold", "gate")[s]) for s in (0, 1)]
    n = CONFIG["sim_cycles"]
    alias, cross = ([], []), []
    for s in (0, 1):
        for u in sorted(want[s]):
            if u not in tr[s]:
                continue
            v, d = tr[s][u]
            t = v & d
            if bin((t ^ (t >> 1)) & d & (d >> 1)).count("1") < CONFIG["sim_min_toggles"]:
                continue
            for o in (0, 1):
                hits = [b for b, (v2, d2) in tr[o].items() if (o, b) != (s, u) and not (v ^ v2) & d & d2
                        and bin(d & d2).count("1") >= n * 3 // 4][:CONFIG["sim_max_partners"]]
                if o == s and hits:
                    alias[s].append([u] + hits)
                cross += [((u, b) if s == 0 else (b, u)) for b in hits if o != s]
    return alias, cross


def cut_state(mods, skip=(), hints=(None, None)):
    """Register correspondence.  Flip-flop bits that carry a name both sides have form a class (aliases and
    duplicated or merged registers end up in one class).  Every matched class is cut on both sides: its Q becomes
    the module input eqy_q.<name>, the D and the clock of each of its flip-flops the outputs eqy_d.<name> and
    eqy_c.<name>, and the power-up values are compared here.  What EQY then proves is combinational: equal
    next-state functions, clocks and outputs for every value of the state bits and inputs, so no proof can rest on
    an undefined initial state.  Flip-flops without a common name stay in the designs as state."""
    info, cut_labels = [], []
    for m in mods:
        split_ffs(m)
        ffs, labels, init = {}, collections.defaultdict(list), {}
        cut = collections.defaultdict(list)
        for n, c in m["cells"].items():
            if c["type"] in FF_CELLS and isinstance(c["connections"]["Q"][0], int):
                ffs[c["connections"]["Q"][0]] = n
        for n, w in m["netnames"].items():
            v = str(w.get("attributes", {}).get("init", ""))
            if len(v) == len(w["bits"]):
                for b, x in zip(w["bits"], v[::-1]):
                    if x in "01":
                        init[b] = x
            if w.get("hide_name") or n in skip:
                continue
            for i, b in enumerate(w["bits"]):
                if b in ffs:
                    (cut if w.get("attributes", {}).get("eqy_cut_port") else labels)[b].append((n, i))
        info.append((ffs, labels, init))
        cut_labels.append(cut)
    shared = {l for ls in info[0][1].values() for l in ls} & {l for ls in info[1][1].values() for l in ls}
    par = {}

    def find(x):
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for s, (ffs, labels, _) in enumerate(info):
        for b in ffs:
            find((s, b))
            for l in labels.get(b, ()):
                if l in shared:
                    par[find((s, b))] = find(l)
    sides = collections.defaultdict(set)
    for x in list(par):
        if isinstance(x[0], int):
            sides[find(x)].add(x[0])
    members = collections.defaultdict(list)
    for s, cut in enumerate(cut_labels):
        for b, ls in cut.items():
            for l in ls:
                members[l].append((s, b))
    for l, mem in sorted(members.items()):
        if {s for s, _ in mem} == {0, 1} and any(len(sides[find(x)]) < 2 for x in mem):
            for x in mem:
                par[find(x)] = find(l)
    nsim = 0
    for s, h in enumerate(hints):
        for grp in (h or {}).get("alias", ()):
            if any(b in h["unmatched"] for b in grp):
                for b in grp[1:]:
                    par[find((s, b))] = find((s, grp[0]))
        for grp in (h or {}).get("sim_alias", ()):
            for b in grp[1:]:
                if info[s][2].get(b, "x") + info[s][2].get(grp[0], "x") not in ("01", "10"):
                    nsim += 1
                    par[find((s, b))] = find((s, grp[0]))
        for g, b in (h or {}).get("sim_cross", ()):
            if info[0][2].get(g, "x") + info[1][2].get(b, "x") not in ("01", "10"):
                nsim += 1
                par[find((0, g))] = find((1, b))
    groups = collections.defaultdict(lambda: ([], [], []))
    for x in list(par):
        groups[find(x)][x[0] if isinstance(x[0], int) else 2].append(x[1] if isinstance(x[0], int) else x)
    matched = sorted((min(g[2]) if g[2] else ("eqy_unnamed", min(g[0])), sorted(g[0]), sorted(g[1]))
                     for g in groups.values() if g[0] and g[1])
    by_name = collections.defaultdict(list)
    for (name, idx), gb, hb in matched:
        by_name[name].append((idx, (gb, hb)))
    consts = []
    for g in groups.values():
        for s in (0, 1):
            if g[s] and not g[1 - s] and hints[s]:
                consts += [(s, min(info[s][1][b]), b, hints[s]["const"][b]) for b in g[s]
                           if b in hints[s]["const"] and info[s][1].get(b)]
    bad, ncmp = [], 0
    for s, (name, idx), b, v in consts:
        if info[s][2].get(b, v) != v:
            bad.append(f"{name}[{idx}] {('gold', 'gate')[s]} init {info[s][2][b]}, assumed constant {v}")
    gate_bit = {l: b for b, ls in info[1][1].items() for l in ls}
    for (name, idx), gb, hb in matched:
        gi = {info[0][2].get(b) for b in gb} - {None}
        hi = {info[1][2].get(b) for b in hb} - {None}
        if len(gi | hi) > 1:
            bad.append(f"{name}[{idx}]: registers taken as one have different power-up values (gold "
                       f"{''.join(sorted(gi)) or 'x'}, gate {''.join(sorted(hi)) or 'x'})")
            continue
        ncmp += bool(gi)
        for b in gb:
            for l in info[0][1].get(b, ()) if b in info[0][2] else ():
                if l in gate_bit and info[1][2].get(gate_bit[l], "x") != info[0][2][b]:
                    bad.append(f"{l[0]}[{l[1]}] gold {info[0][2][b]} gate {info[1][2].get(gate_bit[l], 'x')}")
    unmatched, ndead, nfree = [], [], []
    for s, m in enumerate(mods):
        ffs, labels, init = info[s]
        nb = [max_bit(m)]

        def cell(typ, a, y=None):
            if y is None:
                nb[0] += 1
                y = nb[0]
            m["cells"][f"$eqy${typ}${len(m['cells'])}${y}"] = {
                "hide_name": 1, "type": typ, "parameters": {}, "attributes": {},
                "port_directions": {"A": "input", "Y": "output"}, "connections": {"A": [a], "Y": [y]}}
            return y

        def pins(b):
            c = m["cells"][ffs[b]]
            pol = FF_CELLS[c["type"]]
            ck = "0" if pol is None else c["connections"]["C"][0]
            return c["connections"]["D"][0], (ck if pol is not False else cell("$_NOT_", ck))

        def port(pn, direction, bits):
            m["ports"][pn] = {"direction": direction, "bits": bits}
            m["netnames"][pn] = {"hide_name": 0, "bits": list(bits), "attributes": {}}

        gone = set()
        for name, rows in sorted(by_name.items()):
            sn = safe_name(name)
            q, d, c = [], [], []
            for idx, cls in sorted(rows):
                mine = cls[s]
                p = [pins(b) for b in mine]
                nb[0] += 1
                q.append(nb[0])
                d.append(cell("$_BUF_", p[0][0]))
                c.append(cell("$_BUF_", p[0][1]))
                for fam, side in (("x", 0), ("y", 1)):
                    for k in range(1, len(cls[side])):
                        x = p[k] if s == side else p[0]
                        port(f"eqy_d.{sn}.{idx}.{fam}{k}", "output", [cell("$_BUF_", x[0])])
                        port(f"eqy_c.{sn}.{idx}.{fam}{k}", "output", [cell("$_BUF_", x[1])])
                for b in mine:
                    del m["cells"][ffs[b]]
                    cell("$_BUF_", q[-1], b)
                    gone.add(b)
            port(f"eqy_q.{sn}", "input", q)
            port(f"eqy_d.{sn}", "output", d)
            port(f"eqy_c.{sn}", "output", c)
        kn = collections.defaultdict(list)
        for cs, (name, idx), b, v in consts:
            kn[name].append((idx, cs, b, v))
        for name, rows in sorted(kn.items()):
            bits = []
            for idx, cs, b, v in sorted(rows):
                bits.append(pins(b)[0] if cs == s else v)
                if cs == s:
                    del m["cells"][ffs[b]]
                    cell("$_BUF_", v, b)
                    gone.add(b)
            port(f"eqy_k.{safe_name(name)}", "output", bits)
        free = collections.defaultdict(list)
        for b in sorted(ffs):
            if b not in gone and hints[s] and b in hints[s]["dead"] and labels.get(b):
                free[min(labels[b])[0]].append(b)
        for name, bits in sorted(free.items()):
            q = []
            for b in bits:
                del m["cells"][ffs[b]]
                nb[0] += 1
                q.append(nb[0])
                cell("$_BUF_", nb[0], b)
                gone.add(b)
            port(f"eqy_x.{safe_name(name)}", "input", q)
        nfree.append(sum(len(v) for v in free.values()))
        seen = observed_bits(m)
        dead = sorted(b for b in ffs if b not in gone and b not in seen)
        for b in dead:
            del m["cells"][ffs[b]]
        ndead.append(len(dead))
        left = sorted(b for b in ffs if b not in gone and b in seen)
        unmatched.append({"n": len(left), "bits": left, "no_init": sum(1 for b in left if b not in init),
                          "examples": sorted({(labels[b][0][0] if labels.get(b) else ffs[b]) for b in left})[:8]})
        for w in m["netnames"].values():
            v = str(w.get("attributes", {}).get("init", ""))
            if len(v) == len(w["bits"]):
                v = "".join(x if b in left else "x" for b, x in zip(w["bits"], v[::-1]))[::-1]
                if set(v) <= {"x"}:
                    del w["attributes"]["init"]
                else:
                    w["attributes"]["init"] = v
    for m, o in ((mods[0], mods[1]), (mods[1], mods[0])):
        for pn in [p for p in m["ports"] if p.startswith("eqy_x.") and p not in o["ports"]]:
            top = max_bit(o)
            bits = list(range(top + 1, top + 1 + len(m["ports"][pn]["bits"])))
            o["ports"][pn] = {"direction": "input", "bits": bits}
            o["netnames"][pn] = {"hide_name": 0, "bits": list(bits), "attributes": {}}
    const, driven, gold_open = reconcile_pins(mods)
    for m in mods:
        isolate_outputs(m)
        for n in list(m["netnames"]):
            if n not in m["ports"] and n not in skip and not m["netnames"][n].get("hide_name"):
                w = m["netnames"].pop(n)
                w["hide_name"] = 1
                m["netnames"]["$eqy_hidden$" + n] = w
    return {"ff_gold": len(info[0][0]), "ff_gate": len(info[1][0]), "matched": len(matched),
            "merged": sum(1 for _, gb, hb in matched if len(gb) > 1 or len(hb) > 1), "registers": len(by_name),
            "sim_proposals": nsim, "dead_gold": ndead[0], "dead_gate": ndead[1], "free_gold": nfree[0], "free_gate": nfree[1], "const": len(consts), "const_examples": sorted({f"{('gold', 'gate')[s]} {n}={v}" for s, (n, _), _, v in consts})[:8],
            "unmatched_gold": unmatched[0], "unmatched_gate": unmatched[1],
            "init": {"compared_bits": ncmp, "mismatches": bad[:50], "n_mismatches": len(bad), "ok": not bad},
            "pins_const_unconnected": const[:50], "n_pins_const_unconnected": len(const),
            "pins_gold_open": gold_open[:50], "n_pins_gold_open": len(gold_open),
            "pins_mismatch": driven[:50], "n_pins_mismatch": len(driven)}


def named_pair(out, gold_js, gate_js, skip=()):
    """Copies of both cut sides with the state cut (cut_state), as RTLIL for EQY."""
    g, h = out / "gold.named.json", out / "gate.named.json"
    sides = [json.loads(Path(p).read_text()) for p in (gold_js, gate_js)]
    dry = cut_state([top_module(json.loads(json.dumps(j)))[1] for j in sides], skip)
    hints = [None, None]
    for s, k in enumerate(("unmatched_gold", "unmatched_gate")):
        if dry[k]["n"]:
            hints[s] = dict(state_hints(out, (gold_js, gate_js)[s], ("gold", "gate")[s]), unmatched=set(dry[k]["bits"]))
    if any(hints):
        dry = cut_state([top_module(json.loads(json.dumps(j)))[1] for j in sides], skip, hints)
        want = [set(dry[k]["bits"]) for k in ("unmatched_gold", "unmatched_gate")]
        if want[0] or want[1]:
            alias, cross = sim_hints(out, (gold_js, gate_js), want)
            for s in (0, 1):
                hints[s] = dict(hints[s] or {"const": {}, "alias": [], "dead": set(), "unmatched": set()},
                                sim_alias=alias[s], sim_cross=cross if s == 0 else [])
    stats = cut_state([top_module(j)[1] for j in sides], skip, hints)
    for k in ("unmatched_gold", "unmatched_gate"):
        del stats[k]["bits"]
    for p, j in zip((g, h), sides):
        p.write_text(json.dumps(j))
    for js, side in ((g, "gold"), (h, "gate")):
        yosys(f"read_json {js}; write_rtlil {out / (side + '.il')}", out, f"il_{side}")
    return out / "gold.il", out / "gate.il", stats


def top_only(net, dst):
    """The netlist JSON without the cell library modules synth_xilinx writes along (cells_sim.v is read instead)."""
    j = json.loads(Path(net).read_text())
    name, m = top_module(j)
    j["modules"] = {name: m}
    dst.write_text(json.dumps(j))
    return dst


def lram_canon(js, locate, dst, physical=False):
    """bits: the LUT-RAM primitives of one cut side as B2N_LRAM memory copies (flow/b2n_lutram.py canon)."""
    import b2n_lutram
    mp = js.with_suffix(".mapped.json")
    j = json.loads(mp.read_text())
    _, m = top_module(j)
    st = b2n_lutram.canon(m, locate, physical)
    mp.write_text(json.dumps(j))
    dst.write_text(json.dumps(st, indent=1) + "\n")
    return st


def prep_gate(out, top, net, name="gate", verilog=False, renames=None, lram=None, lram_physical=False):
    rd = f"read_verilog -lib -specify +/xilinx/cells_sim.v; read_verilog -lib +/xilinx/cells_xtra.v; "
    rd += f"read_verilog {net}" if verilog else f"read_json {top_only(net, out / (name + '.top.json'))}"
    ren = ""
    if renames:
        rf = out / f"{name}.rename.ys"
        rf.write_text("".join(f"rename {a} {b}\n" for a, b in renames))
        ren = f"script {rf}; "
    il, js = out / f"{name}.il", out / f"{name}.cut.json"
    secs = yosys(f"{rd}; hierarchy -top {top}; {ren}delete t:$scopeinfo; "
                 f"techmap -autoproc -map +/xilinx/cells_sim.v {model_sel()}; "
                 + cut_script(name, top, il, js, CONFIG["decoded_cleanup"] if verilog else ""), out, f"prep_{name}")
    if lram is not None:
        lram_canon(js, lram, out / f"{name}.lram.json", lram_physical)
        (out / f"{name}.ramb36.txt").write_text(str(ramb36_norm(js)))
    evert(js)
    return il, js, secs


def unknown_cells(j):
    _, m = top_module(j)
    return collections.Counter(c["type"] for c in m["cells"].values() if not c["type"].startswith("$"))


RAMB_SWAP_PORTS = [("ADDRARDADDR", "ADDRBWRADDR"), ("CLKARDCLK", "CLKBWRCLK"), ("ENARDEN", "ENBWREN"),
                   ("REGCEAREGCE", "REGCEB"), ("RSTRAMARSTRAM", "RSTRAMB"), ("RSTREGARSTREG", "RSTREGB"),
                   ("DIADI", "DIBDI"), ("DIPADIP", "DIPBDIP"), ("DOADO", "DOBDO"), ("DOPADOP", "DOPBDOP"),
                   ("CASCADEINA", "CASCADEINB"), ("CASCADEOUTA", "CASCADEOUTB")]
RAMB_SWAP_PARAMS = [("READ_WIDTH_A", "READ_WIDTH_B"), ("WRITE_WIDTH_A", "WRITE_WIDTH_B"), ("DOA_REG", "DOB_REG"),
                    ("INIT_A", "INIT_B"), ("SRVAL_A", "SRVAL_B"), ("WRITE_MODE_A", "WRITE_MODE_B"),
                    ("RSTREG_PRIORITY_A", "RSTREG_PRIORITY_B"), ("RAM_EXTENSION_A", "RAM_EXTENSION_B"),
                    ("IS_CLKARDCLK_INVERTED", "IS_CLKBWRCLK_INVERTED"), ("IS_ENARDEN_INVERTED", "IS_ENBWREN_INVERTED"),
                    ("IS_RSTRAMARSTRAM_INVERTED", "IS_RSTRAMB_INVERTED"),
                    ("IS_RSTREGARSTREG_INVERTED", "IS_RSTREGB_INVERTED")]


def ramb_swap(c):
    """A block RAM in true dual-port mode with its ports A and B exchanged (same function)."""
    c = json.loads(json.dumps(c))
    p, k = c.get("parameters", {}), c["connections"]
    for a, b in RAMB_SWAP_PARAMS:
        if a in p or b in p:
            p[a], p[b] = p.get(b), p.get(a)
            for x in (a, b):
                if p[x] is None:
                    del p[x]
    for a, b in RAMB_SWAP_PORTS:
        if a in k or b in k:
            k[a], k[b] = k.get(b), k.get(a)
            for x in (a, b):
                if k[x] is None:
                    del k[x]
    if "WEA" in k and "WEBWE" in k:
        wa = len(k["WEA"])
        k["WEA"], k["WEBWE"] = k["WEBWE"][:wa], k["WEA"] + k["WEBWE"][wa:]
    for d in ("port_directions",):
        if d in c:
            for a, b in RAMB_SWAP_PORTS:
                if a in c[d] and b in c[d]:
                    c[d][a], c[d][b] = c[d][b], c[d][a]
    return c


def n_param_diff(g, h):
    gp, hp = g.get("parameters", {}), h.get("parameters", {})
    return sum(1 for k in set(gp) & set(hp) if k not in CONFIG["skip_params"] and norm_param(gp[k]) != norm_param(hp[k]))


def align_hard(gold_json, gate_hard_json, dst):
    """yosys memory_libmap may give the read and write ports of a TDP block RAM the other way round on the gold
    side (the pass order before it differs); exchange ports A and B there when that makes the parameters agree."""
    j = json.loads(Path(gold_json).read_text())
    _, m = top_module(j)
    h = hard_cells(json.loads(Path(gate_hard_json).read_text()))
    swapped = []
    for n, c in m["cells"].items():
        if c["type"] not in ("RAMB36E1", "RAMB18E1") or n not in h:
            continue
        s = ramb_swap(c)
        if n_param_diff(s, h[n]) < n_param_diff(c, h[n]):
            m["cells"][n] = s
            swapped.append(n)
    dst.write_text(json.dumps(j))
    return swapped


def prep_gold_rtl(out, top, reads, gate_types, gate_hard, level, coarse, cwd=None):
    """Gold side of `synth`: the RTL elaborated with prep (level rtl), or, when the netlist has inferred hard blocks
    (memories, multipliers) whose cut points must line up, the RTL through the run's own synth_xilinx up to `fine`
    (level coarse)."""
    yosys(f"read_verilog -lib -specify +/xilinx/cells_sim.v; read_verilog -lib +/xilinx/cells_xtra.v; {reads}; "
          f"hierarchy -top {top}; setattr -set keep 1 w:*; prep -flatten -top {top}; select -set hard {hard_sel()}; write_json -selected {out / 'gold_elab.hard.json'}; "
          f"select -clear; select {top}; write_rtlil -selected {out / 'gold_elab.il'}", out, "elab_gold", cwd=cwd)
    inst = collections.Counter(c["type"] for c in cells_of(out / "gold_elab.hard.json").values()) \
        if (out / "gold_elab.hard.json").exists() else collections.Counter()
    inferred = sorted(t for t in ("DSP48E1",) + tuple(t for t, k in CONFIG["hard"].items()
                                                      if k in ("RAMB36E1", "RAMB18E1", "LUTRAM"))
                      if gate_types.get(t, 0) > inst.get(t, 0))
    if level == "auto":
        level = "coarse" if inferred else "rtl"
    trusted = []
    lib = "read_verilog -lib -specify +/xilinx/cells_sim.v; read_verilog -lib +/xilinx/cells_xtra.v"
    mapped, aligned = out / "gold_mapped.json", out / "gold_aligned.json"
    if level == "coarse":
        script = coarse_script(coarse, top) if isinstance(coarse, (str, Path)) and Path(coarse).exists() \
            else f"synth_xilinx -flatten -arch xc7 -top {top} -run begin:fine"
        trusted.append("synth_xilinx begin..map_ffram (fsm, opt, wreduce, share, memory and DSP inference) "
                       "run on the gold side so the inferred " + (", ".join(inferred) if inferred else "hard blocks")
                       + " line up; fine, map_cells, map_ffs, map_luts (abc9), finalize and the rest are proven")
        secs = yosys(f"{reads}; {script}; memory_map; opt_clean; select {top}; write_json -selected {mapped}",
                     out, "map_gold", cwd=cwd)
    else:
        secs = yosys(f"{lib}; read_rtlil {out / 'gold_elab.il'}; hierarchy -top {top}; memory_map; opt_clean; "
                     f"select {top}; write_json -selected {mapped}", out, "map_gold")
    swapped = align_hard(mapped, gate_hard, aligned)
    il, js = out / "gold.il", out / "gold.cut.json"
    secs += yosys(f"{lib}; read_json {aligned}; " + cut_script("gold", top, il, js), out, "prep_gold")
    evert(js)
    return il, js, secs, trusted, level, swapped


def eqy_config(out, gold_il, gate_il, top, recodes, gold_j, gate_j, seq):
    L = ["[options]", "", "[gold]", f"read_rtlil {gold_il}", "", "[gate]", f"read_rtlil {gate_il}", ""]
    _, gm = top_module(gold_j)
    _, hm = top_module(gate_j)
    applied, dropped = {}, {}
    for sig, rows in recodes.items():
        gw, hw = gm["netnames"].get(sig), hm["netnames"].get(sig)
        if not gw or not hw:
            continue
        if any(len(a) != len(gw["bits"]) or len(b) != len(hw["bits"]) for a, b in rows):
            dropped[sig] = f"width gold {len(gw['bits'])} gate {len(hw['bits'])} vs table {len(rows[0][0])}/{len(rows[0][1])}"
            continue
        L += [f"[recode {top} {sig}]"] + [f"{a} {b}" for a, b in rows] + [""]
        applied[sig] = len(rows)
    if dropped:
        L += ["[match *]"] + [f"gold-nomatch {s}\ngate-nomatch {s}" for s in dropped] + [""]
    L += ["[collect *]", "join eqy_d.*", "join eqy_k.*", "join hb_*", "group eqy_c.*", ""]
    L += ["[strategy sat]", "use sat", f"depth {CONFIG['sat_depth']}", ""]
    if seq:
        L += ["[strategy seq]", "use sat", f"depth {CONFIG['seq_depth']}", "",
              "[strategy pdr]", "use sby", "engine abc pdr", f"timeout {CONFIG['pdr_timeout_s']}", ""]
    cfg = out / "equiv.eqy"
    cfg.write_text("\n".join(L) + "\n")
    return cfg, applied, dropped


def run_eqy(out, cfg):
    wd = out / "eqy"
    if wd.exists():
        shutil.rmtree(wd)
    rc, secs = run([tool("eqy"), "-f", "-j", str(CONFIG["jobs"]), "-d", wd, cfg], out / "eqy.log")
    t = (out / "eqy.log").read_text(errors="replace")
    proved = re.findall(r"Successfully proved equivalence of partition (\S+)", t)
    failed = re.findall(r"Failed to prove equivalence of partition (\S+)", t)
    by = collections.Counter(re.findall(r"Proved equivalence of partition '\S+' using strategy '(\w+)'", t))
    status = {}
    for p in failed:
        sf = sorted((wd / "strategies" / p).glob("*/status"))
        status[p] = " ".join(f"{s.parent.name}={s.read_text().split()[0] if s.read_text().split() else '?'}"
                             for s in sf)
    hard_fail = [p for p, s in status.items() if re.search(r"=FAIL", s)]
    return {"rc": rc, "seconds": secs, "partitions": len(proved) + len(failed), "proved": len(proved),
            "proved_by": dict(by), "failed": failed[:40], "failed_status": dict(list(status.items())[:40]),
            "n_failed": len(failed), "counterexample": hard_fail[:40],
            "equivalent": "Successfully proved designs equivalent" in t and rc == 0, "log": str(out / "eqy.log"),
            "error": next(iter(re.findall(r"\] \w+: (ERROR: .*)", t)), None)}


def lut_victim(js, dst, k=None):
    """Negative control: a copy of the netlist with the INIT of one LUT inverted (or, without LUTs, one INV made a
    buffer).  Returns (path, description) or None."""
    j = json.loads(Path(js).read_text())
    _, m = top_module(j)
    luts = sorted(n for n, c in m["cells"].items() if re.fullmatch(r"LUT[1-6]", c["type"])
                  and re.fullmatch(r"[01]+", str(c.get("parameters", {}).get("INIT", ""))))
    invs = sorted(n for n, c in m["cells"].items() if c["type"] == "INV")
    if luts:
        victim = luts[(len(luts) // 2 if k is None else k) % len(luts)]
        c = m["cells"][victim]
        c["parameters"]["INIT"] = str(c["parameters"]["INIT"]).translate(str.maketrans("01", "10"))
        what = f"INIT of {c['type']} {victim} inverted"
    elif invs:
        victim = invs[(len(invs) // 2 if k is None else k) % len(invs)]
        m["cells"][victim]["type"] = "BUFG"
        what = f"INV {victim} replaced by a buffer"
    else:
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(j))
    return dst, what


FF_TYPES = re.compile(r"FD[RSCP]E|LD[CP]E")


def pin_victim(js, dst, k=None, r=None, kind="move"):
    """Second negative control (designs with cut hard cells): a copy of the netlist in which one hard-cell input pin
    that a flip-flop drives directly is driven by another flip-flop instead.  This is the mistake the check could not
    see before 2026-11-24 (a flip-flop's class took its name from the cut pin it drives).  Returns (path, description)
    or None when no hard-cell pin is driven directly by a flip-flop."""
    j = json.loads(Path(js).read_text())
    _, m = top_module(j)
    ffq, ffd = {}, {}
    for n, c in sorted(m["cells"].items()):
        if FF_TYPES.fullmatch(c["type"]):
            q, d = c["connections"].get("Q", [None])[0], c["connections"].get("D", [None])[0]
            if isinstance(q, int):
                ffq[q], ffd[q] = n, d
    cand = []
    for n, c in sorted(m["cells"].items()):
        if c["type"] not in CONFIG["hard"]:
            continue
        dirs = c.get("port_directions", {})
        for pin, bits in sorted(c["connections"].items()):
            if dirs.get(pin) != "input" or re.search(r"CLK", pin):
                continue
            for i, b in enumerate(bits):
                if isinstance(b, int) and b in ffq:
                    cand.append((n, pin, i, b))
    if not cand:
        return None
    if kind == "swap":
        pairs = [(x, y) for x in cand for y in cand if x[0] == y[0] and x < y and x[3] != y[3]
                 and ffd[x[3]] != ffd[y[3]]]
        if not pairs:
            return None
        (n, p1, i1, b1), (_, p2, i2, b2) = pairs[(len(pairs) // 2 if k is None else k) % len(pairs)]
        m["cells"][n]["connections"][p1][i1], m["cells"][n]["connections"][p2][i2] = b2, b1
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(j))
        return dst, (f"{p1}[{i1}] and {p2}[{i2}] of {m['cells'][n]['type']} {n} swapped (flip-flops {ffq[b1]}, "
                     f"{ffq[b2]})")
    n, pin, i, b = cand[(len(cand) // 2 if k is None else k) % len(cand)]
    used = set(x for x in m["cells"][n]["connections"][pin] if isinstance(x, int))
    others = [q for q in sorted(ffq) if q not in used and ffd[q] != ffd[b] and ffd[q] != b]
    if not others:
        return None
    q = others[(len(others) // 2 if r is None else r) % len(others)]
    m["cells"][n]["connections"][pin][i] = q
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(j))
    return dst, (f"{pin}[{i}] of {m['cells'][n]['type']} {n} moved from flip-flop {ffq[b]} to flip-flop {ffq[q]}")


def prove(out, top, gold_js, gate_js, recodes, seq):
    """Cut the state of both sides, write the EQY project and run it."""
    gold_il, gate_il, names = named_pair(out, gold_js, gate_js, skip=set(recodes))
    stateful = bool(recodes or names["unmatched_gold"]["n"] or names["unmatched_gate"]["n"])
    cfg, applied, dropped = eqy_config(out, gold_il, gate_il, top, recodes, json.loads(Path(gold_js).read_text()),
                                       json.loads(Path(gate_js).read_text()), seq or stateful)
    return run_eqy(out, cfg), names, {"recoded": applied, "unmatched": list(dropped)}


def negctl_record(nc, ne, none="no LUT or INV in the netlist"):
    if nc is None:
        return {"what": none, "detected": None, "possible": False}
    return {"what": nc[1], "detected": True if ne["counterexample"] else (False if ne["equivalent"] else None),
            "partitions_failed": ne["n_failed"],
            "counterexamples": len(ne["counterexample"]), "error": ne.get("error")}


def status_of(rec):
    e, n = rec["eqy"], rec["names"]
    if rec["pass"]:
        return "PROVEN"
    if e["counterexample"] or not rec["hard"]["ok"] or not n["init"]["ok"] or n["n_pins_mismatch"]:
        return "FAILED"
    if e["rc"] == "timeout":
        return "TIMEOUT"
    if e["equivalent"] and (rec.get("negctl", {}).get("detected") is False
                            or rec.get("negctl_pin", {}).get("detected") is False):
        return "FAILED"
    return "UNPROVEN"


def summarize(rec):
    e, hard, n = rec["eqy"], rec["hard"], rec["names"]
    lines = [f"equiv {rec['mode']} {rec['top']}: {rec['status']} "
             f"({e['proved']}/{e['partitions']} partitions, {rec['seconds']} s"
             + (f", gold level {rec['gold_level']}" if rec.get("gold_level") else "") + ")"]
    if e.get("error"):
        lines.append(f"  EQY {e['error']}")
    if e["rc"] == "timeout":
        lines.append(f"  EQY stopped at the time limit ({CONFIG['timeout_s']} s, OFX_EQUIV_TIMEOUT)")
    lines.append(f"  state: {n['matched']} register bits ({n['registers']} registers) matched by name and cut, next-state "
                 f"function and clock of each proven for every state"
                 + (f"; {n['merged']} of them duplicated or merged on one side" if n["merged"] else ""))
    if n["const"]:
        lines.append(f"  {n['const']} register bits that only one side has are taken as constant (proposed by opt_dff -sat, "
                     f"proven here: their D equals the constant for every state): {', '.join(n['const_examples'][:4])}")
    if n["free_gold"] or n["free_gate"]:
        lines.append(f"  register bits that only one side has and that opt removes as unused: gold {n['free_gold']}, gate "
                     f"{n['free_gate']}; replaced by free inputs of that side, so everything is proven for any value of them")
    if n["sim_proposals"]:
        lines.append(f"  {n['sim_proposals']} register correspondences for bits without a common name were proposed by random "
                     f"simulation ({CONFIG['sim_cycles']} cycles) and are proven like the named ones")
    if n["dead_gold"] or n["dead_gate"]:
        lines.append(f"  register bits without a counterpart that drive nothing that is compared, ignored: gold "
                     f"{n['dead_gold']}, gate {n['dead_gate']}")
    ug, uh = n["unmatched_gold"], n["unmatched_gate"]
    if ug["n"] or uh["n"]:
        lines.append(f"  state without a common name, kept and proven by induction: gold {ug['n']} bits "
                     f"(e.g. {', '.join(ug['examples'][:3])}), gate {uh['n']} bits (e.g. {', '.join(uh['examples'][:3])})")
    if ug["no_init"]:
        lines.append(f"  WEAK: {ug['no_init']} of the unmatched gold register bits have no initial value; EQY treats an "
                     f"undefined gold value as don't care, so the proof of what depends on them can be vacuous")
    if n["n_pins_const_unconnected"]:
        lines.append(f"  hard-cell input pins tied to constants on one side and unconnected on the other, not compared: "
                     f"{n['n_pins_const_unconnected']} (e.g. {', '.join(n['pins_const_unconnected'][:3])})")
    if n["n_pins_gold_open"]:
        lines.append(f"  hard-cell input pins the gold side leaves open (any value allowed) and the gate side drives, not "
                     f"compared: {n['n_pins_gold_open']} (e.g. {', '.join(n['pins_gold_open'][:3])})")
    if n["n_pins_mismatch"]:
        lines.append(f"  HARD-CELL PIN MISMATCH ({n['n_pins_mismatch']}): " + "; ".join(n["pins_mismatch"][:5]))
    if e["proved_by"]:
        lines.append("  proved by strategy: " + ", ".join(f"{k} {v}" for k, v in sorted(e["proved_by"].items())))
    if e["n_failed"]:
        lines.append(f"  unproven partitions ({e['n_failed']}): " + ", ".join(
            f"{p} [{e['failed_status'].get(p, '')}]" for p in e["failed"][:10]))
    if e["counterexample"]:
        lines.append(f"  COUNTEREXAMPLE in {len(e['counterexample'])} partition(s): " + ", ".join(e["counterexample"][:10])
                     + f" (traces under {Path(e['log']).parent / 'eqy' / 'strategies'})")
    if hard["cells"]:
        lines.append("  blackboxed (cut, ports proven, parameters compared): " + ", ".join(
            f"{v} {k} ({CONFIG['why'][CONFIG['hard'][k]]})" for k, v in sorted(hard["cells"].items())))
    if hard.get("lutram_violations"):
        lines.append(f"  LUT-RAM DECODE CHECK FAILED ({len(hard['lutram_violations'])}): "
                     + "; ".join(hard["lutram_violations"][:5]))
    for k in ("missing_gate", "missing_gold", "type_mismatch", "param_mismatch"):
        if hard[k]:
            lines.append(f"  hard-block {k.replace('_', ' ')}: {hard[k][:5]}{' ...' if len(hard[k]) > 5 else ''}")
    if hard.get("width_unused"):
        lines.append(f"  block RAM port widths the netlist gives as 0 (port unused) and the bitstream decodes as a width, "
                     f"not compared: {hard['width_unused']}")
    if rec.get("trusted"):
        lines.append("  trusted (run on the gold side to line up the cut points): " + "; ".join(rec["trusted"]))
    ini = n["init"]
    lines.append(f"  power-up values: {ini['compared_bits']} register bits compared, {ini['n_mismatches']} differ"
                 + (f": {ini['mismatches'][:5]}" if ini["n_mismatches"] else ""))
    if rec.get("fsm"):
        f = rec["fsm"]
        if f["recoded"]:
            lines.append("  FSMs re-encoded by yosys, matched with EQY recode: " + ", ".join(
                f"{k} ({v} states)" for k, v in f["recoded"].items()))
        if f["unmatched"]:
            lines.append("  FSMs left unmatched (sequential strategies): " + ", ".join(f["unmatched"]))
    if rec.get("negctl"):
        c = rec["negctl"]
        lines.append(f"  negative control ({c['what']}): "
                     + {True: "detected (counterexample)", False: "NOT DETECTED", None: "no result"}[c["detected"]])
    if rec.get("negctl_pin"):
        c = rec["negctl_pin"]
        lines.append(f"  negative control, hard-cell pin ({c['what']}): "
                     + ("not applicable" if c.get("possible") is False else
                        {True: "detected (counterexample)", False: "NOT DETECTED", None: "no result"}[c["detected"]]))
    if rec.get("notes"):
        lines += [f"  note: {x}" for x in rec["notes"]]
    return "\n".join(lines)


def finish(out, rec, t0):
    rec["seconds"] = round(time.time() - t0, 1)
    n = rec["names"]
    rec["init"] = n["init"]
    rec["pass"] = bool(rec["eqy"]["equivalent"] and rec["hard"]["ok"] and n["init"]["ok"] and not n["n_pins_mismatch"]
                       and rec.get("negctl", {"detected": True})["detected"] is True
                       and ("negctl_pin" not in rec or rec["negctl_pin"].get("possible") is False
                            or rec["negctl_pin"]["detected"] is True))
    rec["status"] = status_of(rec)
    (out / "equiv.json").write_text(json.dumps(rec, indent=1) + "\n")
    s = summarize(rec)
    (out / "summary.txt").write_text(s + "\n")
    print(s, flush=True)
    return 0 if rec["pass"] else 1


def check_models(j, what):
    left = {k: v for k, v in unknown_cells(j).items()}
    if left:
        sys.exit(f"equiv: {what} has cells without a model and not in the hard-block list: {dict(left)}")


def cmd_synth(a):
    out = Path(a.out).resolve()
    if CONFIG["dry_run"] and not a.run:
        print(f"[dry] equiv synth {a.top}: gold RTL ({a.read or gold_reads(a.log)}) vs gate {a.json} -> {out}")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    reads = a.read or gold_reads(a.log)
    gate_types = collections.Counter(c["type"] for c in cells_of(a.json).values())
    gate_il, gate_js, _ = prep_gate(out, a.top, Path(a.json).resolve())
    gold_il, gold_js, _, trusted, level, swapped = prep_gold_rtl(out, a.top, reads, gate_types,
                                                                 gate_js.with_suffix(".hard.json"), a.gold, a.log,
                                                                 cwd=a.cwd)
    gold, gate = side_json(out, "gold"), side_json(out, "gate")
    check_models(gate, "gate")
    check_models(gold, "gold")
    gold_hard = json.loads(Path(gold_js.with_suffix(".hard.json")).read_text())
    gate_hard = json.loads(Path(gate_js.with_suffix(".hard.json")).read_text())
    rec = {"mode": "synth", "top": a.top, "gold": reads, "gold_level": level, "gate": str(a.json), "trusted": trusted,
           "hard": compare_hard(gold_hard, gate_hard), "notes": []}
    if swapped:
        rec["notes"].append(f"block RAM ports A/B exchanged on the gold side to match the netlist: {', '.join(swapped)}")
    rc = fsm_recodes(a.log) if level == "rtl" else {}
    rec["eqy"], rec["names"], rec["fsm"] = prove(out, a.top, gold_js, gate_js, rc, a.seq)
    if a.negctl:
        nc = lut_victim(a.json, out / "negctl" / "negctl.json")
        ne = None
        if nc:
            _, njs, _ = prep_gate(out / "negctl", a.top, nc[0])
            ne = prove(out / "negctl", a.top, gold_js, njs, rc, a.seq)[0]
        rec["negctl"] = negctl_record(nc, ne)
        if gate_hard and hard_cells(gate_hard):
            nc = pin_victim(a.json, out / "negctl_pin" / "negctl.json")
            ne = None
            if nc:
                _, njs, _ = prep_gate(out / "negctl_pin", a.top, nc[0])
                ne = prove(out / "negctl_pin", a.top, gold_js, njs, rc, a.seq)[0]
            rec["negctl_pin"] = negctl_record(nc, ne, "no hard-cell input pin driven directly by a flip-flop")
    return finish(out, rec, t0)


def bel_key(bel):
    """nextpnr-xilinx BEL 'SLICE_X4Y122/BFF' or 'RAMB36_X0Y23/RAMB36E1' -> (site, bel)."""
    site, _, b = bel.partition("/")
    return site, b


def ramb18_sites(routed):
    """RAMB18 sites of the RAMB18E1 cells nextpnr placed (flow/b2n_bram.py keeps such a tile as two RAMB18E1)."""
    _, rm = top_module(json.loads(Path(routed).read_text()))
    return " ".join(sorted(bel_key(c["attributes"]["NEXTPNR_BEL"])[0] for c in rm["cells"].values()
                           if c["type"].startswith("RAMB18E1") and "NEXTPNR_BEL" in c.get("attributes", {})))


def ramb36_norm(js):
    """bits: block RAM pins the primitive does not use in its mode.  A RAMB36E1 without cascade (RAM_EXTENSION_x NONE, the primitive's default) does not use address bit 15 of
    that port; yosys ties it to 0, the bitstream leaves the pin at its tile default (decoded 1).  It is set to 0 on
    both sides and RAM_EXTENSION_x written out, so that the parameter is compared.  Returns the number of pins."""
    mp = js.with_suffix(".mapped.json")
    j = json.loads(mp.read_text())
    _, m = top_module(j)
    n = 0
    for c in m["cells"].values():
        if c["type"] in ("RAMB36E1", "RAMB18E1"):
            mode = norm_param(c["parameters"].get("RAM_MODE", "TDP"))
            c["parameters"]["RAM_MODE"] = c["parameters"].get("RAM_MODE", "TDP")
            web = c["connections"].get("WEBWE")
            if mode == "TDP" and web and len(web) in (4, 8):
                for i in range(len(web) // 2, len(web)):
                    n += web[i] != "0"
                    web[i] = "0"
        if c["type"] != "RAMB36E1":
            continue
        for port, par in (("ADDRARDADDR", "RAM_EXTENSION_A"), ("ADDRBWRADDR", "RAM_EXTENSION_B")):
            ext = norm_param(c["parameters"].get(par, "NONE"))
            c["parameters"][par] = c["parameters"].get(par, "NONE")
            bits = c["connections"].get(port)
            if ext == "NONE" and bits and len(bits) == 16:
                n += bits[15] != "0"
                bits[15] = "0"
    mp.write_text(json.dumps(j))
    return n


def b2n_decode(out, a):
    """Bitstream -> netlist with flow/bit2netlist.sh (bit2fasm + fasm2bels), decode only."""
    conn = CONFIG["b2n_conn_dir"] / f"conn_{a.part}.db"
    rel = lambda p: os.path.relpath(Path(p).resolve(), ROOT)
    env = dict(os.environ, OUT=rel(out), PART=a.part, CONN_DB=rel(conn), B2N_TOP=a.top, B2N_XDC=rel(a.xdc),
               ICAP_SITES=a.icap_sites, B2N_RAMB18_SITES=ramb18_sites(a.routed))
    if a.family:
        env["FAMILY"] = a.family
    log = out / "b2n.log"
    t0 = time.time()
    with open(log, "w") as f:
        rc = subprocess.run(["bash", str(CONFIG["b2n"]), "b2n", str(Path(a.bit).resolve()), "-", "-"], cwd=ROOT,
                            env=env, stdout=f, stderr=subprocess.STDOUT, timeout=CONFIG["timeout_s"]).returncode
    if rc != 0:
        sys.exit(f"equiv: bitstream decode failed ({log}): " + log.read_text(errors="replace").strip().splitlines()[-1])
    return out / "b2n" / "design.v", round(time.time() - t0, 1)


def add_ff_names(net, dst):
    """A copy of the yosys netlist with a name eqy_ff.<cell> on every flip-flop output (bits mode: the same cell
    names are found again in the decoded netlist through the placement, so every flip-flop is a match point)."""
    j = json.loads(Path(net).read_text())
    name, m = top_module(j)
    j["modules"] = {name: m}
    for n, c in m["cells"].items():
        if re.fullmatch(r"FD[RSCP]E|LD[CP]E", c["type"]):
            q = c["connections"].get("Q", [None])[0]
            if isinstance(q, int):
                m["netnames"][f"eqy_ff.{n}"] = {"hide_name": 0, "bits": [q], "attributes": {"keep": "00000000000000000000000000000001"}}
    dst.write_text(json.dumps(j))
    return dst


def vid(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name) else "\\" + name + " "


def srl16_inits(fasm):
    """{(tile, LUT letter): INIT} of the LUTs the bitstream configures as SRL16 (features <L>LUT.SRL and .SMALL): the
    16 INIT bits are stored twice each in LUT INIT[63:32].  fasm2bels returns INIT 0 for its SRLC16E."""
    val, small = {}, set()
    for ln in Path(fasm).read_text().splitlines():
        m = re.match(r"(\w+)\.SLICEM_X[01]\.([A-D])LUT\.INIT\[(\d+):(\d+)\]\s*=\s*\d+'b([01]+)", ln)
        if m:
            val[m.group(1), m.group(2)] = int(m.group(5), 2) << int(m.group(4))
        m = re.match(r"(\w+)\.SLICEM_X[01]\.([A-D])LUT\.SMALL", ln)
        if m:
            small.add((m.group(1), m.group(2)))
    out = {}
    for k in small:
        v = val.get(k, 0) >> 32
        if all(((v >> (2 * i)) & 1) == ((v >> (2 * i + 1)) & 1) for i in range(16)):
            out[k] = sum(((v >> (2 * i)) & 1) << i for i in range(16))
    return out


def name_decoded(design_v, routed, synth_json, dst):
    """Give the decoded netlist the yosys netlist's names at its match points, from the placement nextpnr recorded
    (NEXTPNR_BEL of every cell): each flip-flop output gets an alias wire with the yosys register name, each hard
    cell the yosys instance name.  The names only choose where EQY cuts; every matched pair is still proven."""
    _, rm = top_module(json.loads(Path(routed).read_text()))
    _, sm = top_module(json.loads(Path(synth_json).read_text()))
    bitname = {}
    for n, w in sorted(sm["netnames"].items(), key=lambda x: (bool(x[1].get("hide_name")), x[0])):
        if n in sm["ports"]:
            continue
        for i, b in enumerate(w["bits"]):
            if isinstance(b, int) and b not in bitname and not w.get("hide_name"):
                bitname[b] = (n, i)
    ff_at, hard_at = {}, {}
    for n, c in rm["cells"].items():
        bel = c.get("attributes", {}).get("NEXTPNR_BEL")
        if not bel:
            continue
        site, b = bel_key(bel)
        base = n.split("/")[0]
        sc = sm["cells"].get(base)
        if sc is None:
            continue
        if re.fullmatch(r"FD[RSCP]E|LD[CP]E", sc["type"]):
            q = sc["connections"].get("Q", [None])[0]
            if isinstance(q, int):
                ff_at[(site, b)] = (f"eqy_ff.{base}", 0)
        elif sc["type"] in CONFIG["hard"] and CONFIG["hard"][sc["type"]] != "LUTRAM":
            hard_at.setdefault((site, sc["type"]), base)
    lines = Path(design_v).read_text().splitlines()
    fasm = Path(design_v).with_name("design.fasm")
    srl = srl16_inits(fasm) if fasm.exists() else {}
    nsrl = 0
    for k, ln in enumerate(lines):
        s = re.match(r"^\s+\)\s+(\w+_X\d+Y\d+)_SLICE_X\d+Y\d+_([A-D])6SRL\s*\(\s*$", ln)
        if s and (s.group(1), s.group(2)) in srl and k >= 2 and "SRLC16E" in lines[k - 2] and ".INIT(" in lines[k - 1]:
            new = f"    .INIT(16'h{srl[s.group(1), s.group(2)]:04x})"
            nsrl += lines[k - 1].strip() != new.strip()
            lines[k - 1] = new
    typ, inst, assigns, nren = None, None, collections.defaultdict(dict), 0
    for k, ln in enumerate(lines):
        m = re.match(r"^\s+([A-Z][A-Z0-9_]*)\s+(?:#\(|(\S+)\s*\()\s*$", ln)
        if m:
            typ, inst = m.group(1), m.group(2)
        m2 = re.match(r"^\s+\)\s+(\S+)\s*\(\s*$", ln)
        if m2:
            inst = m2.group(1)
        if inst and typ in CONFIG["hard"] and (m or m2):
            s = re.search(r"_((?:RAMB36|RAMB18|DSP48|ICAP|BSCAN|STARTUP|MMCME2_ADV|PLLE2_ADV|XADC|DNA_PORT|SLICE)"
                          r"_X\d+Y\d+)_", inst + "_")
            name = hard_at.get((s.group(1), typ)) if s else None
            if name:
                lines[k] = ln.replace(inst, vid(name), 1)
                nren += 1
                inst = None
        q = re.match(r"^\.Q\((\S+)\),?$", ln.strip())
        if q and inst and re.fullmatch(r"FD[RSCP]E|LD[CP]E", typ or ""):
            s = re.search(r"_(SLICE_X\d+Y\d+)_([A-D]5?)_", inst)
            hit = ff_at.get((s.group(1), s.group(2) + "FF")) if s else None
            if hit:
                assigns[hit[0]][hit[1]] = q.group(1)
    end = max(i for i, ln in enumerate(lines) if ln.strip() == "endmodule")
    add = []
    for n, bits in sorted(assigns.items()):
        w = sm["netnames"][n]
        off = w.get("offset", 0)
        if len(w["bits"]) == 1:
            add += [f"  (* keep *) wire {vid(n)};", f"  assign {vid(n)} = {bits[0]};"]
        else:
            add.append(f"  (* keep *) wire [{len(w['bits']) - 1 + off}:{off}] {vid(n)};")
            add += [f"  assign {vid(n)}[{i + off}] = {src};" for i, src in sorted(bits.items())]
    Path(dst).write_text("\n".join(lines[:end] + add + lines[end:]) + "\n")
    return {"srl16_init": nsrl, "ff_named": sum(len(b) for b in assigns.values()), "ff_placed": len(ff_at),
            "hard_named": nren,
            "hard_placed": len(set(hard_at.values()))}


def cmd_bits(a):
    out = Path(a.out).resolve()
    if CONFIG["dry_run"] and not a.run:
        print(f"[dry] equiv bits {a.top}: gold {a.json} vs gate decoded from {a.bit} (fasm2bels) -> {out}")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    notes = []
    dsp = sum(1 for c in cells_of(a.json).values() if c["type"] == "DSP48E1")
    if dsp:
        rec = {"mode": "bits", "top": a.top, "pass": False, "status": "NOT RUN",
               "error": f"fasm2bels has no DSP_L/DSP_R tile model; the netlist has {dsp} DSP48E1 (docs/qor-vivado.md)"}
        (out / "equiv.json").write_text(json.dumps(rec, indent=1) + "\n")
        print(f"equiv bits {a.top}: NOT RUN ({rec['error']})")
        return 2
    if not a.icap_sites:
        rm = top_module(json.loads(Path(a.routed).read_text()))[1]
        a.icap_sites = " ".join(sorted(bel_key(c["attributes"]["NEXTPNR_BEL"])[0] for c in rm["cells"].values()
                                       if c["type"].startswith("ICAP") and "NEXTPNR_BEL" in c.get("attributes", {})))
    design_v, dsecs = b2n_decode(out, a)
    notes.append(f"decode (bit2fasm + fasm2bels) {dsecs} s")
    kept = re.search(r"block RAM tiles kept as two RAMB18 \(netlist placement\): (\d+)",
                     (out / "b2n.log").read_text(errors="replace"))
    if kept and int(kept.group(1)):
        notes.append(f"{kept.group(1)} block RAM tiles decoded as two RAMB18E1 where fasm2bels would merge them into a "
                     f"RAMB36E1 (the netlist placed a RAMB18E1 in each half; flow/b2n_bram.py)")
    thru = re.search(r"block RAM halves merged through buffer LUTs: (\d+) tiles, (\d+) pins",
                     (out / "b2n.log").read_text(errors="replace"))
    if thru and int(thru.group(1)):
        notes.append(f"{thru.group(1)} RAMB36 decoded as one block RAM although the lower and upper half of "
                     f"{thru.group(2)} of their pins have different sources: each pair is equal through LUTs whose "
                     f"decoded INIT is a buffer of one input (LUT route-throughs; flow/b2n_bram.py, b2n/fasm2bels.log)")
    b2nlog = (out / "b2n.log").read_text(errors="replace")
    lstat = re.search(r"LUT-RAM slices (\d+), checks (\d+), violations (\d+), netlist differences (\d+), "
                      r"inverted write clock (\d+), write enable on CE (\d+)", b2nlog)
    lviol = re.findall(r"^FAIL b2n (LUT-RAM check FAILED .*)$", b2nlog, re.M)
    named_v = out / "decoded_named.v"
    ffj = add_ff_names(a.json, out / "synth_ffnames.json")
    nm = name_decoded(design_v, a.routed, ffj, named_v)
    import b2n_lutram
    gold_loc = b2n_lutram.gold_locator(top_module(json.loads(Path(a.routed).read_text()))[1]["cells"])
    _, gold_js, _ = prep_gate(out, a.top, ffj, name="gold", lram=gold_loc)
    _, gate_js, _ = prep_gate(out, a.top, named_v, name="gate", verilog=True, lram=b2n_lutram.gate_locate,
                              lram_physical=True)
    lg, lh = (json.loads((out / f"{s}.lram.json").read_text()) for s in ("gold", "gate"))
    r36 = [int((out / f"{s}.ramb36.txt").read_text()) for s in ("gold", "gate")]
    if any(r36):
        notes.append(f"block RAM pins the primitive does not use in its mode, set to 0 on both sides (RAMB36E1 address "
                     f"bit 15 without cascade, upper half of WEBWE in TDP mode): netlist {r36[0]}, decoded {r36[1]} "
                     f"pins were not 0 (flow/equiv.py ramb36_norm)")
    if lg["cells"] or lh["cells"]:
        notes.append(f"LUT-RAM as memory copies with one read port each (flow/b2n_lutram.py), named by the LUT that "
                     f"holds them: netlist {lg['cells']} cells {lg['types']} -> {lg['copies']} copies, decoded "
                     f"{lh['cells']} cells {lh['types']} -> {lh['copies']} copies; copies whose output drives nothing: "
                     f"{lg['dropped_unused']} / {lh['dropped_unused']}; address bits constant on both ports removed: "
                     f"{lg['bits_reduced']} / {lh['bits_reduced']}"
                     + f"; decoded copies whose write address is the slice's, not the decoded primitive's: "
                       f"{lh['wa_from_slice']}"
                     + (f"; decoder checks of the LUT-RAM slices: {lstat.group(2)} on {lstat.group(1)} slices, "
                        f"{lstat.group(5)} with an inverted write clock, {lstat.group(6)} with the write enable on CE"
                        if lstat else ""))
        if lstat and int(lstat.group(4)):
            notes.append(f"{lstat.group(4)} LUT-RAM pins where the decoded netlist's primitive differs from the slice "
                         f"(b2n/fasm2bels.log 'netlist differs'): the write address of the decoded cell is not the D "
                         f"LUT's; the check uses the slice's write address, design.v is wrong there for simulation")
        for s, st in (("netlist", lg), ("decoded", lh)):
            if st["unlocated"]:
                lviol.append(f"LUT-RAM copies of the {s} side without a LUT location or write address: "
                             f"{len(st['unlocated'])}, e.g. {st['unlocated'][:3]}")
    gate = side_json(out, "gate")
    check_models(gate, "decoded netlist")
    notes.append(f"names from the nextpnr placement: {nm['ff_named']} of {nm['ff_placed']} flip-flops, "
                 f"{nm['hard_named']} of {nm['hard_placed']} hard cells")
    if nm["srl16_init"]:
        notes.append(f"INIT of {nm['srl16_init']} SRLC16E taken from the FASM decoded from the bitstream (LUT INIT[63:32], "
                     f"each bit stored twice); fasm2bels returns 0 for it")
    gold_hard = json.loads(Path(gold_js.with_suffix(".hard.json")).read_text())
    gate_hard = json.loads(Path(gate_js.with_suffix(".hard.json")).read_text())
    rec = {"mode": "bits", "top": a.top, "gold": str(a.json), "gate": str(design_v), "bit": str(a.bit),
           "hard": compare_hard(gold_hard, gate_hard, True), "notes": notes}
    if lviol or not lstat:
        rec["hard"]["lutram_violations"] = lviol or ["decoder LUT-RAM check did not run (no 'LUT-RAM slices' line)"]
        rec["hard"]["ok"] = False
    rec["eqy"], rec["names"], _ = prove(out, a.top, gold_js, gate_js, {}, a.seq)
    if a.negctl:
        nc = lut_victim(ffj, out / "negctl" / "negctl.json")
        ne = None
        if nc:
            _, ngold_js, _ = prep_gate(out / "negctl", a.top, nc[0], name="gold", lram=gold_loc)
            ne = prove(out / "negctl", a.top, ngold_js, gate_js, {}, a.seq)[0]
            nc = (nc[0], nc[1] + " in the yosys netlist")
        rec["negctl"] = negctl_record(nc, ne)
        if hard_cells(gold_hard):
            nc = pin_victim(ffj, out / "negctl_pin" / "negctl.json")
            ne = None
            if nc:
                _, ngold_js, _ = prep_gate(out / "negctl_pin", a.top, nc[0], name="gold", lram=gold_loc)
                ne = prove(out / "negctl_pin", a.top, ngold_js, gate_js, {}, a.seq)[0]
                nc = (nc[0], nc[1] + " in the yosys netlist")
            rec["negctl_pin"] = negctl_record(nc, ne, "no hard-cell input pin driven directly by a flip-flop")
    return finish(out, rec, t0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth", help="RTL vs the yosys netlist")
    s.add_argument("--read", help="yosys frontend commands for the RTL (default: taken from --log)")
    s.add_argument("--cwd", default=str(ROOT), help="directory the synthesis ran in (relative sources, $readmemh files)")
    s.add_argument("--log", help="yosys log of the synthesis run (frontend commands, FSM re-encodings)")
    s.add_argument("--gold", choices=["auto", "rtl", "coarse"], default="auto",
                   help="gold side: RTL after prep (rtl), or RTL through the run's synth_xilinx up to fine (coarse); auto: "
                        "coarse when the netlist has inferred BRAM/LUTRAM/DSP, else rtl")
    b = sub.add_parser("bits", help="the yosys netlist vs the netlist decoded from the bitstream")
    b.add_argument("--routed", required=True, help="nextpnr --write JSON (NEXTPNR_BEL of every cell)")
    b.add_argument("--bit", required=True)
    b.add_argument("--xdc", required=True, help="input XDC (top-level port names for fasm2bels)")
    b.add_argument("--part", required=True)
    b.add_argument("--family")
    b.add_argument("--icap-sites", default="", help="ICAPE2 sites to add to the decoded netlist (bit2netlist.sh)")
    for x in (s, b):
        x.add_argument("--top", required=True)
        x.add_argument("--json", required=True, help="yosys netlist (write_json)")
        x.add_argument("--out", required=True)
        x.add_argument("--negctl", action="store_true",
                       help="also run a negative control: the INIT of one LUT inverted must give a counterexample")
        x.add_argument("--seq", action="store_true", help="always add the sequential strategies")
        x.add_argument("--run", action="store_true")
    s.set_defaults(fn=cmd_synth)
    b.set_defaults(fn=cmd_bits)
    a = ap.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
