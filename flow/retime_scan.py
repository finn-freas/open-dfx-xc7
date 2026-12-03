"""Register-retiming opportunity count (docs/wip/retiming.md).

For the worst N timing endpoints of a routed build: does a legal single-node retiming move exist, and how much slack
imbalance is there between the register's input side and output side (the bound on what the move can gain)?

  retime_scan.py --synth SYNTH.json --routed ROUTED.json --slack SLACK.tsv [--vivado paths_noicap.txt] [-n 50]
                 [--period 5] [--dlev 1.0] [--json OUT.json]

SLACK.tsv: nextpnr -o slack-dump (build/src/nextpnr-rt): "cell port I|O slack_ps" for every timed port after routing.

Moves (Leiserson-Saxe, one combinational node):
  backward at an endpoint flip-flop E (D pin): E sits on the output of a LUT L; E moves to every input of L
           (one new register per non-constant input). Needs: L drives only E (else L must be copied: counted apart),
           E's Q fanout <= 20, a solution of L(v) = INIT(E) and, with a used sync reset, L(w) = reset value.
  forward at the start flip-flop S of the endpoint's worst path: the first LUT L1 on the path has a flip-flop on
           every non-constant input, all with S's clock, enable and reset; the new register (on L1's output) gets
           INIT = L1(INITs) and reset value L1(reset values).
Exclusions on every register involved: not FDRE / FDSE (async set / reset), KEEP / DONT_TOUCH / IOB / ASYNC_REG
attributes, another clock, D or Q on an I/O buffer, LUT that is LUT RAM / SRL / feeds or is fed through a carry or
F7 / F8 mux (a carry or mux cell is never crossed: only plain LUTs / INV are). INIT 'x' is the bitstream's value
(FDRE 0, FDSE 1; fasm.cc).
Gain bound of a legal move: min(imbalance / 2, dlev); imbalance = slack(other side) - slack(critical side).
"""
import argparse
import itertools
import json
from collections import defaultdict

FF_TYPES = {"FDRE", "FDSE", "FDCE", "FDPE"}
BAD_ATTRS = {"keep", "KEEP", "dont_touch", "DONT_TOUCH", "IOB", "ASYNC_REG", "async_reg", "hdlname_keep"}


def lut_inputs(cell):
    t = cell["type"]
    if t == "INV":
        return ["I"]
    k = int(t[3:])
    return [f"I{i}" for i in range(k)]


def lut_eval(cell, vals):
    """vals: list of 0/1 per input (I0 first)."""
    if cell["type"] == "INV":
        return 1 - vals[0]
    init = cell["parameters"]["INIT"]
    idx = sum(v << i for i, v in enumerate(vals))
    bit = init[len(init) - 1 - idx]
    if bit not in "01":
        return None
    return int(bit)


def ff_init(cell):
    v = str(cell["parameters"].get("INIT", "x"))[-1:]
    if v in "01":
        return int(v)
    return 1 if cell["type"] in ("FDSE", "FDPE") else 0


def ff_srval(cell):
    return 1 if cell["type"] in ("FDSE", "FDPE") else 0


class Netlist:
    def __init__(self, path):
        j = json.load(open(path))
        mods = j["modules"]
        top = [m for m, v in mods.items() if v.get("attributes", {}).get("top")][0]
        self.cells = mods[top]["cells"]
        self.ports = mods[top]["ports"]
        self.drv = {}
        self.sinks = defaultdict(list)
        for name, c in self.cells.items():
            dirs = c.get("port_directions", {})
            for p, bits in c["connections"].items():
                for i, b in enumerate(bits):
                    if isinstance(b, str):
                        continue
                    if dirs.get(p) == "output":
                        self.drv[b] = (name, p, i)
                    else:
                        self.sinks[b].append((name, p, i))
        self.bitnames = defaultdict(list)
        self.name2bit = {}
        for nm, v in mods[top].get("netnames", {}).items():
            bits = v["bits"]
            off = int(v.get("offset", 0))
            for i, b in enumerate(bits):
                if isinstance(b, str):
                    continue
                names = [nm] if len(bits) == 1 else ["%s[%d]" % (nm, i + off)] + (["%s[%d]" % (nm, i)] if off else [])
                for x in names:
                    self.bitnames[b].append(x)
                    self.name2bit.setdefault(x, b)
        self.top_out = set()
        for p, v in self.ports.items():
            for b in v["bits"]:
                if isinstance(b, str):
                    continue
                if v["direction"] == "output":
                    self.top_out.add(b)
                else:
                    self.drv[b] = ("$top", p, 0)

    def is_lut(self, n):
        c = self.cells.get(n)
        return c is not None and (c["type"] in ("LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "INV"))

    def is_ff(self, n):
        c = self.cells.get(n)
        return c is not None and c["type"] in FF_TYPES

    def pin(self, n, p):
        b = self.cells[n]["connections"].get(p, ["x"])[0]
        return b

    def ff_ctrl(self, n):
        c = self.cells[n]
        t = c["type"]
        rst = {"FDRE": "R", "FDSE": "S", "FDCE": "CLR", "FDPE": "PRE"}[t]
        return (self.pin(n, "C"), self.pin(n, "CE"), self.pin(n, rst), t)

    def fanout(self, b):
        return len(self.sinks.get(b, [])) + (1 if b in self.top_out else 0)

    def attrs_bad(self, n):
        a = self.cells[n].get("attributes", {})
        return any(k in a for k in BAD_ATTRS)


def ff_ok(nl, n, clk):
    """Register exclusions; returns reason or None."""
    c = nl.cells[n]
    if c["type"] not in ("FDRE", "FDSE"):
        return "async"
    if nl.attrs_bad(n):
        return "attr"
    if nl.pin(n, "C") != clk:
        return "clock"
    for p in ("D", "Q"):
        b = nl.pin(n, p)
        if isinstance(b, str):
            continue
        d = nl.drv.get(b)
        if p == "D" and d and nl.cells.get(d[0], {}).get("type") in ("IBUF",) or (p == "D" and d and d[0] == "$top"):
            return "io"
        if p == "Q" and (b in nl.top_out or any(nl.cells[s[0]]["type"] in ("OBUF", "OBUFT") for s in nl.sinks[b])):
            return "io"
    return None


def lut_plain(nl, n):
    """A LUT that may be crossed: plain LUT / INV whose output feeds no carry / mux (checked by caller per move)."""
    c = nl.cells[n]
    if c["type"] not in ("LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "INV"):
        return "notlut"
    if nl.attrs_bad(n):
        return "attr"
    return None


def solve(cell, target, consts):
    """Input vectors v (free inputs only) with LUT(v) == target; consts: dict input-index -> 0/1 fixed."""
    ins = lut_inputs(cell)
    free = [i for i in range(len(ins)) if i not in consts]
    sols = []
    for bits in itertools.product((0, 1), repeat=len(free)):
        vals = [0] * len(ins)
        for i, v in consts.items():
            vals[i] = v
        for i, v in zip(free, bits):
            vals[i] = v
        r = lut_eval(cell, vals)
        if r is None:
            return None
        if r == target:
            sols.append(tuple(vals))
    return sols


def backward_check(nl, e):
    """Backward move of flip-flop e across the LUT on its D. Returns (status, info)."""
    c = nl.cells[e]
    clk = nl.pin(e, "C")
    r = ff_ok(nl, e, clk)
    if r:
        return "E:" + r, {}
    d = nl.pin(e, "D")
    if isinstance(d, str):
        return "E:constD", {}
    drv = nl.drv.get(d)
    if not drv or drv[0] == "$top":
        return "D:io", {}
    L = drv[0]
    lt = nl.cells[L]["type"]
    if lt in ("CARRY4",):
        return "D:carry", {}
    if lt in ("MUXF7", "MUXF8"):
        return "D:mux", {}
    if lt.startswith("RAMB") or lt.startswith("DSP"):
        return "D:hard", {}
    if lt.startswith("RAM") or lt.startswith("SRL"):
        return "D:lutram", {}
    if lt.startswith("FD"):
        return "D:ff", {}
    r = lut_plain(nl, L)
    if r:
        return "D:" + r, {}
    q = nl.pin(e, "Q")
    ctl = nl.ff_ctrl(e)
    if q in ctl[1:3] or d in ctl[1:3]:
        return "E:ctrl_is_own_net", {}
    fo_q = nl.fanout(q)
    if fo_q > 20:
        return "E:fanout", {}
    info = {"lut": L}
    ins = lut_inputs(nl.cells[L])
    consts = {}
    for i, p in enumerate(ins):
        b = nl.pin(L, p)
        if isinstance(b, str):
            if b not in "01":
                return "L:xinput", info
            consts[i] = int(b)
        else:
            sd = nl.drv.get(b)
            if sd is None or sd[0] == "$top" or nl.cells[sd[0]]["type"] in ("IBUF",):
                return "L:io_in", info
            if nl.cells[sd[0]]["type"] in FF_TYPES and nl.pin(sd[0], "C") != clk:
                return "L:cdc_in", info
    n_new = len(ins) - len(consts)
    info["n_new"] = n_new
    init = ff_init(c)
    s1 = solve(nl.cells[L], init, consts)
    if not s1:
        return "L:init", info
    rst = nl.pin(e, "R" if c["type"] == "FDRE" else "S")
    if rst != "0":
        s2 = solve(nl.cells[L], ff_srval(c), consts)
        if not s2:
            return "L:srval", info
    lfo = nl.fanout(d)
    if lfo > 1:
        info["lut_fanout"] = lfo
        return "ok_copy", info
    return "ok", info


def forward_check(nl, s, l1):
    """Forward move of the flip-flops on every input of LUT l1 (s among them) to l1's output."""
    c = nl.cells[s]
    clk = nl.pin(s, "C")
    r = ff_ok(nl, s, clk)
    if r:
        return "S:" + r, {}
    if l1 is None:
        return "S:nolut", {}
    lt = nl.cells[l1]["type"]
    if lt in ("CARRY4",):
        return "Q:carry", {}
    if lt in ("MUXF7", "MUXF8"):
        return "Q:mux", {}
    if not nl.is_lut(l1):
        return "Q:notlut", {}
    if nl.attrs_bad(l1):
        return "Q:attr", {}
    ctrl = nl.ff_ctrl(s)
    regs = []
    for p in lut_inputs(nl.cells[l1]):
        b = nl.pin(l1, p)
        if isinstance(b, str):
            if b not in "01":
                return "L:xinput", {}
            continue
        sd = nl.drv.get(b)
        if sd is None or sd[0] == "$top" or not nl.is_ff(sd[0]) or sd[1] != "Q":
            return "L:unregistered_in", {}
        if ff_ok(nl, sd[0], clk):
            return "R:" + ff_ok(nl, sd[0], clk), {}
        if nl.ff_ctrl(sd[0])[:3] != ctrl[:3]:
            return "R:ctrl", {}
        if nl.ff_ctrl(sd[0])[3] != ctrl[3] and ctrl[2] != "0":
            return "R:srtype", {}
        regs.append(sd[0])
    out = nl.pin(l1, "O")
    if out in ctrl[1:3]:
        return "R:ctrl_is_lut_out", {}
    for sn, sp, _ in nl.sinks.get(out, []):
        if nl.cells[sn]["type"] in ("OBUF", "OBUFT"):
            return "Q:io", {}
    vals = []
    for p in lut_inputs(nl.cells[l1]):
        b = nl.pin(l1, p)
        vals.append(int(b) if isinstance(b, str) else ff_init(nl.cells[nl.drv[b][0]]))
    if lut_eval(nl.cells[l1], vals) is None:
        return "L:init", {}
    return "ok", {"regs": sorted(set(regs)), "lut": l1}


def load_slack(path, by_net=None):
    """(cell, port) -> slack; by_net (if a dict): (cell, net) -> worst input-port slack on that net."""
    sl = {}
    for line in open(path):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 4:
            sl[(f[0], f[1])] = int(f[3])
            if by_net is not None and len(f) >= 5 and f[2] == "I":
                k = (f[0], f[4])
                by_net[k] = min(by_net.get(k, int(f[3])), int(f[3]))
    return sl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synth", required=True)
    ap.add_argument("--routed", required=True)
    ap.add_argument("--slack", required=True)
    ap.add_argument("--vivado")
    ap.add_argument("-n", type=int, default=50)
    ap.add_argument("--period", type=float, default=5.0)
    ap.add_argument("--dlev", type=float, default=1.0)
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    nl = Netlist(a.synth)
    sl_net = {}
    sl = load_slack(a.slack, sl_net)
    port_net = {}
    for line in open(a.slack):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 5:
            port_net[(f[0], f[1])] = f[4]
    rj = json.load(open(a.routed))
    rmod = rj["modules"][list(rj["modules"])[0]]
    rcells = rmod["cells"]
    lmap = {}
    for n, c in rcells.items():
        if c["type"] == "SLICE_LUTX":
            for k, v in c["attributes"].items():
                if k.startswith("X_ORIG_PORT_A") and len(k) == len("X_ORIG_PORT_A1"):
                    lmap[(n, v.strip())] = k[len("X_ORIG_PORT_"):]

    def s_ff(n, p):
        return sl.get((n, {"D": "D", "Q": "Q", "CE": "CE", "R": "SR", "S": "SR"}[p]))

    def s_lut_in(n, p):
        b = nl.pin(n, p)
        if isinstance(b, str):
            return None
        best = None
        for nm in nl.bitnames.get(b, ()):
            v = sl_net.get((n, nm))
            if v is not None and (best is None or v < best):
                best = v
        return best

    def s_net_sinks(b):
        """worst slack of the arcs out of net b (= slack of its driver pin)."""
        best = None
        for sn, sp, si in nl.sinks.get(b, []):
            t = nl.cells[sn]["type"]
            v = None
            if t in FF_TYPES:
                v = s_ff(sn, {"R": "R", "S": "S"}.get(sp, sp)) if sp in ("D", "CE", "R", "S") else None
            elif nl.is_lut(sn):
                v = s_lut_in(sn, sp)
            if v is not None:
                best = v if best is None else min(best, v)
        return best

    eps = []
    for (cn, p), v in sl.items():
        rc = rcells.get(cn)
        if rc is None:
            continue
        t = rc["type"]
        if t == "SLICE_FFX" and p in ("D", "CE", "SR"):
            eps.append((v, cn, p))
        elif (t.startswith("RAMB") or t.startswith("DSP")) and rc.get("port_directions", {}).get(p) == "input":
            eps.append((v, cn, p))
        elif t.startswith("IOB") and rc.get("port_directions", {}).get(p) == "input":
            eps.append((v, cn, p))
    eps.sort()
    wns = eps[0][0]
    seen, worst = set(), []
    for v, cn, p in eps:
        if cn in seen:
            continue
        seen.add(cn)
        worst.append((v, cn, p))
        if len(worst) >= a.n:
            break
    s_next = next((v for v, cn, p in eps if cn not in seen), None)

    def trace_start(b):
        """walk the worst path back from net bit b: (start cell, first LUT after it, LUT levels)"""
        prev = None
        lev = 0
        for _ in range(64):
            d = nl.drv.get(b)
            if d is None or d[0] == "$top":
                return ("$io", prev, lev)
            n, p, _i = d
            t = nl.cells[n]["type"]
            if t in FF_TYPES:
                return (n, prev, lev)
            if nl.is_lut(n):
                lev += 1
                best = None
                for ip in lut_inputs(nl.cells[n]):
                    ib = nl.pin(n, ip)
                    if isinstance(ib, str):
                        continue
                    v = s_lut_in(n, ip)
                    if v is not None and (best is None or v < best[0]):
                        best = (v, ib)
                if best is None:
                    return ("?" + n, prev, lev)
                prev = n
                b = best[1]
                continue
            return (t + ":" + n, prev, lev)
        return ("?loop", prev, lev)

    rows = []
    cnt = defaultdict(int)
    bound_new = []
    for v, cn, p in worst:
        row = {"ep": cn, "pin": p, "slack": v / 1000.0}
        best_gain = 0.0
        if cn in nl.cells and nl.is_ff(cn) and p == "D":
            st, info = backward_check(nl, cn)
            row["bwd"] = st
            s_in = sl.get((cn, "D"))
            s_out = sl.get((cn, "Q"))
            row["s_in"], row["s_out"] = s_in, s_out
            if s_in is not None and s_out is not None:
                imb = (s_out - s_in) / 1000.0
                row["imb_b"] = imb
                if st.startswith("ok"):
                    best_gain = max(best_gain, min(imb / 2, a.dlev))
        else:
            row["bwd"] = "pin:" + p if (cn in nl.cells and nl.is_ff(cn)) else "notff:" + rcells.get(cn, {}).get("type", "?")
        nb = None
        nm = port_net.get((cn, p))
        if nm is not None:
            nb = nl.name2bit.get(nm)
        if nb is None:
            row["fwd"] = "nonet"
        else:
            start, l1, lev = trace_start(nb)
            row["start"], row["levels"] = start, lev
            if start in nl.cells and nl.is_ff(start):
                st2, info2 = forward_check(nl, start, l1)
                row["fwd"] = st2
                regs = info2.get("regs", [start])
                s_d = [sl.get((r, "D")) for r in regs]
                s_d = [x for x in s_d if x is not None]
                s_q = s_net_sinks(nl.pin(start, "Q"))
                if s_d and s_q is not None:
                    imb = (min(s_d) - s_q) / 1000.0
                    row["imb_f"] = imb
                    if st2 == "ok":
                        best_gain = max(best_gain, min(imb / 2, a.dlev))
            else:
                row["fwd"] = "S:" + ("hard" if start.startswith(("RAMB", "DSP")) else "notff") + ":" + start[:30]
        row["gain"] = best_gain
        legal = row.get("bwd", "").startswith("ok") or row.get("fwd") == "ok"
        cnt["legal_any"] += legal
        cnt["legal_strict"] += (row.get("bwd") == "ok" or row.get("fwd") == "ok")
        cnt["bwd_ok"] += row.get("bwd") == "ok"
        cnt["bwd_ok_copy"] += row.get("bwd") == "ok_copy"
        cnt["fwd_ok"] += row.get("fwd") == "ok"
        cnt["gain>=0.2"] += best_gain >= 0.2
        bound_new.append(v / 1000.0 + best_gain)
        rows.append(row)
    if s_next is not None:
        bound_new.append(s_next / 1000.0)
    wns_ns = wns / 1000.0
    wns_bound = min(bound_new)
    f0 = 1000.0 / (a.period - wns_ns)
    f1 = 1000.0 / (a.period - wns_bound)
    why = defaultdict(int)
    for r in rows:
        why["bwd " + r.get("bwd", "?").split(":")[0] + ":" + (r.get("bwd", "?").split(":") + [""])[1]] += 1
        why["fwd " + r.get("fwd", "?").split(":")[0] + ":" + (r.get("fwd", "?").split(":") + [""])[1]] += 1
    if not a.quiet:
        for r in rows:
            print("%7.3f %-45s %-3s bwd %-12s imb_b %6s | start %-40s lev %2s fwd %-18s imb_f %6s | gain %.2f" % (
                r["slack"], r["ep"][-45:], r["pin"], r.get("bwd", ""),
                "%.2f" % r["imb_b"] if "imb_b" in r else "-", str(r.get("start", ""))[-40:], r.get("levels", "-"),
                r.get("fwd", ""), "%.2f" % r["imb_f"] if "imb_f" in r else "-", r["gain"]))
    summ = {"n": len(rows), **cnt, "wns": wns_ns, "wns_bound": wns_bound, "fmax": f0, "fmax_bound": f1,
            "fmax_bound_pct": 100 * (f1 / f0 - 1), "why": dict(why)}
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in summ.items()}))
    if a.vivado:
        vrows = []
        for line in open(a.vivado):
            f = line.rstrip("\n").split("\t")
            if len(f) < 4:
                continue
            pins = f[3].split()
            vrows.append((float(f[0]), pins[0], pins[-1]))
        vrows = vrows[: a.n]
        vc = defaultdict(int)
        for vs, sp, ep in vrows:
            ecell, epin = ep.rsplit("/", 1)
            scell = sp.rsplit("/", 1)[0]
            ok_b = ok_f = False
            if ecell in nl.cells and nl.is_ff(ecell) and epin == "D":
                st, _ = backward_check(nl, ecell)
                ok_b = st == "ok"
                s_in, s_out = sl.get((ecell, "D")), sl.get((ecell, "Q"))
                if ok_b and s_in is not None and s_out is not None and (s_out - s_in) / 2000.0 >= 0.2:
                    vc["bwd_ok_imb>=0.4"] += 1
            if scell in nl.cells and nl.is_ff(scell):
                b = nl.pin(scell, "Q")
                path_l1 = None
                for x in pins[1:]:
                    c = x.rsplit("/", 1)[0]
                    if c != scell:
                        path_l1 = c if c in nl.cells else None
                        break
                st2, _ = forward_check(nl, scell, path_l1)
                ok_f = st2 == "ok"
            vc["n"] += 1
            vc["bwd_ok"] += ok_b
            vc["fwd_ok"] += ok_f
            vc["any_ok"] += ok_b or ok_f
            vc["start_" + ("ff" if scell in nl.cells and nl.is_ff(scell) else "other")] += 1
            vc["end_" + (epin if ecell in nl.cells and nl.is_ff(ecell) else "other")] += 1
        print("vivado", json.dumps(dict(vc)))
        summ["vivado"] = dict(vc)
    if a.json:
        json.dump({"summary": summ, "rows": rows}, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
