"""Placement-shape work (docs/wip/placement-shape.md): variants of the global placer on top of the release default
(sk_cr = cal2 chipdb + sa-refine crp=8 + -o crit-bel-repair; flow/stk_bench.py, flow/hf_bench.py). A thin wrapper so
that place_bench.py and stk_bench.py stay untouched:

  ps_bench.py --designs hft_tick --periods 4 --variants ps_fa1 --seeds 1 2 3 --run
  ps_bench.py exact hft_tick ps_fa1 1 --period 4 --run           (exact_src.py arguments)

Variants (rv_mul: <name>_dq). Every variant except ps_noop also writes the stage positions of the static placer
(-o static-shape-dump=<run dir>/shape, added after the cache key: it only writes files).
  ps_noop   draft binary build/ps/bin/nextpnr-ps, release arguments: FASM must equal sk_cr
  ps_base   the same + stage dumps
  ps_fa*    -o static-field-aspect=R (density field in the placer grid metric)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stk_bench
import place_bench as pb
import qor_bench

CAL2 = stk_bench.CAL2
REP = ["-o", "crit-bel-repair"]
pb.CONFIG["binaries"]["ps"] = "build/ps/bin/nextpnr-ps2"
pb.CONFIG["max_nextpnr"] = 6

VARIANTS = {
    "ps_noop": ("ps", "crp=8", REP),
    "ps_base": ("ps", "crp=8", REP),
    "ps_fa1": ("ps", "crp=8", REP + ["-o", "static-field-aspect=1"]),
    "ps_fa12": ("ps", "crp=8", REP + ["-o", "static-field-aspect=1.2"]),
    "ps_fa03": ("ps", "crp=8", REP + ["-o", "static-field-aspect=0.3"]),
    "ps_fa2": ("ps", "crp=8", REP + ["-o", "static-field-aspect=2"]),
    "ps_anc0": ("ps", "crp=8", REP),
}
NODUMP = {"ps_noop"}
for k, (binary, sa, extra) in VARIANTS.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = binary
        v["chipdb"] = CAL2
        args = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]] + list(extra)
        if k == "ps_anc0":
            i = args.index("--placer-static-anchor-init")
            args = args[:i] + args[i + 2:]
        v["args"] = args
        pb.CONFIG["variants"][k + dq] = v

_run = qor_bench.run_logged


def run_dump(cmd, log, cwd):
    cmd = list(cmd)
    if "--write" in cmd:
        out = Path(cmd[cmd.index("--write") + 1]).parent
        if out.parent.parent.name.startswith("ps_") and out.parent.parent.name.replace("_dq", "") not in NODUMP:
            cmd += ["-o", f"static-shape-dump={out}/shape"]
    return _run(cmd, log, cwd)


qor_bench.run_logged = run_dump

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
