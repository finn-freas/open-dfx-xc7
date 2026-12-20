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


SEL_FF_RE = re.compile(r"^FD[RSCP]E(_1)?$")


def _select_features(m):
    M = MODEL
    cells = m["cells"]
    luts = 0
    drv = {}
    for n, c in cells.items():
        if LUT_RE.match(c["type"]):
            luts += 1
        d = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            for i, b in enumerate(bits):
                if isinstance(b, int) and d.get(p) == "output":
                    drv[b] = (n, p, i)
    memo = {}
    zero = (0.0, 0, 0, None, "src", 0.0)

    def src(t):
        return (t, 0, 0, None, "src", t)

    def arr(b):
        if not isinstance(b, int) or b not in drv:
            return zero
        if b in memo:
            return memo[b]
        memo[b] = zero
        n, p, i = drv[b]
        c = cells[n]
        t = c["type"]
        par = c.get("parameters", {})
        d = c.get("port_directions", {})
        ins = [q for q in c["connections"] if d.get(q) == "input"]
        if LUT_RE.match(t) or t in ("MUXF7", "MUXF8"):
            best, lm, lmm = None, 0, 0
            for q in ins:
                for x in c["connections"][q]:
                    a = arr(x)
                    lm, lmm = max(lm, a[1]), max(lmm, a[2])
                    if best is None or a[0] > best[1][0]:
                        best = (x, a)
            a = best[1] if best else zero
            if LUT_RE.match(t):
                dl = M["lut"] + M["net"]
                r = (a[0] + dl, lm + 1, lmm + 1, best[0] if best else None, "lut", dl)
            else:
                dl = M["muxf"]
                r = (a[0] + dl, lm, lmm + 1, best[0] if best else None, "muxf", dl)
        elif t == "CARRY4":
            cand = [(x, M["carry_ci_co"] if p == "CO" else M["carry_ci_o"]) for x in c["connections"].get("CI", [])]
            cand += [(x, M["net"] + M["carry_in"] + 0.03 * i) for x in c["connections"].get("CYINIT", [])]
            for q in ("S", "DI"):
                bits = c["connections"].get(q, [])
                for k in range(min(i + 1, len(bits))):
                    cand.append((bits[k], M["net"] + M["carry_in"] + 0.03 * (i - k)))
            best, lm, lmm = None, 0, 0
            for x, dl in cand:
                a = arr(x)
                lm, lmm = max(lm, a[1]), max(lmm, a[2])
                if best is None or a[0] + dl > best[0]:
                    best = (a[0] + dl, x, dl)
            r = (best[0], lm, lmm, best[1], "carry", best[2]) if best else zero
        elif SEL_FF_RE.match(t):
            r = src(M["ff_q"] + M["net"])
        elif RAMB_RE.match(t):
            reg = pint(par.get("DOA_REG" if p.startswith(("DOA", "DOPA")) else "DOB_REG", 0))
            r = src((M["ram_q_reg"] if reg else M["ram_q"]) + M["net"])
        elif LUTRAM_RE.match(t):
            r = src(M["lutram_q"] + M["net"])
        elif SRL_RE.match(t):
            r = src(M["srl_q"] + M["net"])
        elif t == "DSP48E1":
            r = src((M["dsp_q_p"] if pint(par.get("PREG", 1)) else M["dsp_ab_p"]) + M["net"])
        else:
            r = zero
        memo[b] = r
        return r

    ends = []
    for n, c in cells.items():
        t = c["type"]
        d = c.get("port_directions", {})
        if SEL_FF_RE.match(t):
            pins = [q for q in ("D", "CE", "R", "S", "CLR", "PRE") if q in c["connections"]]
        elif t == "OBUF":
            pins = ["I"]
        elif RAMB_RE.match(t) or t == "DSP48E1" or LUTRAM_RE.match(t) or SRL_RE.match(t):
            pins = [q for q in c["connections"] if d.get(q) == "input" and "CLK" not in q and q not in ("C", "WCLK")]
        else:
            continue
        for q in pins:
            for x in c["connections"].get(q, []):
                if isinstance(x, int):
                    a = arr(x)
                    if a[4] != "src" or a[0] > 0:
                        ends.append((a[0], x))

    def carry_share(b):
        carry = srcd = tot = 0.0
        while b is not None and b in memo:
            a = memo[b]
            tot += a[5]
            if a[4] == "src":
                srcd += a[5]
                break
            if a[4] == "carry":
                carry += a[5]
            b = a[3]
        return carry / ((tot or 1.0) - srcd or 1.0)

    ends.sort(reverse=True)
    allends = [memo[x] if x in memo else zero for _, x in ends]
    shares = [carry_share(x) for _, x in ends[:50]]
    return {"luts": luts, "levF": max((a[2] for a in allends), default=0),
            "carry": round(statistics.mean(shares), 3) if shares else 0.0,
            "arr_w50": round(statistics.mean(e[0] for e in ends[:50]), 3) if ends else 0.0}


def select_features(js, top=None):
    res = {}

    def work():
        try:
            res["f"] = _select_features(top_module(js, top))
        except Exception as e:
            res["error"] = e

    old, old_stack = sys.getrecursionlimit(), threading.stack_size()
    sys.setrecursionlimit(max(old, 3000000))
    threading.stack_size(1024 * 1024 * 1024)
    try:
        t = threading.Thread(target=work)
        t.start()
        t.join()
    finally:
        threading.stack_size(old_stack)
        sys.setrecursionlimit(old)
    if "error" in res:
        raise res["error"]
    return res["f"]
