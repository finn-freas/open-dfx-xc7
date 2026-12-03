"""What stacks on cal2 (docs/wip/cal2-release.md, task B): cb_all2's arguments on the stk binary
(build/src/nextpnr-stk = patches 0001-0044 + docs/drafts/nextpnr-timer-cal2.patch + nextpnr-lutram-srl-arcs.patch +
nextpnr-lut-pairing.patch; copy build/stk/bin/nextpnr-stk). A thin wrapper so that flow/place_bench.py stays untouched:

  stk_bench.py --designs rv_soc bram rv_big --variants sk_cr --seeds 1 2 3 --run      (place_bench.py arguments)
  stk_bench.py --designs rv_mul --variants sk_cr_dq --seeds 1 2 3 --run
  stk_bench.py --designs hft_tick --periods 4 --variants sk_cr --seeds 1 2 3 --run
  stk_bench.py exact rv_soc sk_cr 1 --run                                            (exact_src.py arguments)

Variants (rv_mul: <name>_dq, as cb_all2_dq):
  sk_noop   stk binary, cb_all2's chipdb (rcal-a6pd), no new option: FASM must equal cr_rel (release 0042 binary)
  sk_noopc  the same + crp=8: FASM must equal cr_r44 (installed 0001-0044 binary with crp=8)
  sk_c2     stk binary, cal2 chipdb (build/tmr/chipdb-cal2), no new option: FASM must equal c2_all2 (tmr binary)
  sk_crp    cal2 + sa-refine crp=8                                       (1)
  sk_rep    cal2 + -o lut-pair-crit=0,39 (post-only 5LUT / x5FF repair)  (2)
  sk_cr     cal2 + crp=8 + lut-pair-crit=0,39 (repair after crp)         (3)
  sk_full   sk_cr on the synth_depth="auto" netlists: syn2 (rv_soc, bram), dsp_pipeline + syn2 (rv_mul, rv_big);
            hft_tick has no block RAM, so "auto" keeps the default netlist = sk_cr      (4)
  sk_lr     stk binary, cal2 + LUT-RAM / SRL arcs chipdb (build/lram/chipdb-cal2-lram), no new option   (5)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

try:
    import hft_bench
except ImportError:
    pass

OLD = "build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin"
CAL2 = "build/tmr/chipdb-cal2/chipdb-xc7a50t.bin"
LRAM = "build/lram/chipdb-cal2-lram/chipdb-xc7a50t.bin"
REP = ["-o", "lut-pair-crit=0,39"]

pb.CONFIG["binaries"]["stk"] = "build/stk/bin/nextpnr-stk"
pb.CONFIG["binaries"]["rel45"] = "build/stk/rel45/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6

VARIANTS = {
    "sk_noop": (OLD, "", []),
    "sk_noopc": (OLD, "crp=8", []),
    "sk_c2": (CAL2, "", []),
    "sk_crp": (CAL2, "crp=8", []),
    "sk_rep": (CAL2, "", REP),
    "sk_cr": (CAL2, "crp=8", REP),
    "sk_full": (CAL2, "crp=8", REP),
    "sk_lr": (LRAM, "", []),
    "sk_r45c": (CAL2, "crp=8", []),
}
FULL_RECIPE = {"rv_soc": "syn2", "bram": "syn2", "rv_mul": "dq_syn2", "rv_big": "dq_syn2"}


class FullNetlists(dict):
    def get(self, design, default=None):
        if design not in self:
            js = None
            if design in FULL_RECIPE:
                import synth_depth as sd
                js = sd.netlist(design, FULL_RECIPE[design])
                if not (js and Path(js).exists()):
                    sys.exit(f"{design}: no {FULL_RECIPE[design]} netlist; refusing to fall back")
            self[design] = str(Path(js).resolve().relative_to(pb.ROOT)) if js else None
        return self[design] or default


pb.CONFIG.setdefault("netlists", {})["sk_full"] = FullNetlists()
for k, (chipdb, sa, extra) in VARIANTS.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "rel45" if k == "sk_r45c" else "stk"
        v["chipdb"] = chipdb
        v["args"] = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]] + list(extra)
        if k == "sk_full":
            v["netlist"] = "sk_full"
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
