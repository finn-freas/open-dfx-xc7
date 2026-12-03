"""LUT-RAM / SRL timing arcs (docs/wip/lutram-arcs.md): re-time a finished nextpnr build on its own placement and
routing (-o preplaced / -o prerouted replay, flow/replay_dump.py) with a chosen binary and chipdb, so that two chipdbs
are compared on identical placement and routing (the difference is the timer's alone). A copy of flow/tmr_replay.py
without its -o arc-dump (an option of the tmr binary only), with --bin, and with -o lutram-timing-dump when the binary
has it (--dump). The replay is checked to reproduce placement and routing.

  lram_replay.py TAG CHIPDB.bin NAME... --bin BINARY [--dump] [--run]   NAME = an exact-import name
                                                   (build/exact/src/NAME/export.json) or a build directory with status.json
  output: build/lram/replay/TAG/NAME/{npr.sdf,report.json,nextpnr.log,done.json[,lutram_dump.txt]}
"""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flow"))
import dfx_retime as dr

CONFIG = {
    "nextpnr": ROOT / "build/nextpnr-build/tmr/nextpnr-himbaechel",
    "npwait": ROOT / "ofx/npwait.sh",
    "out": ROOT / "build/lram/replay",
    "drop_opts": {"fasm", "xdc", "sa-refine", "lut-pin-sort", "pin-slack-dump", "gp-dump"},
    "drop_val": {"--write", "--report", "--chipdb", "--sdf"},
    "max_nextpnr": "6",
}


def src_dir(name):
    p = Path(name)
    if (p / "status.json").exists():
        return p, p.name
    nm = re.sub(r"_(full|tmrf)_exact$", "_exact", name)
    return Path(json.loads((ROOT / "build/exact/src" / nm / "export.json").read_text())["from"]), nm


def replay(tag, chipdb, name, run, extra):
    d, nm = src_dir(name)
    o = CONFIG["out"] / tag / nm
    if (o / "done.json").exists():
        return json.loads((o / "done.json").read_text())
    st = json.loads((d / "status.json").read_text())
    cmd = st["cmd"]
    routed = Path(cmd[cmd.index("--write") + 1])
    if not run:
        print(f"[dry] {nm}: replay of {d} on {chipdb}")
        return None
    o.mkdir(parents=True, exist_ok=True)
    ref = o / "ref"
    if not dr.replay_files(routed, ref, o / "replay_dump.log"):
        return {"name": nm, "error": "replay_dump"}
    new, xdc, i = [], None, 1
    while i < len(cmd):
        c = cmd[i]
        if c in CONFIG["drop_val"]:
            i += 2
        elif c == "-o":
            k, _, v = cmd[i + 1].partition("=")
            if k == "xdc":
                xdc = Path(v)
            if k not in CONFIG["drop_opts"]:
                new += [c, cmd[i + 1]]
            i += 2
        else:
            new.append(c)
            i += 1
    loc = Path(str(ref) + ".loc.xdc")
    base = xdc.read_text()
    have = set(re.findall(r"set_property\s+LOC\s+\S+\s+\[get_cells\s+(.*?)\]\s*$", base, re.M))
    add = [l for l in (loc.read_text().splitlines() if loc.exists() else [])
           if not (m := re.search(r"\[get_cells\s+(.*?)\]\s*$", l)) or m.group(1) not in have]
    rx = o / "replay.xdc"
    rx.write_text(base + "".join(l + "\n" for l in add))
    new += ["--chipdb", str(chipdb), "-o", f"xdc={rx}", "--write", str(o / "routed.json"), "--report", str(o / "report.json"),
            "--sdf", str(o / "npr.sdf"), "-o", f"preplaced={ref}.preplaced",
            "-o", f"prerouted={ref}.prerouted", "--detailed-timing-report"] + extra
    env = dict(os.environ, OFX_NEXTPNR_BIN=str(CONFIG["nextpnr"]), OFX_MAX_NEXTPNR=CONFIG["max_nextpnr"])
    t0 = time.time()
    with open(o / "nextpnr.log", "w") as f:
        r = subprocess.run([str(CONFIG["npwait"])] + new, stdout=f, stderr=subprocess.STDOUT, env=env)
    rec = {"name": nm, "source": str(d), "chipdb": str(chipdb), "cmd": new, "seconds": round(time.time() - t0, 1),
           "orig_fmax": st.get("result", {}).get("fmax")}
    if r.returncode:
        rec["error"] = f"nextpnr exit {r.returncode}"
        (o / "failed.json").write_text(json.dumps(rec, indent=1))
        return rec
    chk = o / "chk"
    dr.replay_files(o / "routed.json", chk, o / "replay_dump_chk.log")
    rec["place_identical"] = Path(str(ref) + ".preplaced").read_bytes() == Path(str(chk) + ".preplaced").read_bytes()
    dr.route_check(Path(str(ref) + ".prerouted"), Path(str(chk) + ".prerouted"), rec, routed)
    rec["fmax"] = {k: v["achieved"] for k, v in json.loads((o / "report.json").read_text())["fmax"].items()}
    (o / "routed.json").unlink()
    (o / "done.json").write_text(json.dumps(rec, indent=1))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("chipdb")
    ap.add_argument("names", nargs="+")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--extra", default="")
    ap.add_argument("--bin", required=True)
    ap.add_argument("--dump", action="store_true", help="-o lutram-timing-dump=<out>/lutram_dump.txt")
    a = ap.parse_args()
    CONFIG["nextpnr"] = Path(a.bin).resolve()
    for n in a.names:
        extra = a.extra.split()
        if a.dump:
            extra += ["-o", f"lutram-timing-dump={CONFIG['out'] / a.tag / src_dir(n)[1] / 'lutram_dump.txt'}"]
        r = replay(a.tag, Path(a.chipdb).resolve(), n, a.run, extra)
        if r:
            print(n, r.get("error") or f"fmax {r.get('fmax')} orig {r.get('orig_fmax')} place_same {r.get('place_identical')} "
                  f"route_same {r.get('route_identical')} diff_nets {r.get('route_diff_nets')}", flush=True)


main()
