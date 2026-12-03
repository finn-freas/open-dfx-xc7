# yosys-xilinx-dsp-clk-polarity (draft, not posted, not in the release)

Base: YosysHQ/yosys 3718f7f13 (= oss-cad-suite's Yosys 0.70+186, the installed yosys). Worktree
build/src/yosys-dspclk (branch dspclk), two commits, two patch files:
- `docs/drafts/yosys-xilinx-dsp-clk-polarity.patch` (+28/-16 in techlibs/xilinx/xilinx_dsp.pmg, xilinx_dsp_CREG.pmg,
  xilinx_dsp_cascade.pmg): the asked-for fix.
- `docs/drafts/yosys-xilinx-dsp-preadd-reg.patch` (+18/-1 in xilinx_dsp.pmg): a second xilinx_dsp bug found on the
  same reproducer (below). Independent of the first (applies alone or on top).
Test: `docs/drafts/yosys-xilinx-dsp-clk-polarity/` (run_test.sh, noop.sh, dsp_clkpol.v, testbenches, mk_sim_lib.py,
build_plugin.sh). Nothing installed; the installed yosys was not rebuilt. Agent note: docs/wip/lutram-arcs.md.

## Problem 1: a register absorbed into a DSP48E1 changes its clock edge
Found by the xdc5 agent (docs/wip/xdc5.md, designs/xdc/x_neg_dsp): without its `(* keep *)` attributes, the
rising-edge register `a` in front of a DSP48E1 instantiated with `IS_CLK_INVERTED=1` ends up inside the DSP (ADREG,
BREG); the DSP captures on the falling edge, so the register now does too.

Root cause: the register-absorption subpatterns `in_dffe` / `out_dffe` of xilinx_dsp.pmg, xilinx_dsp_CREG.pmg and
xilinx_dsp_cascade.pmg contain

    // DSP48E1 does not support clock inversion
    select param(ff, \CLK_POLARITY).as_bool()

i.e. they accept any rising-edge register and never look at the DSP's `IS_CLK_INVERTED`. A DSP that yosys creates
from `$mul` has no `IS_CLK_INVERTED` (rising), but an instantiated one can have it set, and then every absorbed
register (A/B/D/AD inputs, M/P outputs, C input, the ACOUT/BCOUT cascade register) flips its active edge. The
symmetric case (falling-edge register, rising DSP) was already refused by the same line.

## Change 1
- each pattern computes the DSP's capture edge `clkpol = !IS_CLK_INVERTED` (unset = 0 = rising) and passes it to
  `in_dffe` / `out_dffe`, which now require `CLK_POLARITY == clkpol` (a `filter`: it depends on state, a `select`
  cannot). In xilinx_dsp_cascade.pmg the register between two DSPs is replaced by the previous DSP's A/B pipeline
  register (ACOUT/BCOUT after ACASCREG/BCASCREG stages), so it is checked against that DSP.
- consequence beyond the fix: a falling-edge register next to a DSP with `IS_CLK_INVERTED=1` can now be absorbed
  (it captures on the same edge; simulated equal below). DSP48A/DSP48A1 (xilinx_dsp48a.pmg) have no clock inversion
  attribute and are unchanged.
- `IS_CLK_INVERTED` is not in kernel/constids.inc, and this yosys only accepts static ids in `\name` / `ID()`, so the
  patch looks the name up in the design's id pool (`dsp->module->design->twines().find(...)`; not found = no cell
  has the parameter = rising). Upstream would rather add `X(IS_CLK_INVERTED)` to constids.inc and write
  `\IS_CLK_INVERTED`; the lookup keeps the patch inside the .pmg files so it can be tested as a plugin.

## Problem 2 (found on the same reproducer): pre-adder removed under a register that is still needed
With `IS_CLK_INVERTED=0` (so problem 1 is not involved) x_neg_dsp still synthesizes wrong: `a <= a + sw + 1` feeds
A and B of the multiplier. xilinx_dsp takes `a` as ADREG with the `$add` as pre-adder, and also as B2REG with
`sigB` = the `$add` output; packing removes the `$add` (`pm.autoremove(preAdder)`), so B and the D input of the
fabric register `a` (which still drives its own increment) are left undriven: `check` reports 8 undriven bits, the
netlist multiplies by a constant 0 (simulated: led stuck at 0). The `nusers(Y) == 2` guard of the pre-adder match
only checks the adder's output, not whether the ADREG register dies with the absorption.
Change 2: the ADREG match records whether the register drives nothing but this DSP's A input (no other cell, no
other port of the DSP: `ffADprivate`); the pre-adder / pre-subtractor matches require it (`filter !ffAD ||
ffADprivate`). Otherwise the matcher's `optional` branch without a pre-adder is taken: the register is absorbed as
A2REG and B2REG and stays in the fabric for its other sinks.

## Evidence (offline; `bash docs/drafts/yosys-xilinx-dsp-clk-polarity/run_test.sh`, ~6 min, out build/lram/dsp/test)
The plugin vehicle: xilinx_dsp is built from the upstream source (+ patches) as a plugin pass
(`build_plugin.sh`: pmgen + one g++, ~30 s, <1 GB) and synth_xilinx runs in three pieces with the plugin pass in
place of xilinx_dsp (the map_dsp section of `help synth_xilinx`, family xc7). `plugstock` (unpatched source through
the same vehicle) gives the same netlists and results as the installed yosys, so the vehicle changes nothing itself.
Simulation: Icarus, RTL and netlist against one copy of yosys's cells_sim.v whose DSP48E1 model honours
`IS_CLK_INVERTED` (the stock model stops with `$fatal`; mk_sim_lib.py clocks its registers with CLK ^ IS_CLK_INVERTED),
inputs changing 2 ns after every edge and outputs sampled 1 ns before every edge, 400 half-cycles, compared from the
third cycle on. Netlist flip-flops with an undefined INIT are simulated at the value nextpnr configures (primitive
default, fasm.cc). DSP registers absorbed per DSP (inv = IS_CLK_INVERTED; u_a has its A register, u_p its product
register, u_c its C register in the fabric in the RTL):

| case | stock / plugstock | clkpol | clkpol + preadd |
|---|---|---|---|
| dsp_clkpol: rising regs, inv=1 | **DIFFER**: AREG, MREG, CREG absorbed | EQUAL, none absorbed | EQUAL |
| falling regs, inv=0 | EQUAL, none absorbed | EQUAL, none | EQUAL |
| falling regs, inv=1 | EQUAL, none absorbed | EQUAL, AREG, MREG, CREG absorbed | EQUAL |
| rising regs, inv=0 | EQUAL, AREG, MREG, CREG | EQUAL, same | EQUAL, same |
| x_neg_dsp without keep (inv=1) | **DIFFER**: ADREG + BREG, pre-adder | EQUAL, none absorbed | EQUAL |
| x_neg_dsp without keep, inv=0 | **DIFFER**: ADREG + BREG, B undriven | **DIFFER** (problem 2) | EQUAL: AREG + BREG, no pre-adder |

`RESULT PASS`: every clkpol netlist equals its RTL except the inv=0 x_neg_dsp case (problem 2), every
clkpol + preadd netlist equals its RTL.

Equivalence (`ofx check equiv` / flow/equiv.py, `--gold rtl --seq`, project build/lram/dsp/equiv/x_neg_dsp):
the stock netlist of x_neg_dsp (no keep): FAILED, counterexamples on 6 DSP port partitions (A, B, D, INMODE, CEAD,
CEB2) and the DSP parameter compare flags ADREG / BREG / BCASCREG / USE_DPORT; the netlist with both patches
(plugin, `flow/equiv.py synth --json`): PROVEN (45/45 partitions). The check does not prove DSP arithmetic (the DSP is
cut, its parameters compared), so it sees this bug as "the DSP's ports or parameters changed", which is the case.

No-op (`noop.sh`): netlists with both patches byte-identical to the unpatched pass on qor_fir (32 DSP48E1),
qor_rv_big (4 DSP48E1) and dsp_clkpol at inv=0 (`NOOP PASS`); no design of the benches has an inverted DSP clock.

## Composition with the other yosys drafts
- yosys-xilinx-dsp-init: applies on top, both orders (tested with `git apply`).
- yosys-xilinx-dsp-pipeline: textual conflict in xilinx_dsp_cascade.pmg (both edit the AREG/BREG code blocks);
  needs a rebase. Logically compatible: its new cascade matches call the same `in_dffe` (so they get the edge check),
  and its register move behind adder trees requires rising-edge registers and leaves them as fabric `$dff` that
  `out_dffe` then checks.

## Also recorded (no fix here)
- Problem 3 (simulation only): when xilinx_dsp absorbs a register that stays in the fabric for other sinks, it sets
  that register's init to x (xilinx_dsp.cc, lambda `f`: the init of the absorbed Q bits becomes Sx). The netlist then
  simulates with x where the RTL has 0 (seen on x_neg_dsp inv=0 with change 2: FDRE `INIT(1'hx)`). In hardware it is
  harmless: absorption requires init 0/x, and nextpnr configures an undefined FDRE/FDCE INIT as 0 (fasm.cc).
- Falling-edge block RAM read (the xdc5 agent's third finding, "yosys does not infer a block RAM for a falling-edge
  read"): not reproduced in that form with this yosys. A 1024x18 RAM with a falling-edge read (rising or falling
  write) and a 2048x9 initialised ROM with a falling-edge read both map to RAMB18E1 (build/lram/dsp/negbram/), but
  the falling edge is made with an `INV` cell in the clock path (BUFG -> INV -> CLKARDCLK), i.e. a LUT on the clock,
  not with `IS_CLKARDCLK_INVERTED`. That is legal but puts the block RAM clock through fabric routing (skew, an
  extra clock net); designs/xdc/x_neg_bram instantiates RAMB18E1 itself, so it does not exercise inference.
  A fix would teach the xc7 block RAM mapping (memory_libmap lib / brams_map) to use the clock inversion attribute.

## Not done / open
- No in-tree yosys build (the plugin is built from the patched source files; a full build fits in memory with
  toolchain/buildenv/build_yosys_full.sh, -j2, if wanted).
- The cascade path (two DSPs with a register between them) is changed but not exercised by the test.
- Not posted upstream.
