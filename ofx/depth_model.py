"""Placement-free depth model of a yosys JSON netlist (a copy of flow/synth_depth.py's analyse / summary, kept
self-contained for ofx): the arrival time of every register / hard-block input from the cell arcs below plus a
fixed figure per net. A ranking model, not an Fmax. Used by synth_depth = "auto" to decide between two mappings."""
import json
import re
import statistics
import sys
import threading
from pathlib import Path

MODEL = {"net": 0.50, "lut": 0.124, "muxf": 0.25, "carry_in": 0.50, "carry_ci_co": 0.114, "carry_ci_o": 0.33,
         "ff_q": 0.456, "ram_q": 2.454, "ram_q_reg": 0.882, "lutram_q": 1.30, "lutram_a": 0.124, "srl_q": 1.5,
         "dsp_ab_p": 3.84, "dsp_pcin_p": 1.52, "dsp_c_p": 1.60, "dsp_q_p": 0.43, "dsp_q_m": 1.70, "dsp_q_ab": 4.0}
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


def top_module(js, top=None):
    mods = json.loads(Path(js).read_text())["modules"]
    if top and top in mods:
        return mods[top]
    for m in mods.values():
        if pint(m.get("attributes", {}).get("top", 0)):
            return m
    return max(mods.values(), key=lambda m: len(m.get("cells", {})))


def endpoints(m):
    M = MODEL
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
    zero = (0.0, 0)

    def best(c, ports):
        r = None
        for p in ports:
            for b in c["connections"].get(p, []):
                a = arr(b)
                if a is not None and (r is None or a[0] > r[0]):
                    r = a
        return r

    def add(a, d):
        return (a[0] + d + M["net"], a[1] + 1)

    def arr(bit):
        if not isinstance(bit, int):
            return None
        if bit not in driver:
            return zero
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
            r = add(a, M["lut"]) if a else None
        elif t in ("MUXF7", "MUXF8", "MUXF9"):
            a = best(c, ins)
            r = (a[0] + M["muxf"], a[1] + 1) if a else None
        elif t == "CARRY4":
            cand = []
            ci = best(c, ["CI"])
            if ci:
                cand.append((ci[0] + (M["carry_ci_co"] if port == "CO" else M["carry_ci_o"]), ci[1] + 1))
            cy = best(c, ["CYINIT"])
            if cy:
                cand.append(add(cy, M["carry_in"] + 0.03 * idx))
            for p in ("S", "DI"):
                bits = c["connections"].get(p, [])
                for i in range(min(idx + 1, len(bits))):
                    a = arr(bits[i])
                    if a:
                        cand.append(add(a, M["carry_in"] + 0.03 * (idx - i)))
            r = max(cand, key=lambda x: x[0]) if cand else None
        elif FF_RE.match(t):
            r = (M["ff_q"] + M["net"], 1)
        elif RAMB_RE.match(t):
            reg = pint(par.get("DOA_REG" if port.startswith(("DOA", "DOPA")) else "DOB_REG", 0))
            r = ((M["ram_q_reg"] if reg else M["ram_q"]) + M["net"], 1)
        elif LUTRAM_RE.match(t):
            a = best(c, [p for p in ins if p.startswith(("A", "DPRA", "RADDR", "ADDR")) and not p.startswith("WADDR")])
            ra = add(a, M["lutram_a"]) if a else None
            rq = (M["lutram_q"] + M["net"], 1)
            r = max([x for x in (ra, rq) if x], key=lambda x: x[0])
        elif SRL_RE.match(t):
            r = (M["srl_q"] + M["net"], 1)
        elif t == "DSP48E1":
            if pint(par.get("PREG", 1)) and port in ("P", "PCOUT", "CARRYOUT"):
                r = (M["dsp_q_p"] + M["net"], 1)
            else:
                cand = []
                if pint(par.get("MREG", 1)):
                    cand.append((M["dsp_q_m"] + M["net"], 1))
                else:
                    for p, reg in (("A", "AREG"), ("B", "BREG")):
                        if pint(par.get(reg, 1)):
                            cand.append((M["dsp_q_ab"] + M["net"], 1))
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
                    cand.append((a[0] + M["dsp_pcin_p"], a[1] + 1))
                r = max(cand, key=lambda x: x[0]) if cand else None
        elif t in ("IBUF", "BUFG", "OBUF", "BUFGCTRL"):
            r = None
        else:
            r = (M["ff_q"] + M["net"], 1)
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
                pins = [p for p in pins if p.startswith(("D", "WE", "WADDR", "ADDRD", "A"))]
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
                    ends.append(a[0])
    return ends


def worst_mean(js, top=None, n=50):
    """Mean model arrival (ns) of the n worst endpoints, or None when the netlist has none. Runs in a thread with a
    large stack: the arrival recursion is as deep as the longest combinational path."""
    res = {}

    def work():
        try:
            res["ends"] = sorted(endpoints(top_module(js, top)), reverse=True)[:n]
        except Exception as e:
            res["error"] = e

    old, old_stack = sys.getrecursionlimit(), threading.stack_size()
    sys.setrecursionlimit(max(old, 1000000))
    threading.stack_size(512 * 1024 * 1024)
    try:
        t = threading.Thread(target=work)
        t.start()
        t.join()
    finally:
        threading.stack_size(old_stack)
        sys.setrecursionlimit(old)
    if "error" in res:
        raise res["error"]
    return statistics.mean(res["ends"]) if res["ends"] else None
