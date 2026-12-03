"""Register retiming, option (B'): moves chosen from a routed build's slack, applied to the yosys netlist
(flow/retime_apply.py), replayed on the same placement (nextpnr -o preplaced -o preplaced-open: every unchanged cell
on its bel, the new flip-flops placed by nextpnr's placer, routing redone), kept only when nextpnr's worst slack
improves (docs/wip/retiming.md).

  retime_b.py DESIGN SEED TAG [--win 0.5] [--min-gain 0.2] [--max-moves 100] [--max-total 500] [--passes 10]
              [--no-fwd] [--no-bwd] [--run]

Reference = build/rt/scan/scan/<design>_s<seed> (flow/retime_scan.py's run of the sk_crp build with -o slack-dump,
FASM identical to sk_crp). Work dir build/rt/b/<TAG>/<design>_s<seed>/: pass<k>/ (moves.txt, netlist.json,
nextpnr run, slack.tsv, verdict), final.json (netlist of the last accepted pass) and best -> the accepted run.
A rejected batch is retried with its worst-slack half, down to one move, before the pass gives up.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retime_apply as ra
import retime_scan as rs

ROOT = Path(__file__).resolve().parent.parent
BIN = os.environ.get("RT_BIN", str(ROOT / "build/rt/bin/nextpnr-rt5"))


def ctl_status(design, seed):
    per = "p4" if design == "hft_tick" else "p5"
    v = "sk_crp_dq" if design == "rv_mul" else "sk_crp"
    return ROOT / f"build/qor/oxc7/{v}/{design}_{per}/s{seed}/status.json"


def wns_of(slack_tsv, routed):
    """worst endpoint slack (ps) over flip-flop / hard-block / I/O inputs, as retime_scan counts it."""
    rj = json.loads(Path(routed).read_text())
    rc = rj["modules"][list(rj["modules"])[0]]["cells"]
    w = None
    for line in open(slack_tsv):
        f = line.rstrip("\n").split("\t")
        if len(f) < 4 or f[2] != "I":
            continue
        c = rc.get(f[0])
        if c is None:
            continue
        t = c["type"]
        if (t == "SLICE_FFX" and f[1] in ("D", "CE", "SR")) or t.startswith(("RAMB", "DSP", "IOB")):
            v = int(f[3])
            w = v if w is None else min(w, v)
    return w


def nextpnr(cmd0, netlist, xdc, preplaced, out):
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(ROOT / "ofx/npwait.sh")]
    skip = False
    for i, a in enumerate(cmd0[1:], 1):
        if skip:
            skip = False
            continue
        if a in ("--write", "--report", "--json"):
            skip = True
            continue
        if a.startswith(("fasm=", "xdc=", "sa-refine=", "slack-dump=")):
            if cmd[-1] == "-o":
                cmd.pop()
            continue
        cmd.append(a)
    mode = os.environ.get("RT_TILES", "frozen")
    cmd += ["-o", "retime-replay"] + (["-o", "preplaced-open"] if mode == "open" else [])
    cmd += ["--json", str(netlist), "-o", "xdc=" + str(xdc), "-o", "preplaced=" + str(preplaced),
            "--write", str(out / "routed.json"), "-o", "fasm=" + str(out / "out.fasm"), "--report",
            str(out / "report.json"), "-o", "slack-dump=" + str(out / "slack.tsv"),
            "-o", "slack-dump-place=" + str(out / "slack_place.tsv")]
    (out / "cmd.txt").write_text(" ".join(cmd) + "\n")
    env = dict(os.environ, OFX_NEXTPNR_BIN=BIN)
    with open(out / "nextpnr.log", "w") as lf:
        rc = subprocess.call(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
    return rc


def replay_files(routed, prefix, base_xdc):
    for ext in (".preplaced", ".prerouted", ".loc.xdc"):
        p = Path(str(prefix) + ext)
        if p.exists():
            p.unlink()
    subprocess.run([sys.executable, str(ROOT / "flow/replay_dump.py"), str(routed), str(prefix)], check=True,
                   stdout=subprocess.DEVNULL)
    Path(str(prefix) + ".prerouted").unlink()
    xdc = Path(str(prefix) + ".xdc")
    xdc.write_text(Path(base_xdc).read_text() + "\n" + Path(str(prefix) + ".loc.xdc").read_text())
    return Path(str(prefix) + ".preplaced"), xdc


def select(nl, slack, routed, win, min_gain, max_moves, use_fwd, use_bwd):
    """moves for this pass: endpoints within win ns of the worst, legal, estimated gain >= min_gain."""
    sl_net = {}
    sl = rs.load_slack(slack, sl_net)
    port_net = {}
    for line in open(slack):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 5:
            port_net[(f[0], f[1])] = f[4]
    rj = json.loads(Path(routed).read_text())
    rcells = rj["modules"][list(rj["modules"])[0]]["cells"]
    eps = []
    for (cn, p), v in sl.items():
        rc = rcells.get(cn)
        if rc is None:
            continue
        t = rc["type"]
        if (t == "SLICE_FFX" and p in ("D", "CE", "SR")) or (
                (t.startswith(("RAMB", "DSP", "IOB"))) and rc.get("port_directions", {}).get(p) == "input"):
            eps.append((v, cn, p))
    eps.sort()
    wns = eps[0][0]
    lim = wns + int(win * 1000)

    def s_lut_in(n, p):
        b = nl.pin(n, p)
        if isinstance(b, str):
            return None
        best = None
        for nm in nl.bitnames.get(b, ()):
            v = sl_net.get((n, nm))
            if v is not None and (best is None or v < best):
                best = v
        return best

    def s_net_sinks(b):
        best = None
        for sn, sp, si in nl.sinks.get(b, []):
            t = nl.cells[sn]["type"]
            v = None
            if t in rs.FF_TYPES and sp in ("D", "CE", "R", "S"):
                v = sl.get((sn, {"R": "SR", "S": "SR"}.get(sp, sp)))
            elif nl.is_lut(sn):
                v = s_lut_in(sn, sp)
            if v is not None:
                best = v if best is None else min(best, v)
        return best

    def trace_start(b):
        prev = None
        for _ in range(64):
            d = nl.drv.get(b)
            if d is None or d[0] == "$top":
                return None, None
            n = d[0]
            if nl.cells[n]["type"] in rs.FF_TYPES:
                return n, prev
            if not nl.is_lut(n):
                return None, None
            best = None
            for ip in rs.lut_inputs(nl.cells[n]):
                ib = nl.pin(n, ip)
                if isinstance(ib, str):
                    continue
                v = s_lut_in(n, ip)
                if v is not None and (best is None or v < best[0]):
                    best = (v, ib)
            if best is None:
                return None, None
            prev = n
            b = best[1]
        return None, None

    moves, used, seen = [], set(), set()
    for v, cn, p in eps:
        if v > lim or len(moves) >= max_moves:
            break
        if cn in seen:
            continue
        seen.add(cn)
        if use_bwd and cn in nl.cells and nl.is_ff(cn) and p == "D" and cn not in used:
            st, info = rs.backward_check(nl, cn)
            s_in, s_out = sl.get((cn, "D")), sl.get((cn, "Q"))
            if st == "ok" and s_in is not None and s_out is not None and (s_out - s_in) / 2000.0 >= min_gain:
                if info["lut"] not in used:
                    moves.append((v, "bwd %s" % cn))
                    used.update([cn, info["lut"]])
                    continue
        if not use_fwd:
            continue
        nm = port_net.get((cn, p))
        b = nl.name2bit.get(nm) if nm else None
        if b is None:
            continue
        start, l1 = trace_start(b)
        if start is None or l1 is None or start in used or l1 in used:
            continue
        st2, info2 = rs.forward_check(nl, start, l1)
        if st2 != "ok":
            continue
        s_d = [sl.get((r, "D")) for r in info2["regs"]]
        s_d = [x for x in s_d if x is not None]
        s_q = s_net_sinks(nl.pin(start, "Q"))
        if not s_d or s_q is None or (min(s_d) - s_q) / 2000.0 < min_gain:
            continue
        if any(r in used for r in info2["regs"]):
            continue
        moves.append((v, "fwd %s %s" % (start, l1)))
        used.update(info2["regs"] + [l1])
    return wns, moves


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("tag")
    ap.add_argument("--win", type=float, default=0.5)
    ap.add_argument("--min-gain", type=float, default=0.2)
    ap.add_argument("--max-moves", type=int, default=100)
    ap.add_argument("--max-total", type=int, default=500)
    ap.add_argument("--passes", type=int, default=10)
    ap.add_argument("--no-fwd", action="store_true")
    ap.add_argument("--no-bwd", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    ref = ROOT / f"build/rt/scan/scan/{a.design}_s{a.seed}"
    st = json.loads(ctl_status(a.design, a.seed).read_text())
    cmd0 = st["cmd"]
    synth = cmd0[cmd0.index("--json") + 1]
    base_xdc = next(x[4:] for x in cmd0 if x.startswith("xdc="))
    work = ROOT / f"build/rt/b/{a.tag}/{a.design}_s{a.seed}"
    work.mkdir(parents=True, exist_ok=True)
    log = open(work / "log.txt", "a")

    def say(s):
        print(s, flush=True)
        log.write(s + "\n")
        log.flush()

    cur_net, cur_routed = Path(synth), ref / "routed.json"
    say("start %s s%d: reference post-route WNS %d ps (%s)" % (a.design, a.seed, wns_of(ref / "slack.tsv", cur_routed), ref))
    ctl = work / "ctl"
    if not (ctl / "slack.tsv").exists() and a.run:
        pre, xdc = replay_files(cur_routed, work / "ctl_ref", base_xdc)
        nextpnr(cmd0, cur_net, xdc, pre, ctl)
    if not (ctl / "slack_place.tsv").exists():
        say("no control run")
        return
    w = wns_of(ctl / "slack.tsv", ctl / "routed.json")
    same = subprocess.call(["bash", "-c", "cmp -s <(grep -v '^#' %s) <(grep -v '^#' %s)" % (ctl / "out.fasm", ref / "out.fasm")]) == 0
    cur_routed, cur_slack = ctl / "routed.json", ctl / "slack_place.tsv"
    cur_wns = wns_of(cur_slack, cur_routed)
    say("control replay: placement-estimate WNS %d ps, post-route WNS %d ps, FASM %s the reference" % (
        cur_wns, w, "IDENTICAL to" if same else "differs from"))
    total = 0
    for k in range(1, a.passes + 1):
        if total >= a.max_total:
            break
        nl = rs.Netlist(cur_net)
        wns, moves = select(nl, cur_slack, cur_routed, a.win, a.min_gain, min(a.max_moves, a.max_total - total),
                            not a.no_fwd, not a.no_bwd)
        say("pass %d: WNS %d ps, %d candidate moves" % (k, wns, len(moves)))
        if not moves or not a.run:
            for v, m in moves:
                say("   %6d %s" % (v, m))
            break
        accepted = False
        batch = moves
        trial = 0
        while batch:
            trial += 1
            pd = work / ("pass%d_%d" % (k, trial))
            pd.mkdir(parents=True, exist_ok=True)
            (pd / "moves.txt").write_text("".join(m + "\n" for v, m in batch))
            subprocess.run([sys.executable, str(ROOT / "flow/retime_apply.py"), str(cur_net), str(pd / "moves.txt"),
                            str(pd / "netlist.json"), "--report", str(pd / "apply.txt")], check=True,
                           stdout=subprocess.DEVNULL)
            app = (pd / "apply.txt").read_text().splitlines()[-1]
            pre, xdc = replay_files(cur_routed, pd / "ref", base_xdc)
            rc = nextpnr(cmd0, pd / "netlist.json", xdc, pre, pd)
            ok = rc == 0 and (pd / "slack.tsv").exists()
            nw = wns_of(pd / "slack_place.tsv", pd / "routed.json") if ok else None
            nr = wns_of(pd / "slack.tsv", pd / "routed.json") if ok else None
            say("  pass %d trial %d: %d moves (%s), nextpnr rc %d, placement-estimate WNS %s ps (was %d), post-route %s ps" % (
                k, trial, len(batch), app, rc, nw, cur_wns, nr))
            if nw is not None and nw > cur_wns:
                cur_net, cur_routed, cur_slack, cur_wns = pd / "netlist.json", pd / "routed.json", pd / "slack_place.tsv", nw
                total += len(batch)
                accepted = True
                (work / "best.txt").write_text(str(pd) + "\n")
                break
            for f in ("routed.json", "out.fasm", "ref.prerouted"):
                if (pd / f).exists():
                    (pd / f).unlink()
            batch = batch[: len(batch) // 2] if len(batch) > 1 else []
        if not accepted:
            say("pass %d: nothing accepted; stop" % k)
            break
    say("final WNS %d ps, %d moves kept, netlist %s" % (cur_wns, total, cur_net))
    (work / "final.txt").write_text("%s\n%s\n%d\n" % (cur_net, cur_routed, cur_wns))


if __name__ == "__main__":
    main()
