import collections
import re
import sys
from pathlib import Path

CONFIG = {"gt": "u_ch", "ff_pin": {"R": "SR", "S": "SR", "CLR": "SR", "PRE": "SR", "C": "CK"}}

TRIPLE = r"\(\s*(-?[\d.]*):(-?[\d.]*):(-?[\d.]*)\s*\)"


def unesc(s):
    return s.replace("\\", "")


def split_pin(s):
    s = unesc(s)
    i = s.rfind("/")
    return s[:i], s[i + 1:]


def parse_sdf(path):
    text = Path(path).read_text()
    net, arcs, clkq, setup = collections.defaultdict(list), collections.defaultdict(list), {}, {}
    for m in re.finditer(r"\(INTERCONNECT\s+(\S+)\s+(\S+)\s+" + TRIPLE, text):
        net[split_pin(m.group(1))].append((split_pin(m.group(2)), float(m.group(5)) / 1000))
    for block in re.split(r"\n\s*\(CELL\b", text)[1:]:
        im = re.search(r"\(INSTANCE\s+(\S+?)\)", block)
        if not im:
            continue
        inst = unesc(im.group(1))
        clocks = {"CK", "CLK", "C"}
        for m in re.finditer(r"\(SETUPHOLD\s+\((?:posedge|negedge)\s+(\S+?)\)\s+\(posedge\s+(\S+?)\)\s+" + TRIPLE, block):
            key = (inst, unesc(m.group(1)))
            setup[key] = (unesc(m.group(2)), max(setup.get(key, (None, -9))[1], float(m.group(5)) / 1000))
            clocks.add(unesc(m.group(2)))
        for m in re.finditer(r"\(IOPATH\s+(?:\((?:posedge|negedge)\s+(\S+?)\)|(\S+))\s+(\S+)\s+" + TRIPLE, block):
            frm, to, d = unesc(m.group(1) or m.group(2)), unesc(m.group(3)), float(m.group(6)) / 1000
            if frm in clocks:
                clkq[(inst, to)] = max(clkq.get((inst, to), 0), d)
            else:
                arcs[(inst, frm)].append(((inst, to), d))
    return net, arcs, clkq, setup


def longest(net, arcs, clkq, setup, starts):
    """worst datapath from the given launch pins to every setup endpoint"""
    succ = collections.defaultdict(list)
    for pin, sinks in net.items():
        for sink, d in sinks:
            for out, dd in arcs.get(sink, []):
                succ[pin].append((out, d + dd))
    indeg = collections.Counter(o for outs in succ.values() for o, _ in outs)
    order, ready = [], [p for p in set(succ) | set(net) if indeg[p] == 0]
    while ready:
        p = ready.pop()
        order.append(p)
        for o, _ in succ.get(p, []):
            indeg[o] -= 1
            if indeg[o] == 0:
                ready.append(o)
    best = {}
    for s in starts:
        arr = {s: clkq[s]}
        for p in order:
            if p not in arr:
                continue
            t = arr[p]
            for o, d in succ.get(p, []):
                if arr.get(o, -1) < t + d:
                    arr[o] = t + d
            for sink, d in net.get(p, []):
                if sink in setup:
                    best[(s, sink)] = max(best.get((s, sink), 0), t + d)
    return best


def vivado_paths(path):
    rows = []
    lines = Path(path).read_text().splitlines()
    head = lines[0].split("\t")
    for line in lines[1:]:
        r = dict(zip(head, line.split("\t")))
        if r.get("SLACK") not in (None, ""):
            rows.append(r)
    return rows


def vpin(p):
    cell, pin = p.rsplit("/", 1)
    return cell, re.sub(r"\[(\d+)\]$", r"\1", pin)


def main():
    sdf, vdir, period, out = sys.argv[1], Path(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4])
    gt = sys.argv[5] if len(sys.argv) > 5 else CONFIG["gt"]
    net, arcs, clkq, setup = parse_sdf(sdf)
    gt_out = [p for p in clkq if p[0] == gt]
    ff_out = [p for p in clkq if p[0] != gt]
    ours_from = collections.defaultdict(float)
    for (s, e), d in longest(net, arcs, clkq, setup, gt_out).items():
        if e[0] != gt:
            ours_from[e] = max(ours_from[e], d)
    ours_to = collections.defaultdict(float)
    for (s, e), d in longest(net, arcs, clkq, setup, ff_out).items():
        if e[0] == gt:
            ours_to[e] = max(ours_to[e], d)
    rows = []
    for kind, fn, ours in (("GT -> fabric", "paths_setup_from.txt", ours_from), ("fabric -> GT", "paths_setup_to.txt", ours_to)):
        worst = {}
        for r in vivado_paths(vdir / fn):
            sc, _ = vpin(r["STARTPOINT_PIN"])
            ec, ep = vpin(r["ENDPOINT_PIN"])
            if (kind == "GT -> fabric") != (sc == gt) or (kind == "fabric -> GT") != (ec == gt):
                continue
            key = (ec, CONFIG["ff_pin"].get(ep, ep) if ec != gt else ep)
            if key not in worst or float(r["SLACK"]) < float(worst[key]["SLACK"]):
                worst[key] = r
        for key in sorted(set(worst) | set(ours)):
            v, o = worst.get(key), ours.get(key)
            su = setup.get(key, (None, None))[1]
            rows.append((kind, key, o, su, v))
    lines = ["kind\tendpoint\tours datapath\tours setup\tours slack (period - datapath - setup)\tVivado datapath"
             "\tVivado logic\tVivado net\tVivado slack\tVivado skew\tdatapath ours - Vivado\tslack ours - Vivado"]
    stats = collections.defaultdict(list)
    for kind, key, o, su, v in rows:
        osl = None if o is None or su is None else period - o - su
        vd = float(v["DATAPATH_DELAY"]) if v else None
        vs = float(v["SLACK"]) if v else None
        f = lambda x: "-" if x is None else f"{x:.3f}"
        dd = None if o is None or vd is None else o - vd
        ds = None if osl is None or vs is None else osl - vs
        if dd is not None:
            stats[kind].append((dd, ds))
        lines.append("\t".join([kind, f"{key[0]}/{key[1]}", f(o), f(su), f(osl), f(vd),
                                v["DATAPATH_LOGIC_DELAY"] if v else "-", v["DATAPATH_NET_DELAY"] if v else "-", f(vs),
                                v["SKEW"] if v else "-", f(dd), f(ds)]))
    summary = []
    for kind, v in stats.items():
        dd, ds = [x[0] for x in v], [x[1] for x in v if x[1] is not None]
        summary.append(f"{kind}: {len(v)} endpoints in both; datapath ours - Vivado mean {sum(dd) / len(dd):+.3f} ns "
                       f"(min {min(dd):+.3f}, max {max(dd):+.3f}); slack ours - Vivado mean {sum(ds) / len(ds):+.3f} ns "
                       f"(min {min(ds):+.3f}, max {max(ds):+.3f})")
    only = [f"{k[0]}/{k[1]}" for kind, k, o, su, v in rows if (o is None) != (v is None)]
    summary.append(f"endpoints in one tool only: {len(only)}" + (": " + " ".join(only[:12]) if only else ""))
    out.write_text("\n".join(summary) + "\n\n" + "\n".join(lines) + "\n")
    print("\n".join(summary))


if __name__ == "__main__":
    main()
