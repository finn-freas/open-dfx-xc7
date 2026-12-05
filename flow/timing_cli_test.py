"""Tests of `ofx timing` -n / --max-paths and --through (ofx/timing.py), and of the report options of `ofx dfx build`
(ofx/cli.py dfx_argv, ofx/_native_run.py).

  python3 flow/timing_cli_test.py          cases on a synthetic report.json (no build, no nextpnr)
Exit status 1 on any failure."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import cli, timing

NPATHS = 5


def pin(cell, port):
    return {"cell": cell, "port": port, "loc": [10, 100]}


def path(k, slack, check="setup"):
    src, lut, dst = f"ff_src{k}", f"lut{k}", f"ff_dst{k}"
    steps = [
        {"type": "clk-to-q", "delay": 0.35, "from": pin(src, "Q"), "to": pin(src, "Q")},
        {"type": "routing", "delay": 0.5, "net": f"net_a{k}", "from": pin(src, "Q"), "to": pin(lut, "A1")},
        {"type": "logic", "delay": 0.15, "from": pin(lut, "A1"), "to": pin(lut, "O5")},
        {"type": "routing", "delay": 0.1, "net": f"net_b{k}[0]", "from": pin(lut, "O5"), "to": pin(dst, "D")},
        {"type": "setup", "delay": 0.1, "from": pin(dst, "D"), "to": pin(dst, "D")},
    ]
    return {"check": check, "endpoint": pin(dst, "D"), "from": "posedge clk", "to": "posedge clk", "path": steps,
            "requirement": 10.0, "slack": slack}


def fixture(d):
    paths = [path(k, 1.0 + k) for k in range(NPATHS)] + [path(k, 0.5 + k, "hold") for k in range(2)]
    eps = [{"cell": f"ff_dst{k}", "port": "D", "type": "SLICE_FFX", "from": "posedge clk", "to": "posedge clk",
            "setup": [10, 1.0 + k], "hold": [0, 0.5 + k], "arrival": [1.0, 2.0]} for k in range(NPATHS)]
    rep = {"clocks": [{"net": "clk", "name": "clk", "period": 10, "high": 5, "offset": 0}],
           "fmax": {"clk": {"achieved": 100.0, "constraint": 100}}, "critical_paths": [], "endpoints": eps,
           "paths": paths, "utilization": {}}
    (Path(d) / "report.json").write_text(json.dumps(rep))
    (Path(d) / "nextpnr.log").write_text("Info: Max frequency for clock 'clk': 100.00 MHz (PASS at 100.00 MHz)\n")


def run(d, **kw):
    a = SimpleNamespace(paths=1, hold=False, from_=None, to=None, list=5, through=None)
    a.__dict__.update(kw)
    timing.netlist.cache_clear()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        timing.print_timing([d], a)
    return out.getvalue()


def main():
    fails = []

    def check(name, ok):
        print(("PASS " if ok else "FAIL ") + name)
        if not ok:
            fails.append(name)

    with tempfile.TemporaryDirectory() as d:
        fixture(d)
        o = run(d, paths=2)
        check("paths 2 prints two setup paths", o.count("Slack (MET)") == 2 + 2 and "note:" not in o.split("Min Delay")[0])
        o = run(d, paths=NPATHS + 3)
        check("more than stored: note says requested and available",
              f"note: {NPATHS + 3} paths requested, {NPATHS} available: report.json holds {NPATHS}" in o)
        check("note names the hold group too", "note: 8 paths requested, 2 available" in o)
        check("all stored setup paths printed", o.count("Slack (MET)") == NPATHS + 2)
        o = run(d, paths=2)
        check("request within what is stored: no note", "note:" not in o)
        o = run(d, paths=9, through=["net_a3"])
        check("--through net: one setup path, endpoint ff_dst3", "ff_dst3" in o and "ff_dst2" not in o.split("Max Delay Paths")[1])
        check("--through reports count and the unmet request",
              "1 of 7 stored paths pass" in o and "1 available: 1 stored path(s) of this group pass --through" in o)
        o = run(d, paths=9, through=["lut*/A1"])
        check("--through cell/pin glob matches every setup and hold path", "7 of 7 stored paths pass" in o)
        o = run(d, paths=9, through=["net_b1[0]"])
        check("--through brackets are literal", "2 of 7 stored paths pass" in o)
        o = run(d, paths=9, through=["net_b3*", "ff_dst3/D"])
        check("--through two patterns in path order", "1 of 7 stored paths pass" in o)
        o = run(d, paths=9, through=["net_b3*", "ff_dst3/D"])
        check("--through net then its own load pin (same hop)", "1 of 7 stored paths pass" in o)
        o = run(d, paths=9, through=["lut3/O5", "net_b3*"])
        check("--through driver pin then its own net (same hop)", "1 of 7 stored paths pass" in o)
        o = run(d, paths=NPATHS + 2, through=["net_a0"])
        check("--through note shows removed paths; cap note otherwise",
              "(4 do not)" in o and "pass --through" in o and "report.json holds" not in o)
        o = run(d, paths=9, through=["ff_dst3/D", "net_a3"])
        check("--through two patterns in the wrong order match nothing", "0 of 7 stored paths pass" in o
              and "(no path matches)" in o)

    parsed = {}
    orig_fn = cli.cmd_timing
    cli.cmd_timing = lambda a: parsed.update(a=a)
    try:
        cli.main(["timing", "-n", "7", "--through", "a", "--through", "b"])
    except SystemExit:
        pass
    finally:
        cli.cmd_timing = orig_fn
    a = parsed.get("a")
    check("cli: -n 7 --through a --through b parsed", a is not None and a.paths == 7 and a.through == ["a", "b"])

    proj = SimpleNamespace(dfx={"partitions": [{"default_rms": ["xor"]}], "timing_allow_fail": []}, seed=1,
                           timing={"nextpnr": None, "report_paths": 0})
    base = cli.dfx_argv(proj, None, False)
    check("dfx_argv without report_paths is unchanged", "--report-paths" not in base and base[-1] == "--run")
    proj.timing = {"nextpnr": "/x/nextpnr", "report_paths": 10}
    with_rp = cli.dfx_argv(proj, None, False)
    check("dfx_argv with report_paths adds --report-paths 10 and nothing else",
          [x for x in with_rp if x not in ("--report-paths", "10")] == base)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
