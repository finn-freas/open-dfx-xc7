"""Timer agent: source edits of the timer-cal2 draft on the tmr worktree (idempotent). The arc-dump option was added
by hand before this script (xilinx.cc); this adds
  1. xilinx: routed delay of a LUT input after fixup_routing (SDF / final reports showed the placement estimate)
  2. xilinx: Vivado's default system jitter (0.050 ns) as clock uncertainty, -o system-jitter=NS (0 = off)
  3. gen: SITE_CARRY site-pip class (COUT -> CIN hop), --lut-pin-delay may go down to -20"""
from pathlib import Path

S = Path.home() / "open-dfx-xc7/build/src/nextpnr-tmr/himbaechel/uarch/xilinx"
B = chr(92)

p = S / "clock_tree.cc"
t = p.read_text()
if "lut_input_route_delay" not in t:
    old = '''bool XilinxImpl::getArcDelayOverride(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const
{
    if (!ct_enabled)
        return false;
'''
    new = '''// After fixup_routing a LUT input sits on its physical pin (A1..A6), whose site wire the route never reached: the
// router came in over a permutation pip onto the wire of the logical position.  Context::getNetinfoRouteDelay
// then finds no route and returns the placement estimate, so the SDF and every report written after routing
// carried estimates on LUT inputs (392 ps below the routed delay on average on rv_soc).  The route's delay is
// the delay to the tile wire of the physical pin plus that pin's permutation pip, which has the pin's timing
// class whatever logical position it leads to.
bool XilinxImpl::lut_input_route_delay(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const
{
    if (net_info->wires.empty() || sink.cell == nullptr || net_info->driver.cell == nullptr)
        return false;
    const IdString driver_type = net_info->driver.cell->type;
    if (driver_type == id_PSEUDO_GND || driver_type == id_PSEUDO_VCC)
        return false; // constant nets have no single source wire
    WireId src_wire = ctx->getNetinfoSourceWire(net_info);
    if (src_wire == WireId())
        return false;
    bool found = false;
    DelayQuad result(std::numeric_limits<delay_t>::max(), std::numeric_limits<delay_t>::lowest());
    for (auto dst_wire : ctx->getNetinfoSinkWires(net_info, sink)) {
        if (net_info->wires.count(dst_wire))
            return false; // routed as it stands
        PipId entry;
        for (auto pip : ctx->getPipsUphill(dst_wire)) {
            const bool is_permutation = chip_pip_info(ctx->chip_info, pip).flags == PIP_LUT_PERMUTATION;
            if (is_permutation && net_info->wires.count(ctx->getPipSrcWire(pip))) {
                entry = pip;
                break;
            }
        }
        if (entry == PipId())
            return false;
        DelayQuad d = ctx->getPipDelay(entry) + ctx->getWireDelay(dst_wire);
        WireId cursor = ctx->getPipSrcWire(entry);
        while (cursor != WireId() && cursor != src_wire) {
            auto it = net_info->wires.find(cursor);
            if (it == net_info->wires.end() || it->second.pip == PipId())
                break;
            d = d + ctx->getPipDelay(it->second.pip) + ctx->getWireDelay(cursor);
            cursor = ctx->getPipSrcWire(it->second.pip);
        }
        if (cursor != src_wire)
            return false;
        d = d + ctx->getWireDelay(src_wire);
        result.rise.min_delay = std::min(result.rise.min_delay, d.rise.min_delay);
        result.rise.max_delay = std::max(result.rise.max_delay, d.rise.max_delay);
        result.fall.min_delay = std::min(result.fall.min_delay, d.fall.min_delay);
        result.fall.max_delay = std::max(result.fall.max_delay, d.fall.max_delay);
        found = true;
    }
    if (!found)
        return false;
    delay = result;
    return true;
}

bool XilinxImpl::getArcDelayOverride(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const
{
    if (lut_inputs_fixed && lut_input_route_delay(net_info, sink, delay))
        return true;
    if (!ct_enabled)
        return false;
'''
    assert old in t
    t = t.replace(old, new, 1)
    old = '''void XilinxImpl::init_clock_tree()
{
'''
    new = '''void XilinxImpl::init_clock_tree()
{
    // Vivado takes sqrt(2) * system jitter / 2 off every setup requirement of a constrained clock; its default
    // system jitter is 0.050 ns (35 ps of uncertainty).  set_system_jitter in the XDC overrides this.
    std::string jitter = ctx->args.options.count("system-jitter")
                                 ? ctx->args.options.at("system-jitter").as<std::string>()
                                 : "0.050";
    if (std::strtod(jitter.c_str(), nullptr) > 0 && !ctx->settings.count(ctx->id("timing/systemJitter")))
        ctx->settings[ctx->id("timing/systemJitter")] = jitter;
'''
    assert old in t
    t = t.replace(old, new, 1)
    if "#include <cstdlib>" not in t:
        t = t.replace('#include "log.h"', '#include <cstdlib>' + chr(10) + '#include "log.h"', 1)
    p.write_text(t)

p = S / "xilinx.h"
t = p.read_text()
if "lut_input_route_delay" not in t:
    old = '''    bool getArcDelayOverride(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const override;
'''
    new = '''    bool getArcDelayOverride(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const override;
    bool lut_input_route_delay(const NetInfo *net_info, const PortRef &sink, DelayQuad &delay) const;
    bool lut_inputs_fixed = false; // fixup_routing has moved the LUT inputs onto their physical pins
'''
    assert old in t
    p.write_text(t.replace(old, new, 1))

p = S / "xilinx.cc"
t = p.read_text()
if "lut_inputs_fixed = true" not in t:
    old = '''    fixup_routing();
    ctx->assignArchInfo();
'''
    new = '''    fixup_routing();
    lut_inputs_fixed = true;
    ctx->assignArchInfo();
'''
    assert old in t
    t = t.replace(old, new, 1)
    old = '''    specific.add_options()("clock-tree", po::value<std::string>(),'''
    new = '''    specific.add_options()("system-jitter", po::value<std::string>(),
                           "system jitter in ns for the clock uncertainty of constrained clocks, as Vivado's "
                           "sqrt(2) * jitter / 2 (default 0.050 = Vivado's default, 35 ps; 0 = none; "
                           "set_system_jitter in the XDC overrides it)");
    specific.add_options()("clock-tree", po::value<std::string>(),'''
    assert old in t
    t = t.replace(old, new, 1)
    p.write_text(t)

p = S / "gen/xilinx_gen.py"
t = p.read_text()
if "SITE_CARRY" not in t:
    old = '''def slice_ff_bypass_class(bel_name, bel_pin):
    if "SLICE_FF_BYPASS" not in CELL_CAL.get("site_pips", {}):
        return "SITE_NULL"
'''
    new = '''def site_carry_class(name):
    # The carry chain's hop from one slice to the next (CARRY4 CO3 -> COUT -> CIN) is dedicated wiring that Vivado
    # times at zero; with --cell-timing site_pips.SITE_CARRY its three stub site pips get that class instead of
    # SITE_NULL (20 ps each, 60 ps per CARRY4 of a chain).
    if name in ("CIN", "COUT", "COUTUSED") and "SITE_CARRY" in CELL_CAL.get("site_pips", {}):
        return "SITE_CARRY"
    return "SITE_NULL"

def slice_ff_bypass_class(bel_name, bel_pin):
    if bel_name == "COUTUSED":
        return site_carry_class(bel_name)
    if "SLICE_FF_BYPASS" not in CELL_CAL.get("site_pips", {}):
        return "SITE_NULL"
'''
    assert old in t
    t = t.replace(old, new, 1)
    old = '''            add_pip(lookup_site_wire(pin.site_wire()), pin.tile_wire().name(),
                pip_class=PipClass.SITE_EXIT, timing="SITE_NULL")
'''
    new = '''            add_pip(lookup_site_wire(pin.site_wire()), pin.tile_wire().name(),
                pip_class=PipClass.SITE_EXIT,
                timing=site_carry_class(pn) if s.site_type() in ("SLICEL", "SLICEM") else "SITE_NULL")
'''
    assert old in t
    t = t.replace(old, new, 1)
    old = '''            add_pip(pin.tile_wire().name(), lookup_site_wire(pin.site_wire()),
                pip_class=PipClass.SITE_ENTRANCE, timing="SITE_NULL")
'''
    new = '''            add_pip(pin.tile_wire().name(), lookup_site_wire(pin.site_wire()),
                pip_class=PipClass.SITE_ENTRANCE,
                timing=site_carry_class(pn) if s.site_type() in ("SLICEL", "SLICEM") else "SITE_NULL")
'''
    assert old in t
    t = t.replace(old, new, 1)
    old = '''            ch.timing.set_pip_class("DEFAULT", f"LUT_PIN_A{j}", delay=TimingValue(20 + LUT_PIN_DELAY[j - 1]))'''
    new = '''            ch.timing.set_pip_class("DEFAULT", f"LUT_PIN_A{j}", delay=TimingValue(max(0, 20 + LUT_PIN_DELAY[j - 1])))'''
    assert old in t
    t = t.replace(old, new, 1)
    p.write_text(t)
print("ok")
