# WIP: adopting the synthesis depth preset (`syn2`) and the DSP pipeline (`dsp_pipeline`)

Brief (2026-11-11 02:30): finish the evidence for `[build] synth_depth` (the `syn2` preset of
docs/wip/synthesis-depth.md) and `dsp_pipeline`, compare end to end against Vivado's own full flow, apply the draft
option and decide the default under the user's priority (Vivado-timer Fmax first; area and build time secondary).
Measurement rule: 3-seed means, paired on the same seed, 5 designs incl. hft_tick.

## State
- 02:30 started. rv_big `dq_syn2` s2 still queued from the previous agent (its chain.sh, without RTE_NET_DELAYS=0;
  left alone). hft_tick `syn2` s1 undeferred.
- 02:40 running (all detached with setsid; a plain `nohup ... &` at the end of a `wsl -e bash -lc` call is killed
  when the call returns):
  - `build/synadopt/chain.sh` = build/qor/syndepth/chain.sh + RTE_NET_DELAYS=0 + own flock: hft_tick syn2 s1-3
    (log build/synadopt/logs/hft_chain.log, Vivado log build/synadopt/logs/vivado.log).
  - `build/synadopt/refq.sh`: Vivado's own flow on hft_tick (tag synadopt) + three vref runs (log refq.log).
  - `build/synadopt/breadth.sh`: QoR-suite breadth screen, plain suite flow (log breadth.log).
  - hft_tick gate-level simulation `build/synadopt/hftsim/run.sh` and EQY `flow/equiv.py synth` on the syn2 netlist
    (build/synadopt/equiv/hft_tick/syn2, log logs/equiv_hft_syn2.log).
- Patch: applied to a work copy `build/synadopt/ofx_work/ofx` (+ `ofx/synth_depth/` data files, identical to
  build/qor/synx/lutlib/{flat200.v, abc_syn2_47cc4531e9321daf.abc}); not yet moved into place.

- 04:10 hft_tick `syn2` complete: 106.48 / 109.53 / 109.85 vs 109.27 / 110.60 / 112.64 = -2.5 / -1.0 / -2.5 %
  (mean -2.0 %, t -3.9). Logic delay of the worst paths unchanged (2.0-2.4 ns, compare carry + 3-4 LUT), the loss
  is placement. Vivado placing the syn2 netlist itself (vref): 138.48 against 132.00 for the default netlist.
- DECISION 04:20: `[build] synth_depth`, default `"auto"`: the depth mapping is kept after the yosys stage only on
  netlists with block RAM (RAMB18E1 / RAMB36E1) and, when they have DSP48E1, only with `dsp_pipeline`; otherwise
  yosys runs again with today's default script (byte-identical string). `true` / `false` force it. Rule = the only
  form under which no verified design loses on its seed mean: rv_soc (block RAM) +16.3, bram (block RAM) +0.7,
  rv_mul / rv_big (block RAM + DSP) +9.0 / +7.7 with dsp_pipeline and unchanged without it, hft_tick (no block RAM)
  unchanged instead of -2.0. Applied in the working tree (ofx/defaults.py, ofx/cli.py, ofx/synth_depth/,
  install/defaults_noop.py, install/release_regress.sh blinky_off, flow/qor_suite.py + flow/release_bench.py
  `--release` helpers pinned to `synth_depth = false` so their recorded results stay reproducible, docs/ofx.md).
  Coordination line appended to docs/wip/crp-adopt.md.

- 04:20 committed 93b1d8f (option + default + checks + docs row; only my hunks of install/defaults_noop.py and
  docs/ofx.md, the crp agent's are still uncommitted in the tree).
- 04:19 WSL OOM (kernel: "Out of memory: Killed process ... ld-linux-x86-64 ... anon-rss 5 GB", an oss-cad-suite
  binary; load 39), after which nearly every WSL process was gone (mine and other agents'), then idle teardowns
  until the coordinator's restart (16 GB + 8 GB swap, keepalive). The 5 GB process may well have been mine: I had two
  EQY checks running at once (hft_tick -j3 and aes -j3, yosys / SAT solvers through the oss-cad-suite ld-linux
  wrapper; the aes one was in its sequential strategies) next to the breadth screen's yosys. From now on: one EQY at
  a time, -j2, every process under `ulimit -v 3.5 GB`, holding build/vivwd/heavy.lock (equivq.sh) after `free -m`. Lost: the hft EQY (1511 of 6915 partitions proven, 0 failed, at 04:07), the aes EQY, the syn2
  long simulations, breadth runs in flight (restartable), queued Vivado runs (not started; no orphan Vivado of mine).

## Evidence behind the default (Vivado timer, exact import of the cb_all2 placement, 3 seeds paired)
`python3 build/synadopt/tables.py`

| design | control s1 / s2 / s3 MHz | recipe s1 / s2 / s3 MHz | % per seed | mean % | function | auto decides |
|---|---|---|---|---|---|---|
| rv_soc syn2 | 115.25 / 109.43 / 112.17 | 130.82 / 134.19 / 126.58 | +13.5 / +22.6 / +12.8 | +16.3 (t 5.2) | lockstep 157836 cycles | depth |
| rv_mul syn2 (dq both) | 124.81 / 113.90 / 114.65 | 130.53 / 127.71 / 126.29 | +4.6 / +12.1 / +10.2 | +9.0 (t 4.0) | lockstep | depth with dsp_pipeline, else stock |
| bram syn2 | 149.10 / 150.33 / 142.19 | 148.63 / 148.21 / 147.82 | -0.3 / -1.4 / +4.0 | +0.7 (t 0.5) | sequential proof | depth |
| hft_tick syn2 | 109.27 / 110.60 / 112.64 | 106.48 / 109.53 / 109.85 | -2.5 / -1.0 / -2.5 | -2.0 (t -3.9) | gate-level sim PASS x3 | stock |
| rv_big syn2 (no dq) | 88.90 / 98.38 / 105.56 | 105.56 / 84.84 / 85.54 | +18.7 / -13.8 / -19.0 | -4.7 | (= syn2 netlist family) | stock |
| rv_big dq | 88.90 / 98.38 / 105.56 | 99.41 / 115.96 / 114.08 | +11.8 / +17.9 / +8.1 | +12.6 (t 4.4) | lockstep | (dsp_pipeline is opt-in) |
| rv_big dq_syn2 vs base | 88.90 / 98.38 / 105.56 | 115.74 / 117.95 / 119.69 | +30.2 / +19.9 / +13.4 | +21.2 (t 4.3) | lockstep | depth with dsp_pipeline |
| rv_big dq_syn2 vs dq | 99.41 / 115.96 / 114.08 | 115.74 / 117.95 / 119.69 | +16.4 / +1.7 / +4.9 | +7.7 (t 1.7) | | |

What the shipped default changes, per design: rv_soc +16.3 %, bram +0.7 %; rv_mul / rv_big / hft_tick unchanged
(unless `dsp_pipeline = true`, then rv_mul +9.0 %, rv_big +7.7 % on top of dsp_pipeline's own +12.6 %).

## QoR-suite breadth (`build/synadopt/breadth_table.md`)
Plain suite flow (`flow/qor_suite.py open`, toolchain nextpnr-xilinx through npwait, NOT the release placer stack),
nextpnr's timer: weak evidence (Spearman 0.17-0.54 against Vivado's, docs/wip/gap-analysis.md). Labels: `sa_base` =
`synth_xilinx -flatten -abc9`; `x1calsyn2` = the syn2 preset (same script as ofx's `synth_depth`); `sda_dq` /
`sda_dqsyn2` = with `dsp_pipeline` (scripts from the patched ofx/defaults.py, other options off). Cell counts of the
seed-1 netlist; yosys s = mean wall time over the seeds on a loaded machine. Every run completed in nextpnr (36/36
syn2 runs, 0 failures). "auto" = what the default rule decides for that netlist.

| design | block RAM / DSP | auto | LUT cells base -> syn2 | FF | CARRY4 | yosys s base -> syn2 | nextpnr Fmax % per seed (mean) | Vivado timer, exact import s1 | function (syn2 netlist) |
|---|---|---|---|---|---|---|---|---|---|
| aes | 0 / 0 | stock | 3957 -> 5085 (+28.5 %) | = | = | 41.8 -> 60.9 | +1.7 / +2.9 / -1.2 (+1.1) | 60.28 -> 69.78 (+15.8 %) | EQY UNPROVEN: 385 partitions proven, 0 counterexamples; the one big partition (the wrapper output XOR tree) aborted at the 3.5 GB per-process limit; power-up values equal |
| sha256 | 0 / 0 | stock | 4797 -> 4662 (-2.8 %) | = | = | 20.1 -> 31.9 | +6.5 / +5.8 / -0.8 (+3.8) | - | EQY UNPROVEN: 1006 partitions proven, 0 counterexamples, the wrapper output partition aborted at 3.5 GB |
| sha512 | 0 / 0 | stock | 5001 -> 5100 (+2.0 %) | = | = | 37.5 -> 45.7 | -5.9 / -1.1 / -6.1 (-4.4) | 51.30 -> 49.62 (-3.3 %) | ABC &verify only |
| serv | 0 / 0 | stock | 4196 -> 4101 (-2.3 %) | = | = | 25.0 -> 41.7 | -11.4 / -11.2 / -4.2 (-8.9) | 93.22 -> 87.42 (-6.2 %) | EQY queued |
| axi_xbar | 0 / 0 | stock | 3527 -> 3435 (-2.6 %) | 3021 -> 2997 | = | 25.5 -> 31.5 | +16.0 / +7.8 / +12.7 (+12.2) | 80.81 -> 97.11 (+20.2 %) | EQY aborted (3.5 GB limit), rerun at 7 GB queued |
| or1200 | 0 / 4 | stock | 2552 -> 2491 (-2.4 %) | = | 134 -> 126 | 24.8 -> 22.2 | +36.4 / -8.9 / +28.3 (+18.6) | - | ABC &verify only |
| vtr_sha | 0 / 0 | stock | 5374 -> 5357 | = | = | 32.2 -> 27.6 | +9.9 / -11.8 / -3.2 (-1.7) | - | ABC &verify only |
| mkpktmerge | 0 / 0 | stock | 2082 -> 2006 (-3.7 %) | = | = | 17.0 -> 20.7 | +22.8 / -1.8 / -1.5 (+6.5) | - | ABC &verify only |
| blob_merge | 0 / 0 | stock | 4159 -> 4171 | = | = | 33.1 -> 36.1 | +2.0 / -3.7 / +8.2 (+2.2) | - | ABC &verify only |
| vexriscv | 9 / 4 | with dsp_pipeline | 2306 -> 2299; dq 2291 -> dq_syn2 2364 | dq 1388 -> 1336 | = | 19.1 -> 17.9 | s1 only: syn2 +10.4, dq +4.6, dq_syn2 +2.3 (vs dq -2.2) | - | not verified |
| bram (suite, 6 ns) | 24 / 0 | depth | 869 -> 862 | = | = | 9.7 -> 12.8 | -9.1 / +9.9 / +9.0 (+3.3) | (bench: +0.7 %, 3 seeds) | sequential proof (bench) |
| rv_big (suite, 8 ns) | 16 / 4 | with dsp_pipeline | 1632 -> 1623; dq 1657 -> 1641 | dq -5.6 % | -5 | 32.9 -> 43.7 | syn2 +0.9; dq +7.8; dq_syn2 +7.3 (vs base) | (bench: dq_syn2 +7.7 % vs dq) | lockstep (bench) |
| fir | 0 / 32 | stock | 23 -> 15 | | | 8.5 -> 8.7 (synth_area cache) | the plain suite flow does not place FIR | - | - |

- `dsp_pipeline` leaves or1200's netlist unchanged (cells and Fmax identical on all three seeds): its multipliers have no
  registers to absorb. rv_big +7.8 % on nextpnr's timer (+12.6 % Vivado, bench).
- Vivado runs for (c): 7 of 8 (aes, serv, sha512 control + syn2; axi_xbar syn2, its control existed). Without block
  RAM the result is mixed under Vivado's timer too: aes +15.8, axi_xbar +20.2 against serv -6.2, sha512 -3.3, and
  hft_tick -2.0 (3 seeds). No netlist feature I checked separates them (LUT growth: aes +28.5 % gains, sha512
  +2 % loses), so `auto` keeps the stock mapping there; a wider rule needs more seeds on these designs first.
- Functional: syn2 changes only the LUT mapping (flip-flops, memories, DSPs, carry chains identical: checked on
  blinky, rv_soc, fir in install/defaults_noop.py; exception axi_xbar, 24 of 3021 flip-flops fewer, cause not
  traced, its EQY rerun is queued). Every yosys run of the preset ends with ABC's `&verify` "Networks are equivalent"
  (combinational, ABC against ABC). The designs the default changes (block RAM, and DSP with dsp_pipeline) are
  verified on the bench (rv_soc, rv_mul, rv_big lockstep; bram sequential proof).

## hft_tick syn2 netlist: functional check (gate-level, yosys cells_sim.v models)
`build/synadopt/hftsim/run.sh` (bench: tb_hft_tick's stimulus; RTL `dut` and netlist `gdut` side by side; the
testbench's own checks applied to both, on the netlist through its flattened net names ch[c].tx_valid / tx_data /
lat ...: CRC-32 residue of every order, latency counter = 2 cycles, counters, LED activity; lockstep on led[3:0] and
uart_rxd_out every cycle, RTL x bits counted and not compared; 120000 cycles):

| netlist | stimulus | orders (4 channels) checked | lockstep mismatches | RTL x bits skipped | result |
|---|---|---|---|---|---|
| base (control) | testbench (uart_txd_in = 1) | all, CRC + latency + counters = RTL | 0 | 1304 | PASS |
| syn2 | testbench | same | 0 | 1304 | PASS |
| syn2 | LFSR seed 7 on uart_txd_in (other packet stream) | same | 0 | 1400 | PASS |
| syn2 | LFSR seed 99 | same | 0 | 1400 | PASS |

Sensitivity (3000-cycle runs, syn2 netlist with one LUT changed): whole-function inversions 2 of 4 caught, one-minterm
flips 0 of 2; the two missed inversions stay undetected at 120000 cycles too (`build/synadopt/hftsim/mutL*.out`:
PASS). So the bench catches some gross mapping errors and misses others (the two LUTs feed logic this stimulus does
not make observable at the five output bits / the probed nets); it is weaker evidence than a proof. EQY on the same netlist (6915 partitions) proved 1511 with 0
failures before the 04:19 OOM killed it; not rerun (8 h of heavy.lock for a design the default does not change).

## End-to-end against Vivado's own flow (Vivado timer, Fmax excl. ICAPE2, MHz)
Columns: (V) Vivado alone = its synth_design + opt_design + place/route (Default), same RTL, same clock target (5 ns;
hft_tick 4 ns) and XDC, one run each; (A) ours, current recipe, cb_all2 placement, exact import, 3-seed mean;
(B) ours with `syn2` (rv_mul / rv_big: + `dsp_pipeline`), same; (C) Vivado places and routes OUR netlist (vref, no
opt_design, one run), default recipe; (D) the same for the syn2 netlist. Sources: (V) build/qor/<d>_p5 (2026-11-05,
run_qor flow, same sources as today: files compared) and build/synadopt/hft_tick_viv (this note); (C)/(D)
build/exact/<d>_p*_vref*_exact.

| design | (V) Vivado alone | (A) ours default | (B) ours syn2(+dq) | (C) Vivado P&R of our default netlist | (D) Vivado P&R of our syn2(+dq) netlist | A / V | B / V | A / C | B / D | C / V | D / V |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rv_soc | 171.00 | 112.28 | 130.53 | 148.81 | 163.35 | 65.7 % | 76.3 % | 75.5 % | 79.9 % | 87.0 % | 95.5 % |
| rv_mul | 172.35 | 117.79 (with dq) | 128.18 | 159.18 (dq) | 147.45 | 68.3 % | 74.4 % | 74.0 % | 86.9 % | 92.4 % | 85.6 % |
| rv_big | 178.73 | 97.61 (dq: 109.82) | 117.79 | 110.89 (dq: 145.86) | 151.77 | 54.6 % | 65.9 % | 88.0 % (dq 75.3 %) | 77.6 % | 62.0 % (dq 81.6 %) | 84.9 % |
| bram | 173.73 | 147.21 | 148.22 | 164.07 | 162.50 | 84.7 % | 85.3 % | 89.7 % | 91.2 % | 94.4 % | 93.5 % |
| hft_tick | 142.27 | 110.83 | 108.62 | 132.00 | 138.48 | 77.9 % | 76.3 % | 84.0 % | 78.4 % | 92.8 % | 97.3 % |

Which share is which: "A / V" and "B / V" are the honest end-to-end shares (our whole flow against Vivado's whole
flow, one timer). "A / C", "B / D" are the placement shares quoted so far ("share of Vivado" = Vivado placing OUR
netlist; pin-locked exact import, the lock-free form is higher, RESUME yardstick). "C / V", "D / V" isolate
synthesis under Vivado's P&R. Caveats: (V), (C), (D) are single Vivado runs (a Vivado P&R run moves 3-5 % with the
directive or netlist names); rv_mul's (A) is the bench recipe with dsp_pipeline, the shipped default without it was
not timed on rv_mul (rv_big without it: 97.61). Under Vivado's own P&R the syn2 netlist is better on rv_soc (+9.8 %)
and hft_tick (+4.9 %), worse on rv_mul (-7.4 %), equal on bram (-1.0 %); rv_big dq_syn2 against dq +4.1 %.
Vivado runs spent for this table: 4 (hft_tick own flow; vref of hft_tick syn2, rv_big dq, rv_big dq_syn2); the
other cells reuse earlier runs.

## Resume commands
```bash
cd ~/open-dfx-xc7
# hft_tick syn2 seeds 1-3 (nextpnr + export + Vivado timer; restartable)
setsid nohup bash build/synadopt/chain.sh hft_tick syn2 1 hft_tick syn2 2 hft_tick syn2 3 > build/synadopt/logs/hft_chain.log 2>&1 < /dev/null &
setsid nohup bash build/synadopt/refq.sh > build/synadopt/logs/refq.log 2>&1 < /dev/null &
setsid nohup bash build/synadopt/breadth.sh > build/synadopt/logs/breadth.log 2>&1 < /dev/null &
# gate-level hft_tick check: RTL and netlist side by side (RXMODE 0 = the testbench's stimulus, N = LFSR seed)
bash build/synadopt/hftsim/run.sh syn2 build/qor/synx/synth/hft_tick/6a7e906d267dcea7/hft_tick.json 0 7 99
# the 120000-cycle gate-level runs (sim.vvp compiled from tb.v with -DCYC=120000; ~45 min each)
setsid nohup bash build/synadopt/hftsim/long.sh base:0 syn2:0 syn2:7 syn2:99 >> build/synadopt/logs/hftsim_long.log 2>&1 < /dev/null &
# EQY on the breadth syn2 netlists (one at a time, niced) and on hft_tick (6 h limit)
setsid nohup nice -n 10 bash build/synadopt/equivq.sh x1calsyn2 aes sha256 axi_xbar serv > build/synadopt/logs/equivq1.log 2>&1 < /dev/null &
# Vivado timer on breadth placements (exact import = qor_suite placedx, any slot; budget 8 runs)
setsid nohup python3 build/synadopt/suite_vivado.py --designs aes serv --labels sa_base x1calsyn2 --run > build/synadopt/logs/suite_vivado.log 2>&1 < /dev/null &
# rv_big dq_syn2 seed 2 (previous agent's queue)
bash build/qor/syndepth/chain.sh rv_big dq_syn2 2
python3 flow/synth_depth.py table --designs rv_big --recipes dq dq_syn2 --control sd_dq
```

## Results
(filled in as they arrive; `python3 build/synadopt/tables.py`, `python3 build/synadopt/breadth_table.py D1,D2 sa_base,x1calsyn2,sda_dq,sda_dqsyn2`)

### 03:10 interim
- rv_big `dq_syn2` s2 = 117.95 MHz (the previous agent's queued run finished 02:39): dq_syn2 vs current recipe
  +30.2 / +19.9 / +13.4 % (mean +21.2, t 4.3); vs `dq` +16.4 / +1.7 / +4.9 % (mean +7.7, t 1.7).
- hft_tick `syn2` s1 = 106.48 MHz vs 109.27 control (-2.5 %); s2, s3 queued. nextpnr timer: 86.54 / 89.61 / 89.98
  vs 85.08 / 86.40 / 87.34.
- Vivado's own flow on hft_tick (synth_design + opt + place Default + route, 4 ns, the exact import's XDC):
  WNS -3.029 -> 142.27 MHz, worst path 8 levels (4 LUT + 4 CARRY4), 5717 slice LUTs, 4670 FF.
- Gate-level hft_tick bench (build/synadopt/hftsim/run.sh): the first version compared RTL x bits (RTL distributed RAM
  starts as x, the netlist's as 0) and reported false mismatches; fixed (x bits counted, not compared), 3000-cycle
  check: base and syn2 netlists 0 mismatches. Mutant sensitivity at 3000 cycles: whole-LUT inversions 2 of 4
  detected, single-minterm flips 0 of 2: the bench sees gross errors, not subtle ones; EQY is the stronger check.
- 03:35 hft_tick `syn2` s2 = 109.53 vs 110.60 (-1.0 %); mean of s1-s2 -1.8 %.
- `install/defaults_noop.py` edited copy (sandbox, prefix-cb2): 10/10 PASS, incl. new check "synth_depth keeps
  every cell but LUT / MUXF7/8 / CARRY4" on blinky, rv_soc, fir; `synth_depth = false` gives today's default yosys
  script byte for byte (string compare against the committed ofx/defaults.py, with and without dsp_pipeline).
- ofx wiring (sandbox build/synadopt/sbx on prefix-cb2 through npwait): rv_big (DSP48E1, dsp_pipeline off) is
  synthesized again with the stock mapping (ofx_defaults.json synth_redo); rv_big with dsp_pipeline keeps the depth
  mapping.
