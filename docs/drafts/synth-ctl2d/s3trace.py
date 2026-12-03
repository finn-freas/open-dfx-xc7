"""Critical-path traces under synth_depth's placement-free model (same figures as sd.analyse), with the
predecessor kept per bit, for our netlist and Vivado's, matched by register name (synth_gap's keys)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3
sd, sg = s3.sd, s3.sg
M = sd.CONFIG["model"]


def analyse(js):
    m = sd.top_module(js)
    cells = m["cells"]
    driver = {}
    for name, c in cells.items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            if dirs.get(p) == "output":
                for i, b in enumerate(bits):
                    if isinstance(b, int):
                        driver[b] = (name, p, i)
    memo, pred = {}, {}
    sys.setrecursionlimit(1000000)
    ZERO = (0.0, 0, 0, 0, "port")

    def best(c, ports):
        r, rb = None, None
        for p in ports:
            for i, b in enumerate(c["connections"].get(p, [])):
                a = arr(b)
                if a is not None and (r is None or a[0] > r[0]):
                    r, rb = a, (b, f"{p}{i}" if len(c["connections"][p]) > 1 else p)
        return r, rb

    def add(a, d, cell=1, lut=0, carry=0):
        return (a[0] + d + M["net"], a[1] + cell, a[2] + lut, a[3] + carry, a[4])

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
        r, pb = None, None
        if sd.LUT_RE.match(t):
            a, pb = best(c, ins)
            r = add(a, M["lut"], lut=1) if a else None
        elif t in ("MUXF7", "MUXF8", "MUXF9"):
            a, pb = best(c, ins)
            r = (a[0] + M["muxf"], a[1] + 1, a[2], a[3], a[4]) if a else None
        elif t == "CARRY4":
            j = idx
            cand = []
            ci, cib = best(c, ["CI"])
            if ci:
                d = M["carry_ci_co"] if port == "CO" else M["carry_ci_o"]
                cand.append(((ci[0] + d, ci[1] + 1, ci[2], ci[3] + 1, ci[4]), cib))
            cy, cyb = best(c, ["CYINIT"])
            if cy:
                cand.append((add(cy, M["carry_in"] + 0.03 * j, carry=1), cyb))
            for p in ("S", "DI"):
                bits = c["connections"].get(p, [])
                for i in range(min(j + 1, len(bits))):
                    a = arr(bits[i])
                    if a:
                        cand.append((add(a, M["carry_in"] + 0.03 * (j - i), carry=1), (bits[i], f"{p}{i}")))
            if cand:
                r, pb = max(cand, key=lambda x: x[0][0])
        elif sd.FF_RE.match(t):
            r = (M["ff_q"] + M["net"], 1, 0, 0, name)
        elif sd.RAMB_RE.match(t):
            reg = sd.pint(par.get("DOA_REG" if port.startswith(("DOA", "DOPA")) else "DOB_REG", 0))
            r = ((M["ram_q_reg"] if reg else M["ram_q"]) + M["net"], 1, 0, 0, name)
        elif sd.LUTRAM_RE.match(t):
            a, ab = best(c, [p for p in ins if p.startswith(("A", "DPRA", "RADDR", "ADDR")) and not p.startswith("WADDR")])
            ra = add(a, M["lutram_a"], lut=1) if a else None
            rq = (M["lutram_q"] + M["net"], 1, 0, 0, name)
            if ra and ra[0] > rq[0]:
                r, pb = ra, ab
            else:
                r = rq
        elif sd.SRL_RE.match(t):
            r = (M["srl_q"] + M["net"], 1, 0, 0, name)
        elif t == "DSP48E1":
            if sd.pint(par.get("PREG", 1)) and port in ("P", "PCOUT", "CARRYOUT"):
                r = (M["dsp_q_p"] + M["net"], 1, 0, 0, name)
            else:
                cand = []
                if sd.pint(par.get("MREG", 1)):
                    cand.append(((M["dsp_q_m"] + M["net"], 1, 0, 0, name), None))
                else:
                    for p, reg in (("A", "AREG"), ("B", "BREG")):
                        if sd.pint(par.get(reg, 1)):
                            cand.append(((M["dsp_q_ab"] + M["net"], 1, 0, 0, name), None))
                        else:
                            a, ab = best(c, [p])
                            if a:
                                cand.append((add(a, M["dsp_ab_p"]), ab))
                if not sd.pint(par.get("CREG", 1)):
                    a, ab = best(c, ["C"])
                    if a:
                        cand.append((add(a, M["dsp_c_p"]), ab))
                a, ab = best(c, ["PCIN"])
                if a:
                    cand.append(((a[0] + M["dsp_pcin_p"], a[1] + 1, a[2], a[3], a[4]), ab))
                if cand:
                    r, pb = max(cand, key=lambda x: x[0][0])
        elif t in ("IBUF", "BUFG", "OBUF", "BUFGCTRL"):
            r = None
        else:
            r = (M["ff_q"] + M["net"], 1, 0, 0, name)
        memo[bit] = r
        if pb:
            pred[bit] = pb
        return r

    ends = []
    for name, c in cells.items():
        t = c["type"]
        dirs = c.get("port_directions", {})
        par = c.get("parameters", {})
        if sd.FF_RE.match(t):
            pins = [p for p in ("D", "CE", "R", "S") if p in c["connections"]]
        elif sd.RAMB_RE.match(t) or sd.LUTRAM_RE.match(t) or sd.SRL_RE.match(t):
            pins = [p for p in c["connections"] if dirs.get(p) == "input" and "CLK" not in p and p not in ("C", "WCLK")]
            if sd.LUTRAM_RE.match(t):
                pins = [p for p in pins if p.startswith(("D", "WE", "WADDR", "ADDRD", "A")) or p in ("WE",)]
        elif t == "DSP48E1":
            pins = []
            for p, reg in (("A", "AREG"), ("B", "BREG"), ("C", "CREG")):
                if sd.pint(par.get(reg, 1)) or (p != "C" and sd.pint(par.get("MREG", 1))):
                    pins.append(p)
            if sd.pint(par.get("PREG", 1)) and not pins:
                pins = ["A", "B", "C", "PCIN"]
        else:
            continue
        for p in pins:
            for b in c["connections"].get(p, []):
                a = arr(b)
                if a and a[1] > 0:
                    ends.append((a[0], a[1], a[2], a[3], a[4], f"{name}/{p}", t, b))
    return m, ends, driver, pred


def path_of(m, driver, pred, bit):
    """[(cell, type, out-port, in-pin taken, src)] from the start cell to the last cell before the endpoint."""
    out = []
    b = bit
    seen = set()
    while isinstance(b, int) and b in driver and b not in seen:
        seen.add(b)
        name, port, idx = driver[b]
        c = m["cells"][name]
        p = pred.get(b)
        out.append((name, c["type"], f"{port}{idx}", p[1] if p else None, c.get("attributes", {}).get("src", "")))
        if not p:
            break
        b = p[0]
    return out[::-1]


def kind(t):
    if t == "CARRY4":
        return "C"
    if sd.LUT_RE.match(t):
        return "L"
    if t.startswith("MUXF"):
        return "F"
    if sd.RAMB_RE.match(t):
        return "RAM"
    if sd.FF_RE.match(t):
        return "FF"
    if t == "DSP48E1":
        return "DSP"
    if sd.LUTRAM_RE.match(t):
        return "LR"
    return t


def shape(path):
    s = []
    for x in path:
        k = kind(x[1])
        if k == "C" and s and s[-1].startswith("C") and s[-1][1:].isdigit():
            s[-1] = f"C{int(s[-1][1:]) + 1}"
        else:
            s.append("C1" if k == "C" else k)
    return ">".join(s)


def lut_after_carry(path):
    idx = [i for i, x in enumerate(path) if x[1] == "CARRY4"]
    if not idx:
        return None
    return sum(1 for x in path[idx[-1] + 1:] if sd.LUT_RE.match(x[1]))


def lut_before_carry(path):
    idx = [i for i, x in enumerate(path) if x[1] == "CARRY4"]
    if not idx:
        return None
    return sum(1 for x in path[:idx[0]] if sd.LUT_RE.match(x[1]))


def carry_used_as(m, path):
    """For each chain on the path: 'sum' if the chain's O outputs are used, else 'cmp' (carry only)."""
    out = []
    loads = set()
    for c in m["cells"].values():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            if dirs.get(p) == "input":
                loads.update(b for b in bits if isinstance(b, int))
    for x in path:
        if x[1] == "CARRY4":
            o = m["cells"][x[0]]["connections"].get("O", [])
            out.append("sum" if any(isinstance(b, int) and b in loads for b in o) else "cmp")
    return out
