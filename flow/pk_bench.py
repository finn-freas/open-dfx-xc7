"""flow/place_bench.py with the packing agent's variants added (binary build/nextpnr-build/pack), so that
place_bench.py itself stays untouched. Same command line as place_bench.py; rv_mul uses the <variant>_dq name.

  pk_bench.py --designs rv_soc --variants pk_noop --seeds 1 --run

A variant is cb_all2 on the pack binary plus extra arguments ("args") and / or extra sa-refine keys ("sa").
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

CONFIG = {
    "binary": "build/nextpnr-build/pack/nextpnr-himbaechel",
    "binary_pinsort": "build/nextpnr-build/pinsort/nextpnr-himbaechel",
    "base": "cb_all2",
    "variants": {
        "pk_noop": {},
        "pk_noop2": {},
        "pkc_noop": {"bin": "pinsort"},
        "pkc_noop2": {"bin": "pinsort"},
        "pkc_ps1m7": {"bin": "pinsort", "args": ["-o", "lut-pin-sort=1,7"]},
        "pkc_noop3": {"bin": "pinsort"},
        "pkc_ps7n": {"bin": "pinsort", "args": ["-o", "lut-pin-sort=1,7"]},
        "pkc_ps1m3": {"bin": "pinsort", "args": ["-o", "lut-pin-sort=1,3"]},
        "pk_gpdump": {"args": ["-o", "gp-dump=gp_dump.txt"]},
        "pk_ps1": {"args": ["-o", "lut-pin-sort=1"]},
        "pk_ps2": {"args": ["-o", "lut-pin-sort=2"]},
        "pk_ps1m3": {"args": ["-o", "lut-pin-sort=1,3"]},
        "pk_ps1m1": {"args": ["-o", "lut-pin-sort=1,1"]},
        "pk_ps1m7": {"args": ["-o", "lut-pin-sort=1,7"]},
        "pk_ps7n": {"args": ["-o", "lut-pin-sort=1,7"]},
        "pk_ps3n": {"args": ["-o", "lut-pin-sort=1,3"]},
        "pk_ps23": {"args": ["-o", "lut-pin-sort=1,23"]},
        "pk_ps39": {"args": ["-o", "lut-pin-sort=1,39"]},
        "pk_ps35": {"args": ["-o", "lut-pin-sort=1,35"]},
        "pk_lc3": {"args": ["-o", "legal-cost=3"]},
        "pk_lc6": {"args": ["-o", "legal-cost=6"]},
        "pk_lc2d": {"args": ["-o", "legal-cost=2,30"]},
        "pk_noop3": {},
        "pk_noop4": {},
        "pk_sl6": {"sa": "pslice=0.6"},
        "pk_sl0": {"sa": "pslice=0"},
        "pk_pin": {"sa": "pincap=40:pinw=0.2"},
        "pk_ws": {"sa": "wlspan=40"},
        "pk_wp": {"sa": "wlpass=2"},
        "pk_psw3": {"args": ["-o", "lut-pin-sort=3,11,150"]},
        "pk_psw10": {"args": ["-o", "lut-pin-sort=3,11,500"]},
        "pk_lcs1": {"args": ["-o", "legal-cost=5,0,1,1"]},
        "pk_lcs01": {"args": ["-o", "legal-cost=5,0,1,0.1"]},
        "pk_lcs10": {"args": ["-o", "legal-cost=5,0,1,10"]},
        "pk_psx3": {"args": ["-o", "lut-pin-sort=3,11,150"]},
        "pk_psx10": {"args": ["-o", "lut-pin-sort=3,11,500"]},
        "pk_psx7": {"args": ["-o", "lut-pin-sort=1,15"]},
        "pk_psx10r2": {"args": ["-o", "lut-pin-sort=2,11,500"]},
        "pk_ps7a": {"args": ["-o", "lut-pin-sort=1,7,500"]},
        "pk_ps7b": {"args": ["-o", "lut-pin-sort=1,7,1000"]},
        "pk_ps7c": {"args": ["-o", "lut-pin-sort=1,7,2000"]},
        "pk_ps3b": {"args": ["-o", "lut-pin-sort=1,3,1000"]},
        "pk_ps15": {"args": ["-o", "lut-pin-sort=1,15"]},
        "pk_ps15b": {"args": ["-o", "lut-pin-sort=1,15,1000"]},
        "pk_ps2m3": {"args": ["-o", "lut-pin-sort=2,3"]},
        "pk_psd": {"args": ["-o", "pin-slack-dump=pin_slack.txt"]},
        "pk_xm150": {"sa": "xmux=150"},
        "pk_xm250": {"sa": "xmux=250"},
        "pk_xm400": {"sa": "xmux=400"},
        "pk_xa1": {"args": ["-o", "xmux-avoid=1"]},
        "pk_xa3": {"args": ["-o", "xmux-avoid=3"]},
        "pk_xa3xm": {"args": ["-o", "xmux-avoid=3"], "sa": "xmux=250"},
        "pk_xa5": {"args": ["-o", "xmux-avoid=5"]},
        "pk_xa7": {"args": ["-o", "xmux-avoid=7"]},
        "pk_xa5xm": {"args": ["-o", "xmux-avoid=5"], "sa": "xmux=250"},
        "pk_pc350": {"args": ["-o", "lut-pin-crit=350"]},
        "pk_pc600": {"args": ["-o", "lut-pin-crit=600"]},
        "pk_pc1000": {"args": ["-o", "lut-pin-crit=1000"]},
        "pk_pc600e4": {"args": ["-o", "lut-pin-crit=600,4"]},
        "pk_pc1000e4": {"args": ["-o", "lut-pin-crit=1000,4"]},
        "pk_pc1000e8": {"args": ["-o", "lut-pin-crit=1000,8"]},
        "pk_rf6": {"sa": "ramflat=6"},
        "pk_rf9": {"sa": "ramflat=9"},
        "pk_xmrf": {"sa": "xmux=250:ramflat=6"},
    },
}


def install():
    pb.CONFIG["binaries"]["pack"] = CONFIG["binary"]
    pb.CONFIG["binaries"]["pinsort"] = CONFIG["binary_pinsort"]
    pb.CONFIG["max_nextpnr"] = 6
    for name, spec in CONFIG["variants"].items():
        for dq in ("", "_dq"):
            b = pb.CONFIG["variants"][CONFIG["base"] + dq]
            args = [a + ":" + spec["sa"] if (a.startswith("sa-refine=") and spec.get("sa")) else a for a in b["args"]]
            pb.CONFIG["variants"][name + dq] = {**b, "bin": spec.get("bin", "pack"), "args": args + list(spec.get("args", []))}


install()

if __name__ == "__main__":
    pb.main()
