"""dsp_pipeline as a default (docs/wip/dsp-pipeline-default.md): the product path with the option off vs on.

Netlists from flow/ofx_netlist.py with the [build] options of ofx/defaults.py at REV (a git archive copy in
build/dq/head, so other agents' uncommitted edits of ofx/ do not reach the netlists), synth_depth "auto" decided as
ofx/cli.py does (on rv_mul / rv_big: stock mapping without dsp_pipeline, depth mapping with it). Place and route:
nextpnr's arguments exactly as `ofx build` at REV gives them (nextpnr_args + --placer static + tuning_args) on the
release 0046 binary (copy build/r46/bin/nextpnr-rel46, sha 8871b225) and the installed tuned chipdb.

  dq_bench.py --designs rv_mul rv_big --variants dq_off dq_on dq_offa dq_ona --seeds 1 2 3 --run   (place_bench.py)
  dq_bench.py exact rv_mul dq_on 1 --run                                                           (exact_src.py)

Variants: dq_off / dq_on   naming "rel" (yosys in the source directory, ofx with --rtl-root)
          dq_offa / dq_ona naming "abs" (absolute source paths, ofx of release 0046)
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REV = "ee3c0c2"
HEAD = ROOT / "build" / "dq" / "head"
if not (HEAD / "ofx" / "defaults.py").exists():
    HEAD.mkdir(parents=True, exist_ok=True)
    subprocess.run(f"git -C {ROOT} archive {REV} ofx | tar -x -C {HEAD}", shell=True, check=True)
sys.path.insert(0, str(HEAD))
import ofx
from ofx import defaults

sys.path.insert(1, str(ROOT / "flow"))
import place_bench as pb
import ofx_netlist

assert Path(defaults.__file__).resolve().is_relative_to(HEAD.resolve()), defaults.__file__

try:
    import hft_bench
except ImportError:
    pass

TUNED = Path.home() / "ofx-test" / "prefix" / "share" / "nextpnr" / "himbaechel" / "xilinx" / "tuned" / "chipdb-xc7a50t.bin"
pb.CONFIG["binaries"]["rel46"] = "build/r46/bin/nextpnr-rel46"
pb.CONFIG["max_nextpnr"] = int(__import__("os").environ.get("DQ_MAX_NEXTPNR", 4))

OPTS = dict(defaults.CONFIG["defaults"])
ARGS = defaults.nextpnr_args(OPTS) + ["--placer", "static"] + defaults.tuning_args(OPTS)

for name, dsp, absolute in (("dq_off", False, False), ("dq_on", True, False), ("dq_offa", False, True),
                            ("dq_ona", True, True)):
    pb.CONFIG.setdefault("netlists", {})[name] = ofx_netlist.NetlistSet(
        period={"hft_tick": 4}, default_period=5, overrides={"dsp_pipeline": dsp}, absolute=absolute)
    v = dict(pb.CONFIG["variants"]["cb_all2"])
    v.update({"bin": "rel46", "chipdb": str(TUNED), "args": list(ARGS), "netlist": name})
    pb.CONFIG["variants"][name] = v

def exact(design, vname, seed, period=5.0, run=False):
    """flow/exact_src.py's export under the name dq_<design>_p<ns>_<variant without dq_>_s<seed>_exact (this agent's
    run names start with dq_); then `bash flow/exact_xf.sh --run <name>` -> xf_<name>. The dq_ source itself is an
    old-mode source (no flags, not the xr default of exact_src.py): its plain import is NOT comparable with xf / xr
    numbers (docs/wip/exact-import-fix.md, xr as the default)"""
    import json
    import shutil
    import exact_src
    import qor_bench
    import xroute
    rd = pb.run_dir(design, period, vname, seed)
    st = json.loads((rd / "status.json").read_text())
    top = qor_bench.CONFIG["designs"][design]["top"]
    xdc = next(x[4:] for x in st["cmd"] if x.startswith("xdc="))
    name = f"dq_{design}_{qor_bench.ptag(period)}_{vname[3:]}_s{seed}_exact"
    dst = exact_src.CONFIG["win_src"] / name
    print(f"[{'run' if run else 'dry'}] {rd} -> {dst}")
    if not run or (dst / "netlist.edf").exists():
        return name
    npr = exact_src.CONFIG["tmp"] / "npr" / name
    npr.mkdir(parents=True, exist_ok=True)
    rj = npr / "routed.json"
    if not rj.exists():
        rj.symlink_to(rd / f"{top}_routed.json")
    xroute.CONFIG["out"] = exact_src.CONFIG["tmp"]
    xroute.name_of = lambda d, c="cal": name
    xroute.src_run = lambda d: rd
    xroute.dinfo = lambda d: {"top": top, "xdc": xdc}
    d = xroute.export(design, npr, False, "cal")
    shutil.copytree(d, dst)
    (dst / "mode.txt").write_text("fixed\n")
    (dst / "routes.txt").write_text("")
    (dst / "const_routes.txt").write_text("")
    print(json.loads((d / "export.json").read_text()).get("stats"))
    return name


if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        a = sys.argv[2:]
        exact(a[0], a[1], int(a[2]), run="--run" in a)
    elif sys.argv[1:2] == ["args"]:
        print(" ".join(ARGS))
    else:
        pb.main()
