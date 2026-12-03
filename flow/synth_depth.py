"""Synthesis for Fmax (logic depth, retiming, register absorption, fanout), docs/wip/synthesis-depth.md.

  synth_depth.py synth  --designs rv_soc bram rv_big rv_mul --recipes base syn2 ... [--run]   yosys, one at a time
  synth_depth.py depth  --designs ... --recipes base syn2 [--vivado]      placement-free depth / carry tables
  synth_depth.py vref   --designs ...                                     Vivado's own netlists (vivado/build_synref.tcl)
  synth_depth.py absorb --designs ...                                     block RAM / DSP48E1 register use, ours vs Vivado
  synth_depth.py table  --recipes dq dq_syn2 --seeds 1 2 3                exact-import Fmax against the current recipe

Recipes are flow/synth_timing.py option sets (same cache, build/qor/synx/synth/<design>/<key>). The "current recipe"
of a design is `base` (rv_mul: with the DSP pipeline draft, as the cb_all2_dq benches use). Placement + Vivado timer:
flow/sd_bench.py (variants sd_<recipe>, cb_all2 arguments).
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qor_bench
import synth_timing as st
from build_openxc7 import tool
import exact_mode

ROOT = qor_bench.ROOT

CONFIG = {
    "out": ROOT / "build" / "qor" / "syndepth",
    "win": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado"),
    "designs": {"rv_soc": 5, "bram": 5, "rv_big": 5, "rv_mul": 5, "hft_tick": 4},
    "extra_designs": {"hft_tick": {"src": "designs/hft/hft_tick", "top": "hft_tick"}},
    "dspq_default": {"rv_mul"},
    "control": {"rv_soc": "ua_dxy", "bram": "ua_dxy", "rv_big": "ua_dxy", "rv_mul": "ua_dxy_dq", "hft_tick": "cb_all2"},
    "model": {"net": 0.50, "lut": 0.124, "muxf": 0.25, "carry_in": 0.50, "carry_ci_co": 0.114, "carry_ci_o": 0.33,
              "ff_q": 0.456, "ram_q": 2.454, "ram_q_reg": 0.882, "lutram_q": 1.30, "lutram_a": 0.124, "srl_q": 1.5,
              "dsp_ab_p": 3.84, "dsp_pcin_p": 1.52, "dsp_c_p": 1.60, "dsp_q_p": 0.43, "dsp_q_m": 1.70, "dsp_q_ab": 4.0},
}
qor_bench.CONFIG["designs"].update(CONFIG["extra_designs"])

X1CAL = {"scratch": "abc9.xaiger 1", "lutlib": "flat200", "W": 450}
RAMLIB = ROOT / "build" / "qor" / "syndepth" / "lib" / "ramb_arr.v"
RA = f"read_verilog -lib -specify -overwrite {RAMLIB}"
RECIPES = {
    "base": {},
    "dq": {"dspq": True},
    "syn2": dict(X1CAL, abc9_script="syn2"),
    "dq_syn2": dict(X1CAL, abc9_script="syn2", dspq=True),
    "x1cal": dict(X1CAL),
    "syn2x2": dict(X1CAL, abc9_script="sd_syn2x2"),
    "syn2c16": dict(X1CAL, abc9_script="sd_syn2c16"),
    "syn2nomfs": dict(X1CAL, abc9_script="sd_syn2nomfs"),
    "syn2b": dict(X1CAL, abc9_script="sd_syn2b"),
    "sopb": dict(X1CAL, abc9_script="sd_sopb"),
    "blut": dict(X1CAL, abc9_script="sd_blut"),
    "syn2rep": dict(X1CAL, abc9_script="sd_syn2rep"),
    "syn2w300": dict(X1CAL, abc9_script="syn2", W=300),
    "syn2w700": dict(X1CAL, abc9_script="syn2", W=700),
    "syn2dff": dict(X1CAL, abc9_script="syn2", dff=True),
    "dq_syn2dff": dict(X1CAL, abc9_script="syn2", dff=True, dspq=True),
    "syn2rt": dict(X1CAL, abc9_script="syn2", retime="full"),
    "syn2cm6": dict(X1CAL, abc9_script="syn2", sd_carry_min=6),
    "syn2cm10": dict(X1CAL, abc9_script="syn2", sd_carry_min=10),
    "dq_syn2cm6": dict(X1CAL, abc9_script="syn2", sd_carry_min=6, dspq=True),
    "syn2nocarry": dict(X1CAL, abc9_script="syn2", flags="-nocarry"),
    "syn2ra": dict(X1CAL, abc9_script="syn2", pre_abc=RA),
    "dq_syn2ra": dict(X1CAL, abc9_script="syn2", pre_abc=RA, dspq=True),
    "x1calra": dict(X1CAL, pre_abc=RA),
    "syn2racm6": dict(X1CAL, abc9_script="syn2", pre_abc=RA, sd_carry_min=6),
    "dq_syn2racm6": dict(X1CAL, abc9_script="syn2", pre_abc=RA, sd_carry_min=6, dspq=True),
    "syn2rc": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=2150),
    "dq_syn2rc": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=2150, dspq=True),
    "syn2rc13": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=1300),
    "dq_syn2rc13": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=1300, dspq=True),
    "syn2rc07": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=700),
    "dq_syn2rc07": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=700, dspq=True),
    "syn2rc07n": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=700, sd_maxlut=6),
    "dq_syn2rc07n": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=700, sd_maxlut=6, dspq=True),
    "syn2ns": dict(X1CAL, abc9_script="sd_syn2ns"),
    "syn2rcdff": dict(X1CAL, abc9_script="sd_syn2ns", sd_ramdly=2150, dff=True),
}
st.SCRIPTS.update({
    "sd_syn2ns": "+&syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs",
    "sd_syn2x2": "+&scorr; &sweep; &syn2; &syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs",
    "sd_syn2c16": "+&scorr; &sweep; &syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -C 16 -v; &mfs",
    "sd_syn2nomfs": "+&scorr; &sweep; &syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -v",
    "sd_syn2b": "+&scorr; &sweep; &syn2; &b; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs",
    "sd_sopb": "+&scorr; &sweep; &syn2; &sopb; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs",
    "sd_blut": "+&scorr; &sweep; &syn2; &blut; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs",
    "sd_syn2rep": "+&scorr; &sweep; &syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -v; &mfs; &ps; &dch -f -r; "
                  "&if {W} {D} {R} -v; &mfs",
})


def recipe_opts(design, recipe):
    o = dict(RECIPES[recipe])
    if design in CONFIG["dspq_default"]:
        o["dspq"] = True
    return o


def synth(design, recipe, dry):
    """One yosys run through synth_timing.synth (its cache); returns its meta record."""
    o = recipe_opts(design, recipe)
    cm = o.pop("sd_carry_min", None)
    ramdly = o.pop("sd_ramdly", None)
    maxlut = o.pop("sd_maxlut", None)
    name = f"sd__{design}__{recipe}"
    if ramdly:
        o["pre_abc"] = ramdly_pre(ramdly)
    st.VARIANTS[name] = {k: v for k, v in o.items() if k in st.DEFAULTS}
    st.CONFIG["period_ns"] = CONFIG["designs"][design]
    if cm or ramdly or maxlut:
        orig = st.script

        def script_sd(top, oo, period_ps, clkbuf_pass=None):
            s = orig(top, oo, period_ps, clkbuf_pass)
            sx = f"synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
            if cm:
                mm = re.search(re.escape(sx) + r" -run (\w*):map_luts", s)
                assert mm, "carry_min needs the split map_luts form"
                s = (s[:mm.start()] + f"{sx} -run {mm.group(1)}:fine; techmap -map +/techmap.v t:$alu r:Y_WIDTH<{cm} %i; "
                     f"opt -fast; {sx} -run fine:map_luts" + s[mm.end():])
            if ramdly:
                mm = re.search(r"; abc9 -W \d+( -dff)?; clean", s)
                assert mm, "ramdly needs the split map_luts form"
                s = (s[:mm.end() - len("; clean")] + f"; techmap -map {RAMDLY_DIR / 'sd_ramdly_unmap.v'} t:SD_RAMDLY; "
                     f"script {RAMDLY_DIR / 'sd_ramdly_restore_v4.ys'}; clean" + s[mm.end():])
            if maxlut:
                mm = re.search(r"; abc9 -W \d+", s)
                assert mm, "maxlut needs the split map_luts form"
                s = s[:mm.end()] + f" -maxlut {maxlut}" + s[mm.end():]
            return s

        st.script = script_sd
        try:
            return st.synth(design, name, dry)
        finally:
            st.script = orig
    return st.synth(design, name, dry)


RAMDLY_DIR = ROOT / "build" / "qor" / "syndepth" / "lib"
RAMDLY_UNSET = "32'd1717986918"


def ramdly_files():
    """Writes the techmap files from the RAMB port / parameter lists of yosys's cells_sim.v (once)."""
    mp, un, rs = (RAMDLY_DIR / n for n in ("sd_ramdly_map_v3.v", "sd_ramdly_unmap.v", "sd_ramdly_restore_v4.ys"))
    if mp.exists() and un.exists() and rs.exists():
        return
    RAMDLY_DIR.mkdir(parents=True, exist_ok=True)
    src = (Path(tool("yosys")).resolve().parent.parent / "share" / "yosys" / "xilinx" / "cells_sim.v").read_text()
    maps, allp = [], []
    for name in ("RAMB18E1", "RAMB36E1"):
        t = re.search(r"(?ms)^module " + name + r"\b.*?^endmodule", src).group(0)
        hdr = t[:t.index(");")]
        ports = re.findall(r"(?m)^\s*(?:\(\*[^)]*\*\)\s*)*(input|output)\s*(\[[^\]]+\])?\s*(\w+)", hdr)
        params = re.findall(r"(?m)^\s*parameter\s+(?:integer\s+|real\s+)?(?:\[[^\]]+\]\s*)?(\w+)\s*=", t)
        allp += [p for p in params if p not in allp]
        dly = [p for p in ports if p[0] == "output" and p[2].startswith(("DOADO", "DOBDO", "DOPADOP", "DOPBDOP"))]
        L = [f"(* techmap_celltype = \"$__SD_{name}\" *)",
             f"module sd_ramdly_{name.lower()} (" + ", ".join(p[2] for p in ports) + ");"]
        L += [f"  {d} {r} {n};" for d, r, n in ports]
        L += [f"  parameter {p} = {RAMDLY_UNSET};" for p in params]
        L += [f"  wire {r} sd_{n};" for _, r, n in dly]
        conn = ", ".join(f".{n}(sd_{n})" if (d, r, n) in dly else f".{n}({n})" for d, r, n in ports)
        L += [f"  {name} #(" + ", ".join(f".{p}({p})" for p in params) + f") _TECHMAP_REPLACE_ ({conn});"]
        for _, r, n in dly:
            w = int(re.match(r"\[(\d+):", r).group(1)) + 1
            L += [f"  SD_RAMDLY sd_d_{n}_{i} (.A(sd_{n}[{i}]), .Y({n}[{i}]));" for i in range(w)]
        maps.append("\n".join(L + ["endmodule", ""]))
    mp.write_text("\n".join(maps))
    un.write_text("module SD_RAMDLY(input A, output Y);\n  assign Y = A;\nendmodule\n")
    rs.write_text("".join(f"setparam -unset {p} t:RAMB18E1 t:RAMB36E1 %u r:{p}={RAMDLY_UNSET} %i\n" for p in allp)
                  + "setundef -undriven -undef t:RAMB18E1 t:RAMB36E1 %u %ci1 w:* %i\n")


def ramdly_pre(ps):
    ramdly_files()
    lib = RAMDLY_DIR / f"sd_ramdly_lib_{ps}.v"
    if not lib.exists():
        lib.write_text(f"(* abc9_box, lib_whitebox *)\nmodule SD_RAMDLY(input A, output Y);\n  assign Y = A;\n"
                       f"  specify\n    (A => Y) = {ps};\n  endspecify\nendmodule\n")
    return (f"read_verilog -lib -specify {lib}; chtype -map RAMB18E1 $__SD_RAMB18E1; chtype -map RAMB36E1 $__SD_RAMB36E1; "
            f"techmap -map {RAMDLY_DIR / 'sd_ramdly_map_v3.v'} t:$__SD_RAMB18E1 t:$__SD_RAMB36E1; clean")


def netlist(design, recipe):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        r = synth(design, recipe, True)
    js = Path(r["json"])
    return js if js.exists() and (js.parent / "meta.json").exists() else None



LUT_RE = re.compile(r"^(LUT[1-6]|INV)$")
FF_RE = re.compile(r"^(FD[RSCP]E(_1)?|LD[CP]E)$")
LUTRAM_RE = re.compile(r"^(RAM\d+[MX]\d*[SD]?(_1)?|RAM[DS]\d+(E)?)$")
SRL_RE = re.compile(r"^SRL(C32E|16E)$")
RAMB_RE = re.compile(r"^RAMB(18|36)E1$")


def pint(v, default=0):
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v and set(v) <= set("01"):
        return int(v, 2)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def top_module(js):
    mods = json.loads(Path(js).read_text())["modules"]
    for n, m in mods.items():
        if pint(m.get("attributes", {}).get("top", 0)):
            return m
    return max(mods.values(), key=lambda m: len(m.get("cells", {})))


def analyse(js):
    """Arrival per net bit under CONFIG['model']: (ns, cells, luts, carry4s, start). Returns the endpoint list."""
    M = CONFIG["model"]
    m = top_module(js)
    cells = m["cells"]
    driver = {}
    for name, c in cells.items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            if dirs.get(p) == "output":
                for i, b in enumerate(bits):
                    if isinstance(b, int):
                        driver[b] = (name, p, i)
    memo = {}
    sys.setrecursionlimit(1000000)
    ZERO = (0.0, 0, 0, 0, "port")

    def best(c, ports, extra=0.0):
        r = None
        for p in ports:
            for b in c["connections"].get(p, []):
                a = arr(b)
                if a is not None and (r is None or a[0] > r[0]):
                    r = a
        return r

    def add(a, d, cell=1, lut=0, carry=0, net=True):
        return (a[0] + d + (M["net"] if net else 0.0), a[1] + cell, a[2] + lut, a[3] + carry, a[4])

    def arr(bit):
        if not isinstance(bit, int):
            return None
        if bit not in driver:
            return ZERO
        if bit in memo:
            return memo[bit]
        memo[bit] = None
        name, port, idx = driver[bit]
        c = cells[name]
        t = c["type"]
        par = c.get("parameters", {})
        dirs = c.get("port_directions", {})
        ins = [p for p in c["connections"] if dirs.get(p) == "input"]
        r = None
        if LUT_RE.match(t):
            a = best(c, ins)
            r = add(a, M["lut"], lut=1) if a else None
        elif t in ("MUXF7", "MUXF8", "MUXF9"):
            a = best(c, ins)
            r = (a[0] - M["net"] + M["muxf"] + M["net"], a[1] + 1, a[2], a[3], a[4]) if a else None
        elif t == "CARRY4":
            j = idx
            cand = []
            ci = best(c, ["CI"])
            if ci:
                d = M["carry_ci_co"] if port == "CO" else M["carry_ci_o"]
                cand.append((ci[0] - M["net"] + d + M["net"], ci[1] + 1, ci[2], ci[3] + 1, ci[4]))
            cy = best(c, ["CYINIT"])
            if cy:
                cand.append(add(cy, M["carry_in"] + 0.03 * j, carry=1))
            for p in ("S", "DI"):
                bits = c["connections"].get(p, [])
                for i in range(min(j + 1, len(bits))):
                    a = arr(bits[i])
                    if a:
                        cand.append(add(a, M["carry_in"] + 0.03 * (j - i), carry=1))
            r = max(cand, key=lambda x: x[0]) if cand else None
        elif FF_RE.match(t):
            r = (M["ff_q"] + M["net"], 1, 0, 0, name)
        elif RAMB_RE.match(t):
            reg = pint(par.get("DOA_REG" if port.startswith("DOA") or port.startswith("DOPA") else "DOB_REG", 0))
            r = ((M["ram_q_reg"] if reg else M["ram_q"]) + M["net"], 1, 0, 0, name)
        elif LUTRAM_RE.match(t):
            a = best(c, [p for p in ins if p.startswith(("A", "DPRA", "RADDR", "ADDR")) and not p.startswith("WADDR")])
            ra = add(a, M["lutram_a"], lut=1) if a else None
            rq = (M["lutram_q"] + M["net"], 1, 0, 0, name)
            r = max([x for x in (ra, rq) if x], key=lambda x: x[0])
        elif SRL_RE.match(t):
            r = (M["srl_q"] + M["net"], 1, 0, 0, name)
        elif t == "DSP48E1":
            if pint(par.get("PREG", 1)) and port in ("P", "PCOUT", "CARRYOUT"):
                r = (M["dsp_q_p"] + M["net"], 1, 0, 0, name)
            else:
                cand = []
                if pint(par.get("MREG", 1)):
                    cand.append((M["dsp_q_m"] + M["net"], 1, 0, 0, name))
                else:
                    for p, reg in (("A", "AREG"), ("B", "BREG")):
                        if pint(par.get(reg, 1)):
                            cand.append((M["dsp_q_ab"] + M["net"], 1, 0, 0, name))
                        else:
                            a = best(c, [p])
                            if a:
                                cand.append(add(a, M["dsp_ab_p"]))
                if not pint(par.get("CREG", 1)):
                    a = best(c, ["C"])
                    if a:
                        cand.append(add(a, M["dsp_c_p"]))
                a = best(c, ["PCIN"])
                if a:
                    cand.append((a[0] - M["net"] + M["dsp_pcin_p"] + M["net"], a[1] + 1, a[2], a[3], a[4]))
                r = max(cand, key=lambda x: x[0]) if cand else None
        elif t in ("IBUF", "BUFG", "OBUF", "BUFGCTRL"):
            r = None
        else:
            r = (M["ff_q"] + M["net"], 1, 0, 0, name)
        memo[bit] = r
        return r

    ends = []
    for name, c in cells.items():
        t = c["type"]
        dirs = c.get("port_directions", {})
        par = c.get("parameters", {})
        if FF_RE.match(t):
            pins = [p for p in ("D", "CE", "R", "S") if p in c["connections"]]
        elif RAMB_RE.match(t) or LUTRAM_RE.match(t) or SRL_RE.match(t):
            pins = [p for p in c["connections"] if dirs.get(p) == "input" and "CLK" not in p and p not in ("C", "WCLK")]
            if LUTRAM_RE.match(t):
                pins = [p for p in pins if p.startswith(("D", "WE", "WADDR", "ADDRD", "A")) or p in ("WE",)]
        elif t == "DSP48E1":
            pins = []
            for p, reg in (("A", "AREG"), ("B", "BREG"), ("C", "CREG")):
                if pint(par.get(reg, 1)) or (p != "C" and pint(par.get("MREG", 1))):
                    pins.append(p)
            if pint(par.get("PREG", 1)) and not pins:
                pins = ["A", "B", "C", "PCIN"]
        else:
            continue
        for p in pins:
            for b in c["connections"].get(p, []):
                a = arr(b)
                if a and a[1] > 0:
                    ends.append((a[0] - M["net"] if False else a[0], a[1], a[2], a[3], a[4], f"{name}/{p}", t))
    return m, ends


def carry_chains(m):
    """CARRY4 chains (CO[3] -> CI) and what they are: sum outputs used (adder / counter) or carry only (compare)."""
    cells = m["cells"]
    c4 = {n: c for n, c in cells.items() if c["type"] == "CARRY4"}
    used = Counter()
    for n, c in cells.items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            if dirs.get(p) == "input":
                for b in bits:
                    if isinstance(b, int):
                        used[b] += 1
    co3 = {}
    for n, c in c4.items():
        b = c["connections"].get("CO", [None] * 4)
        if len(b) == 4 and isinstance(b[3], int):
            co3[b[3]] = n
    nxt, has_prev = {}, set()
    for n, c in c4.items():
        ci = c["connections"].get("CI", [None])[0]
        if ci in co3:
            nxt[co3[ci]] = n
            has_prev.add(n)
    chains = []
    for n in c4:
        if n in has_prev:
            continue
        ch = [n]
        while ch[-1] in nxt:
            ch.append(nxt[ch[-1]])
        o_cells = sum(1 for x in ch if any(isinstance(b, int) and used[b] for b in c4[x]["connections"].get("O", [])))
        chains.append((len(ch), o_cells))
    add = [c for c in chains if c[1] > 0]
    cmp_ = [c for c in chains if c[1] == 0]
    return {"carry4": len(c4), "chains": len(chains), "sum_chains": len(add), "sum_carry4": sum(c[1] for c in chains),
            "cmp_chains": len(cmp_), "cmp_carry4": sum(c[0] - c[1] for c in chains),
            "short_chains": sum(1 for c in chains if c[0] <= 2), "max_len": max((c[0] for c in chains), default=0)}


def summary(js, n=50):
    m, ends = analyse(js)
    ends.sort(key=lambda e: -e[0])
    top = ends[:n]
    cnt = Counter(c["type"] for c in m["cells"].values())
    lut = sum(v for k, v in cnt.items() if LUT_RE.match(k))
    ff = sum(v for k, v in cnt.items() if FF_RE.match(k))
    w = ends[0] if ends else None
    hist = Counter(e[1] - 1 for e in ends)
    return {"lut": lut, "ff": ff, "muxf": cnt.get("MUXF7", 0) + cnt.get("MUXF8", 0), "carry": carry_chains(m),
            "max_est": w[0] if w else None, "worst": w,
            "top_est": statistics.mean(e[0] for e in top) if top else None,
            "top_cells": statistics.mean(e[1] - 1 for e in top) if top else None,
            "top_lut": statistics.mean(e[2] for e in top) if top else None,
            "top_carry": statistics.mean(e[3] for e in top) if top else None,
            "max_levels": max(hist) if hist else None,
            "over": {k: sum(1 for e in ends if e[0] > k) for k in (4.0, 5.0, 6.0)}, "ends": len(ends)}



def vref_dir(design):
    return CONFIG["win"] / "build" / "syndepth" / design


def vref_json(design, run=True):
    d = vref_dir(design)
    out = CONFIG["out"] / "vref" / f"{design}.json"
    if out.exists():
        return out
    if not (d / "netlist.v").exists() or not run:
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    top = qor_bench.CONFIG["designs"][design]["top"]
    txt = (d / "netlist.v").read_text(errors="replace")
    mods = re.split(r"(?m)^(?=module\s)", txt)
    for i, mod in enumerate(mods):
        hdr_end = mod.find(");")
        pairs = re.findall(r"\.(\S+?)\s*\(\s*(\S+?)\s*\)", mod[:hdr_end]) if hdr_end > 0 and mod.startswith("module") else []
        if not pairs:
            continue
        hdr = re.sub(r"\.(\S+?)\s*\(\s*(\S+?)\s*\)", r"\1 ", mod[:hdr_end])
        body = mod[hdr_end:]
        extra = []
        for ext, inner in pairs:
            m2 = re.search(r"(?m)^\s*(input|output)\s*(\[[^\]]+\])?\s*" + re.escape(inner) + r"\s*;", body)
            assert m2, f"{design}: no direction for {inner}"
            rng = m2.group(2) or ""
            body = body[:m2.start()] + f"\n  {m2.group(1)} {rng} {ext} ;\n  wire {rng} {inner} ;" + body[m2.end():]
            extra.append(f"  assign {inner}  = {ext} ;" if m2.group(1) == "input" else f"  assign {ext}  = {inner} ;")
        k = body.rfind("endmodule")
        mods[i] = hdr + body[:k] + "\n".join(extra) + "\n" + body[k:]
    src = out.with_suffix(".v")
    src.write_text("".join(mods))
    ys = (f"read_verilog -lib -specify +/xilinx/cells_sim.v; read_verilog -lib +/xilinx/cells_xtra.v; read_verilog {src}; "
          f"hierarchy -top {top}; flatten; opt_clean; write_json -selected {out}")
    r = subprocess.run([tool("yosys"), "-q", "-p", ys], capture_output=True, text=True)
    if r.returncode or not out.exists():
        print(f"{design}: yosys could not read Vivado's netlist: {(r.stderr or r.stdout)[-400:]}")
        return None
    return out


def hard_regs_ours(js):
    m = top_module(js)
    rows = []
    for n, c in m["cells"].items():
        par = c.get("parameters", {})
        if RAMB_RE.match(c["type"]):
            rows.append((c["type"], {k: pint(par.get(k, 0)) for k in ("DOA_REG", "DOB_REG")}))
        elif c["type"] == "DSP48E1":
            rows.append(("DSP48E1", {k: pint(par.get(k, 1)) for k in ("AREG", "BREG", "CREG", "MREG", "PREG")}))
    return rows


def hard_regs_vivado(design):
    f = vref_dir(design) / "hard_regs.txt"
    if not f.exists():
        return None
    rows = []
    for ln in f.read_text().splitlines():
        p = ln.split("\t")
        kv = dict(x.split("=", 1) for x in p[2:])
        keys = ("DOA_REG", "DOB_REG") if p[1].startswith("RAMB") else ("AREG", "BREG", "CREG", "MREG", "PREG")
        rows.append((p[1], {k: pint(kv.get(k, "0")) for k in keys}))
    return rows


def fmt_regs(rows):
    if rows is None:
        return "-"
    c = Counter((t, tuple(sorted((k, v) for k, v in d.items() if v))) for t, d in rows)
    return "; ".join(f"{n} x {t}" + (" (" + " ".join(f"{k}={v}" for k, v in regs) + ")" if regs else " (no registers)")
                     for (t, regs), n in sorted(c.items())) or "none"



def fanout_split(js_in, js_out, min_fanout, max_copies):
    """Each flip-flop whose Q has >= min_fanout load pins gets one copy per carry chain it feeds (through the chain's
    S / DI LUTs or directly); the original keeps every other load. Copies have the original's D / C / CE / R nets
    (same control set), the same INIT, and `keep`. Returns the statistics."""
    j = json.loads(Path(js_in).read_text())
    name = next(n for n, m in j["modules"].items() if pint(m.get("attributes", {}).get("top", 0)))
    m = j["modules"][name]
    cells = m["cells"]
    loads, driver = {}, {}
    for n, c in cells.items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            for i, b in enumerate(bits):
                if not isinstance(b, int):
                    continue
                if dirs.get(p) == "output":
                    driver[b] = (n, p, i)
                elif dirs.get(p) == "input":
                    loads.setdefault(b, []).append((n, p, i))
    root = {n: n for n, c in cells.items() if c["type"] == "CARRY4"}

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for n in list(root):
        ci = cells[n]["connections"].get("CI", [None])[0]
        if isinstance(ci, int) and ci in driver and driver[ci][0] in root and driver[ci][1] == "CO":
            root[find(n)] = find(driver[ci][0])

    def chain_of(cell):
        c = cells[cell]
        if c["type"] == "CARRY4":
            return find(cell)
        if LUT_RE.match(c["type"]):
            for b in c["connections"].get("O", []):
                for (n2, p2, _) in loads.get(b, []):
                    if cells[n2]["type"] == "CARRY4" and p2 in ("S", "DI", "CYINIT"):
                        return find(n2)
        return None

    nbit = max([b for c in cells.values() for bits in c["connections"].values() for b in bits if isinstance(b, int)]
               + [b for nn in m.get("netnames", {}).values() for b in nn["bits"] if isinstance(b, int)]) + 1
    stats = {"split_ffs": 0, "copies": 0, "max_fanout_before": 0, "max_fanout_after": 0, "names": []}
    for n in [n for n, c in cells.items() if FF_RE.match(c["type"])]:
        c = cells[n]
        q = c["connections"]["Q"][0]
        ld = loads.get(q, [])
        stats["max_fanout_before"] = max(stats["max_fanout_before"], len(ld))
        if len(ld) < min_fanout or pint(c.get("attributes", {}).get("keep", 0)):
            stats["max_fanout_after"] = max(stats["max_fanout_after"], len(ld) if len(ld) < min_fanout else 0)
            continue
        groups = {}
        for l in ld:
            groups.setdefault(chain_of(l[0]), []).append(l)
        chains = sorted((k for k in groups if k is not None), key=lambda k: -len(groups[k]))[:max_copies]
        if not chains or (len(chains) == 1 and None not in groups):
            continue
        if None not in groups and len(groups) == len(chains):
            chains = chains[1:]
        stats["split_ffs"] += 1
        stats["names"].append(n)
        for k, ch in enumerate(chains):
            nb = nbit
            nbit += 1
            cc = json.loads(json.dumps(c))
            cc["connections"]["Q"] = [nb]
            cc.setdefault("attributes", {})["keep"] = "00000000000000000000000000000001"
            cells[f"{n}$fo{k}"] = cc
            m.setdefault("netnames", {})[f"{n}$fo{k}$q"] = {"hide_name": 1, "bits": [nb], "attributes": {}}
            for (n2, p2, i2) in groups[ch]:
                cells[n2]["connections"][p2][i2] = nb
            stats["copies"] += 1
            stats["max_fanout_after"] = max(stats["max_fanout_after"], len(groups[ch]))
        rest = len(ld) - sum(len(groups[ch]) for ch in chains)
        stats["max_fanout_after"] = max(stats["max_fanout_after"], rest)
    Path(js_out).parent.mkdir(parents=True, exist_ok=True)
    Path(js_out).write_text(json.dumps(j))
    return stats


def cmd_fanout(a):
    reg = CONFIG["out"] / "netlists.json"
    extra = json.loads(reg.read_text()) if reg.exists() else {}
    for d in a.designs:
        for r in a.recipes:
            src = netlist(d, r)
            if not src:
                print(f"{d} {r}: no netlist")
                continue
            name = f"{r}_{a.name}" if r != "base" else a.name
            out = CONFIG["out"] / "fanout" / d / name / src.name
            s = fanout_split(src, out, a.min_fanout, a.max_copies)
            extra.setdefault(name, {})[d] = str(out)
            print(f"{d} {name}: {s['split_ffs']} flip-flops split, +{s['copies']} FF copies, max FF fanout "
                  f"{s['max_fanout_before']} -> {s['max_fanout_after']} (split FFs) {out}")
            (out.parent / "split.json").write_text(json.dumps(s, indent=1) + "\n")
    reg.write_text(json.dumps(extra, indent=1) + "\n")



def exact_fmax(name, period):
    f = CONFIG["win"] / "build" / "exact" / name / "slack.txt"
    exact_mode.seen(f.parent)
    stf = f.parent / "status.txt"
    if not f.exists() or not stf.exists() or not stf.read_text().startswith("rc 0"):
        return None
    m = re.search(r"^wns_noicap (-?[0-9.]+)", f.read_text(), re.M)
    return 1000.0 / (period - float(m.group(1))) if m else None


def exact_name(design, variant, seed):
    return f"{design}_{qor_bench.ptag(CONFIG['designs'][design])}_{variant}_s{seed}_exact"


def cmd_table(a):
    print("| recipe | design | control s1 / s2 / s3 MHz | recipe s1 / s2 / s3 MHz | % per seed | mean % |")
    print("|---|---|---|---|---|---|")
    for r in a.recipes:
        allp = []
        dmeans = []
        for d in a.designs:
            per = CONFIG["designs"][d]
            ctl = a.control or CONFIG["control"][d]
            c = [exact_fmax(exact_name(d, ctl, s), per) for s in a.seeds]
            var = ("cb2_syn2_dq" if d in CONFIG["dspq_default"] else "cb2_syn2") if r == "syn2" else f"sd_{r}"
            v = [exact_fmax(exact_name(d, var, s), per) for s in a.seeds]
            if not any(v):
                continue
            pc = [100 * (y / x - 1) if x and y else None for x, y in zip(c, v)]
            ok = [p for p in pc if p is not None]
            allp += ok
            f = lambda xs, nd=2: " / ".join("-" if x is None else f"{x:+.1f}" if nd == 1 else f"{x:.2f}" for x in xs)
            dm = statistics.mean(ok) if ok else None
            if dm is not None:
                dmeans.append(dm)
            print(f"| {r} | {d} | {f(c)} | {f(v)} | {f(pc, 1)} | {'-' if dm is None else f'{dm:+.1f}'} |")
        if allp:
            t = (statistics.mean(allp) / (statistics.stdev(allp) / len(allp) ** 0.5)) if len(allp) > 2 and statistics.stdev(allp) else float("nan")
            print(f"| {r} | all | | | n = {len(allp)} runs, t = {t:.1f} | mean of design means "
                  f"{statistics.mean(dmeans):+.1f}, worst design {min(dmeans):+.1f} |")


def cmd_equiv(a):
    """Sequential miter of a recipe netlist against the base netlist, proved by ABC dprove
    (flow/synth_timing_equiv.py); for designs without a firmware testbench (bram, hft_tick)."""
    import synth_timing_equiv as eq
    reg = CONFIG["out"] / "netlists.json"
    extra = json.loads(reg.read_text()) if reg.exists() else {}
    for d in a.designs:
        gold = netlist(d, "base")
        for r in a.recipes:
            gate = extra.get(r, {}).get(d) or netlist(d, r)
            if not gold or not gate:
                print(f"{d} {r}: missing netlist")
                continue
            gj = json.loads(Path(gate).read_text())
            gm = next(m for m in gj["modules"].values() if pint(m.get("attributes", {}).get("top", 0)))
            ref = top_module(gold)["cells"]
            dropped = 0
            for n, c in gm["cells"].items():
                if RAMB_RE.match(c["type"]) and n in ref:
                    for p in [p for p in c["connections"] if p not in ref[n]["connections"]]:
                        del c["connections"][p]
                        c.get("port_directions", {}).pop(p, None)
                        dropped += 1
            out = CONFIG["out"] / "equiv" / d / (r + ("_norm" if dropped else ""))
            out.mkdir(parents=True, exist_ok=True)
            if dropped:
                gate = out / "gate.norm.json"
                gate.write_text(json.dumps(gj))
            res = eq.check_seq(out, eq.prep_side(gold, "gold", out), eq.prep_side(gate, "gate", out))
            res["ramb_ports_dropped"] = dropped
            print(f"{d} {r}: {res}", flush=True)


def cmd_ofx_files(a):
    """The data files of the `ofx` draft option synth_depth (docs/drafts/ofx-synth-depth.md), written to --out
    (ofx/synth_depth in the draft) under fixed names: the LUT model and the ABC script of recipe syn2. With
    --ram-delay N also the four files of the block RAM delay boxes (recipes syn2rc*; not used by the draft patch,
    their ABC script is the one without "&scorr; &sweep")."""
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = ["lut_flat200.v", "abc_depth.abc"]
    (out / "lut_flat200.v").write_text(st.lutlib_file("flat200").read_text())
    (out / "abc_depth.abc").write_text(st.abc_script_file("sd_syn2ns" if a.ram_delay else "syn2", 450, None).read_text())
    if a.ram_delay:
        ramdly_pre(a.ram_delay)
        names += ["ramdly_lib.v", "ramdly_map.v", "ramdly_unmap.v", "ramdly_restore.ys"]
        (out / "ramdly_lib.v").write_text((RAMDLY_DIR / f"sd_ramdly_lib_{a.ram_delay}.v").read_text())
        (out / "ramdly_map.v").write_text((RAMDLY_DIR / "sd_ramdly_map_v3.v").read_text())
        (out / "ramdly_unmap.v").write_text((RAMDLY_DIR / "sd_ramdly_unmap.v").read_text())
        (out / "ramdly_restore.ys").write_text((RAMDLY_DIR / "sd_ramdly_restore_v4.ys").read_text())
    print(f"{out}: " + ", ".join(f"{n} {(out / n).stat().st_size} B" for n in names))


def cells_sig(js):
    m = top_module(js)
    return Counter((c["type"], json.dumps({k: v for k, v in c.get("parameters", {}).items()}, sort_keys=True))
                   for c in m["cells"].values() if c["type"] != "$scopeinfo")


def cmd_ofx_check(a):
    """The draft option through ofx's own synthesis script: with synth_depth off the netlist has the cells of ofx's
    default script, with it on the same multiset of cell type + parameters as the same script with this file's
    --ref-recipe map_luts step (default syn2). --ofx = directory that holds the patched `ofx` package, --prefix = release install with the
    yosys plugins (read only)."""
    sys.path.insert(0, str(Path(a.ofx).resolve()))
    from ofx import defaults
    if "synth_depth" not in defaults.CONFIG["defaults"]:
        sys.exit("this ofx has no synth_depth option (docs/drafts/ofx-synth-depth.patch)")
    plugins = Path(a.prefix).expanduser() / defaults.CONFIG["plugins"]
    out = CONFIG["out"] / "ofx_chk"
    out.mkdir(parents=True, exist_ok=True)
    ok = True
    for d in a.designs:
        src = qor_bench.prepare_src(d, CONFIG["designs"][d])
        top = qor_bench.CONFIG["designs"][d]["top"]
        files = " ".join(f.name for f in qor_bench.rtl_files(src))
        sig = {}
        for name, extra in (("off", {"synth_depth": False}), ("on", {"synth_depth": True})):
            scr, loads = defaults.synth_script(dict(defaults.options({}), **extra), src / "constraints.xdc", plugins)
            js = out / f"{d}_{name}.json"
            r = subprocess.run([tool("yosys"), "-q", "-l", str(out / f"{d}_{name}.log"), "-p",
                                f"read_verilog -sv {files}; {scr.replace('{top}', top)}; write_json {js}"], cwd=src,
                               capture_output=True, text=True)
            if r.returncode:
                ok = False
                print(f"FAIL {d} {name}: yosys rc {r.returncode} ({out / (d + '_' + name + '.log')})")
                continue
            sig[name] = cells_sig(js)
        if len(sig) < 2:
            continue
        ref = cells_sig(netlist(d, a.ref_recipe)) if netlist(d, a.ref_recipe) else None
        base = cells_sig(netlist(d, "base")) if netlist(d, "base") else None
        lut = lambda s: sum(v for (t, _), v in s.items() if LUT_RE.match(t))
        same_on = ref is not None and sig["on"] == ref
        same_off = base is not None and sig["off"] == base
        ok &= same_on and same_off
        print(f"{'PASS' if same_on and same_off else 'FAIL'} {d}: off = base cells {same_off} (LUT {lut(sig['off'])}), "
              f"on = {a.ref_recipe} cells {same_on} (LUT {lut(sig['on'])}, recipe {lut(ref) if ref else '-'})")
    print("ALL PASS" if ok else "SOME FAIL")


def cmd_synth(a):
    for d in a.designs:
        for r in a.recipes:
            rec = synth(d, r, not a.run)
            if not rec.get("ok"):
                print(f"{d} {r}: ok={rec.get('ok')} {rec.get('error', '')}", flush=True)
                continue
            s = rec.get("stat") or {}
            log = (ROOT / rec["log"]).read_text(errors="replace")
            dels = re.findall(r"Del =\s*([0-9.]+)", log)
            print(f"{d} {r}: {rec.get('seconds')} s lut={s.get('luts')} ff={s.get('ffs')} carry4={s.get('carry4')} "
                  f"muxf7={s.get('muxf7')} dsp={s.get('dsp')} abc_del={dels[-1] if dels else '-'} {rec['json']}", flush=True)


def depth_row(label, js):
    s = summary(js)
    c = s["carry"]
    w = s["worst"]
    print(f"| {label} | {s['lut']} | {s['ff']} | {c['carry4']} in {c['chains']} chains ({c['sum_carry4']} with a sum output used, "
          f"{c['cmp_carry4']} carry-only; {c['short_chains']} chains of <= 2 CARRY4, longest {c['max_len']}) | {s['muxf']} | "
          f"{s['max_est']:.2f} ({w[1] - 1} cells: {w[2]} LUT, {w[3]} CARRY4) | {s['top_est']:.2f} | {s['top_cells']:.1f} | "
          f"{s['top_lut']:.1f} | {s['top_carry']:.1f} | {s['over'][4.0]} / {s['over'][5.0]} / {s['over'][6.0]} | {w[4][-28:]} -> {w[5][-28:]} |")


def cmd_depth(a):
    print("| netlist | LUT cells | FF | CARRY4 (chains) | MUXF7/8 | worst endpoint est. ns (cells) | mean est. ns, worst 50 endpoints | "
          "cells | LUT | CARRY4 | endpoints over 4 / 5 / 6 ns est. | worst endpoint |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for d in a.designs:
        if a.vivado:
            js = vref_json(d)
            if js:
                depth_row(f"{d} Vivado synth_design + opt_design", js)
        for r in a.recipes:
            js = netlist(d, r)
            if js:
                depth_row(f"{d} {r}", js)


def cmd_absorb(a):
    print("| design | ours (current recipe) | ours `dq` | Vivado synth_design |")
    print("|---|---|---|---|")
    for d in a.designs:
        o = netlist(d, "base")
        q = netlist(d, "dq")
        print(f"| {d} | {fmt_regs(hard_regs_ours(o)) if o else '-'} | {fmt_regs(hard_regs_ours(q)) if q else '-'} | "
              f"{fmt_regs(hard_regs_vivado(d))} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["synth", "depth", "absorb", "table", "fanout", "equiv", "ofx-files", "ofx-check"])
    ap.add_argument("--out", default=str(ROOT / "ofx" / "synth_depth"), help="ofx-files: target directory")
    ap.add_argument("--ofx", default=str(ROOT), help="ofx-check: directory that holds the ofx package to test")
    ap.add_argument("--prefix", default="~/ofx-test/prefix-cb2", help="ofx-check: release install with the yosys plugins")
    ap.add_argument("--ram-delay", type=int, default=0, help="ofx-files: also the block RAM delay-box files, ps (syn2rc 2150, syn2rc13 1300, syn2rc07 700)")
    ap.add_argument("--ref-recipe", default="syn2", help="ofx-check: recipe whose cells the option must reproduce")
    ap.add_argument("--min-fanout", type=int, default=16)
    ap.add_argument("--max-copies", type=int, default=4)
    ap.add_argument("--name", default="fo16", help="fanout: name of the netlist set (variant sd_<name>)")
    ap.add_argument("--designs", nargs="+", default=["rv_soc", "bram", "rv_big", "rv_mul"])
    ap.add_argument("--recipes", nargs="+", default=["base"])
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--control", default=None, help="control variant name instead of the per-design default")
    ap.add_argument("--vivado", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    {"synth": cmd_synth, "depth": cmd_depth, "absorb": cmd_absorb, "table": cmd_table, "fanout": cmd_fanout,
     "equiv": cmd_equiv, "ofx-files": cmd_ofx_files, "ofx-check": cmd_ofx_check}[a.cmd](a)


if __name__ == "__main__":
    main()
