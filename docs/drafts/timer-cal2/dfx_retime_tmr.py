"""Timer agent (scratch): re-time DFX configuration builds of the release stack on their own placement and routing with
the tmr binary and a chosen chipdb, through flow/dfx_retime.py's replay.
usage: dfx_retime_tmr.py OUT CHIPDB.bin BUILD_DIR..."""
import json, sys
from pathlib import Path

ROOT = Path.home() / "open-dfx-xc7"
sys.path.insert(0, str(ROOT / "flow"))
import dfx_retime as dr

out, chipdb = Path(sys.argv[1]), str(Path(sys.argv[2]).resolve())
dr.CONFIG["nextpnr"] = ROOT / "build/nextpnr-build/tmr/nextpnr-himbaechel"
dr.CONFIG["max_nextpnr"] = 6
orig = dr.build_cmd


def build_cmd(d, top):
    val, opts, flags = orig(d, top)
    val["--chipdb"] = chipdb
    return val, opts, flags


dr.build_cmd = build_cmd
out.mkdir(parents=True, exist_ok=True)
for b in sys.argv[3:]:
    d = Path(b).resolve()
    rec = dr.retime(d, out, "rv_soc", 0, False)
    print(d.parent.parent.name, d.name, "orig", rec.get("orig_fmax"), "now", rec.get("hardblock_fmax"),
          "same placement+routing", rec.get("place_route_identical"), rec.get("error", ""), flush=True)
