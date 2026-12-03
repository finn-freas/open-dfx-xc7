"""Self-test of flow/b2n_lutram.py (LUT-RAM in the bitstream decoder and in `equiv.py bits`).

Unit part (no tools, a few seconds): the memory copies of netlist primitives and of the cells fasm2bels decodes must be
the same where the hardware is the same (four RAM64X1S packed into one slice = one decoded RAM64M; RAM32X1D = two
decoded RAM64X1S with a tied address bit and the DP copy written at the D LUT's address; RAM32M INIT interleaving as
fasm2bels un-interleaves the LUT INIT nextpnr writes) and must differ for a wrong INIT, a swapped address bit, a wrong
write enable, a wrong write address and a half INIT.  The decoder checks must flag a slice whose data or A6 pin is not
what the decoded primitive assumes and accept one where it is.

End-to-end part (--e2e PROJECT_DIR ..., each an `ofx build` of a LUT-RAM design with build/impl/<top>.bit, .json,
_routed.json): `equiv.py bits` on the real decode must be PROVEN, and on the same decode with one RAM cell's INIT bit
flipped, two of its address pins swapped, or its write enable replaced by another net must not be PROVEN.

  toolchain/fasm2bels/venv/bin/python flow/b2n_lutram_check.py                 (exit status 0 = all pass)
  python3 flow/b2n_lutram_check.py --e2e build/b2nlut/repro/ram64x1s ...      (runs bit2netlist + EQY)
"""
import argparse
import copy
import json
import re
import shutil
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b2n_lutram as L

STUBS = ("rr_graph rr_graph.capnp rr_graph.capnp.graph2 fpga_interchange fpga_interchange.interchange_capnp "
         "fpga_interchange.logical_netlist fpga_interchange.physical_netlist")


def stub(n):
    m = types.ModuleType(n)

    def ga(a):
        if a.startswith("__"):
            raise AttributeError(a)
        return type(a, (), {})
    m.__getattr__ = ga
    m.__path__ = []
    sys.modules.setdefault(n, m)


for _n in STUBS.split():
    stub(_n)

OK = True


def check(name, cond):
    global OK
    OK &= bool(cond)
    print(f"{'ok  ' if cond else 'FAIL'} {name}")


def cell(typ, conn, params, dirs_out):
    return {"type": typ, "parameters": dict(params), "attributes": {}, "connections": {k: list(v) for k, v in conn.items()},
            "port_directions": {k: ("output" if k in dirs_out else "input") for k in conn}}


def module(cells, out_bits):
    return {"cells": copy.deepcopy(cells), "ports": {"out": {"direction": "output", "bits": list(out_bits)}},
            "netnames": {}}


def canon_sig(m, locate, physical=False):
    st = L.canon(m, locate, physical)
    sig = {n: (c["parameters"]["DEPTH"], c["parameters"]["INIT"], c["parameters"]["IS_IN_INVERTED"], c["parameters"]["ABITS"],
               json.dumps(c["connections"], sort_keys=True))
           for n, c in m["cells"].items() if c["type"] == L.LRAM}
    return sig, st


def gold_loc(table):
    cells = {f"{n}/{sub}": {"attributes": {"NEXTPNR_BEL": bel}} for (n, sub), bel in table.items()}
    return L.gold_locator(cells)


def h(v, n=64):
    return format(v, f"0{n}b")


WE, WCLK = 90, 91
INITS = [0x0123456789ABCDEF, 0xFEDCBA9876543210, 0x00FF00FF0F0F0F0F, 0xDEADBEEFCAFEF00D]


def x1s_vs_64m(mutate=None):
    """Four RAM64X1S at one address, packed by nextpnr into A6..D6 of SLICE_X0Y1, against the decoded RAM64M."""
    addr = [10, 11, 12, 13, 14, 15]
    gold = {}
    for i in range(4):
        conn = {f"A{k}": [addr[k]] for k in range(6)}
        conn.update({"D": [20 + i], "O": [30 + i], "WE": [WE], "WCLK": [WCLK]})
        gold[f"g{i}"] = cell("RAM64X1S", conn, {"INIT": h(INITS[i])}, {"O"})
    loc = gold_loc({(f"g{i}", "ADDR"): f"SLICE_X0Y1/{'ABCD'[i]}6LUT" for i in range(4)})
    gconn = {f"ADDR{p}": list(addr) for p in "ABCD"}
    gconn.update({f"DI{p}": [20 + i] for i, p in enumerate("ABCD")})
    gconn.update({f"DO{p}": [30 + i] for i, p in enumerate("ABCD")})
    gconn.update({"WE": [WE], "WCLK": [WCLK]})
    params = {f"INIT_{p}": h(INITS[i]) for i, p in enumerate("ABCD")}
    if mutate == "init":
        params["INIT_B"] = h(INITS[1] ^ (1 << 17))
    if mutate == "addr":
        gconn["ADDRC"][0], gconn["ADDRC"][1] = gconn["ADDRC"][1], gconn["ADDRC"][0]
    if mutate == "waddr":
        gconn["ADDRD"][3] = 99
    if mutate == "we":
        gconn["WE"] = [20]
    gate = {"CLBLM_L_X1Y1_SLICE_X0Y1_RAM64M": cell("RAM64M", gconn, params, {"DOA", "DOB", "DOC", "DOD"})}
    a = canon_sig(module(gold, range(30, 34)), loc)
    b = canon_sig(module(gate, range(30, 34)), L.gate_locate, True)
    return a, b


def ram32x1d_vs_two_x1s(tie=0, half_ok=True, phys=True):
    """RAM32X1D (nextpnr: SP folded into the D LUT, DP in the C LUT, 64 deep with A6 tied) against what fasm2bels
    decodes from that slice: RAM64X1S_D and RAM64X1S_C, A5 tied, each reading at its own pins."""
    ini = 0x89ABCDEF
    a, dpra = [10, 11, 12, 13, 14], [40, 41, 42, 43, 44]
    gconn = {f"A{k}": [a[k]] for k in range(5)}
    gconn.update({f"DPRA{k}": [dpra[k]] for k in range(5)})
    gconn.update({"D": [20], "SPO": [30], "DPO": [31], "WE": [WE], "WCLK": [WCLK]})
    gold = {"r": cell("RAM32X1D", gconn, {"INIT": h(ini, 32)}, {"SPO", "DPO"})}
    loc = gold_loc({("r", "ADDR"): "SLICE_X0Y1/D6LUT", ("r", "DP"): "SLICE_X0Y1/C6LUT"})
    lut = (ini << 32) if tie else ini
    if tie and half_ok:
        lut |= ini
    if not half_ok:
        lut = ini << (0 if tie else 32)
    t = str(tie)
    d = {f"A{k}": [a[k]] for k in range(5)}
    d.update({"A5": [t], "D": [20], "O": [30], "WE": [WE], "WCLK": [WCLK]})
    c = {f"A{k}": [dpra[k]] for k in range(5)}
    c.update({"A5": [t], "D": [20], "O": [31], "WE": [WE], "WCLK": [WCLK]})
    gate = {"CLBLM_L_X1Y1_SLICE_X0Y1_RAM64X1S_D": cell("RAM64X1S", d, {"INIT": h(lut)}, {"O"}),
            "CLBLM_L_X1Y1_SLICE_X0Y1_RAM64X1S_C": cell("RAM64X1S", c, {"INIT": h(lut)}, {"O"})}
    return canon_sig(module(gold, [30, 31]), loc), canon_sig(module(gate, [30, 31]), L.gate_locate, phys)


def ram32m_init():
    """nextpnr splits RAM32M INIT_x into the two 32-deep halves of the LUT (DPRi_0 = O5 = even bits, DPRi_1 = O6 = odd
    bits); fasm2bels' munge_ram32m_init must give the netlist's INIT back, and the copies must agree."""
    import fasm2bels.models.clb_models as cm
    res = []
    for v in INITS:
        o5 = sum(((v >> (2 * k)) & 1) << k for k in range(32))
        o6 = sum(((v >> (2 * k + 1)) & 1) << k for k in range(32))
        lut = (o6 << 32) | o5
        back = cm.munge_ram32m_init("64'b" + format(lut, "064b"))
        res.append(int(back.split("'h")[1], 16) == v if "'h" in back else int(back.split("'b")[1], 2) == v)
    return all(res)


class Site:
    def __init__(self, name, features, pins):
        self.site = types.SimpleNamespace(name=name)
        self.features = set(features)
        self.site_wire_to_wire_pkey = {p: p for p in pins}
        self.bels, self.sinks = [], {}

    def has_feature(self, f):
        return f in self.features


def decoder_case(features, src, modes, want_viol, want_net=0):
    pins = set(src)
    site = Site("SLICE_X0Y1", features, pins)
    top = types.SimpleNamespace(find_source_from_sink=lambda s, w: src.get(w), sites=[site])
    logs = []
    fake = types.SimpleNamespace(decode_dram=lambda s: dict(modes), cleanup_slice=lambda t, s: None,
                                 process_slice=lambda t, s: None)
    st = L.patch(fake, log=logs.append)
    fake.cleanup_slice(top, site)
    return st["violations"] == want_viol and st["netlist"] == want_net, st, logs


def unit():
    a, b = x1s_vs_64m()
    check("4 x RAM64X1S packed in one slice = decoded RAM64M (4 copies, same INIT, addresses, data, WE)",
          a[0] == b[0] and len(a[0]) == 4)
    for mut in ("init", "addr", "waddr", "we"):
        a, b = x1s_vs_64m(mut)
        check(f"negative control: decoded RAM64M with a wrong {mut} differs", a[0] != b[0])
    for tie in (0, 1):
        a, b = ram32x1d_vs_two_x1s(tie)
        check(f"RAM32X1D = two decoded RAM64X1S with A5 tied to {tie} (address bit removed, DP written at the D LUT "
              f"address)", a[0] == b[0] and b[1]["bits_reduced"] == 2 and b[1]["wa_from_slice"] == 1)
        a, b = ram32x1d_vs_two_x1s(tie, half_ok=False)
        check(f"negative control: A5 tied to {tie} but the data in the other half of the LUT differs", a[0] != b[0])
    a, b = ram32x1d_vs_two_x1s(0, phys=False)
    check("negative control: without the slice's write address the DP copy differs (fasm2bels' RAM64X1S at C writes "
          "at C)", a[0] != b[0])
    check("RAM32M: fasm2bels un-interleaves the LUT INIT nextpnr writes back to the netlist INIT", ram32m_init())
    m = module({"r": cell("RAM64X1S", {**{f"A{k}": [10 + k] for k in range(6)}, "D": [20], "O": [30], "WE": [WE],
                                       "WCLK": [WCLK]}, {"INIT": h(1)}, {"O"})}, [])
    st = L.canon(m, gold_loc({("r", "ADDR"): "SLICE_X0Y1/D6LUT"}))
    check("a copy whose output drives nothing is dropped", st["dropped_unused"] == 1 and not m["cells"])
    st = L.canon(module({"r": cell("RAM64X1S", {**{f"A{k}": [10 + k] for k in range(6)}, "D": [20], "O": [30],
                                               "WE": [WE], "WCLK": [WCLK]}, {"INIT": h(1)}, {"O"})}, [30]),
                 gold_loc({}))
    check("a copy nextpnr did not place is reported unlocated", st["unlocated"] == ["r:O"])
    f256 = ["DLUT.RAM", "CLUT.RAM", "BLUT.RAM", "ALUT.RAM", "WA7USED", "WA8USED", "ALUT.DI1MUX.AI", "BLUT.DI1MUX.BI",
            "CLUT.DI1MUX.CI"]
    same = {**{f"{l}{i}": f"FF{i}" for l in "ABCD" for i in range(1, 7)}, "AX": "FFX", "CX": "FFX", "BX": "FFY",
            "AI": "FFD", "BI": "FFD", "CI": "FFD", "DI": "FFD"}
    m256 = {l: "RAM256X1S" for l in "ABCD"}
    good, st, _ = decoder_case(f256, same, m256, 0)
    check(f"decoder: RAM256X1S with data on AI/BI/CI from the DI net passes ({st['checks']} checks)", good)
    good, st, logs = decoder_case(f256, {**same, "BI": "FFOTHER"}, m256, 1)
    check("decoder: RAM256X1S whose B LUT takes other data is flagged", good)
    good, st, _ = decoder_case(f256, {**same, "C3": "FFOTHER"}, m256, 1)
    check("decoder: RAM256X1S whose C LUT reads at another address is flagged", good)
    f32 = ["DLUT.RAM", "CLUT.RAM", "BLUT.RAM", "ALUT.RAM"] + [f"{l}LUT.SMALL" for l in "ABCD"]
    s32 = {f"{l}6": 1 for l in "ABCD"}
    good, st, _ = decoder_case(f32, s32, {"D": "RAM32M"}, 0)
    check("decoder: RAM32M with A6 high on all four LUTs passes", good)
    good, st, _ = decoder_case(f32, {**s32, "B6": 0}, {"D": "RAM32M"}, 1)
    check("decoder: RAM32M with A6 low on the B LUT is flagged", good)
    fx1s = ["DLUT.RAM", "CLUT.RAM", "CLUT.DI1MUX.CI"]
    sx = {**{f"D{i}": f"FF{i}" for i in range(1, 7)}, **{f"C{i}": f"G{i}" for i in range(1, 7)}}
    good, st, _ = decoder_case(fx1s, sx, {"C": "RAM64X1S", "D": "RAM64X1S", "A": "LUT", "B": "LUT"}, 0, 6)
    check("decoder: RAM64X1S at C reading at other pins than the D LUT is a netlist difference, not a check failure",
          good)
    fake = types.SimpleNamespace(decode_dram=lambda s: {}, cleanup_slice=lambda t, s: None, process_slice=None)
    st = L.patch(fake, log=lambda s: None)
    site = Site("SLICE_X0Y1", ["DLUT.RAM", "CLKINV", "WEMUX.CE"], [])
    site.bels = [types.SimpleNamespace(module="RAM64M", parameters={}), types.SimpleNamespace(module="LUT6_2",
                                                                                              parameters={})]
    fake.cleanup_slice(types.SimpleNamespace(find_source_from_sink=lambda s, w: None), site)
    check("decoder: CLKINV gives IS_WCLK_INVERTED on the slice's RAM cells only; WEMUX.CE is listed for the xdc",
          site.bels[0].parameters.get("IS_WCLK_INVERTED") == "1'b1" and not site.bels[1].parameters
          and "b2n_site_pips SLICE_X0Y1 {WEMUX:CE}" in L.xdc_lines(st))


def mutate(text, kind):
    """One change to the first LUT-RAM cell of a decoded design.v."""
    m = re.search(r"\n  (RAM\w+) #\((.*?)\n  \) (\S+) \((.*?)\n  \);", text, re.S)
    if not m:
        return None
    params, body = m.group(2), m.group(4)
    if kind == "init":
        p = re.search(r"\.(INIT\w*)\((\d+)'h([0-9A-Fa-f]+)\)", params)
        v = int(p.group(3), 16) ^ 1
        new = params.replace(p.group(0), f".{p.group(1)}({p.group(2)}'h{v:0{len(p.group(3))}x})", 1)
        return text[:m.start(2)] + new + text[m.end(2):]
    if kind == "addr":
        bus = re.search(r"\.ADDR[A-C]\(\{([^}]*)\}\)", body)
        if bus:
            parts = [x.strip() for x in bus.group(1).split(",")]
            k = next(i for i in range(len(parts) - 1, 0, -1) if parts[i] != parts[i - 1] and "'" not in parts[i]
                     and "'" not in parts[i - 1])
            parts[k], parts[k - 1] = parts[k - 1], parts[k]
            new = body.replace(bus.group(0), bus.group(0).split("(")[0] + "({" + ", ".join(parts) + "})", 1)
        else:
            a0 = re.search(r"\.A0\(([^)]*)\)", body).group(1)
            a1 = re.search(r"\.A1\(([^)]*)\)", body).group(1)
            new = body.replace(f".A0({a0})", ".A0(@@)").replace(f".A1({a1})", f".A1({a0})").replace(".A0(@@)", f".A0({a1})")
        return text[:m.start(4)] + new + text[m.end(4):]
    if kind == "we":
        we = re.search(r"\.WE\(([^)]*)\)", body).group(1)
        other = re.search(r"\.(?:D|DIA)\(\{?([^,})]*)", body).group(1).strip()
        return text[:m.start(4)] + body.replace(f".WE({we})", f".WE({other})") + text[m.end(4):]
    return None


def e2e(projects, out_root):
    import equiv
    equiv.CONFIG["dry_run"] = False
    for p in projects:
        p = Path(p).resolve()
        imp = p / "build" / "impl"
        top = next(imp.glob("*_routed.json")).name[:-len("_routed.json")]
        xdc = next((p / "build" / "stage").glob("*.xdc"), None) or next((p / "src").glob("*.xdc"))
        base = Path(out_root).resolve() / p.name
        shutil.rmtree(base, ignore_errors=True)

        def args(out):
            return argparse.Namespace(top=top, json=str(imp / f"{top}.json"), out=str(out), routed=str(imp / f"{top}_routed.json"),
                                      bit=str(imp / f"{top}.bit"), xdc=str(xdc), part="xc7a35tcsg324-1", family="artix7",
                                      icap_sites="", negctl=False, seq=False, run=True)
        rc = equiv.cmd_bits(args(base / "real"))
        rec = json.loads((base / "real" / "equiv.json").read_text())
        check(f"e2e {p.name}: the real decode is PROVEN", rc == 0 and rec["status"] == "PROVEN")
        plain = equiv.b2n_decode
        for kind in ("init", "addr", "we"):
            out = base / kind
            (out / "b2n").mkdir(parents=True)
            src = base / "real" / "b2n"
            for f in ("design.v", "design.fasm", "fasm2bels.log"):
                shutil.copy(src / f, out / "b2n" / f)
            shutil.copy(base / "real" / "b2n.log", out / "b2n.log")
            t = mutate((src / "design.v").read_text(), kind)
            if t is None:
                check(f"e2e {p.name}: mutation {kind} applicable", False)
                continue
            (out / "b2n" / "design.v").write_text(t)
            equiv.b2n_decode = lambda o, a: (o / "b2n" / "design.v", 0.0)
            try:
                rc = equiv.cmd_bits(args(out))
            finally:
                equiv.b2n_decode = plain
            rec = json.loads((out / "equiv.json").read_text())
            check(f"e2e {p.name}: decoded netlist with a wrong {kind} is not proven ({rec['status']})",
                  rc != 0 and rec["status"] != "PROVEN")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--e2e", nargs="*", default=[], help="ofx project directories of LUT-RAM designs (built)")
    ap.add_argument("--out", default="build/b2n_lutram_check", help="work directory of the end-to-end part")
    a = ap.parse_args()
    unit()
    if a.e2e:
        e2e(a.e2e, a.out)
    print("PASS" if OK else "FAIL")
    return 0 if OK else 1


if __name__ == "__main__":
    sys.exit(main())
