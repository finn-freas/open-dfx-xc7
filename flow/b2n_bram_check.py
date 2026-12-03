"""Self-test of flow/b2n_bram.py: fasm2bels' own RAMB36 merge test (bram_models.eligible_for_merge) on a small model
with a known answer.  A RAMB36 tile whose upper-half pin comes through a LUT must be merged when the LUT's INIT is a
buffer of the lower half's source (directly or through a chain of buffers) and must stay two RAMB18 when the LUT
inverts, combines two inputs, buffers another signal, or is not a LUT.  The unpatched merge test must refuse the
buffer case (the qor_bram seed 2 decode, docs/wip/brameq.md).  A tile whose two halves the netlist placed as two RAMB18E1
(keep18) stays two, unless it has a feature only a RAMB36 has.

  toolchain/fasm2bels/venv/bin/python flow/b2n_bram_check.py      (exit status 0 = all pass)
"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b2n_bram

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

BUF3 = 0xFF00FF00FF00FF00
PARAMS = ["IS_CLKARDCLK_INVERTED", "IS_CLKBWRCLK_INVERTED", "IS_ENARDEN_INVERTED", "IS_ENBWREN_INVERTED",
          "IS_RSTRAMARSTRAM_INVERTED", "IS_RSTRAMB_INVERTED", "IS_RSTREGARSTREG_INVERTED", "IS_RSTREGB_INVERTED",
          "DOA_REG", "DOB_REG", "READ_WIDTH_A", "READ_WIDTH_B", "WRITE_WIDTH_A", "WRITE_WIDTH_B", "WRITE_MODE_A",
          "WRITE_MODE_B"]


class Bel:
    def __init__(self, module, name, init=None):
        self.module, self.name, self.parameters = module, name, {}
        if init is not None:
            self.parameters["INIT"] = "64'h%016x" % init


class Site:
    def __init__(self, name, bels=(), pins=()):
        self.site = types.SimpleNamespace(name=name)
        self.bels = list(bels)
        self.site_wire_to_wire_pkey = {}
        self.outputs, self.sources = {}, {}
        self.pins = list(pins)

    def maybe_get_bel(self, name):
        return next((b for b in self.bels if b.name == name), None)


class Top:
    def __init__(self):
        self.sites, self.wire_pkey_to_wire, self.src = [], {}, {}

    def add(self, site, tile="T"):
        for p in site.pins:
            pkey = len(self.wire_pkey_to_wire) + 1
            self.wire_pkey_to_wire[pkey] = f"{tile}_{site.site.name}_{p}"
            site.site_wire_to_wire_pkey[p] = pkey
        self.sites.append(site)
        return site

    def find_sources_from_sink(self, site, wire):
        s = self.src.get((site.site.name, wire))
        return {s} if s else set()

    def find_source_from_sink(self, site, wire):
        s = self.find_sources_from_sink(site, wire)
        return next(iter(s), None)


def lut_site(top, name, init, module="LUT6_2"):
    lut = Bel(module, "ALUT", init)
    s = top.add(Site(name, [lut], ["A"] + [f"A{k}" for k in range(1, 7)]))
    s.outputs["A"] = "AO6"
    s.sources["A"] = (lut, "O6")
    return s


def tile(top, upper=None):
    """Two RAMB18 halves; every pin has the same source on both, except ADDRBWRADDR13 of the upper half: upper."""
    sites = []
    for y in (0, 1):
        b = Bel("RAMB18E1", "RAMB18E1")
        b.parameters = {p: 1 for p in PARAMS}
        s = Site(f"RAMB18_X0Y{y}", [b])
        sites.append(s)
        for base, n in (("WEA", 4), ("WEBWE", 8), ("ADDRARDADDR", 14), ("ADDRATIEHIGH", 2), ("ADDRBWRADDR", 14),
                        ("ADDRBTIEHIGH", 2)):
            for i in range(n):
                top.src[(s.site.name, f"{base}{i}")] = f"FF_{base}{i}_Q"
    if upper:
        top.src[("RAMB18_X0Y1", "ADDRBWRADDR13")] = upper
    return sites


def case(name, build, want, patched=True, keep18=(), features=()):
    import importlib
    import fasm2bels.models.bram_models as bm
    bm = importlib.reload(bm)
    if patched:
        b2n_bram.patch(bm, log=lambda s: None, keep18=set(keep18))
    top = Top()
    sites = build(top)
    got = bool(bm.eligible_for_merge(top, sites, set(features)))
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: merge {got}, expected {want}{'' if patched else ' (unpatched fasm2bels)'}")
    return ok


def via(init, a4="FF_ADDRBWRADDR13_Q", module="LUT6_2", a5=None):
    def build(top):
        s = lut_site(top, "SLICE_X1Y1", init, module)
        top.src[("SLICE_X1Y1", "A4")] = a4
        if a5:
            top.src[("SLICE_X1Y1", "A5")] = a5
        return tile(top, "T_SLICE_X1Y1_A")
    return build


def chain(top):
    s1 = lut_site(top, "SLICE_X1Y1", BUF3)
    s2 = lut_site(top, "SLICE_X2Y2", 0xAAAAAAAAAAAAAAAA)
    top.src[("SLICE_X1Y1", "A4")] = "T_SLICE_X2Y2_A"
    top.src[("SLICE_X2Y2", "A1")] = "FF_ADDRBWRADDR13_Q"
    return tile(top, "T_SLICE_X1Y1_A")


def main():
    ok = True
    for k in range(6):
        init = sum(((i >> k) & 1) << i for i in range(64))
        good = b2n_bram.buffer_input(init) == k and b2n_bram.buffer_input(init ^ (1 << 63)) is None
        print(f"{'ok  ' if good else 'FAIL'} buffer_input I{k}: INIT {init:016x}")
        ok &= good
    ok &= b2n_bram.buffer_input(0) is None and b2n_bram.buffer_input((1 << 64) - 1) is None
    ok &= case("same source on both halves", lambda t: tile(t), True)
    ok &= case("upper half through a buffer LUT, unpatched", via(BUF3), False, patched=False)
    ok &= case("upper half through a buffer LUT", via(BUF3), True)
    ok &= case("upper half through two buffer LUTs", chain, True)
    ok &= case("upper half through an inverter LUT", via(~BUF3 & ((1 << 64) - 1)), False)
    ok &= case("upper half through a buffer of another signal", via(BUF3, a4="FF_OTHER_Q"), False)
    ok &= case("upper half through a 2-input AND LUT", via(sum(((i >> 3) & (i >> 4) & 1) << i for i in range(64)),
                                                         a5="FF_OTHER_Q"), False)
    ok &= case("upper half through a LUT-RAM with a buffer INIT", via(BUF3, module="RAM64X1S"), False)
    ok &= case("upper half from a different flip-flop", lambda t: tile(t, "FF_OTHER_Q"), False)
    both = ("RAMB18_X0Y0", "RAMB18_X0Y1")
    ok &= case("netlist placed a RAMB18E1 in each half: kept as two", lambda t: tile(t), False, keep18=both)
    ok &= case("only one half listed: merged as before", lambda t: tile(t), True, keep18=both[:1])
    ok &= case("both listed but the tile has a RAMB36-only feature: merged as before", lambda t: tile(t), True,
               keep18=both, features=("RAMB36.EN_ECC_READ",))
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
