"""flow/b2n_time.sh gate part: every interconnect pip the bitstream sets (FASM) is in a decoded net's route as Vivado holds
it (pips_all.txt from vivado/b2n_time.tcl), and no decoded route has an interconnect pip the FASM does not set.
Compared are the INT_L / INT_R pips that have configuration bits (prjxray segbits_<tile type>.db), constant tie-offs
excepted (COMPARED_TILE_TYPES, CONST_SRC); pseudo pips without bits (ppips: always / default / hint) are on neither
side. A FASM pip that no decoded net uses is a dropped branch (a dead cell's input, a sink the
decode did not connect); it is listed with the decoded net that owns its source wire, when one does.
usage: b2n_pips.py DESIGN_FASM PIPS_ALL DB_DIR [--report OUT]   (prints one summary line; exit 1 on any difference)"""
import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

TILE = re.compile(r"^(.*)_X\d+Y\d+$")
VPIP = re.compile(r"^([^/]+)/([^.]+)\.(\S+?)(<<->>|->>|->)(\S+)$")
COMPARED_TILE_TYPES = ("INT_L", "INT_R")
CONST_SRC = re.compile(r"^(GND_WIRE|VCC_WIRE|GFAN\d+)$")


def compared(tt, src):
    return tt in COMPARED_TILE_TYPES and not CONST_SRC.match(src)


def tile_type(tile):
    m = TILE.match(tile)
    return m.group(1) if m else tile


class Bits:
    def __init__(self, db):
        self.db = Path(db)
        self.cache = {}

    def has(self, tt, dst, src):
        if tt not in self.cache:
            s = set()
            f = self.db / f"segbits_{tt.lower()}.db"
            if f.exists():
                for l in f.read_text().splitlines():
                    k = l.split(" ", 1)[0]
                    p = k.split(".")
                    if len(p) == 3:
                        s.add((p[1], p[2]))
            self.cache[tt] = s
        return (dst, src) in self.cache[tt]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fasm")
    ap.add_argument("pips_all")
    ap.add_argument("db")
    ap.add_argument("--report")
    a = ap.parse_args()
    bits = Bits(a.db)
    fasm = set()
    for l in open(a.fasm):
        l = l.split("#", 1)[0].strip()
        if not l or "=" in l or "[" in l:
            continue
        p = l.split(".")
        if len(p) != 3:
            continue
        tile, dst, src = p
        if compared(tile_type(tile), src) and bits.has(tile_type(tile), dst, src):
            fasm.add((tile, dst, src))
    dec = {}
    wire_net = {}
    for l in open(a.pips_all):
        net, _, ps = l.rstrip("\r\n").partition("\t")
        for pip in ps.split():
            m = VPIP.match(pip.strip("{}"))
            if not m:
                continue
            tile, tt, w1, arrow, w2 = m.groups()
            for dst, src in ((w2, w1),) + (((w1, w2),) if arrow == "<<->>" else ()):
                wire_net.setdefault((tile, src), net)
                wire_net.setdefault((tile, dst), net)
                if compared(tt, src) and bits.has(tt, dst, src):
                    dec.setdefault((tile, dst, src), net)
    fasm_only = sorted(k for k in fasm if k not in dec)
    dec_only = sorted(k for k in dec if k not in fasm and (k[0], k[2], k[1]) not in fasm)
    by_net = defaultdict(list)
    for t, d, s in fasm_only:
        by_net[wire_net.get((t, s), "?")].append(f"{t}.{d}.{s}")
    lines = [f"fasm_only {t}.{d}.{s} src_net {wire_net.get((t, s), '?')}" for t, d, s in fasm_only]
    lines += [f"decode_only {t}.{d}.{s} net {dec[(t, d, s)]}" for t, d, s in dec_only]
    if a.report:
        Path(a.report).write_text("".join(x + "\n" for x in lines))
    bad = len(fasm_only) + len(dec_only)
    print(f"pips {'SAME' if bad == 0 else 'DIFFER'}: FASM {len(fasm)} configured pips, decoded routes {len(dec)}; "
          f"FASM-only {len(fasm_only)} (on {len(by_net)} nets), decode-only {len(dec_only)}")
    for n, ps in sorted(by_net.items(), key=lambda x: -len(x[1]))[:4]:
        print(f"   FASM pips not in the decode, source wire on net {n}: {len(ps)} ({' '.join(ps[:3])})")
    for t, d, s in dec_only[:3]:
        print(f"   decode-only {t}.{d}.{s} on {dec[(t, d, s)]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
