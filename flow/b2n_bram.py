
OUTPUT_PINS = ("A", "B", "C", "D")


def buffer_input(init):
    for k in range(6):
        if all(((init >> i) & 1) == ((i >> k) & 1) for i in range(64)):
            return k
    return None


def lut_init(value):
    if isinstance(value, int):
        return value
    s = str(value).replace("_", "")
    if "'h" in s:
        return int(s.split("'h", 1)[1], 16)
    if "'b" in s:
        return int(s.split("'b", 1)[1], 2)
    return int(s)


class Through:

    def __init__(self, top):
        self.top = top
        self.pins = None
        self.followed = []

    def site_pins(self):
        if self.pins is None:
            self.pins = {}
            for s in self.top.sites:
                for w, pkey in s.site_wire_to_wire_pkey.items():
                    wire = self.top.wire_pkey_to_wire.get(pkey)
                    if wire is not None:
                        self.pins.setdefault(wire, (s, w))
        return self.pins

    @staticmethod
    def lut_of(site, pin):
        src = getattr(site, "sources", {}).get(pin)
        if getattr(site, "outputs", {}).get(pin) != pin + "O6" or not src:
            return None
        bel, cell_pin = src
        if bel.module != "LUT6_2" or cell_pin != "O6" or bel not in site.bels:
            return None
        return bel

    def resolve(self, src):
        seen = []
        while src is not None and src not in seen:
            hit = self.site_pins().get(src)
            if hit is None or hit[1] not in OUTPUT_PINS:
                break
            site, letter = hit
            lut = self.lut_of(site, letter)
            if lut is None or "INIT" not in lut.parameters:
                break
            k = buffer_input(lut_init(lut.parameters["INIT"]))
            if k is None:
                break
            ins = self.top.find_sources_from_sink(site, f"{letter}{k + 1}")
            if len(ins) != 1:
                break
            seen.append(src)
            src = next(iter(ins))
        if seen:
            self.followed.append((seen, src))
        return src


RAMB36_ONLY = ("RAMB36.BRAM36_", "RAMB36.EN_ECC", "RAMB36.RAM_EXTENSION_A_LOWER", "RAMB36.RAM_EXTENSION_B_LOWER")


def patch(bram_models, log=print, keep18=None):
    import os
    stats = {"tiles": 0, "pins": 0, "kept18": 0}
    if keep18 is None:
        keep18 = set(os.environ.get("B2N_RAMB18_SITES", "").split())
    plain_merge, plain_clean = bram_models.eligible_for_merge, bram_models.clean_up_to_bram36

    def run_through(fn, top, *a, **k):
        t = Through(top)
        plain = top.find_source_from_sink
        seen = {}

        def look(site, wire):
            s = plain(site, wire)
            r = t.resolve(s)
            seen.setdefault(wire, []).append((s, r))
            return r
        top.find_source_from_sink = look
        try:
            return fn(top, *a, **k), seen
        finally:
            del top.find_source_from_sink

    def merge(top, bram_sites, tile_features, verbose=False):
        names = [s.site.name for s in bram_sites]
        if keep18 and all(n in keep18 for n in names):
            only36 = sorted(f for f in tile_features if f.startswith(RAMB36_ONLY))
            if not only36:
                stats["kept18"] += 1
                log(f"b2n: block RAM tile {names[0]}/{names[1]} kept as two RAMB18E1 (the netlist placed one in each "
                    f"half)")
                return False
            log(f"b2n: block RAM tile {names[0]}/{names[1]}: the netlist placed two RAMB18E1, but the tile has "
                f"RAMB36 features {only36}; decoded as fasm2bels decides")
        if plain_merge(top, bram_sites, tile_features, verbose=verbose):
            return True
        r, seen = run_through(plain_merge, top, bram_sites, tile_features, verbose=verbose)
        if r:
            pins = sorted(w for w, v in seen.items() if len(v) == 2 and v[0][0] != v[1][0])
            stats["tiles"] += 1
            stats["pins"] += len(pins)
            log(f"b2n: RAMB36 at {bram_sites[0].site.name}/{bram_sites[1].site.name}: halves merged; pins whose "
                f"sources are equal only through buffer LUTs: "
                + ", ".join(f"{w} (lower {seen[w][0][0]}, upper {seen[w][1][0]}, both {seen[w][0][1]})" for w in pins))
        return r

    def clean(top, site):
        return run_through(plain_clean, top, site)[0]

    bram_models.eligible_for_merge = merge
    bram_models.clean_up_to_bram36 = clean
    return stats
