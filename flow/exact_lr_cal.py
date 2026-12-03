"""Calibration of the LUT-RAM complete exact import (flow/exact_lr.py, xr_NAME) against the xf import of the same
export (xf_NAME from flow/exact_xf.sh, or xrf_NAME from exact_lr.py --xf-only); Vivado timer, Fmax = 1000 / (period -
wns_noicap). Prints per run: xf / complete Fmax, complete vs xf, the complete import's check (verify_all.txt), the LUT-RAM
endpoints among the 200 worst paths on each side, then variant B vs A paired on the seed on both imports.

usage: exact_lr_cal.py [--pair A=B ...]   A, B = comma lists of exact names without prefix, paired in order
       (default: the hft_tick tables of docs/wip/exact-import-fix.md "LUT-RAM complete")"""
import argparse
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
RAM_PIN = re.compile(r"/(SP|RAM[A-D]|RAMS64E_[A-D]|RAM[A-D]_D1)/\w+$")


def period(name):
    m = re.search(r"_p(\d+)_", name)
    return float(m.group(1)) if m else 5.0


def res(n, p):
    st, sl = OUT / n / "status.txt", OUT / n / "slack.txt"
    want = "xr" if n.startswith("xr_") else "xf"
    got = exact_mode.mode(OUT / n)[0]
    if got not in (None, want):
        sys.exit(f"ERROR exact_lr_cal: {n} was imported in mode {got}, expected {want}")
    if not st.exists() or st.read_text().split("\n", 1)[0].strip() != "rc 0" or not sl.exists():
        return None
    kv = dict(ln.split(None, 1) for ln in sl.read_text().splitlines() if " " in ln)
    wns = float(kv["wns_noicap"])
    ram = 0
    pf = OUT / n / "paths_noicap.txt"
    if pf.exists():
        for ln in pf.read_text().splitlines():
            pins = ln.split("\t")[-1].split()
            if pins and RAM_PIN.search(pins[-1]):
                ram += 1
    return {"fmax": 1000.0 / (p - wns), "t": p - wns, "ram200": ram}


def check(n):
    f = OUT / n / "verify_all.txt"
    if not f.exists():
        return "-"
    m = re.search(r"SUMMARY checked (\d+) moved (\d+) unlisted (\d+) missing (\d+)", f.read_text())
    lg = (OUT / n / "place_log.txt").read_text() if (OUT / n / "place_log.txt").exists() else ""
    r = re.search(r"placed \d+ failed (\d+)", lg)
    lr = re.search(r"lr_placed (\d+) lr_failed (\d+)", lg)
    return (f"{m.group(1)} checked, {m.group(2)} moved, {m.group(3)} left to Vivado, {m.group(4)} missing; "
            f"refused {r.group(1) if r else '?'}, LUT-RAM {lr.group(1) + '/' + lr.group(2) if lr else '?'}") if m else "?"


def old_name(n):
    for pre in ("xf_", "xrf_"):
        if (OUT / (pre + n) / "status.txt").exists():
            return pre + n
    return "xf_" + n


def stat(xs):
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return f"n {len(xs)}"
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return f"{m:+.2f} % (sd {sd:.2f}, t {m / (sd / math.sqrt(len(xs))) if sd else 0:.2f}, n {len(xs)})"


def pct(a, b):
    return 100 * (a / b - 1) if a and b else None


def runs_table(names):
    print("| run | xf MHz (RAM ep /200) | complete MHz (RAM ep /200) | complete vs xf | complete import check |")
    print("|---|---|---|---|---|")
    d = []
    for n in names:
        p = period(n)
        o, c = res(old_name(n), p), res("xr_" + n, p)
        f = lambda r: f"{r['fmax']:.1f} ({r['ram200']})" if r else "-"
        dv = pct(c and c["fmax"], o and o["fmax"])
        d.append(dv)
        print(f"| {n} | {f(o)} | {f(c)} | {'' if dv is None else f'{dv:+.1f} %'} | {check('xr_' + n)} |")
    print(f"complete vs xf: {stat(d)}")
    return d


def pair(a, b, label):
    for imp, pre in (("xf", None), ("complete", "xr_")):
        ds, tt_a, tt_b = [], [], []
        for x, y in zip(a, b):
            ra = res(pre + x if pre else old_name(x), period(x))
            rb = res(pre + y if pre else old_name(y), period(y))
            ds.append(pct(rb and rb["fmax"], ra and ra["fmax"]))
            if ra and rb:
                tt_a.append(2 * ra["t"])
                tt_b.append(2 * rb["t"])
        per = " ".join("-" if v is None else f"{v:+.1f}" for v in ds)
        tt = f"; 2-cycle time {sum(tt_a) / len(tt_a):.2f} -> {sum(tt_b) / len(tt_b):.2f} ns" if tt_a else ""
        print(f"{label} on {imp}: {per} | {stat(ds)}{tt}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", action="append", default=[])
    a = ap.parse_args()
    H = "hft_tick_p4_"
    cr = [f"{H}sk_cr_s{s}_exact" for s in (1, 2, 3)] + [f"{H}hf_base_s{s}_exact" for s in (4, 5, 6)]
    crp = [f"{H}sk_crp_s{s}_exact" for s in (1, 2, 3)] + [f"xrb_{H}xr_crp_s{s}_exact" for s in (4, 5, 6)]
    wp = [f"{H}hf_wp_s{s}_exact" for s in range(1, 7)]
    g32 = [f"{H}hf_g32_s{s}_exact" for s in range(1, 7)]
    if a.pair:
        for pr in a.pair:
            x, y = pr.split("=")
            runs_table(x.split(",") + y.split(","))
            pair(x.split(","), y.split(","), pr)
        return
    print("### release default 0046 (sk_cr s1-3, hf_base s4-6)")
    runs_table(cr)
    print("### sk_crp-style (sk_crp s1-3, rerun xr_crp s4-6)")
    runs_table(crp)
    print("### wide-pull hf_wp / gather hf_g32")
    runs_table(wp + g32)
    print("### verdicts, paired on the seed")
    pair(crp[:3], cr[:3], "sk_cr vs sk_crp s1-3")
    pair(crp, cr, "sk_cr vs sk_crp s1-6")
    pair(cr, wp, "hf_wp vs base s1-6")
    pair(cr, g32, "hf_g32 vs base s1-6")
    for label, xs in (("base 0046", cr), ("sk_crp", crp)):
        for imp, f in (("xf", old_name), ("complete", lambda n: "xr_" + n)):
            rs = [res(f(n), period(n)) for n in xs]
            rs = [r for r in rs if r]
            if rs:
                print(f"{label} {imp}: mean Fmax {sum(r['fmax'] for r in rs) / len(rs):.1f} MHz, 2-cycle tick-to-trade "
                      f"{2 * sum(r['t'] for r in rs) / len(rs):.2f} ns (n {len(rs)})")


if __name__ == "__main__":
    main()
