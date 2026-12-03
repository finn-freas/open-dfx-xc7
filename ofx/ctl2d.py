"""[build] ctl2d (opt-in): late synchronous set / reset / enable folded back into D for selected flip-flops.

After synthesis, a placement-free pin-aware model (the arrival model of ofx/depth_model's source, flow/synth_depth.py,
plus a pin setup difference against D: CE +0.31 ns, S / R +0.54 ns) finds the flip-flops whose binding pin is CE / S
/ R and lies within `margin` of the design's worst pin-aware endpoint. yosys runs again with `dffunmap -srst-only` /
`-ce-only` on those flip-flops between synth_xilinx's map_cells and map_ffs steps, so the LUT mapper takes the set /
reset / enable into the D cone. Before that, each selected Q wire gets an explicit init equal to the power-up value of
the flip-flop the first synthesis mapped it to (an FDSE without INIT comes up 1; the FDRE that replaces it would come
up 0 without it). A flip-flop is kept only if its pin-aware figure drops by more than `keep`; the result is used only
if the pin-aware worst does not rise and the worst-50 mean rises by at most `accept`; otherwise the first netlist
stays. Rule and evidence: docs/drafts/synth-ctl2d.md, docs/wip/synth-round3.md, docs/wip/ctl2d-product.md."""
import json
import re
import statistics
import sys
import threading
from collections import defaultdict
from pathlib import Path

PROTECT_ATTRS = ("async_reg", "keep", "dont_touch", "iob")
RULE = {"margin": 1.0, "pen": {"D": 0.0, "CE": 0.31, "S": 0.54, "R": 0.54}, "keep": 0.05, "accept": 0.05, "n": 50,
        "version": 2, "protect": list(PROTECT_ATTRS), "async_ce": False}
MODEL = {"net": 0.50, "lut": 0.124, "muxf": 0.25, "carry_in": 0.50, "carry_ci_co": 0.114, "carry_ci_o": 0.33,
         "ff_q": 0.456, "ram_q": 2.454, "ram_q_reg": 0.882, "lutram_q": 1.30, "lutram_a": 0.124, "srl_q": 1.5,
         "dsp_ab_p": 3.84, "dsp_pcin_p": 1.52, "dsp_c_p": 1.60, "dsp_q_p": 0.43, "dsp_q_m": 1.70, "dsp_q_ab": 4.0}
LUT_RE = re.compile(r"^(LUT[1-6]|INV)$")
FF_RE = re.compile(r"^(FD[RSCP]E(_1)?|LD[CP]E)$")
LUTRAM_RE = re.compile(r"^(RAM\d+[MX]\d*[SD]?(_1)?|RAM[DS]\d+(E)?)$")
SRL_RE = re.compile(r"^SRL(C32E|16E)$")
RAMB_RE = re.compile(r"^RAMB(18|36)E1$")
SYNTH = "synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
LABELS = ["begin", "prepare", "map_dsp", "coarse", "map_memory", "map_ffram", "fine", "map_cells", "map_ffs",
          "map_luts", "finalize", "check", "edif", "blif", "json"]
FF_SEL = "t:$_SDFF* t:$_SDFFE* t:$_SDFFCE* t:$_DFFE* t:$_DFFSRE* t:$_ALDFFE* %u %u %u %u %u"


class Ctl2dError(Exception):
    pass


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


def _pin_ends(m):
    """flip-flop cell -> {pin: model arrival + pin difference} for its D / CE / R / S pins."""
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
            r = ra if ra and ra[0] > rq[0] else rq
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

    per = defaultdict(dict)
    for name, c in cells.items():
        if not FF_RE.match(c["type"]):
            continue
        for p in ("D", "CE", "R", "S"):
            for b in c["connections"].get(p, []):
                a = arr(b)
                if a and a[1] > 0:
                    v = a[0] + RULE["pen"][p]
                    if v > per[name].get(p, -1.0):
                        per[name][p] = v
    return per


def _deep(fn, *args):
    """fn(*args) in a thread with a large stack: the arrival recursion is as deep as the longest path."""
    res = {}

    def work():
        try:
            res["v"] = fn(*args)
        except Exception as e:
            res["e"] = e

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
    if "e" in res:
        raise res["e"]
    return res["v"]


def qnames(m):
    """flip-flop cell -> (public wire name, bit) of its Q net, the deepest hierarchy name first."""
    names = {}
    for nm, nn in m["netnames"].items():
        if nm.startswith("$") or nn.get("hide_name"):
            continue
        off = nn.get("offset", 0)
        for i, b in enumerate(nn["bits"]):
            if isinstance(b, int):
                names.setdefault(b, []).append((nm.lstrip("\\"), i + off))
    out = {}
    for n, c in m["cells"].items():
        if FF_RE.match(c["type"]):
            q = c["connections"].get("Q", [None])[0]
            if q in names:
                out[n] = sorted(names[q], key=lambda x: (-x[0].count("."), len(x[0])))[0]
    return out


def truthy(v):
    s = str(v).strip().lower()
    if s and set(s) <= {"0", "1"}:
        return "1" in s
    return s not in ("", "false", "no", "0")


def protected(m, qn):
    """(wires never selected, wires never selected for CE): a wire that carries a flip-flop with one of
    PROTECT_ATTRS (on the cell or on its Q wire; a synchronizer stage must not get a LUT in front of it), and a wire
    that carries an asynchronous flip-flop (FDCE / FDPE: folding its enable into D has no proven case)."""
    wattr = {}
    for nm, nn in m["netnames"].items():
        if any(k.lower() in PROTECT_ATTRS and truthy(v) for k, v in nn.get("attributes", {}).items()):
            for b in nn["bits"]:
                wattr[b] = True
    block, block_ce = set(), set()
    for n, c in m["cells"].items():
        if n not in qn:
            continue
        q = c["connections"].get("Q", [None])[0]
        if wattr.get(q) or any(k.lower() in PROTECT_ATTRS and truthy(v) for k, v in c.get("attributes", {}).items()):
            block.add(qn[n][0])
        if c["type"].startswith(("FDCE", "FDPE")):
            block_ce.add(qn[n][0])
    return block, block_ce


class Netlist:
    def __init__(self, js, top=None):
        self.path = Path(js)
        self.m = top_module(js, top)
        self.per = _deep(_pin_ends, self.m)
        self.qn = qnames(self.m)
        self.block, self.block_ce = protected(self.m, self.qn)

    def summary(self):
        worst = sorted((max(v.values()) for v in self.per.values() if v), reverse=True)
        top = worst[:RULE["n"]]
        return {"worst": top[0] if top else 0.0, "top": statistics.mean(top) if top else 0.0}

    def per_wire(self):
        out = defaultdict(float)
        for c, v in self.per.items():
            if c in self.qn and v:
                w = self.qn[c][0]
                out[w] = max(out[w], max(v.values()))
        return out

    def select(self):
        """{"srst": wires, "ce": wires}: flip-flops whose binding pin is S / R or CE and within margin of the worst;
        the flip-flop's other control pin too when it is also within the margin."""
        vals = [max(v.values()) for v in self.per.values() if v]
        pick = {"srst": set(), "ce": set()}
        if not vals:
            return pick
        worst = max(vals)
        lim = worst - RULE["margin"]
        for c, v in self.per.items():
            if not v:
                continue
            bind = max(v, key=lambda p: v[p])
            if bind == "D" or v[bind] < lim or c not in self.qn:
                continue
            name = self.qn[c][0]
            if not usable(name) or name in self.block:
                continue
            for p2 in [bind] + [p for p in ("CE", "S", "R") if p != bind and p in v and v[p] >= lim]:
                if p2 == "CE" and name in self.block_ce:
                    continue
                pick["srst" if p2 in ("S", "R") else "ce"].add(name)
        return pick

    def inits(self, names):
        """wire -> power-up bits (MSB first) of the flip-flops driving it: INIT when 0 / 1, else the primitive's
        power-up value (FDSE / FDPE 1, FDRE / FDCE 0); x on bits without a flip-flop driver."""
        ff = {}
        for c in self.m["cells"].values():
            if FF_RE.match(c["type"]):
                q = c["connections"].get("Q", [None])[0]
                v = str(c.get("parameters", {}).get("INIT", "x"))[-1:]
                ff[q] = v if v in "01" else ("1" if c["type"].startswith(("FDSE", "FDPE")) else "0")
        out = {}
        for n in names:
            nn = self.m["netnames"].get(n) or self.m["netnames"].get("\\" + n)
            if nn:
                out[n] = "".join(ff.get(b, "x") for b in reversed(nn["bits"]))
        return out

    def moved(self, other):
        """flip-flops (by name) whose type or S / R / CE connection differs in netlist `other`."""
        def pins(c):
            return c["type"], tuple(tuple(b if isinstance(b, str) else "net" for b in c["connections"].get(p, []))
                                    for p in ("S", "R", "CE"))
        n = 0
        for name, c in self.m["cells"].items():
            if not FF_RE.match(c["type"]):
                continue
            o = other.m["cells"].get(name)
            if o and pins(o) != pins(c):
                n += 1
        return n


def usable(name):
    return not re.search(r"[;\"'\s]", name)


def esc(name):
    return "w:" + re.sub(r"([\[\]*?\\])", r"\\\1", name)


def unmap_cmds(pick, inits):
    cmds = [f"setattr -set init {len(b)}'b{b} {esc(n)}" for n, b in sorted(inits.items())]
    for k in ("srst", "ce"):
        names = sorted(pick.get(k, ()))
        if names:
            sel = " ".join(esc(n) for n in names) + " %u" * (len(names) - 1)
            cmds.append(f"select -set ofx_ctl2d_{k} {sel} %ci1 {FF_SEL} %i")
            cmds.append(f"dffunmap -{k}-only @ofx_ctl2d_{k}")
    return cmds


def splice(script, cmds):
    """The synthesis script with cmds run between synth_xilinx's map_cells and map_ffs steps: the one
    `synth_xilinx ... -run A:B` call whose range holds map_ffs is split there."""
    sx = re.escape(SYNTH)
    hits = []
    for mm in re.finditer(sx + r" -run (\w*):(\w*)", script):
        a, b = mm.group(1) or "begin", mm.group(2)
        ia, ib = LABELS.index(a), (LABELS.index(b) if b else len(LABELS))
        if ia <= LABELS.index("map_ffs") < ib:
            hits.append(mm)
    if len(hits) != 1:
        raise Ctl2dError(f"ctl2d: no single synth_xilinx step range holds map_ffs in the synthesis script ({len(hits)})")
    mm = hits[0]
    return (script[:mm.start()] + f"{SYNTH} -run {mm.group(1)}:map_ffs; " + "; ".join(cmds)
            + f"; {SYNTH} -run map_ffs:{mm.group(2)}" + script[mm.end():])


def pick_lines(pick):
    return [f"{k} {n}" for k in ("srst", "ce") for n in sorted(pick.get(k, ()))]


def keep_check(before, after, pick):
    """(kept pick, per-wire lines): a wire stays only if its pin-aware figure dropped by more than RULE["keep"]."""
    b, a = before.per_wire(), after.per_wire()
    kept = {"srst": set(), "ce": set()}
    lines = []
    for k in ("srst", "ce"):
        for n in sorted(pick.get(k, ())):
            x, y = b.get(n, 0.0), a.get(n, 0.0)
            ok = y < x - RULE["keep"]
            lines.append(f"{k} {n} {x:.2f} -> {y:.2f} {'keep' if ok else 'drop'}")
            if ok:
                kept[k].add(n)
    return kept, lines


def accept(base, cands):
    """The candidate (name, Netlist) with the lowest worst-50 mean among those whose pin-aware worst does not rise
    and whose worst-50 mean rises by at most RULE["accept"]; None when none qualifies."""
    s0 = base.summary()
    ok = []
    for name, nl in cands:
        s = nl.summary()
        if s["worst"] <= s0["worst"] + 1e-9 and s["top"] <= s0["top"] + RULE["accept"]:
            ok.append((s["top"], name))
    return min(ok)[1] if ok else None
