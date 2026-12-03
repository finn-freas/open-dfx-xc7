"""Functional checks of a retimed netlist against the unretimed one (docs/wip/retiming.md).

  retime_check.py GOLD.json GATE.json OUT_DIR [--seq] [--bmc N] [--sim DESIGN] [--hft]

--seq   sequential miter (hard blocks cut at their ports, every flip-flop at its power-up value, INIT x = the
        device's value), ABC dprove: equivalence from power-up for all cycles (flow/synth_timing_equiv.py's
        preparation; its miter is NOT used: see check_seq_strict)
--bmc N the same miter, bounded: yosys sat -seq N from the power-up state (first N cycles, no induction)
--sim   rv_soc / rv_mul / rv_big firmware lockstep bench, compared from the FIRST cycle (copy of
        flow/qor_area_sim.sh with the cycle > 2 exemption removed; the shared script is untouched)
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_timing_equiv as eq
from build_openxc7 import tool

ROOT = Path(__file__).resolve().parent.parent


def cut_cells(js, dst, types=("DSP48E1",)):
    """remove every cell of these types from a yosys JSON netlist: its outputs become top-level inputs and its
    inputs top-level outputs, named after the cell and port (the same on both sides of the miter); yosys' expose
    -evert does not cut a DSP48E1 instance"""
    j = json.loads(Path(js).read_text())
    m = [v for v in j["modules"].values() if v.get("attributes", {}).get("top")][0]
    n = 0
    for name in sorted(m["cells"]):
        c = m["cells"][name]
        if c["type"] not in types:
            continue
        dirs = c.get("port_directions", {})
        for p, bits in c["connections"].items():
            pn = "cut_%s_%s" % (re.sub(r"[^A-Za-z0-9_]", "_", name), p)
            if dirs.get(p) == "output":
                m["ports"][pn] = {"direction": "input", "bits": bits}
            elif any(not isinstance(b, str) for b in bits):
                m["ports"][pn] = {"direction": "output", "bits": bits}
        del m["cells"][name]
        n += 1
    Path(dst).write_text(json.dumps(j))
    return n


def check_seq_strict(out, gold, gate):
    """flow/synth_timing_equiv.py check_seq without `miter -ignore_gold_x`: with it, `setundef -zero` turns the
    x test into "gold == 0", so every mismatch with gold 0 / gate 1 was ignored (a flipped INIT driving a pin was
    "proven equivalent"). Every flip-flop has a defined power-up value here (hw_init), so no x needs ignoring.
    Since 2026-11-11 eq.check_seq is this strict check (plus the cut-cell comparison); this name is kept."""
    return eq.check_seq(out, gold, gate)


def bmc(out, gold_il, gate_il, n):
    log = out / f"bmc{n}.log"
    if not log.exists() or "SAT" not in log.read_text(errors="replace"):
        ys = (f"read_rtlil {gold_il}; read_rtlil {gate_il}; async2sync; miter -equiv -flatten -ignore_gold_x gold gate miter; "
              f"hierarchy -top miter; flatten; opt_clean; dffunmap; opt_clean; "
              f"sat -verify -seq {n} -set-init-def -set-init-undef -enable_undef -prove trigger 0 -show-ports -timeout 3000 miter")
        eq.run([tool("yosys"), "-p", ys], log)
    t = log.read_text(errors="replace")
    ok = "SAT proof finished - no model found: SUCCESS!" in t or "SUCCESS!" in t
    return {"bmc_cycles": n, "proven": ok and "FAIL" not in t, "log": str(log.relative_to(ROOT))}


def sim(design, gold, gate, out):
    o = out / "sim"
    o.mkdir(parents=True, exist_ok=True)
    src = (ROOT / "flow/qor_area_sim.sh").read_text()
    src = src.replace("if (cyc > 2 && (tx_b", "if (cyc > 0 && (tx_b")
    assert "cyc > 0 &&" in src
    assert 'cd "$(dirname "$0")/.."' in src
    src = src.replace('cd "$(dirname "$0")/.."', f'cd "{ROOT}"')
    script = out / "qor_area_sim_cycle1.sh"
    script.write_text(src)
    log = o / design / "sim.log"
    if not log.exists() or "LOCKSTEP cycles" not in log.read_text(errors="replace"):
        env = {"DRY_RUN": "0", "DESIGNS": design, "OUT": str(o.relative_to(ROOT)), "GOLD_JSON": str(Path(gold).resolve()),
               "GATE_JSON": str(Path(gate).resolve()), "NVEC": "11", "YOSYS": "toolchain/oss-cad-suite/bin/yosys"}
        cmd = " ".join(f"{k}='{v}'" for k, v in env.items()) + f" bash {script}"
        subprocess.run(["bash", "-c", cmd], cwd=ROOT)
    t = log.read_text(errors="replace") if log.exists() else ""
    lock = re.search(r"LOCKSTEP cycles (\d+) mismatches (\d+) tx_edges (\d+)", t)
    done = re.search(r"^DONE .*$", t, re.M)
    if not lock:
        return {"passed": False, "error": "no LOCKSTEP line", "log": str(log)}
    cyc, mism, edges = (int(x) for x in lock.groups())
    return {"passed": mism == 0 and edges > 0 and bool(done) and " fails=0 " in done.group(0), "cycles": cyc,
            "mismatches": mism, "tx_edges": edges, "done": done.group(0) if done else None, "log": str(log.relative_to(ROOT))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gold")
    ap.add_argument("gate")
    ap.add_argument("out")
    ap.add_argument("--seq", action="store_true")
    ap.add_argument("--bmc", type=int, default=0)
    ap.add_argument("--sim")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    eq.CONFIG["dry_run"] = False
    res = {}
    if a.seq or a.bmc:
        gj, hj = out / "gold.cut.json", out / "gate.cut.json"
        res["dsp_cut"] = [cut_cells(a.gold, gj), cut_cells(a.gate, hj)]
        g = eq.prep_side(gj, "gold", out)
        h = eq.prep_side(hj, "gate", out)
        dsp = {k: v for k, v in eq.netlist_facts(a.gold)["cut"].items() if v["type"] == "DSP48E1"}
        dsp_h = {k: v for k, v in eq.netlist_facts(a.gate)["cut"].items() if v["type"] == "DSP48E1"}
        res["dsp_cut_diff"] = eq.compare_cut(dsp, dsp_h)
        if a.seq:
            res["seq"] = check_seq_strict(out, g, h)
            if res["dsp_cut_diff"]:
                res["seq"]["proven"] = False
        if a.bmc:
            res["bmc"] = bmc(out, g, h, a.bmc)
    if a.sim:
        res["sim"] = sim(a.sim, a.gold, a.gate, out)
    print(json.dumps(res))
    (out / "result.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
