"""Bench variants of the carry-macro / high-fanout-driver workstream (docs/wip/carry-macro.md): cb_all2 (= ua_dxy)
on the "cmac" nextpnr build (build/src/nextpnr-cmac) plus opt-in options. flow/place_bench.py stays untouched.

  cmac_bench.py --designs rv_soc bram rv_big --variants cm_hp13 --seeds 1 --run      (place_bench.py arguments)
  cmac_bench.py exact rv_soc cm_hp13 1 --run                                         (exact_src.py arguments)
rv_mul uses the <variant>_dq names, as cb_all2_dq does. Table: python3 flow/pk_cmp.py cm_hp13 ...
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

try:
    import hft_bench
except ImportError:
    pass


def O(*kv):
    return [x for o in kv for x in ("-o", o)]


EXTRA = {
    "cm_noop": [],
    "cm_log": O("hifo-log=hifo_log.txt"),
    "cm_hp13": O("hifo-pull=13,5,0.5,2"),
    "cm_hp13w2": O("hifo-pull=13,2,0.5,2"),
    "cm_hp13w10": O("hifo-pull=13,10,0.5,2"),
    "cm_hp5": O("hifo-pull=5,5,0.5,2"),
    "cm_hp13c0": O("hifo-pull=13,5,0,2"),
    "cm_hp13log": O("hifo-pull=13,5,0.5,2", "hifo-log=hifo_log.txt"),
    "cm_hp13c8": O("hifo-pull=13,5,0.8,2"),
    "cm_hp13c8w2": O("hifo-pull=13,2,0.8,2"),
    "cm_hp13e8": O("hifo-pull=13,5,0.7,8"),
    "cm_hp13c9": O("hifo-pull=13,5,0.9,2"),
    "cm_dcf": ["--placer-static-driver-crit-fanout", "1000"],
}

SA = {
    "cm2_noop": ("", []),
    "cm_crp": ("crp=8", []),
    "cm_crpdbg": ("crp=8:crpdbg=1:dump=sa_ep.txt", []),
    "cm_crpch": ("crp=8:crpchain=1:crpdbg=1", []),
    "cm_crpch4": ("crp=8:crpchain=1:crpr=4:crpwl=60:crpdbg=1", []),
    "cm_crpg2": ("crp=8:crpg=2:crpwin=0.5:crpdbg=1", []),
    "cm_crpg3": ("crp=8:crpg=3:crpwin=0.5:crpdbg=1", []),
    "cm_crpg5": ("crp=8:crpg=5:crpwin=0.5:crpgmax=40:crpdbg=1", []),
    "cm_crph2": ("crp=8:crpg=2:crpwin=0.5:crpdbg=1", []),
    "cm_crph3": ("crp=8:crpg=3:crpwin=0.5:crpdbg=1", []),
    "cm_crph5": ("crp=8:crpg=5:crpwin=0.5:crpgmax=40:crpdbg=1", []),
    "cm_crpi2": ("crp=8:crpg=2:crpwin=0.5:crpdbg=1", []),
    "cm_crpi3": ("crp=8:crpg=3:crpwin=0.5:crpdbg=1", []),
    "cm_crpi5": ("crp=8:crpg=5:crpwin=0.5:crpgmax=40:crpdbg=1", []),
    "cm_crpw5": ("crp=8:crpwin=0.5", []),
    "cm_crpw6": ("crp=8:crpwin=0.6:crpn=400", []),
    "cm_crpr4": ("crp=8:crpr=4", []),
    "cm_hp13crp": ("crp=8", O("hifo-pull=13,5,0.5,2")),
    "cm_hq1": ("", O("hifo-pull=13,5,0.8,2,1,1")),
    "cm_hq2": ("", O("hifo-pull=13,5,0.8,2,2,1")),
    "cm_hq1w2": ("", O("hifo-pull=13,2,0.8,2,1,1")),
    "cm_hq1h": ("", O("hifo-pull=13,5,0.8,2,1,0.5")),
}

pb.CONFIG["binaries"]["cmac"] = "build/nextpnr-build/cmac/nextpnr-himbaechel"
pb.CONFIG["binaries"]["cmac2"] = "build/nextpnr-build/cmac2/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6
for k, extra in EXTRA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "cmac"
        v["args"] = list(v["args"]) + extra
        pb.CONFIG["variants"][k + dq] = v
for k, (sa, extra) in SA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "cmac2"
        v["args"] = [a + ":" + sa if (sa and a.startswith("sa-refine=")) else a for a in v["args"]] + extra
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
