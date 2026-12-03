"""Timer accuracy: how much a chipdb timing change moves the BUILD (timing-driven placement and routing), nextpnr only.

  tmr_build.py run TAG CHIPDB.bin BUILD_DIR... [--run]   re-runs each finished build's own command with the tmr binary
                                                        and CHIPDB -> build/tmr/pnr/TAG/<design>_<period>_s<seed>
  tmr_build.py cmp TAG_A TAG_B                           placement / routing differences and Fmax of both builds

The Fmax of each build under the OTHER chipdb comes from flow/tmr_replay.py on build/tmr/pnr/TAG/<name> (a build
directory with status.json). QoR under Vivado's timer needs an exact / full import of the new builds (not done here)."""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build/tmr/pnr"
BIN = ROOT / "build/nextpnr-build/tmr/nextpnr-himbaechel"


def run(tag, chipdb, src, go):
    st = json.loads((Path(src) / "status.json").read_text())
    name = f"{st['design']}_p{st['period_ns']}_s{st['seed']}"
    o = OUT / tag / name
    if (o / "status.json").exists():
        print("[skip]", o)
        return
    cmd, new, i = st["cmd"], [], 1
    top = None
    while i < len(cmd):
        c = cmd[i]
        if c == "--chipdb":
            new += [c, str(Path(chipdb).resolve())]
            i += 2
        elif c == "--write":
            top = Path(cmd[i + 1]).name
            new += [c, str(o / top)]
            i += 2
        elif c == "--report":
            new += [c, str(o / "report.json")]
            i += 2
        elif c == "-o" and cmd[i + 1].startswith("fasm="):
            new += ["-o", f"fasm={o / 'out.fasm'}"]
            i += 2
        else:
            new.append(c)
            i += 1
    if not go:
        print("[dry]", name, "->", o)
        return
    o.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OFX_NEXTPNR_BIN=str(BIN))
    t0 = time.time()
    with open(o / "nextpnr.log", "w") as f:
        rc = subprocess.run([str(ROOT / "ofx/npwait.sh")] + new, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
    if rc:
        print(name, "nextpnr exit", rc)
        return
    rep = json.loads((o / "report.json").read_text())
    fm = max(v["achieved"] for v in rep["fmax"].values())
    (o / "status.json").write_text(json.dumps({"design": st["design"], "period_ns": st["period_ns"], "seed": st["seed"],
                                               "variant": tag, "cmd": [str(BIN)] + new, "result": {"fmax": fm},
                                               "seconds": round(time.time() - t0, 1), "source": str(src)}, indent=1))
    print(name, tag, f"fmax {fm:.2f} MHz, {time.time() - t0:.0f} s")


def load(d):
    st = json.loads((d / "status.json").read_text())
    cmd = st["cmd"]
    m = json.loads(Path(cmd[cmd.index("--write") + 1]).read_text())
    top = next(v for v in m["modules"].values() if any("NEXTPNR_BEL" in c.get("attributes", {}) for c in v["cells"].values()))
    bel = {n: c["attributes"]["NEXTPNR_BEL"] for n, c in top["cells"].items() if "NEXTPNR_BEL" in c.get("attributes", {})}
    route = {}
    for n, v in top["netnames"].items():
        r = v.get("attributes", {}).get("ROUTING")
        if r:
            f = r.split(";")
            route[n] = frozenset(f[i + 1] for i in range(0, len(f) - 2, 3) if f[i + 1])
    return st, bel, route


def xy(bel):
    m = re.search(r"_X(\d+)Y(\d+)", bel)
    return (int(m.group(1)), int(m.group(2))) if m else None


def cmp(ta, tb):
    print("| build | Fmax A (own timer) | Fmax B (own timer) | cells on the same bel | same site | mean / p90 move (site units) | nets with identical pips | pips A / B |")
    print("|---|---|---|---|---|---|---|---|")
    for d in sorted((OUT / ta).iterdir()):
        e = OUT / tb / d.name
        if not (d / "status.json").exists() or not (e / "status.json").exists():
            continue
        sa, ba, ra = load(d)
        sb, bb, rb = load(e)
        common = [c for c in ba if c in bb]
        same = sum(1 for c in common if ba[c] == bb[c])
        site = sum(1 for c in common if ba[c].split("/")[0] == bb[c].split("/")[0])
        mv = sorted(abs(xy(ba[c])[0] - xy(bb[c])[0]) + abs(xy(ba[c])[1] - xy(bb[c])[1]) for c in common if xy(ba[c]) and xy(bb[c]))
        nets = [n for n in ra if n in rb]
        idn = sum(1 for n in nets if ra[n] == rb[n])
        print(f"| {d.name} | {sa['result']['fmax']:.2f} | {sb['result']['fmax']:.2f} | {100 * same / len(common):.0f} % | {100 * site / len(common):.0f} % | "
              f"{sum(mv) / len(mv):.1f} / {mv[int(0.9 * (len(mv) - 1))]} | {100 * idn / len(nets):.0f} % | {sum(len(v) for v in ra.values())} / {sum(len(v) for v in rb.values())} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "cmp"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    if a.mode == "run":
        for s in a.args[2:]:
            run(a.args[0], a.args[1], s, a.run)
    else:
        cmp(a.args[0], a.args[1])


main()
