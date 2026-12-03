"""Unit cases for the hold-fix verdict in flow/build_pr_native.py (timing_misses, failed_timing).

    python3 flow/hold_verdict_test.py      -> "ok N cases" or an AssertionError"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pr_native as B

PRE = "Warning: Hold/min time violation for clock 'posedge clk':\n"
PRE_ERR = "ERROR: Hold/min time violation for clock 'posedge clk':\n"
FMAX_OK = "Info: Max frequency for clock 'clk': 120.00 MHz (PASS at 100.00 MHz)\n"
FMAX_BAD = "Warning: Max frequency for clock 'clk': 90.00 MHz (FAIL at 100.00 MHz)\n"
FIXED = "Info: Hold-fix: 3 detour(s) + 1 feedthrough buffer(s) total; 0 hold violation(s) remain.\n"


def verdict(n):
    return f"Info: Hold-fix verdict: {n} hold violation(s) remain.\n"


def left(kind, n):
    return f"{kind}: Hold/min time violation: {n} remain after hold-fix\n"


def run(log):
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "nextpnr.log").write_text(log)
        return B.timing_misses(Path(t)), B.failed_timing(Path(t))


CASES = [
    (FMAX_OK, True, False),
    (FMAX_OK + PRE, False, False),
    (FMAX_OK + PRE_ERR, False, True),
    (FMAX_OK + PRE + PRE + FIXED + verdict(0), True, False),
    (FMAX_OK + PRE_ERR + FIXED + verdict(0), True, False),
    (FMAX_OK + PRE + verdict(2), False, True),
    (FMAX_BAD + PRE + FIXED + verdict(0), False, False),
    (FMAX_OK + verdict(0), True, False),
    (FMAX_OK + PRE_ERR + verdict(7) + left("ERROR", 7), False, True),
    (FMAX_OK + PRE + verdict(5) + left("Warning", 5), False, False),
]

for i, (log, empty, failed) in enumerate(CASES):
    misses, ft = run(log)
    assert (misses == []) == empty, (i, misses)
    assert ft == failed, (i, ft)
for log, n in ((FMAX_OK + PRE + verdict(2), 2), (FMAX_OK + PRE_ERR + verdict(7) + left("ERROR", 7), 7),
               (FMAX_OK + PRE + verdict(5) + left("Warning", 5), 5)):
    misses, _ = run(log)
    assert misses == [f"Hold/min time violation: {n} remain after hold-fix"], misses
print(f"ok {len(CASES) + 3} cases")
