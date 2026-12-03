# WIP: timing-driven register retiming after placement (started 2026-11-11 ~11:00)

## VERDICT (2026-11-11 ~14:00)
- **The gain exists but is narrow; not adopted.** Moving registers across one LUT after placement, on the release default
  (sk_crp = cal2 + crp), raises Vivado's Fmax on rv_soc only: +9.6 / +1.3 / +2.3 % against the replay control on
  seeds 1-3 (exact import, paired). On bram, rv_big and rv_mul the worst endpoint has no legal single-LUT move on
  any seed (block RAM / DSP start, carry chain before the endpoint, enable / set / reset pins), so a strict retimer
  cannot raise their worst slack; their few moves measured -1.4 / 0.0 % (rv_big s3, rv_mul s1). hft_tick's worst
  endpoints are movable (forward, at the start flip-flop) with little slack to trade; its one replay lost 3.9 %.
- Against the release default over 15 runs (runs without moves = the sk_crp build itself): ungated +0.85 % (sd
  2.63, t 1.25, n 15), design means rv_soc +4.4, rv_big +0.3, rv_mul -0.02, hft_tick -0.42 -> fails the
  acceptance rule. With the brief's gate (keep a pass only if nextpnr's routed WNS improves) +0.82 % (t 1.23), no
  design below -> passes on paper, but that gate is noise (finding 2) and the whole result rests on one run
  (rv_soc s1, +10.0 % against sk_crp); everything else is inside the replay's own noise (-0.4..+2.8 %).
- Not adopted, not release-ready. What is: an opt-in experiment flow (B': moves chosen on the routed slack of the
  build, applied to the yosys netlist with exact INIT / reset solving, replayed on the same placement) with a
  strict power-up-aware equivalence proof. The real implementation is (A) inside nextpnr after crp; this note says
  what it has to do (the replay's frozen-tile placement and its re-route noise are B's limits, not the method's).
- **Two findings that matter beyond retiming** (tell the coordinator):
  1. `flow/synth_timing_equiv.py check_seq` (the "sequential proof" of bram syn2rc / syn2rt and other agents'
     netlist recipes) is half-blind: `miter -ignore_gold_x` followed by `setundef -zero` turns "ignore when gold is
     x" into "ignore when gold is 0", so a mismatch with gold 0 / gate 1 is never seen. A flip-flop INIT 0 vs 1 that
     drives a pin directly is "Networks are equivalent" (build/rt/inittest). `flow/retime_check.py --seq` has the
     same preparation with the flag removed (every power-up value is defined by hw_init anyway): it fails that case
     at frame 0 and proves the real retimings. Earlier proofs made with check_seq should be rerun with it.
  2. nextpnr's own post-route WNS moves by up to 0.7 ns (8 %) between a build and a replay of the identical
     placement (rv_soc s1: -4.552 vs -3.821 ns; same placement-estimate WNS), so a gate on nextpnr's routed timer
     is noise at the scale of a retiming move (it rejected rv_soc s3's +2.3 % and kept rv_big s3's -1.4 %).
- Functional safety: every retimed netlist that was measured is proven sequentially equivalent from power-up
  (strict dprove; rv_mul / rv_big with the DSP48E1 cut as free ports) and passes the lockstep benches compared from
  the FIRST cycle; the rv_soc bitstreams decode and pass the firmware bench; the FASM power-up bits of every new
  flip-flop match the netlist. The checks found one real bug before it reached a result (below).

## Opportunity count (worst 50 endpoints, release default sk_crp builds)
nextpnr view: the build re-run with `-o slack-dump` (FASM identical to sk_crp on all 15), per-port setup slack.
Vivado view: the exact import's `paths_noicap.txt` (worst path per endpoint). Legal = strict rules below. Bound =
the worst slack if every legal endpoint gained min(imbalance / 2, 1 ns) and nothing else changed, i.e. limited by
the first endpoint without a legal move; Vivado's bound gives every legal endpoint unlimited gain.

| design s | nextpnr WNS ns | legal of worst 50 (bwd / fwd) | WNS bound | Fmax bound % | Vivado WNS | Vivado legal of 50 | Vivado first endpoint without move | Vivado bound % |
|---|---|---|---|---|---|---|---|---|
| rv_soc s1 | -4.552 | 25 (25 / 0) | -3.552 | +11.7 | -3.260 | 28 (28 / 0) | -2.213 | +14.5 |
| bram s1 | -2.359 | 0 (0 / 0) | -2.359 | +0.0 | -1.581 | 0 (0 / 0) | -1.581 | +0.0 |
| rv_big s1 | -5.630 | 3 (3 / 0) | -5.630 | +0.0 | -4.797 | 3 (2 / 1) | -4.797 | +0.0 |
| rv_mul s1 | -3.277 | 10 (10 / 0) | -3.277 | +0.0 | -2.826 | 24 (24 / 0) | -2.826 | +0.0 |
| hft_tick s1 | -5.470 | 40 (1 / 40) | -5.301 | +1.8 | -4.750 | 49 (0 / 49) | -4.474 | +3.3 |
| rv_soc s2 | -3.233 | 16 (16 / 0) | -3.233 | +0.0 | -2.902 | 18 (18 / 0) | -2.902 | +0.0 |
| bram s2 | -1.921 | 0 (0 / 0) | -1.921 | +0.0 | -1.599 | 0 (0 / 0) | -1.599 | +0.0 |
| rv_big s2 | -4.915 | 11 (11 / 0) | -4.915 | +0.0 | -4.611 | 12 (12 / 0) | -4.611 | +0.0 |
| rv_mul s2 | -3.418 | 12 (12 / 0) | -3.418 | +0.0 | -2.676 | 13 (13 / 0) | -2.676 | +0.0 |
| hft_tick s2 | -6.120 | 0 (0 / 0) | -6.120 | +0.0 | -5.062 | 28 (0 / 28) | -4.720 | +3.9 |
| rv_soc s3 | -2.860 | 33 (33 / 0) | -2.566 | +3.9 | -2.748 | 25 (25 / 0) | -2.379 | +5.0 |
| bram s3 | -2.024 | 0 (0 / 0) | -2.024 | +0.0 | -1.638 | 0 (0 / 0) | -1.638 | +0.0 |
| rv_big s3 | -5.493 | 13 (13 / 0) | -5.493 | +0.0 | -4.967 | 11 (11 / 0) | -4.967 | +0.0 |
| rv_mul s3 | -3.286 | 1 (1 / 0) | -3.286 | +0.0 | -2.953 | 13 (13 / 0) | -2.953 | +0.0 |
| hft_tick s3 | -5.970 | 0 (0 / 0) | -5.970 | +0.0 | -4.865 | 44 (0 / 44) | -4.398 | +5.6 |

Means of the bound over 15 runs: nextpnr view +1.2 %, Vivado view +2.2 %; 9 (Vivado) to 12 (nextpnr) of the 15
runs are 0 because their worst endpoint cannot be moved:
- bram (all seeds): block RAM -> LUT -> 36-bit adder carry chain -> flip-flop. The slack imbalance is there
  (output side 2-5 ns more slack than the input side) but behind the carry chain; moving the registers into the
  chain is what ABC `dretime` did (syn2rt, -23.7 %, docs/wip/synthesis-depth.md).
- rv_big (all seeds): the worst endpoint is the S pin of a flip-flop or the unpipelined DSP48E1 cascade
  (PCIN / carry after the multiplier).
- rv_mul (all seeds): flip-flop -> LUT2 -> carry chain -> S pin (Vivado) or CE pins (nextpnr).
- rv_soc: block RAM DOADO -> 6 LUTs -> a 16-bit register word (slice$15368..15384), all backward-legal with 4-5 ns
  of slack on their output side; the first unmovable endpoint is a CE path (s2: it is the worst one).
- hft_tick: R / S / CE pins and LUT-RAM WE behind a flip-flop: forward moves at the start flip-flop are legal
  (Vivado 28-49 of 50), but the input side of those flip-flops has little slack to give.

Tools: `flow/retime_scan.py` (count per run; `build/rt/count.sh`, `build/rt/count_all.sh`, `build/rt/vcount.sh`
for the Vivado view), table `build/rt/table.py` -> build/rt/count_table.md.

## Rules (strict; flow/retime_scan.py checks, flow/retime_apply.py refuses)
- Backward: flip-flop E (FDRE / FDSE only) on the output of a plain LUT / INV that drives E's D and nothing else
  moves to every non-constant LUT input (one new flip-flop per input, same clock, enable, reset). E's Q fanout
  <= 20; no LUT input from an I/O buffer or another clock; E's enable / reset must not be E's own Q or D net.
- Forward: the flip-flops on every non-constant input of a plain LUT L1 (one clock, enable and reset net) move to
  L1's output; a flip-flop left without loads is removed; L1 must not drive I/O; **L1's output must not be those
  flip-flops' enable or reset** (added after the proof found it, see "Bug caught").
- Never across CARRY4, MUXF7 / F8, block RAM, DSP, LUT RAM / SRL, I/O; never FDCE / FDPE (asynchronous); never a
  register with KEEP / DONT_TOUCH / IOB / ASYNC_REG. No timing exceptions in these XDCs; no DFX partition in these
  designs (the rule for DFX: exclude partition-boundary registers; not exercised).
- INIT and reset values: solved exactly. Backward needs a vector v with LUT(v) = INIT(E) and, with a used reset, w
  with LUT(w) = reset value of E (each new flip-flop: INIT v_k, type FDSE if w_k = 1 else FDRE). Forward: INIT =
  L1(old INITs), reset value = L1(old reset values). An 'x' INIT is the device's power-up value (FDRE 0, FDSE 1:
  what fasm.cc writes); a LUT with x bits in its INIT or no solution refuses the move. New flip-flops with the same
  D, clock, enable, reset, type and INIT are merged (rv_soc s1: 70 made, 38 merged, net FF +18 = +2.4 %).
- Selection per pass: endpoints within 0.5 ns of the worst slack; backward when the flip-flop's output side has
  >= 0.4 ns more slack than its input side (estimated gain >= 0.2 ns), forward at the start flip-flop of the
  endpoint's worst path when its input side has that much more than its output side; <= 100 moves.

## What was tried
1. (B) as written (rewrite the netlist, rebuild with the same seed) was not run: a changed netlist re-places
   everything and the seed-to-seed spread of these designs (rv_soc 121-129 MHz) is larger than the bound.
2. (B') = (B) with the placement kept: the retimed netlist is placed and routed by nextpnr with every unchanged cell
   pinned to its bel of the measured build (`-o preplaced`, flow/replay_dump.py), the new flip-flops placed by the
   placer, everything routed again. Needs four diagnostic nextpnr options (draft below): `slack-dump` (per-port
   setup slack after routing), `slack-dump-place` (after placement, on the estimate), `retime-replay` (a flip-flop
   without a reference bel is not paired with its D LUT; without it the packer pairs a new flip-flop with a pinned
   LUT and needs an occupied bel), `preplaced-open` (pinned tiles stay open to new cells).
   - Tiles closed to new cells (`frozen`, the default of -o preplaced): the new flip-flops go to free tiles.
     Measured variant. Open tiles: the placer puts new flip-flops into pinned slices with another control set
     (illegal placement or a router conflict on CEUSEDMUX in 2 of 3 trials); where it ran, worse (rv_soc s1 +4.6 %
     against frozen +9.6 %).
   - A forward move can make a pinned slice illegal (hft_tick s1: the start flip-flop's D comes from the 5LUT O5 of
     its own slice; after the move that net also leaves the slice, and the x5FF holds the xMUX output):
     `retime_exp.py --unpin` leaves the cells of every net whose sink set changed unpinned (they go to free tiles).
   - Gate: the brief's "keep a move only if worst slack improves" on nextpnr's routed WNS is noise (finding 2);
     the replay's placement-estimate WNS did not move at all (the estimate's worst path is elsewhere).
3. (A) not built. It would avoid all three replay limits: move cells in place with crp's legal local search
   (isBelLocationValid on the touched tiles, the LUT re-placed with its new flip-flops), time with the sa-refine
   arc model, and undo exactly. What the B' runs say it has to handle: merging of identical new flip-flops (half
   of the backward moves' registers merge on rv_soc), the 5LUT/x5FF output sharing of the touched slices, the
   control-net rule, and a gate that is not nextpnr's routed WNS (the arc model, or "worst endpoint movable").

## Fmax (Vivado timer, exact import, 5 ns / hft_tick 4 ns, Fmax excl. ICAPE2)
`python3 flow/retime_table.py`. Control = sk_crp (release default, the measured runs of docs/wip/cal2-release.md).
"replay control" = the sk_crp placement replayed with the unchanged netlist through the same B' path (rt_c1f /
rt_ctlf); "retimed replay" = the retimed netlist on that placement (rt_m14f / rt_p1f / rt_p1g / rt_p1u). Validity:
place_cell failures ("failed N") equal on sk_crp, control and retimed of every pair.

| design s | moves | sk_crp MHz | replay control | retimed replay | retimed vs control | failed N (sk_crp / ctl / rt) | nextpnr routed WNS ctl -> rt (ps) | gate |
|---|---|---|---|---|---|---|---|---|
| rv_soc s1 | 14 | 121.07 | 121.46 | 133.16 | +9.6 % | 2 / 2 / 2 | -3821 -> -2962 | keep |
| bram s1 | 0 | 151.95 | - | - | - | 0 | - | - |
| rv_big s1 | 0 | 102.07 | - | - | - | 20 | - | - |
| rv_mul s1 | 9 | 127.78 | 127.70 | 127.70 | +0.0 % | 2 / 2 / 2 | -3223 -> -3432 | reject |
| hft_tick s1 | 2 | 114.29 | 117.44 | 112.83 | -3.9 % | 10 / 10 / 10 | -5684 -> -5988 | reject |
| rv_soc s2 | 7 | 126.55 | 126.73 | 128.32 | +1.3 % | 2 / 2 / 2 | -3233 -> -3173 | keep |
| bram s2 | 0 | 151.54 | - | - | - | 2 | - | - |
| rv_big s2 | 0 | 104.05 | - | - | - | 1 | - | - |
| rv_mul s2 | 0 | 130.28 | - | - | - | 2 | - | - |
| hft_tick s2 | 0 | 110.35 | - | - | - | 9 | - | - |
| rv_soc s3 | 16 | 129.07 | 128.50 | 131.41 | +2.3 % | 2 / 2 / 2 | -2997 -> -3131 | reject |
| bram s3 | 0 | 150.65 | - | - | - | 2 | - | - |
| rv_big s3 | 1 | 100.33 | 102.65 | 101.22 | -1.4 % | 17 / 17 / 17 | -5380 -> -5359 | keep |
| rv_mul s3 | 0 | 125.74 | - | - | - | 1 | - | - |
| hft_tick s3 | 0 | 112.80 | - | - | - | 9 | - | - |

Against sk_crp, 15 runs (a run without moves, or a rejected pass, is the sk_crp build):
- ungated (every selected move kept): mean **+0.85 %**, sd 2.63, t 1.25, n 15; design means rv_soc +4.40, bram 0,
  rv_big +0.30, rv_mul -0.02, hft_tick -0.42 -> fails the acceptance rule (two designs below on their seed mean).
- gated as the brief says (a pass kept only when nextpnr's routed WNS improves): mean **+0.82 %**, sd 2.57, t 1.23,
  n 15; design means rv_soc +3.80, rv_big +0.30, others 0 -> formally passes (positive mean, no design below), but
  the gate's decisions are noise (it drops rv_soc s3's +2.3 % and keeps rv_big s3's move, -1.4 % against its
  replay control; rv_big's +0.3 is the replay itself, +2.3 %, not the move).
- gated on "the worst endpoint is movable" (count bound > 0; defined after seeing these results): +0.70 %, t 1.03;
  rv_soc +3.93, hft_tick -0.42 (the unpinned hft replay) -> fails.
- retimed replay against its replay control, the 6 runs with moves: +1.31 % mean, sd 4.61, t 0.69.

Reading:
- rv_soc s1 is the clear case: the 16-bit register word behind block RAM DOADO -> 6 LUTs moves back across its
  last LUT; the 14 moves (the 3 others of the word were just outside the 0.5 ns window) take the worst path from
  slice$15378 (-3.260 ns) to slice$15369 (-2.510), the next member of the word. A second pass moved those 3 too
  (`rt_m2f`, 17 moves in all): 131.47 MHz, below pass 1 (133.16) -- the word's last LUT level is used up and the
  replay's frozen-tile placement of 3 more register groups costs what it gains.
- The replay alone moves Vivado's result by -0.4..+2.8 % (hft_tick s1 +2.8, rv_big s3 +2.3, rv_soc s3 -0.4): it
  changes our routing and with it the LUT pin locks of the export. Single pairs below ~3 % are inside that noise;
  rv_soc s1's +9.6 % is not.
- hft_tick: the tick-to-trade path is 2 cycles at the achieved period; sk_crp s1 114.29 MHz = 8.75 ns period,
  17.50 ns tick-to-trade; the retimed s1 replay (ungated) 112.83 MHz = 17.73 ns (+0.23 ns, worse: its two
  moves needed the unpinned replay, whose cells went to free tiles; estimate WNS -3.08 -> -3.79 ns); gated:
  unchanged 17.50 ns. The cycle count is unchanged by construction (a retiming that never crosses an
  I/O keeps the register count on every input-output path) and proven: the strict sequential proof of the retimed
  hft_tick s1 netlist compares every output in every cycle from power-up.

## Functional safety (every retimed netlist that was measured)
| netlist | moves | strict proof from power-up (dprove) | lockstep bench from cycle 1 | other |
|---|---|---|---|---|
| rv_soc s1 pass 1 (t1) | 14 bwd | equivalent | 157836 cycles, 0 mismatches, fails=0 | bitstream decoded + firmware bench fails=0; FASM power-up bits 32 / 32 |
| rv_soc s1 pass 2 (t2) | 17 bwd | equivalent | 0 mismatches, fails=0 | FASM 38 / 38 |
| rv_soc s2 | 7 bwd | equivalent | 0 mismatches, fails=0 | bitstream firmware fails=0; FASM 18 / 18 |
| rv_soc s3 | 16 bwd | equivalent | 0 mismatches, fails=0 | bitstream firmware fails=0; FASM 36 / 36 |
| rv_mul s1 (backward only) | 9 bwd | equivalent (DSP48E1 cut) | 157836 cycles, 0 mismatches, fails=0 | FASM 33 / 33 |
| rv_big s3 | 1 bwd | equivalent (DSP48E1 cut) | 157836 cycles, 0 mismatches, fails=0 | FASM 5 / 5 |
| hft_tick s1 | 1 bwd + 1 fwd | equivalent | gate-level bench (build/rt/hftsim_run.sh = build/synadopt/hftsim/run.sh writing to build/rt/hftsim): rx 0, 120000 cycles, 0 lockstep mismatches, PASS rtl, PASS netlist (CRC of every order, latency counter = 2 cycles, counters); rx 7 (LFSR input): 120000 cycles, 0 mismatches, PASS rtl, PASS netlist | FASM 7 / 7 |
Proof checks that the proof has teeth (build/rt/inittest, build/rt/t1/mut*.json): INIT 0 vs 1 on a flip-flop
driving a pin -> counterexample at frame 0; rv_soc LED register INIT flipped (M5) -> frame 0; a state register's
INIT flipped (M2) -> frame 0; a new flip-flop's D on the wrong net (M4) -> frame 72; INITs of the new flip-flops of
one move complemented (M3) -> still equivalent, correctly: those registers have enable 1 and no reset, so their
power-up value is overwritten at the first edge before anything observes it.

### Bug caught
The first rv_mul runs (s1-s3) each had one forward move across `reintegrate$87625`, the LUT6 that decodes a
6-bit counter whose enable is that LUT's own output. The rewrite replaced the LUT output on the counter bits'
enable pins as well, so the counter ran one cycle late. The lockstep bench (rv_mul s1: 114617 of 157836 cycles
mismatched on the LEDs from cycle 9233, firmware still fails=0) and the strict proof with the DSPs cut (cex at
frame 65; the backward moves alone: equivalent) both caught it. Rule added in both tools; the three runs
(rt_p1f rv_mul s2 / s3 Vivado numbers, rt_p1f rv_mul s1 never imported) are void and not in any table.

## Determinism and no-op
- `build/rt/bin/nextpnr-rt5` (release tree fc8d270e + docs/drafts/nextpnr-retime-replay.patch) without any of its
  options: FASM identical to the measured sk_crp builds on rv_soc, bram, rv_big, rv_mul, hft_tick seed 1
  (`bash build/rt/noop.sh`). With `-o slack-dump` alone: identical on all 15 sk_crp builds (the scans).
- Selection and rewrite: the same moves and a byte-identical netlist when run again (rv_soc s1); the replay of the
  same netlist twice: FASM identical (rt_m14f vs rt_m14det).
- DFX anchor flow: not run ((A) not built; B' replays are not a DFX flow).

## Files
- `flow/retime_scan.py` count; `flow/retime_select.py` moves of one pass; `flow/retime_apply.py` netlist rewrite;
  `flow/retime_check.py` proofs (`--seq` strict miter with DSP48E1 cut, `--sim DESIGN` lockstep from cycle 1);
  `flow/retime_exp.py` replay as a place_bench run dir (exact export by `flow/stk_bench.py exact`);
  `flow/retime_b.py` the automatic pass loop (gates on the replay's estimate; superseded by the per-step tools,
  kept for its helpers); `flow/retime_fasm_init.py` FASM power-up bits of new flip-flops; `flow/retime_table.py`.
- `docs/drafts/nextpnr-retime-replay.patch` (worktree build/src/nextpnr-rt, branch rt, 572b7984 on c2rel
  d3353876): slack-dump, slack-dump-place, retime-replay, preplaced-open; all off by default.
- Scratch build/rt/ (scripts *.sh, scans, netlists build/rt/t1, t2, net/, Vivado queue logs vq*.out).

## Resume commands
```bash
cd ~/open-dfx-xc7
CRP_SRC=build/src/nextpnr-rt bash build/nextpnr-build/crp_build.sh rt && cp build/nextpnr-build/rt/nextpnr-himbaechel build/rt/bin/nextpnr-rt5
bash build/rt/noop.sh                                   # options off: FASM = sk_crp on 5 designs s1
SEEDS="1 2 3" bash build/rt/scan_all.sh                 # sk_crp builds again with -o slack-dump (build/rt/scan/scan)
bash build/rt/count_all.sh; python3 build/rt/table.py   # opportunity count (nextpnr + Vivado view)
python3 flow/retime_select.py rv_soc 1 M.txt            # moves of one pass on the scan
python3 flow/retime_apply.py <sk_crp netlist> M.txt N.json --report A.txt
python3 flow/retime_check.py <sk_crp netlist> N.json OUT --seq            # strict proof from power-up
python3 flow/retime_check.py <sk_crp netlist> N.json OUT --sim rv_soc     # lockstep from cycle 1 (13 min)
python3 flow/retime_exp.py rv_soc 1 rt_<new name> N.json --run [--unpin]  # replay; never reuse a name
bash build/rt/export.sh rv_soc 1 rt_<name>; bash build/rt/vq.sh rv_soc_p5_rt_<name>_s1_exact   # Vivado (<= 2 vq.sh)
python3 flow/retime_table.py
```
Next, if pursued: (A) in sa_refine.cc after crp (see "What was tried" 3), gate "the worst endpoint is movable" +
the arc model, then seeds 4-6 on all five designs (the post-hoc gate needs fresh seeds), rv_soc first.
