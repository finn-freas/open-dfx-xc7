"""defaults stage: an xc7a50t-1 project gets the calibrated release plan of an xc7a35t-1 project (one die, the same
calibrated / tuned chipdbs of the xc7a50t fabric), flat and DFX, and other speed grades do not.

  cal_parts_check.py --prefix PREFIX     PASS / FAIL lines; exit 1 on a FAIL

flat: defaults.plan of examples/blinky_a50 (nexys-a7-50t, xc7a50tcsg324-1) against examples/blinky_cma7
(cmod-a7-35t, xc7a35tcpg236-1): the same tuned chipdb, nextpnr arguments and placer tuning arguments, none of them
empty. DFX: defaults.dfx_release of examples/dfx_a50 (xc7a50t) gives the release variant of examples/rv_pr (xc7a35t).
Speed grade: the gate stays at -1 (an xc7a50t-2 / -1L name does not match)."""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import defaults, project as P


def load(name):
    return P.Project(P.find(str(ROOT / "examples" / name)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prefix", required=True)
    a = ap.parse_args()
    tc = Path(a.prefix)
    fails = 0

    def check(ok, what):
        nonlocal fails
        print(f"{'PASS' if ok else 'FAIL'} {what}")
        fails += 0 if ok else 1

    p50, p35 = load("blinky_a50"), load("blinky_cma7")
    check(p50.part.startswith("xc7a50t") and p35.part.startswith("xc7a35t"), f"parts {p50.part} / {p35.part}")
    d50 = defaults.plan(p50, p50.constraints[0], toolchain=tc)
    d35 = defaults.plan(p35, p35.constraints[0], toolchain=tc)
    for k in ("tuned_chipdb", "nextpnr_args", "tuning_args"):
        check(bool(d50.get(k)) and d50.get(k) == d35.get(k), f"flat plan {k}: 50T == 35T, not empty")
    check(d50["options"].get("placer_tuning") is True, "flat plan: placer_tuning on for the 50T project")
    v50, c50, why50 = defaults.dfx_release(load("dfx_a50"), toolchain=tc)
    v35, c35, why35 = defaults.dfx_release(load("rv_pr"), toolchain=tc)
    check(v50 is not None and v50 == v35 and c50 == c35,
          f"dfx release variant: dfx_a50 (xc7a50t) == rv_pr (xc7a35t) ({why50 or 'available'})")
    for part, want in (("xc7a35tcsg324-1", True), ("xc7a50tcsg324-1", True), ("xc7a50ticsg324-1L", False),
                       ("xc7a50tcsg324-2", False), ("xc7a100tcsg324-1", False)):
        check(bool(re.match(defaults.CONFIG["cal_parts"], part)) == want, f"cal_parts {part}: {want}")
    print(f"== cal_parts_check: {fails} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
