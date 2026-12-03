"""
Makes the generator input of the LUT-RAM / SRL timing arcs (xilinx_gen.py --lutram-timing) from Vivado's dumps of
the placed and routed specimens (vivado/build_lram_timing.tcl out/<design>/: arcs.txt, arcs_synth.txt, pins.txt,
nets.txt, rpt_*.txt; flow/lram_timing_specimen.py; docs/wip/lutram-arcs.md).

Each Vivado arc of a cell is moved from cell pins to BEL pins with the cell's pin map (pins.txt: Vivado's own
cell-pin -> BEL-pin assignment), so the arcs are keyed the way nextpnr names the ports of a SLICE_LUTX cell (A1-A6,
WA1-WA8, DI1, DI2, WE, CLK, O6, O5, MC31). Configurations:
  SRL16  <- SRL16E          SRL32 <- SRLC32E
  RAM32  <- RAMD32, RAMS32  (6LUT and 5LUT cells: O6 / DI2 and O5 / DI1 arcs of one variant)
  RAM64  <- RAMD64E, RAMS64E
Position A-D = the LUT letter of the cell's BEL; X = for every arc the worst over the positions that have it.

--values (which of Vivado's numbers):
  lib     the arc values before placement and routing (arcs_synth.txt)
  routed  the arc values of the routed design (arcs.txt), as the timing reports use them. Vivado moves a fixed amount
          of delay between a pin's arc and the net into it depending on the route (an input arc 0.17 ns shorter and the
          net as much longer, or not): the same arc of the same BEL differs between instances.
  fullnet (default) the setup / hold arcs moved to the convention of nextpnr's timer, whose net delay is the full
          routed delay of the net into the pin: arc + (net delay the report shows into the pin) - (get_net_delays of
          that net, nets.txt), slow corner for the maximum, fast corner (hold reports) for the minimum; a pin no
          reported path covers takes the median shift of the covered pins of the same arc type and BEL pin.
          Clock-to-out arcs keep the routed value (they do not move with the route; the shift measured at an output
          is an intra-site net shown as 0 in the report, see the table column shift_slow).
Values in ps: clock-to-out [min of the fast-corner minima, max of the slow-corner maxima] (the convention of the
generator's SDF import); setup [min of the fast-corner maxima, max of the slow-corner maxima]; hold [min, max] over
both corners. An arc seen on several cells (RAMD and RAMS, several specimens) takes the widest range.
The read arcs (address -> O6 / O5) are not written: Vivado's library value is the LUT's (0.124 ns slow max on the
routed design, with the same 0.175 ns net bookkeeping as a LUT), and the generator gives them the LUT values of its
cell-timing input. --with-comb writes them anyway.
usage: lram_mktiming.py OUT.json VIVADO_OUT_DIR [--values fullnet|routed|lib] [--table TABLE.tsv] [--with-comb]
"""
import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

KIND = {"SRL16E": "SRL16", "SRLC32E": "SRL32", "RAMD32": "RAM32", "RAMS32": "RAM32",
        "RAMD64E": "RAM64", "RAMS64E": "RAM64"}
TYPES = {"combinational": "comb", "Reg Clk to Q": "clk_q", "setup": "setup", "hold": "hold"}


def ps(v):
    return int(round(float(v) * 1000))


def read_arcs(path):
    cells, props, cur = {}, None, None
    if not path.exists():
        return cells
    for line in open(path):
        t = line.rstrip("\n").split("\t")
        if t[0] == "CELL":
            cur = t[1]
            cells[cur] = {"ref": t[2], "loc": t[3], "bel": t[4], "arcs": {}}
        elif t[0] == "PROPS":
            props = t[1:]
        elif t[0] == "ARC" and cur is not None:
            a = dict(zip(props, t[1:]))
            typ = TYPES.get(a.get("TYPE"))
            if typ is None:
                continue
            v = {k: ps(x) for k, x in a.items() if k.startswith("DELAY_") and x not in ("", "?")}
            if a.get("IS_DISABLED") == "1" and not any(v.values()):
                continue
            frm, to = a["FROM_PIN"][len(cur) + 1:], a["TO_PIN"][len(cur) + 1:]
            cells[cur]["arcs"][(typ, frm, to)] = {
                "fmin": min(v["DELAY_FAST_MIN_RISE"], v["DELAY_FAST_MIN_FALL"]),
                "fmax": max(v["DELAY_FAST_MAX_RISE"], v["DELAY_FAST_MAX_FALL"]),
                "smax": max(v["DELAY_SLOW_MAX_RISE"], v["DELAY_SLOW_MAX_FALL"])}
    return cells


def read_pins(path):
    pm = defaultdict(dict)
    for line in open(path):
        t = line.rstrip("\n").split("\t")
        if t[0] != "PIN" or not t[6]:
            continue
        pm[t[1]][t[4]] = [b.split("/")[-1] for b in t[6].split(",")]
    return pm


def bel_pin(belpins, typ, role):
    """A cell pin of a single-port RAM (RAMS32 / RAMS64E ADRn) sits on two BEL pins, An (read) and WAn (write): a
    setup / hold arc belongs to the write pin, a combinational arc to the read pin."""
    if belpins is None:
        return None
    if len(belpins) > 1 and role == "in":
        want = ("WA", "DI", "WE") if typ in ("setup", "hold") else ("A",)
        for b in belpins:
            if b.startswith(want) and not (want == ("A",) and b.startswith("WA")):
                return b
    return belpins[0]


def read_nets(path):
    full = {}
    if not path.exists():
        return full
    for line in open(path):
        t = line.rstrip("\n").split("\t")
        if len(t) < 7 or t[0] == "PIN" or "ERROR" in t[3]:
            continue
        frm = t[3] or (t[0] if t[1] == "OUT" else "")
        to = t[4] or (t[0] if t[1] == "IN" else "")
        try:
            full[(frm, to)] = tuple(ps(x) if "." in x else int(x) for x in (t[5], t[6]))
        except ValueError:
            pass
    return full


NET_RE = re.compile(r"^\s+net \(fo=\d+[^)]*\)\s+(-?[0-9.]+)\s+(-?[0-9.]+)\s+\S+\s*$")
PIN_RE = re.compile(r"\s[rf]\s+(\S+)\s*$")


def read_report_nets(path):
    """(driver pin, sink pin) -> the net delay the report shows, from report_timing -input_pins text"""
    out = {}
    if not path.exists():
        return out
    last_pin = None
    pending = None
    for line in open(path):
        m = NET_RE.match(line)
        if m:
            pending = (last_pin, ps(m.group(1)))
            continue
        p = PIN_RE.search(line)
        if p:
            if pending is not None and pending[0] is not None:
                out.setdefault((pending[0], p.group(1)), pending[1])
            pending = None
            last_pin = p.group(1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("vivado_out", help="<workroot>/out of vivado/build_lram_timing.tcl")
    ap.add_argument("--values", choices=["fullnet", "routed", "lib"], default="fullnet")
    ap.add_argument("--table", help="also write every arc of every cell (lib, routed, net shift, chosen value)")
    ap.add_argument("--with-comb", action="store_true")
    a = ap.parse_args()
    records = []
    skipped = defaultdict(int)
    for d in sorted(Path(a.vivado_out).iterdir()):
        if not (d / "arcs.txt").exists() or not (d / "pins.txt").exists():
            continue
        routed, lib = read_arcs(d / "arcs.txt"), read_arcs(d / "arcs_synth.txt")
        pins, full = read_pins(d / "pins.txt"), read_nets(d / "nets.txt")
        rep_slow, rep_fast = {}, {}
        for kind in ("to", "from", "through"):
            rep_slow.update(read_report_nets(d / f"rpt_setup_{kind}.txt"))
            rep_fast.update(read_report_nets(d / f"rpt_hold_{kind}.txt"))
        sink_slow = {s: v for (dr, s), v in rep_slow.items()}
        sink_fast = {s: v for (dr, s), v in rep_fast.items()}
        drv_slow = {dr: (s, v) for (dr, s), v in rep_slow.items()}
        drv_fast = {dr: (s, v) for (dr, s), v in rep_fast.items()}
        full_to = {to: v for (fr, to), v in full.items()}
        for cell, c in routed.items():
            kind = KIND.get(c["ref"])
            if kind is None:
                continue
            m = re.search(r"([A-D])([56])LUT$", c["bel"])
            if not m:
                skipped[f"{c['ref']} at BEL {c['bel']} (not placed)"] += 1
                continue
            for (typ, frm, to), v in c["arcs"].items():
                if typ in ("setup", "hold"):
                    fb, tb = bel_pin(pins[cell].get(frm), typ, "clk"), bel_pin(pins[cell].get(to), typ, "in")
                else:
                    fb, tb = bel_pin(pins[cell].get(frm), typ, "in"), bel_pin(pins[cell].get(to), typ, "out")
                if fb is None or tb is None:
                    skipped[f"{c['ref']} {typ} {frm}->{to}: pin without BEL pin"] += 1
                    continue
                lv = lib.get(cell, {}).get("arcs", {}).get((typ, frm, to))
                shift_s = shift_f = None
                if typ in ("setup", "hold"):
                    pin = f"{cell}/{to}"
                    two_pins = len(pins[cell].get(to) or []) > 1 and not c["bel"].endswith(("D6LUT", "D5LUT"))
                    if pin in full_to and not two_pins:
                        if pin in sink_slow:
                            shift_s = sink_slow[pin] - full_to[pin][0]
                        if pin in sink_fast:
                            shift_f = sink_fast[pin] - full_to[pin][1]
                elif typ == "clk_q":
                    pin = f"{cell}/{to}"
                    if pin in drv_slow and (pin, drv_slow[pin][0]) in full:
                        shift_s = drv_slow[pin][1] - full[(pin, drv_slow[pin][0])][0]
                    if pin in drv_fast and (pin, drv_fast[pin][0]) in full:
                        shift_f = drv_fast[pin][1] - full[(pin, drv_fast[pin][0])][1]
                records.append({"design": d.name, "cell": cell, "ref": c["ref"], "bel": c["bel"], "kind": kind,
                                "pos": m.group(1), "lut": m.group(2), "type": typ, "frm": frm, "to": to,
                                "fb": fb, "tb": tb, "routed": v, "lib": lv, "shift_s": shift_s, "shift_f": shift_f})
    med_s, med_f = defaultdict(list), defaultdict(list)
    for r in records:
        k = (r["type"], r["tb"] if r["type"] != "clk_q" else r["tb"])
        if r["shift_s"] is not None:
            med_s[k].append(r["shift_s"])
        if r["shift_f"] is not None:
            med_f[k].append(r["shift_f"])
    lib_delta = defaultdict(list)
    for r in records:
        if r["shift_s"] is not None and r["lib"] and r["type"] in ("setup", "hold"):
            lib_delta[r["type"]].append(r["routed"]["smax"] + r["shift_s"] - r["lib"]["smax"])
    for r in records:
        k = (r["type"], r["tb"])
        if r["shift_s"] is None and r["lib"] and lib_delta[r["type"]]:
            d = int(statistics.median(lib_delta[r["type"]]))
            r["shift_s_used"] = r["lib"]["smax"] + d - r["routed"]["smax"]
            r["shift_s_from"] = "library%+d" % d
        elif r["shift_s"] is None:
            r["shift_s_used"] = int(statistics.median(med_s[k])) if med_s[k] else 0
            r["shift_s_from"] = "median" if med_s[k] else "none"
        else:
            r["shift_s_used"], r["shift_s_from"] = r["shift_s"], "measured"
        if r["shift_f"] is None:
            r["shift_f_used"] = int(statistics.median(med_f[k])) if med_f[k] else r["shift_s_used"]
        else:
            r["shift_f_used"] = r["shift_f"]
    table = defaultdict(dict)
    for r in records:
        src = r["routed"] if a.values != "lib" else (r["lib"] or r["routed"])
        fmin, fmax, smax = src["fmin"], src["fmax"], src["smax"]
        typ = r["type"]
        moves = a.values == "fullnet" and typ in ("setup", "hold")
        ss = r["shift_s_used"] if moves else 0
        sf = r["shift_f_used"] if moves else 0
        if typ in ("comb", "clk_q"):
            key, lo, hi = (typ, r["fb"], r["tb"]), fmin + sf, smax + ss
        elif typ == "setup":
            key, lo, hi = ("setup", r["tb"], r["fb"]), min(fmax, smax) + sf, smax + ss
        else:
            key, lo, hi = ("hold", r["tb"], r["fb"]), min(fmin, fmax, smax) - sf, max(fmax, smax) - ss
        r["value"] = (lo, hi)
        cur = table[(r["kind"], r["pos"])].get(key)
        table[(r["kind"], r["pos"])][key] = [lo, hi] if cur is None else [min(cur[0], lo), max(cur[1], hi)]
    for kind in sorted({k for k, _ in table}):
        x = {}
        for pos in "ABCD":
            for key, (lo, hi) in table.get((kind, pos), {}).items():
                x[key] = [lo, hi] if key not in x else [min(x[key][0], lo), max(x[key][1], hi)]
        table[(kind, "X")] = x
    variants = defaultdict(dict)
    for (kind, pos), arcs in sorted(table.items()):
        out = {"clk_q": [], "setup_hold": []}
        if a.with_comb:
            out["comb"] = []
        holds = {(k[1], k[2]): val for k, val in arcs.items() if k[0] == "hold"}
        for key, (lo, hi) in sorted(arcs.items()):
            if key[0] == "comb" and a.with_comb:
                out["comb"].append([key[1], key[2], lo, hi])
            elif key[0] == "clk_q":
                out["clk_q"].append([key[1], key[2], lo, hi])
            elif key[0] == "setup":
                h = holds.get((key[1], key[2]), [0, 0])
                out["setup_hold"].append([key[1], key[2], lo, hi, h[0], h[1]])
        variants[kind][pos] = out
    doc = {"source": f"Vivado 2025.2, placed and routed specimens on xc7a35tcsg324-1 (flow/lram_timing_specimen.py, "
                     f"vivado/build_lram_timing.tcl), flow/lram_mktiming.py --values {a.values}",
           "variants": variants}
    Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    n = sum(len(v["clk_q"]) + len(v["setup_hold"]) + len(v.get("comb", [])) for k in variants.values() for v in k.values())
    meas = sum(1 for r in records if r["shift_s_from"] == "measured")
    print(f"{a.out}: {len(variants)} configurations, {sum(len(k) for k in variants.values())} positions, {n} arcs "
          f"({len(records)} cell arcs; net shift measured on {meas}, median on "
          f"{sum(1 for r in records if r['shift_s_from'] == 'median')}, none on "
          f"{sum(1 for r in records if r['shift_s_from'] == 'none')})")
    for k, cnt in sorted(skipped.items()):
        print(f"  skipped {cnt}: {k}")
    if a.table:
        with open(a.table, "w") as f:
            f.write("design\tcell\tref\tbel\ttype\tfrom\tto\tfrom_bel_pin\tto_bel_pin\tlib_smax\trouted_smax\t"
                    "shift_slow\tshift_from\tshift_fast\tvalue_min\tvalue_max\n")
            for r in records:
                lib = r["lib"]["smax"] if r["lib"] else ""
                f.write("\t".join(str(x) for x in (r["design"], r["cell"], r["ref"], r["bel"], r["type"], r["frm"], r["to"],
                                                    r["fb"], r["tb"], lib, r["routed"]["smax"], r["shift_s_used"],
                                                    r["shift_s_from"], r["shift_f_used"], r["value"][0], r["value"][1])) + "\n")


if __name__ == "__main__":
    main()
