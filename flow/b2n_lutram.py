"""Distributed RAM (LUT-RAM) in the bitstream decoder and in the bitstream equivalence check.

fasm2bels decodes the LUT-RAM of a SLICEM as one primitive per slice from the slice's mode bits (four RAM LUTs: RAM64M or
RAM32M, two: RAM64X1D, ...), so its cells are not the netlist's cells: four RAM64X1S that nextpnr packed into one slice
come back as one RAM64M, a RAM32X1D as a RAM64X1D with a constant address bit.  Both are the same memories.  Two parts:

1. Decoder (`patch`, called from flow/bit2netlist.sh inside the fasm2bels run):
   - fasm2bels writes no IS_WCLK_INVERTED on LUT-RAM cells; a slice with CLKINV gets it on every LUT-RAM cell.
   - fasm2bels assumes things about pins it does not connect (e.g. the address pins of the B LUT of a RAM64X1D are the
     write address, which the hardware takes from the D LUT pins; the read address pins of the C LUT of a RAM128X1S
     equal those of the D LUT; the A6 pin of a 32-deep LUT is high).  Each such assumption is checked against the
     routing decoded from the bitstream (sources compared through buffer LUTs as in flow/b2n_bram.py) and every
     violation is logged ("b2n: LUT-RAM check FAILED ...").  flow/equiv.py turns any violation into FAILED.
   - slices whose write enable comes in on the CE pin (WEMUX.CE) are listed for the xdc (`xdc_lines`): Vivado maps the
     RAM's WE to the WE pin unless the site pip says otherwise.
2. Equivalence (`canon`, called from flow/equiv.py on both flattened sides before the hard cells are cut): every LUT-RAM
   primitive becomes one B2N_LRAM cell per memory copy with one read port: depth, INIT, write clock / enable / address /
   data, read address, output.  A RAM64M is four copies (write address ADDRD, read address ADDRx), a RAM64X1D two (SP
   and DP, same writes), a RAM32M eight.  A copy is named by the LUT that holds it: on the netlist side from the
   placement nextpnr recorded (routed json), on the decoded side from the slice in the cell name.  An address bit that
   is the same constant on the write and the read address of a copy is removed (the other half of the memory is never
   read nor written), so a RAM32X1D decoded as RAM64X1D with A5 tied matches.  A copy whose output drives nothing is
   dropped on that side.  The copies are then cut like any hard cell: their inputs are proven equal, their outputs are
   paired by name, depth and INIT are compared.  All inputs of a copy are one pin IN (write clock, write enable,
   data, write address, read address; ABITS gives the two address widths, IS_IN_INVERTED bit 0 the clock
   inversion), so that EQY proves each copy's inputs in one partition instead of five.
"""
import re

LRAM = "B2N_LRAM"
LETTERS = "ABCD"


def _bit(c, port, i=0):
    v = c["connections"].get(port)
    if v is None or i >= len(v):
        return "x"
    return v[i]


def _bus(c, port, n):
    return [_bit(c, port, i) for i in range(n)]


def _sep(c, base, n):
    return [_bit(c, f"{base}{i}") for i in range(n)]


def _int(v):
    if isinstance(v, int):
        return v
    s = str(v).strip().replace("_", "")
    m = re.fullmatch(r"\d+'[bB]([01xz]+)", s)
    if m:
        return int(m.group(1).replace("x", "0").replace("z", "0"), 2)
    m = re.fullmatch(r"\d+'[hH]([0-9a-fA-F]+)", s)
    if m:
        return int(m.group(1), 16)
    if re.fullmatch(r"[01xz]+", s):
        return int(s.replace("x", "0").replace("z", "0"), 2)
    if re.fullmatch(r"\d+", s):
        return int(s)
    raise ValueError(f"INIT {v!r}")


def _init(c, name="INIT"):
    return _int(c.get("parameters", {}).get(name, 0))


def base_type(t):
    """The falling-edge write clock forms (RAM32X1S_1, ...) are the plain memories with the write clock inverted."""
    return t[:-2] if t.endswith("_1") and t.startswith("RAM") else t


def copies(c):
    """{key: copy} of one LUT-RAM primitive (yosys json cell): depth, wa, ra, d, o, init."""
    t = base_type(c["type"])
    we, wclk = _bit(c, "WE"), _bit(c, "WCLK")
    out = {}

    def cp(key, depth, wa, ra, d, o, init):
        out[key] = {"depth": depth, "wa": list(wa), "ra": list(ra), "d": d, "o": o, "init": init & ((1 << depth) - 1),
                    "we": we, "wclk": wclk}

    if t in ("RAM16X1S", "RAM32X1S", "RAM64X1S"):
        n = {"RAM16X1S": 4, "RAM32X1S": 5, "RAM64X1S": 6}[t]
        a = _sep(c, "A", n)
        cp("O", 1 << n, a, a, _bit(c, "D"), _bit(c, "O"), _init(c))
    elif t in ("RAM16X1D", "RAM32X1D", "RAM64X1D"):
        n = {"RAM16X1D": 4, "RAM32X1D": 5, "RAM64X1D": 6}[t]
        a = _sep(c, "A", n)
        cp("SP", 1 << n, a, a, _bit(c, "D"), _bit(c, "SPO"), _init(c))
        cp("DP", 1 << n, a, _sep(c, "DPRA", n), _bit(c, "D"), _bit(c, "DPO"), _init(c))
    elif t == "RAM128X1S":
        a = _sep(c, "A", 7)
        cp("O", 128, a, a, _bit(c, "D"), _bit(c, "O"), _init(c))
    elif t == "RAM256X1S":
        a = _bus(c, "A", 8)
        cp("O", 256, a, a, _bit(c, "D"), _bit(c, "O"), _init(c))
    elif t == "RAM128X1D":
        a = _bus(c, "A", 7)
        cp("SP", 128, a, a, _bit(c, "D"), _bit(c, "SPO"), _init(c))
        cp("DP", 128, a, _bus(c, "DPRA", 7), _bit(c, "D"), _bit(c, "DPO"), _init(c))
    elif t == "RAM64M":
        wa = _bus(c, "ADDRD", 6)
        for p in LETTERS:
            cp(p, 64, wa, _bus(c, f"ADDR{p}", 6), _bit(c, f"DI{p}"), _bit(c, f"DO{p}"), _init(c, f"INIT_{p}"))
    elif t == "RAM32M":
        wa = _bus(c, "ADDRD", 5)
        for p in LETTERS:
            v = _init(c, f"INIT_{p}")
            for j in (0, 1):
                init = sum(((v >> (2 * k + j)) & 1) << k for k in range(32))
                cp(f"{p}{j}", 32, wa, _bus(c, f"ADDR{p}", 5), _bit(c, f"DI{p}", j), _bit(c, f"DO{p}", j), init)
    else:
        return None
    return out


def reduce_copy(cp):
    """Drop every address bit that is the same constant on the write and on the read address: only that half of the
    memory is ever read or written.  Returns the number of bits dropped."""
    n = 0
    while True:
        k = next((i for i, (w, r) in enumerate(zip(cp["wa"], cp["ra"])) if w in ("0", "1") and w == r), None)
        if k is None:
            return n
        c = int(cp["wa"][k])
        half = cp["depth"] // 2
        lo = (1 << k) - 1
        cp["init"] = sum(((cp["init"] >> (((i & ~lo) << 1) | (c << k) | (i & lo))) & 1) << i for i in range(half))
        cp["depth"] = half
        del cp["wa"][k], cp["ra"][k]
        n += 1


GOLD_SUB = {
    "RAM64X1S": {"O": ("ADDR",)}, "RAM32X1S": {"O": ("ADDR",)},
    "RAM64X1D": {"SP": ("SP", "ADDR"), "DP": ("DP",)}, "RAM32X1D": {"SP": ("SP", "ADDR"), "DP": ("DP",)},
    "RAM128X1S": {"O": ("ADDR0",)}, "RAM256X1S": {"O": ("ADDR0",)},
    "RAM128X1D": {"SP": ("ADDR0",), "DP": ("DPR0",)},
    "RAM64M": {p: (f"DPR{i}",) for i, p in enumerate(LETTERS)},
    "RAM32M": {f"{p}{j}": (f"DPR{i}_{j}",) for i, p in enumerate(LETTERS) for j in (0, 1)},
}


for _n in ("RAM16X1S", "RAM16X1D"):
    GOLD_SUB[_n] = GOLD_SUB[_n.replace("RAM16", "RAM32")]
for _n in list(GOLD_SUB):
    GOLD_SUB[_n + "_1"] = GOLD_SUB[_n]


def gold_locator(routed_cells):
    """(cell, type, key) -> 'SLICE_X..Y...L6' from the routed json cells (NEXTPNR_BEL of each sub-cell)."""
    bel = {}
    for n, c in routed_cells.items():
        b = c.get("attributes", {}).get("NEXTPNR_BEL")
        if b and "/" in n:
            m = re.fullmatch(r"(SLICE_X\d+Y\d+)/([A-D])([56])LUT", b)
            if m:
                bel[n] = f"{m.group(1)}.{m.group(2)}{m.group(3)}"

    def loc(name, typ, key):
        for sub in GOLD_SUB.get(typ, {}).get(key, ()):
            if f"{name}/{sub}" in bel:
                return bel[f"{name}/{sub}"]
        return None
    return loc


DECODED = re.compile(r"(SLICE_X\d+Y\d+)_(RAM64M|RAM32M|RAM256X1S|RAM128X1D|RAM128X1S_(?:CD|AB)|RAM64X1S_[A-D]|"
                     r"RAM32X1S_[A-D]_[01]|RAM64X1D_[A-D][A-D]|RAM32X1D_[A-D]_[01])$")


def gate_locate(name, typ, key):
    """(decoded cell, type, key) -> 'SLICE_X..Y...L6': the LUT fasm2bels decoded the copy from (clb_models)."""
    m = DECODED.search(name.lstrip("\\").rstrip())
    if not m:
        return None
    site, b = m.group(1), m.group(2)
    if b in ("RAM64M",):
        lut = key + "6"
    elif b == "RAM32M":
        lut = key[0] + ("6" if key[1] == "1" else "5")
    elif b == "RAM256X1S":
        lut = "D6"
    elif b == "RAM128X1D":
        lut = {"SP": "D6", "DP": "B6"}[key]
    elif b.startswith("RAM128X1S_"):
        lut = b[-1] + "6"
    elif b.startswith("RAM64X1S_"):
        lut = b[-1] + "6"
    elif b.startswith("RAM32X1S_"):
        lut = b.split("_")[1] + ("6" if b[-1] == "0" else "5")
    elif b.startswith("RAM64X1D_"):
        lo, up = b[-2], b[-1]
        lut = (up if key == "SP" else lo) + "6"
    elif b.startswith("RAM32X1D_"):
        up = b.split("_")[1]
        lo = chr(ord(up) - 1)
        lut = (up if key == "SP" else lo) + ("6" if b[-1] == "0" else "5")
    else:
        return None
    return f"{site}.{lut}"


def _readers(m):
    used = set()
    for c in m["cells"].values():
        dirs = c.get("port_directions", {})
        for p, v in c["connections"].items():
            if dirs.get(p) != "output":
                used.update(b for b in v if isinstance(b, int))
    for p in m["ports"].values():
        if p["direction"] != "input":
            used.update(b for b in p["bits"] if isinstance(b, int))
    return used


def decoded_write_address(cells):
    """{site: write address bits} of the decoded slices: the hardware writes every LUT of a SLICEM at the D LUT's
    address pins (WA1-6), WA7 = CX, WA8 = BX; each decoded cell that holds the D LUT gives them."""
    wa = {}
    for n, c in cells.items():
        m = DECODED.search(n.lstrip("\\").rstrip())
        if not m:
            continue
        site, b = m.group(1), m.group(2)
        if b in ("RAM64M", "RAM32M"):
            bits = _bus(c, "ADDRD", 6 if b == "RAM64M" else 5)
        elif b in ("RAM64X1S_D", "RAM64X1D_CD"):
            bits = _sep(c, "A", 6)
        elif b.startswith("RAM32X1S_D_") or b.startswith("RAM32X1D_D_"):
            bits = _sep(c, "A", 5)
        elif b == "RAM128X1S_CD":
            bits = _sep(c, "A", 7)
        elif b == "RAM128X1D":
            bits = _bus(c, "A", 7)
        elif b == "RAM256X1S":
            bits = _bus(c, "A", 8)
        else:
            continue
        wa[site] = bits
    return wa


def canon(m, locate, physical=False):
    """Replace every LUT-RAM primitive of the flattened yosys json module m by its B2N_LRAM copies (in place).
    locate(cell, type, key) names the LUT of a copy.  physical (decoded side): the write address of every copy is the
    slice's (decoded_write_address), not the one the decoded primitive claims.  Returns statistics; copies that cannot
    be located keep a name from the cell (they then have no counterpart and the check fails on them)."""
    st = {"cells": 0, "copies": 0, "dropped_unused": 0, "bits_reduced": 0, "unlocated": [], "types": {},
          "wa_from_slice": 0}
    wmap = decoded_write_address(m["cells"]) if physical else {}
    new = {}
    for n in sorted(n for n, c in m["cells"].items() if copies(c) is not None):
        c = m["cells"].pop(n)
        st["cells"] += 1
        st["types"][c["type"]] = st["types"].get(c["type"], 0) + 1
        inv = c.get("parameters", {}).get("IS_WCLK_INVERTED", 0)
        if c["type"] != base_type(c["type"]):
            inv = (_int(inv) & 1) ^ 1
        for key, cp in copies(c).items():
            where = locate(n, c["type"], key)
            if where is None:
                st["unlocated"].append(f"{n}:{key}")
                where = f"{n}:{key}"
            elif physical:
                w = wmap.get(where.split(".")[0])
                k = len(cp["wa"])
                if w is None or len(w) < k:
                    st["unlocated"].append(f"{n}:{key} (no write address of its slice)")
                else:
                    st["wa_from_slice"] += cp["wa"] != w[:k]
                    cp["wa"] = list(w[:k])
            name = f"lram.{where}"
            st["bits_reduced"] += reduce_copy(cp)
            if name in new:
                st["unlocated"].append(f"{n}:{key} (second copy at {where})")
                name = f"lram.{where}.{n}:{key}"
            new[name] = {
                "hide_name": 0, "type": LRAM, "attributes": {},
                "parameters": {"DEPTH": str(cp["depth"]), "INIT": format(cp["init"], f"0{cp['depth']}b"),
                               "ABITS": f"{len(cp['wa'])} {len(cp['ra'])}", "IS_IN_INVERTED": str(_int(inv) & 1)},
                "port_directions": {"IN": "input", "O": "output"},
                "connections": {"IN": [cp["wclk"], cp["we"], cp["d"]] + list(cp["wa"]) + list(cp["ra"]),
                                "O": [cp["o"]]}}
    m["cells"].update(new)
    used = _readers(m)
    for name in [k for k in new if not (isinstance(new[k]["connections"]["O"][0], int)
                                        and new[k]["connections"]["O"][0] in used)]:
        del m["cells"][name]
        st["dropped_unused"] += 1
    st["copies"] = len(new) - st["dropped_unused"]
    return st



def _phys_di1(site, lut):
    """Site pin that feeds DI1 of the LUT in RAM mode (the DI1 muxes of a SLICEM)."""
    if lut == "D":
        return "DI"
    if site.has_feature(f"{lut}LUT.DI1MUX.{lut}I"):
        return f"{lut}I"
    if lut == "A":
        return _phys_di1(site, "B")
    return "DI"


def slice_rules(site, modes):
    """Pin pairs whose sources must be equal (or a pin that must be high, given as (pin, 1)) for fasm2bels' decoded
    primitives to mean what the slice does.  The hardware writes every LUT at the D LUT's address pins (WA1-6), WA7 from
    CX, WA8 from BX, and each LUT takes its own DI1 (DI1 mux) or, 32 deep, DI2 from its X pin."""
    rules = []
    small = {l: site.has_feature(f"{l}LUT.SMALL") for l in LETTERS}
    nab = lambda l: 5 if small[l] else 6

    def addr_eq(a, b, n=6, why="", kind="check"):
        rules.extend(((f"{a}{i}", f"{b}{i}", why, kind) for i in range(1, n + 1)))

    def di_eq(a, b, why=""):
        pa, pb = _phys_di1(site, a), _phys_di1(site, b)
        if pa != pb:
            rules.append((pa, pb, why, "check"))

    for l in LETTERS:
        if small[l] and site.has_feature(f"{l}LUT.RAM"):
            rules.append((f"{l}6", 1, f"{l} LUT 32 deep: A6 must be high", "check"))
    d = modes.get("D")
    if d == "RAM256X1S":
        for l in "ABC":
            addr_eq(l, "D", 6, "RAM256X1S read address")
            di_eq(l, "D", "RAM256X1S data")
        rules.append(("AX", "CX", "RAM256X1S read address bit 6", "check"))
        return rules
    if d == "RAM128X1D":
        addr_eq("C", "D", 6, "RAM128X1D SP read address")
        addr_eq("A", "B", 6, "RAM128X1D DP read address")
        for l in "ABC":
            di_eq(l, "D", "RAM128X1D data")
        return rules
    if d == "RAM128X1S":
        addr_eq("C", "D", 6, "RAM128X1S read address")
        di_eq("C", "D", "RAM128X1S data")
        if modes.get("B") == "RAM128X1S":
            addr_eq("B", "D", 6, "RAM128X1S (A/B) write address", "netlist")
            addr_eq("A", "B", 6, "RAM128X1S (A/B) read address")
            di_eq("A", "B", "RAM128X1S (A/B) data")
            rules.append(("AX", "CX", "RAM128X1S (A/B) write address bit 6", "netlist"))
        return rules
    if d in ("RAM64M", "RAM32M"):
        return rules
    for l in LETTERS:
        md = modes.get(l)
        if md in ("RAM64X1S", "RAM32X1S") and l != "D":
            addr_eq(l, "D", nab(l), f"{md} at {l}: write address", "netlist")
        if md in ("RAM64X1D", "RAM32X1D") and l in "BD":
            lo = chr(ord(l) - 1)
            if l != "D":
                addr_eq(l, "D", nab(l), f"{md} at {lo}{l}: write address", "netlist")
            di_eq(l, lo, f"{md} at {lo}{l}: data")
            if md == "RAM32X1D":
                rules.append((f"{l}X", f"{lo}X", f"{md} at {lo}{l}: data of the upper half", "check"))
    return rules


def patch(clb_models, log=print, through=None):
    """Wrap fasm2bels' SLICE post-route clean-up: set IS_WCLK_INVERTED, check the decoded LUT-RAM against the slice."""
    stats = {"slices": 0, "checks": 0, "violations": 0, "netlist": 0, "clkinv": 0, "we_ce": [], "we": [], "pips": {}}
    plain = clb_models.cleanup_slice
    plain_process = clb_models.process_slice
    cache = {}

    def process(top, s):
        """fasm2bels routes only to site pins one of its cells uses; a pin a check needs (the AI pin of a RAM256X1S
        whose A LUT takes its data from AI, say) becomes a sink without a cell here, so its route is decoded too."""
        plain_add = top.add_site

        def add_site(site):
            if site.has_feature("DLUT.RAM"):
                for rule in slice_rules(site, clb_models.decode_dram(site)):
                    for p in rule[:2]:
                        if isinstance(p, str) and p not in site.sinks:
                            site.sinks[p] = []
            return plain_add(site)
        top.add_site = add_site
        try:
            return plain_process(top, s)
        finally:
            del top.add_site

    def cleanup(top, site):
        if site.has_feature("DLUT.RAM"):
            stats["slices"] += 1
            modes = clb_models.decode_dram(site)
            rams = [b for b in site.bels if str(b.module).startswith("RAM")]
            if site.has_feature("CLKINV"):
                for b in rams:
                    b.parameters["IS_WCLK_INVERTED"] = "1'b1"
                stats["clkinv"] += 1
            if site.has_feature("WEMUX.CE"):
                stats["we_ce"].append(site.site.name)
            stats["we"].append((site.site.name, "CE" if site.has_feature("WEMUX.CE") else "WE"))
            if through and "t" not in cache:
                cache["t"] = through(top)
            res = cache.get("t")
            def src(w):
                if w not in site.site_wire_to_wire_pkey:
                    return None
                s = top.find_source_from_sink(site, w)
                return res.resolve(s) if res else s
            for a, b, why, kind in slice_rules(site, modes):
                stats["checks"] += 1
                if b == 1:
                    s = src(a)
                    ok, what = s is not None and is_one(top, s), f"pin {a} source {s}"
                else:
                    sa, sb = src(a), src(b)
                    ok, what = sa is not None and sa == sb, f"pin {a} source {sa}, pin {b} source {sb}"
                if ok:
                    continue
                if kind == "netlist":
                    stats["netlist"] += 1
                    log(f"b2n: LUT-RAM netlist differs from the slice at {site.site.name}: {why}: {what}")
                else:
                    stats["violations"] += 1
                    log(f"b2n: LUT-RAM check FAILED at {site.site.name}: {why}: {what}")
        r = plain(top, site)
        if site.has_feature("DLUT.RAM"):
            sr = getattr(site, "site_routing", {})
            nodes = set(sr) | {d for v in sr.values() for d in v}
            stats["pips"][site.site.name] = sorted({f"{k[1]}:{k[2]}" for k in nodes if k[0] == "site_pip"})
        return r

    clb_models.cleanup_slice = cleanup
    clb_models.process_slice = process
    return stats


def is_one(top, wire):
    """fasm2bels' make_routes gives a pin tied to the constant-1 net the source 1 (0 for the constant-0 net)."""
    return type(wire) is int and wire == 1


def xdc_lines(stats):
    """Vivado: the write enable of a LUT-RAM slice enters on the WE or the CE pin (WEMUX); fasm2bels writes no site
    pips and Vivado's own site routing picks CE, so a decoded write-enable route that ends on the WE pin is an antenna
    and the RAM's WE stays unrouted.  Each LUT-RAM slice gets the site pips fasm2bels decoded for it (WEMUX and the
    rest: a partial list is refused) while MANUAL, then is released again, as vivado/full_import.tcl does (the pips
    stay; a MANUAL slice is timed differently).  A refusal is printed, not fatal."""
    if not stats["we"]:
        return []
    out = ["# b2n (flow/b2n_lutram.py): site pips of the LUT-RAM slices (write enable on WE or CE)",
           "proc b2n_site_pips {site pips} {",
           "  set s [get_sites $site]",
           "  if {[catch {",
           "    set_property MANUAL_ROUTING [get_property SITE_TYPE $s] $s",
           "    set_property SITE_PIPS $pips $s",
           "  } err]} { puts \"b2n: site pips of $site not set: [string range $err 0 200]\" }",
           "  catch { set_property MANUAL_ROUTING {} $s }",
           "}"]
    for s, w in sorted(stats["we"]):
        pips = stats["pips"].get(s) or [f"WEMUX:{w}"]
        out.append(f"b2n_site_pips {s} {{{' '.join(pips)}}}")
    return out
