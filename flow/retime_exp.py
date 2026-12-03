"""One retiming experiment on a fixed placement (docs/wip/retiming.md): the unchanged netlist and a retimed netlist,
both replayed on the reference placement of a measured build (nextpnr -o preplaced -o retime-replay [-o preplaced-open]),
each written as a place_bench-style run directory so that flow/exact_src.py exports it for Vivado.

  retime_exp.py DESIGN SEED VARIANT NETLIST.json [--tiles frozen|open] [--run]

VARIANT names the run dir build/qor/oxc7/<VARIANT>/<design>_p<ns>/s<seed>/ (prefix rt_; never reuse a name: the
exact export is cached by name). NETLIST "-" = the unchanged netlist (the control).
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retime_b as rb

ROOT = rb.ROOT


def changed_ffs(base, new):
    """cells to leave unpinned in the replay: every cell whose connections changed, and the driver and the sinks of
    every net whose set of sinks changed (a net that now leaves its slice may need an output the reference gave to
    another cell)"""
    def cells(p):
        j = json.loads(Path(p).read_text())
        return [v for v in j["modules"].values() if v.get("attributes", {}).get("top")][0]["cells"]

    def nets(cs):
        drv, snk = {}, {}
        for name, c in cs.items():
            dirs = c.get("port_directions", {})
            for p, bits in c["connections"].items():
                for i, b in enumerate(bits):
                    if isinstance(b, str):
                        continue
                    if dirs.get(p) == "output":
                        drv[b] = name
                    else:
                        snk.setdefault(b, set()).add((name, p, i))
        return drv, snk
    b, n = cells(base), cells(new)
    out = set(name for name, c in n.items() if name in b and c["connections"] != b[name]["connections"])
    bd, bs = nets(b)
    nd, ns = nets(n)
    for bit in set(bs) | set(ns):
        if bs.get(bit, set()) != ns.get(bit, set()):
            for d in (bd.get(bit), nd.get(bit)):
                if d:
                    out.add(d)
            for c, p, i in bs.get(bit, set()) ^ ns.get(bit, set()):
                out.add(c)
    return set(x for x in out if x in b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("variant")
    ap.add_argument("netlist")
    ap.add_argument("--tiles", default="frozen")
    ap.add_argument("--ref", help="run whose placement is replayed (default: the scan of the sk_crp build)")
    ap.add_argument("--base", help="netlist that --ref was built from (default: the sk_crp netlist)")
    ap.add_argument("--unpin", action="store_true", help="do not pin cells whose connections changed")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    assert a.variant.startswith("rt_")
    st = json.loads(rb.ctl_status(a.design, a.seed).read_text())
    cmd0 = st["cmd"]
    synth = cmd0[cmd0.index("--json") + 1]
    base_xdc = next(x[4:] for x in cmd0 if x.startswith("xdc="))
    per = "p4" if a.design == "hft_tick" else "p5"
    v = a.variant + ("_dq" if a.design == "rv_mul" else "")
    run = ROOT / f"build/qor/oxc7/{v}/{a.design}_{per}/s{a.seed}"
    if (run / "status.json").exists():
        sys.exit(f"{run} exists: never reuse a run name")
    ref = Path(a.ref).resolve() if a.ref else ROOT / f"build/rt/scan/scan/{a.design}_s{a.seed}"
    base = Path(a.base).resolve() if a.base else Path(synth)
    net = Path(synth) if a.netlist == "-" else Path(a.netlist).resolve()
    work = ROOT / f"build/rt/exp/{v}/{a.design}_s{a.seed}"
    work.mkdir(parents=True, exist_ok=True)
    print(f"{a.design} s{a.seed} {v}: netlist {net}, tiles {a.tiles}, work {work}")
    if not a.run:
        return
    pre, xdc = rb.replay_files(ref / "routed.json", work / "ref", base_xdc)
    unpin = changed_ffs(base, net) if (a.netlist != "-" and a.unpin) else set()
    lines = [l for l in pre.read_text().splitlines() if l.split("\t")[0] not in unpin]
    pre.write_text("".join(l + "\n" for l in lines))
    print("unpinned", len(unpin), "cells with changed connections")
    os.environ["RT_TILES"] = a.tiles
    rc = rb.nextpnr(cmd0, net, xdc, pre, work)
    print("nextpnr rc", rc)
    if rc != 0:
        sys.exit(1)
    top = Path(synth).stem
    run.mkdir(parents=True, exist_ok=True)
    shutil.copy(work / "routed.json", run / f"{top}_routed.json")
    shutil.copy(work / "out.fasm", run / f"{top}.fasm")
    shutil.copy(work / "nextpnr.log", run / "nextpnr.log")
    cmd = (work / "cmd.txt").read_text().split()
    fmax = None
    try:
        rep = json.loads((work / "report.json").read_text())
        fmax = min(x["achieved"] for x in rep["fmax"].values())
    except Exception:
        pass
    status = {"design": a.design, "period_ns": 4.0 if a.design == "hft_tick" else 5.0, "variant": v, "seed": a.seed,
              "cmd": cmd, "netlist": str(net), "result": {"fmax": fmax},
              "wns_place": rb.wns_of(work / "slack_place.tsv", work / "routed.json"),
              "wns_route": rb.wns_of(work / "slack.tsv", work / "routed.json")}
    (run / "status.json").write_text(json.dumps(status, indent=1))
    print(json.dumps({k: status[k] for k in ("wns_place", "wns_route")}), "fmax", fmax)


if __name__ == "__main__":
    main()
