"""Exact placement import for Vivado: a nextpnr run of flow/place_bench.py / flow/dpl_bench.py exported with
flow/xroute.py (nextpnr-made cells kept in the netlist, LUTRAM macros placed sub-cell by sub-cell, LUT pin locks),
routes left to Vivado. vivado/build_rte.tcl runs it in its "fixed" mode with an empty routes.txt, so Vivado places
nothing itself except what place_cell refuses (place_log.txt). Compare with the qor_xtime.placement() "placed" mode,
which imposes only cells of the yosys netlist.

  exact_src.py DESIGN VARIANT SEED [--period 5] [--run]   ->  designs/exact/<design>_p<ns>_<variant>_s<seed>_exact
then: RTE_OUT=.../build/exact RTE_ROUTE_DUMP=0 SRC=... flow/rte_dump_vivado.sh --run NAME

Import mode (docs/wip/exact-import-fix.md "xr as the default (2026-11-15)"), written into the source as flags that
vivado/build_rte.tcl reads; --mode, else EXACT_MODE in the environment, else xr:
  xr   (default) xf + the LUT-RAM macros of macros_lr.txt + verify_all.txt (= flow/exact_lr.py): xf.flag, lr.flag
  xf   place-order fix only (= flow/exact_xf.sh): xf.flag
  old  the exact import before 2026-11-11 (no flag); only for re-measuring against old-mode results
A source that exists already is not rewritten; its mode is printed. Never pair results of different modes
(flow/exact_mode.py guards the tables).
  --name NAME   source name instead of the default; --from DIR   the nextpnr run dir (default: the place_bench one)
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb
import qor_bench
import xroute

CONFIG = {
    "win_src": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/designs/exact"),
    "tmp": pb.ROOT / "build" / "exact",
}
MODES = ("xr", "xf", "old")
LR_FILES = ("macros_lr.txt", "io_lr.txt", "pinmap_lr.json", "export_lr.json")


def src_mode(dst):
    if (dst / "lr.flag").exists():
        return "xr" if (dst / "xf.flag").exists() else "lr"
    return "xf" if (dst / "xf.flag").exists() else "old"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("variant")
    ap.add_argument("seed", type=int)
    ap.add_argument("--period", type=float, default=5)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--mode")
    ap.add_argument("--name")
    ap.add_argument("--from", dest="from_run", type=lambda p: Path(p).resolve())
    a = ap.parse_args()
    explicit = bool(a.mode or os.environ.get("EXACT_MODE"))
    a.mode = a.mode or os.environ.get("EXACT_MODE") or "xr"
    if a.mode not in MODES:
        sys.exit(f"exact_src.py: mode {a.mode!r} (--mode / EXACT_MODE), expected one of {MODES}")
    run = a.from_run or pb.run_dir(a.design, a.period, a.variant, a.seed)
    st = json.loads((run / "status.json").read_text())
    top = qor_bench.CONFIG["designs"][a.design]["top"]
    xdc = next(x[4:] for x in st["cmd"] if x.startswith("xdc="))
    name = a.name or f"{a.design}_{qor_bench.ptag(a.period)}_{a.variant}_s{a.seed}_exact"
    dst = CONFIG["win_src"] / name
    if (dst / "netlist.edf").exists():
        have = src_mode(dst)
        print(f"[exists, mode {have}] {dst}")
        if have in ("xr", "lr") and not all((dst / f).exists() for f in LR_FILES):
            sys.exit(f"exact_src.py: {dst} has lr.flag but not {LR_FILES}: an xf import labelled xr; delete the "
                     f"source (and its import) and export again")
        if explicit and have != a.mode:
            sys.exit(f"exact_src.py: mode {a.mode} asked, but {dst} exists in mode {have}; use another --name")
        return
    print(f"[{'run' if a.run else 'dry'}, mode {a.mode}] {run} -> {dst}")
    if not a.run:
        return
    npr = CONFIG["tmp"] / "npr" / name
    npr.mkdir(parents=True, exist_ok=True)
    rj = npr / "routed.json"
    if not rj.exists():
        rj.symlink_to(run / f"{top}_routed.json")
    xroute.CONFIG["out"] = CONFIG["tmp"]
    cache = CONFIG["tmp"] / "src" / name
    if a.mode == "xr" and (cache / "export.json").exists() and not (cache / "export_lr.json").exists():
        xroute.CONFIG["out"] = CONFIG["tmp"] / "xr"
        print(f"[cache {cache} has no LUT-RAM files; exporting into {xroute.CONFIG['out'] / 'src' / name}]")
    xroute.name_of = lambda d, c="cal": name
    xroute.src_run = lambda d: run
    xroute.dinfo = lambda d: {"top": top, "xdc": xdc}
    xroute.CONFIG["lutram_full"] = a.mode == "xr"
    d = xroute.export(a.design, npr, False, "cal")
    if a.mode == "xr" and not all((d / f).exists() for f in LR_FILES):
        sys.exit(f"exact_src.py: export {d} lacks {LR_FILES}; no xr source written")
    part = dst.with_name(name + ".part")
    if part.exists():
        shutil.rmtree(part)
    shutil.copytree(d, part, ignore=None if a.mode == "xr" else shutil.ignore_patterns(*LR_FILES))
    (part / "mode.txt").write_text("fixed\n")
    (part / "routes.txt").write_text("")
    (part / "const_routes.txt").write_text("")
    if a.mode in ("xf", "xr"):
        (part / "xf.flag").write_text(name + "\n")
    if a.mode == "xr":
        (part / "lr.flag").write_text(name + "\n")
    part.rename(dst)
    print(json.loads((d / "export.json").read_text()).get("stats"))


if __name__ == "__main__":
    main()
