"""Equivalence of a ctl2d netlist with its base netlist (or of a timing netlist with the depth netlist it replaces),
from power-up, every output in every cycle: flow/synth_timing_equiv.py check_regcorr after two exact rewrites.

  python3 flow/ctl2d_equiv.py GOLD.json GATE.json OUT [--negctl] [--mutant init]

- RAMB x ports: block RAM ports the timing mapping's delay-box restore leaves at constant x / z while the other
  netlist does not have them are dropped from the gate copy (nextpnr reads x as undriven; function unchanged).
- flip-flops whose type, constant control pins or INIT differ between the sides (ctl2d: FDSE -> FDRE, S / R / CE folded
  into D): on BOTH sides the flip-flop becomes FDRE (R = 0, CE = 1, INIT = that side's power-up value) plus a LUT4 that
  is its UNISIM next-state function (FDSE: S ? 1 : CE ? D : Q; FDRE: R ? 0 : CE ? D : Q). Pin inversions and
  asynchronous types are refused.
- shift registers (only when the two sides do not have the same SRL16E / SRLC32E cells by name and type: a ctl2d fold
  can leave a register chain without its reset, which yosys then packs into SRLs): on BOTH sides every SRL16E / SRLC32E
  becomes the chain of flip-flops it implements, FDRE (C, CE carried, R = 0) with INIT = the SRL's INIT bit of that
  stage, length = constant address + 1 (32 when an SRLC32E's Q31 is used), Q = the last stage. An SRL present on both
  sides gets stage names <name>$srl<i> on both sides; an SRL on one side only takes the names of the flip-flop chain
  it replaced on the other side (the cell named like the SRL plus the flip-flops absent from the SRL side, linked
  D <- Q with single loads); the chain must have exactly the SRL's length. A non-constant address, an inverted clock,
  an x INIT bit or a chain that cannot be matched exactly is refused (verdict UNPROVEN), never guessed.
- falling-edge flip-flops (FD*_1) are compared as FD* with IS_C_INVERTED = 1 (the same cell in cells_sim.v), so a
  flip-flop folded on one side (FDSE_1 -> FDRE_1) is rewritten like a rising-edge one.
--negctl: every rewritten flip-flop loses one live term in its LUT4 (the first pin that is not constant of: gold S / R,
  gate S / R, gold CE, gate CE): must NOT prove. NO CONTROL when no rewritten flip-flop has such a pin; INVALID
  CONTROL when the mutated netlists still prove (the dropped term is redundant in that design: the control shows
  nothing).
--mutant init: the power-up value of the first rewritten gate flip-flop is inverted: must NOT prove (INVALID CONTROL
  when it proves).
--mutant srl: the first expanded one-side gate SRL of length >= 2 is shortened by one (Q from the stage before the
  last, the register set unchanged): must NOT prove.
Exit 0 when the verdict is the expected one (PROVEN, or NOT PROVEN with --negctl / --mutant)."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_timing_equiv as ste


def top(d):
    for m in d["modules"].values():
        if str(m.get("attributes", {}).get("top", "0")).strip("0"):
            return m
    return max(d["modules"].values(), key=lambda m: len(m.get("cells", {})))


def const(bits):
    return all(isinstance(b, str) for b in bits)


def ramb_x_ports(g, h):
    ref, n = top(g)["cells"], 0
    for name, c in top(h)["cells"].items():
        if not c["type"].startswith("RAMB") or name not in ref:
            continue
        for port in [q for q, bits in c["connections"].items()
                     if q not in ref[name]["connections"] and all(b in ("x", "z") for b in bits)]:
            del c["connections"][port]
            c.get("port_directions", {}).pop(port, None)
            n += 1
    return n


def lut4_init(f):
    return "".join(str(f(i & 1, (i >> 1) & 1, (i >> 2) & 1, (i >> 3) & 1)) for i in range(15, -1, -1))


def sig(c):
    cc = c["connections"]
    return (c["type"], tuple((p, tuple(cc.get(p, []))) for p in ("S", "R", "CE") if const(cc.get(p, ["?"]))),
            str(c.get("parameters", {}).get("INIT", "x")))


def power_up(c):
    init = str(c.get("parameters", {}).get("INIT", "x"))[-1:]
    return init if init in "01" else ("1" if c["type"] == "FDSE" else "0")


def rewrite(m, name, dn, drop=None, flip=False):
    c = m["cells"][name]
    t, cc, p = c["type"], c["connections"], c.get("parameters", {})
    if t not in ("FDRE", "FDSE"):
        raise SystemExit(f"ctl2d_equiv: {name} is {t}: only FDRE / FDSE are rewritten")
    if any(k.startswith("IS_") and k != "IS_C_INVERTED" and str(v).strip("0") for k, v in p.items()):
        raise SystemExit(f"ctl2d_equiv: {name} has an inverted pin {p}")
    cinv = {"IS_C_INVERTED": p["IS_C_INVERTED"]} if str(p.get("IS_C_INVERTED", "0")).strip("0") else {}
    srp, val = ("S", 1) if t == "FDSE" else ("R", 0)
    if drop == "sr":
        f = lambda s, ce, d, q: d if ce else q
    elif drop == "ce":
        f = lambda s, ce, d, q, v=val: v if s else d
    else:
        f = lambda s, ce, d, q, v=val: v if s else (d if ce else q)
    m["cells"][name + "$ns"] = {
        "hide_name": 1, "type": "LUT4", "parameters": {"INIT": lut4_init(f)}, "attributes": {},
        "port_directions": {"I0": "input", "I1": "input", "I2": "input", "I3": "input", "O": "output"},
        "connections": {"I0": cc[srp], "I1": cc["CE"], "I2": cc["D"], "I3": cc["Q"], "O": [dn]}}
    init = power_up(c)
    if flip:
        init = "1" if init == "0" else "0"
    m["cells"][name] = {**c, "type": "FDRE", "parameters": {"INIT": init, **cinv},
                        "port_directions": {"C": "input", "CE": "input", "D": "input", "R": "input", "Q": "output"},
                        "connections": {"C": cc["C"], "CE": ["1"], "D": [dn], "R": ["0"], "Q": cc["Q"]}}
    m["netnames"][f"$ns_{name}"] = {"hide_name": 1, "bits": [dn], "attributes": {}}


NEGEDGE = ("FDRE_1", "FDSE_1", "FDCE_1", "FDPE_1")


def negedge_types(d):
    n = 0
    for c in top(d)["cells"].values():
        if c["type"] in NEGEDGE:
            c["type"] = c["type"][:-2]
            c.setdefault("parameters", {})["IS_C_INVERTED"] = "1"
            n += 1
    return n


def maxbit(m):
    return max(b for n in m["netnames"].values() for b in n["bits"] if isinstance(b, int))


SRL_TYPES = ("SRL16E", "SRLC32E")


class Refuse(Exception):
    pass


def nets(m):
    drv, loads = {}, {}
    for n, c in m["cells"].items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            for b in bits:
                if isinstance(b, int):
                    if dirs.get(p) == "output":
                        drv[b] = (n, p)
                    else:
                        loads.setdefault(b, []).append((n, p))
    for pn, pt in m.get("ports", {}).items():
        if pt.get("direction") in ("output", "inout"):
            for b in pt["bits"]:
                if isinstance(b, int):
                    loads.setdefault(b, []).append(("$port", pn))
    return drv, loads


def srl_shape(name, c, loads):
    cc, p = c["connections"], c.get("parameters", {})
    if any(k.startswith("IS_") and str(v).strip("0") for k, v in p.items()):
        raise Refuse(f"{name}: inverted pin {p}")
    width = 16 if c["type"] == "SRL16E" else 32
    abits = cc["A"] if "A" in cc else [cc[f"A{i}"][0] for i in range(4) if f"A{i}" in cc]
    if len(abits) != (4 if width == 16 else 5) or not all(b in ("0", "1") for b in abits):
        raise Refuse(f"{name}: address not constant ({abits})")
    a = sum(1 << i for i, b in enumerate(abits) if b == "1")
    init = str(p.get("INIT", "0" * width))
    if set(init) - {"0", "1"}:
        raise Refuse(f"{name}: INIT {init} not defined")
    init = init.rjust(width, "0")[-width:]
    bits = [init[-1 - i] for i in range(width)]
    q31 = c["type"] == "SRLC32E" and any(isinstance(b, int) and loads.get(b) for b in cc.get("Q31", []))
    if q31 and a == 31:
        raise Refuse(f"{name}: SRLC32E with address 31 and Q31 used (Q and Q31 are the same stage)")
    return (32 if q31 else a + 1), bits, q31, a


def other_chain(mo, name, gone, drv, loads, length):
    cells = mo["cells"]
    ff = ("FDRE", "FDSE")
    if name not in cells or cells[name]["type"] not in ff:
        raise Refuse(f"{name}: SRL on one side, no flip-flop of that name on the other")
    chain, cur = [name], name
    while True:
        d = cells[cur]["connections"]["D"][0]
        src = drv.get(d)
        if not src or src[1] != "Q" or src[0] not in gone or src[0] in chain or cells[src[0]]["type"] not in ff:
            break
        if len(loads.get(d, [])) != 1:
            break
        chain.insert(0, src[0])
        cur = src[0]
    cur = name
    while True:
        q = cells[cur]["connections"]["Q"][0]
        ls = loads.get(q, [])
        nxt = [c for c, p in ls if p == "D" and c in gone and c not in chain and cells[c]["type"] in ff]
        if len(ls) != 1 or len(nxt) != 1:
            break
        chain.append(nxt[0])
        cur = nxt[0]
    if len(chain) != length:
        raise Refuse(f"{name}: chain of {len(chain)} flip-flops on the other side for an SRL of length {length}")
    return chain


def expand_side(m, plan, start, mutant_first=None):
    loads = nets(m)[1]
    nb, out = start, 0
    for name in sorted(plan):
        c = m["cells"].pop(name)
        length, bits, q31, tap = srl_shape(name, c, loads)
        names = plan[name]
        cc = c["connections"]
        prev = cc["D"]
        qnet = cc["Q"][0]
        if mutant_first == name:
            if tap < 1:
                raise Refuse(f"mutant srl: {name} has tap 0")
            tap -= 1
        for i in range(length):
            if i == tap:
                q = qnet
            elif q31 and i == 31:
                q = cc["Q31"][0]
            else:
                q, nb = nb, nb + 1
            m["cells"][names[i]] = {"hide_name": 0, "type": "FDRE", "parameters": {"INIT": bits[i]}, "attributes": {},
                                    "port_directions": {"C": "input", "CE": "input", "D": "input", "R": "input",
                                                        "Q": "output"},
                                    "connections": {"C": cc["CLK"], "CE": cc["CE"], "D": prev, "R": ["0"], "Q": [q]}}
            m["netnames"][f"$srl_{names[i]}"] = {"hide_name": 1, "bits": [q], "attributes": {}}
            prev = [q]
        out += 1
    return out, nb


def expand_srls(g, h, mutant=None):
    mg, mh = top(g), top(h)
    sg = {n: c["type"] for n, c in mg["cells"].items() if c["type"] in SRL_TYPES}
    sh = {n: c["type"] for n, c in mh["cells"].items() if c["type"] in SRL_TYPES}
    if sg == sh:
        return {"srl_pass": "not needed (same SRL cells on both sides)"}
    ldg, ldh = nets(mg)[1], nets(mh)[1]
    plan_g, plan_h = {}, {}
    for n in sorted(set(sg) & set(sh)):
        if sg[n] != sh[n]:
            raise Refuse(f"{n}: {sg[n]} vs {sh[n]}")
        lg, lh = srl_shape(n, mg["cells"][n], ldg)[0], srl_shape(n, mh["cells"][n], ldh)[0]
        if lg != lh:
            raise Refuse(f"{n}: SRL length {lg} vs {lh}")
        plan_g[n] = plan_h[n] = [f"{n}$srl{i}" for i in range(lg)]
    used = set()
    for side_m, side_o, side_srl, plan, ld in ((mh, mg, set(sh) - set(sg), plan_h, ldh),
                                               (mg, mh, set(sg) - set(sh), plan_g, ldg)):
        gone = {n for n, c in side_o["cells"].items() if c["type"] in ("FDRE", "FDSE") and n not in side_m["cells"]}
        drv, loads = nets(side_o)
        for n in sorted(side_srl):
            length = srl_shape(n, side_m["cells"][n], ld)[0]
            chain = other_chain(side_o, n, gone, drv, loads, length)
            if used & set(chain):
                raise Refuse(f"{n}: chain overlaps another SRL's chain")
            used |= set(chain)
            plan[n] = chain
    first = next((n for n in sorted(set(sh) - set(sg)) if len(plan_h[n]) >= 2), None) if mutant == "srl" else None
    if mutant == "srl" and first is None:
        raise Refuse("mutant srl: no one-side gate SRL of length >= 2")
    ng, _ = expand_side(mg, plan_g, maxbit(mg) + 1)
    nh, _ = expand_side(mh, plan_h, maxbit(mh) + 1, mutant_first=first)
    return {"srl_pass": "expanded", "srl_gold": ng, "srl_gate": nh, "srl_gate_only": len(set(sh) - set(sg)),
            "srl_gold_only": len(set(sg) - set(sh)), "srl_ff_mapped": len(used), "srl_mutant": first}


def normalize(g, h, negctl=False, mutant=None):
    mg, mh = top(g), top(h)
    names = [n for n, c in mg["cells"].items() if c["type"] in ("FDRE", "FDSE") and n in mh["cells"]
             and mh["cells"][n]["type"] in ("FDRE", "FDSE") and sig(c) != sig(mh["cells"][n])]
    ng, nh = maxbit(mg) + 1, maxbit(mh) + 1
    live = 0
    for i, n in enumerate(names):
        dg = dh = None
        if negctl:
            for side, term in (("g", "sr"), ("h", "sr"), ("g", "ce"), ("h", "ce")):
                c = (mg if side == "g" else mh)["cells"][n]
                pin = ("S" if c["type"] == "FDSE" else "R") if term == "sr" else "CE"
                if not const(c["connections"][pin]):
                    if side == "g":
                        dg = term
                    else:
                        dh = term
                    live += 1
                    break
        rewrite(mg, n, ng + i, dg)
        rewrite(mh, n, nh + i, dh, flip=(mutant == "init" and i == 0))
    normalize.live = live
    return names


def _sel_name(n):
    s = n[1:] if n.startswith("\\") else n
    return "".join("\\" + ch if ch in "[]*?\\" else ch for ch in s)


def regcorr_chunked(out, gold_js, gate_js, chunks):
    import re
    out = Path(out).resolve()
    res = {"mode": "regcorr", "proven": False, "failed": False, "chunks": chunks}
    srl = [t for t in ste.REG_TYPES if t not in ste.FF_PINS]
    sides = {}
    for side, js in (("gold_ns", gold_js), ("gate_ns", gate_js)):
        src = out / f"{side}.src.json"
        if not src.exists():
            ste.hw_init(js, src)
        ns = out / f"{side}.ns.json"
        if not ns.exists():
            ste.nextstate_json(src, ns)
        sides[side] = (src, ste.prep_side(ns, side, out, srl))
    fg, fh = ste.netlist_facts(sides["gold_ns"][0], ste.REG_TYPES), ste.netlist_facts(sides["gate_ns"][0], ste.REG_TYPES)
    regs = lambda f: {k for k, v in f["cut"].items() if v["type"] in ste.REG_TYPES}
    res["registers"] = [len(regs(fg)), len(regs(fh))]
    res["cut_diff"] = ste.compare_cut(fg["cut"], fh["cut"])
    res["x_tied_zero"] = {"n": [len(fg["x_conn"]), len(fh["x_conn"])]}
    if regs(fg) != regs(fh):
        res["not_applicable"] = "register sets differ"
        return res
    if res["cut_diff"]:
        res["failed"] = True
        return res
    ports = {}
    for side in ("gold_ns", "gate_ns"):
        t = Path(sides[side][1]).read_text(errors="replace")
        ports[side] = sorted({(m.group(2) or m.group(1)).strip() for m in
                              re.finditer(r"^\s*wire\s(?:.*\s)?output\s+\d+\s+(\S+)(?:\s+#\s+(\S+))?\s*$", t, re.M)})
    if ports["gold_ns"] != ports["gate_ns"]:
        res["error"] = "output ports differ between the prepared sides"
        return res
    names = ports["gold_ns"]
    res["outputs"] = len(names)
    if not names:
        res["error"] = "no output ports found in the prepared sides"
        return res
    verdicts = []
    for k in range(chunks):
        keep = set(names[k::chunks])
        ck = out / f"chunk{k}"
        ck.mkdir(exist_ok=True)
        for side in ("gold_ns", "gate_ns"):
            lines = []
            for ln in Path(sides[side][1]).read_text(errors="replace").splitlines(keepends=True):
                m = re.match(r"^(\s*wire\s(?:.*\s)?)output\s+\d+\s+(\S+)((?:\s+#\s+(\S+))?\s*)$", ln.rstrip("\n"))
                if m and (m.group(4) or m.group(2)).strip() not in keep:
                    ln = f"{m.group(1)}{m.group(2)}{m.group(3)}\n"
                lines.append(ln)
            (ck / f"{side}.in.il").write_text("".join(lines))
        ys = [f"read_rtlil {ck / 'gold_ns.in.il'}", f"read_rtlil {ck / 'gate_ns.in.il'}", "opt_clean",
              "select gold_ns", f"write_rtlil -selected {ck / 'gold_ns.il'}", "select -clear",
              "select gate_ns", f"write_rtlil -selected {ck / 'gate_ns.il'}"]
        (ck / "cut.ys").write_text("\n".join(ys) + "\n")
        if not ((ck / "gold_ns.il").exists() and (ck / "gate_ns.il").exists()):
            if ste.run([ste.tool("yosys"), "-q", "-s", str(ck / "cut.ys")], ck / "cut.log") != 0:
                res["error"] = f"chunk {k}: cut failed ({ck / 'cut.log'})"
                return res
            for side in ("gold_ns", "gate_ns"):
                (ck / f"{side}.in.il").unlink(missing_ok=True)
            got = len(re.findall(r"^\s*wire\s(?:.*\s)?output\s+\d+\s", (ck / "gold_ns.il").read_text(errors="replace"), re.M))
            if got != len(keep):
                res["error"] = f"chunk {k}: {got} output ports after the cut, {len(keep)} expected"
                return res
        aig, err = ste.miter_aig(ck, ck / "gold_ns.il", ck / "gate_ns.il", "regcorr")
        if err:
            res["error"] = f"chunk {k}: {err}"
            return res
        log = ck / "seq_regcorr.log"
        if not log.exists() or not re.search(r"Networks are|was asserted|SATISFIABLE", log.read_text(errors="replace")):
            st = ck / "seq_regcorr.stats"
            ste.run([ste.tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats"], st, cwd=ck)
            nlat = re.search(r"lat\s*=\s*(\d+)", st.read_text(errors="replace"))
            cmd = "&get -n; &cec -m -v" if nlat and nlat.group(1) == "0" else "dprove -v"
            if ste.run([ste.tool("yosys-abc"), "-c", f"read_aiger {aig}; print_stats; {cmd}"], log, cwd=ck) == "timeout":
                res["timeout"] = True
        ok, bad, frame = ste.abc_verdict(log.read_text(errors="replace"))
        verdicts.append({"chunk": k, "outputs": len(keep), "proven": ok, "mismatch_some_state": bad})
        if not ok:
            break
    res["chunk_verdicts"] = verdicts
    res["proven"] = len(verdicts) == chunks and all(v["proven"] for v in verdicts)
    res["mismatch_some_state"] = any(v["mismatch_some_state"] for v in verdicts)
    if res["mismatch_some_state"]:
        res["inconclusive"] = "register inputs or outputs differ for some register state (maybe unreachable)"
    return res


def prove(gold, gate, out, negctl=False, mutant=None, chunks=1, negedge_map=True):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    g, h = json.loads(Path(gold).read_text()), json.loads(Path(gate).read_text())
    negedge = negedge_types(g) + negedge_types(h) if negedge_map else 0
    rec = {"gold": str(gold), "gate": str(gate), "gold_sha256": hashlib.sha256(Path(gold).read_bytes()).hexdigest(),
           "gate_sha256": hashlib.sha256(Path(gate).read_bytes()).hexdigest(), "negctl": negctl, "mutant": mutant,
           "checker_sha256": hashlib.sha256(Path(ste.__file__).read_bytes()).hexdigest()[:16]}
    rec["ramb_x_ports_dropped"] = ramb_x_ports(g, h)
    rec["negedge_ff_mapped"] = negedge
    try:
        rec.update(expand_srls(g, h, mutant))
    except Refuse as e:
        rec["verdict"] = f"UNPROVEN (shift-register pass refused: {e})"
        (out / "result.json").write_text(json.dumps(rec, indent=1) + "\n")
        return rec
    names = normalize(g, h, negctl, mutant if mutant == "init" else None)
    rec["ff_normalized"] = len(names)
    rec["ff_normalized_names"] = names[:40]
    if (negctl or mutant == "init") and not names:
        rec["verdict"] = "NO CONTROL (no rewritten flip-flop)"
        (out / "result.json").write_text(json.dumps(rec, indent=1) + "\n")
        return rec
    if negctl and not normalize.live:
        rec["verdict"] = "NO CONTROL (no rewritten flip-flop has a live set / reset or enable pin)"
        (out / "result.json").write_text(json.dumps(rec, indent=1) + "\n")
        return rec
    gp, hp, chk = out / "gold_in.json", out / "gate_in.json", out / "chk"
    gp.write_text(json.dumps(g))
    hp.write_text(json.dumps(h))
    shutil.rmtree(chk, ignore_errors=True)
    chk.mkdir()
    ste.CONFIG.update(dry_run=False)
    r = ste.check_regcorr(chk, gp, hp) if chunks <= 1 else regcorr_chunked(chk, gp, hp, chunks)
    gp.unlink()
    hp.unlink()
    rec["result"] = r
    rec["verdict"] = "PROVEN" if r.get("proven") else "NOT PROVEN"
    if (negctl or mutant == "init") and r.get("proven"):
        rec["verdict"] = "INVALID CONTROL (the mutated netlist proves)"
    (out / "result.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gold")
    ap.add_argument("gate")
    ap.add_argument("out")
    ap.add_argument("--negctl", action="store_true")
    ap.add_argument("--mutant", choices=["init", "srl"])
    ap.add_argument("--chunks", type=int, default=1,
                    help="split the combinational miter by output port into this many cones (bounded memory)")
    a = ap.parse_args()
    rec = prove(a.gold, a.gate, a.out, a.negctl, a.mutant, a.chunks)
    print(json.dumps({k: rec.get(k) for k in ("verdict", "ff_normalized", "ramb_x_ports_dropped", "negctl", "mutant",
                                              "srl_pass", "srl_gate_only", "srl_ff_mapped", "srl_mutant")}))
    want = "NOT PROVEN" if (a.negctl or a.mutant) else "PROVEN"
    sys.exit(0 if rec["verdict"] == want else 1)


if __name__ == "__main__":
    main()
