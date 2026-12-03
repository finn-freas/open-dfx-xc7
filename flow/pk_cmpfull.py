"""Full import (nextpnr's own routes timed by Vivado) of a variant against cb_all2's, seed by seed, next to the exact
import (Vivado routes to our pins). usage: cmpfull.py VARIANT..."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exact_mode
OUT = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact")
DESIGNS = ["rv_soc", "bram", "rv_big", "rv_mul"]


def fmax(name):
    f = OUT / name / "slack.txt"
    exact_mode.seen(OUT / name)
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (5.0 - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


print("| design seed | cb_all2 exact | cb_all2 full | " + " | ".join(f"{v} exact | {v} full" for v in sys.argv[1:]) + " |")
print("|---" * (3 + 2 * len(sys.argv[1:])) + "|")
for d in DESIGNS:
    dq = "_dq" if d == "rv_mul" else ""
    for s in (1, 2, 3):
        be, bf = fmax(f"{d}_p5_ua_dxy{dq}_s{s}_exact"), fmax(f"{d}_p5_ua_dxy{dq}_s{s}_full_exact")
        if not bf:
            continue
        row = [f"{d} s{s}", f"{be:.1f}", f"{bf:.1f}"]
        for v in sys.argv[1:]:
            e, f = fmax(f"{d}_p5_{v}{dq}_s{s}_exact"), fmax(f"{d}_p5_{v}{dq}_s{s}_full_exact")
            row.append(f"{e:.1f} ({100 * (e / be - 1):+.1f} %)" if e else "-")
            row.append(f"{f:.1f} ({100 * (f / bf - 1):+.1f} %)" if f else "-")
        print("| " + " | ".join(row) + " |")
