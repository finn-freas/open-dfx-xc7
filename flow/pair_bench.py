"""flow/place_bench.py with the LUT-pairing variants added (binary build/nextpnr-build/pair), so that place_bench.py
and pk_bench.py stay untouched. Same command line as place_bench.py; rv_mul uses the <variant>_dq name.

  pair_bench.py --designs rv_soc --variants pr_noop --seeds 1 --run

A variant is cb_all2 on the pair binary plus extra arguments ("args") and / or extra sa-refine keys ("sa").
Notes: docs/wip/lut-pairing.md.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

CONFIG = {
    "binary": "build/nextpnr-build/pair/nextpnr-himbaechel",
    "base": "cb_all2",
    "variants": {
        "pr_noop": {},
        "pr_noop2": {},
        "pr_noop3": {},
        "pr_c0m1": {"args": ["-o", "lut-pair-crit=0,1"]},
        "pr_c0m6": {"args": ["-o", "lut-pair-crit=0,6"]},
        "pr_c0m7": {"args": ["-o", "lut-pair-crit=0,7"]},
        "pr_r5m7": {"args": ["-o", "lut-pair-crit=500,15"]},
        "pr_r10m7": {"args": ["-o", "lut-pair-crit=1000,15"]},
        "pr_r10m1": {"args": ["-o", "lut-pair-crit=1000,9"]},
        "pr_r10m6": {"args": ["-o", "lut-pair-crit=1000,14"]},
        "pr_r20m7": {"args": ["-o", "lut-pair-crit=2000,15"]},
        "pr_r10m7b": {"args": ["-o", "lut-pair-crit=1000,31"]},
        "pr_c0p7": {"args": ["-o", "lut-pair-crit=0,39"]},
        "pr_c0p1": {"args": ["-o", "lut-pair-crit=0,33"]},
        "pr_c0p6": {"args": ["-o", "lut-pair-crit=0,38"]},
        "pr_c0b7": {"args": ["-o", "lut-pair-crit=0,23"]},
        "pr_f6": {"args": ["-o", "slice-fill=6,6"]},
        "pr_f7": {"args": ["-o", "slice-fill=7,7"]},
        "pr_f6l": {"args": ["-o", "slice-fill=6,8"]},
        "pr_xm250": {"sa": "xmux=250"},
        "pr_xc0m1": {"sa": "xmux=250", "args": ["-o", "lut-pair-crit=0,1"]},
        "pr_xr10m1": {"sa": "xmux=250", "args": ["-o", "lut-pair-crit=1000,9"]},
        "pr_xp7": {"sa": "xmux=250", "args": ["-o", "lut-pair-crit=0,39"]},
        "pr_xp6": {"sa": "xmux=250", "args": ["-o", "lut-pair-crit=0,38"]},
        "pr_xf6": {"sa": "xmux=250", "args": ["-o", "slice-fill=6,6"]},
    },
}


def install():
    pb.CONFIG["binaries"]["pair"] = CONFIG["binary"]
    pb.CONFIG["max_nextpnr"] = 6
    for name, spec in CONFIG["variants"].items():
        for dq in ("", "_dq"):
            b = pb.CONFIG["variants"][CONFIG["base"] + dq]
            args = [a + ":" + spec["sa"] if (a.startswith("sa-refine=") and spec.get("sa")) else a for a in b["args"]]
            pb.CONFIG["variants"][name + dq] = {**b, "bin": "pair", "args": args + list(spec.get("args", []))}


install()

if __name__ == "__main__":
    pb.main()
