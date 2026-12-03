"""Synthesis gap against Vivado's own netlist on the same RTL (docs/wip/synth-gap.md).

  synth_gap.py stats --designs rv_soc rv_mul rv_big bram hft_tick [--recipes base syn2]   netlist features
  synth_gap.py paths --designs ... [--recipe syn2] [-n 50]                                per-endpoint depth, matched

Netlists: Vivado = synth_design + opt_design of the RTL (build/syndepth/<design>/netlist.v, read through
synth_depth.vref_json); ours = flow/synth_depth.py recipes (synth_timing cache). Depth figures use
synth_depth.analyse (placement-free model: one figure per cell arc, 0.5 ns per net).
"""
import argparse
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_depth as sd

st = sd.st
st.SCRIPTS.update({
    "sg_syn2t": "+&scorr; &sweep; &syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -t -v; &mfs",
    "sg_syn2nst": "+&syn2; &dc2; &dch -f -r; &ps; &if {W} {D} {R} -t -v; &mfs",
})
X1 = sd.X1CAL
NEW = {
    "sgt": dict(X1, abc9_script="sg_syn2t"),
    "sgrt": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=2150),
    "sgrt13": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=1300),
    "sgfn": dict(X1, abc9_script="syn2", fsm="none"),
    "sgtn": dict(X1, abc9_script="sg_syn2t", sd_maxlut=6),
    "sgrtn": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=2150, sd_maxlut=6),
    "sgrt13n": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=1300, sd_maxlut=6),
    "sgrtnw7": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=2150, sd_maxlut=6, W=700),
    "sgrtnw10": dict(X1, abc9_script="sg_syn2nst", sd_ramdly=2150, sd_maxlut=6, W=1000),
    "sgrtns": dict(X1, scratch=[X1["scratch"], "sg.share 1"], abc9_script="sg_syn2nst", sd_ramdly=2150, sd_maxlut=6),
    "sgrtk": dict(X1, abc9_script="sg_syn2t", sd_ramdly=2150, sd_maxlut=6, sg_bb=True),
}
for k, v in list(NEW.items()):
    NEW["dq_" + k] = dict(v, dspq=True)
sd.RECIPES.update(NEW)

_script = st.script


def _script_sg(top, o, period_ps, clkbuf_pass=None):
    """st.script with the sg hooks, keyed on scratchpad markers so that the recipe's script (and cache key) says so:
    sg.share 1 = `share -aggressive; opt` between synth_xilinx's coarse and map_memory steps."""
    s = _script(top, o, period_ps, clkbuf_pass)
    if "scratchpad -set sg.share 1" in s:
        sx = f"synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
        m = re.search(re.escape(sx) + r" -run (\w*):map_luts", s)
        assert m, "sg.share needs the split map_luts form"
        s = (s[:m.start()] + f"{sx} -run {m.group(1)}:map_memory; share -aggressive; opt; {sx} -run map_memory:map_luts"
             + s[m.end():])
    return s


st.script = _script_sg

BB_DIR = sd.ROOT / "build" / "sgap" / "lib"
_sd_synth = sd.synth


def _synth_sg(design, recipe, dry):
    """synth_depth.synth with the black-box delay box for recipes with sg_bb (the box library file is swapped)."""
    if not sd.RECIPES.get(recipe, {}).get("sg_bb"):
        return _sd_synth(design, recipe, dry)
    orig = sd.ramdly_pre

    def pre_bb(ps):
        lib = BB_DIR / f"sg_ramdly_bb_{ps}.v"
        if not lib.exists():
            lib.parent.mkdir(parents=True, exist_ok=True)
            lib.write_text(f"(* abc9_box, blackbox *)\nmodule SD_RAMDLY(input A, output Y);\n  specify\n"
                           f"    (A => Y) = {ps};\n  endspecify\nendmodule\n")
        return orig(ps).replace(str(sd.RAMDLY_DIR / f"sd_ramdly_lib_{ps}.v"), str(lib))

    sd.ramdly_pre = pre_bb
    try:
        return _sd_synth(design, recipe, dry)
    finally:
        sd.ramdly_pre = orig


sd.synth = _synth_sg

WIN = sd.CONFIG["win"] / "build"
VREF_RUN = {"rv_soc": {"syn2": "rv_soc_p5_vref_syn2_exact", "base": "rv_soc_p5_vref_exact"},
            "rv_mul": {"syn2": "rv_mul_p5_vref_syn2_exact", "base": "rv_mul_p5_vref_dq_exact"},
            "rv_big": {"dq_syn2": "rv_big_p5_vref_sd_dq_syn2_exact", "dq": "rv_big_p5_vref_sd_dq_exact",
                       "base": "rv_big_p5_vref_exact", "syn2": "rv_big_p5_vref_syn2_exact"},
            "bram": {"syn2": "bram_p5_vref_syn2_exact", "base": "bram_p5_vref_exact"},
            "hft_tick": {"syn2": "hft_tick_p4_vref_sd_syn2_exact", "base": "hft_tick_p4_vref_exact"}}
VIV_ALONE = {"rv_soc": "qor/rv_soc_p5", "rv_mul": "qor/rv_mul_p5", "rv_big": "qor/rv_big_p5", "bram": "qor/bram_p5",
             "hft_tick": None}
CONST = ("0", "1", "x", "z")


def load(js):
    m = sd.top_module(js)
    return m


def drivers_loads(m):
    drv, loads = {}, defaultdict(list)
    for n, c in m["cells"].items():
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            for i, b in enumerate(bits):
                if not isinstance(b, int):
                    continue
                if dirs.get(p) == "output":
                    drv[b] = (n, p, i)
                elif dirs.get(p) == "input":
                    loads[b].append((n, p, i))
    return drv, loads


def is_const(bits):
    return all(not isinstance(b, int) for b in bits)


def lut_inputs(c):
    return [b for p, bits in sorted(c["connections"].items()) if p.startswith("I") for b in bits if isinstance(b, int)]


def pairable(m):
    """Greedy upper bound of LUT pairs that fit one LUT6_2 (union of inputs <= 5, both <= 5 inputs)."""
    luts = {n: frozenset(lut_inputs(c)) for n, c in m["cells"].items() if sd.LUT_RE.match(c["type"]) and c["type"] != "INV"}
    small = {n: s for n, s in luts.items() if len(s) <= 5}
    by_in = defaultdict(list)
    for n, s in small.items():
        for b in s:
            by_in[b].append(n)
    used, pairs = set(), 0
    for n in sorted(small, key=lambda x: -len(small[x])):
        if n in used:
            continue
        s = small[n]
        best = None
        for b in s:
            cand = by_in[b]
            if len(cand) > 64:
                continue
            for o in cand:
                if o == n or o in used:
                    continue
                u = len(s | small[o])
                if u <= 5 and (best is None or u < best[0]):
                    best = (u, o)
        if best:
            used.update((n, best[1]))
            pairs += 1
    return len(luts), len(small), pairs


def const_bits(m):
    out = set()
    for c in m["cells"].values():
        if c["type"] in ("GND", "VCC"):
            for bits in c["connections"].values():
                out.update(b for b in bits if isinstance(b, int))
    return out


def ctrl_sets(m):
    cb = const_bits(m)
    sets = Counter()
    ce_used = sr_used = 0
    types = Counter()
    for n, c in m["cells"].items():
        t = c["type"]
        if not sd.FF_RE.match(t):
            continue
        types[t] += 1
        cn = c["connections"]
        clk = tuple(cn.get("C", []))
        ce = tuple("k" if b in cb else b for b in cn.get("CE", ["1"]))
        sr = tuple("k" if b in cb else b for b in cn.get("R", cn.get("S", cn.get("CLR", cn.get("PRE", ["0"])))))
        if not is_const(ce) or ce != ("1",):
            ce_used += 1 if not is_const(ce) else 0
        if not is_const(sr):
            sr_used += 1
        kind = "async" if t in ("FDCE", "FDPE") else "sync"
        sets[(clk, ce if not is_const(ce) else "1", sr if not is_const(sr) else "0", kind)] += 1
    return types, ce_used, sr_used, sets


def fanouts(m, loads):
    out = []
    drv_cells = m["cells"]
    for n, c in drv_cells.items():
        t = c["type"]
        if not (sd.LUT_RE.match(t) or sd.FF_RE.match(t)):
            continue
        for p, bits in c["connections"].items():
            if c.get("port_directions", {}).get(p) != "output":
                continue
            for b in bits:
                if isinstance(b, int):
                    out.append(len(loads.get(b, [])))
    return out


def stats(js):
    m = load(js)
    drv, loads = drivers_loads(m)
    cnt = Counter(c["type"] for c in m["cells"].values())
    luthist = {k: cnt.get(f"LUT{k}", 0) for k in range(1, 7)}
    nlut, nsmall, pairs = pairable(m)
    types, ce_used, sr_used, sets = ctrl_sets(m)
    fo = fanouts(m, loads)
    car = sd.carry_chains(m)
    s = sd.summary(js)
    regs = sd.hard_regs_ours(js)
    return {"lut": nlut, "luthist": luthist, "lut_le5": nsmall, "pairs": pairs, "ff": sum(types.values()),
            "fftypes": dict(types), "ce_used": ce_used, "sr_used": sr_used, "ctrl_sets": len(sets),
            "muxf7": cnt.get("MUXF7", 0), "muxf8": cnt.get("MUXF8", 0), "carry": car,
            "lutram": sum(v for k, v in cnt.items() if sd.LUTRAM_RE.match(k)),
            "srl": sum(v for k, v in cnt.items() if sd.SRL_RE.match(k)),
            "ramb": sum(v for k, v in cnt.items() if sd.RAMB_RE.match(k)), "dsp": cnt.get("DSP48E1", 0),
            "regs": sd.fmt_regs(regs),
            "fo16": sum(1 for x in fo if x >= 16), "fo64": sum(1 for x in fo if x >= 64), "fomax": max(fo or [0]),
            "fomean": statistics.mean(fo) if fo else 0,
            "top_est": s["top_est"], "top_lut": s["top_lut"], "top_carry": s["top_carry"], "max_est": s["max_est"],
            "over5": s["over"][5.0]}



def norm_viv(name):
    """Vivado cell name -> RTL register bit key: u_cpu/reg_out_reg[26] -> u_cpu.reg_out[26]."""
    n = name.replace("/", ".")
    n = re.sub(r"_rep(__\d+)?$", "", n)
    n = re.sub(r"_reg((\[\d+\])*)$", r"\1", n)
    n = re.sub(r"_reg((\[\d+\])*)$", r"\1", n)
    return n


def norm_ours_net(name, idx, width):
    n = name.lstrip("\\")
    return n + (f"[{idx}]" if width > 1 else "")


def ours_ff_keys(m):
    """FF cell -> key from the public name of its Q net."""
    bitname = {}
    for nm, nn in m["netnames"].items():
        if nm.startswith("$") or nn.get("hide_name"):
            continue
        bits = nn["bits"]
        off = nn.get("offset", 0)
        for i, b in enumerate(bits):
            if isinstance(b, int) and b not in bitname:
                key = nm.lstrip("\\") + (f"[{i + off}]" if len(bits) > 1 else "")
                bitname[b] = key
    out = {}
    for n, c in m["cells"].items():
        if sd.FF_RE.match(c["type"]):
            q = c["connections"].get("Q", [None])[0]
            if q in bitname:
                out[n] = bitname[q]
    return out


def viv_ff_keys(m):
    out = {}
    for n, c in m["cells"].items():
        if sd.FF_RE.match(c["type"]):
            out[n] = norm_viv(n)
    return out


def per_cell(js):
    m, ends = sd.analyse(js)
    best = {}
    for e in ends:
        cell, pin = e[5].rsplit("/", 1)
        if cell not in best or e[0] > best[cell][0]:
            best[cell] = (e[0], e[1] - 1, e[2], e[3], e[4], pin)
    return m, best


def read_paths(path, n):
    """The first n distinct endpoint cells of a paths_noicap.txt (slack, route, logic, pin list) or a
    worst_paths.txt (slack, start pin, end pin), ICAP paths left out."""
    rows = []
    seen = set()
    if not path.exists():
        return rows
    for ln in path.read_text().splitlines():
        p = ln.split("\t")
        if len(p) < 4:
            p = ln.split()
            if len(p) < 3:
                continue
            ep = p[2]
            sl = float(p[0])
        else:
            sl = float(p[0])
            ep = p[3].split()[-1]
        cell = ep.rsplit("/", 1)[0]
        if "icap" in ln.lower() or cell in seen:
            continue
        seen.add(cell)
        rows.append((sl, cell, ep.rsplit("/", 1)[1], p))
        if len(rows) >= n:
            break
    return rows


def cmd_paths(a):
    for d in a.designs:
        rec = a.recipe if not (d == "rv_big" and not a.recipe.startswith("dq")) else ("dq" if a.recipe == "base" else "dq_" + a.recipe)
        ours_js = sd.netlist(d, rec)
        viv_js = sd.vref_json(d)
        mo, bo = per_cell(ours_js)
        mv, bv = per_cell(viv_js)
        ko = ours_ff_keys(mo)
        kv = viv_ff_keys(mv)
        inv = defaultdict(list)
        for c, k in kv.items():
            inv[k].append(c)
        rep = sum(1 for c in kv if re.search(r"_rep(__\d+)?$", c))
        matched = sum(1 for c, k in ko.items() if k in inv)
        print(f"\n## {d} ({rec})  ours FF {len(ko)} named, matched to Vivado {matched}; Vivado FF {len(kv)}, _rep copies {rep}")
        run = VREF_RUN[d].get(rec) or VREF_RUN[d].get("syn2")
        rows = read_paths(WIN / "exact" / run / "paths_noicap.txt", a.n)
        sources = [("vref " + run, rows)]
        model = sorted(((v[0], c) for c, v in bo.items() if sd.FF_RE.match(mo["cells"][c]["type"])), reverse=True)[:a.n]
        sources.append(("model", [(None, c, bo[c][5], None) for _, c in model]))
        for label, rws in sources:
            agg = defaultdict(list)
            unmatched = 0
            lines = []
            for sl, cell, pin, raw in rws:
                if cell not in mo["cells"]:
                    unmatched += 1
                    continue
                o = bo.get(cell)
                k = ko.get(cell)
                vc = inv.get(k, []) if k else []
                if not o or not vc:
                    unmatched += 1
                    lines.append(f"  {cell} key={k} ours {o[1] if o else '-'} lv: no Vivado match")
                    continue
                v = max((bv[x] for x in vc if x in bv), key=lambda t: t[0], default=None)
                if not v:
                    unmatched += 1
                    continue
                agg["o_ns"].append(o[0]); agg["v_ns"].append(v[0])
                agg["o_lv"].append(o[1]); agg["v_lv"].append(v[1])
                agg["o_lut"].append(o[2]); agg["v_lut"].append(v[2])
                agg["o_c4"].append(o[3]); agg["v_c4"].append(v[3])
                agg["o_ram"].append(1 if sd.RAMB_RE.match(mo["cells"].get(o[4], {}).get("type", "")) else 0)
                agg["v_ram"].append(1 if sd.RAMB_RE.match(mv["cells"].get(v[4], {}).get("type", "")) else 0)
                agg["v_pin"].append(v[5]); agg["o_pin"].append(o[5])
                lines.append(f"  {k}: ours {o[1]} lv ({o[2]} LUT {o[3]} C4, {o[0]:.2f} ns, pin {o[5]}, from {o[4][-30:]}) | "
                             f"Vivado {v[1]} lv ({v[2]} LUT {v[3]} C4, {v[0]:.2f} ns, pin {v[5]}, from {v[4][-30:]})")
            n = len(agg["o_ns"])
            if n:
                mean = lambda x: statistics.mean(agg[x])
                print(f"### {label}: {n} matched of {len(rws)} ({unmatched} unmatched)")
                print(f"  ours  : {mean('o_lv'):.2f} levels, {mean('o_lut'):.2f} LUT, {mean('o_c4'):.2f} CARRY4, est {mean('o_ns'):.2f} ns, "
                      f"from RAM {sum(agg['o_ram'])}, pins {dict(Counter(agg['o_pin']))}")
                print(f"  Vivado: {mean('v_lv'):.2f} levels, {mean('v_lut'):.2f} LUT, {mean('v_c4'):.2f} CARRY4, est {mean('v_ns'):.2f} ns, "
                      f"from RAM {sum(agg['v_ram'])}, pins {dict(Counter(agg['v_pin']))}")
            if a.verbose:
                print("\n".join(lines[:a.verbose]))


def cmd_stats(a):
    hdr = ("| design | netlist | LUT | LUT1/2/3/4/5/6 | LUT<=5 in / greedy pairs | FF (FDRE/FDSE/FDCE/FDPE) | FF with CE / SR | "
           "control sets | CARRY4 (chains, carry-only, short) | MUXF7/8 | LUTRAM / SRL | fanout>=16 / >=64 / max | "
           "est. worst-50 ns (LUT / C4) | endpoints > 5 ns | BRAM / DSP regs |")
    print(hdr)
    print("|" + "---|" * (hdr.count("|") - 1))
    for d in a.designs:
        rows = [("Vivado", sd.vref_json(d))]
        for r in a.recipes:
            rr = r
            if d == "rv_big" and not r.startswith("dq"):
                rr = "dq" if r == "base" else "dq_" + r
            rows.append((rr, sd.netlist(d, rr)))
        for label, js in rows:
            if not js:
                continue
            s = stats(js)
            h = s["luthist"]
            ft = s["fftypes"]
            c = s["carry"]
            print(f"| {d} | {label} | {s['lut']} | {'/'.join(str(h[k]) for k in range(1, 7))} | {s['lut_le5']} / {s['pairs']} | "
                  f"{s['ff']} ({ft.get('FDRE', 0)}/{ft.get('FDSE', 0)}/{ft.get('FDCE', 0)}/{ft.get('FDPE', 0)}) | "
                  f"{s['ce_used']} / {s['sr_used']} | {s['ctrl_sets']} | {c['carry4']} ({c['chains']}, {c['cmp_carry4']}, {c['short_chains']}) | "
                  f"{s['muxf7']}/{s['muxf8']} | {s['lutram']} / {s['srl']} | {s['fo16']} / {s['fo64']} / {s['fomax']} | "
                  f"{s['top_est']:.2f} ({s['top_lut']:.1f} / {s['top_carry']:.1f}) | {s['over5']} | {s['regs']} |", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stats", "paths", "synth", "depth", "equiv"])
    ap.add_argument("--designs", nargs="+", default=["rv_soc", "rv_mul", "rv_big", "bram", "hft_tick"])
    ap.add_argument("--recipes", nargs="+", default=["base", "syn2"])
    ap.add_argument("--recipe", default="syn2")
    ap.add_argument("-n", type=int, default=50)
    ap.add_argument("-v", "--verbose", type=int, default=0)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--vivado", action="store_true")
    a = ap.parse_args()
    {"stats": cmd_stats, "paths": cmd_paths, "synth": sd.cmd_synth, "depth": sd.cmd_depth, "equiv": sd.cmd_equiv}[a.cmd](a)


if __name__ == "__main__":
    main()
