# nextpnr-xdc5-constraints = release patch 0042 (on patches 0001-0041)

Not posted anywhere. In `install/patches/nextpnr` as 0042 since 2026-11-11 (TREE b146bc93; `install/release_regress.sh` all stages PASS, `flow/xdc5_check.sh` 37 / 37 on the installed binary). Patch: `docs/drafts/nextpnr-xdc5-constraints.patch`, one commit
(`git format-patch`) on the release head e5304312 (`build/src/nextpnr-rel41`); worktree `build/src/nextpnr-xdc5`,
branch `xdc5`, commit 33a16c2a. 9 files, +762/-138 (about 100 of the removed lines are one loop body that moved one
level in). No `gen/` file and no `constids.inc` change: every chipdb still fits.

```bash
bash build/nextpnr-build/xdc5_build.sh xdc5        # -> build/nextpnr-build/xdc5/nextpnr-himbaechel
bash flow/xdc5_check.sh                            # 37 asserts on the reproducers; --io-bin adds 5 (IDDR / ODDR)
```

- **Build:** `build/nextpnr-build/xdc5.build.log`; the only compiler warning is the existing `xilinx.cc` `-Wsign-compare`.
- **Patch check:** `git apply --check` on a fresh checkout of e5304312 passes.
- **Style:** no clang-format here; added lines checked against the 120-column limit.
- **Vivado references** (2026-11-11, one Vivado 2025.2 invocation, `flow/xdc5_tools/vivado_ref.sh`,
  `vivado/build_xdc5.tcl`; results in `build\xdc5ref\<design>\` of the Vivado work directory, summary by
  `python3 flow/xdc5_tools/vivado_summary.py`): requirement and edge pair agree on every line that both tools time
  (table "Against Vivado" below). One disagreement was found and the patch changed for it: Vivado matches **no cell**
  for a register's RTL name without `_reg`, so that fallback was taken out again.

## What was wrong, what the patch does, and why that is Vivado's behaviour

### 1. `create_clock` on a pin (gap: a second clock on a register's clock pin, no message)
- **Before:** `create_clock -name hot -period 2 [get_pins {a_reg[0]/C}]` put the 2 ns clock on the *whole net* of that
  pin, replaced the net's own clock, and said nothing. `designs/xdc/x_clk_pin` (sys 10 ns on the port, hot 2 ns on one
  of 8 registers): `Max frequency for clock 'clk_g': 419.64 MHz (FAIL at 500.00 MHz)`, every register timed at 2 ns.
  (The hft note saw "no clock of that name" because reports print the net's name, not the clock's.)
- **Vivado:** a primary clock may be defined on a pin; its source point is time zero and it runs forward from there
  (UG903, "Primary Clocks": the clock tree delays upstream of the definition point are ignored). On one register's
  clock pin it clocks that register alone; the other loads keep the net's clock.
- **Patch:** a clock belongs to a whole net in nextpnr (a timing domain is a clock net and an edge), so:
  - a driver pin (`u_bufg/O`, a GT's `TXOUTCLK`) is its net, as before (x_clk_pin_drv);
  - load pins that are *every* load of their net are that net, with an info line (x_clk_pin_in, `u_bufg/I`);
  - the input of a clock buffer that shares its net is the buffer's output net, with an info line (no reproducer
    exercises this branch);
  - **some of a net's loads: refused with a warning**, the net keeps its clock:
    `create_clock: [get_pins {a_reg[0]/C}] names 1 of the 8 load pin(s) of net 'clk_g'. Vivado would start clock 'hot'
    at those pins only and leave the other loads on the net's own clock; here a clock belongs to a whole net, so the
    clock is NOT created (on line 13). For a tighter requirement on those registers use set_max_delay -from / -to them.`
- **Status: warning only** for the per-register case (a per-pin clock needs a domain key of net + pin in the timing
  analysis; not done). The three forms that are a whole net are applied.

### 2. A clock defined on the pad and again behind the BUFG
- **Before:** `create_clock -name rxc [get_ports rxc]` + `create_clock -name rxc_buf [get_nets rxc_g]` (LiteX writes
  its XDCs this way) gave two unrelated clocks. `set_input_delay -clock rxc` then had a launch domain (the pad clock)
  and a capture domain (the BUFG net) with no relationship, and the port check read `FAIL at requirement 0.00 ns`.
- **Vivado:** both are primary clocks; the second replaces the first from its net on and its delay counts from that
  net (UG906 methodology check TIMING-4, "Invalid Primary Clock Redefinition on a Clock Tree": "defined downstream of
  clock ... and overrides its insertion delay and/or waveform definition"). All clocks are timed as related unless an
  exception says otherwise, so the port path gets the edge relationship of the two waveforms. On disk, same construct
  (`build/lowlat/viv/nv_rgmii/io_in.rpt`, `clocks.txt`): `eth_clocks_rx` P `{eth_clocks_rx}`, `eth_rx_clk` P
  `{BUFG_5/O}`; `Requirement: 4.000ns (eth_rx_clk rise@8.000ns - eth_clocks_rx fall@4.000ns)`, `Source Clock Delay
  0.000ns`, `Destination Clock Delay 1.866ns` whose only element is the route from `BUFG_5/O` to `IDDR/C`.
- **Patch:**
  - `generate_constraints` sees a user primary clock on a net that another clock reaches through a buffer (or an
    MMCM / PLL output whose derived clock has another name; tried by hand only: x_mmcm_none plus `create_clock -name
    uc2 -period 5 [get_nets c2_mmcm]` keeps its `c1 -> c2 ... requirement 5.00 ns` check,
    `build/xdc5/dbg/x_mmcm_none_userclk`) and marks it: `ClockConstraint::network` = the primary clock of its network,
    `::redefined` on the net of the definition. The clocks behind it (copies past buffers, clocks made from it)
    inherit `network`. Log: `clock 'rxc_buf' is defined on net rxc_g inside the network of clock 'rxc': from this net
    on it replaces 'rxc', its delay counts from this net, and the two are timed as related clocks`.
  - `clock_setup_relationship` / `clock_hold_relationship` compare clocks by `network` first, so the pair gets the
    waveform relationship (4 ns falling -> rising, 8 ns rising -> rising, hold -4 / 0 ns).
  - The redefined clock starts at its net: `identify_related_domains` and `clock_source_latency` stop there, and a
    port delay whose reference clock clocks no register itself is taken at the port (no pad-to-register delay is taken
    off the path). This is Vivado's `SCD 0 / DCD from BUFG/O` above.
  - Such a port pair is reported by its `set_input_delay` line only (the generic cross-clock path report would lack
    the capture clock's delay).
- **Consequence to know:** with the second definition the capture clock loses the pad-to-BUFG delay that otherwise
  offsets the data pad's delay. x_clk_redef (-max 3.5 ns on a 4 ns half period) therefore reads `FAIL at requirement
  4.00 ns, slack -1.82 ns`, where the same design with one definition (x_clk_redef_one) reads `PASS ..., slack 1.54
  ns`. That is what the XDC asks for in Vivado too; the requirement is now right, the slack differs because the
  constraint differs.
- **Status: fixed** (edge relationship and delay origin as Vivado). A same-named second definition is still taken as
  the same clock, as before.

### 3. `create_generated_clock` on a forwarded-clock output port
- **Before:** `create_generated_clock -name ck_fwd -source [get_pins u_ck/C] -multiply_by 1 [get_ports ck_out]`:
  "the source ... is not one net with a clock ..., so the clock is NOT created" (the pin's net is behind the BUFG and
  gets its clock only in `generate_constraints`), then `port 'd_out': clock 'ck_fwd' of its output delay is none of
  this design's clocks, so the port is not timed`.
- **Vivado:** UG903, "Forwarded Clocks" (under Generated Clocks): the generated clock is defined on the output port,
  its master is the clock at the clock pin of the output register; an output delay against it is timed with the
  forwarded clock's own path as the capture clock path. On disk (`io_out.rpt`): destination `output port clocked by
  eth_tx_fwd`, `Destination Clock Delay 3.865ns` = the clock network to the ODDR, the ODDR, the OBUF.
- **Patch:**
  - XDC reader: a target that is an output port puts `NEXTPNR_FORWARDED_CLOCK = "<name> <0 | 1 inverted>"` on the
    port's pad cell. Only a clock forwarded one to one is taken (`-multiply_by 1` / `-divide_by 1`, optional
    `-invert`); another ratio on a port warns `NOT created`.
  - Timing (`setup_io_delays`, `forwarded_clock_path`): a port delay against that name finds the clock net by walking
    back from the forwarded clock's pad through the output buffer and then either one clocked cell (ODDR: its clock
    net) or combinational cells (a buffer driven by the clock net). The delay is timed in that net's domain (edges
    swapped for `-invert`), and the delay from the net's driver to the port (clock route, clock-to-out, route, output
    buffer) is taken off the path instead of the launch clock's delay from its pad being added: the reference edge
    leaves the device that much later. `set_input_delay` against a forwarded clock works the same way.
  - Report: `Max delay for set_output_delay posedge clk_g -> posedge clk_g (worst at d_out, against forwarded clock
    'ck_fwd', at its port 6.17..6.17 ns after the clock net's driver): 1.90 ns (PASS at requirement 8.00 ns, slack
    6.10 ns)`.
  - A generated clock on a *net* whose source net has no clock yet (source behind a buffer) is kept and made after
    `generate_constraints`, which then runs a second time for the clocks behind it (`apply_xdc_generated_clocks`).
- **Status: fixed** for 1:1 forwarding. x_fwdclk_comb (BUFG -> OBUF) runs on the release binary. x_fwdclk (ODDR) and
  x_ddr_in (IDDR) need timing arcs on the I/O logic, which the release does not have (`-o io-timing` is a draft in
  `build/src/nextpnr-gtt`); on a test binary with that draft and this patch (`build/xdc5/bin/nextpnr-io`):
  x_fwdclk `posedge -> posedge ... PASS at requirement 8.00 ns, slack 6.70 ns` and `posedge -> negedge ... PASS at
  requirement 4.00 ns, slack 2.70 ns`; x_ddr_in `negedge <pad clock> -> posedge rxc_g ... FAIL at requirement 4.00
  ns, slack -0.16 ns` (was `requirement 0.00 ns`; see the consequence under 2). On the release binary alone both
  designs build, the forwarded clock is taken, and the port has no check because the ODDR / IDDR have no arcs.

### 3b. `-add_delay` (found on the way)
- **Before:** a port kept one "<clock> <edge> <min> <max>". `set_input_delay -clock rxc -clock_fall -max 3.5
  -add_delay` after the rising-edge delays *replaced* them without a message, so a DDR port was checked against one
  reference edge only.
- **Patch:** one entry per reference clock edge (`;`-separated in `NEXTPNR_INPUT_DELAY` / `NEXTPNR_OUTPUT_DELAY`,
  `IoDelay` vectors in the analysis). `-min` / `-max` complete the entry of the same clock edge; `-add_delay` keeps
  the others; without it the earlier delay is replaced, as in Vivado, now with a warning in every case. A port with
  one reference keeps the attribute text it had.
- x_clk_redef_one (one clock, both reference edges): two lines, `posedge -> posedge ... requirement 8.00 ns` and
  `negedge -> posedge ... requirement 4.00 ns`; before, only the second.

### 4. Vivado names of registers in generate scopes
- **Before:** `get_cells {ch[0].u_core/d_r_reg[*]}` "matches no cell": the names here have a `/` at every level
  (`ch[0]/u_core/d_r_reg[*]`), Vivado has a `.` after a generate block.
- **Patch:** a name (or glob) that matches nothing as written is tried with every `.` read as `/`; if that
  matches, it is taken, with a note: `XDC: no cell is named 'ch[0].u_core/d_r_reg[*]' as written; 4 cell(s) taken as
  'ch[0]/u_core/d_r_reg[*]' (the '.' after a generate block read as '/') (on line 12)`. It is in `match_cells`, so
  `get_cells`, `get_pins` and `-filter {NAME =~ ...}` all get it. A generate block and an instance cannot share a
  name in one scope, so the `.` form names one object; a name that matches as written is never re-read.
- **A register's RTL name without `_reg` is not taken.** A first version also tried `d_r[1]` as `d_r_reg[1]`. Vivado
  does not: `[Vivado 12-180] No cells matched 'ch[1].u_core/d_r[1]'`, `[Vivado 12-4739] set_false_path:No valid
  object(s) found` (x_gen_names line 15), and a false path that Vivado does not apply must not be applied here. Now:
  `Warning: XDC: no cell is named 'ch[1].u_core/d_r[1]'; the register is 'ch[1]/u_core/d_r_reg[1]' (Vivado adds
  "_reg" to a register's name and matches no cell without it either), so nothing is taken`.
- `get_nets` already read `/` as `.`. Vivado's synthesis gives nets its own names (x_gen_names line 16: `No nets
  matched 'ch[1].u_core/d_r[3]'`, where yosys keeps the RTL name), so a net name is not portable between the two.
- **Status: fixed** for the generate-scope `.`. Not fixable here: a register whose net name yosys replaced by an
  alias (hft: `sh_reg`, yosys kept `price`) - the cell is found through the names of its Q net, and the netlist no
  longer has that name. The "matches no cell" warning says so when the pattern has `_reg`.

### 5. `-from` / `-to [get_ports]`, `-through [get_nets]`, `group_path`
- `-from [get_ports]` / `-to [get_ports]` in set_max_delay, set_min_delay, set_multicycle_path, set_false_path: the
  port stands in the exception's cell lists by its pad cell, and `setup_io_delays` tags the port's start / end domain
  the way a register's is tagged. A port's paths are those its set_input_delay / set_output_delay times; a port
  without one gets a warning that the exception has nothing to act on (Vivado would time a set_max_delay from such a
  port; that is not done).
- `set_false_path -from [get_ports p]` or `-to` alone: was `paths to and from ports are not timed here, so this
  changes nothing` although the port *is* timed since the I/O delay patch; now the port's check is removed.
- `-through [get_nets]` was applied in the release already, but through the netlist's pins: where the net feeds a
  carry input, packing rebuilds those cells and the exception lost every pin ("some of its cells or pins are gone
  after packing"). The net's load pins are now taken after packing.
- An exception that ends at a port is reported under the port's name (`worst at led[1]`).
- `group_path`: `group_path is NOT applied: it names a report group and (-weight) a placement priority in Vivado and
  changes no requirement; ...` (was "unsupported XDC command").
- **Status:** `-from/-to [get_ports]` fixed, `-through [get_nets]` fixed for carry-fed nets, `group_path` warning
  only.

## Before / after (same netlists, seed 1, `build/xdc5/run/base` against `build/xdc5/check/new`)

| Design | Release binary (base) | With the patch |
|---|---|---|
| x_clk_pin | no message; `clk_g ... (FAIL at 500.00 MHz)` | warning `names 1 of the 8 load pin(s) ... NOT created`; `clk_g: 419.64 MHz (PASS at 100.00 MHz)` |
| x_clk_pin_drv | `PASS at 100.00 MHz` | the same |
| x_clk_pin_in | `PASS at 100.00 MHz` | the same, plus `is every load of net ...` |
| x_clk_redef | `set_input_delay negedge <pad> -> posedge rxc_g ...: 4.33 ns (FAIL at requirement 0.00 ns, slack -4.33 ns)`; no rising-edge line | `negedge -> posedge: 5.82 ns (FAIL at requirement 4.00 ns, slack -1.82 ns)`, `posedge -> posedge: 5.82 ns (PASS at requirement 8.00 ns, slack 2.18 ns)`, hold PASS at -4.00 / 0.00 ns |
| x_clk_redef_one | `negedge -> posedge: 2.46 ns (PASS at requirement 4.00 ns, slack 1.54 ns)` | the same line, plus `posedge -> posedge: 2.46 ns (PASS at requirement 8.00 ns, slack 5.54 ns)` |
| x_fwdclk_comb | `clock is NOT created`; `port 'd_out' ... is not timed` | `set_output_delay posedge clk_g -> posedge clk_g (worst at d_out, against forwarded clock 'ck_fwd', ...): 1.90 ns (PASS at requirement 8.00 ns, slack 6.10 ns)` |
| x_gen_names | 3 x `matches no cell, so it is NOT applied` | set_max_delay 4 -> 4 cells (`requirement 3.00 ns`), multicycle 2 (`requirement 20.00 ns`), multicycle 3 `-through [get_nets]` (`requirement 30.00 ns`); the false path with RTL names stays unapplied, as in Vivado, with the register's name in the warning |
| x_port_exc | 3 x `only clocks, cells and pins are taken`; 2 x `changes nothing`; `unsupported XDC command 'group_path'` | max delay from `sw[0]` `PASS at requirement 4.00 ns`; multicycle from `sw[1]` `requirement 20.00 ns`; max delay to `led[1]` `FAIL at requirement 9.00 ns (worst at led[1])`; `sw[3]` and `led[3]` not timed; group_path warning |

## Against Vivado (requirement and edge pair; slack is not compared, the placements differ)

| Design | Vivado 2025.2 | Here (patch) |
|---|---|---|
| x_clk_pin | clocks `hot {a_reg[0]/C}` and `sys {clk}`; `a_reg[0]/C` alone is on hot, the 7 other clock pins on sys; hot -> sys requirement 2.000; TIMING-4 | refused with the warning that says exactly this; not implemented |
| x_clk_pin_drv, x_clk_pin_in | `sys {u_bufg/O}` / `sys {u_bufg/I}`, every path 10.000 | 10 ns on the net: agrees |
| x_clk_redef | `rxc P {rxc}`, `rxc_buf P {u_bufg/O}`, TIMING-4; port paths `rxc rise@0 -> rxc_buf fall@4` and `rxc fall@4 -> rxc_buf rise@8`, requirement 4.000, hold 0.000 | falling -> rising 4.00 ns, rising -> rising 8.00 ns, hold -4.00 / 0.00: agrees; the rising -> falling pair needs the falling-edge register draft (nextpnr-negedge-ff-timing) |
| x_clk_redef_one | the same two pairs at 4.000; input hold violated (-3.040) | 4.00 / 8.00 ns; `Hold/min time violation` reported too |
| x_fwdclk_comb | `ck_fwd P,G {ck_out}`; `Requirement 8.000 (ck_fwd rise@8 - clk rise@0)`; destination clock path pad, IBUF, BUFG, net 2.621, OBUF 3.326 | requirement 8.00 ns; `at its port 6.17 ns after the clock net's driver` (2.6 ns net + 3.57 ns OBUF): agrees. Hold: same check (requirement 0, -0.8 output delay); Vivado +0.279 at its Fast corner on its placement, a violation here on ours (one corner) |
| x_fwdclk (ODDR; here with `-o io-timing`) | `clk rise@0 -> ck_fwd fall@4` and `clk fall@4 -> ck_fwd rise@8`, requirement 4.000; hold violated (-1.061) | rising -> falling 4.00 ns, rising -> rising 8.00 ns: agrees; the falling launch of the ODDR is not in the io-timing draft |
| x_ddr_in (IDDR; here with `-o io-timing`) | `rxc rise@0 -> rxc_buf fall@4`, `rxc fall@4 -> rxc_buf rise@8`, requirement 4.000; TIMING-4 | falling -> rising 4.00 ns, rising -> rising 8.00 ns: agrees; the falling capture of the IDDR is not in the io-timing draft |
| x_gen_names | `MaxDelay Path 3.000ns` on `ch[0].u_core/d_r_reg[*] -> q_reg[*]` (4 endpoints); `MultiCycle Path Setup -end 2`, requirement 20.000; line 15 `No cells matched`; line 16 `No nets matched` | 3.00 ns on 4 -> 4 cells, 20.00 ns: agrees; line 15 not applied (after the change); line 16 applied on yosys' net name, no Vivado reference |
| x_port_exc | `sw[0]` `MaxDelay Path 4.000ns`; `sw[1] -> r_reg[1]` multicycle, requirement 20.000; `led[1]` `MaxDelay Path 9.000ns`; `sw[3]`, `led[3]` false; `sw[2]`, `led[0]`, `led[2]` at 10.000; group_path accepted without effect on requirements | 4.00 / 20.00 / 9.00 ns, `sw[3]` and `led[3]` not timed, worst plain ports `sw[2]` and `led[2]`: agrees |

Known difference that shows in these runs and is not new: `set_multicycle_path -setup 2` without `-hold 1` moves
Vivado's hold check one period later (XDCH-1; its router then delays the path and other endpoints fail setup); here
hold stays on the launch edge (docs/xdc-coverage.md, the `-hold` row).

## No-op proof
Tables in `docs/xdc-coverage.md`, section "xdc5". In short, same netlist and chipdb, base binary against the patch
(the binary of commit 33a16c2a):
- blinky and rv_soc, nextpnr defaults and the release defaults (static placer + placer_tuning args +
  hardblock-timing): FASM byte-identical in 4 / 4, timing report lines identical (`flow/xdc5_tools/noop.sh`,
  `flow/xdc5_tools/noop_bin.sh final build/xdc5/bin/nextpnr-final`);
- all 84 `designs/xdc/*`: 77 identical in FASM, final timing lines and warnings; the 7 that differ are the six
  designs with a fixed construct and x_fwdclk (warning text only). The 75 other designs are identical
  (`flow/xdc5_tools/regress.sh`, `flow/xdc5_tools/compare.py`, result `build/xdc5/compare.txt`).
- Release regression with 0042 (`build/xdc5/regress_rel_full.log`): install (chipdb shas = pinned), series, noop,
  defaults 7/7, ofx, cli 47 PASS 0 FAIL (DFX verify 10 PASS on 4 designs), smoke, smoke_rvpr, identity,
  revalidate: all PASS.

## Limits and open items
1. A clock on some of a net's load pins is refused, not implemented (needs per-pin clock domains).
2. A redefined clock's relation to the upstream clock is by the two waveforms as written; Vivado does the same and
   flags the construct (TIMING-4). The better XDC is a `create_generated_clock` behind the buffer, which now also works
   when its source is behind a buffer.
3. Forwarded clock: 1:1 only; the edge sense is taken from `-invert`, not from the ODDR's D1 / D2 constants; one
   clocked cell or combinational cells between the clock net and the pad.
4. One exception per start point / end point (existing limit, docs/xdc-coverage.md "Remaining gaps" 4) also holds for
   ports: a port in two exceptions takes the stronger one.
5. `set_max_delay -from [get_ports]` on a port without set_input_delay: warned, not timed.
6. Found, own draft (docs/drafts/nextpnr-negedge-ff-timing.md): **falling-edge fabric registers are timed as rising-edge** (the clock edge of a flip-flop comes
   from the chipdb arc alone, `IS_C_INVERTED` is not read), so a rising-to-falling path is checked against the whole
   period. x_clk_redef has such a register (`qn`); no `negedge rxc_g` capture domain exists in its log. It is its own
   change: it alters timing-driven results of every design with a falling-edge register.
7. Reports still print a clock by its net's name (`$abc$...$aiger$o0` for a pad clock), not by its `-name`.
8. Net names are not portable between Vivado's and yosys' synthesis (`-through [get_nets]`); a register's RTL
   name without `_reg` matches in neither tool.
