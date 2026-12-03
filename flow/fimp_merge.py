"""Combine two faithful full imports of the same source that impose complementary subtrees of the split nets
(vivado/full_import.tcl cause 2): A = default (direct-pin subtree ours), B = FIMP_SPLIT=xmux (xMUX subtree ours).
Every sink is ours in at least one of them.  Per endpoint of the 200 worst paths (one per endpoint, ICAPE2 excluded):
the slack of a path that is clean (every net and sink ours) in that import is the bitstream's; the endpoint's slack is
the smaller of its clean values in A and B.  The merged WNS is valid when every endpoint without a clean value in
either import reads at least MARGIN above it in both (their Vivado-routed hops are then not the critical ones).

usage: fimp_merge.py A_IMPORT B_IMPORT [--margin 0.5] [--root fimp]
prints the merged WNS / Fmax and a verdict line (FAITHFUL_MERGED / INVALID_MERGED)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fimp_cmp

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")


def load(d):
    ends = {}
    pins = [l.rstrip().split("\t") for l in (d / "paths_noicap.txt").read_text(errors="replace").splitlines()]
    clean = {}
    for l in (d / "verify_paths.txt").read_text(errors="replace").splitlines():
        f = l.rstrip("\r").split("\t")
        if f[0].isdigit():
            clean[int(f[0])] = f[2] == "1"
    for rank, f in enumerate(pins, 1):
        if len(f) < 4:
            continue
        end = f[3].split(" ")[-1]
        ends[end] = (float(f[0]), clean.get(rank, False))
    v = fimp_cmp.verdict(d)
    return ends, v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--margin", type=float, default=0.5)
    ap.add_argument("--root", default="fimp")
    ap.add_argument("--period", type=float, default=5.0)
    o = ap.parse_args()
    A, va = load(W / o.root / o.a)
    B, vb = load(W / o.root / o.b)
    for v, n in ((va, o.a), (vb, o.b)):
        if v == "INVALID":
            print(f"{n}: {v} -> cannot merge")
            return
    known, unknown, mismatch = {}, {}, 0
    for e in set(A) | set(B):
        vals = [s for s, c in (A.get(e, (None, False)), B.get(e, (None, False))) if c and s is not None]
        if e in A and e in B and A[e][1] and B[e][1] and abs(A[e][0] - B[e][0]) > 0.0005:
            mismatch += 1
        if vals:
            known[e] = min(vals)
        else:
            unknown[e] = min(s for s, _ in (A.get(e, (9e9, 0)), B.get(e, (9e9, 0))))
    wns = min(known.values()) if known else None
    worst_unknown = min(unknown.values()) if unknown else None
    floor = min(max(s for s, _ in A.values()), max(s for s, _ in B.values()))
    ok = wns is not None and (worst_unknown is None or worst_unknown > wns + o.margin) and floor > wns + o.margin
    print(f"A {o.a}: {va}")
    print(f"B {o.b}: {vb}")
    print(f"endpoints: {len(known)} with a clean value, {len(unknown)} without (worst of those {worst_unknown}); "
          f"clean in both but different: {mismatch}; 200th path floor {floor:.3f}")
    if wns is not None:
        print(f"merged WNS {wns:.3f} ns = {1000.0 / (o.period - wns):.1f} MHz")
    print(("FAITHFUL_MERGED" if ok else "INVALID_MERGED") + f" margin {o.margin} ns")


if __name__ == "__main__":
    main()
