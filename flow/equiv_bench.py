"""Run `ofx check equiv` on a set of ofx projects and tabulate the result of every design and mode (docs/equiv.md).

usage: equiv_bench.py [--projects DIR ...] [--from synth|bits|all] [--negctl] [--timeout S] [--run]
Each project must be built (`ofx build --run`).  Writes build/equiv/bench/results.json and results.md.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CONFIG = {
    "dry_run": True,
    "projects": ["examples/blinky100", "examples/vhdl_blinky", "examples/vhdl_mixed", "examples/hls_isqrt",
                 "examples/axi_xbar", "build/equiv/proj/blinky", "build/equiv/proj/bram", "build/equiv/proj/rv_soc",
                 "build/equiv/proj/fir", "build/equiv/proj/rv_mul"],
    "out": ROOT / "build" / "equiv" / "bench",
    "timeout_s": 1800,
    "negctl_text": {True: "detected", False: "NOT DETECTED", None: "no result", "n/a": "n/a", "-": "-"},
}


def row(proj, mode, rec, secs, rc):
    r = {"project": proj, "mode": mode, "seconds": secs}
    if rec is None:
        return dict(r, status="NO RESULT", detail=f"ofx exit {rc}, see the log")
    if "eqy" not in rec:
        return dict(r, status=rec.get("status", "NOT RUN"), detail=rec.get("error", "?"))
    e, h, n = rec["eqy"], rec["hard"], rec["names"]
    c = rec.get("negctl")
    return dict(r, status=rec["status"], gold=rec.get("gold_level", "netlist"), partitions=e["partitions"],
                proved=e["proved"], cex=len(e["counterexample"]), registers=n["matched"], const=n["const"],
                sim=n["sim_proposals"], free=n["free_gold"] + n["free_gate"],
                unmatched=n["unmatched_gold"]["n"] + n["unmatched_gate"]["n"], weak=n["unmatched_gold"]["no_init"],
                blackboxed=h["cells"], hard_ok=h["ok"], pins_const=n["n_pins_const_unconnected"],
                pins_open=n["n_pins_gold_open"], widths=h.get("width_unused", 0),
                pins_mismatch=n["n_pins_mismatch"], init_bits=n["init"]["compared_bits"],
                init_bad=n["init"]["n_mismatches"], trusted=bool(rec.get("trusted")),
                negctl="-" if c is None else c["detected"] if c.get("possible", True) else "n/a")


def markdown(rows):
    out = ["| design | mode | result | time s | partitions proven | register bits cut | blackboxed (cut) | "
           "not compared / weaker | negative control |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if "partitions" not in r:
            out.append(f"| {Path(r['project']).name} | {r['mode']} | {r['status']} | {r['seconds']} | - | - | - | "
                       f"{r.get('detail', '')} | - |")
            continue
        weak = []
        if r["trusted"]:
            weak.append("gold = RTL after synth_xilinx begin:fine (coarse passes trusted)")
        if r["pins_const"]:
            weak.append(f"{r['pins_const']} hard-cell pins constant on one side, open on the other")
        if r["pins_open"]:
            weak.append(f"{r['pins_open']} hard-cell pins open on gold, driven on gate")
        if r["widths"]:
            weak.append(f"{r['widths']} BRAM widths of unused ports")
        if r["unmatched"]:
            weak.append(f"{r['unmatched']} register bits unmatched (induction"
                        + (f", {r['weak']} WEAK" if r["weak"] else "") + ")")
        if r["pins_mismatch"] or not r["hard_ok"] or r["init_bad"]:
            weak.append(f"MISMATCH: pins {r['pins_mismatch']}, hard cells {'ok' if r['hard_ok'] else 'differ'}, "
                        f"init {r['init_bad']}")
        reg = f"{r['registers']}" + (f" (+{r['const']} const, {r['free']} free, {r['sim']} by sim)"
                                     if r["const"] or r["free"] or r["sim"] else "")
        bb = ", ".join(f"{v} {k}" for k, v in sorted(r["blackboxed"].items())) or "none"
        out.append(f"| {Path(r['project']).name} | {r['mode']} | {r['status']} | {r['seconds']} | "
                   f"{r['proved']}/{r['partitions']}" + (f", {r['cex']} cex" if r["cex"] else "")
                   + f" | {reg} | {bb} | {'; '.join(weak) or 'none'} | {CONFIG['negctl_text'][r['negctl']]} |")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--projects", nargs="+", default=CONFIG["projects"])
    ap.add_argument("--from", dest="from_", choices=["synth", "bits", "all"], default="all")
    ap.add_argument("--negctl", action="store_true")
    ap.add_argument("--timeout", type=int, default=CONFIG["timeout_s"], help="EQY time limit per check, seconds")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    modes = ["synth", "bits"] if a.from_ == "all" else [a.from_]
    res = CONFIG["out"] / "results.json"
    rows = json.loads(res.read_text()) if res.exists() and a.run else []
    for p in a.projects:
        for m in modes:
            cmd = [sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(ROOT / p), "check", "equiv", "--from", m] \
                + (["--negctl"] if a.negctl else []) + (["--run"] if a.run else [])
            if CONFIG["dry_run"] and not a.run:
                print("[dry]", " ".join(cmd))
                continue
            t0 = time.time()
            CONFIG["out"].mkdir(parents=True, exist_ok=True)
            log = CONFIG["out"] / f"{Path(p).name}.{m}.log"
            with open(log, "w") as f:
                rc = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, OFX_EQUIV_TIMEOUT=str(a.timeout))).returncode
            out = ROOT / p / "build" / "equiv" / m / "equiv.json"
            rec = json.loads(out.read_text()) if out.exists() and out.stat().st_mtime >= t0 else None
            r = row(p, m, rec, round(time.time() - t0, 1), rc)
            rows = [x for x in rows if (x["project"], x["mode"]) != (p, m)] + [r]
            res.write_text(json.dumps(rows, indent=1) + "\n")
            (CONFIG["out"] / "results.md").write_text(markdown(rows))
            print(f"{Path(p).name} {m}: {r['status']} ({r['seconds']} s)", flush=True)
    if rows:
        print(markdown(rows))


if __name__ == "__main__":
    main()
