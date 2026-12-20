import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ofx import reports, timing

LOG = """Info: Parsing XDC file...
Warning: create_generated_clock: target [get_pins dvi_reg/Q] matched nothing, so the clock is NOT created (on line 12)
Warning: create_generated_clock: the source [get_ports clck] matched nothing, so the clock is NOT created (on line 13)
Warning: XDC: get_cells: no cells matched 'nosuch2_reg'; the command takes the others only (on line 17)
Warning: set_property: [get_nets nosuch] matches no net, so it is NOT applied (on line 18)
Warning: XDC: set_property on 1 port target(s) that match no port of this design, NOT applied (pins the design does not use, or misspelt ports): [get_ports nosuch_port2] (line 15)
Warning: group_path is NOT applied: it names a report group and (-weight) a placement priority in Vivado (on line 9)
Warning: set_multicycle_path 2 -setup (on line 11) has no -hold 1 on the same paths: Vivado then moves the hold check
Warning: Clock net 'div' has no timing constraint and will be timed at the default 100.00 MHz.
Warning: clock 'nosuch_clk' (on line 20) is none of this design's clocks, so the exception is NOT applied to it
Warning: hold-model: hold not modelled for clocks clk_g -> div (two clock nets); reported as a violation, not fixed
Warning: HOLD NOT CLOSED: 0 endpoint(s) left below 0 hold slack
Warning: create_generated_clock: target [get_pins dvi_reg/Q] matched nothing, so the clock is NOT created (on line 12)
Info: Max frequency for clock 'clk': 120.00 MHz (PASS at 100.00 MHz)
"""


def main():
    n = 0
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / "nextpnr.log").write_text(LOG)
        w = reports.xdc_warnings(d)
        bodies = [b for _, b in w]
        assert len(w) == 9, w
        n += 1
        assert not any(b.startswith(("hold-model", "HOLD NOT CLOSED")) for b in bodies), bodies
        n += 1
        assert bodies.count(bodies[0]) == 1, "repeated line kept once"
        n += 1
        assert all(c for c, b in w if "match" in b or "none of this design" in b or "no timing constraint" in b), w
        n += 1
        assert [c for c, b in w if b.startswith("set_multicycle_path")] == [False], w
        n += 1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            k = reports.print_xdc_warnings(d)
        lines = out.getvalue().splitlines()
        assert lines[0].startswith("   CRITICAL WARNING: XDC: create_generated_clock: target [get_pins dvi_reg/Q]"), lines
        assert k == 8 and len(lines) == 9, (k, lines)
        n += 1
        reports.CONFIG["xdc_warning_max"] = 3
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            reports.print_xdc_warnings(d)
        lines = out.getvalue().splitlines()
        assert len(lines) == 4 and lines[-1].startswith("   ... 6 more XDC warning(s) in "), lines
        n += 1
        (d / "nextpnr.log").write_text("Info: Parsing XDC file...\nInfo: Max frequency for clock 'clk': 1 MHz\n")
        assert reports.xdc_warnings(d) == []
        n += 1
        assert reports.xdc_warnings(d / "none") == []
        n += 1
    found = timing.log_warnings(LOG)
    assert len(found["generated_clocks"]) == 3, found["generated_clocks"]
    n += 1
    ign = found["ignored_constraints"]
    assert any("no cells matched 'nosuch2_reg'" in x for x in ign), ign
    assert any("match no port of this design" in x for x in ign), ign
    assert any("matches no net" in x for x in ign), ign
    n += 1
    print(f"ok {n} cases")


if __name__ == "__main__":
    main()
