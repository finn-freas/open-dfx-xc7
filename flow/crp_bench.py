"""Bench variants for adopting the critical-cell re-placement pass (docs/wip/crp-adopt.md): cb_all2 (= the release
placer stack, placer_tuning_args) on the clean crp build (build/src/nextpnr-crp) and on the 0042 release binary.

  crp_bench.py --designs rv_soc bram rv_big --variants cr_noop cr_crp --seeds 1 --run   (place_bench.py arguments)
  crp_bench.py exact rv_soc cr_crp 1 --run                                            (exact_src.py arguments)
rv_mul uses the <variant>_dq names, as cb_all2_dq does; hft_tick needs --periods 4 (exact: --period 4).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

try:
    import hft_bench
except ImportError:
    pass

pb.CONFIG["binaries"]["rel42"] = "build/crp/bin/nextpnr-rel42"
pb.CONFIG["binaries"]["crp"] = "build/crp/bin/nextpnr-crp"
pb.CONFIG["binaries"]["rel44"] = "build/crp/bin/nextpnr-rel44"
pb.CONFIG["max_nextpnr"] = 4

VARIANTS = {
    "cr_rel": ("rel42", ""),
    "cr_noop": ("crp", ""),
    "cr_crp": ("crp", "crp=8"),
    "cr_crpb": ("crp", "crp=8"),
    "cr_r44": ("rel44", "crp=8"),
}
for k, (binary, sa) in VARIANTS.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = binary
        v["args"] = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]]
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
