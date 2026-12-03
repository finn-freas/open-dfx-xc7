"""Slice fill / packing statistics of one netlist placed by two tools (fill agent, 2026-11-15).
Measurement only. Both placements must be of the IDENTICAL netlist.edf (checked by md5 here).

usage:
  python3 flow/fill_stats.py --edf NETLIST.edf --sites SITES.txt [--period P] [--json OUT.json] LABEL=SPEC ...
  SPEC: viv:DIR      Vivado run dir (cells.txt = cell / ref / site / bel dump, paths_noicap.txt = 200 worst paths)
        ours:SRC[:RUN] exact-import source dir (place.txt, macros.txt, macros_lr.txt = our placement in Vivado names);
                     RUN = the Vivado run dir of that import (its paths_noicap.txt = the 200 worst paths of our
                     placement under Vivado's router and timer)
  SITES.txt: Vivado dump "site<TAB>site_type<TAB>tile" of every SLICEL / SLICEM site of the part (build/fill/sites.tcl)

Units: x = CLB column (SLICE_X // 2), y = row (SLICE_Y), as flow/ps_shape.py and docs/wip/hft-fanout.md.
"""
import collections
import hashlib
import json
import math
import re
import statistics
import sys
from pathlib import Path

SL = re.compile(r"SLICE_X(\d+)Y(\d+)$")
TOK = re.compile(r"\{([^}]*)\}|(\S+)")

OUT_PINS = {"O", "O5", "O6", "Q", "Q31", "CO", "G", "P", "SPO", "DPO", "PCOUT", "ACOUT", "BCOUT", "CARRYOUT",
            "CARRYCASCOUT", "MULTSIGNOUT", "PATTERNDETECT", "PATTERNBDETECT", "OVERFLOW", "UNDERFLOW", "CASCADEOUTA",
            "CASCADEOUTB", "DBITERR", "SBITERR", "ECCPARITY", "RDADDRECC", "BUSY", "CFGCLK", "CFGMCLK", "EOS",
            "TSTOUT", "LOCKED", "CLKFBOUT", "CLKFBOUTB", "CLKOUT0", "CLKOUT1", "CLKOUT2", "CLKOUT3", "CLKOUT4",
            "CLKOUT5", "CLKOUT6", "DRDY", "DO", "OQ", "TQ", "CNTVALUEOUT", "DATAOUT", "OFB", "TFB", "SHIFTOUT1",
            "SHIFTOUT2", "OUTFIFO", "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"}


def is_out(ty, pin):
    if pin in OUT_PINS:
        return True
    if ty.startswith("RAM") and (pin.startswith("DO") or pin == "O"):
        return True
    return False


def cls(ty):
    if ty.startswith("LUT"):
        return "lut"
    if ty.startswith("FD"):
        return "ff"
    if ty == "CARRY4":
        return "carry"
    if ty.startswith("MUXF"):
        return "mux"
    if ty.startswith("RAM") and not ty.startswith("RAMB"):
        return "ram"
    if ty.startswith("SRL"):
        return "srl"
    return "other"


def sexp_tokens(txt):
    i, n = 0, len(txt)
    while i < n:
        c = txt[i]
        if c in "()":
            yield c
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = txt.index('"', i + 1)
            yield txt[i:j + 1]
            i = j + 1
        else:
            j = i
            while j < n and not txt[j].isspace() and txt[j] not in '()':
                j += 1
            yield txt[i:j]
            i = j


def parse(txt):
    stack, cur = [], []
    for t in sexp_tokens(txt):
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            done = cur
            cur = stack.pop()
            cur.append(done)
        else:
            cur.append(t)
    return cur[0]


def ident(x):
    """EDIF name: plain id or (rename id "orig")"""
    if isinstance(x, list) and x and x[0] == "rename":
        return x[1], x[2].strip('"')
    return x, x


def find(lst, key):
    return [e for e in lst if isinstance(e, list) and e and e[0] == key]


def load_edif(path):
    tree = parse(Path(path).read_text())
    libs = find(tree, "library") + find(tree, "external")
    top = None
    for lib in libs:
        for c in find(lib, "cell"):
            for v in find(c, "view"):
                if find(v, "contents"):
                    top = v
    contents = find(top, "contents")[0]
    portmap = collections.defaultdict(dict)
    for lib in libs:
        for c in find(lib, "cell"):
            cname = ident(c[1])[0]
            for v in find(c, "view"):
                for itf in find(v, "interface"):
                    for p in find(itf, "port"):
                        q = p[1]
                        if isinstance(q, list) and q[0] == "array":
                            pid, orig = ident(q[1])
                            m = re.match(r"(.*)\[(\d+):(\d+)\]$", orig)
                            portmap[cname][pid] = (m.group(1), int(m.group(2)), int(m.group(3))) if m else (orig, int(q[2]) - 1, 0)
                        else:
                            pid, orig = ident(q)
                            portmap[cname][pid] = orig
    cells, idmap = {}, {}
    for inst in find(contents, "instance"):
        iid, name = ident(inst[1])
        ty = find(find(inst, "viewRef")[0], "cellRef")[0][1]
        cells[name] = ty
        idmap[iid] = name
    nets = {}
    pins = collections.defaultdict(dict)
    for net in find(contents, "net"):
        nid, nname = ident(net[1])
        js = find(net, "joined")
        refs = []
        for pr in (find(js[0], "portRef") if js else []):
            p = pr[1]
            ir = find(pr, "instanceRef")
            pm = portmap.get(cells[idmap[ir[0][1]]], {}) if ir else {}
            if isinstance(p, list) and p[0] == "member":
                a = pm.get(ident(p[1])[0])
                if isinstance(a, tuple):
                    nm, msb, lsb = a
                    bit = msb - int(p[2]) if msb >= lsb else msb + int(p[2])
                    pn, pbase = f"{nm}[{bit}]", nm
                else:
                    pn = f"{ident(p[1])[0]}[{p[2]}]"
                    pbase = ident(p[1])[0]
            else:
                pid = ident(p)[0]
                a = pm.get(pid, pid)
                pn = a if isinstance(a, str) else a[0]
                pbase = pn.split("[")[0]
            if ir:
                cn = idmap[ir[0][1]]
                refs.append((cn, pn, pbase))
                pins[cn][pn] = nname
            else:
                refs.append((None, pn, pbase))
        drv, snk = [], []
        for cn, pn, pb in refs:
            if cn is None:
                continue
            (drv if is_out(cells[cn], pb) else snk).append((cn, pb))
        nets[nname] = {"drv": drv, "snk": snk, "port": any(c is None for c, _, _ in refs)}
    return cells, nets, pins


def norm_bel(b):
    return b.split(".")[-1]


def load_viv(d, cells):
    occ = collections.defaultdict(list)
    for ln in open(Path(d) / "cells.txt"):
        f = ln.rstrip("\n").split("\t")
        if len(f) < 4 or not f[2]:
            continue
        name, ref, site, bel = f[0], f[1], f[2], norm_bel(f[3])
        if name in cells:
            if cells[name] in ("RAM32M", "RAM64M", "RAM64X1S", "RAM256X1S", "RAM32X1D", "RAM64X1D", "RAM128X1D"):
                continue
            occ[name].append((site, bel))
        else:
            par = name.rsplit("/", 1)[0]
            if par in cells:
                occ[par].append((site, bel))
    return occ


def load_ours(src):
    occ = collections.defaultdict(list)
    src = Path(src)
    for fn in ("place.txt", "macros.txt", "macros_lr.txt"):
        p = src / fn
        if not p.exists():
            continue
        for ln in open(p):
            toks = [a or b for a, b in TOK.findall(ln)]
            if not toks:
                continue
            name = toks[0]
            if fn == "place.txt":
                site, _, bel = toks[1].partition("/")
                occ[name].append((site, bel))
            else:
                for k in range(1, len(toks) - 1, 2):
                    site, _, bel = toks[k + 1].partition("/")
                    occ[name].append((site, bel))
    return occ


def load_paths(d):
    p = Path(d) / "paths_noicap.txt"
    out = []
    if not p.exists():
        return out
    for ln in open(p):
        f = ln.rstrip("\n").split("\t")
        if len(f) < 4:
            continue
        out.append({"slack": float(f[0]), "net": float(f[1]), "logic": float(f[2]), "pins": f[3].split(" ")})
    return out


def path_cells(path, cells):
    seq = []
    for pn in path["pins"]:
        c = pn.rsplit("/", 1)[0]
        while c not in cells and "/" in c:
            c = c.rsplit("/", 1)[0]
        if c in cells and (not seq or seq[-1] != c):
            seq.append(c)
    return seq


class Netlist:
    def __init__(self, edf):
        self.cells, self.nets, self.pins = load_edif(edf)
        self.const = {n for n, v in self.nets.items() if any(self.cells[c] in ("GND", "VCC") for c, _ in v["drv"])}
        self.clock = set()
        for c, ty in self.cells.items():
            for p, n in self.pins[c].items():
                if (ty.startswith("FD") and p == "C") or p in ("WCLK", "CLK") and cls(ty) in ("ram", "srl"):
                    self.clock.add(n)
        for n, v in self.nets.items():
            if any(self.cells[c].startswith("BUFG") for c, _ in v["drv"]):
                self.clock.add(n)
        self.cs = {}
        for c, ty in self.cells.items():
            if not ty.startswith("FD"):
                continue
            pp = self.pins[c]
            sr = pp.get("R") or pp.get("S") or pp.get("CLR") or pp.get("PRE")
            ce = pp.get("CE")
            self.cs[c] = (pp.get("C"), "1" if ce in self.const or ce is None else ce,
                          "0" if sr in self.const or sr is None else sr, "async" if ty in ("FDCE", "FDPE") else "sync")
        self.drv_of = {}
        for n, v in self.nets.items():
            for c, _ in v["drv"]:
                self.drv_of.setdefault(n, c)
        self.lut_in = {}
        for c, ty in self.cells.items():
            if ty.startswith("LUT"):
                self.lut_in[c] = {n for p, n in self.pins[c].items() if p.startswith("I") and n not in self.const}
        self.ff_d_drv = {c: self.drv_of.get(self.pins[c].get("D")) for c in self.cs}

    def signal_nets(self, c):
        return {n for n in self.pins[c].values() if n not in self.const and n not in self.clock}

    def data_nets(self, c):
        ty = self.cells[c]
        out = set()
        for p, n in self.pins[c].items():
            if n in self.const or n in self.clock:
                continue
            if ty.startswith("FD") and p in ("CE", "R", "S", "CLR", "PRE"):
                continue
            if cls(ty) in ("ram", "srl") and p in ("WE", "CE"):
                continue
            out.add(n)
        return out


LET = "ABCD"


def xy(site):
    m = SL.match(site)
    return (int(m.group(1)) // 2, int(m.group(2))) if m else None


def pctl(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


def analyse(nl, occ, sites, paths_own, paths_other, all_paths=None):
    cells = nl.cells
    slices = collections.defaultdict(lambda: collections.defaultdict(set))
    pos, site_of = {}, {}
    missing = [c for c, ty in cells.items() if cls(ty) in ("lut", "ff", "carry", "mux", "ram", "srl") and c not in occ]
    for c, lst in occ.items():
        if c not in cells:
            continue
        for site, bel in lst:
            if SL.match(site):
                slices[site][bel].add(c)
                pos[c] = xy(site)
                site_of[c] = site
    res = {"missing_cells": len(missing)}
    H = {k: {"letters": [0] * 5, "pairs": [0] * 5, "ffs": [0] * 9, "n": 0} for k in ("logic", "carry", "lutram", "all")}
    holes = collections.Counter()
    rel = {"n2": 0, "share_any": 0, "share_data": 0, "nets": [], "internal": []}
    ffonly = 0
    tiles_used = collections.Counter()
    for site, bels in slices.items():
        kinds = {cls(cells[c]) for b in bels.values() for c in b}
        lutbel = {b: cs for b, cs in bels.items() if re.match(r"[A-D][56]LUT$", b)}
        lutram = any(cls(cells[c]) in ("ram", "srl") for cs in lutbel.values() for c in cs)
        carry = "CARRY4" in bels
        k = "lutram" if lutram else "carry" if carry else "logic"
        letters = sum(1 for L in LET if f"{L}6LUT" in bels or f"{L}5LUT" in bels)
        pairs = sum(1 for L in LET if f"{L}6LUT" in bels and f"{L}5LUT" in bels)
        ffcells = sorted({c for b, cs in bels.items() if re.match(r"[A-D]5?FF$", b) for c in cs})
        nff = len(ffcells)
        for kk in (k, "all"):
            H[kk]["letters"][letters] += 1
            H[kk]["pairs"][pairs] += 1
            H[kk]["ffs"][min(nff, 8)] += 1
            H[kk]["n"] += 1
        tiles_used[xy(site)] += 1
        if letters == 0:
            ffonly += 1
        lh, fh = 4 - letters, 8 - nff
        here = {c for cs in bels.values() for c in cs}
        if lh:
            if lutram:
                holes["lut:lutram"] += lh
            elif carry:
                holes["lut:carry"] += lh
            elif letters == 0:
                holes["lut:ff-only slice"] += lh
            else:
                holes["lut:no visible reason"] += lh
        singles = []
        for L in LET:
            occl = [c for b in (f"{L}6LUT", f"{L}5LUT") for c in bels.get(b, ()) if cls(cells[c]) == "lut"]
            if len(occl) == 1 and not (f"{L}6LUT" in bels and f"{L}5LUT" in bels):
                c = occl[0]
                if int(cells[c][3:] or 6) <= 5:
                    singles.append(nl.lut_in.get(c, set()))
        used = [False] * len(singles)
        freeable = 0
        for i in range(len(singles)):
            if used[i]:
                continue
            for j in range(i + 1, len(singles)):
                if not used[j] and len(singles[i] | singles[j]) <= 5:
                    used[i] = used[j] = True
                    freeable += 1
                    break
        holes["lut:unpaired (freeable letters)"] += freeable
        if fh:
            cs_here = {nl.cs[c] for c in ffcells}
            partners = set()
            for c in here:
                if cls(cells[c]) in ("lut", "carry", "mux"):
                    for p, n in nl.pins[c].items():
                        if is_out(cells[c], p.split("[")[0]):
                            for sc, sp in nl.nets[n]["snk"]:
                                if sp == "D" and sc in nl.cs and site_of.get(sc) != site:
                                    partners.add(sc)
            cs_conf = [p for p in partners if cs_here and nl.cs[p] not in cs_here]
            if cs_conf:
                holes["ff:control-set conflict"] += fh
            elif lutram:
                holes["ff:lutram"] += fh
            elif carry:
                holes["ff:carry"] += fh
            elif partners:
                holes["ff:partner FF elsewhere, same control set (no visible reason)"] += fh
            elif not any(cls(cells[c]) in ("lut", "carry", "mux") for c in here):
                holes["ff:ff-only slice, no visible reason"] += fh
            else:
                holes["ff:no FF fed from this slice"] += fh
        cl = sorted(here)
        if len(cl) >= 2:
            rel["n2"] += 1
            cnt_any, cnt_data = collections.Counter(), collections.Counter()
            for c in cl:
                for n in nl.signal_nets(c):
                    cnt_any[n] += 1
                for n in nl.data_nets(c):
                    cnt_data[n] += 1
            if any(v >= 2 for v in cnt_any.values()):
                rel["share_any"] += 1
            if any(v >= 2 for v in cnt_data.values()):
                rel["share_data"] += 1
        sn = set()
        for c in cl:
            sn |= nl.signal_nets(c)
        rel["nets"].append(len(sn))
        rel["internal"].append(sum(1 for n in sn if nl.drv_of.get(n) in here and any(sc in here for sc, _ in nl.nets[n]["snk"])))
    res["hist"] = H
    res["holes"] = dict(holes)
    res["slices"] = len(slices)
    res["ffonly_slices"] = ffonly
    res["tiles"] = len(tiles_used)
    res["tiles_both"] = sum(1 for v in tiles_used.values() if v == 2)
    res["rel"] = {"slices_ge2": rel["n2"], "share_any": rel["share_any"], "share_data": rel["share_data"],
                  "nets_mean": statistics.mean(rel["nets"]), "internal_mean": statistics.mean(rel["internal"])}
    pts = [pos[c] for c in pos if cls(cells[c]) in ("lut", "ff", "carry", "mux", "ram", "srl")]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = pctl(xs, .02), pctl(xs, .98), pctl(ys, .02), pctl(ys, .98)
    inbox = [s for s in sites if x0 <= sites[s][0] <= x1 and y0 <= sites[s][1] <= y1]
    used_in = sum(1 for s in inbox if s in slices)
    tiles_in = {sites[s] for s in inbox}
    res["region"] = {"box": f"{x0}-{x1} x {y0}-{y1}", "w": x1 - x0 + 1, "h": y1 - y0 + 1,
                     "slice_sites_in_box": len(inbox), "used_in_box": used_in,
                     "fill_sites": used_in / max(1, len(inbox)),
                     "fill_tiles": sum(1 for t in tiles_in if tiles_used.get(t)) / max(1, len(tiles_in)),
                     "sdx": statistics.pstdev(xs), "sdy": statistics.pstdev(ys)}
    def density(paths, R=2):
        d, lf = [], []
        for p in paths:
            for c in path_cells(p, cells):
                if c not in pos:
                    continue
                cx, cy = pos[c]
                win = [s for s in sites_by_tile_window(sites, cx, cy, R)]
                if not win:
                    continue
                u = [s for s in win if s in slices]
                d.append(len(u) / len(win))
                lf.append(statistics.mean(sum(1 for L in LET if f"{L}6LUT" in slices[s] or f"{L}5LUT" in slices[s]) for s in u) if u else 0)
        return (statistics.mean(d) if d else float("nan"), statistics.mean(lf) if lf else float("nan"))
    res["local_density_own"] = density(paths_own)
    def pathc(paths):
        dc, hop, bb = [], [], []
        for p in paths:
            pc = [pos[c] for c in path_cells(p, cells) if c in pos]
            if len(pc) < 2:
                continue
            mx, my = statistics.mean(q[0] for q in pc), statistics.mean(q[1] for q in pc)
            dc.append(statistics.mean(abs(q[0] - mx) + abs(q[1] - my) for q in pc))
            hop.append(sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pc, pc[1:])))
            bb.append((max(q[0] for q in pc) - min(q[0] for q in pc)) + (max(q[1] for q in pc) - min(q[1] for q in pc)))
        return {"n": len(dc), "dist_centroid": statistics.mean(dc) if dc else float("nan"),
                "hop_sum": statistics.mean(hop) if hop else float("nan"),
                "hop_p90": pctl(hop, .9) if hop else float("nan"), "hop_max": max(hop) if hop else float("nan"),
                "hpwl": statistics.mean(bb) if bb else float("nan")}
    res["paths_own"] = pathc(paths_own)
    res["paths_other"] = pathc(paths_other)
    res["paths_cross"] = {k: pathc(v) for k, v in (all_paths or {}).items()}
    res["paths_own_meta"] = {"n": len(paths_own), "net_ns": statistics.mean(p["net"] for p in paths_own) if paths_own else None,
                             "logic_ns": statistics.mean(p["logic"] for p in paths_own) if paths_own else None,
                             "wns": min((p["slack"] for p in paths_own), default=None)}
    res["_pos"] = pos
    return res


_win_cache = {}


def sites_by_tile_window(sites, cx, cy, R):
    key = (cx, cy, R)
    if key not in _win_cache:
        if "_bytile" not in _win_cache:
            bt = collections.defaultdict(list)
            for s, t in sites.items():
                bt[t].append(s)
            _win_cache["_bytile"] = bt
        bt = _win_cache["_bytile"]
        _win_cache[key] = [s for dx in range(-R, R + 1) for dy in range(-R, R + 1) for s in bt.get((cx + dx, cy + dy), ())]
    return _win_cache[key]


def net_spread(nl, pos, netset):
    """mean Manhattan distance of a net's loads to their centroid (loads = sink pin occurrences, ps_shape style)"""
    out = {}
    for n in netset:
        pts = [pos[c] for c, _ in nl.nets[n]["snk"] if c in pos]
        if len(pts) < 2:
            continue
        cx, cy = statistics.mean(p[0] for p in pts), statistics.mean(p[1] for p in pts)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        d = nl.drv_of.get(n)
        out[n] = {"spread": statistics.mean(abs(p[0] - cx) + abs(p[1] - cy) for p in pts),
                  "bbox": (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1),
                  "drv_c": (abs(pos[d][0] - cx) + abs(pos[d][1] - cy)) if d in pos else None, "fo": len(nl.nets[n]["snk"])}
    return out


def main():
    a = sys.argv[1:]
    edf = sites_f = jout = None
    while a and a[0].startswith("--"):
        if a[0] == "--edf":
            edf = a[1]
        elif a[0] == "--sites":
            sites_f = a[1]
        elif a[0] == "--json":
            jout = a[1]
        a = a[2:]
    nl = Netlist(edf)
    md5 = hashlib.md5(Path(edf).read_bytes()).hexdigest()
    sites = {}
    stype = {}
    for ln in open(sites_f):
        f = ln.split()
        if len(f) >= 2 and SL.match(f[0]):
            sites[f[0]] = xy(f[0])
            stype[f[0]] = f[1]
    runs = {}
    for spec in a:
        label, src = spec.split("=", 1)
        kind, rest = src.split(":", 1)
        if kind == "viv":
            occ, paths, edfr = load_viv(rest, nl.cells), load_paths(rest), Path(rest)
            src_edf = next(iter(sorted(Path(rest).glob("*.edf"))), None)
        else:
            parts = rest.split(":")
            occ = load_ours(parts[0])
            paths = load_paths(parts[1]) if len(parts) > 1 else []
            src_edf = Path(parts[0]) / "netlist.edf"
        same = src_edf is not None and hashlib.md5(src_edf.read_bytes()).hexdigest() == md5
        runs[label] = (occ, paths, same, str(src_edf))
    viv_labels = [l for l, s in zip(runs, a) if s.split("=", 1)[1].startswith("viv:")]
    ref_paths = runs[viv_labels[0]][1] if viv_labels else []
    out = {"edf": edf, "md5": md5, "netlist": netlist_summary(nl), "runs": {}}
    results = {}
    for label, (occ, paths, same, src_edf) in runs.items():
        r = analyse(nl, occ, sites, paths, ref_paths, {l: v[1] for l, v in runs.items()})
        r["netlist_identical"] = same
        r["netlist_file"] = src_edf
        r["slicem_used"] = sum(1 for s in set(site for c in occ for site, _ in occ[c]) if stype.get(s) == "SLICEM")
        results[label] = r
    wide = {n for n, v in nl.nets.items() if len(v["snk"]) >= 90 and nl.drv_of.get(n) and nl.cells[nl.drv_of[n]].startswith("LUT")}
    pathnets = set()
    for label, (occ, paths, same, src_edf) in runs.items():
        for p in paths:
            for pn in p["pins"]:
                c, pin = pn.rsplit("/", 1)
                c0 = c
                while c0 not in nl.cells and "/" in c0:
                    c0 = c0.rsplit("/", 1)[0]
                if c0 in nl.cells:
                    pb = pin.split("[")[0]
                    if is_out(nl.cells[c0], pb):
                        n = nl.pins[c0].get(pin) or nl.pins[c0].get(pb)
                        if n and n not in nl.clock and n not in nl.const:
                            pathnets.add(n)
    hot = {n for n in pathnets if len(nl.nets[n]["snk"]) >= 8}
    for label, r in results.items():
        pos = r.pop("_pos")
        ws = net_spread(nl, pos, wide)
        hs = net_spread(nl, pos, hot)
        r["wide"] = {"n": len(ws), "spread": statistics.mean(v["spread"] for v in ws.values()) if ws else None,
                     "bbox": (statistics.mean(v["bbox"][0] for v in ws.values()), statistics.mean(v["bbox"][1] for v in ws.values())) if ws else None,
                     "drv_c": statistics.mean(v["drv_c"] for v in ws.values() if v["drv_c"] is not None) if ws else None}
        r["hot"] = {"n": len(hs), "spread": statistics.mean(v["spread"] for v in hs.values()) if hs else None,
                    "spread_fo_weighted": (sum(v["spread"] * v["fo"] for v in hs.values()) / sum(v["fo"] for v in hs.values())) if hs else None,
                    "drv_c": statistics.mean(v["drv_c"] for v in hs.values() if v["drv_c"] is not None) if hs else None}
        out["runs"][label] = r
    if jout:
        Path(jout).write_text(json.dumps(out, indent=1, default=str))
    report(out)


def netlist_summary(nl):
    c = collections.Counter(cls(t) for t in nl.cells.values())
    lut6 = sum(1 for t in nl.cells.values() if t == "LUT6")
    small = sum(1 for t in nl.cells.values() if t.startswith("LUT") and t != "LUT6")
    ram_pos = 0
    for t in nl.cells.values():
        ram_pos += {"RAM32M": 4, "RAM64M": 4, "RAM64X1S": 1, "RAM256X1S": 4, "RAM32X1S": 1, "RAM64X1D": 2,
                    "RAM32X1D": 1, "SRL16E": 1, "SRLC32E": 1, "RAM128X1D": 4}.get(t, 0)
    csn = collections.Counter(nl.cs.values())
    return {"lut": c["lut"], "lut6": lut6, "lut_le5": small, "ff": c["ff"], "carry": c["carry"], "mux": c["mux"],
            "ram_cells": c["ram"] + c["srl"], "ram_positions": ram_pos, "control_sets": len(csn),
            "min_slices": {"lut_nopair": math.ceil((c["lut"] + ram_pos) / 4),
                           "lut_pair_bound": math.ceil((lut6 + math.ceil(small / 2) + ram_pos) / 4),
                           "ff": math.ceil(c["ff"] / 8),
                           "control_set": sum(math.ceil(v / 8) for v in csn.values()),
                           "carry": c["carry"]},
            "cs_sizes": sorted(csn.values(), reverse=True)[:12]}


def report(out):
    ns = out["netlist"]
    print(f"netlist {out['edf']} md5 {out['md5'][:12]}: {ns}")
    runs = out["runs"]
    print("\n| run | identical netlist | slices | min LUT (no pair / pair bound) | min FF | min CS | carry | ff-only slices | tiles (both slices) | SLICEM used | missing |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    m = ns["min_slices"]
    for l, r in runs.items():
        print(f"| {l} | {r['netlist_identical']} | {r['slices']} | {m['lut_nopair']} / {m['lut_pair_bound']} | {m['ff']} | {m['control_set']} | {m['carry']} | {r['ffonly_slices']} | {r['tiles']} ({r['tiles_both']}) | {r['slicem_used']} | {r['missing_cells']} |")
    for k in ("all", "logic", "carry", "lutram"):
        print(f"\n{k} slices: LUT letters used 0..4 | pairs (5+6 LUT) 0..4 | FFs 0..8")
        for l, r in runs.items():
            h = r["hist"][k]
            n = max(1, h["n"])
            ml = sum(i * v for i, v in enumerate(h["letters"])) / n
            mf = sum(i * v for i, v in enumerate(h["ffs"])) / n
            mp = sum(i * v for i, v in enumerate(h["pairs"])) / n
            print(f"  {l:10s} n={h['n']:5d} letters {h['letters']} (mean {ml:.2f}) pairs {h['pairs']} (mean {mp:.2f}) ffs {h['ffs']} (mean {mf:.2f})")
    keys = sorted({k for r in runs.values() for k in r["holes"]})
    print("\n| cause | " + " | ".join(runs) + " |")
    print("|---|" + "---|" * len(runs))
    for k in keys:
        print(f"| {k} | " + " | ".join(str(r["holes"].get(k, 0)) for r in runs.values()) + " |")
    print("\n| run | slices >= 2 cells | share any signal net | share a data net | distinct signal nets / slice | nets driven and loaded inside |")
    print("|---|---|---|---|---|---|")
    for l, r in runs.items():
        q = r["rel"]
        print(f"| {l} | {q['slices_ge2']} | {q['share_any'] / max(1, q['slices_ge2']):.3f} | {q['share_data'] / max(1, q['slices_ge2']):.3f} | {q['nets_mean']:.2f} | {q['internal_mean']:.2f} |")
    print("\n| run | wide LUT nets >=90 (n): spread / bbox / drv->c | hot path nets fo>=8 (n): spread / fo-weighted / drv->c | own 200 paths: cell->centroid / hop sum / hpwl | Vivado's 200 paths on this placement | route / logic ns, WNS |")
    print("|---|---|---|---|---|---|")
    for l, r in runs.items():
        w, h, po, pv, pm = r["wide"], r["hot"], r["paths_own"], r["paths_other"], r["paths_own_meta"]
        f = lambda v: "-" if v is None else f"{v:.2f}"
        print(f"| {l} | ({w['n']}) {f(w['spread'])} / {('%.1fx%.1f' % w['bbox']) if w['bbox'] else '-'} / {f(w['drv_c'])} | ({h['n']}) {f(h['spread'])} / {f(h['spread_fo_weighted'])} / {f(h['drv_c'])} | "
              f"{f(po['dist_centroid'])} / {f(po['hop_sum'])} / {f(po['hpwl'])} | {f(pv['dist_centroid'])} / {f(pv['hop_sum'])} / {f(pv['hpwl'])} | {f(pm['net_ns'])} / {f(pm['logic_ns'])}, {f(pm['wns'])} |")
    labs = list(runs)
    print("\nworst-path compactness across placements: each row = a placement, each column = whose 200 worst paths "
          "(cells of that path set located in this placement); hop sum mean / p90 / max, tiles")
    print("| placement | " + " | ".join(f"paths of {l}" for l in labs) + " |")
    print("|---|" + "---|" * len(labs))
    for l, r in runs.items():
        print(f"| {l} | " + " | ".join("%.1f / %d / %d" % (r['paths_cross'][k]['hop_sum'], r['paths_cross'][k]['hop_p90'], r['paths_cross'][k]['hop_max'])
                                      if r['paths_cross'].get(k, {}).get('n') else "-" for k in labs) + " |")
    print("\n| run | box (cols x rows, 2-98 %) | w x h | slice sites in box | used | site fill | tile fill | sd x / sd y | local density around own worst-path cells (+-2 tiles): used slice share / LUT letters per used slice |")
    print("|---|---|---|---|---|---|---|---|---|")
    for l, r in runs.items():
        g = r["region"]
        d = r["local_density_own"]
        print(f"| {l} | {g['box']} | {g['w']} x {g['h']} | {g['slice_sites_in_box']} | {g['used_in_box']} | {g['fill_sites']:.3f} | {g['fill_tiles']:.3f} | {g['sdx']:.1f} / {g['sdy']:.1f} | {d[0]:.3f} / {d[1]:.2f} |")


if __name__ == "__main__":
    main()
