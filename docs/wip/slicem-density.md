# WIP: SLICEM-aware density for LUT-RAM / SRL in the static global placer (slicem agent, 2026-11-19)

Brief: docs/wip/critical-tail.md 1d found that the static placer treats LUT-RAM as plain LUTs (COMB group, no
SLICEM-only resource), so on hft_tick the LUT-RAM DI / WE ends are ~40 % of the worst endpoints and half of the
legalisation-made long hops. Build an opt-in SLICEM density (`-o static-slicem=1`, default off, FASM identical off),
screen on our timer + hop tail. Scratch `build/slicem/`; nextpnr worktree `build/src/nextpnr-slicem` (branch
`slicem` from `tail` 724cdfd0). Nothing installed, no default changed, no push, no Vivado run.

## Design (written before coding)
- Today: groups COMB, FF (logic, no dark nodes, implicit uniform capacity), RAM, DSP (dark nodes where the bel area
  per tile is < 0.5). A cell's group is the first whose cell_area has its type; a bel's group is its bel type's.
  LUT-RAM and SRL are SLICE_LUTX cells like any LUT; SLICEL and SLICEM LUT bels are both SLICE_LUTX.
- New group LRAM (only with the key, and only if the design has a memory / SRL LUT): cells = SLICE_LUTX with
  `lut.is_memory || lut.is_srl` (plus SELMUX2_1 in a cluster rooted at one, zero area), via a per-group cell filter
  checked before the type lookup. Capacity = SLICE_LUTX bels in slice 0 (LUT z >> 4 < 4) of CLBLM_L / CLBLM_R tiles,
  via a per-group bel filter (0.5 per CLBLM tile). Dark nodes (1 - capacity) in every other bin, as the RAM / DSP
  groups get, so the LRAM field pushes these cells out of SLICEL-only columns and non-CLB columns.
- LRAM is a logic group (inserted at index 2, logic_groups 3: legalised with the logic, not disabled after the IP
  step) but "aux": it is not in the IP-legalise / stop overlap criteria (its overlap is logged against capacity).
- Shadow: an LRAM cell's area still counts in the COMB density and COMB concrete overlap / spacer budget (so plain
  LUTs are still repelled by it and the COMB spacer count is unchanged), but it is moved only by the LRAM field.
- Off (no key): no group added, filters empty, every loop identical -> byte-identical FASM expected.

## State (keep current)
- Branch `slicem` (worktree build/src/nextpnr-slicem, from `tail` 724cdfd0): 1daab8d7 the LRAM group (placer_static
  filters / dark_nodes / aux / shadow_group, xilinx configurePlacerStatic), a9ffc11a registers `-o static-slicem`.
  Binary build/slicem/bin/nextpnr-slicem2 (sha256 1d71815fa48ad7c2; build dir build/nextpnr-build/slicem).
- All five bench designs have LUT-RAM or SRL (hft_tick 648 RAM64X1S + 88 RAM64M; rv_soc / rv_big / rv_mul 14 RAM32M
  each; bram 1 SRLC32E), so "on" changes every design; none is a no-LUT-RAM identity check.
- hft_tick s1 on: LRAM capacity 19200 SLICEM LUT bels = 1200 area units, LUT-RAM area 125 (10.4 %), 6930 dark nodes.
- Off identity (binary nextpnr-slicem2 = a9ffc11a, no key): hft_tick s1 and rv_soc s1 out.fasm identical to
  build/tail/runs/tail_b except line 1 (the build name comment `# nextpnr-himbaechel slicem` vs `tail`). So the
  tail_b runs are the base (they are the release FASM, critical-tail.md State).
- First try (slicem_v1, LRAM spacers to the global target util 1.0, penalty as the other groups): hft_tick s1
  97.59 MHz vs 115.49 base (-15.5 %), hop sum 72.1 vs 33.3. Cause: in the last ~30 GP iterations the LRAM potential
  grows (2.1 M vs 0.18 M system potential) and the GP HPWL jumps 43 k -> 81 k; LRAM filled to 100 % around a
  column-granular dark-node map has no equilibrium, its penalty keeps growing and throws the cells (and their
  logic) around. Added knobs (e5e49260): `static-slicem=MODE[,UTIL[,PSCALE]]`, UTIL = LRAM spacer util (default 0 =
  no spacers), PSCALE = LRAM density-penalty multiplier.
- hft_tick s1 variant probe (own timer, post-route Fmax; base tail_b 115.49 MHz, hop sum 33.3, LUT-RAM gp->legal
  mean 3.11 / >= 8: 56, 73 worst-200 endpoints on LUT-RAM, 33 long hops end at LUT-RAM, 5 of them made long by
  legalisation). Tool build/slicem/lutram_tail.py.

| run | key | GP HPWL (end) | Fmax | hop sum | disp mean / >= 8 | ep on mem | long -> mem (legal-made) |
|---|---|---|---|---|---|---|---|
| slicem_v1 | 1 (LRAM util 1.0, binary slicem2) | 80.9 k | 97.59 | 72.1 | 3.04 / 88 | 102 | 55 (9) |
| slicem_u0 | 1 | 70.4 k | 103.55 | 52.2 | 1.41 / 0 | 73 | 32 (0) |
| slicem_u0p25 | 1,0,0.25 | 84.5 k | 102.60 | 52.1 | 2.27 / 25 | 84 | 55 (0) |
| slicem_u0p01 | 1,0,0.01 | 85.7 k | 101.93 | 57.7 | 2.93 / 70 | 83 | 30 (0) |
| slicem_m2u0 | 2 (no COMB shadow) | 48.6 k | 110.79 | 37.8 | 2.64 / 24 | 85 | 25 (0) |
  (base GP HPWL at the end 46.4 k.) Mode 1 blows up in the last ~30 GP iterations whatever the LRAM penalty: the
  shadow puts the LUT-RAM area into the COMB density but the COMB field cannot move it, so a LUT-RAM clump is an
  immovable charge to COMB and the plain LUTs are thrown out as the penalty grows. Mode 2 is stable. Added mode 3
  (cdd6727e): shadow AND the LUT-RAM is also pushed by the COMB field (dual membership, both penalties).
| slicem_m2u07 | 2,0.7 (no shadow, LRAM spacers 70 %) | 43.4 k | 112.12 | 34.2 | 3.91 / 80 | 81 | 37 (4) |

- STOPPED 2026-11-19 03:01: /mnt/c fell to 33 GB free (56 GB at 02:18; build/synrel is 17 GB and growing, this
  agent's scratch is ~0.4 GB), below the 35 GB rule, so runs were stopped and nothing more was started. Not done:
  mode 3 (built, binary build/slicem/bin/nextpnr-slicem4 = cdd6727e; its off check on rv_soc s1 was killed
  mid-run), seeds 2-3, the other four designs, the screen. No variant is positive on hft_tick s1 on our timer
  (best: mode 2 util 0.7, -2.9 %; mode 2 util 0, -4.1 %, which does remove the legalisation-made long LUT-RAM hops,
  5 -> 0, and cuts LUT-RAM displacement >= 8 tiles 56 -> 24). One seed is inside the 3 % noise band, so nothing
  is concluded yet; no Vivado names queued.
- Off identity holds on slicem2 (hft_tick s1, rv_soc s1) and slicem3 (rv_soc s1); slicem4 not yet checked.

## Resume
```bash
cd ~/open-dfx-xc7/build/slicem   # first: df -h /mnt/c must show >= 35 GB free
# off check for slicem4, then mode 3 on hft_tick s1 (one nextpnr at a time, inside tmux)
printf 'slicem_off4 rv_soc_p5 1\nslicem_off4 hft_tick_p4 1\nslicem_m3u0 hft_tick_p4 1 -o@static-slicem=3\nslicem_m3u07 hft_tick_p4 1 -o@static-slicem=3,0.7\n' > tasks5.txt
tmux new -d -s slicem "bash $PWD/batch.sh $PWD/bin/nextpnr-slicem4 $PWD/tasks5.txt > $PWD/batch5.out 2>&1"
cmp <(tail -n +2 runs/slicem_off4/rv_soc_p5/s1/out.fasm) <(tail -n +2 ../tail/runs/tail_b/rv_soc_p5/s1/out.fasm)
python3 lutram_tail.py ../tail/runs/tail_b/hft_tick_p4/s1 runs/slicem_*/hft_tick_p4/s1   # probe table
# best variant on seeds 1-3 x five designs (name NAME, key K): lines "NAME DESIGN SEED -o@static-slicem=K"
python3 screen.py tail_b NAME --designs hft_tick_p4 rv_soc_p5 rv_big_p5 bram_p5 rv_mul_p5   # base = tail_b
```
Note: batch.sh's disk guard only stops the inner loop (pipe subshell) and still prints "batch finished"; check for
"disk low" in the batch log.
