"""Vivado timer table of the dsp_pipeline product pairs (flow/dq_bench.py + flow/exact_xf.sh imports xf_dq_*).

  python3 flow/dq_tab.py [DESIGN ...]      (default rv_mul rv_big fir)
Fmax = 1000 / (period - wns_noicap) of build/exact/xf_dq_<design>_p5_<variant>_s<seed>_exact/slack.txt; pairs are
on / off on the same seed and the same naming (rel: dq_on / dq_off, abs: dq_ona / dq_offa).
"""
import math
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode

E = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
PERIOD = 5.0
NAMINGS = (("rel", "off", "on"), ("abs", "offa", "ona"))


def mhz(design, v, s):
    d = E / f"xf_dq_{design}_p5_{v}_s{s}_exact"
    exact_mode.seen(d)
    st, sl = d / "status.txt", d / "slack.txt"
    if not (st.exists() and sl.exists()) or not st.read_text().startswith("rc 0"):
        return None, None
    m = re.search(r"^wns_noicap (\S+)", sl.read_text(), re.M)
    if not m:
        return None, None
    moved = re.search(r"SUMMARY moved (\d+)", (d / "verify_place.txt").read_text()) if (d / "verify_place.txt").exists() else None
    return 1000.0 / (PERIOD - float(m.group(1))), (int(moved.group(1)) if moved else None)


def stats(xs):
    n = len(xs)
    if n == 0:
        return "n 0"
    m = sum(xs) / n
    if n < 2:
        return f"{m:+.2f} % (n 1)"
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    t = m / (sd / math.sqrt(n)) if sd > 0 else float("inf")
    return f"{m:+.2f} % (sd {sd:.2f}, t {t:.2f}, n {n})"


def main():
    designs = sys.argv[1:] or ["rv_mul", "rv_big", "fir"]
    allr = []
    print("| design | naming | off s1 / s2 / s3 | on s1 / s2 / s3 | on vs off per seed | mean |")
    print("|---|---|---|---|---|---|")
    summ = {}
    for d in designs:
        dr, offm, onm = [], [], []
        for nm, voff, von in NAMINGS:
            a = [mhz(d, voff, s) for s in (1, 2, 3)]
            b = [mhz(d, von, s) for s in (1, 2, 3)]
            r = [(y[0] / x[0] - 1) * 100 if (x[0] and y[0]) else None for x, y in zip(a, b)]
            rr = [x for x in r if x is not None]
            dr += rr
            offm += [x[0] for x in a if x[0]]
            onm += [x[0] for x in b if x[0]]
            f = lambda xs: " / ".join(f"{x[0]:.2f}" + (f" (m{x[1]})" if x[1] else "") if x[0] else "-" for x in xs)
            print(f"| {d} | {nm} | {f(a)} | {f(b)} | {' / '.join(f'{x:+.1f}' if x is not None else '-' for x in r)} | {stats(rr)} |")
        allr += dr
        mo = sum(offm) / len(offm) if offm else float("nan")
        mn = sum(onm) / len(onm) if onm else float("nan")
        summ[d] = (mo, mn, dr)
    print()
    for d, (mo, mn, dr) in summ.items():
        print(f"{d}: mean off {mo:.2f} MHz, on {mn:.2f} MHz ({(mn / mo - 1) * 100:+.2f} %); paired {stats(dr)}")
    print(f"all designs, paired on vs off: {stats(allr)}")


if __name__ == "__main__":
    main()
