# brameq: qor_bram seed 2 `check equiv --from bits` failure (2026-11-20)

## Verdict

Checker limitation, not a wrong bitstream.  The release 0049 bitstream of qor_bram seed 2 is equivalent to the
yosys netlist; the decoder (fasm2bels) split 6 correctly configured RAMB36 into RAMB18 pairs because one address
pin of the upper half reached the same flip-flop through a LUT route-through.  Fixed in the decoder step
(`flow/b2n_bram.py`, called from `flow/bit2netlist.sh`); with the fix seeds 1, 2 and 3 are PROVEN (933/933).

## Mechanism

- fasm2bels merges the two RAMB18 sites of a BRAM tile into one RAMB36E1 only when every WEA/WEBWE/ADDR*/TIEHIGH
  pin of the lower half has the same source as the upper half (`bram_models.eligible_for_merge`), compared
  structurally (same driving site pin).
- qor_bram seed 2 (nextpnr 0049): `big.*` RAMB36 at RAMB36_X1Y10, Y11, Y14, Y15, Y16, Y18 (6 tiles). Port B address
  bit 14 (`big_ra[13]`): lower half `ADDRBWRADDRL14` from `CLBLM_L_X32Y65_SLICE_X50Y65_BQ` (the `big_ra[13]`
  flip-flop); upper half `ADDRBWRADDRU14` from `CLBLM_L_X32Y65_SLICE_X51Y65_A`, a LUT that nextpnr uses as a
  route-through: INIT `64'hff00ff00ff00ff00` (O6 = I3) with I3 = A4 = `SLICE_X50Y65_BQ`.  Both decoded from the
  bitstream.  From there the signal goes through the BRAM address cascade wires (`CASCOUT` -> `CASCINTOP/BOT` of
  the tile 5 rows away) to the other tiles.
- Unmerged, the six RAMB36 appear as 12 RAMB18E1 the netlist does not have: 36 hard-cell pin mismatches, and the
  partitions `bank_0.mem` DIADI / DIPADIP (whose input `big_q` comes from the `big.*` outputs) compare gold outputs
  of `big.0.*` with unrelated gate inputs of the RAMB18 halves: a counterexample by construction.

## Fix

Before comparing the halves, each source is followed through LUTs whose decoded INIT is exactly a buffer of one
input (O6 = I(k) for all 64 entries) and whose site output pin is that LUT's O6 in fasm2bels' own site model.  Only
when the plain comparison fails and the followed one succeeds are the halves merged (the clean-up's L/U asserts use
the same lookup), and each such tile is logged with its pins (`b2n/fasm2bels.log`, `b2n.log`, a note in the
summary).  An inverter, any gate, a LUT-RAM, a buffer of another signal or of an open input stops the walk, so the
halves stay apart and the check fails as before.  Decodes are re-run when `bit2netlist.sh` or `b2n_bram.py` change
(`design.v.stamp`).

## Evidence (run 2026-11-20, worktree `build/brameq/wt`, installed release `~/ofx-test/prefix`)

| seed | release checker | fixed checker |
|---|---|---|
| 1 | PROVEN 933/933 | PROVEN 933/933 |
| 2 | FAILED 822/824 (6 RAMB36 as RAMB18 pairs) | PROVEN 933/933 (6 tiles merged through the buffer LUT) |
| 3 | PROVEN 933/933 | PROVEN 933/933 |

Of the 15 `bits` summaries under `build/` and `~/ofx-test` (2026-11-20), 9 are PROVEN, 1 NOT PROVEN (a vhdl_blinky
scratch run, 0/4 partitions, unrelated) and 5 FAILED, all qor_bram and all with this split.  The three below were
re-run with the fixed checker on the same files:

| bitstream | before | fixed | merged through buffer LUTs |
|---|---|---|---|
| `build/equiv/proj/bram` (2026-11-10, upstream nextpnr-xilinx ce3f7c18) | FAILED 858/860 | PROVEN 933/933 | 4 tiles: ADDRARDADDR[5], ADDRBWRADDR[12] (one with the LUT on the lower half) |
| `build/holdrel/runs/rlxw_off/bram_s1` (hold branch) | FAILED 913/914 | PROVEN 933/933 | 1 tile: WEA |
| `build/holdrel/cli/examples/bram_s2_off` | FAILED 822/824 | PROVEN 933/933 | 6 tiles: ADDRBWRADDR[14] |

`bram_s2_hold` and `rlxw_hold/bram_s1` were not re-run (same mechanism expected, not shown).

- `flow/b2n_bram_check.py`: unpatched fasm2bels refuses the buffer case; patched merges buffer and buffer-chain
  cases and refuses inverter, AND, buffer of another signal, LUT-RAM and a different flip-flop.
- Negative controls on seed 2: the route-through LUT INIT changed in the FASM to an inverter of A4, and to a buffer
  of the open A1, bitstream rebuilt: both FAILED (811/824): the 6 tiles stay RAMB18 pairs, and the 13 RAMB36 that
  take both halves of that address bit through the LUT give counterexamples on their ADDRBWRADDR partitions.
- The log names pins by fasm2bels' RAMB18 site pins: `ADDRBWRADDR13` of RAMB18 Y0/Y1 is tile wire
  `ADDRBWRADDRL14`/`ADDRBWRADDRU14` (Vivado: `BRAM_ADDRBWRADDRU14->>BRAM_RAMB18_ADDRBWRADDR13`), RAMB36E1
  `ADDRBWRADDR[14]`.
- Vivado 2025.2 device model (xc7a35t): all 1105 BRAM cascade pips of the seed-2 FASM exist; every one of the 375
  `CASCIN*` wires used is on the node of the `CASCOUT` 5 rows away (TOP = above, BOT = below), as prjxray models
  it; `CLBLM_L.CLBLM_L_A4->>CLBLM_L_A` is a route-through pip.  Not checked by Vivado: that the
  `ADDR*U -> CASCOUT` pips are always on (prjxray `ppips_bram_l.db` says `always`).
