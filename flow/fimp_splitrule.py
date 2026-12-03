"""Split-net rule re-classifier for stored faithful full imports (vivado/full_import.tcl results).

RULE (2026-11-24, check item 67): every path through a SPLIT net (a net with two output pins in one site whose other
subtree the reference router built) is UNCLEAN, also when the path's own sink kept our pips: the split changes the
net's topology and so the delay of every sink.

From an import's stored files only:
  verify.txt        SPLIT / DIFF / OURS per net            -> the split nets
  verify_pins.txt   OURS / VIVADO <net> <sink pin>         -> every sink pin of a split net
  paths_noicap.txt  the 200 worst seq->seq paths (nworst 1, one per endpoint): slack, route, logic, pins
  verify_paths.txt  the same 200 paths, old clean flag (1 = clean under the old rule)
  verdict.txt       old class, WNS (wns_noicap)
New per path: clean = old clean AND no pin of the path is a sink pin of a split net.
New class (same margin as the Tcl, FIMP_SPLIT_MARGIN default 0.5 ns):
  FAITHFUL       no split net (unchanged)
  FAITHFUL_FMAX  the first new-unclean path is more than the margin above WNS
  INVALID_FMAX   otherwise; the next figure is the worst LISTED new-clean path (slack). Because the lists are one path
                 per endpoint, a worse clean path to an endpoint whose listed path is unclean can exist: the clean
                 WNS lies in [WNS of the import, that figure] (every clean path's slack is exact in this import and
                 none is below the import's WNS). "none listed" when all 200 are unclean.
Old classes other than FAITHFUL / FAITHFUL_FMAX / INVALID_FMAX (INVALID ...) are reported unchanged.

Used by flow/fimp_cmp.py (verdict re-judging) and flow/fimp_compose.py (composed values); docs/wip/full-import.md
"Split-net rule".
usage: python3 flow/fimp_splitrule.py IMPORT_DIR...       one line per import (tab separated)
       python3 flow/fimp_splitrule.py --paths IMPORT_DIR  the per-path list (rank, slack, old clean, new clean, split nets)
"""
import re
import sys
from pathlib import Path

MARGIN = 0.5


def _t(p):
    b = Path(p).read_bytes()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", errors="replace")
    return b.decode("utf-8-sig", errors="replace")


def norm(s):
    return s.replace("\\", "")


def load(d):
    d = Path(d)
    need = ["verify.txt", "verify_pins.txt", "paths_noicap.txt", "verify_paths.txt", "verdict.txt"]
    miss = [f for f in need if not (d / f).exists()]
    if miss:
        return None, f"missing {' '.join(miss)}"
    split = set()
    for ln in _t(d / "verify.txt").splitlines():
        f = ln.split("\t")
        if f and f[0] == "SPLIT" and len(f) > 1:
            split.add(norm(f[1]))
    pin2net = {}
    for ln in _t(d / "verify_pins.txt").splitlines():
        f = ln.split("\t")
        if len(f) >= 3 and norm(f[1]) in split:
            pin2net[norm(f[2]).strip()] = norm(f[1])
    paths = []
    for ln in _t(d / "paths_noicap.txt").splitlines():
        f = ln.split("\t")
        if len(f) >= 4:
            paths.append((float(f[0]), [norm(x) for x in f[3].split()]))
    old = []
    for ln in _t(d / "verify_paths.txt").splitlines():
        f = ln.split("\t")
        if len(f) >= 3 and f[0].isdigit():
            old.append(f[2].strip() == "1")
    if len(old) != len(paths):
        return None, f"verify_paths ({len(old)}) and paths_noicap ({len(paths)}) do not align"
    v = _t(d / "verdict.txt").splitlines()
    m = re.search(r"wns_noicap (-?[\d.]+)", " ".join(v))
    wns = float(m.group(1)) if m else (paths[0][0] if paths else None)
    return dict(split=split, pin2net=pin2net, paths=paths, old=old, verdict=v[0] if v else "-", wns=wns), None


def classify(d):
    r, err = load(d)
    if r is None:
        return dict(dir=str(d), error=err)
    rows = []
    for (sl, pins), oc in zip(r["paths"], r["old"]):
        nets = sorted({r["pin2net"][p] for p in pins if p in r["pin2net"]})
        rows.append((sl, oc, oc and not nets, nets))
    oldc = r["verdict"].split()[0]
    wns = r["wns"]
    first_new_unclean = next((x for x in rows if not x[2]), None)
    first_new_clean = next((x for x in rows if x[2]), None)
    worst_crosses = bool(rows and rows[0][3])
    if not r["split"]:
        newc = oldc
    elif oldc.startswith("INVALID") and not oldc.startswith("INVALID_FMAX"):
        newc = oldc
    elif first_new_unclean is None or first_new_unclean[0] > wns + MARGIN:
        newc = "FAITHFUL_FMAX"
    else:
        newc = "INVALID_FMAX"
    return dict(dir=str(d), old=oldc, new=newc, wns=wns, nsplit=len(r["split"]),
                worst_crosses_split=worst_crosses,
                first_old_unclean=next((i + 1 for i, x in enumerate(rows) if not x[1]), None),
                first_new_unclean=next((i + 1 for i, x in enumerate(rows) if not x[2]), None),
                next_clean=first_new_clean[0] if first_new_clean else None, rows=rows)


def line(c):
    if "error" in c:
        return f"{Path(c['dir']).name}\tCANNOT\t{c['error']}"
    nc = "-" if c["next_clean"] is None else f"{c['next_clean']:.3f}"
    return (f"{Path(c['dir']).name}\t{c['old']}\t{c['new']}\twns_noicap {c['wns']:.3f}\tsplit_nets {c['nsplit']}\t"
            f"worst_path_crosses_split {'yes' if c['worst_crosses_split'] else 'no'}\t"
            f"first_unclean_rank old {c['first_old_unclean']} new {c['first_new_unclean']}\tworst_listed_clean {nc}")


def main():
    a = sys.argv[1:]
    if a and a[0] == "--paths":
        c = classify(a[1])
        for i, (sl, oc, nc, nets) in enumerate(c.get("rows", []), 1):
            print(f"{i}\t{sl:.3f}\t{int(oc)}\t{int(nc)}\t{' '.join(nets)[:200]}")
        return
    for d in a:
        print(line(classify(d)))


if __name__ == "__main__":
    main()
