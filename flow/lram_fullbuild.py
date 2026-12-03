"""
LUT-RAM / SRL timing arcs (docs/wip/lutram-arcs.md): place and route a benchmark again from its netlist with the
options of a finished build (its status.json command), a chosen binary and chipdb and seeds, to see what the new
arcs do to the build itself (timing-driven placement and routing see them), not only to the timer.

  lram_fullbuild.py TAG CHIPDB_DIR BUILD_DIR... --bin BINARY [--seeds 1,2,3] [--run]
  output: build/lram/full/TAG/<design>_s<seed>/{nextpnr.log,report.json,<design>.fasm,done.json}; restartable
"""
import argparse
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DROP_VAL = {"--write", "--report", "--chipdb", "--sdf", "--seed"}
DROP_OPT = {"fasm", "pin-slack-dump", "gp-dump", "arc-dump", "lutram-timing-dump"}


def one(tag, chipdb, build, seed, binary, run):
    st = json.loads((Path(build) / "status.json").read_text())
    cmd = st["cmd"]
    design = Path(build).parent.name
    o = ROOT / "build/lram/full" / tag / f"{design}_s{seed}"
    if (o / "done.json").exists():
        return json.loads((o / "done.json").read_text())
    new, i = [], 1
    while i < len(cmd):
        c = cmd[i]
        if c in DROP_VAL:
            i += 2
        elif c == "-o" and cmd[i + 1].partition("=")[0] in DROP_OPT:
            i += 2
        else:
            new.append(c)
            i += 1
    new += ["--chipdb", str(Path(chipdb).resolve() / "chipdb-xc7a50t.bin"), "--seed", str(seed), "--report",
            str(o / "report.json"), "-o", f"fasm={o / (design + '.fasm')}"]
    if not run:
        print(f"[dry] {tag} {design} s{seed}: {' '.join(new[:6])} ...")
        return None
    o.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OFX_NEXTPNR_BIN=str(Path(binary).resolve()))
    t0 = time.time()
    with open(o / "nextpnr.log", "w") as f:
        r = subprocess.run([str(ROOT / "ofx/npwait.sh")] + new, stdout=f, stderr=subprocess.STDOUT, env=env)
    rec = {"tag": tag, "design": design, "seed": seed, "rc": r.returncode, "seconds": round(time.time() - t0, 1),
           "cmd": new}
    if r.returncode == 0:
        rec["fmax"] = {k: v["achieved"] for k, v in json.loads((o / "report.json").read_text())["fmax"].items()}
    (o / "done.json").write_text(json.dumps(rec, indent=1))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("chipdb_dir")
    ap.add_argument("builds", nargs="+")
    ap.add_argument("--bin", required=True)
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    for b in a.builds:
        for s in [int(x) for x in a.seeds.split(",")]:
            r = one(a.tag, a.chipdb_dir, b, s, a.bin, a.run)
            if r:
                print(f"{a.tag} {r['design']} s{s} rc {r['rc']} fmax {r.get('fmax')}", flush=True)


if __name__ == "__main__":
    main()
