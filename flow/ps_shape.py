"""Placement shape statistics per stage (placement-shape work, ps agent).
units: x = CLB column (SLICE_X // 2), y = row (SLICE_Y). Logic cells only (LUT, FF, carry, MUX, LUT-RAM).
usage (python3 flow/ps_shape.py ...):
  shape.py [--chan NETLIST.json] [--wide N] LABEL=SPEC ...
  SPEC: dump:PREFIX:STAGE   (nextpnr -o static-shape-dump files; STAGE gp|legal|refine|sa)
        json:ROUTED.json    (nextpnr routed JSON, NEXTPNR_BEL)
        viv:DIR             (Vivado cells.txt)
"""
import json, re, sys, statistics, collections, bisect
from pathlib import Path

SL = re.compile(r"SLICE_X(\d+)Y(\d+)")


TM = Path.home() / "open-dfx-xc7/build/ps/tilemap/shape"
TB = re.compile(r"X(\d+)Y(\d+)/")
_maps = {}


def maps():
    if _maps:
        return _maps
    tiles, bx, by = {}, collections.defaultdict(list), collections.defaultdict(list)
    for ln in open(f"{TM}.tiles.txt"):
        x, y, n = ln.rstrip("\n").split("\t")
        m = SL.match(n)
        c = (int(m.group(1)) // 2, int(m.group(2)))
        tiles[(int(x), int(y))] = c
        bx[int(x)].append(c[0])
        by[int(y)].append(c[1])
    px, py = {}, {}
    for ln in open(f"{TM}.map.txt"):
        f = ln.rstrip("\n").split("\t")
        if f[0] == "c":
            px[int(f[1])] = int(f[2])
        elif f[0] == "r":
            py[int(f[1])] = int(f[2])

    def mk(d):
        keys = sorted(d)
        vals = [statistics.mean(d[k]) if isinstance(d[k], list) else d[k] for k in keys]

        def f(v):
            i = bisect.bisect_left(keys, v)
            if i <= 0:
                return vals[0]
            if i >= len(keys):
                return vals[-1]
            k0, k1 = keys[i - 1], keys[i]
            return vals[i - 1] + (v - k0) / (k1 - k0) * (vals[i] - vals[i - 1])
        return f
    fbx, fby, fpx, fpy = mk(bx), mk(by), mk(px), mk(py)
    _maps.update(tiles=tiles, fx=lambda v: fbx(fpx(v)), fy=lambda v: fby(fpy(v)))
    return _maps


def load(spec):
    kind, rest = spec.split(":", 1)
    pos = {}
    if kind == "dump":
        prefix, stage = rest.rsplit(":", 1)
        fx = fy = None
        for ln in open(f"{prefix}.{stage}.txt"):
            name, x, y, bel = ln.rstrip("\n").split("\t")
            m = SL.match(bel) or TB.match(bel)
            if m and bel.startswith("SLICE"):
                pos[name] = (int(m.group(1)) // 2, int(m.group(2)))
            elif m:
                c = maps()["tiles"].get((int(m.group(1)), int(m.group(2))))
                if c:
                    pos[name] = c
            elif bel == "-":
                pos[name] = (maps()["fx"](float(x)), maps()["fy"](float(y)))
    elif kind == "json":
        m = next(iter(json.load(open(rest))["modules"].values()))
        for n, c in m["cells"].items():
            mm = SL.match(c.get("attributes", {}).get("NEXTPNR_BEL", ""))
            if mm:
                pos[n] = (int(mm.group(1)) // 2, int(mm.group(2)))
    elif kind == "viv":
        for ln in open(Path(rest) / "cells.txt"):
            f = ln.rstrip("\n").split("\t")
            if len(f) >= 3:
                mm = SL.match(f[2])
                if mm:
                    pos[f[0]] = (int(mm.group(1)) // 2, int(mm.group(2)))
    return pos


def base(n):
    return n.split("/")[0] if "/" in n else n


def netlist_info(path):
    """channel per cell name and wide LUT-driven nets (sink cell names) from a yosys-style JSON netlist"""
    j = json.load(open(path))
    m = next(iter(j["modules"].values())) if len(j["modules"]) == 1 else None
    if m is None:
        m = max(j["modules"].values(), key=lambda v: len(v.get("cells", {})))
    names = {}
    for nm, n in m["netnames"].items():
        for i, b in enumerate(n["bits"]):
            if isinstance(b, int) and (b not in names or len(nm) < len(names[b])):
                names[b] = nm
    chan, drv, sinks = {}, {}, collections.defaultdict(list)
    for cn, c in m["cells"].items():
        mm = re.search(r"ch\[(\d)\]", cn)
        votes = collections.Counter()
        for p, bits in c["connections"].items():
            out = c.get("port_directions", {}).get(p) == "output"
            for b in bits:
                if not isinstance(b, int):
                    continue
                if out:
                    drv[b] = cn
                else:
                    sinks[b].append(cn)
                k = re.search(r"ch\[(\d)\]", names.get(b, ""))
                if k:
                    votes[k.group(1)] += 1
        chan[cn] = mm.group(1) if mm else (next(iter(votes)) if len(votes) == 1 else None)
    return chan, drv, sinks, m["cells"], names


def pctl(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


def stats(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = pctl(xs, .02), pctl(xs, .98), pctl(ys, .02), pctl(ys, .98)
    tiles = len({(int(p[0]), int(p[1])) for p in pts})
    return dict(n=len(pts), sdx=statistics.pstdev(xs), sdy=statistics.pstdev(ys), x0=x0, x1=x1, y0=y0, y1=y1,
                w=x1 - x0 + 1, h=y1 - y0 + 1, tiles=tiles)


def lookup(pos, name):
    if name in pos:
        return pos[name]
    return pos.get(base(name))


def main():
    a = sys.argv[1:]
    netl, widefo, chans = None, 90, None
    while a and a[0].startswith("--"):
        if a[0] == "--chan":
            netl = a[1]; a = a[2:]
        elif a[0] == "--wide":
            widefo = int(a[1]); a = a[2:]
    info = netlist_info(netl) if netl else None
    print("| run | cells | cols (2-98 %) | rows (2-98 %) | sd x / sd y | sdy/sdx | occupied CLB tiles | occupied / CLB tiles in the 2-98 % box | per-channel sd x / sd y (n) | wide LUT nets: mean load spread / mean bbox |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for spec in a:
        label, src = spec.split("=", 1)
        pos = load(src)
        pb = dict(pos)
        for n, p in pos.items():
            pb.setdefault(base(n), p)
        s = stats(list(pos.values()))
        clb = set(maps()["tiles"].values())
        box = sum(1 for (cx, cy) in clb if s["x0"] - 0.5 <= cx <= s["x1"] + 0.5 and s["y0"] - 0.5 <= cy <= s["y1"] + 0.5)
        fill = s["tiles"] / max(1, box)
        chs = ""
        wide = ""
        if info:
            chan, drv, sinks, cells, names = info
            per = collections.defaultdict(list)
            for n, c in chan.items():
                if c is not None:
                    p = lookup(pb, n)
                    if p:
                        per[c].append(p)
            chs = " ".join("%.1f/%.1f(%d)" % (statistics.pstdev([p[0] for p in v]), statistics.pstdev([p[1] for p in v]), len(v))
                           for k, v in sorted(per.items()))
            sp, bb = [], []
            for b, us in sinks.items():
                if len(us) < widefo or b not in drv or not cells[drv[b]]["type"].startswith("LUT"):
                    continue
                pts = [lookup(pb, u) for u in us]
                pts = [p for p in pts if p]
                if len(pts) < widefo // 2:
                    continue
                cx, cy = statistics.mean(p[0] for p in pts), statistics.mean(p[1] for p in pts)
                sp.append(statistics.mean(abs(p[0] - cx) + abs(p[1] - cy) for p in pts))
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                bb.append((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1))
            cls = collections.defaultdict(list)
            for n, p in pos.items():
                ty = cells.get(base(n), {}).get("type", "")
                k = "ram" if ty.startswith("RAM") else "carry" if ty.startswith("CARRY") else "ff" if ty.startswith("FD") else "lut" if ty.startswith("LUT") else None
                if k:
                    cls[k].append(p)
            chs += " ; " + " ".join("%s %.1f/%.1f(%d)" % (k, statistics.pstdev([p[0] for p in v]), statistics.pstdev([p[1] for p in v]), len(v))
                                    for k, v in sorted(cls.items()))
            if sp:
                wide = "%.2f / %.1fx%.1f (%d nets)" % (statistics.mean(sp), statistics.mean(b[0] for b in bb),
                                                     statistics.mean(b[1] for b in bb), len(sp))
        print(f"| {label} | {s['n']} | {s['x0']:.0f}-{s['x1']:.0f} | {s['y0']:.0f}-{s['y1']:.0f} | {s['sdx']:.1f} / {s['sdy']:.1f} | "
              f"{s['sdy'] / max(0.01, s['sdx']):.2f} | {s['tiles']} | {fill:.2f} | {chs} | {wide} |")


if __name__ == "__main__":
    main()
