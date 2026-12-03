"""Synthesis-gap bench (docs/wip/synth-gap.md): the cal2 placement stack (cal2_bench.py variant c2_all2 = cb_all2's
arguments on the cal2 binary / chipdb) on a recipe netlist of flow/synth_gap.py / flow/synth_depth.py.

  sg_bench.py --designs rv_soc --variants sg_syn2 sg_sgrtn --seeds 1 2 3 --run      (place_bench.py arguments)
  sg_bench.py exact rv_soc sg_sgrtn 1 --run                                          (exact_src.py arguments)
  sg_bench.py chain DESIGN RECIPE SEED [...]                                         nextpnr + export, prints names

Variant sg_<recipe>: c2_all2 arguments, netlist = synth_depth.netlist(design, recipe) (rv_mul: recipes get the DSP
pipeline automatically, synth_depth.CONFIG["dspq_default"]). Controls: sg_syn2 (what synth_depth = "auto" builds on
block RAM designs; rv_mul / rv_big with dsp_pipeline: dq_syn2), sg_base (the stock mapping: hft_tick, rv_big).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_gap
import cal2_bench
import hft_bench
import place_bench as pb
import sd_bench
import synth_depth as sd

for r in list(sd.RECIPES):
    v = dict(pb.CONFIG["variants"]["c2_all2"])
    v["netlist"] = f"sd_{r}"
    pb.CONFIG["variants"][f"sg_{r}"] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    elif sys.argv[1:2] == ["chain"]:
        import subprocess
        args = sys.argv[2:]
        for i in range(0, len(args), 3):
            d, r, s = args[i], args[i + 1], args[i + 2]
            per = str(sd.CONFIG["designs"][d])
            me = str(Path(__file__).resolve())
            subprocess.run([sys.executable, me, "--designs", d, "--periods", per, "--variants", f"sg_{r}", "--seeds", s, "--run"], check=False)
            subprocess.run([sys.executable, me, "exact", d, f"sg_{r}", s, "--period", per, "--run"], check=False)
            print("NAME " + sd.exact_name(d, f"sg_{r}", int(s)), flush=True)
    else:
        pb.main()
