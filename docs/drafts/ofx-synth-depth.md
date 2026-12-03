# ofx-synth-depth (draft; applied 2026-11-11 as `[build] synth_depth`, default "auto": docs/ofx.md, docs/wip/synth-depth-adopt.md)

`[build] synth_depth = true` (default false): LUT mapping for depth instead of the stock `synth_xilinx` map_luts step.
It is the recipe `syn2` of `flow/synth_depth.py` (= the `x1_cal_syn2` preset of docs/wip/synthesis.md); evidence and
verdicts in docs/wip/synthesis-depth.md.

## What the option does
The synthesis script runs `synth_xilinx` up to `map_luts`, then:
1. `abc9.xaiger 1`, a flat 200 ps LUT model (`lut_flat200.v`, same area costs as yosys's) and `abc9 -W 450`
   (450 ps per net).
2. ABC script `&scorr; &sweep; &syn2; &dc2; &dch -f -r; &ps; &if -W 450 -v; &mfs` (`abc_depth.abc`): yosys's
   default abc9 script with `&syn2` in front of `&dc2`.
Then `synth_xilinx -run finalize:` as before. Flip-flops, carry chains, memories and DSPs are untouched.

## Evidence (Vivado timer on the exact import of the cb_all2 placement, 5 ns, % against the default recipe per seed)
| design | s1 / s2 / s3 | mean |
|---|---|---|
| rv_soc | +13.5 / +22.6 / +12.8 | +16.3 |
| rv_mul (`dsp_pipeline` on both sides) | +4.6 / +12.1 / +10.2 | +9.0 |
| bram | -0.3 / -1.4 / +4.0 | +0.7 |
| rv_big without `dsp_pipeline` | +18.7 / -13.8 / -19.0 | -4.7 (the unpipelined 4-DSP multiplier, 7.7 ns of logic) |
| rv_big with `dsp_pipeline` on both sides (`dq_syn2` against `dq`) | +16.4 / (queued) / +4.9 | +10.7 (2 of 3 seeds) |

So the option is for use together with `dsp_pipeline = true` on designs with a multi-DSP multiplier.
Area (LUT cells against the default): rv_soc +3.1 %, rv_mul +0.4 %, rv_big -0.1 % (with dsp_pipeline), bram -1.0 %, hft_tick -3.8 %; aes
+29 % (docs/wip/synthesis-area.md): the preset is not an area recipe. FF, memories and DSP unchanged; CARRY4 0 to -5 cells.
Function: firmware lockstep simulation on rv_soc / rv_mul / rv_big (also with `dsp_pipeline`), sequential equivalence
proof on bram; the QoR-suite designs have no testbench and are unverified with this preset.

## Files
- `docs/drafts/ofx-synth-depth.patch`: `ofx/defaults.py` (+20 lines: the option, the command list, the hook in
  `synth_script`).
- `ofx/synth_depth/lut_flat200.v`, `ofx/synth_depth/abc_depth.abc` (not in the patch): written by
  `python3 flow/synth_depth.py ofx-files`.

## Apply and check
```bash
git apply docs/drafts/ofx-synth-depth.patch
python3 flow/synth_depth.py ofx-files                         # -> ofx/synth_depth/
python3 flow/synth_depth.py ofx-check --designs rv_soc bram   # off = default cells, on = syn2 cells
```
Checked on a scratch copy of the committed `ofx/defaults.py` (`build/qor/syndepth/ofx_draft`, plugins of
`~/ofx-test/prefix-cb2` read only): rv_soc and bram ALL PASS (off: the cells of the default netlist; on: the cells of
the `syn2` netlist, LUT 1141 / 860); rv_big with `dsp_pipeline = true` as well: the cells of `dq_syn2` (LUT 1639;
`build/qor/syndepth/ofx_draft/check_dq.py`).

## Limits
- The option replaces the map_luts step, so it excludes the `synth_area` draft (docs/drafts/ofx-synth-area.patch).
- The delay figures are for xc7a35t-1.
- Not a default: the QoR-suite designs are unverified with it, aes grows 29 % in LUT cells, and without
  `dsp_pipeline` rv_big loses.

## Block RAM delay boxes (tried, rejected)
ABC maps the logic behind a block RAM as if the RAM output arrived at time 0 (the clock-to-out never reaches it, also
with `abc9.xaiger 1`). A 1-bit `abc9_box` on every RAMB data output for the time of the abc9 run fixes that without a
yosys change (`flow/synth_depth.py` recipes `syn2rc` 2150 ps, `syn2rc13` 1300 ps, `syn2rc07` 700 ps;
`ofx-files --ram-delay N` writes the four extra files). All three failed the seed-1 screen against `syn2` (rv_soc
-2.1 %, rv_mul -2.7 % and -8.9 % against the default recipe): the level saved behind the RAM is paid with deeper
flip-flop cones or with MUXF7 / MUXF8 stages. The mechanism stays in the tool; it is not part of this draft.
