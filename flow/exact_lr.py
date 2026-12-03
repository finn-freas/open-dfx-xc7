"""Complete exact import (docs/wip/exact-import-fix.md "LUT-RAM complete"): the xf import plus the placement of the
LUT-RAM macros that flow/xroute.py leaves to Vivado by default (RAM64M, RAM64X1S, RAM256X1S), and a check of EVERY
leaf cell of the design against nextpnr's site and bel (verify_all.txt).

  exact_lr.py [--run] NAME...      NAME = an existing exact export (designs/exact/NAME, flow/exact_src.py)
      re-exports NAME with xroute.CONFIG["lutram_full"] into build/xr/lr/src/NAME, requires every file of that
      re-export that the import reads to be byte-identical to designs/exact/NAME (else the name is skipped), then
      writes designs/exact/xr_NAME = NAME's files byte for byte + macros_lr.txt, io_lr.txt, pinmap_lr.json,
      export_lr.json, xf.flag, lr.flag. --run imports it (vivado/build_rte.tcl, xf + lr mode) into build/exact/xr_NAME.
  exact_lr.py --base DESIGN VARIANT SEED [--period P]   a breadth design (place_bench socs: ddr, eth) or any
      place_bench run without an exact export: exports it in the default mode as xrb_<design>_<ptag>_<variant>_s<seed>_exact
      first, then as above (xr_xrb_...).
  --xf-only: also xrf_NAME, the old xf import of the same export (exact_xf.sh's mode under this script's prefix).
  --from DIR: the nextpnr run of a single NAME whose routed.json was pruned (a rerun; the cmp above checks it).
"""
import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb
import qor_bench
import xroute

ROOT = pb.ROOT
CONFIG = {
    "win": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado"),
    "tmp": ROOT / "build" / "xr" / "lr",
    "npr": ROOT / "build" / "exact" / "npr",
    "prefix": "xr_",
    "xf_prefix": "xrf_",
    "base_prefix": "xrb_",
    "same": ["netlist.edf", "top.txt", "constraints.xdc", "place.txt", "lockpins.txt", "macros.txt", "pinmap.json",
             "names.json"],
    "copy": ["constraints.xdc", "top.txt", "mode.txt", "place.txt", "lockpins.txt", "macros.txt", "routes.txt",
             "const_routes.txt", "loc.txt", "dump.flag", "netlist.edf", "pinmap.json", "names.json"],
    "new": ["macros_lr.txt", "io_lr.txt", "pinmap_lr.json", "export_lr.json"],
}


def export_to(name, run, top, xdc, out, full, npr_root=None):
    npr = (npr_root or CONFIG["npr"]) / name
    npr.mkdir(parents=True, exist_ok=True)
    rj = npr / "routed.json"
    if not rj.exists():
        rj.symlink_to(run / f"{top}_routed.json")
    xroute.CONFIG["out"] = out
    xroute.CONFIG["lutram_full"] = full
    xroute.name_of = lambda d, c="cal": name
    xroute.src_run = lambda d: run
    xroute.dinfo = lambda d: {"top": top, "xdc": xdc}
    return xroute.export(name, npr, False, "cal")


def run_of(name):
    rj = CONFIG["npr"] / name / "routed.json"
    if not rj.exists():
        return None
    return Path(os.path.realpath(rj)).parent


def make_xf(name):
    src = CONFIG["win"] / "designs" / "exact" / name
    dst = CONFIG["win"] / "designs" / "exact" / (CONFIG["xf_prefix"] + name)
    if not (dst / "netlist.edf").exists():
        dst.mkdir(parents=True, exist_ok=True)
        for f in CONFIG["copy"]:
            if (src / f).exists():
                shutil.copyfile(src / f, dst / f)
        (dst / "xf.flag").write_text(name + "\n")
    return dst.name


def make_lr(name, run=None):
    src = CONFIG["win"] / "designs" / "exact" / name
    dst = CONFIG["win"] / "designs" / "exact" / (CONFIG["prefix"] + name)
    if (dst / "netlist.edf").exists():
        return dst.name
    npr_root = CONFIG["tmp"] / "npr" if run else None
    run = run or run_of(name)
    if run is None or not (run / "status.json").exists() or not (src / "netlist.edf").exists():
        print(f"{name}: no export / nextpnr run")
        return None
    st = json.loads((run / "status.json").read_text())
    xdc = next(x[4:] for x in st["cmd"] if x.startswith("xdc="))
    top = (src / "top.txt").read_text().strip()
    tmp = CONFIG["tmp"]
    d = tmp / "src" / name
    if d.exists():
        shutil.rmtree(d)
    d = export_to(name, run, top, xdc, tmp, True, npr_root)
    diff = [f for f in CONFIG["same"] if not filecmp.cmp(d / f, src / f, shallow=False)]
    if diff:
        print(f"{name}: re-export differs from the export in {diff}; skipped")
        return None
    dst.mkdir(parents=True, exist_ok=True)
    for f in CONFIG["copy"]:
        if (src / f).exists():
            shutil.copyfile(src / f, dst / f)
    for f in CONFIG["new"]:
        shutil.copyfile(d / f, dst / f)
    (dst / "xf.flag").write_text(name + "\n")
    (dst / "lr.flag").write_text(name + "\n")
    for f in d.glob("*"):
        if f.name not in CONFIG["new"] + ["export.json"]:
            f.unlink()
    print(f"{dst.name}: {json.loads((d / 'export_lr.json').read_text())}")
    return dst.name


def make_base(design, variant, seed, period):
    soc = pb.CONFIG["socs"].get(design)
    run = pb.run_dir(design, period, variant, seed)
    top = next(run.glob("*_routed.json")).name[:-len("_routed.json")]
    tag = f"{design}_p10" if soc else f"{design}_{qor_bench.ptag(period)}"
    name = f"{CONFIG['base_prefix']}{tag}_{variant}_s{seed}_exact"
    dst = CONFIG["win"] / "designs" / "exact" / name
    if (dst / "netlist.edf").exists():
        return name
    st = json.loads((run / "status.json").read_text())
    xdc = next(x[4:] for x in st["cmd"] if x.startswith("xdc="))
    d = export_to(name, run, top, xdc, ROOT / "build" / "exact", False)
    shutil.copytree(d, dst)
    (dst / "mode.txt").write_text("fixed\n")
    (dst / "routes.txt").write_text("")
    (dst / "const_routes.txt").write_text("")
    return name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*")
    ap.add_argument("--base", nargs=3, action="append", metavar=("DESIGN", "VARIANT", "SEED"), default=[])
    ap.add_argument("--period", type=float, default=5)
    ap.add_argument("--from", dest="from_run", type=lambda p: Path(p).resolve(), help="nextpnr run dir of NAME (one name) when the export's "
                    "routed.json is gone (a rerun with the same FASM)")
    ap.add_argument("--xf-only", action="store_true", help="also the old xf import of the same export as "
                    "xrf_NAME (no LUT-RAM placement, no full check), the pair partner of xr_NAME")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    names = [n[len(CONFIG["prefix"]):] if n.startswith(CONFIG["prefix"]) else n for n in a.names]
    for design, variant, seed in a.base:
        names.append(make_base(design, variant, int(seed), a.period))
    out = [x for x in (make_lr(n, a.from_run) for n in names) if x]
    if a.xf_only:
        out += [make_xf(n) for n in names]
    print("sources: " + " ".join(out))
    if a.run and out:
        w = str(CONFIG["win"])
        env = dict(os.environ, SRC=f"{w}/designs/exact", RTE_OUT=os.environ.get("RTE_OUT", f"{w}/build/exact"),
                   RTE_ROUTE_DUMP="0", RTE_ANY_SLOT=os.environ.get("RTE_ANY_SLOT", "1"), RTE_NET_DELAYS="0")
        env["WSLENV"] = "RTE_NET_DELAYS" + (":" + os.environ["WSLENV"] if os.environ.get("WSLENV") else "")
        subprocess.run(["bash", str(ROOT / "flow" / "rte_dump_vivado.sh"), "--run"] + out, env=env, cwd=ROOT)


if __name__ == "__main__":
    main()
