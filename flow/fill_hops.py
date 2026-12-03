"""Where the net hops of the 200 worst paths go (fill agent, 2026-11-15). Measurement only.
Reads hops.txt (Vivado per-hop dump of build/fill/build_rte_fill.tcl: for each of the 200 worst setup paths, every
input pin on the path with its net, the net's pin count and Vivado's routed net delay SLOW_MAX in ps) and the
placement of that run (Vivado: cells.txt of the vref run; ours: the exact-import source files).

usage: python3 flow/fill_hops.py --edf NETLIST.edf [--json OUT] LABEL=viv:RUNDIR | LABEL=ours:SRC:RUNDIR ...
Classes of a hop (driver cell -> sink cell, CLB tile = (SLICE_X // 2, SLICE_Y)):
  carry-cascade (CO -> CI), same slice, same tile other slice, adjacent tile (Manhattan 1), 2-3, 4-7, 8-15, 16+ tiles,
  non-slice (block RAM, DSP, IO at either end).
"""
import collections
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_stats as fs

CLASSES = ["carry-cascade", "same slice", "same tile", "adjacent tile", "2-3 tiles", "4-7 tiles", "8-15 tiles",
           "16+ tiles", "non-slice"]


def owner(name, cells):
    c = name
    while c not in cells and "/" in c:
        c = c.rsplit("/", 1)[0]
    return c if c in cells else None


def load_hops(run):
    paths, cur = [], None
    for ln in open(Path(run) / "hops.txt"):
        f = ln.rstrip("\n").split("\t")
        if f[0] == "P":
            cur = {"slack": float(f[2]), "hops": []}
            paths.append(cur)
        elif f[0] == "H" and cur is not None:
            cur["hops"].append({"sink": f[1], "net": f[2], "pins": int(f[3] or 0),
                                "ps": float(f[4]) if f[4] not in ("-", "") else None, "drv": f[5] if len(f) > 5 else ""})
    return paths


def pin_kind(ty, pin):
    k = fs.cls(ty)
    p = pin.split("[")[0]
    if k == "ff":
        return "D" if p == "D" else "ctrl"
    if k == "carry":
        return {"S": "S", "DI": "DI", "CI": "CI", "CYINIT": "CI"}.get(p, p)
    if k in ("ram", "srl"):
        return "WE" if p == "WE" else "data" if p.startswith("D") else "addr"
    return ""


def pair_name(dty, sty, spin):
    d, s = fs.cls(dty), fs.cls(sty)
    k = pin_kind(sty, spin)
    return f"{d}->{s}" + (f" {k}" if k else "")


def classify(dsite, ssite, dpin, spin):
    if dpin.split("/")[-1].startswith("CO") and spin.split("/")[-1].startswith("CI"):
        return "carry-cascade"
    if not dsite or not ssite or not fs.SL.match(dsite) or not fs.SL.match(ssite):
        return "non-slice"
    if dsite == ssite:
        return "same slice"
    a, b = fs.xy(dsite), fs.xy(ssite)
    d = abs(a[0] - b[0]) + abs(a[1] - b[1])
    if d == 0:
        return "same tile"
    if d == 1:
        return "adjacent tile"
    return "2-3 tiles" if d <= 3 else "4-7 tiles" if d <= 7 else "8-15 tiles" if d <= 15 else "16+ tiles"


def site_map(occ):
    m = {}
    for c, lst in occ.items():
        for s, b in lst:
            m.setdefault(c, s)
    return m


def analyse(nl, occ, paths):
    site = site_map(occ)
    cells = nl.cells
    by_class = {k: [0, 0.0] for k in CLASSES}
    by_pair = collections.defaultdict(lambda: collections.Counter())
    by_pair_ps = collections.defaultdict(float)
    fo1 = collections.defaultdict(lambda: [0, 0, 0])
    uniq = {}
    nodelay = 0
    for p in paths:
        for h in p["hops"]:
            sc = owner(h["sink"].rsplit("/", 1)[0], cells)
            dc = owner(h["drv"].rsplit("/", 1)[0], cells) if h["drv"] else nl.drv_of.get(h["net"])
            if sc is None or dc is None:
                continue
            ps = h["ps"]
            if ps is None:
                nodelay += 1
                ps = 0.0
            cl = classify(site.get(dc), site.get(sc), h["drv"], h["sink"])
            by_class[cl][0] += 1
            by_class[cl][1] += ps
            pn = pair_name(cells[dc], cells[sc], h["sink"].rsplit("/", 1)[1])
            by_pair[pn][cl] += 1
            by_pair_ps[pn] += ps
            uniq[(h["drv"], h["sink"])] = (cl, ps, pn, h["pins"])
    for (dp, sp), (cl, ps, pn, pins) in uniq.items():
        if pins == 2 and pn in ("lut->ff D", "lut->lut", "lut->carry S", "lut->carry DI", "ff->lut"):
            fo1[pn][0] += 1
            fo1[pn][1] += cl == "same slice"
            fo1[pn][2] += cl in ("same slice", "same tile")
    uc = {k: [0, 0.0] for k in CLASSES}
    upc = collections.defaultdict(lambda: [0, 0.0])
    for cl, ps, pn, pins in uniq.values():
        uc[cl][0] += 1
        uc[cl][1] += ps
        upc[f"{pn}|{cl}"][0] += 1
        upc[f"{pn}|{cl}"][1] += ps
    return {"path_hops": by_class, "unique_hops": uc, "unique_pair_class": dict(upc), "pairs": {k: dict(v) for k, v in by_pair.items()},
            "pair_ps": dict(by_pair_ps), "fo1_critical": dict(fo1), "nodelay": nodelay, "n_paths": len(paths)}


def fo1_all(nl, occ):
    """all fanout-1 nets of the netlist between a LUT and the FF D it feeds, and LUT -> LUT: share of same slice"""
    site = site_map(occ)
    out = {}
    for pn in ("lut->ff D", "lut->lut", "ff->lut", "lut->carry S", "lut->carry DI"):
        out[pn] = [0, 0, 0]
    for n, v in nl.nets.items():
        if len(v["drv"]) != 1 or len(v["snk"]) != 1 or n in nl.const or n in nl.clock:
            continue
        dc, sc, sp = v["drv"][0][0], v["snk"][0][0], v["snk"][0][1]
        pn = pair_name(nl.cells[dc], nl.cells[sc], sp)
        if pn not in out or dc not in site or sc not in site:
            continue
        a, b = site[dc], site[sc]
        out[pn][0] += 1
        out[pn][1] += a == b
        out[pn][2] += bool(fs.SL.match(a) and fs.SL.match(b) and fs.xy(a) == fs.xy(b))
    return out


def main():
    a = sys.argv[1:]
    edf = jout = None
    while a and a[0].startswith("--"):
        if a[0] == "--edf":
            edf = a[1]
        elif a[0] == "--json":
            jout = a[1]
        a = a[2:]
    nl = fs.Netlist(edf)
    res = {}
    for spec in a:
        label, src = spec.split("=", 1)
        kind, rest = src.split(":", 1)
        if kind == "viv":
            occ, run = fs.load_viv(rest, nl.cells), rest
        else:
            s, run = rest.split(":")
            occ = fs.load_ours(s)
        r = analyse(nl, occ, load_hops(run))
        r["fo1_all"] = fo1_all(nl, occ)
        res[label] = r
    if jout:
        Path(jout).write_text(json.dumps(res, indent=1))
    labs = list(res)
    print("| class | " + " | ".join(f"{l} hops / ns" for l in labs) + " |")
    print("|---|" + "---|" * len(labs))
    for k in CLASSES:
        print(f"| {k} | " + " | ".join(f"{res[l]['path_hops'][k][0]} / {res[l]['path_hops'][k][1] / 1000:.1f}" for l in labs) + " |")
    print("| total | " + " | ".join(f"{sum(v[0] for v in res[l]['path_hops'].values())} / {sum(v[1] for v in res[l]['path_hops'].values()) / 1000:.1f}" for l in labs) + " |")
    print("\nunique hops (each driver pin -> sink pin once): n / mean ps")
    print("| class | " + " | ".join(labs) + " |")
    print("|---|" + "---|" * len(labs))
    for k in CLASSES:
        print(f"| {k} | " + " | ".join(f"{res[l]['unique_hops'][k][0]} / {res[l]['unique_hops'][k][1] / max(1, res[l]['unique_hops'][k][0]):.0f}" for l in labs) + " |")
    print("\nunique hops by pair and class: n / mean ps (classes: same slice, same tile, adjacent, 2-3, 4-7, 8+)")
    print("| pair | " + " | ".join(labs) + " |")
    print("|---|" + "---|" * len(labs))
    groups = [("same slice",), ("same tile",), ("adjacent tile",), ("2-3 tiles",), ("4-7 tiles",), ("8-15 tiles", "16+ tiles")]
    for pn in ("lut->lut", "ff->lut", "carry->lut", "lut->ff ctrl", "lut->ff D", "lut->carry S", "lut->carry DI"):
        row = []
        for l in labs:
            u = res[l]["unique_pair_class"]
            cells_ = []
            for g in groups:
                n = sum(u.get(f"{pn}|{k}", [0, 0])[0] for k in g)
                s = sum(u.get(f"{pn}|{k}", [0, 0])[1] for k in g)
                cells_.append(f"{n}:{s / n:.0f}" if n else "0")
            row.append(" ".join(cells_))
        print(f"| {pn} | " + " | ".join(row) + " |")
    pairs = sorted({p for l in labs for p in res[l]["pairs"]}, key=lambda p: -sum(sum(res[l]["pairs"].get(p, {}).values()) for l in labs))
    print("\n| pair (path hops) | " + " | ".join(f"{l}: n / same slice / same tile / ns" for l in labs) + " |")
    print("|---|" + "---|" * len(labs))
    for p in pairs[:14]:
        cells_ = []
        for l in labs:
            c = res[l]["pairs"].get(p, {})
            n = sum(c.values())
            cells_.append(f"{n} / {c.get('same slice', 0)} / {c.get('same tile', 0)} / {res[l]['pair_ps'].get(p, 0) / 1000:.1f}")
        print(f"| {p} | " + " | ".join(cells_) + " |")
    print("\n| fanout-1 net | " + " | ".join(f"{l}: on worst paths (unique) n / same slice / same tile | {l}: whole design n / same-slice share" for l in labs) + " |")
    print("|---|" + "---|" * (2 * len(labs)))
    for p in ("lut->ff D", "lut->lut", "ff->lut", "lut->carry S", "lut->carry DI"):
        row = []
        for l in labs:
            c = res[l]["fo1_critical"].get(p, [0, 0, 0])
            al = res[l]["fo1_all"][p]
            row.append(f"{c[0]} / {c[1]} / {c[2]} | {al[0]} / {al[1] / max(1, al[0]):.3f}")
        print(f"| {p} | " + " | ".join(row) + " |")
    print("\nhops without a delay value: " + ", ".join(f"{l} {res[l]['nodelay']}" for l in labs))


if __name__ == "__main__":
    main()
