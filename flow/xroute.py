import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edif_lib_fix
import qor_bench
from build_openxc7 import tool

ROOT = qor_bench.ROOT

CONFIG = {
    "out": ROOT / "build" / "xroute",
    "builtin_cell_props": {"NAME", "REF_NAME", "REF_PIN_NAME", "ORIG_REF_NAME", "PRIMITIVE_TYPE", "PRIMITIVE_GROUP",
                           "PRIMITIVE_SUBGROUP", "PRIMITIVE_LEVEL", "IS_PRIMITIVE", "IS_SEQUENTIAL", "IS_LEAF",
                           "IS_BLACKBOX", "IS_FIXED", "IS_BEL_FIXED", "IS_LOC_FIXED", "BEL", "LOC", "PARENT",
                           "LIB_CELL", "DIRECTION", "TYPE", "CLASS", "STATUS", "DONT_TOUCH", "KEEP_HIERARCHY"},
    "vivado_out": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build"),
    "vivado_tag": "xroute",
    "dry_run": True,
    "npwait": ROOT / "ofx" / "npwait.sh",
    "tilegrid": ROOT / "toolchain/openxc7/share/nextpnr/external/prjxray-db/artix7/xc7a50t/tilegrid.json",
    "designs": {
        "blinky": ("cal_static", 1),
        "rv_soc": ("cal_static", 1),
        "bram": ("cal_static", 1),
        "rv_mul": ("dspq_cal", 1),
        "rv_big": ("dspq_cal", 1),
        "fir": ("dspq_cal", 1),
        "eth": ("pl_base", 1, 10, "digilent_arty", "designs/eth/arty_eth/digilent_arty.xdc"),
    },
    "base_override": {
        "eth": {"bin": ROOT / "build/nextpnr-build/qorperm/nextpnr-himbaechel",
                "chipdb": ROOT / "build/chipdb-cal/on/chipdb-xc7a50t.bin"},
    },
    "period": 5,
    "timers": {
        "cal": {},
        "perm_off": {"bin": ROOT / "build/nextpnr-build/qorperm/nextpnr-himbaechel"},
        "perm": {"bin": ROOT / "build/nextpnr-build/qorperm/nextpnr-himbaechel", "args": ["-o", "lut-perm-timing"]},
        "rcal": {"bin": ROOT / "build/nextpnr-build/qorperm/nextpnr-himbaechel", "args": ["-o", "lut-perm-timing"],
                 "chipdb": ROOT / "build/chipdb-rcal/on/chipdb-xc7a50t.bin"},
    },
    "export_timers": {"cal", "rcal"},
    "skip_types": {"PAD", "PSEUDO_VCC", "PSEUDO_GND"},
    "io_types": {"IOB33_INBUF_EN", "IOB33_OUTBUF", "IOB33M_INBUF_EN", "IOB33M_OUTBUF", "IOB33S_INBUF_EN", "IOB33S_OUTBUF"},
    "carry_re": r"^(.*)\$split\$muxcy(\d+)\$PACKED_CARRY4\$$",
    "intcell_suffixes": ("$intcell$IBUF", "$intcell$OBUF"),
    "lut_types": {"LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6"},
    "lutram_macros": {"RAM32M": {"6": "RAM{l}_D1", "5": "RAM{l}"}},
    "bufg_ports": {"BUFG": {"I0": "I", "O": "O"}, "BUFR": {"I": "I", "O": "O", "CE": "CE", "CLR": "CLR"}},
    "new_prefix": "xr_",
    "lutram_types": {"RAMD32", "RAMS32", "RAMD64E", "RAMS64E"},
    "lutram_mode": "macro",
    "param_map": {"RAMD32": {"INIT": "INIT", "IS_WCLK_INVERTED": "IS_CLK_INVERTED"}},
    "lutram_full": False,
    "lutram_macros_full": {
        "RAM64M": {"6LUT": "RAM{l}"},
        "RAM64X1S": {"6LUT": "SP"},
        "RAM256X1S": {"6LUT": "RAMS64E_{l}", "F7AMUX": "F7.A", "F7BMUX": "F7.B", "F8MUX": "F8"},
    },
    "lutram_pins_full": {
        "RAMS64E": {**{f"RADR{i}": f"ADR{i}" for i in range(6)}, **{f"WADR{i}": None for i in range(6)}},
    },
}


def dinfo(design):
    v = CONFIG["designs"][design]
    if len(v) == 2:
        return {"variant": v[0], "seed": v[1], "period": CONFIG["period"], "top": qor_bench.CONFIG["designs"][design]["top"],
                "xdc": qor_bench.CONFIG["out"] / "src" / f"{design}_{qor_bench.ptag(CONFIG['period'])}" / "constraints.xdc"}
    return {"variant": v[0], "seed": v[1], "period": v[2], "top": v[3], "xdc": ROOT / v[4]}


def name_of(design, chipdb="cal"):
    i = dinfo(design)
    tag = "" if chipdb == "cal" else f"_{chipdb}"
    return f"{design}_{qor_bench.ptag(i['period'])}_{i['variant']}_s{i['seed']}{tag}"


def src_run(design):
    i = dinfo(design)
    return qor_bench.CONFIG["out"] / "oxc7" / i["variant"] / f"{design}_{qor_bench.ptag(i['period'])}" / f"s{i['seed']}"


def say(dry, msg):
    print(f"[{'dry' if dry else 'run'}] {msg}")


def rerun_nextpnr(design, chipdb, dry):
    tm = dict(CONFIG["base_override"].get(design, {}))
    tm.update(CONFIG["timers"][chipdb])
    tm["chipdb"] = CONFIG["timers"][chipdb].get("chipdb") or CONFIG["base_override"].get(design, {}).get("chipdb")
    run = src_run(design)
    st = json.loads((run / "status.json").read_text())
    out = CONFIG["out"] / "npr" / name_of(design, chipdb)
    if (out / "done.json").exists():
        return out
    cmd = list(st["cmd"])
    rep = {"--write": str(out / "routed.json"), "--report": str(out / "report.json")}
    new = [cmd[0]]
    i = 1
    while i < len(cmd):
        a = cmd[i]
        if a in rep:
            new += [a, rep[a]]
            i += 2
            continue
        if a == "-o" and cmd[i + 1].startswith("fasm="):
            new += ["-o", f"fasm={out / 'npr.fasm'}"]
            i += 2
            continue
        if a == "--chipdb" and tm.get("chipdb"):
            new += [a, str(tm["chipdb"])]
            i += 2
            continue
        new.append(a)
        i += 1
    if tm.get("bin"):
        new[0] = str(tm["bin"])
    new += list(tm.get("args", [])) + ["--sdf", str(out / "npr.sdf")]
    say(dry, f"nextpnr --sdf {out.relative_to(ROOT)}")
    if dry:
        return out
    out.mkdir(parents=True, exist_ok=True)
    env = dict(__import__("os").environ, OFX_NEXTPNR_BIN=new[0])
    with open(out / "nextpnr.log", "w") as lf:
        rc = subprocess.run([str(CONFIG["npwait"])] + new[1:], stdout=lf, stderr=subprocess.STDOUT, env=env).returncode
    if rc:
        raise SystemExit(f"nextpnr failed rc={rc}: {out / 'nextpnr.log'}")
    top = dinfo(design)["top"]
    same = fasm_body(out / "npr.fasm") == fasm_body(run / f"{top}.fasm")
    (out / "done.json").write_text(json.dumps({"cmd": new, "fasm_identical_to_source": same, "source": str(run),
                                               "chipdb": chipdb}, indent=1) + "\n")
    return out


def fasm_body(path):
    return sorted(ln for ln in Path(path).read_text().splitlines() if not ln.startswith("#"))


def mod_of(j):
    return j["modules"][next(iter(j["modules"]))]


class Netlist:
    def __init__(self, syn_json, routed_json, top):
        self.y = json.loads(Path(syn_json).read_text())
        self.ym = self.y["modules"][top]
        self.n = mod_of(json.loads(Path(routed_json).read_text()))
        self.ycells = self.ym["cells"]
        self.ncells = self.n["cells"]
        self.nbit_name = {}
        for nm, net in self.n["netnames"].items():
            for b in net["bits"]:
                self.nbit_name.setdefault(b, nm)
        self.ybit_by_name = {}
        for nm, net in self.ym["netnames"].items():
            bits = net["bits"]
            off = net.get("offset", 0)
            if len(bits) == 1:
                self.ybit_by_name.setdefault(nm, bits[0])
            for i, b in enumerate(bits):
                self.ybit_by_name.setdefault(f"{nm}[{i + off}]", b)
        self.next_bit = 1 + max([b for c in self.ycells.values() for v in c["connections"].values() for b in v
                                 if isinstance(b, int)] + [b for v in self.ym["netnames"].values() for b in v["bits"]
                                                           if isinstance(b, int)])
        self.first_new = self.next_bit
        self.map_cells()
        self.find_drivers()

    def orig(self, nname, c):
        if nname in self.ycells:
            return nname, "cell"
        m = re.match(CONFIG["carry_re"], nname)
        if c["type"] == "CARRY4" and m and m.group(1) in self.ycells:
            return None, "new"
        for s in CONFIG["intcell_suffixes"]:
            if nname.endswith(s) and nname[:-len(s)] in self.ycells:
                return nname[:-len(s)], "cell"
        if "/" in nname and nname.rsplit("/", 1)[0] in self.ycells:
            if CONFIG["lutram_mode"] == "prims" and self.ycells[nname.rsplit("/", 1)[0]]["type"] in CONFIG["lutram_macros"]:
                return None, "new"
            return nname.rsplit("/", 1)[0], "macro"
        return None, "new"

    def map_cells(self):
        self.split_carry = {m.group(1) for n, c in self.ncells.items() if c["type"] == "CARRY4"
                            for m in [re.match(CONFIG["carry_re"], n)] if m and m.group(1) in self.ycells}
        self.split_carry |= {n.rsplit("/", 1)[0] for n in self.ncells if "/" in n and n.rsplit("/", 1)[0] in self.ycells
                             and CONFIG["lutram_mode"] == "prims"
                             and self.ycells[n.rsplit("/", 1)[0]]["type"] in CONFIG["lutram_macros"]}
        self.ydriver = {}
        for yc, c in self.ycells.items():
            for p, bits in c["connections"].items():
                if c.get("port_directions", {}).get(p) == "output":
                    for b in bits:
                        self.ydriver[b] = yc
        self.cmap = {}
        self.vname = {}
        k = 0
        for nname, c in self.ncells.items():
            if c["type"] in CONFIG["skip_types"]:
                self.cmap[nname] = (None, "skip")
                continue
            yc, kind = self.orig(nname, c)
            if kind == "new" and c["type"] in CONFIG["io_types"]:
                self.cmap[nname] = (None, "skip")
                self.io_kept = getattr(self, "io_kept", 0) + 1
                continue
            if kind == "new":
                yc = f"{CONFIG['new_prefix']}{k}"
                k += 1
            elif kind == "cell" and c["attributes"].get("X_ORIG_TYPE") in CONFIG["lut_types"] and                     self.ycells[yc]["type"] != c["attributes"]["X_ORIG_TYPE"]:
                kind = "retyped"
            self.cmap[nname] = (yc, kind)
            self.vname[nname] = yc
        self.warn_srl_split()

    def warn_srl_split(self):
        """Log only: a yosys SRL that maps onto more than one nextpnr cell (e.g. a cascade split over two LUTs) is
        exported as one cell, and place.txt then lists it once per nextpnr cell, so the import keeps the last bel."""
        by_y = defaultdict(list)
        for nname, (yc, kind) in self.cmap.items():
            if kind in ("cell", "retyped", "macro") and yc in self.ycells and self.ycells[yc]["type"].startswith("SRL"):
                by_y[yc].append(nname)
        for yc, ns in sorted(by_y.items()):
            if len(ns) > 1:
                bels = [self.ncells[n]["attributes"].get("NEXTPNR_BEL", "-") for n in ns]
                print(f"xroute WARNING: yosys {self.ycells[yc]['type']} {yc} maps onto {len(ns)} nextpnr cells "
                      f"({', '.join(bels)}); the export keeps one cell and the import places it at the last bel",
                      file=sys.stderr)

    def oport(self, nname, port):
        c = self.ncells[nname]
        yc, kind = self.cmap[nname]
        if kind == "cell" and self.ycells[yc]["type"] in CONFIG["bufg_ports"]:
            return CONFIG["bufg_ports"][self.ycells[yc]["type"]].get(port)
        v = c["attributes"].get(f"X_ORIG_PORT_{port}")
        if v is None:
            return None
        return v.split()[0]

    @staticmethod
    def split_port(op):
        m = re.match(r"^(.*)\[(\d+)\]$", op)
        return (m.group(1), int(m.group(2))) if m else (op, 0)

    def ybit(self, yc, op):
        base, i = self.split_port(op)
        conn = self.ycells[yc]["connections"].get(base)
        if conn is None or i >= len(conn):
            return None
        return conn[i]

    def find_drivers(self):
        self.driver = {}
        self.users = defaultdict(list)
        for nname, c in self.ncells.items():
            for p, bits in c["connections"].items():
                if not bits:
                    continue
                if c["port_directions"].get(p) == "output":
                    self.driver[bits[0]] = (nname, p)
                else:
                    self.users[bits[0]].append((nname, p))
        self.canon = {}
        self.stats = Counter()
        for b in set(self.driver) | set(self.users):
            self.canon[b] = self.canon_of(b)

    def canon_of(self, b):
        d = self.driver.get(b)
        if d is None:
            self.stats["undriven"] += 1
            return self.ybit_by_name.get(self.nbit_name.get(b), "x")
        nname, p = d
        t = self.ncells[nname]["type"]
        if t == "PSEUDO_GND":
            return "0"
        if t == "PSEUDO_VCC":
            return "1"
        yc, kind = self.cmap[nname]
        if kind in ("cell", "retyped"):
            op = self.oport(nname, p)
            yb = self.ybit(yc, op) if op else None
            if yb is not None:
                return yb
        if kind == "macro":
            yb = self.ybit_by_name.get(self.nbit_name.get(b))
            if yb is not None:
                return yb
            self.stats["macro_out_unnamed"] += 1
        if kind == "new":
            yb = self.ybit_by_name.get(self.nbit_name.get(b))
            if yb is not None and self.ydriver.get(yb) in self.split_carry:
                self.stats["carry_out_named"] += 1
                return yb
            nb = self.next_bit
            self.next_bit += 1
            return nb
        if kind == "skip":
            yb = self.ybit_by_name.get(self.nbit_name.get(b))
            if yb is not None:
                return yb
        self.stats["driver_unmapped"] += 1
        nb = self.next_bit
        self.next_bit += 1
        return nb

    def rewire(self):
        changes = []
        for nname, c in self.ncells.items():
            yc, kind = self.cmap[nname]
            if kind != "cell":
                continue
            for p, bits in c["connections"].items():
                if not bits or c["port_directions"].get(p) == "output":
                    continue
                op = self.oport(nname, p)
                if not op:
                    self.stats["in_port_unmapped"] += 1
                    continue
                yb = self.ybit(yc, op)
                want = self.canon[bits[0]]
                if (yb in ("0", "1") or yb is None) and want in ("0", "1"):
                    self.stats["pin_const_kept"] += 1
                    continue
                if yb == want:
                    self.stats["pin_same"] += 1
                    continue
                kind2 = "to_new" if isinstance(want, int) and want >= self.first_new else "to_existing"
                self.stats[f"pin_rewire_{kind2}"] += 1
                changes.append((yc, op, yb, want, kind2))
        return changes

    SRL_ADDR = {"SRLC32E": [("A", i) for i in range(5)], "SRL16E": [(f"A{i}", 0) for i in range(4)]}

    def srl_address_from_bitstream(self, cells):
        """A constant SRL address bit takes the constant nextpnr routed to its LUT pin. rewire() keeps the yosys constant
        wherever both sides are constant; for an SRL that can be a different shift length: fir's SRLC32E has A = 3 and its
        Q31 feeding an SRL16E, nextpnr dropped the cascade, drives that SRL16E from O6 and ties A2..A6 to VCC (the 32nd
        tap), and the export, which rewires the SRL16E to Q, then had a 4 + 4 chain where the bitstream has 32 + 4.
        Only constant-to-constant bits change, so the cell's function becomes the bitstream's."""
        for nname, c in self.ncells.items():
            yc, kind = self.cmap[nname]
            if kind != "cell" or yc not in cells or cells[yc]["type"] not in self.SRL_ADDR:
                continue
            for i, (port, j) in enumerate(self.SRL_ADDR[cells[yc]["type"]]):
                bits = c["connections"].get(f"A{i + 2}")
                conn = cells[yc]["connections"].get(port)
                if not bits or not conn or j >= len(conn):
                    continue
                phys = self.canon.get(bits[0])
                if phys in ("0", "1") and conn[j] in ("0", "1") and conn[j] != phys:
                    conn[j] = phys
                    self.stats["srl_address_bit_from_bitstream"] += 1

    def build(self):
        changes = self.rewire()
        cells = {k: v for k, v in json.loads(json.dumps(self.ycells)).items() if k not in self.split_carry}
        for yc, op, old, want, _ in changes:
            base, i = self.split_port(op)
            conn = cells[yc]["connections"].setdefault(base, [])
            if i >= len(conn):
                self.stats["port_added"] += 1
                conn.extend(["x"] * (i + 1 - len(conn)))
            cells[yc]["connections"][base][i] = want
        self.srl_address_from_bitstream(cells)
        for nname, c in self.ncells.items():
            yc, kind = self.cmap[nname]
            if kind not in ("new", "retyped"):
                continue
            t = c["attributes"].get("X_ORIG_TYPE")
            conns, dirs = {}, {}
            for p, bits in c["connections"].items():
                op = self.oport(nname, p)
                if not op or not bits:
                    continue
                conns[op] = [self.canon[bits[0]]]
                dirs[op] = c["port_directions"][p]
            params = {}
            if t in CONFIG["lut_types"]:
                k = int(t[3:])
                init = c["parameters"].get("INIT", "0")
                params["INIT"] = init[-(1 << k):].rjust(1 << k, "0")
            else:
                pm_ = CONFIG["param_map"].get(t)
                params = dict(c["parameters"]) if pm_ is None else                     {pm_[k]: v for k, v in c["parameters"].items() if k in pm_}
            cells[yc] = {"hide_name": 0, "type": t, "parameters": params, "attributes": {}, "port_directions": dirs,
                         "connections": conns}
            self.stats[f"{kind}_{t}"] += 1
        mod = dict(self.ym)
        mod["cells"] = cells
        return mod, changes

    def vpin(self, nname, p):
        yc, kind = self.cmap[nname]
        if kind not in ("cell", "new", "retyped"):
            return None
        op = self.oport(nname, p)
        return f"{yc}/{op}" if op else None


def lock_pins(c):
    pairs = []
    for k, v in c["attributes"].items():
        m = re.match(r"^X_ORIG_PORT_(A[1-6])$", k)
        if m and re.match(r"^I[0-5]$", v):
            pairs.append(f"{v}:{m.group(1)}")
    return sorted(pairs)


def tile_names():
    tg = json.loads(CONFIG["tilegrid"].read_text())
    return {(v["grid_x"], v["grid_y"]): k for k, v in tg.items()}


def net_pips(routing, tiles):
    t = routing.split(";")
    pips = []
    for i in range(0, len(t) - 2, 3):
        p = t[i + 1]
        if not p:
            continue
        xy, dst, src = p.split("/")
        if "." in dst or "." in src:
            continue
        x, y = map(int, re.match(r"X(\d+)Y(\d+)", xy).groups())
        pips.append(f"{tiles[(x, y)]}/{src}/{dst}")
    return pips


def lr_leaf_type(mt, sub):
    if sub.startswith("F7"):
        return "MUXF7"
    if sub.startswith("F8"):
        return "MUXF8"
    return "RAMD64E" if mt == "RAM64M" else "RAMS64E"


def write_lutram_full(d, nl, macros_lr, io_lr, unmapped_lr):
    (d / "macros_lr.txt").write_text("".join(f"{{{m}}} " + " ".join(f"{{{s}}} {b}" for s, b in v) + "\n"
                                             for m, v in macros_lr.items()))
    (d / "io_lr.txt").write_text("".join(f"{{{c}}} {s}\n" for c, s in io_lr))
    sub_of = {bel: (m, s) for m, v in macros_lr.items() for s, bel in v}
    pinmap = {}
    for nname, c in nl.ncells.items():
        yc, kind = nl.cmap[nname]
        if kind != "macro" or c["attributes"].get("NEXTPNR_BEL") not in sub_of:
            continue
        m, s = sub_of[c["attributes"]["NEXTPNR_BEL"]]
        if m != yc:
            continue
        ren = CONFIG["lutram_pins_full"].get(lr_leaf_type(nl.ycells[yc]["type"], s), {})
        for p in c["connections"]:
            op = nl.oport(nname, p)
            if op in ren:
                op = ren[op]
            if op:
                pinmap.setdefault(f"{yc}/{s}/{op}", [nname, p])
    (d / "pinmap_lr.json").write_text(json.dumps(pinmap))
    types = Counter(nl.ycells[m]["type"] for m in macros_lr)
    subs = Counter(nl.ycells[m]["type"] for m, v in macros_lr.items() for _ in v)
    (d / "export_lr.json").write_text(json.dumps({"macros": dict(types), "subcells": dict(subs), "io": len(io_lr),
                                                  "unmapped": dict(unmapped_lr), "pins": len(pinmap)}, indent=1) + "\n")


def drop_unloaded_q31(mod):
    """Q31 (the cascade output) of an SRLC32E whose net nothing reads is disconnected: with a net on it Vivado treats the
    cell as the head of a cascade and allows it in the A LUT only, so a shift register nextpnr put in another letter
    cannot be placed there (fir with dsp_pipeline: 14 cells refused). The pin drives nothing, so the netlist's function
    is unchanged. Returns the number of pins disconnected."""
    readers = Counter()
    for c in mod["cells"].values():
        dirs = c.get("port_directions", {})
        for p, bits in c.get("connections", {}).items():
            if dirs.get(p) != "output":
                readers.update(b for b in bits if not isinstance(b, str))
    for p in mod.get("ports", {}).values():
        if p.get("direction") in ("output", "inout"):
            readers.update(b for b in p.get("bits", []) if not isinstance(b, str))
    n = 0
    for c in mod["cells"].values():
        q = c.get("connections", {}).get("Q31") if c.get("type") == "SRLC32E" else None
        if q and all(not isinstance(b, str) and readers[b] == 0 for b in q):
            del c["connections"]["Q31"]
            n += 1
    return n


def keep_short_srl(mod):
    """DONT_TOUCH on an SRLC32E whose A[4] is tied to 0 and whose Q31 is not connected: place_design turns such a cell
    into an SRL16E and moves it to another LUT of its slice although the import fixed its bel; its data input then takes
    the X pin nextpnr gave to a flip-flop of that letter (fir: DRC 18-608 "SLICE_..A5LUT cannot be used as a
    route-through for net .. because a RAM or shift register is placed there"). DONT_TOUCH keeps the cell as it is; the
    netlist's function is unchanged. Returns the number of cells marked."""
    n = 0
    for c in mod["cells"].values():
        conns = c.get("connections", {})
        if c.get("type") == "SRLC32E" and not conns.get("Q31"):
            a = conns.get("A", [])
            if len(a) == 5 and a[4] == "0":
                c["parameters"]["DONT_TOUCH"] = "TRUE"
                n += 1
    return n


def _init_int(v):
    try:
        return int(v, 2) if isinstance(v, str) else int(v)
    except ValueError:
        return None


def keep_latch_g_inverters(mod):
    """DONT_TOUCH on a LUT1 inverter whose every load is a latch G pin: link_design pushes it into the latch
    (IS_G_INVERTED; "Pushed 4 inverter(s) to 4 load pin(s)"), so the LUT1 the import places is gone (boundtop:
    verify_all missing 4). With DONT_TOUCH Vivado keeps it; the netlist's function is unchanged. Returns the number of
    cells marked."""
    loads = defaultdict(list)
    for c in mod["cells"].values():
        dirs = c.get("port_directions", {})
        for p, bits in c.get("connections", {}).items():
            if dirs.get(p) != "output":
                for b in bits:
                    if not isinstance(b, str):
                        loads[b].append((c["type"], p))
    for p in mod.get("ports", {}).values():
        if p.get("direction") in ("output", "inout"):
            for b in p.get("bits", []):
                if not isinstance(b, str):
                    loads[b].append(("PORT", None))
    n = 0
    for c in mod["cells"].values():
        if c.get("type") != "LUT1" or (_init_int(c.get("parameters", {}).get("INIT", "")) or 0) & 3 != 1:
            continue
        o = c.get("connections", {}).get("O", [None])[0]
        ls = loads.get(o, []) if not isinstance(o, str) else []
        if ls and all(t in ("LDCE", "LDPE") and p == "G" for t, p in ls):
            c["parameters"]["DONT_TOUCH"] = "TRUE"
            n += 1
    return n


def xdc_attribute_properties(mod, xdc_text):
    """The design attributes an XDC selects cells by (the KEY of every KEY == / != / =~ / !~ term in a -filter, other
    than the reference tool's own cell properties) are written onto the cells as properties, which write_edif keeps
    (it drops attributes): a cell's own attribute or, for a flip-flop / latch, the attribute of the net on its Q (the
    reference tool's synthesis carries an attribute written on a reg to the reg's flip-flops; yosys keeps it on the net).
    "true" / "false" are written as TRUE / FALSE. A cell that already has a parameter of that name keeps it. Without
    this such a selector (LiteX: mr_ff, ars_ff1, ars_ff2) matches nothing in the import, so the two tools would read
    one XDC as two constraint sets. Returns {key: cells marked}; an XDC without such a filter changes nothing."""
    text = "\n".join(line.split("#", 1)[0] for line in xdc_text.splitlines())
    keys = set()
    for m in re.finditer(r"-filter\s+(\{[^}]*\}|\"[^\"]*\")", text):
        for k in re.findall(r"([A-Za-z_][\w.]*)\s*(?:==|!=|=~|!~)", m.group(1)):
            if k not in CONFIG["builtin_cell_props"]:
                keys.add(k)
    if not keys:
        return {}

    def value(v):
        if isinstance(v, str):
            v = v[:-1] if v.endswith(" ") and re.fullmatch(r"[01xz]+ ", v) else v
            if re.fullmatch(r"[01]{32}", v):
                return str(int(v, 2))
            return v.upper() if v.lower() in ("true", "false") else v
        return str(v)

    q_attrs = {}
    for nn in mod.get("netnames", {}).values():
        found = {k: nn["attributes"][k] for k in keys if k in nn.get("attributes", {})}
        if found:
            for b in nn["bits"]:
                if not isinstance(b, str):
                    q_attrs.setdefault(b, {}).update(found)
    marked = Counter()
    for c in mod["cells"].values():
        got = {k: v for k, v in c.get("attributes", {}).items() if k in keys}
        if c.get("type") in ("FDRE", "FDSE", "FDCE", "FDPE", "LDCE", "LDPE"):
            for b in c.get("connections", {}).get("Q", []):
                for k, v in q_attrs.get(b, {}).items():
                    got.setdefault(k, v)
        for k, v in got.items():
            if k not in c.setdefault("parameters", {}):
                c["parameters"][k] = value(v)
                marked[k] += 1
    return dict(marked)


def export(design, npr, dry, chipdb="cal"):
    name = name_of(design, chipdb)
    d = CONFIG["out"] / "src" / name
    if (d / "export.json").exists():
        return d
    say(dry, f"export {d.relative_to(ROOT)}")
    if dry:
        return d
    run = src_run(design)
    st = json.loads((run / "status.json").read_text())
    syn_json = Path(st["cmd"][st["cmd"].index("--json") + 1])
    top = dinfo(design)["top"]
    nl = Netlist(syn_json, npr / "routed.json", top)
    mod, changes = nl.build()
    q31 = drop_unloaded_q31(mod)
    if q31:
        nl.stats["q31_disconnected"] = q31
    nsrl = keep_short_srl(mod)
    if nsrl:
        nl.stats["dont_touch_srl_a4_0"] = nsrl
    ninv = keep_latch_g_inverters(mod)
    if ninv:
        nl.stats["dont_touch_latch_g_inverter"] = ninv
    props = xdc_attribute_properties(mod, Path(dinfo(design)["xdc"]).read_text())
    if props:
        nl.stats["xdc_attribute_properties"] = props
    d.mkdir(parents=True, exist_ok=True)
    yj = dict(nl.y)
    yj["modules"] = {top: mod}
    (d / "netlist.json").write_text(json.dumps(yj))
    subprocess.run([tool("yosys"), "-q", "-p", f"read_json {d / 'netlist.json'}; delete t:$scopeinfo t:$print; "
                    f"write_edif -pvector bra {d / 'netlist.edf'}"], check=True)
    edif_lib_fix.fix(d / "netlist.edf")
    (d / "top.txt").write_text(top + "\n")
    (d / "constraints.xdc").write_text(Path(dinfo(design)["xdc"]).read_text())
    place, macros, lpins = [], defaultdict(list), []
    full = CONFIG["lutram_full"]
    macros_lr, io_lr, unmapped_lr = defaultdict(list), [], Counter()
    for nname, c in nl.ncells.items():
        yc, kind = nl.cmap[nname]
        bel = c["attributes"].get("NEXTPNR_BEL")
        if full and bel and c["type"] in CONFIG["io_types"] and kind in ("cell", "retyped"):
            if mod["cells"].get(yc, {}).get("type") in ("OBUF", "OBUFT") and \
                    mod["cells"][yc]["connections"].get("I") == ["x"]:
                nl.stats["io_lr_undriven_obuf"] += 1
                continue
            io_lr.append((yc, bel.split("/")[0]))
        sc = re.match(r"^(.*)\$subcell\$(IBUF|OBUFT)$", nname) if full and bel and kind == "skip" else None
        if sc and sc.group(1) in nl.ycells and nl.ycells[sc.group(1)]["type"] == "IOBUF":
            io_lr.append((f"{sc.group(1)}/{sc.group(2)}", bel.split("/")[0]))
        if kind == "skip" or not bel or c["type"] in CONFIG["io_types"]:
            continue
        site, b = bel.split("/")
        if kind == "macro":
            mt = nl.ycells[yc]["type"]
            rule = CONFIG["lutram_macros"].get(mt)
            m = re.match(r"^([A-D])([56])LUT$", b)
            if rule and m:
                macros[yc].append((rule[m.group(2)].format(l=m.group(1)), bel))
            elif full:
                rule = CONFIG["lutram_macros_full"].get(mt, {})
                ml = re.match(r"^([A-D])(6LUT)$", b)
                sub = rule.get(ml.group(2)).format(l=ml.group(1)) if ml and ml.group(2) in rule else rule.get(b)
                if sub:
                    macros_lr[yc].append((sub, bel))
                elif mt not in CONFIG["lutram_macros"]:
                    unmapped_lr[f"{mt}:{b}"] += 1
            continue
        if c["type"] == "BUFGCTRL":
            place.append((yc, site))
            continue
        place.append((yc, bel))
        if c["attributes"].get("X_ORIG_TYPE") in CONFIG["lut_types"]:
            lp = lock_pins(c)
            if lp:
                lpins.append((yc, lp))
    tiles = tile_names()
    routes, const = [], []
    for nm, net in nl.n["netnames"].items():
        r = net["attributes"].get("ROUTING")
        if not r or not net["bits"]:
            continue
        pips = net_pips(r, tiles)
        if not pips:
            continue
        b = net["bits"][0]
        canon = nl.canon.get(b)
        if canon in ("0", "1"):
            const.append((canon, nm, pips))
            continue
        ident = None
        for u, p in nl.users.get(b, []):
            if nl.cmap[u][1] in ("cell", "new", "retyped"):
                ident = nl.vpin(u, p)
                if ident:
                    break
        if ident is None and b in nl.driver:
            ident = nl.vpin(*nl.driver[b])
        routes.append((ident or "-", nm, pips))
    ram = {nl.vname[n] for n, c in nl.ncells.items() if c["attributes"].get("X_ORIG_TYPE") in CONFIG["lutram_types"]}
    place.sort(key=lambda cb: (cb[0] not in ram, not re.search(r"/D[56]LUT$", cb[1])))
    (d / "place.txt").write_text("".join(f"{{{c}}} {b}\n" for c, b in place))
    (d / "macros.txt").write_text("".join(f"{{{m}}} " + " ".join(f"{{{s}}} {b}" for s, b in v) + "\n"
                                          for m, v in macros.items()))
    (d / "lockpins.txt").write_text("".join(f"{{{c}}} {{{' '.join(lp)}}}\n" for c, lp in lpins))
    (d / "routes.txt").write_text("".join(f"{{{i}}} {{{nm}}} {' '.join(p)}\n" for i, nm, p in routes))
    (d / "const_routes.txt").write_text("".join(f"{v} {{{nm}}} {' '.join(p)}\n" for v, nm, p in const))
    (d / "names.json").write_text(json.dumps(nl.vname))
    sub_of = {bel: s for v in macros.values() for s, bel in v}
    pinmap = {}
    for nname, c in nl.ncells.items():
        yc, kind = nl.cmap[nname]
        if kind == "skip":
            continue
        vc = yc
        if kind == "macro":
            s = sub_of.get(c["attributes"].get("NEXTPNR_BEL"))
            if not s:
                continue
            vc = f"{yc}/{s}"
        for p in c["connections"]:
            op = nl.oport(nname, p)
            if op:
                pinmap.setdefault(f"{vc}/{op}", [nname, p])
    (d / "pinmap.json").write_text(json.dumps(pinmap))
    if full:
        write_lutram_full(d, nl, macros_lr, io_lr, unmapped_lr)
    info = {"stats": dict(nl.stats), "place": len(place), "macros": len(macros), "lockpins": len(lpins),
            "routes": len(routes), "routes_unidentified": sum(1 for i, _, _ in routes if i == "-"),
            "const_nets": len(const), "pips": sum(len(p) for _, _, p in routes),
            "rewires_to_existing": [(a, b, str(c), str(e)) for a, b, c, e, k in changes if k == "to_existing"][:50],
            "from": str(run), "npr": str(npr)}
    (d / "export.json").write_text(json.dumps(info, indent=1) + "\n")
    return d


def main():
    ap = argparse.ArgumentParser(description="Time nextpnr's complete implementation (placement and routing) in Vivado: "
                                             "export the netlist as nextpnr implemented it, every cell's BEL, LUT pin "
                                             "mapping and every net's pips; compare per arc and per path")
    ap.add_argument("--designs", nargs="+", default=list(CONFIG["designs"]))
    ap.add_argument("--chipdb", default="cal")
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    dry = CONFIG["dry_run"] and not a.run
    names = []
    for d in a.designs:
        if a.prep:
            npr = rerun_nextpnr(d, a.chipdb, dry)
            if a.chipdb in CONFIG["export_timers"]:
                export(d, npr, dry, a.chipdb)
        names.append(name_of(d, a.chipdb))
    print("names: " + " ".join(names))


if __name__ == "__main__":
    main()
