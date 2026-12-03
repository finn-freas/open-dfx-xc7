"""Timer accuracy: table of Vivado's timing arcs per cell from the cell-arc dump of vivado/build_tmr.tcl
(cell_arcs.txt: cell, ref, bel, from pin, bel pin, to pin, arc type, slow max rise, fall, driver ref/pin, driver bel,
driver site pins, driver in the same site).

  tmr_cellarcs.py NAME... [--root tmr] [--min 20]"""
import argparse, re, statistics
from collections import Counter, defaultdict
from pathlib import Path

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")


def num(s):
    try:
        return float(s)
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--root", default="tmr")
    ap.add_argument("--min", type=int, default=20)
    a = ap.parse_args()
    g = defaultdict(list)
    for n in a.names:
        f = W / a.root / n / "cell_arcs.txt"
        if not f.exists():
            print("no cell_arcs.txt:", n)
            continue
        for ln in f.read_text(errors="replace").splitlines():
            c = ln.split("\t")
            if len(c) < 13:
                continue
            ref, bel, fp, bp, tp, ty = c[1], c[2], c[3], c[4], c[5], c[6]
            r, fl = num(c[7]), num(c[8])
            if r is None and fl is None:
                continue
            v = max(x for x in (r, fl) if x is not None)
            belc = re.sub(r"^[A-D]", "x", bel)
            drv = "-"
            if c[9] != "-":
                dsp = c[11]
                kind = "mux" if "MUX" in dsp else "q" if re.search(r"[A-D]Q", dsp) else "direct" if re.fullmatch(r"[A-D](,[A-D])*", dsp) else ("site" if c[12] == "1" and dsp == "-" else dsp[:8])
                drv = kind
            fpc = re.sub(r"\d+", "N", fp) if not ref.startswith(("LUT", "CARRY")) else fp
            g[(ref if not ref.startswith("LUT") else "LUT*", belc, fpc + ("(" + bp + ")" if ref.startswith("LUT") else ""), re.sub(r"\[\d+\]|\d+$", "", tp) if not ref.startswith("CARRY") else tp, ty, drv)].append(v * 1000 if v < 50 else v)
    print("| cell | bel | from (bel pin) | to | arc | driver exit | n | mean | min .. max | common values |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for k in sorted(g):
        v = g[k]
        if len(v) < a.min:
            continue
        cv = Counter(round(x) for x in v).most_common(3)
        print(f"| {' | '.join(k)} | {len(v)} | {statistics.mean(v):.0f} | {min(v):.0f} .. {max(v):.0f} | {cv} |")


main()
