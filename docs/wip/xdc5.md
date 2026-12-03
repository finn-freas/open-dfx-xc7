# WIP: xdc5, timing-constraint gaps (2026-11-10 23:20 to 2026-11-11 02:00)

Offline work (no Vivado runs). Draft for the next release patch: `docs/drafts/nextpnr-xdc5-constraints.patch` + `.md`.
`install/patches` and `TREE` are NOT touched; nothing is pushed.

## State (2026-11-11 01:40): follow-ups A done, B running, C drafted
- **A, Vivado references: done.** One invocation (`bash flow/xdc5_tools/vivado_ref.sh`, 12 designs, 1376 s, slot 3),
  results `build/xdc5ref/<design>/` in the Vivado work directory, summary `build/xdc5/vivado_summary.txt`
  (`python3 flow/xdc5_tools/vivado_summary.py`). Requirement and edge pair agree everywhere both tools time a path.
  One disagreement, fixed in the patch: Vivado matches no cell for an RTL register name without `_reg`, so that
  fallback is gone (warning with the register's name instead). Worktree commit is now 33a16c2a (was 250f40a8).
  After the change: `flow/xdc5_check.sh` 42 / 42, regression 84 designs: 77 identical, 7 expected, no-op 4 / 4.
  Mishap: I killed my queued Vivado runner while it was inside its lock `mkdir`; the lock (vivado.lock3, 00:55:14)
  was created without an owner. Verified (3 vivado.exe for 4 locks over 2.5 min, timestamp = the kill), then ran my
  job under that lock (`VIV_ADOPT=vivado.lock3`) and released it normally.
- **B, release patch 0042: DONE, committed.** install/patches/nextpnr/0042-..., TREE b146bc93. Release regression
  (build/xdc5/regress_rel.sh = the release agent's wrapper, OFX_MAX_NEXTPNR=8; log build/xdc5/regress_rel_full.log,
  stage logs ~/ofx-test/regress/logs, the 0041 logs in ~/ofx-test/regress/logs-0041): install (four chipdb shas =
  pinned), series, noop, defaults 7/7, ofx, cli 47 PASS, smoke, smoke_rvpr, identity, revalidate all PASS.
  flow/xdc5_check.sh on the installed binary (copy build/xdc5/bin/nextpnr-rel42): 37 / 37. Repo prefix NOT relinked.
- **C, falling-edge clocking: DONE as release patch 0043, committed.** install/patches/nextpnr/0043-..., TREE
  c331c2c9 (worktree build/src/nextpnr-negedge, 8a669cbb, on the 0042 head). Notes and tables:
  docs/drafts/nextpnr-negedge-ff-timing.md. Evidence: flow/negedge_check.sh 22 / 22 (also on the installed binary,
  copy build/xdc5/bin/nextpnr-rel43), Vivado references for x_neg_pairs / _bufg / _inv / _bram / _dsp (one more
  invocation, 703 s) agree, no-op on blinky / rv_soc / rv_mul / hft_tick (flow/xdc5_tools/noop43.sh), 89 designs/xdc:
  82 identical, 7 with an inverted clock differ, 0 of 2306 bench / example netlist modules affected
  (build/xdc5/count_all.sh). Release regression: build/xdc5/regress_rel43_full.log, all stages PASS, chipdb shas
  pinned. Repo prefix NOT relinked.
- Open after 0043: SRL16E data pin / SRL and LUT RAM clock-to-out arcs in the chipdb generator (x_neg_srl); latches
  with an inverted gate; the I/O logic cells' inversion when `-o io-timing` lands; a yosys xilinx_dsp bug (packs a
  rising-edge register into a DSP48E1 with IS_CLK_INVERTED) to report upstream.

| Gap | State | Reproducer |
|---|---|---|
| 1 second `create_clock` on a register clock pin | warning only (was silent, and it put the clock on the whole net); Vivado clocks that one pin (measured) | x_clk_pin, x_clk_pin_drv, x_clk_pin_in |
| 2 clock defined on the pad and again behind the BUFG | fixed; agrees with Vivado (4.000, two primary clocks, TIMING-4) | x_clk_redef, x_clk_redef_one; x_ddr_in with io-timing |
| 3 generated clock on a forwarded-clock output port | fixed for 1:1 forwarding; agrees with Vivado (8.000 / 4.000, clock path to the port) | x_fwdclk_comb; x_fwdclk with io-timing |
| 4 Vivado names in generate scopes | fixed (`.` as `/`); RTL names without `_reg` not taken, as Vivado | x_gen_names |
| 5 `-from/-to [get_ports]` | fixed, agrees with Vivado; `-through [get_nets]` after packing; `group_path` warning only | x_port_exc, x_gen_names |
| found: `-add_delay` dropped the other clock edge | fixed | x_clk_redef_one |
| found: falling-edge registers timed as rising | fixed, release patch 0043 | x_neg_pairs, x_neg_bufg, x_neg_inv, x_neg_bram, x_neg_dsp, x_neg_half |
| found: SRL16E data pin and SRL / LUT-RAM outputs untimed | NOT fixed (chipdb generator), documented | x_neg_srl |

## Where things are
- Worktree `build/src/nextpnr-xdc5` (branch `xdc5`, commit 33a16c2a on the release head e5304312 = patches 0001-0041).
  The edits were made by `build/xdc5/p1.py` .. `p5.py` (kept for reference; the worktree is the source).
- Build: `bash build/nextpnr-build/xdc5_build.sh xdc5` -> `build/nextpnr-build/xdc5/nextpnr-himbaechel`.
  Copies used by the long runs (so a relink does not hit them): `build/xdc5/bin/nextpnr-base` (the tree before any
  edit), `nextpnr-new` (the patch before three source lines were wrapped; the regression ran on it), `nextpnr-final`
  (the committed worktree), `nextpnr-io` (below).
- `xdc5io` (test vehicle only, not a deliverable): worktree `build/src/nextpnr-xdc5io` = release head + the staged
  `-o io-timing` diff of `build/src/nextpnr-gtt` (`build/xdc5/gtt_io_timing.diff`) + the xdc5 diff (uncommitted
  there), so that IDDR / ODDR have timing arcs for `designs/xdc/x_ddr_in` and `x_fwdclk`.
  `bash build/nextpnr-build/xdc5_build.sh xdc5io`.
- Reproducers (written once by `flow/xdc5_tools/mk_designs.sh`, committed under `designs/xdc/`).
- One run: `bash flow/xdc5_tools/run1.sh TAG BIN DESIGN [nextpnr args]` -> `build/xdc5/run/TAG/DESIGN/nextpnr.log`.
- Check script (asserts the after-state): `bash flow/xdc5_check.sh [--bin B] [--io-bin B] [--base B] [--keep]`.
- Regression over every `designs/xdc/*` (base against patch, same netlist): `bash flow/xdc5_tools/regress.sh`
  (restartable, 2 at a time through npwait), then `python3 flow/xdc5_tools/compare.py base new`
  (last result: `build/xdc5/compare.txt`).
- No-op proof on blinky / rv_soc: `bash flow/xdc5_tools/noop.sh run` (restartable), `... cmp`,
  `bash flow/xdc5_tools/noop_final.sh` (the committed binary).

## Resume commands
```bash
cd ~/open-dfx-xc7
bash build/nextpnr-build/xdc5_build.sh xdc5                      # rebuild after an edit
cp build/nextpnr-build/xdc5/nextpnr-himbaechel build/xdc5/bin/nextpnr-final
bash flow/xdc5_check.sh --bin build/xdc5/bin/nextpnr-final --io-bin build/xdc5/bin/nextpnr-io   # 41 asserts
bash flow/xdc5_tools/regress.sh; python3 flow/xdc5_tools/compare.py base new   # finished runs are skipped
bash flow/xdc5_tools/noop.sh run; bash flow/xdc5_tools/noop_final.sh
# the patch file from the worktree (one commit on branch xdc5):
git -C build/src/nextpnr-xdc5 format-patch -1 --zero-commit --stdout > docs/drafts/nextpnr-xdc5-constraints.patch
```
If the binary changes, remove `build/xdc5/run/new`, `build/xdc5/check` and `build/xdc5/noop/*/*/{new,final}` before
rerunning (the runs skip directories that have a `done` file).

## To make it a release patch (not done here: `install/patches` was in use by the release regression)
1. Copy the patch to `install/patches/nextpnr/0042-...patch` (it applies to e5304312 with `git apply --check`); the
   new TREE is `git -C build/src/nextpnr-xdc5 rev-parse 250f40a8^{tree}`.
2. No chipdb change, so the `[chipdb-sha256]` lines stay.
3. `install/release_regress.sh --run`, then `bash flow/xdc5_check.sh --bin <release binary>`.

## Open items
- Vivado references for the eight new designs (`vivado/run_xdc.ps1` with their names): requirement and edge pair per
  line; x_clk_pin to see Vivado's per-pin clock; x_clk_redef for the TIMING-4 semantics on a small design.
- Falling-edge fabric registers are timed as rising-edge (`IS_C_INVERTED` is not read by the timing lookup). Own patch.
- A clock on some of a net's load pins: refused; an implementation needs a per-pin clock in the domain key.
- `-o io-timing` (draft of the low-latency agent) has one launch / capture edge for ODDR / IDDR; with it and this
  patch x_ddr_in and x_fwdclk get the right requirements (4 / 8 ns). The other edge of the DDR cells is that draft's.
- Reports print a clock by its net name, not its `-name`.
- Not run: the release regression, a DFX build, the audit's yosys ASYNC_REG / KEEP passes.

## Log
- 23:40 base binary built; all reproducers run on it (`build/xdc5/run/base/*/nextpnr.log`). Before-state:
  - x_clk_pin: no message; the 2 ns clock silently replaced the 10 ns one on the whole net (`clk_g ... FAIL at 500.00 MHz`).
  - x_clk_redef: `set_input_delay negedge <pad clock> -> posedge rxc_g ...: FAIL at requirement 0.00 ns`.
  - x_fwdclk_comb: `create_generated_clock: the source [get_pins u_bufg/O] is not one net with a clock`, port not timed.
  - x_gen_names: 3 x `matches no cell`.
  - x_port_exc: `-from/-to [get_ports]` NOT applied; `set_false_path -from [get_ports]` "changes nothing" although the
    port is timed by its set_input_delay; group_path unsupported.
- 00:10 first patch build; found on the way: `-add_delay` replaced the delay against the other clock edge silently
  (a DDR port kept only its falling-edge delays), and `-through [get_nets]` lost its pins when the net feeds a carry
  input (packing rebuilds those cells). Both fixed in the patch.
- 00:30 `flow/xdc5_check.sh` passes; x_ddr_in / x_fwdclk give the expected lines on the io-timing vehicle.
- 01:00 worktree commit 250f40a8, patch file written, `git apply --check` on a fresh e5304312 checkout OK.
- 01:40 regression done: 81 designs, 74 identical, 7 differ (6 new designs + x_fwdclk's warning text). No-op on
  blinky / rv_soc: FASM byte-identical in 4 / 4, on both the regression binary and the committed one.
  `flow/xdc5_check.sh` on the committed binary: 41 / 41.
