"""cal2 timing data in the BUILD (docs/wip/cal2-qor.md): cb_all2's arguments on the timer agent's patched binary
(build/nextpnr-build/tmr = release tree e5304312 + docs/drafts/nextpnr-timer-cal2.patch) with its chipdb
build/tmr/chipdb-cal2 (sha256 59914138...). A thin wrapper so that flow/place_bench.py stays untouched:

  cal2_bench.py --designs rv_soc bram rv_big --variants c2_all2 --seeds 1 2 3 --run      (place_bench.py arguments)
  cal2_bench.py --designs rv_mul --variants c2_all2_dq --seeds 1 2 3 --run
  cal2_bench.py --designs hft_tick --periods 4 --variants c2_all2 --seeds 1 2 3 --run
  cal2_bench.py exact rv_soc c2_all2 1 --run                                            (exact_src.py arguments)
  cal2_bench.py exact hft_tick c2_all2 1 --period 4 --run

Variants (rv_mul: <name>_dq, as cb_all2_dq):
  c2nz_all2   tmr binary, cb_all2's own chipdb (build/chipdb-rcal-a6pd), system jitter 0: must be the cb_all2 FASM
  c2rz_all2   tmr binary, release-timing chipdb (build/chipdb-rcal-a6pd-cdi), jitter 0: must be the cb2_cdi FASM
  c2_all2     tmr binary, cal2 chipdb, the binary's default system jitter (0.050 ns = 35 ps uncertainty)
  c2j0_all2   the same with -o system-jitter=0 (the data alone)
  c2r_all2    c2_all2 with the placer's pre-route delay constants re-fitted on cal2 routed delays (RETUNE below)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

if "hft_tick" in sys.argv:
    import hft_bench

CAL2 = "build/tmr/chipdb-cal2/chipdb-xc7a50t.bin"
J0 = ["-o", "system-jitter=0"]
RETUNE = {
    "static-delay=": "static-delay=735,62,36,35,8",
    "sa-refine=": "sa-refine=t0=0.01:quant=0.002:exp=8:rmin=3:pcent=0.6:site=758:siteother=812:tile=863:alpha=170:beta=1.35",
}

EXTRA = {
    "c2nz_all2": ("build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin", J0),
    "c2rz_all2": ("build/chipdb-rcal-a6pd-cdi/chipdb-xc7a50t.bin", J0),
    "c2_all2": (CAL2, []),
    "c2j0_all2": (CAL2, J0),
}

pb.CONFIG["binaries"]["tmr"] = "build/nextpnr-build/tmr/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6


def _retuned(args):
    out = list(args)
    for i, a in enumerate(out):
        for prefix, new in RETUNE.items():
            if a.startswith(prefix):
                out[i] = new
    return out


for k, (chipdb, extra) in EXTRA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "tmr"
        v["chipdb"] = chipdb
        v["args"] = list(v["args"]) + list(extra)
        pb.CONFIG["variants"][k + dq] = v
if RETUNE:
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["c2_all2" + dq])
        v["args"] = _retuned(v["args"])
        pb.CONFIG["variants"]["c2r_all2" + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
