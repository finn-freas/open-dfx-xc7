"""flow/place_bench.py with the router re-route variants added (binary build/nextpnr-build/rrt), so that place_bench.py
and pk_bench.py stay untouched. Same command line as place_bench.py; rv_mul uses the <variant>_dq name.

  rrt_bench.py --designs rv_soc --variants rrt_noop --seeds 1 --run

A variant is cb_all2 on the rrt binary plus router2 settings ("r2": {KEY: VALUE} -> --router2-opt KEY=VALUE).
docs/wip/router-reroute.md has the results.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

CONFIG = {
    "binary": "build/nextpnr-build/rrt-run/nextpnr-himbaechel",
    "binary2": "build/nextpnr-build/rrt-run2/nextpnr-himbaechel",
    "binary3": "build/nextpnr-build/rrt-run3/nextpnr-himbaechel",
    "base": "cb_all2",
    "variants": {
        "rrt_noop": {},
        "rrt_c3": {"r2": {"critReroute": 3}},
        "rrt_c3d": {"r2": {"critReroute": 3, "critRerouteDump": "crit_reroute.txt", "critRerouteVictims": 0}},
        "rrt_c3w": {"r2": {"critReroute": 3, "critRerouteFrac": 0.2, "critRerouteMax": 2000}},
        "rrt_c3m2": {"r2": {"critReroute": 3, "critRerouteMargin": 2}},
        "rrt_c3m3": {"r2": {"critReroute": 3, "critRerouteMargin": 3}},
        "rrt_c3v8m3": {"r2": {"critReroute": 3, "critRerouteVictims": 8, "critRerouteMargin": 3}},
        "rrt2_noop": {"bin": "rrt2"},
        "rrt2_c3": {"bin": "rrt2", "r2": {"critReroute": 3}},
        "rrt2_c3o": {"bin": "rrt2", "r2": {"critReroute": 3, "critRerouteDump": "crit_reroute_o.txt"}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrt2_c3ov8": {"bin": "rrt2", "r2": {"critReroute": 3, "critRerouteVictims": 8}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrt_c3t": {"r2": {"critReroute": 3, "critRerouteThru": 1}},
        "rrt_c3v8": {"r2": {"critReroute": 3, "critRerouteVictims": 8}},
        "rrt_c3v8w": {"r2": {"critReroute": 3, "critRerouteVictims": 8, "critRerouteFrac": 0.2, "critRerouteMax": 2000}},
        "rrt_c6v16w": {"r2": {"critReroute": 6, "critRerouteVictims": 16, "critRerouteFrac": 0.2, "critRerouteMax": 2000}},
    },
}


CDI = {
    "base": "cb2_cdi",
    "variants": {
        "rrtc_noop": {"bin": "rrt2"},
        "rrtc_gnoop": {"bin": "rrt3"},
        "rrtc_g3": {"bin": "rrt3", "r2": {"critReroute": 3}},
        "rrtc_g3o": {"bin": "rrt3", "r2": {"critReroute": 3, "critRerouteDump": "crit_reroute_g.txt"}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrtc_g3ov8": {"bin": "rrt3", "r2": {"critReroute": 3, "critRerouteVictims": 8}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrtc_c3": {"bin": "rrt2", "r2": {"critReroute": 3, "critRerouteDump": "crit_reroute_c.txt"}},
        "rrtc_c3o": {"bin": "rrt2", "r2": {"critReroute": 3, "critRerouteDump": "crit_reroute_co.txt"}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrtc_c3ov8": {"bin": "rrt2", "r2": {"critReroute": 3, "critRerouteVictims": 8}, "args": ["-o", "reroute-outmux-delay=285"]},
        "rrtc_g3o24": {"bin": "rrt3", "r2": {"critReroute": 3}, "args": ["-o", "reroute-outmux-delay=240"]},
    },
}


def install():
    pb.CONFIG["binaries"]["rrt"] = CONFIG["binary"]
    pb.CONFIG["binaries"]["rrt2"] = CONFIG["binary2"]
    pb.CONFIG["binaries"]["rrt3"] = CONFIG["binary3"]
    pb.CONFIG["max_nextpnr"] = 6
    groups = [(n, sp, CONFIG["base"]) for n, sp in CONFIG["variants"].items()]
    groups += [(n, sp, CDI["base"]) for n, sp in CDI["variants"].items()]
    for name, spec, base in groups:
        extra = list(spec.get("args", []))
        for k, v in spec.get("r2", {}).items():
            extra += ["--router2-opt", f"{k}={v}"]
        for dq in ("", "_dq"):
            b = pb.CONFIG["variants"][base + dq]
            pb.CONFIG["variants"][name + dq] = {**b, "bin": spec.get("bin", "rrt"), "args": list(b["args"]) + extra}


install()

if __name__ == "__main__":
    pb.main()
