"""Self-test of the sequential equivalence check (flow/synth_timing_equiv.py check_seq, used by synth_depth.py equiv,
the area synthesis script equiv, the retime check script --seq, the negative-control script). Small gold / gate netlist pairs with a known answer;
the check must fail every non-equivalent pair and prove every equivalent one.

  python3 flow/equiv_seq_check.py --run [--out DIR] [--with-unsound]

--with-unsound also runs the pre-2026-11-11 check (UNSOUND_ignore_gold_zero) on every pair and prints what it
says (expected: it "proves" init01, lutbit and bram_param). Exit status 0 = all pass.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_timing_equiv as eq

ROOT = eq.ROOT

CONFIG = {
    "out": ROOT / "build" / "equiv_seq_check",
    "dirs": {"C": "input", "CE": "input", "R": "input", "S": "input", "D": "input", "Q": "output",
             "I0": "input", "I1": "input", "O": "output"},
}

PORTS = {"clk": ("input", [2]), "a": ("input", [3]), "t": ("input", [4]), "q": ("output", [5])}


def ff(init, d, q, typ="FDRE"):
    rs = "R" if typ == "FDRE" else "S"
    return {"type": typ, "parameters": {"INIT": init},
            "port_directions": {"C": "input", "CE": "input", rs: "input", "D": "input", "Q": "output"},
            "connections": {"C": [2], "CE": ["1"], rs: ["0"], "D": [d], "Q": [q]}}


def lut(k, init, ins, o):
    pd = {f"I{i}": "input" for i in range(k)}
    pd["O"] = "output"
    con = {f"I{i}": [b] for i, b in enumerate(ins)}
    con["O"] = [o]
    return {"type": f"LUT{k}", "parameters": {"INIT": init}, "port_directions": pd, "connections": con}


def ramb(init00):
    pd = {"CLKARDCLK": "input", "ENARDEN": "input", "ADDRARDADDR": "input", "DOADO": "output"}
    con = {"CLKARDCLK": [2], "ENARDEN": ["1"], "ADDRARDADDR": ["0"] * 4 + [3, 4] + ["0"] * 8, "DOADO": [6] + [20 + i for i in range(15)]}
    p = {"INIT_00": init00, "READ_WIDTH_A": "00000000000000000000000000010010", "DOA_REG": "00000000000000000000000000000000"}
    return {"type": "RAMB18E1", "parameters": p, "port_directions": pd, "connections": con}


def netlist(cells, extra_ports=None):
    ports = dict(PORTS, **(extra_ports or {}))
    mods = {}
    for c in cells.values():
        c.setdefault("hide_name", 0)
        c.setdefault("attributes", {})
        if c["type"] in ("RAMB18E1", "FDRE", "FDSE"):
            mods[c["type"]] = {"attributes": {"blackbox": "00000000000000000000000000000001"}, "cells": {}, "netnames": {},
                                "ports": {p: {"direction": d, "bits": list(range(100 + 20 * i, 100 + 20 * i + len(c["connections"][p])))}
                                          for i, (p, d) in enumerate(c["port_directions"].items())}}
    mods["top"] = {"attributes": {"top": "00000000000000000000000000000001"},
                   "ports": {n: {"direction": d, "bits": b} for n, (d, b) in ports.items()},
                   "cells": cells,
                   "netnames": {n: {"hide_name": 0, "bits": b, "attributes": {}} for n, (d, b) in ports.items()}}
    return {"modules": mods}


def cases():
    c = {}
    c["init01"] = (netlist({"ff": ff("0", 4, 5)}), netlist({"ff": ff("1", 4, 5)}), False,
                   "one flip-flop driving the output, INIT 0 vs 1 (differs in cycle 0 only, gold 0 / gate 1)")
    c["lutbit"] = (netlist({"r": ff("1", 4, 6), "l": lut(2, "1000", [3, 6], 5)}),
                   netlist({"r": ff("1", 4, 6), "l": lut(2, "1010", [3, 6], 5)}), False,
                   "one LUT bit that is reachable only when a register is 0 (gold 0 / gate 1)")
    c["lutbit_rev"] = (netlist({"r": ff("1", 4, 6), "l": lut(2, "1010", [3, 6], 5)}),
                       netlist({"r": ff("1", 4, 6), "l": lut(2, "1000", [3, 6], 5)}), False,
                       "the same pair the other way round (gold 1 / gate 0)")
    c["equiv_recode"] = (netlist({"r": ff("1", 4, 6), "l": lut(2, "1000", [3, 6], 5)}),
                         netlist({"n": lut(1, "01", [4], 7), "s": ff("0", 7, 6), "l": lut(2, "0010", [3, 6], 5)}), True,
                         "equivalent: the gate keeps the inverted state (other INIT, other LUTs)")
    c["equiv_xinit"] = (netlist({"ff": ff("x", 4, 5)}), netlist({"ff": ff("0", 4, 5)}), True,
                        "equivalent: FDRE without INIT powers up at 0 (hw_init)")
    c["xinit_fdse"] = (netlist({"ff": ff("x", 4, 5, "FDSE")}), netlist({"ff": ff("0", 4, 5, "FDSE")}), False,
                       "FDSE without INIT powers up at 1, not 0")
    z = "0" * 256
    c["bram_param"] = (netlist({"ram": ramb(z), "l": lut(1, "10", [6], 5)}),
                       netlist({"ram": ramb(z[:-1] + "1"), "l": lut(1, "10", [6], 5)}), False,
                       "block RAM contents differ (INIT_00 bit 0), logic identical: the cut cell's parameters")
    c["bram_equiv"] = (netlist({"ram": ramb(z), "l": lut(1, "10", [6], 5)}),
                       netlist({"ram": ramb(z), "l": lut(1, "10", [6], 5)}), True,
                       "the same block RAM netlist on both sides")
    rc_g = {"r": ff("1", 4, 6), "l": lut(2, "1000", [3, 6], 5)}
    c["rc_equiv"] = (netlist(rc_g), netlist({"r": ff("1", 4, 6), "n": lut(1, "01", [3], 7), "l": lut(2, "0100", [7, 6], 5)}),
                     True, "regcorr: same register, the logic after it restructured (a & r as ~(~a) & r)")
    ce_ff = ff("0", 4, 5)
    ce_ff["connections"]["CE"] = [3]
    mux = "".join(str((i & 1) if (i >> 1) & 1 else (i >> 2) & 1) for i in range(7, -1, -1))
    c["rc_ce_fold"] = (netlist({"r": ce_ff}), netlist({"m": lut(3, mux, [4, 3, 5], 7), "r": ff("0", 7, 5)}), True,
                       "regcorr: the enable folded into D (CE = a, D = t vs CE = 1, D = a ? t : q): pins differ, next state equal")
    c["rc_init"] = (netlist(rc_g), netlist({"r": ff("0", 4, 6), "l": lut(2, "1000", [3, 6], 5)}), False,
                    "regcorr: same register name, INIT 1 vs 0")
    c["rc_lutbit"] = (netlist(rc_g), netlist({"r": ff("1", 4, 6), "l": lut(2, "1010", [3, 6], 5)}), False,
                      "regcorr: the LUT bit only reachable when r = 0 (gold 0 / gate 1)")
    c["pc_retime"] = (netlist({"s": ff("0", 4, 6), "l": lut(1, "01", [6], 5)}),
                      netlist({"n": lut(1, "01", [4], 7), "s2": ff("1", 7, 5)}), True,
                      "pcorr: register moved across an inverter, INIT moved with it (no pair)")
    c["pc_retime_init"] = (netlist({"s": ff("0", 4, 6), "l": lut(1, "01", [6], 5)}),
                           netlist({"n": lut(1, "01", [4], 7), "s2": ff("0", 7, 5)}), False,
                           "pcorr: the same move with the INIT not inverted (differs in cycle 0)")
    c["pc_pair_equiv"] = (netlist({"r": ff("1", 4, 5)}), netlist({"b": lut(1, "10", [4], 7), "r": ff("1", 7, 5)}), True,
                          "pcorr: paired register, its D through a buffer LUT on one side")
    c["pc_pair_lutbit"] = (netlist({"r": ff("1", 4, 5)}), netlist({"g": lut(2, "1000", [3, 4], 7), "r": ff("1", 7, 5)}),
                           False, "pcorr: paired register whose next state differs when a = 0 (a & t vs t)")
    fdce = lambda: {"type": "FDCE", "parameters": {"INIT": "0"},
                    "port_directions": {"C": "input", "CE": "input", "CLR": "input", "D": "input", "Q": "output"},
                    "connections": {"C": [2], "CE": ["1"], "CLR": [4], "D": [3], "Q": [5]}}
    c["pc_async"] = (netlist({"r": fdce()}), netlist({"r": fdce()}), False,
                     "pcorr: identical FDCE on both sides (asynchronous clear): refused, never proven")
    return c


def bounded_cases(d):
    import dsp_pipeline_check as dpc
    cs = cases()
    timeout_s, run = eq.CONFIG["timeout_s"], eq.run
    sides = {}
    for n in ("equiv_recode", "init01"):
        s = d / n
        s.mkdir(parents=True, exist_ok=True)
        for side, j in zip(("gold", "gate"), cs[n]):
            (s / f"{side}.in.json").write_text(json.dumps(j))
        sides[n] = (s, *(eq.prep_side(s / f"{side}.in.json", side, s) for side in ("gold", "gate")))
    see = lambda r, k: (r[k]["state"], r[k]["failed"], bool(r.get("timeout")))
    try:
        r = eq.check_seq_bounded(*sides["equiv_recode"], 10, sim_frames=20, sim_words=1, sim_rounds=2)
        got = [see(r, "bmc"), see(r, "sim")]
        yield "bd_clean", got == [("clean", False, False)] * 2, got
        r = eq.check_seq_bounded(*sides["init01"], 10, sim_frames=20, sim_words=1, sim_rounds=2)
        got = [see(r, "bmc"), see(r, "sim")]
        yield "bd_failed", got == [("failed", True, False)] * 2, got
        eq.CONFIG["timeout_s"] = 1
        r = eq.check_seq_bounded(*sides["equiv_recode"], 10, sim_frames=500, sim_words=64, sim_rounds=1000000)
        got = [see(r, "bmc"), see(r, "sim")]
        yield "bd_sim_timeout", got == [("clean", False, True), ("timeout", None, True)], got
        eq.CONFIG["timeout_s"] = timeout_s
        for n, text, state in (("bd_bmc_timeout", "   9 + : Var = 6.\nRuntime:  CNF = 0.0 sec\nNo output asserted in 10 frames. "
                                "Resource limit reached (timeout 900 sec). Time =   900.03 sec\n", "timeout"),
                               ("bd_bmc_killed", "   9 + : Var = 6.\n", "incomplete")):
            eq.run = lambda cmd, log, cwd=None, text=text: Path(log).write_text(text) and 0
            r = eq.check_seq_bounded(*sides["equiv_recode"], 16)
            (sides["equiv_recode"][0] / "bmc_strict_16.log").unlink()
            lab = dpc.seq_label({"undecided": True, "failed": False, "bmc": r["bmc"]})
            got = [see(r, "bmc"), lab]
            yield n, got == [(state, None, state == "timeout"), "timeout10" if state == "timeout" else "undecided"], got
    finally:
        eq.CONFIG["timeout_s"], eq.run = timeout_s, run


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--out", default=str(CONFIG["out"]))
    ap.add_argument("--with-unsound", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the work directory")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    cs = cases()
    if not a.run:
        for n, (_, _, exp, what) in cs.items():
            print(f"[dry] {n}: expect {'proven' if exp else 'not proven'} ({what})")
        return
    shutil.rmtree(out, ignore_errors=True)
    ok_all = []
    for n, (g, h, exp, what) in cs.items():
        d = out / n
        d.mkdir(parents=True, exist_ok=True)
        (d / "g.json").write_text(json.dumps(g))
        (d / "h.json").write_text(json.dumps(h))
        if n.startswith("pc_"):
            r = eq.check_pcorr(d / "pc", d / "g.json", d / "h.json")
            ok = bool(r.get("proven")) is exp and (exp or bool(r.get("failed") or r.get("cut_diff") or r.get("refused")))
            if n == "pc_async":
                ok = ok and bool(r.get("refused"))
            ok_all.append(ok)
            print(f"{'PASS' if ok else 'FAIL'} {n}: check_pcorr {'proven' if r.get('proven') else 'not proven'} "
                  f"({r.get('refused') or str(r.get('paired')) + ' paired'}; {what})", flush=True)
            continue
        if n.startswith("rc_"):
            r = eq.check_regcorr(d, d / "g.json", d / "h.json")
            ok = r.get("proven") is exp and (exp or bool(r.get("failed") or r.get("mismatch_some_state")))
            ok_all.append(ok)
            why = r.get("cut_diff") or ("mismatch for some register state" if r.get("mismatch_some_state") else "")
            print(f"{'PASS' if ok else 'FAIL'} {n}: check_regcorr {'proven' if r.get('proven') else 'not proven'} "
                  f"{why} ({what})", flush=True)
            continue
        gi = eq.prep_side(d / "g.json", "gold", d)
        hi = eq.prep_side(d / "h.json", "gate", d)
        r = eq.check_seq(d, gi, hi)
        ok = r.get("proven") is exp and (exp or r.get("failed"))
        ok_all.append(ok)
        why = r.get("cut_diff") or (f"cex frame {r.get('cex_frame')}" if r.get("cex_frame") is not None else "")
        line = f"{'PASS' if ok else 'FAIL'} {n}: strict check {'proven' if r.get('proven') else 'not proven'} {why} ({what})"
        if a.with_unsound:
            u = eq.check_seq(d, gi, hi, UNSOUND_ignore_gold_zero=True)
            line += f"; old check: {'proven' if u.get('dprove_equivalent') else 'not proven'}"
        print(line, flush=True)
    for n, ok, got in bounded_cases(out / "bounded"):
        ok_all.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} {n}: check_seq_bounded (state, failed, timeout) {got}", flush=True)
    print(f"== {sum(ok_all)}/{len(ok_all)} checks pass")
    if not a.keep:
        shutil.rmtree(out, ignore_errors=True)
    sys.exit(0 if all(ok_all) else 1)


if __name__ == "__main__":
    main()
