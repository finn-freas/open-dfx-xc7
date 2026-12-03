"""nextpnr's timer against Vivado's on identical routes: a faithful full import (flow/full_import.sh, verdict FAITHFUL*)
of an exported run, and the nextpnr replays of the same run (flow/tmr_replay.py; tags rel = release timing data,
cal2 = the corrected route calibration).  Every sink on a net verified ours (verify.txt OURS, or a SPLIT net's sink
that verify_pins.txt marks OURS) is compared: nextpnr's arc delay (arc dump) against Vivado's get_net_delays value.
Per endpoint of Vivado's 200 worst paths whose path is clean (verify_paths.txt): nextpnr's arrival + setup (its own
STA over its arcs) against Vivado's data path + setup (period - slack, clock skew included on Vivado's side).

usage: fimp_timer.py IMPORT_NAME [--tags rel cal2] [--root fimp]
  IMPORT_NAME = <exact name without _exact>_<tag>, e.g. rv_soc_p5_cb2_cdi_s1_fimp1"""
import argparse
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")


def table(path):
    out = {}
    for ln in path.read_text(errors="replace").splitlines():
        a, _, b = ln.rstrip("\r").partition("\t")
        try:
            out[a] = float(b)
        except ValueError:
            pass
    return out


def ours_pins(d):
    ok_nets, split = set(), set()
    for ln in (d / "verify.txt").read_text(errors="replace").splitlines():
        f = ln.rstrip("\r").split("\t")
        if f[0] == "OURS":
            ok_nets.add(f[1])
        elif f[0] == "SPLIT":
            split.add(f[1])
    ok_pins, bad_pins = set(), set()
    vp = d / "verify_pins.txt"
    if vp.exists():
        for ln in vp.read_text(errors="replace").splitlines():
            f = ln.rstrip("\r").split("\t")
            (ok_pins if f[0] == "OURS" else bad_pins).add(f[2])
    return ok_nets, split, ok_pins, bad_pins


def stat(v):
    if not v:
        return "-"
    return f"n {len(v)} mean {statistics.mean(v):+.0f} sd {statistics.pstdev(v):.0f} ps"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--tags", nargs="+", default=["rel", "cal2"])
    ap.add_argument("--root", default="fimp")
    ap.add_argument("--exact", help="exact-import name of the source (default: derived from NAME)")
    a = ap.parse_args()
    d = W / a.root / a.name
    exact = a.exact or re.sub(r"_fimp\w*$", "_exact", a.name)
    verdict = (d / "verdict.txt").read_text().splitlines()[0]
    nd = table(d / "net_delays.txt")
    ok_nets, split, ok_pins, bad_pins = ours_pins(d)
    kv = dict(l.split(None, 1) for l in (d / "slack.txt").read_text().splitlines() if " " in l)
    period = float(re.search(r"_p(\d+)_", exact).group(1))
    vf = 1000.0 / (period - float(kv["wns_noicap"]))
    print(f"{a.name}: {verdict}")
    print(f"  Vivado (faithful import) {vf:.1f} MHz")
    paths = []
    for ln in (d / "paths_noicap.txt").read_text(errors="replace").splitlines():
        f = ln.rstrip().split("\t")
        if len(f) >= 4:
            paths.append((float(f[0]) * 1000, f[3].split(" ")))
    clean = {}
    for ln in (d / "verify_paths.txt").read_text(errors="replace").splitlines():
        f = ln.rstrip("\r").split("\t")
        if f[0].isdigit():
            clean[int(f[0])] = f[2] == "1"
    for tag in a.tags:
        try:
            des = T.Design(tag, exact)
        except FileNotFoundError:
            print(f"  {tag}: no replay (python3 flow/tmr_replay.py {tag} CHIPDB {exact} --run)")
            continue
        pm = des.pinmap
        errs, errs_cls = [], {}
        for pin, v in nd.items():
            if pin in bad_pins:
                continue
            k = pm.get(pin)
            arc = des.arcs.get(k) if k else None
            if arc is None:
                continue
            if pin not in ok_pins:
                continue
            e = arc.total - v
            if any("BUFGCTRL" in p[0] for p in arc.pips):
                errs_cls.setdefault("clock", []).append(e)
                continue
            errs.append(e)
            c = "site-only" if arc.site_only else (arc.out or "hard block")
            errs_cls.setdefault(c, []).append(e)
        ends = des.sta()
        nf = 1e6 / max(ends.values()) if ends else 0
        perr = []
        for rank, (slack, pins) in enumerate(paths, 1):
            if not clean.get(rank):
                continue
            end = pm.get(pins[-1])
            if not end or end not in ends:
                continue
            perr.append(ends[end] - (period * 1000 - slack))
        print(f"  nextpnr {tag}: {nf:.1f} MHz (own STA over its arcs); per data sink (clock sinks apart) ours - Vivado: {stat(errs)}")
        for c, v in sorted(errs_cls.items()):
            print(f"      {c:10s} {stat(v)}")
        print(f"    clean worst paths, endpoint arrival+setup ours - Vivado (period - slack): {stat(perr)}")


if __name__ == "__main__":
    main()
