# WIP: `[build] ctl2d` through `ofx build` on today's default mapping (ctl2d agent, 2026-11-23)

VERDICT (2026-11-23): NOT adopted, not a default; stays an opt-in key on branch `ctl2d` (unmerged). On today's
default mapping (`synth_depth = "auto"`, dsp_pipeline off) through plain `ofx build`, Vivado timer on the xr exact
import, 5 designs x 2 namings x 3 seeds: **+0.58 % mean (sd 3.89, t 0.82, n 30)**; on the 12 points where it
changes the netlist +1.45 % (sd 6.20, t 0.81). The rule (t >= 2 over the pairs, no design below baseline) fails on t; no design is below
its baseline on the seed mean (rv_soc +2.35 %, hft_tick +0.55 %, bram / rv_big / rv_mul 0 = identical FASM).
Every changed netlist is proven (strict register correspondence, from power-up), with negative controls.
The round-3 bench gain (+2.74 %, t 3.34) was measured on the opt-in timing mapping with dsp_pipeline on; on today's
default netlists the rule selects nothing on rv_mul / rv_big / bram, and on rv_soc / hft_tick the routed result
swings by up to 16 % per seed in both directions.

## What it is
Opt-in key `[build] ctl2d = true` (default off), branch `ctl2d`. After the synthesis (and the `synth_depth = "auto"`
redo), ofx/ctl2d.py runs the round-3 rule (docs/drafts/synth-ctl2d.md, docs/wip/synth-round3.md) unchanged:
pin-aware placement-free model (flow/synth_depth.py's arrival model + CE 0.31 / S, R 0.54 ns), select the flip-flops
whose binding pin is S / R / CE within 1.0 ns of the worst, synthesize again with `dffunmap -srst-only` / `-ce-only`
on them between synth_xilinx's map_cells and map_ffs steps (the one `synth_xilinx -run A:B` call whose range holds
map_ffs is split there: `coarse:map_luts` on the depth mapping, `coarse:finalize` on the stock one), keep a flip-flop
only if its figure drops by > 0.05 ns (third synthesis with the kept ones), accept only if the pin-aware worst does not
rise and the worst-50 mean rises by <= 0.05 ns. The netlists of every pass, the selection and the keep check stay in
`<impl>/ctl2d/`; `ctl2d.json` records the chosen netlist's sha256 (an unchanged build skips on it). The selection
and summary of ofx/ctl2d.py equal the prototype's (build/syn3/sel.py) on the hft_tick pass-1 and pass-3 netlists.

Power-up: before the unmap, each selected Q wire gets `setattr -set init` = the power-up value of the flip-flop the
first synthesis mapped it to (INIT when 0 / 1, else FDSE / FDPE 1, FDRE / FDCE 0; x on bits without a flip-flop
driver). An FDSE without INIT comes up 1; the FDRE that replaces it would come up 0 without this. The proofs compare
INIT (check_regcorr compares register parameters), so a wrong power-up value fails them.

Build key: an `optin` key (as hold_fix): absent -> plan and build key are master's; `ctl2d = true` adds
`options.ctl2d` and `plan.ctl2d.rule` (every rule constant) to the key. `ctl2d = false` written explicitly gives
master's netlist under another build key (as `hold_fix = false` does). `ofx dfx build` does not apply it and says so.

## Identity (key absent)
Synthesis only (harness hook), the same copy path for master 8d60f85 and the branch, rv_soc / bram / rv_big / rv_mul
/ hft_tick x naming a / b: netlist JSON and build key byte-identical on all 10. With the key on, the first-pass
netlist equals the key-off netlist on all 10. Product builds: every key-off build (12) and every key-on build where
ctl2d chose the first netlist (18) has the FASM of build/syntime's default build of the same point (30 / 30 equal).

## What the rule does on today's default netlists
| design | naming | selected (S/R + CE wires) | kept | chosen | flip-flops changed | pin-aware worst / worst-50 (ns) |
|---|---|---|---|---|---|---|
| rv_soc (depth mapping) | a | 4 + 0 | 4 + 0 | pass 2 | 60 | 6.56 -> 6.07 / 5.98 -> 5.86 |
| rv_soc | b | 6 + 0 | 6 + 0 | pass 2 | 55 | 6.56 -> 6.07 / 5.96 -> 5.85 |
| hft_tick (stock mapping) | a | 16 + 28 | 4 + 4 | pass 3 | 29 | 6.12 -> 6.12 / 6.11 -> 6.11 |
| hft_tick | b | 8 + 17 | 2 + 4 | pass 3 | 10 | 6.66 -> 6.66 / 6.30 -> 6.23 |
| bram, rv_big, rv_mul | a, b | nothing (rv_big / rv_mul: the DSP path is the model's worst, 9.5 ns) | | pass 1 | 0 | |

## Function (strict checker flow/synth_timing_equiv.py check_regcorr, sha 16a61a69)
Self-test flow/equiv_seq_check.py: 12 / 12 PASS. Gold = key-off netlist, gate = key-on netlist of the same point
(the product builds' netlists have these sha256s, checked per build). Flip-flops whose type differs (FDSE -> FDRE) are
rewritten on both sides as FDRE + LUT4 with their UNISIM next-state function, INIT = that side's power-up value
(build/ctl2d/prove.py, from docs/drafts/synth-ctl2d/equiv.py).

| pair | result |
|---|---|
| rv_soc a, rv_soc b | PROVEN, unbounded (764 registers; 4 FDSE -> FDRE normalized) |
| hft_tick a, hft_tick b | PROVEN, unbounded (4678 registers; FDRE -> FDRE only, R / CE moved) |
| negative control rv_soc a: normalization without the set term | not proven, as required |
| negative control (gold: reset, else enable, of every moved flip-flop tied off) hft_tick a (28), hft_tick b (9), rv_soc a (47) | not proven, as required |

## Speed (Vivado timer, xr exact import, `ofx build` key on vs off, 5 ns; hft_tick 4 ns)
Fmax = 1000 / (period - wns_noicap); full-wns figure beside it. Baselines: build/syntime's default-build imports,
reused only because this branch's key-off build of every point has the identical FASM. Key-on imports
xr_c2_K_<design>_n<a|b>_s<seed>_p<ns>_exact: all xr, verify_all moved 0 unlisted 0 missing 0.

| design | naming | seed | off MHz (wns_noicap / wns) | on MHz (wns_noicap / wns) | % noicap | % full |
|---|---|---|---|---|---|---|
| rv_soc | a | 1 | 141.36 (-2.074 / -2.656) | 137.68 (-2.263 / -2.365) | -2.60 | +3.95 |
| rv_soc | a | 2 | 139.88 (-2.149 / -2.646) | 140.02 (-2.142 / -2.369) | +0.10 | +3.76 |
| rv_soc | a | 3 | 139.24 (-2.182 / -2.656) | 148.99 (-1.712 / -2.365) | +7.00 | +3.95 |
| rv_soc | b | 1 | 124.35 (-3.042 / -3.042) | 144.09 (-1.940 / -2.718) | +15.88 | +4.20 |
| rv_soc | b | 2 | 141.86 (-2.049 / -2.760) | 134.64 (-2.427 / -2.676) | -5.09 | +1.09 |
| rv_soc | b | 3 | 131.51 (-2.604 / -2.884) | 129.95 (-2.695 / -2.695) | -1.18 | +2.46 |
| hft_tick | a | 1 | 115.75 (-4.639) | 108.54 (-5.213) | -6.23 | = |
| hft_tick | a | 2 | 113.30 (-4.826) | 115.77 (-4.638) | +2.18 | = |
| hft_tick | a | 3 | 121.55 (-4.227) | 117.56 (-4.506) | -3.28 | = |
| hft_tick | b | 1 | 112.06 (-4.924) | 119.33 (-4.380) | +6.49 | = |
| hft_tick | b | 2 | 117.99 (-4.475) | 118.08 (-4.469) | +0.07 | = |
| hft_tick | b | 3 | 113.16 (-4.837) | 117.76 (-4.492) | +4.06 | = |
| bram, rv_big, rv_mul | a, b | 1-3 | identical FASM | | 0 (18 points) | 0 |

| design | naming a | naming b | a + b (noicap) |
|---|---|---|---|
| rv_soc | +1.50 % (t 0.52) | +3.20 % (t 0.50) | +2.35 % (sd 7.77, t 0.74, n 6, 3 up / 3 down) |
| hft_tick | -2.44 % (t -0.99) | +3.54 % (t 1.89) | +0.55 % (sd 4.72, t 0.28, n 6, 4 up / 2 down) |
| bram / rv_big / rv_mul | 0 | 0 | 0 (identical FASM) |
| all 30 points | | | **+0.58 % (sd 3.89, t 0.82, 7 up / 5 down)**; the 12 changed points +1.45 % (t 0.81) |

Full wns (ICAP path included): rv_soc +3.23 % (sd 1.22, t 6.51, all 6 seeds up), hft_tick = noicap (+0.55 %); all
30 points +0.76 % (t 1.73). The ICAP path is not the metric of record (the tables of this project use wns_noicap);
noted only, it does not change the verdict.

Routed worst path (noicap) on rv_soc: with the key off it ends on a flip-flop's S pin in 4 of 6 runs; with it on in 0
of 6 (the block-RAM read cone into D is the worst in 4 of 6, a 9-level path into D in 1, an R pin in 1). The S-pin path goes away as intended, but the next path
is within the seed noise, so Fmax does not follow. On hft_tick control-pin endpoints (R / CE / S, LUT-RAM WE) stay
the worst on both sides.

## Not verified / open
- dsp_pipeline on (the round-3 configuration for rv_mul / rv_big): not measured here (step 4 runs only if the rule
  passes). On the default mapping the rule selects nothing on rv_mul / rv_big.
- Breadth designs, seeds 4-5, firmware lockstep simulation of the changed CPU netlists (the proof covers function).
- ofx's own helpers that mirror the default synthesis (flow/ofx_netlist.py and friends) do not know the key (opt-in).
