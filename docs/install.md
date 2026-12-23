# Installing the open-dfx-xc7 toolchain

`install/install.sh` builds the whole open toolchain for this flow from pinned upstream sources into one
user-local directory (the *prefix*). It needs no root access and changes nothing outside the prefix and
its cache directory. It does nothing until you pass `--run`.

What you get in the prefix:

| Tool | From | Notes |
|---|---|---|
| `nextpnr-himbaechel` (`nextpnr-xilinx` is a link to it), `bbasm` | openXC7/nextpnr `ce3f7c18` + 90 local patches (`install/patches/nextpnr/`) | xilinx uarch only, no device built in |
| `fasm2frames`, `bit2fasm`, `xc7frames2bit`, `bitread`, `xc7patch` | openXC7/prjxray `a5589d51`, openXC7/fasm `2f57ccb1` | python tools run with the prefix's own Python 3.12 |
| prjxray-db | openXC7/prjxray-db `a8b09269` + 5 additions (`install/patches/prjxray-db/`, artix7 only) | only the families needed for the chosen devices |
| `chipdb-<device>.bin` | generated from the above with nextpnr's `xilinx_gen.py` + `bbasm` | the openXC7 nightly's chipdb plus the CARRY4 DI -> O/CO timing arcs (patch 0040); checked against `[chipdb-sha256]`. Without 0040 the generator gives the nightly's sha256 (`release_regress.sh`, stage noop) |
| `ofx/chipdb-<device>.bin` (artix7 dies) | the same with nextpnr-xilinx-meta + `site_type_XADC.json` (`install/patches/nextpnr-xilinx-meta/`) | has the XADC bel; used by `ofx build` when the netlist has an XADC |
| `cal/chipdb-xc7a50t.bin` | the `ofx/` chipdb made with `--cell-timing install/patches/chipdb/cell-timing-xc7a50t.json` | LUT/FF timing measured against Vivado (xc7a35t-1); used by `ofx build` with `cell_timing = "auto"` (opt-in) for xc7a35t*-1 parts |
| `share/ofx/yosys-plugins/` | `xilinx_dsp_qor.so`, `xilinx_asyncreg.so`, `clkbufmap_gapfix.so` from yosys `3718f7f13` + 11 patches (`install/patches/yosys/`), `xilinx_dsp_init.so` from the unpatched `xilinx_dsp` + `install/patches/yosys-dsp-init/` (5 patches), built against the oss-cad-suite headers; `xilinx_dsp_qor.default-safe` / `xilinx_dsp_init.default-safe` hold the sha256 of the fixed qor / init plugin | loaded by `ofx build` (see "yosys: plugins, not a rebuilt binary") |
| `byteman` | FPGA-Research/byteman `24752871` | |
| `openFPGALoader` | trabucayre/openFPGALoader v1.2.0 + `--partial` (`install/patches/openfpgaloader/`) | |
| `yosys` (+ iverilog, sby, ...) | YosysHQ oss-cad-suite 2026-10-21 release | see "Why oss-cad-suite" |
| `ghdl` + yosys `ghdl` plugin (VHDL) | in the same oss-cad-suite release (`GHDL 7.0.0-dev (6.0.0.r546.g71b3e1ac7)`, `share/yosys/plugins/ghdl.so`) | needed only for VHDL sources (docs/ofx.md, VHDL); `--yosys source` installs no GHDL, so VHDL is unavailable there |

Every pin, with where it was taken from, is in `install/sources.toml`.

## Quickstart

Linux x86_64 with `bash git curl tar gzip` (Debian/Ubuntu: `sudo apt-get install git curl ca-certificates`).

```bash
git clone <this repository> open-dfx-xc7 && cd open-dfx-xc7
bash install/install.sh                          # dry run: prints every step
bash install/install.sh --run                    # installs into ~/.local/ofx, cache in ~/.cache/ofx
source ~/.local/ofx/env.sh
bash install/link_repo.sh --run                  # point this checkout's toolchain/ at the prefix
python3 flow/build_openxc7.py blinky --run       # a full bitstream
python3 flow/build_pr_native.py --design rv_ppa --rms xor andn --run   # partial reconfiguration
bash install/smoke_test.sh --run                 # end-to-end check of an installed prefix
```

Options (or the matching `OFX_*` environment variables):

| Option | Default | |
|---|---|---|
| `--prefix DIR` | `~/.local/ofx` | install location |
| `--cache DIR` | `~/.cache/ofx` | downloads, git sources, build trees, logs (`logs/<step>.log`) |
| `--devices "..."` | `xc7a50t` | chipdbs to generate (the board presets also need `xc7a100t`, `xc7s50`, `xc7z020`, `xc7a200t`) |
| `--all-devices` | | all 11 dies the openXC7 nightly ships |
| `--yosys oss-cad-suite\|source\|none` | `oss-cad-suite` | |
| `--jobs N` | 4 | parallel compile jobs |
| `--steps "..."` | all | any of `micromamba env sources nextpnr prjxray byteman openfpgaloader yosys chipdb envsh` |

The script is idempotent: each step records a stamp in `<prefix>/share/ofx/stamps/` and is skipped when its
inputs (pinned revision, patch series, lock file) are unchanged. Downloads are verified (sha256, or md5 for
conda packages from the lock), and every git checkout is checked against its pinned commit.

### How the build environment is made

The compilers and libraries come from conda-forge through micromamba, as in `docs/buildenv.md`: the micromamba
2.9.0 static binary (sha256-checked) creates `<prefix>/env` from `install/conda-linux-64.lock`, which is
`toolchain/buildenv/env-explicit.txt`, the environment every variant binary in this repository was built with
(GCC 14.4.0, Boost 1.81, Eigen 3.4.0, CMake 4.4.3, Python 3.12.15). The packages are downloaded with curl
(retried, md5-checked) and the environment is then created with `micromamba create --offline`. The python
packages that `fasm2frames`/`bit2fasm` need (PyYAML, simplejson, sortedcontainers, intervaltree, textX,
Arpeggio, at the versions in the openXC7 nightly) come from PyPI by URL and sha256
(`install/python-wheels.txt`).

### Using the prefix with this repository

The scripts in `flow/` look for their tools under `toolchain/` of the checkout, and the native flow looks for
its nextpnr variants under `build/nextpnr-build/<variant>/`. `install/link_repo.sh --run` creates those paths
as symbolic links into the prefix (`toolchain/openxc7`, `toolchain/oss-cad-suite`,
`toolchain/openxc7-BUILD-INFO.json`, `toolchain/byteman-build/byteman`, and
`build/nextpnr-build/{stock,router,router_nokeepout,pblock,replay,rtkeep,partpin,partpin2,partpin3,rkcrit,pp3hb28}/nextpnr-himbaechel`;
`pp3hb28` is the variant of `[dfx] timed = true`).
It never replaces an existing file or a link that points elsewhere.

### Why oss-cad-suite for yosys

- Every result in this repository was synthesized with exactly this binary (Yosys 0.70+186, git
  `3718f7f13`, from oss-cad-suite 20261021). Using the same release keeps the synthesized netlists
  byte-identical to the recorded builds; a yosys compiled here with another compiler is not guaranteed to
  give the same ABC results.
- The flow also uses other programs from the suite (iverilog for `flow/region2v.py` and `gl_sim.sh`, sby and
  the solvers for the region proofs, GHDL for VHDL).
- `--yosys source` builds yosys `3718f7f13` with CMake instead (experimental, see "What is untested"). It needs
  `bison >= 3.6` and `flex` on the host, because the conda lock does not have them. It does not apply the yosys
  patch series.

### yosys: plugins, not a rebuilt binary (ofx 0.1)

The three yosys drafts (`xilinx-dsp-pipeline`, `xilinx-asyncreg`, `clkbufmap-keep-buffer-inputs`) form
`install/patches/yosys/` (applied in that order to `3718f7f13` without a conflict). The installer builds them as
three plugins against the oss-cad-suite headers, with the prefix's conda g++ 14.4, into
`<prefix>/share/ofx/yosys-plugins/`: `xilinx_dsp_qor.so` (the patched `xilinx_dsp`, pass renamed, with the patched
pmgen matchers), `xilinx_asyncreg.so` (the new pass), `clkbufmap_gapfix.so` (the patched `clkbufmap`, pass
renamed).

At the synthesis correctness release `install/patches/yosys/` had 7 patches, TREE
`277985f1`: 0004 the dsp-init fix in the qor source, 0005 two guards on the `-pipeline` register move (no constant 1
leaf, no PREG packing into an inverted-clock DSP), 0006 the pre-adder is taken only when its AD register has no other
sink (it was removed under a register that still needed it: undriven B input, wrong product), 0007 an absorbed register
must capture on the DSP's edge (`IS_CLK_INVERTED`). Later: 0008 (2026-11-23) puts the two-register A / B cascade under
`-pipeline-cascade`; 0009 (release 0056) moves a register behind a fabric adder tree under `-pipeline` only when the
tree is one adder (deeper trees need `-pipeline-deep-move`, `[build] dsp_pipeline_deep_move`), TREE `44062737`; 0010
(2026-12-16) takes an `$add` / `$sub` into the DSP48E1 (and DSP48A1) pre-adder only when its result cannot wrap in its
own width as the multiplier sees it (the pre-adder computes the full sum: a wrapping cell gave a wrong product), TREE
`1fb6f1c9`, also as `yosys-dsp-init/0004`. 0011 (2026-12-16, upstream f54dd47ef + 43aa232c0, line-neutral) connects the pre-adder to its own inputs so the register fold moves A / D once and leaves the init of absorbed input registers alone (only M / P bits are retired), TREE `5890ae00`, also as `yosys-dsp-init/0005`; it changes the netlist of designs whose absorbed input registers also stay in the fabric (fewer FFs after merging). The default path's `xilinx_dsp_init.so` (stock `xilinx_dsp` +
`install/patches/yosys-dsp-init/`, compiled as `xilinx_dsp.cc` so its names equal the stock pass's) gets the same two
fixes as `yosys-dsp-init/0002` (pre-adder) and `0003` (clock edge), and the wrap guard as `0004`. Neither touches `xilinx_dsp.cc` (0001's edits there
are line-neutral), and the `xilinx_dsp_cascade.pmg` edit keeps its index-time `select` line, so no `NEW_ID` line of
the generated matchers moves (checked on the generated `_pm.h` files). install.sh writes
`xilinx_dsp_qor.default-safe` and `xilinx_dsp_init.default-safe` next to the plugins, each starting with the sha256
of its plugin file (also on a cached install step, from the plugins the stamp vouches for). `ofx build` refuses
`dsp_pipeline = true` unless `xilinx_dsp_qor.so` matches its marker, and prints a WARNING line when the default
path's `xilinx_dsp_init.so` has no marker (an install before the fixes) or does not match it.

Why plugins and not a yosys built from source with the patches:

- The plugins leave the yosys binary identical to the one every recorded result was made with, so every flow
  script that does not load them gives the same netlist as before. A source build is another binary (another
  compiler) and would have to be shown equivalent on every recorded design; its JSON already differs textually,
  e.g. in every `src` attribute that names its share directory
  (`build/yosys-build/yosys-dspqor/share/abc9_model.v:...` in `build/qor/dsp/yfull/*.json`). It would also need
  bison/flex on the host.
- The flow needs oss-cad-suite anyway (GHDL, iverilog, sby).
- A plugin pass is only used when a script asks for it, so the drafts stay opt-in per flow: `ofx build` loads them
  (docs/ofx.md, release defaults), nothing else does.
- Checked: the installed `xilinx_dsp_qor.so` (conda g++ 14.4) gives yosys JSON byte-identical to the recorded
  plugin builds (host g++ 15.2) with `-pipeline` on rv_mul, rv_big, fir and rv_soc
  (`build/rel01_plugin_eq/summary.json`), and the installed `xilinx_asyncreg.so` gives JSON byte-identical to the
  recorded xdc2 builds of x_async_rtl, x_async_xdc and x_async_none (`build/rel01_plugin_eq/async/`). Finding 8 of
  docs/qor-vivado.md showed the plugin and the in-tree build give the same cells and DSP register settings.
- Cost: the plugins depend on the exact oss-cad-suite release (pinned by sha256), and `synth_xilinx -dsp_pipeline`
  itself does not exist; ofx runs `synth_xilinx` in parts around the plugin passes (`ofx/defaults.py`).

## The nextpnr patch series

`install/patches/nextpnr/` is generated from `docs/drafts/` by `install/gen_patch_series.sh` (which commits each
draft on a temporary worktree and runs `git format-patch`; the drafts themselves are unchanged). Where a draft was
made on another base and does not apply to the stack, the generator takes the rebased copy in
`install/patches/rebased/` instead (the resolution is described below); commit messages for drafts without a header
are in `install/patches/messages/`.

| # | Patch | From draft |
|---|---|---|
| 0001 | xilinx: read pblocks from the XDC | `nextpnr-pblock-xdc.patch` |
| 0002 | router2: hold the routes inside a region to it | `nextpnr-router-region.patch` |
| 0003 | xilinx: a pblock member on its own pblock's bel is not new in a closed tile | `nextpnr-pblock-replay.patch` |
| 0004 | xilinx: no LUT route-through in a routing-contained pblock for a net that leaves it | `nextpnr-pblock-routethru.patch` |
| 0005 | router2, xilinx: partition pins for routing regions | `nextpnr-partition-pins.patch` |
| 0006 | xilinx: do not pair a flipflop with a LUT or CARRY4 of another pblock | `nextpnr-pblock-lutff.patch` |
| 0007 | xilinx: pack shared carry S sources the same way whatever else is in the netlist | `nextpnr-carry-replay-order.patch` |
| 0008 | xilinx: route a greybox build's static side to given partition pins | `nextpnr-partition-pins-route.patch` |
| 0009 | xilinx: write DSP48E1 MASK[47:0] and AREG/BREG=1 like Vivado | `nextpnr-dsp-mask-areg.patch` |
| 0010 | xilinx: disconnect constant-tied ISERDESE2 dedicated pins | `nextpnr-iserdes-const-pins.patch` |
| 0011 | xilinx: keep a MUXF7 that also feeds fabric in its MUXF8 tree | `nextpnr-muxf7-mixed-loads.patch` |
| 0012 | xilinx: keep the pre-router partition-pin routes off other cells' pin-feed wires | `nextpnr-partition-pins-pinfeed.patch` |
| 0013 | xilinx, timing: read the XDC timing commands Vivado designs use | `nextpnr-xdc-timing.patch` (rebased) |
| 0014 | xilinx, timing: ASYNC_REG, I/O delays, IOB, path exceptions, uncertainty | `nextpnr-xdc2-constraints.patch` |
| 0015 | xilinx: time DSP48E1, ICAPE2 and RAMB36E1 pins (-o hardblock-timing) | `nextpnr-hardblock-timing.patch` (rebased) |
| 0016 | xilinx: gen: --cell-timing FILE for measured LUT and FF timing | `nextpnr-cell-timing-cal.patch` |
| 0017 | xilinx: place a DSP48E1 cascade along the chipdb wires (-o dsp-cascade-place) | `nextpnr-dsp-cascade-place.patch` (rebased) |
| 0018 | router2: --router2-region-keep-out-crit C | `nextpnr-router-keepout-crit.patch` (rebased) |
| 0019 | placer: opt-in placement options for the static placer and placer1 | `nextpnr-placer-tuning.patch` (rebased) |
| 0020 | xilinx: take IOSTANDARD/DRIVE/SLEW/DIFF_TERM from the IO buffer | `nextpnr-io-buffer-params.patch` |
| 0021 | xilinx: tie MMCME2_BASE/PLLE2_BASE inputs like the library cells | `nextpnr-mmcm-base-ties.patch` |
| 0022 | xilinx: keep BUFHCE loads in its clock region and route it on clock wires | `nextpnr-bufh-region.patch` |
| 0023 | xilinx: write DIFF_TERM for an LVDS_25 input | `nextpnr-diff-term.patch` (rebased) |
| 0024 | xilinx: write the ICAPE2 and DNA_PORT enable bits | `nextpnr-cfg-in-use.patch` |
| 0025 | xilinx: program unused MMCM/PLL outputs as Vivado does | `nextpnr-clkout-unused.patch` |
| 0026 | xilinx: FIFO18E1 and FIFO36E1 | `nextpnr-fifo.patch` |
| 0027 | xilinx: XADC | `nextpnr-xadc.patch` |
| 0028 | xilinx: partition-pin pre-route: FAN and CTRL wires are on the direct approach to a CE or SR pin (fixes dfxpp_a50, after 0.1) | `nextpnr-partition-pins-ce-sr.patch` |
| 0029 | timing_log: skip a cross-clock Fmax line when neither clock has an Fmax (crash with latches, after 0.1) | `nextpnr-timing-log-xclock.patch` |
| 0030 | xilinx: LDCE and LDPE latches (after 0.1) | `nextpnr-latch.patch` |
| 0031 | xilinx: -o carry-di-bypass, carry DI through the slice X pin (opt-in in nextpnr; on in ofx, after 0.1) | `nextpnr-carry-di-bypass.patch` (the carry part of `nextpnr-packing-dpl.patch`) |
| 0032 | xilinx: a LUT-RAM or SRL only in slice 0 of a CLBLM tile (regression flow/slicem_check.sh, after 0.1) | `nextpnr-slicem-slice0.patch` |
| 0033 | placer: calibrated delay model and anchored start for the static placer | `nextpnr-combo-stack.patch` layer 1 (`nextpnr-placer-delay-cal.patch`) |
| 0034 | placer: per-group target density, RAM assignment | `nextpnr-combo-stack.patch` layer 2 (`nextpnr-placer-density.patch` without its dpl hunk) |
| 0035 | xilinx: -o lut-a6-perm and -o lut6-first | `nextpnr-combo-stack.patch` layer 3 (`nextpnr-lut-a6-perm.patch`) |
| 0036 | xilinx: -o sa-refine, timing-driven annealing after legalisation | `nextpnr-combo-stack.patch` layer 4 (`nextpnr-placer-sa-refine.patch`) |
| 0037 | xilinx: gen --route-timing FILE, additive pip delays per wire class | `nextpnr-route-timing-cal.patch` |
| 0038 | xilinx: gen --lut-a6-perm and --lut-pin-delay | `nextpnr-lut-a6-perm-gen.patch` |
| 0039 | placer_static: place clusters pinned in part by -o preplaced (static placer with partition pins) | `nextpnr-static-preplaced.patch` |
| 0040 | xilinx: gen imports the CARRY4 DI -> O/CO timing arcs (every generated chipdb changes) | `nextpnr-carry-di-arcs.patch` |
| 0041 | xilinx: A6 permutation pip closed in routing-contained pblocks (DFX anchor flow with -o lut-a6-perm) | `nextpnr-a6perm-pblock.patch` |
| 0042 | xilinx: timing: clocks on pins, redefined clocks, forwarded clocks, Vivado names, port exceptions (XDC forms that were ignored or mis-timed; no chipdb change) | `nextpnr-xdc5-constraints.patch` |
| 0043 | xilinx: timing: cells with an inverted clock launch and capture on the falling edge (flip-flops, LUT RAM / SRL write clock, block RAM, DSP48E1; an INV on a flip-flop's clock is folded into the register; no chipdb change) | `nextpnr-negedge-ff-timing.patch` |
| 0044 | xilinx: sa-refine critical-cell re-placement (`crp=ROUNDS`; off unless the key is given; `ofx` turns it on with `crit_replace`, docs/ofx.md; no chipdb change) | the crp part of `nextpnr-carry-macro.patch` (without its global-placer `hifo-pull` and the crp diagnostics / chain / group modes) |
| 0045 | xilinx: timer calibration against Vivado: routed delay of LUT inputs after fixup_routing (SDF and post-route reports), `-o system-jitter=NS` (default 0.050 = Vivado's default system jitter, 35 ps clock uncertainty), `-o arc-dump=FILE`, generator site-pip class `SITE_CARRY` and `--lut-pin-delay` down to -20. With it the TUNED chipdb's inputs change (cal2: `route-timing-xc7a50t.json`, `lut-pin-delay-xc7a50t.txt`, new `cell-timing-tuned-xc7a50t.json`); stock, ofx and cal chipdbs are byte-identical to before | `nextpnr-timer-cal2.patch` |
| 0046 | xilinx: critical-bel repair after placement (`-o crit-bel-repair[=THR[,RULES[,RADIUS]]]`, default 0,7,6; off unless given; `ofx` turns it on with `crit_bel_repair`, only together with `crit_replace`, docs/ofx.md). After sa-refine / crp and before lut6-first, cells with setup slack below THR on the placement estimate leave the secondary positions of a slice (a LUT off the 5LUT and off a physical LUT shared with another cluster, a flip-flop off the x5FF), by moving to the primary bel, swapping halves or moving the less critical cell up to RADIUS tiles; the rules then stay part of the tile's validity. Pblock members, fixed, pseudo, LUT RAM / SRL cells do not move; nothing runs with `-o preplaced` / `-o prerouted`; no chipdb change | the post-placement repair of `nextpnr-lut-pairing.patch` (`lut-pair-crit=0,39`), without its pre-placement rules, relative threshold, slice-fill and sa-refine xMUX parts () |
| 0047 | router2: post-route critical re-route (`--router2-opt critReroute=ROUNDS`, off unless given; `ofx` turns it on with `crit_reroute`, docs/ofx.md; new general option `--router2-opt KEY=VALUE` sets any router2 setting). Once routing is legal, per round the worst 5 % of the timed sink pins (at most 400) are ripped up one at a time and routed again for minimum delay over free wires or the net's own tree; a re-route is kept only when its estimated delay drops by more than `critRerouteKeepGain` (default 0), nothing else moves, and the whole pass is undone if the worst slack ends worse. Deterministic bounds: search box of source / sink + 3 tiles widened to the old route, exact A* lower bound from a 256-wire backward search, 3 M search steps per pass; with `critRerouteNoSplit` (default on) a 6LUT output never newly leaves through both its pins. Clock, constant, pre-routed, region-contained and partition-pin arcs are never re-routed. xilinx: `-o reroute-outmux-delay=PS` (default 40), the extra delay the pass charges the xOUTMUX.O6 exit; no chipdb change | `nextpnr-router-reroute.patch` (bounded form) with the keep threshold added and the `outmuxMain` experiment removed |
| 0048 | placer_static: the Ooura FFT tables are built once, on one thread, at the end of `prepare_density_bins`, before `update_gradients` runs `run_fft` for the cell groups in parallel; before, the first transform built them lazily and stored `ip[0]` / `ip[1]` before filling them, so a group could transform with a partly written table and the placement could differ between runs (about 1 % of hft_tick runs under load; ThreadSanitizer: races only in oourafft before, none after). A run that did not hit the race is unchanged; no chipdb change | `nextpnr-placer-static-fft-init.patch` |
| 0049 | xilinx: `-o sa-refine` keys `time` (default 900 s) and `crptime` (default 300 s) no longer stop the annealing / the critical-cell re-placement: past the old value one warning line is logged and the run goes on, so a result no longer depends on the machine's speed or load. Both loops stay bounded by counts (`temps` and the cooling / quiet-temperature stops; `crp` rounds x `crpn` cells); the keys still parse. Runs that never reached a limit (every measured one: SA at most 260 s, crp at most 145 s in 2082 bench logs) are unchanged; no chipdb change | review finding M1 (build/review_dfxrr2/REPORT.md) |
| 0050 | xilinx: opt-in hold model and hold fix, all off unless given (`ofx` turns the first two on with `hold_fix`, docs/ofx.md). `-o hold-model[=FILE]`: hold timed as Vivado's fast-corner check on one BUFG of the xc7a50t die (xc7a35t is the same die): a fitted lower bound of each data route per sink class, the clock skew between clock regions per capture kind, Vivado's hold times, every startpoint within 4 cells; a check it cannot bound (another die, a non-BUFG or second clock net, an input-port path) is reported as a violation ("hold not modelled for ...") and never fixed. `-o hold-fix` under the model: a routing detour or a LUT1 feed-through on the short path's arc with the most setup slack (none that would come within 50 ps of the WNS); no fix in partitioned builds; closing lines with the setup WNS before / after and the verdict `Hold-fix verdict: N hold violation(s) remain.`; N > 0 fails the run (`Hold/min time violation: N remain after hold-fix`, a warning with `--timing-allow-fail`), also without the model. `-o hold-report=FILE[,MARGIN]`, two more `-o arc-dump` columns: diagnostics. With the options off placement, routing, FASM and reports are 0049's; no chipdb change | branch `hold` of build/hold/nextpnr (f51d3093..c8aed31b) squashed |
| 0051 | xilinx: hold model refit, still opt-in (nothing changes without `-o hold-model`; `ofx` `hold_fix` as for 0050). Built-in table recalibrated on faithful imports of fixed and release bench builds: clock skew within one slice / tile / clock column, a per-region clock-leaf bound for the measured clock buffer (any other clock buffer keeps the 0050 table), route lower bound refitted with a long-arc line and a DSP class, hold values per FF D source, BRAM write mode (WRITE_FIRST / NO_CHANGE data-in 308 ps), DSP A / B; RAMB36 ADDRARDADDRU14 timed as its partner half. Guard band `-o hold-guard=PS` (default 20): under the model a hold check fails below that slack and `-o hold-fix` pads to it (0 = below zero slack). `-o hold-report` explain lines (X S / T / H) and a `# guard` line; `-o hold-eval=PARAMS,OUT[;...]` (diagnostic, restores the installed model). With the options off placement, routing, FASM and reports are 0050's; no chipdb change | branch `holdres` of build/holdres/nextpnr (c8aed31b..8d992b8d) and branch `rel51-dev` of build/rel51/nextpnr (425b1a15) squashed |
| 0052 | router2: experimental, not adopted (faithful imports: +0.44 %, t 1.51, rv_big -0.12 %, 18 pairs): opt-in additions to the critical re-route of 0047, all off unless given and with no `ofx` key. `--router2-opt critRerouteMulti=1`: users with several physical sink arcs (RAMB36 U / L address halves) are re-routed too, one arc at a time. `--router2-opt critRerouteExitSwap=N` (`critRerouteExitWindow`, default 0.5 ns; `critRerouteExitGain`, default 0): after the rounds, up to N nets whose 6LUT output leaves the slice only through the xMUX pin and whose worst sink is within the window of the WNS are routed again with that exit forbidden, kept only if their worst sink slack in the pass's model improves, else restored. xilinx `-o reroute-casc-delay=PS` (default 0): the pass's model adds PS per BRAM address cascade hop. With the options off routing and FASM are 0051's; no chipdb change | branch `rgap` of build/rgap/nextpnr, commit bb53ee83 |
| 0053 | xilinx: hold fix fallback, still opt-in (only under `-o hold-model -o hold-fix`; `ofx` `hold_fix` as for 0050). When the detour aimed at the guard band does not reach it or cannot be bound, walks aimed between zero model slack and the guard are tried; the first that binds is kept, a guard-reaching one (at most 20 ps past the target) before one that reaches zero slack (at least 10 ps added); otherwise the first walk stays bound as in 0051. A LUT-RAM pin keeps such a detour as its fix (no buffer is made into one); other pins still get a feed-through buffer first. New log lines for short detours kept; `HOLDFIX_VERBOSE` logs each decision. With the options off placement, routing, FASM and reports are 0052's; no chipdb change | branch `holdz` of build/holdz/nextpnr (606f76e8..69bdf404 on 6acdf84b) squashed |
| 0054 | xilinx: hold fix, opt-in bounded exact detour search `-o hold-fix-search[=N]` (acts only under `-o hold-model -o hold-fix`; `ofx` `hold_fix` passes it when the install's nextpnr has it). When the 0053 walk aimed at the guard band does not reach it or cannot be bound, a depth-first search over free wires only (loop-free) from the old branch point or one of its ancestors to the sink pin, pruned by a free-wire distance bound, N expansions per window (default 20000); windows: guard target + 20 ps, zero-slack target, then up to the 0053 setup guard's room (capped at guard target + 500 ps). The wires up to 3 pips above the sink pin may be used (the 0053 input-mux filter judged by the CLB tile and barred the pin's own entry). RAMB36 address halves: a half's detour stays only if the other half takes one too, else a buffer. A closing table of the violations left (log only). With the option off placement, routing, FASM and reports are 0053's; no chipdb change | branch `holdx` of build/holdz/nextpnr (e6e2184a..a966680c on 8eb6a748) squashed |
| 0055 | xilinx: a flip-flop CE / SR pin tied to a constant that no route can reach (behind locked anchor routing of a DFX build) is left unconnected instead of failing the route. Changes only such builds | dfxfix54 2f898b2 |
| 0056 | placer_heap: no control-set slots are made for a tile whose flip-flop bels are all locked (a DFX static placement that fills every flip-flop of a tile crashed HeAP). Changes only such builds | dfxfix54 042f4e9 |
| 0057 | xilinx: hold verdict rule (fail below 0 model slack, below the guard band on ICAPE2 pins; `-o hold-strict` fails below the band everywhere), `-o hold-warn` (the model and the fix run after routing; what is left is a warning, hold never fails the run), SRL / LUT-RAM reads at a constant address as clocked starts, clock-buffer insertion table for crossings between buffers of one pad. All under `-o hold-model`; `ofx` `hold_fix` (default "warn" on xc7a35t-1 / xc7a50t-1) passes them, docs/ofx.md | batch55r c1bc51d4..df55938a (6 commits) squashed |
| 0058 | xilinx: clock-crossing checks (another buffer path counts as another buffer type, I/O-logic input registers launch from their clock, crossings the design declares asynchronous are listed and never failed, a default-on warning for register paths between a clock and one derived from it through an MMCM / PLL or through plain buffers of one source), XDC reader query forms (`get_clocks -of [get_nets]`, attribute `-filter`, `get_pins -of_objects`, nested queries, `-quiet`), the hold model exempts declared-asynchronous startpoints | batch55r 6af32169..8f63a23d (15 commits) squashed |
| 0059 | xilinx: hold fix: a pass that makes a passing clock fail, a failing one lose more than 20 ps, or the setup WNS over all paths fall below 0 or by more than 20 ps is undone (and the fix stops); buffers for a sink inside a pblock go inside it or nowhere; `-o hold-fix-budget=S`; buffer counts and serial names; a closing summary line | batch55r 2d8c2180..955dc8d1 (5 commits) squashed |
| 0060 | timing: the hold relationship of two related clocks from the setup edge pair alone where one period divides the other; xilinx: `set_multicycle_path -setup N` without `-hold N-1` is warned about and its clock pairs say NOT SIGNED OFF | batch55r 58039023 + 82cc18f2 squashed |
| 0061 | xilinx: hold fix: undo by target. A pass that breaks the setup rule of 0059 first gives back only its fixes on the setup paths that lost and runs again without them (at most 6 times); when no fix of the pass sits on a lost path, or the reruns are used up, the whole pass is undone as in 0059. Every endpoint left below the guard band is logged with its leave reason; the summary counts the fixes taken out by target; `-o hold-left-report` (diagnostic). Builds whose hold fix undoes no pass are unchanged (FASM identical on the 25 bench-v2 builds) | branch undotgt 69d08edd |
| 0062 | router2: opt-in own-branch pass after the critical re-route, `--router2-opt critBranch=N` (off unless given; no `ofx` key): for the N worst connections a route over wires of non-critical connections is taken when it beats the best legal route and every ripped connection routes again with its slack kept; bounded, deterministic, restored unless the worst slack improves; once per flow. When it kept changes and a hold-fix pass breaks the setup rule, the routing of before the pass is put back and the whole hold fix runs again before any target undo (that rerun is the fix of a build without the option). The take-back acts only then; otherwise the option changes the routing the hold fix starts from and the hold result can differ either way (hft_tick s2: 31 endpoints below 0 on, 28 off). Each router2 run clears the pre-pass copy of an earlier run. Without the option FASM identical to 0061 | branches critbranch / critbranch-ut (6 commits) + the take-back order change + the copy clearing, squashed () |
| 0063 | xilinx: hold fix: opt-in `-o hold-undo-fallback[=PS]` (acts only under `-o hold-model -o hold-fix`; off unless given; passed by `ofx` with `route_bundle`). Where the setup rule of 0059 would undo a pass whole (undo by target of 0061 found none of its fixes on the path that lost, or used its reruns), the pass is kept when its setup loss against the start of the fix is within PS: by default the larger of 50 ps and 0.5 % of the clock's achieved period at the start of the fix; none for a clock that met its constraint or an all-paths WNS that was >= 0. Above it, the half of the pass's fixes nearest the path that lost is taken back and the pass runs again, until the loss is within the rule or the tolerance (at most 24 rounds, then the whole-pass undo); every step and every exit is logged and named in the summary. In every build, with or without the option, the verdict line names the endpoints the closing analysis leaves below 0 hold slack and the worst of them (`N hold violation(s) counted; M endpoint(s) left below 0 hold slack (the worst X ps)`) instead of `0 hold violation(s) remain.`; log text only. Without the option FASM identical to 0062 (bench-v2 seed 1, five designs) | branches holdundo f82a4ece c7b83ba1 + holdundo2 70d19b51, squashed |
| 0064 | placer static: opt-in timing-driven global placement `--placer-static-tdgp W[:key=value...]` (off unless given; `ofx` passes it with `blk=1` in its placer member, switch `tdgp_member` in ofx/defaults.py; docs/ofx.md). The global placement minimises wirelength + lambda * a soft worst path delay on the placer's delay estimate: every driver-to-sink arc is pulled together with W times its share of the near-critical endpoints (`TimingAnalyser::endpoint_flow`; each endpoint with its worst slack over the clock pairs timed with a known requirement), `lord=1` legalises the cells with the largest share first. Measured setting `64:te=200:tau=100:cap=256:lord=1` (with 0065's two options and `-o hold-undo-fallback`): Vivado timer, faithful full imports, 15 runs: +2.5 % mean (t 3.1; rv_soc +4.5, rv_big +3.7, rv_mul +3.7, bram +0.3, hft_tick +0.2 %), router time about 1.5x. Without the option FASM identical to 0063 | branch gpt 334c75ed without the measurement aids of 54e64f3e, plus the endpoint-flow treatment of the other timed clock pairs, as commit 538f8d87 on d17054d4 |
| 0065 | xilinx: two opt-in legality checks (off unless given; `ofx` passes both in its placer member, switch `tdgp_member` in ofx/defaults.py). `-o lane-x-o5carry-check`: no flip-flop fed through the X bypass pin in a slice position (or the next position of its CARRY4) whose 6LUT and 5LUT both have 5 inputs and whose 5LUT feeds the carry DI (empirical: Vivado's import refused 7 of 7 such slices, took 769 of 769 without the X use). `-o hold-we-group` (only under `-o hold-model -o hold-fix`): a hold buffer on a block RAM write-enable pin takes every pin of that WE group on the net. Without the options FASM identical to 0064 | branch gpfix 67011435, as commit f36caef5 |
| 0066 | router2: two opt-in passes after the first legal routing (off unless their keys are given; passed by `ofx` with `route_bundle`; docs/ofx.md). `--router2-opt tdNeg=N`: up to N timing-driven negotiation rounds that rip up the connections near the worst setup slack and route them again weighted by their routed criticality, keeping the best routing seen. `--router2-opt pinRoute=ROUNDS`: LUT pin re-choice, the inputs of LUT sites in the critical band are routed again through the permutation pips so pin and route are chosen together, a round kept only when the timing improves; `pinRouteHold=PS` puts a site back when a faster input would fall below PS of model hold slack, otherwise the pass relies on the hold fix. Both share a deterministic work budget (`postWork`, `postIterK`, `postFloor`, `postShare`). Measured setting `-o hold-undo-fallback=0 --router2-opt postWork=1.2 --router2-opt postIterK=0.8 --router2-opt postFloor=450000 --router2-opt pinRouteHold=20 --router2-opt tdNeg=6 --router2-opt pinRoute=12`: Vivado timer, faithful full imports, 15 runs: +2.5 % mean (t 3.7; bram +2.7, rv_soc +0.0, rv_mul +5.1, rv_big +3.4, hft_tick +1.4 %), no failing hold endpoint, router time about 1.3x. Without the keys FASM identical to 0065 | branches tdneg 6006997e and pinroute fd884f18 combined as rcomb e99bede4, without its critical rip-up pass and measurement aids, as commit d7270f8b on f36caef5 |
| 0067 | xilinx: hold fix: opt-in `-o hold-shared-pin` (acts only under `-o hold-model -o hold-fix`; off unless given; passed by `ofx` with the hold fix, no `ofx` key of its own; docs/ofx.md). Hold targets of one net whose sinks end on one physical pin (the write-address pins of the LUT-RAMs of one slice) take one detour per pass, sized for the largest deficit among them and bounded by the least setup budget, and the setup guard of such a target uses the least setup slack of every timed sink on that pin; without it each sink took its own detour on top of the earlier ones, which cost setup and was then taken back by undo by target. Vivado timer, faithful full imports, two builds with the 0064-0065 setting: rv_big seed 8 from 8 failing hold endpoints (WHS -0.089 ns) to 0 (+0.093), Fmax 141.12 MHz unchanged; hft_tick seed 9 Fmax 106.92 -> 114.01 MHz, WHS +0.058 ns both. Without the option FASM identical to 0066 | branch holdm 818a8e1c (on f36caef5), as commit 33ec0c32 on d7270f8b |
| 0068 | xilinx: opt-in `-o di2-timed-early` (off unless given; no `ofx` key; docs/ofx.md): the LUT-RAM / SRL data input DI2 is timed as DI1 (setup and hold 100 ps) from placement on, so placement, routing and the passes after them see it; without it only the final analysis after routing times DI2, under `-o hold-model`. Report-only `-o lutram-di-dump=FILE`: FILE.place / FILE.route list the slack of every connected DI1 / DI2 after placement / after routing and the hold fix. A timing-correctness option, no Fmax claim: Vivado timer, faithful full imports, 24 pairs (rv_soc, rv_mul, rv_big, seeds 31-38, with the 0063-0067 settings): +0.79 % mean (sd 6.1, t 0.63), no failing hold endpoint in any of the 48 builds. Without the option FASM identical to 0067 | as commit baf5773f on 33ec0c32 |
| 0069 | xilinx: `-o o5-exit=MODE[,PS[,FRAC]]` (off unless given; `ofx` passes `-o o5-exit=strict` by default with the release placer stack, `[build] o5_exit`, when the install has 0069, 0071, 0072 and 0075; docs/ofx.md): a LUT input fed from a 5LUT (O5) or an x5FF leaves the driving slice through an AMUX..DMUX pin, which Vivado's timer makes about 190 ps slower; the option charges PS (default 190) on such arcs as a setup-only term (the hold model, and the timer's minimum delay without `-o hold-model`, use the delay without it). `report`: the charge only in a final report; `soft`: charged in placement timing, the sa-refine arc model and the routed delays; `hard`: soft, and from before legalisation the FRAC (default 0.3) most critical cells that drive a LUT input may not sit on a 5LUT / x5FF (a slice validity rule); `strict`: the rule for all such cells. Measured `hard` with the 0063-0067 settings, Vivado timer, faithful full imports: or1200 seeds 31-36 +6.22 % mean (sd 5.11, t 2.98; one seed -2.55 %); rv_soc / rv_mul / rv_big seeds 31-34 +1.66 % (se 1.01), no harm shown and no gain claimed there; no failing hold endpoint. Measured `strict` (the `ofx` default) with the 0063-0067 settings, Vivado timer, faithful full imports, 11 designs x 3 seeds: +4.72 % pooled (sd 5.06, t 5.35, 26 of 33 up), gains on 7 designs (+5.3 to +10.2 % per design), flat on rv_mul, rv_big, bram, hft_tick (-0.33 to +0.18 %), single builds -4.8 to +13.9 %; failing-hold imports 0 against 2 without it; not measured without the 0063-0067 settings, on DFX builds or near full LUT / flip-flop use (patch 0075 adds a capacity guard for strict). Without the option FASM identical to 0068 | as commit a2e09c06 on baf5773f |
| 0070 | router2: opt-in xMUX exit avoidance (off unless the keys are given; no `ofx` key; docs/ofx.md). `--router2-opt xmuxAvoid=PS`: the AMUX..DMUX exit of a LUT-driven net with LUT sinks costs PS times the worst criticality of those sinks in the router's search. `--router2-opt xmuxStrip=N`: after routing, up to N such nets that use the exit and whose LUT sinks are within `xmuxStripWindow` (1.0 ns) of the worst slack (with `xmuxSlew`, 186 ps, charged per LUT sink) are routed again from the direct pin only, kept when their worst sink slack in that model improves. Measured `xmuxStrip=200 xmuxAvoid=186` on top of `-o o5-exit=hard` and the 0063-0067 settings, Vivado timer, faithful full imports: or1200 +2.36 % mean over 18 seeds (sd 2.41, t 4.16), but rv_soc / rv_mul / rv_big seeds 31-34 -1.90 % mean (sd 4.00): it helps or1200 and costs the rv designs, not recommended in general. A warning when `critBranch` (0062) and `xmuxStrip` are both on. Without the keys FASM identical to 0069 | as commit 15f0d048 on a2e09c06 |
| 0071 | xilinx: `-o o5-exit=hard` / `strict` (0069): the cells under the slice rule are kept by name and indexed again after every renumbering of the cells. The hold fix numbers a spliced buffer first, which moved every older cell's mark onto another cell for the rest of the fix, and the hold fix's source-slice exit test read those marks. Without `hard` / `strict` FASM identical to 0070; with `-o o5-exit=hard` FASM identical to 0070 on all 13 runs checked (or1200 seeds 31-34 with and without the 0070 keys, bram seeds 1-3, rv_soc seed 2, rv_mul seed 3): the fix changed the reason the hold fix gives for an endpoint it cannot repair, not a result | as commit 8b60098f on 15f0d048 |
| 0072 | timing: `-o o5-exit` (0069): the setup-only charge stays out of the minimum (early) latency of a clock whose source path, or a forwarded clock's path, passes a charged LUT input; before, it was added to the minimum and the maximum, which made the I/O checks that use the early latency optimistic by the charge: output hold and input setup of that clock's own domain, input hold and output setup against a forwarded clock. Register-to-register timing is unchanged. Without `-o o5-exit` FASM identical to 0071. Shown on a four-cell test design (gated clock with I/O delays): output hold slack 10605 -> 10415 ps, the value without the option; no benchmark design has such a clock | as commit be5d5e4b on 8b60098f |
| 0073 | router2: the `xmuxStrip` pass (0070) runs before the `critBranch` own-branch pass (0062), so a hold fix that takes the own-branch pass back returns the routing after the strip pass instead of dropping the strip changes as well; the warning for both keys together is gone (under `--Werror` it failed every such run). Without `xmuxAvoid` an own-branch move can still route a stripped net back through the xMUX pin. Changes only runs with both keys: rv_soc and or1200 seed 31 with both, FASM unchanged (no take-back in either) | as commit 2718f9e7 on be5d5e4b |
| 0074 | xilinx: `-o crit-bel-repair` (0046; on in the `ofx` release stack with `crit_replace`): the critical marks of its slice rule are kept by name and indexed again after every renumbering of the cells, as 0071 does for `o5-exit`; before, once the hold fix had spliced a buffer, 25-60 % of the marked cells had lost their mark to another cell and the hold fix's source-slice exit test read the wrong marks. Without the option FASM identical to 0073. With it (release placer stack, nextpnr's timer, 14 runs: or1200 seeds 31-36, rv_soc 31-34, vexriscv 21-24): 13 FASM identical; rv_soc seed 34 places one more hold buffer (an arc the wrong marks had left unbuffered), Fmax 157.13 MHz in both, no hold endpoint below 0 in either. No gain claimed | as commit 7388f117 on 2718f9e7 |
| 0075 | xilinx: `-o o5-exit=strict` (0069) capacity guard, `-o o5-exit-guard=FRAC[,PROBES]` or `off` (default 0.8,20; acts only in mode strict; the `ofx` default `strict` needs it). Before placement the slices (marked flip-flops: the 4 xFF positions of a slice, per control set) and LUT sites the strict rule needs are counted for the device and every pblock; above FRAC the rule is kept only for the most critical cells that fit (the ranking of mode hard), one log line. A logic legalisation that still stalls (no legal position after PROBES tries per grid position at the full radius, one cell legalised more than 250 x PROBES times, more than 1250 x PROBES tries per queued cell, or the legaliser's iteration limit) is undone and restarts in mode hard, then soft. Without strict, or with strict below the guard, FASM identical to 0074 (rv_soc seed 31, or1200 seed 31, epfl_mult seed 1, bgm seed 1). Synthetic xc7a50t designs: 36000 flip-flops feeding LUTs (110 % of the slices under the rule) placed and routed, no hold violation (before: no result after 30+ min); LUT-heavy designs at 89-98 % of the LUT sites that ended in "Unable to find legal placement" now place. Where the guard keeps the rule for part of the cells the result can be slower than mode hard (one seed: or1200 with the guard lowered to 0.05, 65.87 against 72.38 MHz); no suite design comes near 80 % | as commit f4595cc4 on 7388f117 |
| 0076 | xilinx: hold fix: opt-in `-o hold-converge=1` (acts only under `-o hold-model -o hold-fix`; off unless given; passed by `ofx` with `route_bundle`; docs/ofx.md). The fix runs until nothing is left below 0 model slack or no pass gains: the re-route after a pass rips up only the wires a moved sink left and runs no post-route pass (a failed re-route is restored and the pass runs again without its buffers), every startpoint of the model's cone below the guard band gets a target on its own path, fixes the hold-undo bisect takes back are held out and retried with a wider detour / buffer search (phase 1), and what is still below 0 is fixed with no per-endpoint setup guard (phase 2; a pass is undone above `-o hold-converge-cost=PS`, default 100, or when a met clock would miss). `-o hold-lutram`, `-o hold-bypass`, `-o hold-share`; every buffer goes only into tiles evaluated again and found legal. In every build under `-o hold-model` (log text only): a closing line `Hold-fix result: violations before N, fixed F, remaining R, setup cost C ps` or the warning `HOLD NOT CLOSED: ...`, the verdict line ends `; remaining R` (endpoints below 0 plus checks the model cannot bound, worst launch domain per endpoint), a partitioned build says `HOLD FIX NOT RUN`. Without the option FASM identical to 0075 (rv_soc seed 31, epfl_mult seed 1) | branch holdconv6 (9 commits, ba4f9960..3c9e4d4e on f4595cc4), squashed |
| 0077 | xilinx: opt-in computed timing and LUT input pin exchange (off unless given; `ofx` passes `timer-fix=rcon` and `pin-exchange=1` with `route_bundle`; docs/ofx.md; xc7a50t / xc7a35t only). `-o timer-fix=rc`: report only, setup timing computed from the open device database (routed nets as RC trees, cell arcs and end checks from the bel timing files), a `timer-fix rc report` line per clock. `-o timer-fix=rcon`: placement and routing use that model (`-o timer-fix-parts=place,route`, default both): static placer estimate recalibrated (`-o timer-fix-cal`), router2 search on the computed pip delays including the xMUX exit, critical re-route and pinRoute judged on the routed tree; the hold side stays on uncorrected delays. `-o timer-fix=1|report`: corrected constants fitted against a reference timer (`-o timer-fix-parts=pip,arc,cell,clk,clkplace`). `-o pin-exchange=1` (needs `rc` or `rcon`): after routing, before the hold fix, the physical pins of LUTs with an input near the worst slack are exchanged so the critical inputs get the fast pins (L and M slices, never LUT-RAM / SRL letters; `-o pin-exchange-cfg`, `-o pin-exchange-dump`). `-o timer-dump=FILE`, `-o timer-fix-matrix-dump`, `-o tf4-*`: diagnostics. Measured `-o timer-fix=rcon -o timer-fix-parts=route -o hold-converge=1 -o pin-exchange=1` with the release placer stack and the 0063-0067 settings, against the same build with `-o timer-fix=rc`: our computed timer, aes, sha256, vtr_sha, epfl_mult x 3 seeds: +3.04 % pooled (paired t 5.75, 12 of 12 up; this is the measured gain), 16 of 16 screen runs with the setting hold-closed (remaining 0; 18 endpoints below 0 left in the builds without; outside the screen one later run, aes seed 122, left 42 hold endpoints open). Vivado's timer on faithful full imports of 4 of the 12 screen pairs, picked after the screen and among its larger gainers (our meter +5.12 % mean on the same 4; no import of epfl_mult): aes +5.43 / +6.92, sha256 +3.80, vtr_sha +4.19 % (4 of 4 up, mean +5.09 %), each within 0.5 point of our meter, which is what the imports show; the pooled gain itself is measured on our meter only. Without the options FASM identical to 0076 (rv_soc seed 31, epfl_mult seed 1) | branch integ1 f0cb641e (holdconv6 + timer-fix rc / rcon tmr4 and tmr2b + pin exchange pinx-m, merged), its diff on 0076 |
| 0078 | router2, xilinx: bound the `-o hold-converge` re-routes. router2 gets an optional bound on its main negotiation loop (`Router2Cfg` `max_iters` / `stall_iters`, 0 = none, the default): past `max_iters` iterations, or `stall_iters` in a row without progress, it stops with `router2 did not converge`. The hold fix sets 500 / 100 on both re-routes of a pass under `-o hold-converge`, so a re-route that can never become legal (a hold buffer net into a BRAM address pin reachable only through the address cascade) fails into the existing recovery instead of negotiating forever. Without the option, and on every re-route that converges within the bound, nothing changes: FASM identical to 0077 (rv_soc seed 31, epfl_mult seed 1) | new; the router2 bound and its use in the hold fix |
| 0079 | router2: the wire reservation walks (driver and sink side of `find_all_reserved_wires`) stop with a warning when they come back to a wire they have taken. Before, a cycle of the routing graph with one drivable wire per step (seen: the BRAM address cascade of a column, the other ways in bound to GND or to another net) was an endless loop in router2 set-up, before the 0078 bound gets control. A walk that does not come back to a wire takes exactly the old path: FASM identical to 0077 | new |
| 0080 | router2: the 0078 stall bound also counts a new lowest total wire overuse as progress (the bound can only fire later, never earlier; `max_iters` unchanged) | new; tree after 0080 `fa52ced7` |
| 0081 | xilinx: hold fix: opt-in `-o hold-casc-entry` (acts only under `-o hold-fix`; off unless given). Before a hold buffer is made for a sink whose wire can be entered from a block RAM address cascade wire, a backward search over free wires (and the wires the move leaves dangling on the old net) must reach a routing mux; if not, the buffer also takes the old net's block RAM address pins below the first wire of the sink's route that the old net still needs (at most 4 rounds, 16 pins, RAMB36 halves together) and the search runs again; still no way in: the group is dropped and the arc takes the ordinary buffer, as without the option. One log line per pass and a run total. Release placer stack with `-o timer-fix=rcon -o timer-fix-parts=route -o hold-converge=1 -o pin-exchange=1`, nextpnr's timer, 21 pairs on every benchmark with block RAM (bram seeds 231-236, rv_big / vexriscv / rv_soc / rv_mul / raygentop seeds 1-3): setup cost 0 ps in every run, hold closure the same in every pair, protected re-route failures 5 -> 0, hold-fix time on bram seeds 231-236 381 -> 102 s; FASM identical where no group forms (16 of 21). Without the option FASM identical to 0080 (rv_soc seed 31, epfl_mult seed 1, bram seed 231 on that stack) | new; tree `0a7b3156` |
| 0082 | router2: opt-in `--router2-opt upSearch=1`, the arc search of upstream nextpnr 55126b25 (#1956; its timing-driven rip-up parts not ported): visits compared and stored by cost, not base delay, and only the cheapest visit of a wire expanded; the cheapest of several meeting points kept, the search stopped at iter x (1.5 + crit); existing routing seeded with the cost of the route up to it; the togo estimate no longer divided by the net's use of the wire; in single-thread `do_route()` calls (fewer than 200 nets) the critical weight is normalised by the largest weight of the arcs being routed, which includes the iterations of the `tdNeg` rounds (upstream skips its timing-driven rip-up iterations). Part of the `ofx` default `route_bundle` (docs/ofx.md). On top of the rest of the bundle, against the previous `ofx` default options: our computed timer +2.14 % (t 6.4, 23 / 1 of 24 pairs), fresh seeds +1.89 % (t 3.25), Vivado timer on 4 faithful imports +2.88 % (4 of 4); about 1.2 x the nextpnr wall time. Without the option FASM identical to 0081 (rv_soc seed 31 `51c860c9cee3`, epfl_mult seed 1 `c6b18f703099`, bram seed 231 without the bundle `41c17e5ad25d`) | port of the search part of upstream nextpnr 55126b25; tree `a05eb93b` |
| 0083 | xilinx: hold fix under `-o hold-converge` (acts only there; part of the `ofx` default `route_bundle`): the protected re-route runs router2 at an initial present-congestion weight of at least 100, so a buffer's new arcs go around the routing in place from the first iteration instead of displacing setup-critical nets; the hold-undo bisect takes a pass's buffered fixes back first, all at once; under the phase-2 cost cap a pass with buffers runs again without its buffered fixes (at most 4 times in a run) before the fix stops. With the bundle (10 runs: hft_tick seeds 231-233, bram seeds 231-234, or1200 seed 231, vtr_sha / sha256 seed 214): FASM identical to the binary the `route_bundle` measurement used in 10 of 10, so that measurement belongs to 0082 + 0083; Fmax equal to 0082 alone in 9 of 10 (hft_tick seed 232 -0.5 %); hold-fix time on hft_tick 2557 -> 1297 s and 5480 -> 1887 s; hold left open on hft_tick seed 231 (3 endpoints) where 0082 alone closed. Without `-o hold-converge` unchanged: FASM identical to 0082 (rv_soc seed 31 `51c860c9cee3`, epfl_mult seed 1 `c6b18f703099`) | new; tree `3795d282` |
| 0084 | xilinx: hold model: opt-in `-o hold-noclock` (acts only under `-o hold-model`; passed by `ofx` with the hold fix since this release). A clock net no clock reaches -- no clock constraint on it or on any net of its combinational fan-in, which ends only at register outputs and constants with no clock buffer, pad or MMCM / PLL on the way (a latch gate decoded from flip-flops, a register-divided clock without a buffer or a generated clock) -- times no hold check, as Vivado's `no_clock`: such a startpoint is skipped, a capture register on such a net (or a timer launch on one) is exempt, the crossing report lists these endpoints as "not timed", each such capture clock net is named in a warning with its register-input count, and `find_derived_clock_crossings` drops such pairs from the setup NOT SIGNED OFF list. Latch transparency is not checked (as Vivado). raygentop (1368 FSM-decoded latches) seeds 241-243 with the bundle: hold open (892 checks the model could not bound, because a latch startpoint made the whole endpoint unmodelled) -> closed, Fmax equal (160.98 / 163.59 / 159.39 MHz), 12-39 more fixes at 0 ps setup cost; designs with only BUFG clocks: FASM identical (inert). Without the option FASM identical to 0083 (rv_soc seed 31 `51c860c9cee3`, epfl_mult seed 1 `c6b18f703099`, bram seed 231 without the bundle `e39b644c8d44`, bundle bram / or1200 seed 231 `eafcbe47dee9` / `80ebe277be51`) | new; tree `fbb8a622` |
| 0085 | xilinx: XDC: a flip-flop whose Q net yosys left without a user name, because it moved the name to the output of a buffer it inserted behind the register (clkbufmap BUFG when the register clocks other cells, iopadmap OBUF for an `output reg`), also answers to the Vivado name made from that output (`div_reg`, `cnt_reg[3]`, `u0/cnt_reg[3]`, `sclk_reg`): `create_generated_clock ... [get_pins div_reg/Q]` matched nothing on such a register and the divided domain was timed at the `--freq` default. Queries that match nothing are all warned now: one pattern of several (`XDC: get_cells: no cells matched ...`, `-quiet` silences it), set_property on `[get_nets]` / `[get_pins]`, the set_property `[get_ports]` targets with no port named in one closing warning (was `--verbose` only), a create_generated_clock `-source` that matches nothing. Not opt-in: it changes only designs whose XDC names such a register (they now get the constraint) and log lines; identity FASM unchanged (rv_soc seed 31 `51c860c9cee3`, epfl_mult seed 1 `c6b18f703099`, bram seed 231 without the bundle `e39b644c8d44`, bundle bram / or1200 seed 231 `eafcbe47dee9` / `80ebe277be51`) | new; tree `2efdc76e` |
| 0086 | xilinx: hold fix: opt-in `-o hold-reuse` (acts only under `-o hold-model -o hold-fix`; off unless given; passed by `ofx` with the hold fix when the installed nextpnr has it, switch `hold_reuse` in ofx/defaults.py; docs/ofx.md). Undo by target, the hold-undo bisect and a pass held out under `-o hold-converge` put back the routing of before the pass and run it again, which searched every detour again. With the option a detour step that starts from the same routing and placement as the run before (a fingerprint of every bound wire and pip and every bel) binds a detour of the run before again, in the same order, where the search key matches the next one of the run before, its net is not dirty and no dirty wire lies in its search box (dirty: what the searches that differ between the two runs left changed); any other search runs. Exact: the FASM is the same with and without it, except under `-o hold-fix-budget` (time-based: with reuse the fix may get further within the budget) (20 pairs on hft_tick, mkpktmerge, bram, rv_soc, or1200, fir, raygentop, 19 of them with the `ofx` default nextpnr options); hold-fix time -24 to -27 % on runs whose passes run again, no change elsewhere. Without the option FASM identical to 0085 (rv_soc seed 31 `51c860c9cee3`, epfl_mult seed 1 `c6b18f703099`, bram seed 231 without the bundle `e39b644c8d44`, bundle bram / or1200 seed 231 `eafcbe47dee9` / `80ebe277be51`) | new; tree `6d6acb32` |
| 0087 | xilinx: opt-in `-o lut-perm` (off unless given; no `ofx` key; a documented opt-in for carry-free, LUT6 / MUXF-heavy designs). After placement, per slice, the LUT letters are permuted (each cell keeps its 6LUT / 5LUT / FF / 5FF kind and its letter mates) so that critical short LUT input arcs get the fast bel pairs (a table of the routed delay between bel pairs, the `-o short-arc` table it brings); a round that makes the model slack worse is put back. On the shipping line: epfl_mult +3.3 / +6.2 / +3.8 % (3 seeds), aes / sha256 / vtr_sha about zero; closed as a general lever. Without the option FASM identical to 0086 | build/lperm2 branch lperm2s af6534bf; tree `750f3632` |
| 0088 | xilinx, router2: opt-in `--router2-opt timeAll=1` (acts only with `-o hold-model`; passed by `ofx` with the hold fix when the installed nextpnr has it, switch `time_all` in ofx/defaults.py; docs/ofx.md). With `-o hold-model` the LUT-RAM / SRL data input DI2, the RAMB36 address halves without a chipdb arc and the clocked LUT outputs were timed only from postRoute on, so the final report timed endpoints that had no setup check in routing and router2 treated their arcs as non-critical. With the key they are timed from preRoute on (router, critReroute, tdNeg, pinRoute, pin exchange, hold fix, report); this includes the DI2 timing of `-o di2-timed-early` for routing, hold fix and report (that key's placement part is not in it). Report endpoints the main router never checked without the key (pool line, seed 2001): mkpktmerge 1824, bgm 107, rv_big 52, bram 49, rv_soc 38, rv_mul >= 38 (first audit method, an undercount), or1200 32, fir 2, vexriscv 2; none on aes, blob_merge, diffeq2, epfl_mult, hft_tick, sha256, vtr_sha (FASM identical there). bgm 43.07 -> 49.92 MHz on our timer with the same placement; the vendor timer has the same SRL D endpoint class worst with the key off. `NPNR_TIMEALL_AUDIT=FILE` (report only) lists report endpoints without a router setup check. Without the key FASM identical to 0087 | build/timeall branch timeall-s e4545d0; tree `c812343e` |
| 0089 | placer static: key `blk=1` of `--placer-static-tdgp` (off unless given; `ofx` passes it in its placer member, switch `tdgp_member` in ofx/defaults.py; docs/ofx.md). With blk=1 the timing-driven global-placement arcs with an end on a movable DSP48E1 / RAMB18E1 / RAMB36E1 add no pull and no preconditioner weight until the DSP / BRAM legalisation step; after it they are pulled as before; one log line counts the arcs held out. Every run with DSP / BRAM cells also logs a report-only `block step:` line (movable block cells, their displacement, block-logic arc length before / after the step, HPWL change). As a best-of-3 member (tdgp + blk=1 with `-o lane-x-o5carry-check -o hold-we-group`): mixed gain +1.74 %, +1.29 % without the best design, hold-out designs +0.29 %, no hold left open. Without blk=1 FASM identical to 0088 | build/tdblk branch tdblk d35fd84; tree `184e3a9c` |
| 0090 | xilinx: `-o carry-di-bypass` (opt-in since 0031; `ofx` key `carry_di_bypass`, still off by default): after placement a carry DI on the slice X pin whose position also holds a flip-flop goes back onto a feed-through LUT on the free 5LUT of that position when the tile stays legal (the X pin is the only way a hold buffer reaches such a flip-flop); `-o carry-di-bypass=all` keeps every DI on X. Without the option FASM identical to 0089 | build/cdihold branch cdihold 9733c8f, placed after `lut_perm()` in postPlace; tree `f573c503` |

0028-0090 were added by hand on the release worktree (`git cherry-pick` / `git apply`, `git format-patch
--zero-commit --no-signature --no-numbered --start-number N`; 0040-0041: `build/src/nextpnr-rel41`, tree
`776985f6`; 0042: `build/src/nextpnr-xdc5`, tree `b146bc93`; 0043: `build/src/nextpnr-negedge`, tree `c331c2c9`;
0044: `build/src/nextpnr-crp44` (branch crp44), tree `62c9e7c1`; 0045: `build/src/nextpnr-c2rel` (branch c2rel), tree
`fc8d270e`; 0046: `build/src/nextpnr-pcr46` (branch rel46, commit c9a5b481 = 1f359a7f with the release message), tree
`bf01e773`; 0047: `build/src/nextpnr-r47` (branch rel47, commit d493c819), tree `a8ea2af6`; 0048: `build/rel48/nextpnr` (branch
rel48, commit 80609e2b), tree `7d3f7a82`; 0049: the same branch, commit 6964d6a7, tree `b07f90e8`; 0050:
`build/hold/nextpnr` (branch rel50, commit 714549c8 = the tree of branch hold c8aed31b on 6964d6a7), tree `d7f081b0`;
0051: `build/rel51/nextpnr` (branch rel51, commit 23d96c26 = the tree of branch rel51-dev 425b1a15 on 714549c8), tree
`7468a87e`; 0052: the same repository, branch rel52, commit 6acdf84b = rgap bb53ee83's diff on rel51 (= the tree of
rel51-dev e00b7572), tree `3c0d7b44`; 0053: `build/holdz/nextpnr` (branch rel53, commit 8eb6a748 = the tree of
branch holdz 69bdf404 on 6acdf84b), tree `e9baaecf`; 0054: `build/holdz/nextpnr` (branch rel54n, commit 9b24caba = the
tree of branch holdx a966680c on 8eb6a748), tree `9052081b`; 0055-0060: `build/rel56/np` (branch rel56-np2 on
rel54n 9b24caba: dfxfix54's two commits, then batch55r 82cc18f2 in four consecutive squashes), tree after 0056
`efc881b9`, after 0060 `5fc1a2e7`; 0061-0062: `build/b56/np` (branch b56-np-series on rel56-np2 c53ac419: undotgt
69d08edd as one commit, then critbranch-ut, the take-back order change and the copy clearing squashed), tree after
0061 `892aa3e9`, after 0062 `8f5552cc`; 0063: `build/holdundo/np` (branch holdundo-series on b56-np-series 16648067:
holdundo f82a4ece c7b83ba1 and holdundo2 70d19b51 as one commit d17054d4), tree `7fe92f47`; 0064-0065:
`build/gpmerge/np` (branch gpprod on holdundo-series d17054d4: 538f8d87, f36caef5), tree after 0064 `cf274f46`,
after 0065 `7983d7d3`; 0066: `build/rmerge/np` (branch rprod on gpprod f36caef5: d7270f8b), tree `6ab8946c`; 0067: `build/hmerge/np` (branch
hprod on rprod d7270f8b: 33ec0c32), tree `4b845c9f`; 0068-0070: three commits on 33ec0c32 (baf5773f, a2e09c06,
15f0d048), tree after 0068 `4027ca67`, after 0069 `04732fd6`, after 0070 `ce0aa167`; 0071-0074: four commits on
15f0d048 (8b60098f, be5d5e4b, 2718f9e7, 7388f117), tree after 0071 `dd9ce0e3`, after 0072 `c06c025f`, after 0073
`4250f5d7`, after 0074 `c1a8b158`; 0075: one commit on 7388f117 (f4595cc4, the diff of two commits on
hprod 983aad07), tree `44691369`; 0076-0077: two commits on f4595cc4 (2c7b7478 with the tree of branch holdconv6
3c9e4d4e, d3c27536 with the tree of branch integ1 f0cb641e), tree after 0076 `ca4b95e5`, after 0077 `c31c5ffd`; 0078-0090: one commit each on the tree of the patch before, tree after 0080 `fa52ced7`, after 0081 `0a7b3156`, after 0082 `a05eb93b`, after 0083 `3795d282`, after 0084 `fbb8a622`, after 0085 `2efdc76e`, after 0086 `6d6acb32`, after 0087 `750f3632`, after 0088 `c812343e`, after 0089 `184e3a9c`, after 0090 `f573c503`; 0086-0090 in `build/batch90/nsrc`, branch batch90n).
`install/gen_patch_series.sh` still lists 0001-0027 only and would delete the later patches: do not
run it on this tree.

0001-0011 are byte-identical to the previous series. The patched tree is `install/patches/nextpnr/TREE`
(`961ea46e`); the installer refuses a worktree whose tree differs. It was built as variant `rel01`
(`build/src/nextpnr-rel01`, log `build/nextpnr-build/rel01.build.log`) and by the installer; both have only the
pre-existing `xilinx.cc` `-Wsign-compare` warning. The installed binary reports `ce3f7c18-ofx`.

Conflicts and how they were resolved (each as small as possible; the rebased patches are in `install/patches/rebased/`):

| Patch | Conflict | Resolution |
|---|---|---|
| 0013 xdc-timing | `xilinx.h`: the draft (made on router-region) adds the XDC clock-exception declarations where 0006 added `cells_in_different_pblocks` | both kept |
| 0015 hardblock-timing | both it and 0014 override `XilinxImpl::getCellDelay` (0014: pad buffers and BUFGCTRL for port paths; 0015: DSP48E1/ICAPE2 SDF arcs); the build would have had two definitions | 0014's function is renamed `buffer_cell_delay`, and 0015's `getCellDelay` calls it for every cell without hard-block timing where it called `get_cell_delay_default` (which `buffer_cell_delay` calls first). Without `-o hardblock-timing` every cell takes exactly 0014's path |
| 0017 dsp-cascade-place | `getClusterPlacement`: 0014 added the ASYNC_REG-chain case before the RAMB36 case the draft extends | the DSP case is added after the synchronizer case |
| 0018 router-keepout-crit | `router2.cc` `ArcData`: 0005 added the partition-pin fields where the draft adds `keep_out_exempt` | both kept |
| 0019 placer-tuning | `compute_criticality`: 0014 gives an exception path its criticality from its own requirement; the draft adds the period-aware criticality | exception paths first, then `--tmg-crit-target`, else the unchanged formula; with neither, the code path is 0014's |
| 0023 diff-term | 0014's XDC reader warns `set_property DIFF_TERM ... is NOT applied` (nothing wrote it) | `DIFF_TERM` moved to the applied properties and its "NOT applied" reason removed, in the same patch that makes it applied |

### prjxray-db and nextpnr-xilinx-meta additions

- `install/patches/prjxray-db/` holds copies of the five database drafts and a `SERIES` file (`<family> <file>`):
  `prjxray-db-diff-term.segbits`, `-fifo.segbits`, `-cfg-in-use.segbits`, `-monitor-bot.ppips`,
  `-xadc-init.segbits`, all for artix7. After copying the pinned families into the prefix, the installer runs
  `install/db_patch.py`, which appends each line to `segbits_<tile>.db` / `ppips_<tile>.db` (the same mapping as
  `flow/prim_db.py`) and refuses a feature the database already has. The installed artix7 tree is identical to the
  verified `build/prjxray-db-prim-xadc/artix7` (`diff -rq`, no output). Other families are not changed (the bits
  were measured on xc7a35t only).
- `install/patches/nextpnr-xilinx-meta/` holds `site_type_XADC.json` for artix7. The installer copies the pinned
  meta to `<cache>/work/nextpnr-xilinx-meta-ofx`, adds the file (refusing to overwrite one), and uses it only for
  the `ofx/` and `cal/` chipdbs.
- Chipdbs per device: `chipdb-<dev>.bin` from the pinned meta. Up to patch 0039 it was the nightly's chipdb
  (sha256 identical for xc7a50t, xc7a100t, xc7s50, xc7z020 in the test install). Since patch 0040 it has the
  CARRY4 DI -> O/CO timing arcs as well (prjxray's `slicem.sdf` cell types CARRY4_AX/BX/CX/DX, which the generator
  never read: every carry DI input was untimed), so every chipdb sha256 changed. The `.bba` of the 0039 and the
  0041 generator differ only in the CARRY4 cell-timing block (16 arcs added, 7 arc counts; stock and tuned alike).
  `[chipdb-sha256]` pins the new stock chipdb, `[chipdb-sha256-nightly]` keeps the nightly's values, and the
  release regression's noop stage generates the chipdb without patch 0040, requires the nightly's sha256 and runs
  the no-op comparison against the recorded builds on it. Designs with timed carry DI inputs place and route
  differently on the new chipdb (rv_soc; blinky is unchanged). Then `ofx/chipdb-<dev>.bin` for artix7 dies with the meta
  addition (`[chipdb-sha256-ofx]`: xc7a50t identical to the verified `build/chipdb-prim` chipdb), and
  `cal/chipdb-<dev>.bin` where `install/patches/chipdb/cell-timing-<dev>.json` exists (only xc7a50t: the file is
  `build/chipdb-cal/cell_timing_xc7a35t_1.json`, sha256 `b50cdc4a...`). All three are generated from the pinned,
  unpatched prjxray-db, as the verified chipdbs were.
- `tuned/chipdb-<dev>.bin` (the chipdb of `placer_tuning`, docs/ofx.md) where `route-timing-<dev>.json` and
  `lut-pin-delay-<dev>.txt` exist (only xc7a50t): `--cell-timing` takes `cell-timing-tuned-<dev>.json` when it exists,
  else the cal flavour's `cell-timing-<dev>.json`, plus `--route-timing`, `--lut-a6-perm` and `--lut-pin-delay`.
  Since patch 0045 its inputs are the cal2 timing data (LUT O6 124 / O5 150 ps, FF CE
  setup 16, S / R setup 335, SITE_CARRY 0; routed-arc class constants re-fitted on arcs Vivado timed on our pips,
  e.g. imux +413 -> +74 ps; LUT pin delays 472, 452, 313, 232, 68, -20). On the same routes nextpnr's Fmax goes from
  0.83-0.91 to 0.94-0.97 of Vivado's, and builds steered by it are +5.4 % under Vivado's timer (exact import, 15
  pairs, t 2.7). `[chipdb-sha256-tuned]` xc7a50t = `795bcabe...`; the same generator with the
  pristine meta gives `59914138...`, byte-identical to `build/tmr/chipdb-cal2`, the chipdb those measurements used.
  The cal flavour keeps the old cell timing on purpose: without the route calibration the 124 ps LUT would be
  optimistic.
- Why the XADC chipdb is not the default one: with it, a design without any XADC places differently (rv_pp `xor_a`:
  24664 FASM lines differ, also with the previous `ofx` binary, `build/rel01_bisect/rv_pp/partpin/xor_a/ofx_xadc`;
  with the nightly chipdb the release binary differs only by the ICAP line,
  `build/rel01_bisect/rv_pp/partpin/xor_a/rel_nightly`). The extra bel changes the placer's bel order. Up to patch
  0039 `chipdb-<dev>.bin` was the nightly chipdb, which kept every flow script's recorded result reproducible; since
  0040 that holds for the chipdb generated without 0040 (see above). `ofx build` uses the
  `ofx/` chipdb only for a netlist with an XADC cell, and the `cal/` chipdb only with `cell_timing = "auto"`
  (docs/ofx.md, "Release defaults").

### Does the combined binary change results?

`install/noop_check.py --run` reruns every recorded nextpnr call of the native flow with the `ofx` binary
(`build/nextpnr-build/ofx`, built from the same tree) on the same inputs (linked JSON, XDC, `-o preplaced`,
`-o prerouted`, `-o partition-pins`) and compares `.frames` with the variant's own output; where they differ it reruns
the variant binary too. Summaries: `build/ofx_noop/summary_all.json`, `build/ofx_noop/summary_rv_ppa_rv_pp.json`;
logs under `build/ofx_noop/<design>/<variant>/<build>/`.

| Design / variant | Builds | `.frames` identical to the variant's binary |
|---|---|---|
| blinky / stock | 1 | **1/1** |
| rv_soc / stock | 1 | **1/1** |
| rv_pp / partpin | 5 | **5/5** |
| rv_ppa / partpin2 | 10 | **10/10** |
| rv_pr / router (6 RMs) | 7 | 0/7: `xor_a` differs; the 6 replay builds fail |
| rv_b / router | 4 | 0/4: `xor_a` differs; 3 replay builds fail |
| rv_c / router | 4 | 0/4: `xor_a` differs; 3 replay builds fail |
| rv_m / replay | 4 | 0/4: `tbl_a` differs; 3 replay builds fail |
| rv2 / rtkeep | 7 | 0/7: `xor_add_a` differs; 6 builds fail |

So `ofx` is a no-op for every design built with the partition-pin binaries (`partpin`, `partpin2`) and for designs
without pblocks, but **not** for the five older designs, whose binaries predate two of the patches. For those, the
reference build (`*_a`) places and routes differently, and every replay build fails at once, because the recorded
`static.preplaced` names and places cells as the older binary packed them (for example
`ERROR: Bel 'X42Y12/SLICE_X0Y0.A6LUT' ... is not valid for cell '$abc$71968$lut$aiger$o489$S_DUP1'`): those replay
inputs cannot be reused with `ofx`; the design has to be rebuilt from its reference build.

Which patch changes `rv_pr/router/xor_a` (same inputs, `build/ofx_noop/attribution/rv_pr/xor_a/`): `router` (0001-0002)
= `replay` (+0003) ≠ `rtkeep` (+0004) = `ofx5` (+0005) = `ofx6` (+0006) ≠ `partpin` (+0007) = `ofx` (+0008-0011).
The two that change it are 0004 (no LUT route-through in a routing-contained pblock for a net that leaves it) and
0007 (carry S-source copies numbered per source, and with pblocks chains packed in name order), both intended
changes for pblock designs. The three gap fixes (0009-0011) are the only difference between `partpin2` and `ofx`
and changed none of the 10 rv_ppa builds, nor rv_pr `xor_a` (`partpin` = `ofx`); these designs have 4 MUXF7 + 2
MUXF8 and no DSP48E1 or ISERDESE2. `rv_m`'s `tbl`/`tbl2` contain one DSP48E1 each, so the DSP patch may change their
FASM, but that comparison cannot isolate it because placement already differs there.

Rebuilt from scratch with `ofx` (the installed prefix, see below), the older designs still pass their checks:
`install/revalidate.sh --run` (log `~/ofx-test-revalidate.log`; work dir `~/ofx-test/smoke`) and the rv_pr smoke test:

| Design | Built with `ofx` | pr_check | region_pips (every build) |
|---|---|---|---|
| rv_pr, RMs xor, andn | yes (163 s) | xor_n vs andn_n: STATIC IDENTICAL OUTSIDE REGION; native_check 6 PASS / 0 FAIL (2 partials simulated exact, byteman 0 frames differ, region2v simulation PASS) | not summarised |
| rv_b | yes (128 s) | 3/3 pairs STATIC IDENTICAL OUTSIDE REGION | 4 builds: 0 static pips in the region, 0 RM pips outside |
| rv_c | yes (175 s) | 3/3 pairs STATIC IDENTICAL OUTSIDE REGION | 4 builds: 0 / 0 |
| rv2 (two partitions) | yes (215 s) | 4/4 pairs STATIC IDENTICAL; `pr_check_multi` 21/21 pairs pass; routethru scan: 0 route-throughs on nets that leave a region | 7 builds x 2 partitions: 0 / 0 |
| rv_m (BRAM + DSP) | **not finished**: stopped during `tbl_a` (router2 at iteration 9 after 25 min). One rv_m route took 2834 s with `ofx` in the no-op run, so the 4 builds would take about 3 h on this loaded machine. Run `install/revalidate.sh --run --designs rv_m` | | |

These checks say the partitions are confined and the static design is unchanged between modules, as before; they
do not compare with the old bitstreams, which differ.

## Supported devices

A chipdb is per die; nextpnr maps the part name to its die (`himbaechel/uarch/xilinx/xilinx.cc`), and prjxray-db's
`mapping/devices.yaml` does the same for the bitstream side.

| `--devices` | Parts it serves | prjxray-db family | Generated and checked in the test install |
|---|---|---|---|
| `xc7a50t` (default) | xc7a35t, xc7a50t (Arty A7-35T is xc7a35tcsg324-1) | artix7 | **yes**: sha256 `742df034…` (`ee4ff400…` = the openXC7 nightly's chipdb without patch 0040) |
| `xc7a100t` | xc7a100t | artix7 | no |
| `xc7a200t` | xc7a200t | artix7 | no |
| `xc7s25`, `xc7s50` | xc7s25, xc7s50 | spartan7 | no |
| `xc7s100` | xc7s75, xc7s100 | spartan7 | no |
| `xc7z010` | xc7z007s, xc7z010 | zynq7 | no |
| `xc7z020` | xc7z020 | zynq7 | no |
| `xc7z030` | xc7z030 | zynq7 | no |
| `xc7z045` | xc7z035, xc7z045 | zynq7 | no |
| `xc7z100` | xc7z100 | zynq7 | no |

For each device with a line in `[chipdb-sha256]` of `install/sources.toml` the installer compares the generated
chipdb with that sha256 and prints a warning if it differs (`[chipdb-sha256-nightly]` has the openXC7 nightly
upstream-2026-11-04 values of all 11 dies, which the generator gives without patch 0040). The
partial-reconfiguration flow itself has only been run on xc7a35t (Arty A7-35T). Kintex-7 (`xc7k*`) is mapped to
prjxray-db's kintex7 family by the installer, but the nightly ships no Kintex-7 chipdb and none was tried.

## Licences

Read from each project's licence file at the pinned revision:

| Project | Licence (file) |
|---|---|
| openXC7/nextpnr | ISC (`COPYING`) |
| openXC7/nextpnr-xilinx-meta | CC0 1.0 (`COPYING`) |
| openXC7/prjxray | ISC (`LICENSE`) |
| openXC7/prjxray-db | CC0 1.0 (`LICENSE`) |
| openXC7/fasm | Apache-2.0 (`LICENSE`) |
| prjxray build submodules: abseil-cpp, cctz | Apache-2.0 (`LICENSE`, `LICENSE.txt`) |
| prjxray build submodules: googletest, gflags | BSD-3-Clause (`LICENSE`, `COPYING.txt`) |
| prjxray build submodules: yaml-cpp, sanitizers-cmake | MIT (`LICENSE`) |
| YosysHQ/yosys | ISC (`COPYING`) |
| YosysHQ/oss-cad-suite-build | build scripts ISC (`COPYING`); each bundled program under its own licence, collected in `license/` of the archive |
| trabucayre/openFPGALoader | Apache-2.0 (`LICENSE`) |
| FPGA-Research/byteman | Apache-2.0 (`LICENSE`) |
| mamba-org micromamba | BSD-3-Clause (mamba-org/mamba `LICENSE`) |
| conda-forge packages (GCC, Boost, ...) | each package's own licence, recorded in `<prefix>/env/conda-meta/*.json` |
| PyPI packages | PyYAML MIT, simplejson MIT, Arpeggio MIT, sortedcontainers Apache-2.0, intervaltree Apache-2.0, textX MIT (PyPI metadata) |

The patches in `install/patches/` are changes to nextpnr (ISC) and openFPGALoader (Apache-2.0) and are meant to be
offered under those projects' licences.

`ofx/sim/ofx_bram.v`, `ofx_clkbuf.v`, `ofx_clkgen.v`, `ofx_ddr.v`, `ofx_diffio.v`, `ofx_fifo.v`, `ofx_delay.v`, `ofx_serdes.v` and `ofx_misc.v` reuse the port and parameter
declarations of the cells they model from Yosys's `techlibs/xilinx/cells_xtra.v` (YosysHQ/yosys, ISC, `COPYING`;
the notice is in `ofx/sim/LICENSE.yosys`); their behaviour is ofx's own, written from the public 7 Series user
guides (UG471, UG472, UG953). `ofx debug capture
--via sim` also reads Yosys's `share/yosys/xilinx/cells_sim.v` from the installed oss-cad-suite at run time (not
copied into the repo).

## Results of the test install

Run on 2026-11-06 in WSL2 Ubuntu (12 GB) into a new, empty prefix `~/ofx-test/prefix` with cache `~/ofx-test/cache`
(log `~/ofx-test-install.log`, step logs `~/ofx-test/cache/logs/`), `--devices xc7a50t`, `--jobs 4`, with other
nextpnr jobs running on the machine:

| Step | Result | Time |
|---|---|---|
| micromamba | downloaded from GitHub, sha256 OK | |
| env | 68 conda packages from conda.anaconda.org, md5 OK; 6 PyPI files, sha256 OK | 1948 s for all fetch steps, mostly TLS retries to conda.anaconda.org |
| sources | nextpnr, nextpnr-xilinx-meta, prjxray (+7 submodules at their gitlinks), prjxray-db (artix7 only, sparse), byteman, openFPGALoader fetched from GitHub; every HEAD verified | (in the above) |
| yosys | oss-cad-suite 20261021 extracted; `yosys -V`: `Yosys 0.70+186 (git sha1 3718f7f13, ...)` | |
| nextpnr | 11 patches applied, built; `--version`: `ce3f7c18-ofx`; 1 compiler warning (the pre-existing `-Wsign-compare`) | 131 s |
| prjxray | bitread, xc7frames2bit, xc7patch built; fasm + prjxray python import OK | 67 s |
| byteman | `byteman 1.3 (Build #226 ...)` | 27 s |
| openFPGALoader | v1.2.0 + 2 patches; `--help` lists `--partial` | 66 s |
| chipdb | `chipdb-xc7a50t.bin` sha256 `ee4ff400cfbeddd1eab0e19914b5cffeeec513bdecb4156f932208659bd59b21` = the nightly's | 48 s |
| total | 3290 s wall, including waits for free nextpnr slots | |

Notes on that run, so that nothing is overstated:
- The conda downloads failed with TLS errors about two times in three. 41 of the 68 packages came through the
  installer's own retry loop; the other 27 were fetched in parallel into the same cache by a separate curl loop over
  the same lock URLs (same md5 check), to save time. The installer then verified all 68 and created the env offline.
- The oss-cad-suite archive (748,284,197 bytes) was placed in the cache from `toolchain/dl/` instead of being
  downloaded again; the installer checked its sha256 before extracting it.
- The first run installed `fasm2frames`/`bit2fasm` as `libexec/*.py`, but `flow/bit2fasm.py` loads
  `libexec/bit2fasm` (the nightly's layout), so region2v failed in the first smoke run. install.sh was fixed and only
  its prjxray step was rerun on the test prefix.
- A second `install.sh --run` on the finished prefix exited 0 with every step cached (`~/ofx-test-rerun.log`).
- The prjxray-db artix7 tree installed is identical to the nightly's (`diff -rq`, no output).
- Sizes: prefix 4.3 GB (oss-cad-suite is most of it), cache 2.1 GB.

Smoke test (`install/smoke_test.sh --run --prefix ~/ofx-test/prefix --work ~/ofx-test/smoke`, log
`~/ofx-test-smoke2.log`, flow logs in `~/ofx-test/smoke/logs/`). Only the prefix and `/usr/bin:/bin` were on `PATH`;
every tool resolved inside the prefix (`logs/tools.txt`), and the work directory has copies of `flow/` and `designs/`
only, with `toolchain/` linked to the prefix.

| Check | Result |
|---|---|
| blinky, full flow | built (8 s); `.frames` identical to `build/openxc7/blinky/xc7a35tcsg324-1_s1/blinky.frames` |
| rv_ppa (partpin2) with RMs xor, andn: yosys, greybox placement, pin assignment, greybox static, proxies, replay builds | built (167 s); `.frames` of all 6 builds (`greybuf_p`, `grey_s`, `xor_p`, `xor_n`, `andn_p`, `andn_n`) identical to `build/patched/rv_ppa_native/partpin2/` |
| pr_check xor_n vs andn_n | STATIC IDENTICAL OUTSIDE REGION |
| pr_check grey_s vs xor_n, andn_n | STATIC DIFFERS, the same verdict as the reference build (expected, docs/phase14 section 6) |
| native_check: 2 partials with `partial.py --simulate`, byteman merge, region2v | 6 PASS, 0 FAIL: partials gate+CRC+simulated exact, byteman vs original target 0 frames differ, region2v simulation PASS (formal proof not run: `FORMAL=0` default, for memory) |

The same smoke test with `PR_DESIGN=rv_pr PR_VARIANT=router` (`~/ofx-test-smoke-rvpr.log`): built (163 s),
pr_check xor_n vs andn_n STATIC IDENTICAL, native_check 6 PASS / 0 FAIL, but the `.frames` differ from the recorded
router-binary builds, as explained above; they are identical to the `ofx` no-op run on the recorded inputs
(`build/ofx_noop/rv_pr/router/xor_a/ofx`).

## After a live install

- Move `PREV_RELEASE_REV` in `install/release_regress.sh` to the head master was fast-forwarded to by the install
  (0055: `80c2e09`). The defaults stage's rebuild cases start from it: ctl2d case (a) (a project built by the
  installed release is not synthesized again) and the synth_depth gate case (iv) (same netlist and mapping, and a
  second build of this tree changes nothing). The prefix does not record the repository revision, so this is a
  manual step.

## What is untested

- `install/Dockerfile`: written, never built. Docker is not usable on the machine this was written on without
  changing system settings (Docker Desktop's WSL integration is off).
- `--yosys source`: never run. The CMake options are taken from yosys `3718f7f13`'s `CMakeLists.txt`; a yosys built
  this way is not guaranteed to give the same netlists as the oss-cad-suite binary.
- Chipdbs other than `xc7a50t`: the code path is the same, but none was generated here.
- A machine other than this WSL2 Ubuntu, a distribution other than Ubuntu, and a fully clean `$HOME`.
- The region2v formal proofs in the smoke test (`FORMAL=1`), and anything on hardware.
- rv_m rebuilt from scratch with `ofx` (see above), and so the DSP48E1 FASM change of patch 0009 on a PR design.
- Drafts not in the 0.1 series: `nextpnr-timing-report`, `nextpnr-lut-perm-timing`, `nextpnr-route-timing-cal`,
  `nextpnr-area-pack`, `nextpnr-muxf-const-inputs`, `yosys-xilinx-area-opts`, `yosys-xilinx-dsp-init`. Add them with
  `NEXTPNR_SERIES="..." DRY_RUN=0 bash install/gen_patch_series.sh` and rerun `install/release_regress.sh --run`.
- `link_repo.sh` also links the `pblock` and `router_nokeepout` variant paths to `ofx`; the no-op check did not cover
  those two variants.

## Files

| File | |
|---|---|
| `install/install.sh` | the installer (dry run unless `--run`) |
| `install/sources.toml` | pinned sources, chipdb reference sha256s |
| `install/conda-linux-64.lock`, `install/python-wheels.txt` | the build environment |
| `install/patches/{nextpnr,openfpgaloader,yosys}/` | patch series (`TREE` = the patched tree id the installer checks); `messages/` holds the commit messages for drafts that had none, `rebased/` the conflict resolutions |
| `install/patches/{prjxray-db,nextpnr-xilinx-meta,chipdb}/` | database additions (`SERIES`), the XADC site type, the measured cell timing for `cal/` |
| `install/db_patch.py` | appends the prjxray-db additions to the installed database, refusing features it already has |
| `install/gen_patch_series.sh` | regenerates the series from `docs/drafts/` |
| `install/link_repo.sh` | links a checkout's `toolchain/` and variant paths to a prefix |
| `install/release_regress.sh` | the release regression (install, series, noop, defaults, ofx, smoke, identity, revalidate). Since 0045 the noop, defaults, smoke, smoke_rvpr, identity and revalidate stages move their work directory to `<dir>.prev` first: their tools skip every build whose output exists, so up to 0044 those stages compared the builds of an earlier run (noop and smoke since the 0040 / 0041 runs, identity since a 0041 rerun, revalidate since 0041). The first regression with fresh builds (0045) gave the same verdicts as those runs. `REGRESS_KEEP_WORK=1` keeps the directories, to resume an interrupted run of the same install |
| `install/smoke_test.sh` | end-to-end test of a prefix |
| `install/revalidate.sh` | rebuilds the native DFX designs with the installed nextpnr; PASS/FAIL on pr_check and region pips |
| `install/noop_check.py` | the `.frames` comparison of the release nextpnr against each variant binary on the recorded netlists |
| `install/defaults_noop.py` | the default-on `ofx build` options are no-ops where they must be; all options off = plain flow |
| `install/Dockerfile` | untested container build |

## Troubleshooting

- **`SSL connect error` / `unexpected eof while reading` from conda.anaconda.org.** Seen repeatedly on the
  machine this was written on (WSL2), for micromamba and for plain curl alike. The installer retries each
  package (`OFX_RETRIES`, default 4, each with curl's own 5 retries) and keeps what it has: rerun the same
  command and it continues where it stopped.
- **A step failed:** the last lines of `<cache>/logs/<step>.log` are printed; the full log stays there.
- **Out of memory while compiling:** lower `--jobs`. nextpnr with `-j4` peaked at 0.87 GB resident here.
- **Large chipdbs:** `xc7a200t` and the larger Zynq dies take much longer and more memory to generate than
  `xc7a50t`; generate them one at a time (`--devices xc7z045 --steps chipdb`).
- **`toolchain/openxc7` already exists:** `link_repo.sh` leaves existing paths alone; use a fresh checkout, or
  move your own links away first.
- **Starting over:** delete the prefix and the cache. Nothing else is touched.

## rv_m revalidated with the installed ofx nextpnr (2026-11-06, the 11-patch series)
- rv_m: build_pr_native exit 0, 3109 s.
- pr_check: STATIC IDENTICAL OUTSIDE REGION, 3/3 pairs.
- region_pips: 0 static pips in the region and 0 RM pips outside, 4/4 builds.
- Log: build/revalidate_rv_m.log.
- Every native DFX design (rv_pr, rv_b, rv_c, rv_m, rv2, rv_pp, rv_ppa) is now verified with the single combined ofx nextpnr.
