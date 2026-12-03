"""hft_tick fanout / wide-net work (docs/wip/hft-fanout.md): variants on top of the release default (sk_cr = cal2
chipdb + sa-refine crp=8 + -o crit-bel-repair; flow/stk_bench.py). A thin wrapper so that place_bench.py and
stk_bench.py stay untouched:

  hf_bench.py --designs hft_tick --periods 4 --variants hf_wl --seeds 1 2 3 --run
  hf_bench.py exact hft_tick hf_wl 1 --period 4 --run           (exact_src.py arguments)

Variants (rv_mul: <name>_dq):
  hf_base   release binary copy (build/r46/bin/nextpnr-rel46), sk_cr arguments: FASM must equal sk_cr
  hf_wl     sk_cr with the crp wirelength cap relaxed (crpwl=1000): screen only
  hf_g*     draft binary build/hf/bin/nextpnr-hf (option-gated wide-net gather), see VARIANTS
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stk_bench
import place_bench as pb

CAL2 = stk_bench.CAL2
REP = ["-o", "crit-bel-repair"]
pb.CONFIG["binaries"]["rel46"] = "build/r46/bin/nextpnr-rel46"
pb.CONFIG["binaries"]["hf"] = "build/hf/bin/nextpnr-hf"
pb.CONFIG["binaries"]["hf2"] = "build/hf/bin/nextpnr-hf2"
pb.CONFIG["max_nextpnr"] = 6

VARIANTS = {
    "hf_base": ("rel46", "crp=8", REP),
    "hf_wl": ("rel46", "crp=8:crpwl=1000", REP),
    "hf_noop": ("hf", "crp=8", REP),
    "hf_g32": ("hf", "crp=8:crpgfo=32", REP),
    "hf_noop2": ("hf2", "crp=8", REP),
    "hf_wp": ("hf2", "crp=8", REP + ["-o", "static-wide-pull=32,0.2,0.8"]),
    "hf_wp5": ("hf2", "crp=8", REP + ["-o", "static-wide-pull=32,0.5,0.8"]),
    "hf_g32w": ("hf", "crp=8:crpgfo=32:crpgr=3:crpgwl=1000", REP),
}
for k, (binary, sa, extra) in VARIANTS.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = binary
        v["chipdb"] = CAL2
        v["args"] = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]] + list(extra)
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
