"""Faithful full imports (flow/full_import.sh) of a variant against its base on the same seed, and the routing loss
(exact import: Vivado routes our placement, against the faithful import: our routes).  Only imports whose verdict is
FAITHFUL / FAITHFUL_FMAX count; others are shown with their verdict and left out of the means.

usage: fimp_cmp.py [VARIANT...] [--base cb2_cdi] [--seeds 1 2 3] [--tags fimp3 fimp2 fimp1 fimpa1] [--designs ...]"""
import argparse
import math
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode
import fimp_splitrule

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")
DESIGNS = ["rv_soc", "bram", "rv_big", "rv_mul"]


def kv(f):
    if not f.exists():
        return {}
    return dict(l.rstrip("\r").split(None, 1) for l in f.read_text(errors="replace").splitlines() if " " in l)


def fmax(d, period=5.0):
    try:
        return 1000.0 / (period - float(kv(d / "slack.txt")["wns_noicap"]))
    except (KeyError, ValueError):
        return None


def _verdict_old(d):
    """first word of verdict.txt; runs made before the route-through fix of verify_sitepips (a LUT route-through's
    xUSED:0 in an automatic slice was required as a site pip) are re-judged: if that was the only reason, the run is
    FAITHFUL_FMAX when its worst unclean path is more than 0.5 ns above WNS, else INVALID_FMAX"""
    f = d / "verdict.txt"
    if not f.exists():
        return "-"
    lines = f.read_text(errors="replace").splitlines()
    v = lines[0]
    m = re.fullmatch(r"INVALID (\d+) sites with other site pips", v.strip())
    if m:
        src = Path(str(d).replace("/build/fimp/", "/designs/fimp/"))
        manual = {l.split()[0] for l in (src / "sitepips.txt").read_text().splitlines() if l.strip()}
        miss = re.findall(r"^MISS (\S+) \{([^}]*)\}", (d / "verify_sitepips.txt").read_text(errors="replace"), re.M)
        rl = (d / "route_log.txt").read_text(errors="replace") if (d / "route_log.txt").exists() else ""
        nsw = len(re.findall(r"^switched \S+ to \S+MUX: rc 0", rl, re.M))
        man_miss = sum(1 for s, _ in miss if s in manual)
        if miss and man_miss <= nsw and all(all(re.fullmatch(r"[A-D]USED:0", p) for p in ps.split()) for s, ps in miss):
            kvs = dict(re.findall(r"(\w+) (\S+)", " ".join(lines[1:])))
            fu = re.search(r"first_unclean_rank_slack (\d+) (-?[\d.]+)", " ".join(lines[1:]))
            wns = float(kvs.get("wns_noicap", "nan"))
            return "FAITHFUL_FMAX" if not fu or float(fu.group(2)) > wns + 0.5 else "INVALID_FMAX"
    return v.split()[0]


def verdict(d):
    """the verdict under the split-net rule (2026-11-24, flow/fimp_splitrule.py): every path through a split net is
    unclean, also when its own sink kept our pips; a FAITHFUL_FMAX (as read or re-judged by _verdict_old) whose first
    such path lies within the margin (0.5 ns) of WNS becomes INVALID_FMAX. When the stored files lack what the rule
    needs, "UNKNOWN_SPLIT" (never counted as certified)."""
    v = _verdict_old(d)
    if v != "FAITHFUL_FMAX":
        return v
    c = fimp_splitrule.classify(d)
    if "error" in c:
        return "UNKNOWN_SPLIT"
    return c["new"]


def ok(v):
    return v in ("FAITHFUL", "FAITHFUL_FMAX")


def refused(d):
    f = d / "place_log.txt"
    if not f.exists():
        return None
    return sum(1 for l in f.read_text(errors="replace").splitlines() if re.match(r"^(fail|macro_fail|missing) ", l))


def pick(n, tags):
    """the first import of n (in tag order) with a valid verdict, else the first that exists"""
    ds = [W / "fimp" / f"{n}_{t}" for t in tags if (W / "fimp" / f"{n}_{t}" / "verdict.txt").exists()]
    return next((x for x in ds if ok(verdict(x))), ds[0] if ds else W / "fimp" / f"{n}_none")


def name(d, v, s):
    return f"{d}_p5_{v}{'_dq' if d == 'rv_mul' else ''}_s{s}"


def tstat(g):
    if len(g) < 2 or statistics.stdev(g) == 0:
        return float("nan")
    return statistics.mean(g) / (statistics.stdev(g) / math.sqrt(len(g)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="*")
    ap.add_argument("--base", default="cb2_cdi")
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--tags", nargs="+", default=["fimp3", "fimp2", "fimp1", "fimpa1"], help="first valid import wins")
    ap.add_argument("--designs", nargs="+", default=DESIGNS)
    a = ap.parse_args()
    hdr = ["design seed", "exact (Vivado routes)", "faithful full", "routing loss"] + [f"{v} faithful" for v in a.variants]
    print("| " + " | ".join(hdr) + " |")
    print("|" + "---|" * len(hdr))
    gains = {v: {} for v in a.variants}
    notes = []
    loss = []
    for d in a.designs:
        for s in a.seeds:
            b = name(d, a.base, s)
            bd = pick(b, a.tags)
            bf, bv = fmax(bd), verdict(bd)
            ed = W / "exact" / f"{b}_exact"
            ef, er = fmax(ed), refused(ed)
            xf = [fmax(W / "fimp" / f"{b}_{t}") for t in ("fimpf2", "fimpx1")]
            row = [f"{d} s{s}", (f"{ef:.1f}" + (f" ({er} cells refused)" if er else "") if ef else "-")
                   + "".join(f" / {lab} {x:.1f}" for lab, x in zip(("free pins", "our pins"), xf) if x),
                   (f"{bf:.1f}" if bf else "-") + ("" if ok(bv) else f" [{bv}]")]
            ref = xf[0] or ef
            if bf and ref and ok(bv):
                loss.append(100 * (bf / ref - 1))
                row.append(f"{100 * (bf / ref - 1):+.1f} %" + ("" if xf[0] else " (vs old exact)"))
            else:
                row.append("-")
            for v in a.variants:
                vd = pick(name(d, v, s), a.tags)
                if vd.exists() and bd.exists():
                    tok, tnote = exact_mode.tcl_pair_check(bd, vd)
                    if not tok:
                        sys.exit(f"fimp_cmp: REFUSED, base and variant sourced {tnote}")
                    if tnote:
                        notes.append(tnote)
                vf, vv = fmax(vd), verdict(vd)
                if vf and bf and ok(vv) and ok(bv):
                    g = 100 * (vf / bf - 1)
                    gains[v].setdefault(d, []).append(g)
                    row.append(f"{vf:.1f} ({g:+.1f} %)")
                else:
                    row.append((f"{vf:.1f}" if vf else "-") + ("" if ok(vv) or not vf else f" [{vv}]"))
            print("| " + " | ".join(row) + " |")
    for nt in notes:
        print(nt)
    if loss:
        print(f"routing loss (faithful / exact - 1): mean {statistics.mean(loss):+.1f} % over {len(loss)} runs")
    for v in a.variants:
        allg = [x for g in gains[v].values() for x in g]
        if allg:
            per = ", ".join(f"{d} {statistics.mean(g):+.1f} (n {len(g)})" for d, g in gains[v].items())
            print(f"{v}: mean {statistics.mean(allg):+.2f} % (t {tstat(allg):.1f}, n {len(allg)}); per design: {per}")


if __name__ == "__main__":
    main()
