"""Source of a faithful full import (vivado/full_import.tcl): the xroute export of an exact import (placement, LUT
pins, every net's interconnect pips) plus the SITE routing nextpnr chose (sitepips.txt), so that Vivado's site
router does not pick another output pin (xMUX against the direct pin) or leave a route as an antenna.

  fimp_src.py EXACT_NAME [--tag fimp1]  ->  designs/fimp/<EXACT_NAME without _exact>_<tag>

EXACT_NAME is the name of an existing exact-import export (build/exact/src/<EXACT_NAME>, flow/exact_src.py); the
nextpnr routing is read from build/exact/npr/<EXACT_NAME>/routed.json.
sitepips.txt: one line per site: SITE {BEL:PIN ...} (Vivado site pip names, mapped from nextpnr's site wires).
sitepips_raw.txt: the nextpnr form, SITE dst src per site pip, and every pip that has no mapping (unmapped.txt)."""
import argparse
import os
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {
    "export": ROOT / "build" / "exact" / "src",
    "npr": ROOT / "build" / "exact" / "npr",
    "tilegrid": ROOT / "toolchain/openxc7/share/nextpnr/external/prjxray-db/artix7/xc7a50t/tilegrid.json",
    "out": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/designs/fimp"),
    "copy": ["netlist.edf", "constraints.xdc", "top.txt", "place.txt", "macros.txt", "lockpins.txt", "routes.txt",
             "const_routes.txt", "names.json"],
    "copy_lr": ["macros_lr.txt", "io_lr.txt"],
}

SLICE_MUX = [
    (r"^([A-D])MUX$", "{L}OUTMUX", {"{L}5FF_Q": "{L}5Q", "{L}5LUT_O5": "O5", "{L}6LUT_O6": "O6", "CARRY4_O{i}": "XOR",
                                   "CARRY4_CO{i}": "CY", "F7AMUX_OUT": "F7", "F7BMUX_OUT": "F7", "F8MUX_OUT": "F8"}),
    (r"^([A-D])FFMUX_OUT$", "{L}FFMUX", {"{L}5LUT_O5": "O5", "{L}6LUT_O6": "O6", "{L}X": "{L}X", "CARRY4_O{i}": "XOR",
                                        "CARRY4_CO{i}": "CY", "F7AMUX_OUT": "F7", "F7BMUX_OUT": "F7", "F8MUX_OUT": "F8"}),
    (r"^([A-D])5FFMUX_OUT$", "{L}5FFMUX", {"{L}5LUT_O5": "IN_A", "{L}X": "IN_B"}),
    (r"^([A-D])CY0_OUT$", "{L}CY0", {"{L}5LUT_O5": "O5", "{L}X": "{L}X"}),
    (r"^([A-D])DI1MUX_OUT$", "{L}DI1MUX", {"{L}I": "{L}I", "BDI1MUX_OUT": "BDI1", "DI": "DI"}),
]
SLICE_FIXED = {
    ("CEUSEDMUX_OUT", "CE"): "CEUSEDMUX:IN",
    ("SRUSEDMUX_OUT", "SR"): "SRUSEDMUX:IN",
    ("CLKINV_OUT", "CLK"): "CLKINV:CLK",
    ("COUT", "CARRY4_CO3"): "COUTUSED:0",
    ("PRECYINIT_OUT", "AX"): "PRECYINIT:AX",
    ("WEMUX_OUT", "CE"): "WEMUX:CE",
    ("WEMUX_OUT", "WE"): "WEMUX:WE",
}
SLICE_FIXED.update({(L, f"{L}6LUT_O6"): f"{L}USED:0" for L in "ABCD"})
SLICE_WIRE = set()


SLICE_CONST = {
    ("SRUSEDMUX_OUT", "SR", "0"): "SRUSEDMUX:0",
    ("CEUSEDMUX_OUT", "CE", "1"): "CEUSEDMUX:1",
    ("PRECYINIT_OUT", "AX", "0"): "PRECYINIT:0",
    ("PRECYINIT_OUT", "AX", "1"): "PRECYINIT:1",
}
CONST_NETS = {"$PACKER_GND_NET": "0", "$PACKER_VCC_NET": "1"}


def slice_pip(dst, src, net=""):
    k = (dst, src, CONST_NETS.get(net, ""))
    if k in SLICE_CONST:
        return SLICE_CONST[k]
    if (dst, src) in SLICE_WIRE:
        return ""
    if (dst, src) in SLICE_FIXED:
        return SLICE_FIXED[(dst, src)]
    for pat, bel, ins in SLICE_MUX:
        m = re.match(pat, dst)
        if not m:
            continue
        L = m.group(1)
        i = "ABCD".index(L)
        for k, v in ins.items():
            if k.format(L=L, i=i) == src:
                return f"{bel.format(L=L)}:{v.format(L=L)}"
    return None


def site_pips(routed_json):
    j = json.loads(Path(routed_json).read_text())
    m = j["modules"][next(iter(j["modules"]))]
    raw = defaultdict(set)
    for nm, net in m["netnames"].items():
        r = net["attributes"].get("ROUTING")
        if not r:
            continue
        t = r.split(";")
        for i in range(0, len(t) - 2, 3):
            w, p = t[i], t[i + 1]
            if not p:
                continue
            _, dst, src = p.split("/")
            if "." not in dst or "." not in src or not w.startswith("SITEWIRE/"):
                continue
            site = w.split("/")[1]
            raw[site].add((dst.split(".", 1)[1], src.split(".", 1)[1], nm))
    return raw


def clb_sites():
    """CLB tile name -> {slice prefix (L, LL, M): site}"""
    if "_clb" not in CONFIG:
        tg = json.loads(CONFIG["tilegrid"].read_text())
        out = {}
        for t, v in tg.items():
            if not t.startswith("CLBL"):
                continue
            ss = sorted(v.get("sites", {}), key=lambda s: int(re.search(r"_X(\d+)Y", s).group(1)))
            if len(ss) != 2:
                continue
            lo, hi = ss
            out[t] = {"L": hi, "LL": lo, "M": lo}
        CONFIG["_clb"] = out
    return CONFIG["_clb"]


def tile_outputs(routes_txt):
    """site pips implied by interconnect pips in CLB tiles: a direct output pin (xUSED:0), the carry cascade
    (COUTUSED:0) and LUT route-throughs (xUSED:0 + the 6LUT's input route-through pip)"""
    clb = clb_sites()
    out = defaultdict(set)
    rx = re.compile(r"^(CLBL[LM]_[LR]_X\d+Y\d+)/CLBL[LM]_(L|LL|M)_(\w+)/CLBL[LM]_(?:(L|LL|M)_)?(\w+)$")
    for ln in Path(routes_txt).read_text().splitlines():
        for p in ln.split():
            m = rx.match(p)
            if not m:
                continue
            tile, pre, src, pre2, dst = m.groups()
            site = clb.get(tile, {}).get(pre)
            if not site:
                continue
            if re.fullmatch(r"[A-D]", src) and dst.startswith("LOGIC_OUTS"):
                out[site].add(f"{src}USED:0")
            elif src == "COUT" and dst == "COUT_N":
                out[site].add("COUTUSED:0")
            elif pre2 == pre and re.fullmatch(r"[A-D][1-6]", src) and dst == src[0]:
                out[site].add(f"{src[0]}USED:0")
    return out


def ram_free(routed_json, raw, ident):
    """LUT-RAM macro data inputs nextpnr left unconnected (ports whose output is never read, the D port of a RAM32M):
    the netlist still connects them, so Vivado would route them.  In the slice, a 6LUT's data comes in on xX, a
    5LUT's on xI; when nextpnr uses that pin for another net (a flip-flop's D on DX), the RAM input sees that net in
    the hardware, so the pin is connected to it (third field: a pin of that net); otherwise it is disconnected.
    vivado/full_import.tcl applies the list."""
    j = json.loads(Path(routed_json).read_text())
    m = j["modules"][next(iter(j["modules"]))]
    out = []
    for n, c in m["cells"].items():
        if "/" not in n or not c["attributes"].get("X_ORIG_TYPE", "").startswith("RAM"):
            continue
        bel = c["attributes"].get("NEXTPNR_BEL", "")
        mb = re.search(r"^(SLICE_X\d+Y\d+)/([A-D])([56])LUT$", bel)
        if not mb:
            continue
        site, L, k = mb.groups()
        di = [p for p in c["connections"] if re.fullmatch(r"DI[12]", p)]
        if di and all(not c["connections"][p] for p in di):
            mac, sub = n.rsplit("/", 1)
            if c["attributes"]["X_ORIG_TYPE"] == "RAMD64E":
                out.append((mac, f"DI{L}" if re.fullmatch(r"DPR[0-3]", sub) else "D", ""))
                continue
            wire = L + ("X" if k == "6" else "I")
            other = sorted({nm for d, s, nm in raw.get(site, ()) if s == wire})
            pin = ident.get(other[0], "") if other else ""
            out.append((n.rsplit("/", 1)[0], f"DI{L}[{1 if k == '6' else 0}]", pin))
    return sorted(set(out))


def ram64_di_pips(routed_json):
    """64-deep LUT-RAM on the A, B or C 6LUT whose data input nextpnr leaves undriven (an undefined port in the
    netlist): Vivado ties the pin to a constant and its manual site routing refuses the slice ("xDI1MUX is not
    routable") unless the data mux is bound; the mux is set to the slice's own xI pin (the hardware's default)"""
    j = json.loads(Path(routed_json).read_text())
    m = j["modules"][next(iter(j["modules"]))]
    out = defaultdict(set)
    for n, c in m["cells"].items():
        if c["attributes"].get("X_ORIG_TYPE") != "RAMD64E" or c["connections"].get("DI1", [None]):
            continue
        mb = re.search(r"^(SLICE_X\d+Y\d+)/([A-C])6LUT$", c["attributes"].get("NEXTPNR_BEL", ""))
        if mb:
            site, L = mb.groups()
            out[site].add(f"{L}DI1MUX:{L}I")
    return out


def build(exact, tag):
    src = CONFIG["export"] / exact
    name = f"{exact[:-len('_exact')]}_{tag}"
    dst = CONFIG["out"] / name
    if (dst / "routes.txt").exists():
        print(f"exists {name}")
        return dst
    raw = site_pips(CONFIG["npr"] / exact / "routed.json")
    dst.mkdir(parents=True, exist_ok=True)
    for f in CONFIG["copy"]:
        if (src / f).exists():
            shutil.copy(src / f, dst / f)
    lr = (src / "macros_lr.txt").exists() and (src / "macros_lr.txt").read_text().strip()
    if lr:
        for f in CONFIG["copy_lr"]:
            shutil.copy(src / f, dst / f)
    lines, rawl, unm = [], [], []
    tile_out = tile_outputs(src / "routes.txt")
    allp = {}
    for site in sorted(set(raw) | set(tile_out)):
        pips = set(tile_out.get(site, ()))
        for d, s, nm in sorted(raw.get(site, ())):
            rawl.append(f"{site} {d} {s} {{{nm}}}")
            if not site.startswith("SLICE_"):
                continue
            v = slice_pip(d, s, nm)
            if v is None:
                unm.append(f"{site} {d} {s} {{{nm}}}")
            elif v:
                pips.add(v)
        allp[site] = pips
    for site in list(allp):
        if "COUTUSED:0" in allp[site]:
            x, y = map(int, re.match(r"SLICE_X(\d+)Y(\d+)", site).groups())
            up = f"SLICE_X{x}Y{y + 1}"
            p = {q for q in allp.get(up, set()) if not q.startswith("PRECYINIT:")}
            p.add("PRECYINIT:CIN")
            allp[up] = p
    if lr:
        for site, pips in ram64_di_pips(CONFIG["npr"] / exact / "routed.json").items():
            allp.setdefault(site, set()).update(pips)
    nsplit = 0
    for site, pips in allp.items():
        for L in "ABCD":
            if f"{L}USED:0" in pips and f"{L}OUTMUX:O6" in pips:
                nsplit += 1
                if os.environ.get("FIMP_SPLIT") == "xmux":
                    pips.discard(f"{L}USED:0")
    for site in sorted(allp):
        pips = allp[site]
        if any(p[1:].startswith("OUTMUX:") or p == "WEMUX:WE" for p in pips) or CONFIG.get("manual_all"):
            lines.append(f"{site} {{{' '.join(sorted(pips))}}}")
    ident = {}
    for ln in (src / "routes.txt").read_text().splitlines():
        i = ln.index("} {")
        j = ln.index("} ", i + 3) if "} " in ln[i + 3:] else len(ln) - 1
        ident.setdefault(ln[i + 3:j], ln[1:i])
    rf = ram_free(CONFIG["npr"] / exact / "routed.json", raw, ident)
    (dst / "ram_free.txt").write_text("".join(f"{{{m}}} {p} {{{q}}}\n" for m, p, q in rf))
    (dst / "sitepips_all.txt").write_text("".join(f"{s} {{{' '.join(sorted(p))}}}\n" for s, p in sorted(allp.items()) if p))
    (dst / "sitepips.txt").write_text("".join(x + "\n" for x in lines))
    (dst / "sitepips_raw.txt").write_text("".join(x + "\n" for x in rawl))
    (dst / "unmapped.txt").write_text("".join(x + "\n" for x in unm))
    (dst / "mode.txt").write_text(f"fimp split={os.environ.get('FIMP_SPLIT', 'direct')} split_luts={nsplit}\n")
    (dst / "source.txt").write_text(f"{src}\n")
    print(f"{name}: {len(lines)} slices with site pips, {len(unm)} unmapped site pips")
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--tag", default="fimp1")
    a = ap.parse_args()
    for n in a.names:
        build(n, a.tag)


if __name__ == "__main__":
    main()
