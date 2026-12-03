"""Bench variants of the elfPlace-audit workstream (docs/wip/elfplace-audit.md): cb_all2 (= ua_dxy) on the "elf"
nextpnr build (build/src/nextpnr-elf) plus opt-in global-placer options. A thin wrapper so that
flow/place_bench.py stays untouched:

  elf_bench.py --designs rv_soc bram rv_big --variants el_aa --seeds 1 2 3 --run     (place_bench.py arguments)
  elf_bench.py exact rv_soc el_aa 1 --run                                            (exact_src.py arguments)
rv_mul uses the <variant>_dq names, as cb_all2_dq does.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb


def O(*kv):
    return [x for o in kv for x in ("-o", o)]


EXTRA = {
    "el_off": [],
    "el_alm": O("static-alm=2000"),
    "el_alms": O("static-alm=2000,1.02,1.03"),
    "el_almt3": O("static-alm=2000,1.05,1.06,0.3"),
    "el_almst3": O("static-alm=2000,1.02,1.03,0.3"),
    "el_pre": O("static-precond-elf"),
    "el_wl3": O("static-wl-coeff=0.3"),
    "el_wl10": O("static-wl-coeff=1.0"),
    "el_twb": O("static-tw-bounded=2000,0.05,0.8,10"),
    "el_twb5": O("static-tw-bounded=2000,0.25,0.8,10"),
    "el_gu": O("static-group-util=0.75,0.75,0.8,0.8", "static-macro-lut-scale=0.75"),
    "el_aa": O("static-area-adj=0.2"),
    "el_aanr": O("static-area-adj=0.2,3,0"),
    "el_aaf": O("static-area-adj=0.2,3,0.1,1,2"),
    "el_aal": O("static-area-adj=0.2,3,0.1,1,1"),
    "el_aa5": O("static-area-adj=0.5"),
    "el_rst": O("static-area-adj=0.0001"),
    "el_pinw": O("static-pin-w=1,2,2,0"),
    "el_ln40": O("static-long-net=40"),
}
EXTRA["el_gu_twb"] = EXTRA["el_gu"] + EXTRA["el_twb"]
EXTRA["el_set"] = EXTRA["el_gu"] + EXTRA["el_twb"] + EXTRA["el_aa"] + EXTRA["el_pinw"]

pb.CONFIG["binaries"]["elf"] = "build/nextpnr-build/elf/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6
for k, extra in EXTRA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "elf"
        v["args"] = list(v["args"]) + extra
        pb.CONFIG["variants"][k + dq] = v

pb.CONFIG["binaries"]["elf2"] = "build/nextpnr-build/elf2/nextpnr-himbaechel"
for k, extra in {"el2_off": [], "el_ilr": O("static-ilr=10"), "el_kb": O("static-keep-best"),
                 "el_ilrkb": O("static-ilr=10", "static-keep-best")}.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "elf2"
        v["args"] = list(v["args"]) + extra
        pb.CONFIG["variants"][k + dq] = v

pb.CONFIG["binaries"]["elf3"] = "build/nextpnr-build/elf3/nextpnr-himbaechel"
for k, extra in {"el3_off": [], "el_twq005": O("static-tw-quad=2000,0.05,0.8,0.05,10"),
                 "el_twq05": O("static-tw-quad=2000,0.5,0.8,0.05,10"),
                 "el_twq5": O("static-tw-quad=2000,5,0.8,0.05,10")}.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "elf3"
        v["args"] = list(v["args"]) + extra
        pb.CONFIG["variants"][k + dq] = v

for dq in ("", "_dq"):
    v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
    v["bin"] = "elf"
    v["args"] = ["heap" if a == "static" else a for a in v["args"]]
    assert "heap" in v["args"]
    pb.CONFIG["variants"]["el_heap" + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
