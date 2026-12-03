"""Unit tests of the `ofx dfx build` candidate choice (flow/build_pr_native.py pick / select_build / timing_misses,
M2: the fastest candidate that meets timing) on crafted candidate directories (nextpnr.log + report.json); no
nextpnr run. Exit status 1 on any failure.

  python3 flow/dfx_select_test.py [--out DIR]
"""
import argparse
import json
import shutil
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flow"))
import build_pr_native as bpn

PASS_INFO = ["Info: Max frequency for clock 'clk': 96.00 MHz (FAIL at 100.00 MHz)",
             "Info: Max frequency for clock 'clk': 120.00 MHz (PASS at 100.00 MHz)"]
TAF_FAIL = ["Warning: Max frequency for clock 'clk': 95.00 MHz (FAIL at 100.00 MHz)"]
ERR_FAIL = ["ERROR: Max frequency for clock 'clk': 99.00 MHz (FAIL at 100.00 MHz)"]
HOLD = ["Warning: Hold/min time violation for clock 'clk':"]
XCLOCK = ["Warning: Max frequency for  posedge clk -> negedge clk: 90.00 MHz (FAIL at 100.00 MHz)"]
MAXDLY = ["Warning: Max delay for set_max_delay posedge clk -> posedge clk (worst at x): 5.00 ns "
          "(FAIL at requirement 4.00 ns, slack -1.00 ns)"]
MINDLY = ["Warning: Min delay (set_min_delay) for posedge clk -> posedge clk (worst at x): 0.10 ns "
          "(FAIL at requirement 0.50 ns, slack -0.40 ns)"]
OTHER_FAIL = ["Warning: net 'u_FAIL_at_x' (FAIL at nothing) has no driver"]


def mk(work, name, lines, fmax, log=True):
    d = work / name
    d.mkdir(parents=True)
    if log:
        (d / "nextpnr.log").write_text("".join(ln + "\n" for ln in lines))
    f = fmax if isinstance(fmax, dict) else {"clk": fmax}
    (d / "report.json").write_text(json.dumps({"fmax": {k: {"achieved": v, "constraint": 100.0} for k, v in f.items()}}))
    (d / "top.bit").write_text(name)
    return d


CASES = [
    ("fail_then_pass", [("a", TAF_FAIL, 95, True), ("b", PASS_INFO, 120, True)], False, "b"),
    ("faster_fail_slower_pass", [("a", TAF_FAIL, 150, True), ("b", PASS_INFO, 110, True)], False, "b"),
    ("all_fail_exit", [("a", TAF_FAIL, 95, True), ("b", TAF_FAIL, 97, True)], False, "EXIT"),
    ("stale_error_log_counts", [("a", ERR_FAIL, 99, True), ("b", TAF_FAIL, 95, True)], False, "EXIT"),
    ("hold_violation_excluded", [("a", PASS_INFO + HOLD, 150, True), ("b", PASS_INFO, 110, True)], False, "b"),
    ("xclock_fail_excluded", [("a", PASS_INFO + XCLOCK, 150, True), ("b", PASS_INFO, 110, True)], False, "b"),
    ("max_delay_fail_excluded", [("a", PASS_INFO + MAXDLY, 150, True), ("b", PASS_INFO, 110, True)], False, "b"),
    ("min_delay_warning_not_a_miss", [("a", PASS_INFO + MINDLY, 150, True), ("b", PASS_INFO, 110, True)], False, "a"),
    ("missing_log_is_a_miss", [("a", [], 150, False), ("b", PASS_INFO, 110, True)], False, "b"),
    ("multi_clock_min_fmax", [("a", ["Warning: Max frequency for clock 'clk2': 190.00 MHz (FAIL at 200.00 MHz)"],
                               {"clk": 120, "clk2": 190}, True), ("b", PASS_INFO, {"clk": 110, "clk2": 210}, True)],
     False, "b"),
    ("fastest_clean_of_three", [("a", PASS_INFO, 110, True), ("b", PASS_INFO, 130, True), ("c", PASS_INFO, 120, True)],
     False, "b"),
    ("allow_fail_fastest", [("a", TAF_FAIL, 95, True), ("b", TAF_FAIL, 97, True)], True, "b"),
    ("allow_fail_prefers_clean", [("a", TAF_FAIL, 150, True), ("b", PASS_INFO, 110, True)], True, "b"),
    ("tie_first", [("a", PASS_INFO, 110, True), ("b", PASS_INFO, 110, True)], False, "a"),
    ("unrelated_fail_text", [("a", PASS_INFO + OTHER_FAIL, 150, True), ("b", PASS_INFO, 110, True)], False, "a"),
]


def run_case(work, name, cands, allow_fail, expect):
    w = work / name
    shutil.rmtree(w, ignore_errors=True)
    cs = [mk(w, n, lines, fm, log) for n, lines, fm, log in cands]
    dst = w / "sel"
    try:
        got = bpn.select_build(name, cs, dst, "top", False, allow_fail)
    except SystemExit as e:
        assert expect == "EXIT", f"exited ({e}), expected {expect}"
        assert "no candidate meets timing" in str(e) and not dst.exists(), str(e)
        return
    assert expect != "EXIT", f"chose {json.loads((dst / 'selected.json').read_text())['from']}, expected an exit"
    sel = json.loads((dst / "selected.json").read_text())
    assert got == dst and sel["from"] == expect, (sel, expect)
    assert (dst / "top.bit").read_text() == expect, "the chosen build is copied"
    assert sel["fmax"] == {c.name: bpn.fmax_of(c) for c in cs}, sel
    missed = {c.name for c in cs if bpn.timing_misses(c)}
    assert set(sel.get("timing_misses", {})) == missed, (sel, missed)


def t_cases(work):
    bad = []
    for name, cands, allow_fail, expect in CASES:
        try:
            run_case(work, name, cands, allow_fail, expect)
        except AssertionError as e:
            bad.append(f"{name}: {e}")
    assert not bad, "\n".join(bad)


def t_existing_and_dry(work):
    w = work / "existing"
    shutil.rmtree(w, ignore_errors=True)
    cs = [mk(w, "a", PASS_INFO, 110), mk(w, "b", PASS_INFO, 130)]
    dst = w / "sel"
    assert bpn.select_build("dry", cs, dst, "top", True) == dst and not dst.exists(), "a dry run copies nothing"
    dst.mkdir()
    (dst / "top.bit").write_text("earlier")
    assert bpn.select_build("again", cs, dst, "top", False) == dst
    assert (dst / "top.bit").read_text() == "earlier" and not (dst / "selected.json").exists(), \
        "a selection already made (its bitstream there) is kept"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build" / "dfx_select_test"))
    a = ap.parse_args()
    work = Path(a.out).resolve()
    work.mkdir(parents=True, exist_ok=True)
    tests = [(n, f) for n, f in globals().items() if n.startswith("t_")]
    bad = 0
    for n, f in tests:
        try:
            f(work)
            print(f"PASS {n}", flush=True)
        except Exception:
            bad += 1
            print(f"FAIL {n}\n{traceback.format_exc()}", flush=True)
    print(f"{len(tests) - bad} of {len(tests)} passed ({len(CASES)} selection cases)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
