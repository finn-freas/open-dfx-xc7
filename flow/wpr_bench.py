"""Bench variants of the worst-path replication mode (docs/wip/replication.md, section "worst-path mode"): cb_all2 on
the "wpr" nextpnr build (worktree build/src/nextpnr-wpr = release tree e5304312, patches 0001-0041, + replicate.cc)
plus -o replicate=wpr=1:... A thin wrapper so that flow/place_bench.py stays untouched:

  wpr_bench.py --designs rv_soc bram rv_big --variants cb2_wpr --seeds 1 --run       (place_bench.py arguments)
  wpr_bench.py exact rv_soc cb2_wpr 1 --run                                          (exact_src.py arguments)
rv_mul uses the <variant>_dq names, as cb_all2_dq does. hft_tick (flow/hft_bench.py registers the design) runs at
4 ns:  wpr_bench.py --designs hft_tick --periods 4 --variants cb2_wpr --seeds 1 2 3 --run
       wpr_bench.py exact hft_tick cb2_wpr 1 --period 4 --run

Every variant places and routes on the control's chipdb (build/chipdb-rcal-a6pd, as cb_all2). Only the gate's cell
timing differs: GATE_CAL2 is a frozen copy of the timer-accuracy agent's calibrated chipdb build/tmr/chipdb-cal2
(sha256 59914138...), read by the pass alone (-o replicate=...:gatedb=FILE).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

if "hft_tick" in sys.argv:
    import hft_bench

ROOT = Path(__file__).resolve().parent.parent
GATE_CAL2 = str(ROOT / "build/wpr/chipdb-cal2-59914138.bin")
GATE_BASE = str(ROOT / "build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin")
WP = "wpr=1:verbose=1"
EXTRA = {
    "cb2_wpnoop": None,
    "cb2_wpz": WP + ":wpreps=1000000:gatedb=" + GATE_CAL2,
    "cb2_wpr": WP + ":gatedb=" + GATE_CAL2,
    "cb2_wpb": WP,
    "cb2_wpdbg": "wpr=1:verbose=2:gatedb=" + GATE_CAL2,
}

pb.CONFIG["binaries"]["wpr"] = "build/nextpnr-build/wpr/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6
for k, extra in EXTRA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "wpr"
        v["args"] = list(v["args"]) + (["-o", "replicate=" + extra] if extra else [])
        pb.CONFIG["variants"][k + dq] = v

EXTRA2 = {
    "cb2_wpc": "wpc=1:verbose=1:gatedb=" + GATE_CAL2,
    "cb2_wpcz": "wpc=1:verbose=1:wpreps=1000000:gatedb=" + GATE_CAL2,
}
pb.CONFIG["binaries"]["wpr2"] = "build/nextpnr-build/wpr2/nextpnr-himbaechel"
for k, extra in EXTRA2.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "wpr2"
        v["args"] = list(v["args"]) + ["-o", "replicate=" + extra]
        pb.CONFIG["variants"][k + dq] = v

EXTRA3 = {
    "cb2_wpce": "wpc=1:wpceq=1:verbose=1:gatedb=" + GATE_CAL2,
    "cb2_wpcez": "wpc=1:wpceq=1:verbose=1:wpreps=1000000:gatedb=" + GATE_CAL2,
}
pb.CONFIG["binaries"]["wpr3"] = "build/nextpnr-build/wpr3/nextpnr-himbaechel"
for k, extra in EXTRA3.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "wpr3"
        v["args"] = list(v["args"]) + ["-o", "replicate=" + extra]
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
