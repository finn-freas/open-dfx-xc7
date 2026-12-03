"""Bench variants for adopting the post-route critical re-route (docs/wip/router-reroute-adopt.md): cb_all2 arguments
(the release placer stack) + sa-refine crp=8 on the rrb build (build/src/nextpnr-rra, branch rra = release 0001-0045,
TREE fc8d270e, + the re-route commit), cal2 tuned chipdb (build/tmr/chipdb-cal2, the chipdb of the sk_crp control).

  rrb_bench.py --designs rv_soc bram --variants rrb_x40 --seeds 1 2 3 --run   (place_bench.py arguments)
  rrb_bench.py exact rv_soc rrb_x40 1 --run                                   (exact_src.py arguments)
rv_mul uses the <variant>_dq names; hft_tick needs --periods 4 (exact: --period 4).
Controls: sk_crp (flow/stk_bench.py) is the paired base, rrb_noopc must give its FASM; rrb_noop must give pcr_rel45 s
(installed 0001-0045 binary, no crp).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

try:
    import hft_bench
except ImportError:
    pass

CAL2 = "build/tmr/chipdb-cal2/chipdb-xc7a50t.bin"
TUNED45 = "build/stk/rel45/tuned-xc7a50t.bin"
pb.CONFIG["max_nextpnr"] = 6
for b in range(1, 10):
    pb.CONFIG["binaries"][f"rrb{b}"] = f"build/rrb/bin/nextpnr-rrb{b}"


def rr(*kv):
    out = []
    for x in kv:
        if x.startswith("-o:"):
            out += ["-o", x[3:]]
        else:
            out += ["--router2-opt", x]
    return out


VARIANTS = {
    "rrb_noop": ("rrb3", "", []),
    "rrb_noopc": ("rrb3", "crp=8", []),
    "rrb_noopt": ("rrb3", "crp=8", [], TUNED45),
    "rrb_x0": ("rrb3", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=0")),
    "rrb_x40": ("rrb3", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=40")),
    "rrb_x120": ("rrb3", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=120")),
    "rrb_x240": ("rrb3", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=240")),
    "rrb_def": ("rrb3", "crp=8", rr("critReroute=3")),
    "rrb_defb": ("rrb3", "crp=8", rr("critReroute=3")),
    "rrb_d0": ("rrb3", "crp=8", rr("critReroute=3", "critRerouteMargin=6", "critRerouteBack=0", "critRerouteBudget=-1",
                                   "critRerouteRetry=1", "-o:reroute-outmux-delay=40")),
    "rrb_m6": ("rrb3", "crp=8", rr("critReroute=3", "critRerouteMargin=6", "-o:reroute-outmux-delay=40")),
    "rrb_m3": ("rrb3", "crp=8", rr("critReroute=3", "critRerouteMargin=3", "-o:reroute-outmux-delay=40")),
    "rrb_b05": ("rrb3", "crp=8", rr("critReroute=3", "critRerouteBudget=500000", "-o:reroute-outmux-delay=40")),
    "rrb_b02": ("rrb3", "crp=8", rr("critReroute=3", "critRerouteBudget=200000", "-o:reroute-outmux-delay=40")),
    "rrb4_x40": ("rrb4", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=40")),
    "rrb_ns": ("rrb4", "crp=8", rr("critReroute=3", "critRerouteNoSplit=1", "-o:reroute-outmux-delay=40")),
    "rrb_mo": ("rrb4", "crp=8", rr("outmuxMain=1", "-o:reroute-outmux-delay=40")),
    "rrb_mx": ("rrb4", "crp=8", rr("outmuxMain=1", "critReroute=3", "-o:reroute-outmux-delay=40")),
    "rrb_br2": ("rrb5", "crp=8", rr("critReroute=3", "critRerouteNoSplit=1", "critRerouteBoxRoute=1",
                                    "-o:reroute-outmux-delay=40")),
    "rrb_br3": ("rrb5", "crp=8", rr("critReroute=3", "critRerouteNoSplit=1", "critRerouteBoxRoute=1",
                                    "critRerouteMargin=3", "-o:reroute-outmux-delay=40")),
    "rrb_n4": ("rrb5", "crp=8", rr("critReroute=3", "critRerouteNoSplit=1", "critRerouteMargin=4",
                                   "-o:reroute-outmux-delay=40")),
    "rrb_n6": ("rrb5", "crp=8", rr("critReroute=3", "critRerouteNoSplit=1", "critRerouteMargin=6",
                                   "-o:reroute-outmux-delay=40")),
    "rrb_fin": ("rrb6", "crp=8", rr("critReroute=3")),
    "rrb_finb": ("rrb6", "crp=8", rr("critReroute=3")),
    "rrb_fnoop": ("rrb6", "", []),
    "rrb_fnoopc": ("rrb6", "crp=8", []),
    "rrb46_fin": ("rrb8", "crp=8", rr("critReroute=3")),
    "rrb46_noop": ("rrb8", "", []),
    "rrb_k0": ("rrb2", "crp=8", rr("critReroute=3", "-o:reroute-outmux-delay=40")),
    "rrb_k64": ("rrb2", "crp=8", rr("critReroute=3", "critRerouteBack=64", "-o:reroute-outmux-delay=40")),
    "rrb_k256": ("rrb2", "crp=8", rr("critReroute=3", "critRerouteBack=256", "-o:reroute-outmux-delay=40")),
    "rrb_k1k": ("rrb2", "crp=8", rr("critReroute=3", "critRerouteBack=1024", "-o:reroute-outmux-delay=40")),
    "rrb_k4k": ("rrb2", "crp=8", rr("critReroute=3", "critRerouteBack=4096", "-o:reroute-outmux-delay=40")),
}


def register():
    for k, (binary, sa, extra, *chipdb) in VARIANTS.items():
        for dq in ("", "_dq"):
            v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
            v["bin"] = binary
            v["chipdb"] = chipdb[0] if chipdb else CAL2
            v["args"] = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]] + list(extra)
            pb.CONFIG["variants"][k + dq] = v


register()

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
