"""Exact-import hybrids of our placement (N, a flow/exact_src.py source) and the placement Vivado made of the same
netlist (V, cells.txt of the vref run), for the Vivado timer (vivado/build_rte.tcl "fixed" mode, empty routes).

  pk_mix.py DESIGN SEED [--variant ua_dxy] [--tags ...]

Sources written to designs/exact/<design>_p5_pk<tag>_s<seed>_exact (seed 0 = seed-independent):
  vown   s0 : V re-imported (control; no pin locks)
  nfree     : N sites and bels, no LUT pin locks (the Vivado router picks the LUT pins)
  nloc      : N sites; slice LUT/FF cells get LOC only (loc.txt), so Vivado picks bels and LUT pins
  vpins     : V sites and bels + the LUT pin locks of N where they are legal on the bels of V (else dropped, counted)
  vpNg      : the slices of V (contents + bels), each moved to the mean position its cells have in N, nearest free
              slice; block RAM / DSP sites from N; no pin locks ("Vivado packing, our positions")
  vpSg      : as vpNg, but the positions are our global placer's solver positions before legalisation
              (build/pk/gp/<design>_s<seed>.txt, written by `-o gp-dump` of build/nextpnr-build/pack)
  npN2g     : control for the crossover: the slices of N at the positions of our next seed (equal quality)
  npVg      : the slices of N (contents + bels + pin locks) at the positions of V; RAM / DSP from V
Carry chains move as one column piece (the legaliser of flow/dpl_mix.py). BUFG / ICAP keep the pack source sites.
"""
import argparse
import json
import re
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dpl_metrics

ROOT = Path(__file__).resolve().parent.parent
VW = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado")
CONFIG = {
    "src": VW / "designs" / "exact",
    "out": VW / "build" / "exact",
    "sites": VW / "build" / "dpl_xtime2" / "sites.txt",
    "skip_refs": {"IBUF", "OBUF", "GND", "VCC", "RAM32M", "RAM64M", "RAM32X1D", "RAM64X1D"},
    "lutram_refs": {"RAMD32", "RAMS32", "RAMD64E", "RAMS64E"},
    "m_refs": re.compile(r"^(RAMD|RAMS|SRL)"),
    "hard_prefix": ("RAMB", "DSP48"),
    "tags": ["nfree", "nloc", "vpins", "vpNg", "npVg"],
}
SITE_RE = re.compile(r"^SLICE_X(\d+)Y(\d+)$")
TOK = re.compile(r"\{([^}]*)\}|(\S+)")


def toks(line):
    return [a or b for a, b in TOK.findall(line)]


def read_n(d):
    """-> {cell: (site, bel or None)}, lockpins {cell: str}; macro sub-cells are named macro/sub."""
    place = {}
    for ln in (d / "place.txt").read_text().splitlines():
        t = toks(ln)
        if len(t) == 2:
            s, _, b = t[1].partition("/")
            place[t[0]] = (s, b or None)
    for ln in (d / "macros.txt").read_text().splitlines():
        t = toks(ln)
        for sub, loc in zip(t[1::2], t[2::2]):
            s, _, b = loc.partition("/")
            place[f"{t[0]}/{sub}"] = (s, b)
    locks = {}
    for ln in (d / "lockpins.txt").read_text().splitlines():
        t = toks(ln)
        if len(t) == 2:
            locks[t[0]] = t[1]
    return place, locks


def read_v(fn):
    place, refs = {}, {}
    for ln in Path(fn).read_text().splitlines():
        p = ln.rstrip("\n").split("\t")
        if len(p) < 4:
            continue
        n, ref, site, bel = p[:4]
        n = n.replace("\\\\", "\\")
        refs[n] = ref
        if not site or ref in CONFIG["skip_refs"]:
            continue
        place[n] = (site, None if ref.startswith("BUFG") else bel.split(".")[-1])
    return place, refs


def load_sites():
    out = {}
    for ln in CONFIG["sites"].read_text().splitlines():
        p = ln.split("\t")
        if len(p) >= 2 and p[1] in ("SLICEL", "SLICEM"):
            out[p[0]] = p[1]
    return out


def slices_of(place):
    sl = defaultdict(list)
    for c, (s, _) in place.items():
        if s.startswith("SLICE_"):
            sl[s].append(c)
    return sl


def chains_of(place, nl, slices):
    """Groups of slices that must move together: carry chains (netlist CO[3] -> CI) as column runs."""
    site_next = {}
    for n, c in nl.cells.items():
        if c["type"] != "CARRY4" or n not in place:
            continue
        co = c["connections"].get("CO[3]") or c["connections"].get("CO", [None] * 4)[3:]
        if co and co[0] is not None and not isinstance(co[0], str):
            for s, p in nl.sinks.get(co[0], []):
                if p == "CI" and s in place and nl.cells[s]["type"] == "CARRY4":
                    site_next[place[n][0]] = place[s][0]
    heads = set(site_next) - set(site_next.values())
    groups, used = [], set()
    for h in sorted(heads):
        g = [h]
        while g[-1] in site_next:
            g.append(site_next[g[-1]])
        xs = {SITE_RE.match(s).group(1) for s in g}
        ys = [int(SITE_RE.match(s).group(2)) for s in g]
        if len(xs) == 1 and ys == list(range(ys[0], ys[0] + len(ys))):
            groups.append(g)
            used.update(g)
        else:
            print("  chain not a column run, moved slice by slice:", g[:3], len(g))
    for s in slices:
        if s not in used:
            groups.append([s])
    return groups, len(used)


def read_gp(fn, names):
    """Solver positions before legalisation (-o gp-dump of build/nextpnr-build/pack), tilegrid coordinates, cell
    centre at +0.5; nextpnr cell names mapped to the exported names."""
    out = {}
    for ln in Path(fn).read_text().splitlines():
        p = ln.split("\t")
        if len(p) >= 4:
            out[names.get(p[0], p[0])] = (float(p[2]) - 0.5, float(p[3]) - 0.5)
    return out


def cross(pack, glob, refs, nl, sites, gpos=None):
    grid = dpl_metrics.grid()
    slices = slices_of(pack)
    groups, nchain = chains_of(pack, nl, slices)
    if gpos is None:
        gpos = {c: grid[s] for c, (s, _) in glob.items() if s in grid}
    by_col = defaultdict(dict)
    for s in sites:
        m = SITE_RE.match(s)
        by_col[int(m.group(1))][int(m.group(2))] = s
    free = set(sites)
    out, disp = {}, []
    for c, v in pack.items():
        if not v[0].startswith("SLICE_"):
            out[c] = glob[c] if (v[0].startswith(CONFIG["hard_prefix"]) and c in glob) else v

    def target(group):
        pts = [gpos[c] for s in group for c in slices[s] if c in gpos]
        if not pts:
            pts = [grid[s] for s in group]
        return statistics.mean(p[0] for p in pts), statistics.mean(p[1] for p in pts)

    def needs_m(group):
        return any(CONFIG["m_refs"].match(refs.get(c, "")) for s in group for c in slices[s])

    lost = 0
    for g in sorted(groups, key=lambda g: (-len(g), -sum(len(slices[s]) for s in g), g[0])):
        tx, ty = target(g)
        gx0, gy0 = grid[g[0]]
        cgx = statistics.mean(grid[s][0] for s in g) - gx0
        cgy = statistics.mean(grid[s][1] for s in g) - gy0
        need_m = needs_m(g)
        best, bd = None, None
        for col, ys in by_col.items():
            for y0, s0 in ys.items():
                cand = [ys.get(y0 + k) for k in range(len(g))]
                if any(c is None or c not in free for c in cand):
                    continue
                if need_m and any(sites[c] != "SLICEM" for c in cand):
                    continue
                gx, gy = grid[s0]
                d = abs(gx + cgx - tx) + abs(gy + cgy - ty)
                if bd is None or d < bd:
                    best, bd = cand, d
        if best is None:
            lost += len(g)
            continue
        disp.append(bd)
        for src, dst in zip(g, best):
            free.discard(dst)
            for c in slices[src]:
                out[c] = (dst, pack[c][1])
    info = {"slices": len(slices), "chain_slices": nchain, "unplaced_slices": lost,
            "disp_mean": round(statistics.mean(disp), 2), "disp_max": round(max(disp), 1),
            "disp_gt4": sum(1 for d in disp if d > 4)}
    return out, info


def legal_locks(vplace, nplace, nlocks):
    """Pin locks of N that can hold on the bels of V: no A6 on a 5LUT bel; a LUT sharing its letter in V keeps its
    locks only if it shares the letter with the same partner in N."""
    def partner(place):
        by = defaultdict(list)
        for c, (s, b) in place.items():
            if b and b.endswith("LUT") and len(b) == 5:
                by[(s, b[0])].append(c)
        return {c: frozenset(v) for v in by.values() for c in v}
    pv, pn = partner(vplace), partner(nplace)
    keep, drop = {}, Counter()
    for c, lp in nlocks.items():
        if c not in vplace:
            drop["not_placed"] += 1
        elif vplace[c][1] and vplace[c][1][1] == "5" and ":A6" in lp:
            drop["a6_on_5lut"] += 1
        elif len(pv.get(c, ())) > 1 and pv[c] != pn.get(c):
            drop["shared_letter"] += 1
        else:
            keep[c] = lp
    return keep, dict(drop)


def write_src(name, base, place, locks, refs, info, loc_only=False):
    d = CONFIG["src"] / name
    if (CONFIG["out"] / name / "status.txt").exists():
        print("  exists (timed already), not rewritten:", name)
        return
    d.mkdir(parents=True, exist_ok=True)
    for f in ("netlist.edf", "top.txt", "constraints.xdc"):
        shutil.copy(base / f, d / f)
    (d / "mode.txt").write_text("fixed\n")
    (d / "routes.txt").write_text("")
    (d / "const_routes.txt").write_text("")
    (d / "dump.flag").write_text("")
    rows, locs, mac = [], [], defaultdict(list)
    for c, (s, b) in place.items():
        if refs.get(c) in CONFIG["lutram_refs"] and "/" in c:
            m, sub = c.rsplit("/", 1)
            mac[m].append(f"{{{sub}}} {s}/{b}")
        elif loc_only and s.startswith("SLICE_") and b and (b.endswith("LUT") or b.endswith("FF")):
            locs.append(f"{{{c}}} {s}\n")
        else:
            rows.append(f"{{{c}}} {s}/{b}\n" if b else f"{{{c}}} {s}\n")
    (d / "place.txt").write_text("".join(rows))
    (d / "loc.txt").write_text("".join(locs))
    (d / "macros.txt").write_text("".join(f"{{{m}}} " + " ".join(v) + "\n" for m, v in mac.items()))
    (d / "lockpins.txt").write_text("".join(f"{{{c}}} {{{lp}}}\n" for c, lp in locks.items()))
    info = dict(info, place=len(rows), loc=len(locs), macros=len(mac), lockpins=len(locks))
    (d / "pk_info.json").write_text(json.dumps(info) + "\n")
    print(" ", name, info)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("seed", type=int)
    ap.add_argument("--variant", default="ua_dxy")
    ap.add_argument("--tags", nargs="*", default=CONFIG["tags"])
    ap.add_argument("--prefix", default="pk")
    a = ap.parse_args()
    dq = "_dq" if a.design == "rv_mul" else ""
    nname = f"{a.design}_p5_{a.variant}{dq}_s{a.seed}_exact"
    vname = f"{a.design}_p5_vref{dq}_exact"
    base = CONFIG["src"] / nname
    N, nlocks = read_n(base)
    V, refs = read_v(CONFIG["out"] / vname / "cells.txt")
    print(f"{nname}: N {len(N)} cells, V {len(V)} cells, only N {len(set(N) - set(V))}, only V {len(set(V) - set(N))}")
    for c in sorted(set(V) - set(N))[:5]:
        print("   only V:", c, refs.get(c), V[c])
    for c in sorted(set(N) - set(V))[:5]:
        print("   only N:", c, refs.get(c), N[c])
    nl = dpl_metrics.Netlist(base / "netlist.json")

    def out(tag, s=a.seed):
        return f"{a.design}_p5_{a.prefix}{tag}_s{s}_exact"

    sites = load_sites()
    for tag in a.tags:
        if tag == "vown":
            write_src(out(tag, 0), base, V, {}, refs, {"from": vname})
        elif tag == "nfree":
            write_src(out(tag), base, N, {}, refs, {"from": nname})
        elif tag == "nloc":
            write_src(out(tag), base, N, {}, refs, {"from": nname}, loc_only=True)
        elif tag == "vpins":
            keep, drop = legal_locks(V, N, nlocks)
            write_src(out(tag), base, V, keep, refs, {"from": vname, "locks_dropped": drop})
        elif tag == "vpNg":
            p, info = cross(V, N, refs, nl, sites)
            write_src(out(tag), base, p, {}, refs, info)
        elif tag == "vpSg":
            gp = ROOT / "build" / "pk" / "gp" / f"{a.design}_s{a.seed}.txt"
            names = json.loads((base / "names.json").read_text())
            p, info = cross(V, N, refs, nl, sites, read_gp(gp, names))
            write_src(out(tag), base, p, {}, refs, info)
        elif tag == "npN2g":
            s2 = a.seed % 3 + 1
            N2, _ = read_n(CONFIG["src"] / f"{a.design}_p5_{a.variant}{dq}_s{s2}_exact")
            p, info = cross(N, N2, refs, nl, sites)
            write_src(out(tag), base, p, nlocks, refs, dict(info, glob_seed=s2))
        elif tag == "npVg":
            p, info = cross(N, V, refs, nl, sites)
            write_src(out(tag), base, p, nlocks, refs, info)
        else:
            print("unknown tag", tag)


if __name__ == "__main__":
    main()
