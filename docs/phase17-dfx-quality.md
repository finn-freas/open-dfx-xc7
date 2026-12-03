# Phase 17: DFX build quality and workflow toward Vivado (Artix-7, offline)

Work of 2026-11-08; §6.1-6.4 of 2026-11-10. Nothing ran on hardware. Every timing number names its timer. Paths are under `build/dfxgaps/`
unless stated. Earlier state: docs/phase16-dfx-gaps.md.

## 1. Workflow: greybox in anchors mode, child runs with several partitions (matrix §8 gaps of phase 16)

**Greybox RM in any mode.** `[[dfx.partition]] greybox = true` adds an RM `grey` (`greyN` with several partitions)
whose core drives every output with 0 and leaves the inputs unused, as Vivado's `update_design -buffer_ports`
greybox does. ofx writes it to `build/stage/greybox_<partition>.v` from the partition's port spec (`core_clk`
honoured). In anchors mode the shell's anchor LUTs/FFs stay, so the greybox module build has 108 LUT + 33 FF in the
region (the anchors and `ready`) and no logic of its own.

- Check (`childrun/`, copy of `examples/dfx_a50`, xc7a50t): adding `greybox = true` to a built project ran a child
  run for `grey` only ("child runs for RM(s) ['grey']", one `pnr grey_n`); `static.*`, `xor_a`, `xor_n`, `andn_n`,
  `add_n` `.frames` sha256-identical to before (`run3.sha`, `grey.sha`); `ofx dfx verify --run` 47 PASS, 0 FAIL
  (4 RMs, 12 partials including 6 to/from the greybox, region2v on the greybox against its generated RTL).

**Child runs with several partitions.** The static key of `ofx dfx build` now covers the first RM of every partition
(the multi-partition flow implements static with that configuration, `<cfg0>_a`) and leaves out the other RMs and the
configuration list. When only those change, the outputs that depend on a changed RM or on a removed configuration are
found by name (build_pr_native's and ofx's file names are made of RM names: `cfg_<a>_<b>_linked`, `<rp>_<rm>_m`,
`<a>_<b>_n`, `asm_<a>_<b>`, `pr_check_*`, partials) and removed; everything else is kept.

- Check (`multirun/dfx2`, 2 RPs on xc7a50t, RMs xor/andn and add/andn2, variant rtkeep): run 1 full (static,
  2 module builds, 4 configurations). Run 2 `greybox = true` on rp2: child run for `grey2` only (`rp2_grey2_m`,
  `xor_grey2_n`, `andn_grey2_n`; 1 output removed: the aggregate pr_check). Run 3 one byte appended to
  `rm_core_andn2.v`: child run for `andn2` only (82 outputs removed, 3 builds). Run 4 no change: nothing built.
  Every static and unchanged-configuration `.frames` sha256-identical from run to run (`run*.sha`); run 3's
  rebuilt andn2 frames identical to run 2's (same netlist). `ofx dfx verify --run`: 30 PASS, 0 FAIL.

## 2. DSP48E1 USE_MULT=NONE decoded (phase 16 §6)

The validation agent ran `designs/gap/dsp_um_*` on Vivado slot 3. `flow/dsp_use_mult.py`: with USE_MULT=NONE one
unnamed bit per DSP site, DSP_0 **26_85** and DSP_1 **26_245**, in both DSP_L and DSP_R tiles; MULTIPLY and DYNAMIC
give no unnamed bit and identical named features. Draft `docs/drafts/prjxray-db-dsp-use-mult.{segbits,md}`.
The open flow writes it with draft `nextpnr-dsp-use-mult` (`-o dsp-use-mult-none`, opt-in) and those segbits:
the same two bits as Vivado in both tiles, 4 bits different from the option off, MULTIPLY unchanged.

## 3. Placer improvements in the DFX stack

`build/src/nextpnr-pp3pl` = the placer agents' worktree `build/src/nextpnr-place` (openXC7 ce3f7c18 + release
patches 0001-0011, hardblock-timing, placer-tuning, placer-delay-cal, packing-dpl, placer-density) + release patches
0012 (partition-pin pin-feed) and 0028 (FAN/CTRL pin feed), the two DFX patches that stack lacks. Variants
(build_pr_native): `pp3pl` (no extra options), `pp3pl_tu` (static placer, anchored start, target util 1.0,
crit-quantile 0.02, hardblock-timing: Finding 17's `tu10 + cq02`), `pp3pl_tucdb` (+ carry-di-bypass).

- No-op: rv_ppt seed 1 with `pp3pl` gives `.frames` identical to the committed partpin3 build (`repro_a`) for all
  6 builds (union_p, grey_s, 4 modules) and identical pins (`noop_pp3pl/seed1/pp3pl`).
- A third from-scratch partpin3 rebuild (`repro_c_partpin3/`) is again identical to `repro_a` (6/6).

**Anchor flow with the placer options** (`anc_tu`, rv_pr with `--rms xor andn add rot`, variant `pp3pl_tu`):
builds at seeds 1-3, pr_check 6/6 STATIC IDENTICAL at every seed. nextpnr with ICAPE2 timed (the build runs with
`-o hardblock-timing`): seed 1 127.29, seed 2 134.66, seed 3 139.45 MHz (rot 125.66), against the same timer on the
HeAP-placed anchor builds (§4: 104.31 / 110.84 / 108.89). Vivado's timer on them: §5.

**Partition-pin flow with the placer options: aborts** (not fixed here; the static placer belongs to the placer
agents, reported to them with these reproducers):

- `grey_s` with preplaced static cells (the boundary endpoint slices, or all static cells in unfixed mode):
  `Assertion failure: entry == nullptr (common/kernel/base_arch.h:156)` in the simulated-annealing refinement after
  the static placer (`ppt_tu/seed2`, `seed3`, `ppt_tucdb/seed1`, `.../grey_s/nextpnr.log`; command line in
  `rv_soc.log`): a bel is bound twice, i.e. the static placer put a cell on a bel a preplaced cell holds.
- module build (`<rm>_n`, every module cell and all static preplaced): `Assertion failure: bel != BelId()
  (common/kernel/nextpnr_types.cc:192)` at router setup, a cell left without a bel (`ppt_tu/seed1/.../add_n`,
  `ppt_tucdb/seed2/.../add_n`).
- The anchor flow's static build has only the anchor LUTs/FFs preplaced (BEL attributes) and works.

## 4. Partition pins against the anchor flow at every seed

### 4.1 What was compared before, and why it was not like for like

- **Timer.** Phase 15/16 ranked the flows with nextpnr's timer as built, where the ICAPE2 pins are untimed. With
  them timed (§4.3) every configuration of both flows is limited by a static ICAPE2 path, as in Vivado.
- **Placement objective.** The builds were placed with the ICAPE2 untimed, so the placer never saw the ICAP path.
- **The RM function differs.** The anchor shell (`rm_shell_native.v`) registers `rd` (32 FDRE) and `ready` inside
  the region; the partition-pin shells (`rm_shell_pp.v`) register only `ready`. So a partition-pin RM does
  static FF -> pins -> RM logic -> pins -> static FF in one cycle, an anchor RM only static FF -> RM FF. rot (the
  barrel shifter, 150 LUTs) loses on that, not on the pins.

### 4.2 Selection of the static and module builds (opt-in keys, build_pr_native)

- `static_try_unfixed`: also build the greybox static with the whole union placement kept (phase 15 "A0"), next to
  the boundary-endpoint-slices mode, and keep the faster (`grey_s_cf0` / `grey_s_cu0` -> `grey_s`, `selected.json`).
- `static_seeds N`, `module_seeds N`: N candidate builds with seeds s, s+1000, ...; `module_place_alts`: extra
  module placement candidates with other placer arguments; `pin_tile_cap`: partition pins per INT tile (default 3).
- The choice is by nextpnr Fmax of the candidate; each candidate is a complete build, so every check runs on the
  selected one unchanged. Off by default: dry runs of every existing design unchanged.

nextpnr timer, ICAPE2 untimed (as phase 15), MHz, xor/andn are equal (static-limited):

| seed | flow | xor / andn | add | rot | evidence |
|---|---|---|---|---|---|
| 1 | anchor flow | 141.16 | 141.16 | 141.16 | `rv_pr_native/router` |
| 1 | rv_ppt, selection (unfixed + 2 static seeds, 3 module seeds) | 175.32 | 153.89 | 152.11 | `pptsel/seed1` |
| 1 | rv_ppt, pin_tile_cap 4 + selection | 175.41 | 167.84 | 153.07 | `pptcap4/seed1` |
| 1 | rv_ppt, `rd` registered (as the anchor shell) + selection | 153.61 | 153.61 | 153.61 | `pptreg/seed1` |
| 2 | anchor flow | 148.48 | 148.48 | 146.54 | `baseline/rv_pr_seed2` |
| 2 | rv_ppt, selection | 157.18 | 152.46 | **144.05** | `pptsel/seed2` (static placer for rot: 145.31, `pptsela`) |
| 2 | rv_ppt, pin_tile_cap 4 + selection | 162.44 | 162.44 | **144.30** | `pptcap4/seed2` |
| 2 | rv_ppt, `rd` registered + selection | 159.44 | 159.44 | 159.44 | `pptreg/seed2` |
| 3 | anchor flow | 158.38 | 158.38 | 153.42 | `baseline/rv_pr_seed3` |
| 3 | rv_ppt, selection | 159.29 | 159.29 | 159.29 | `pptsel/seed3` |
| 3 | rv_ppt, pin_tile_cap 4 + selection | **156.91** | **156.91** | 156.91 | `pptcap4/seed3` |
| 3 | rv_ppt, `rd` registered + selection | **132.59** | **132.59** | **132.59** | `pptreg/seed3` (static path) |

Bold: below the anchor flow. With the ICAP pins untimed no single setting is above the anchor flow at all three
seeds: the static build's Fmax moves by seed in every flow (anchor 141-158, rv_ppt 132-175) and decides most rows.

### 4.3 With the ICAPE2 pins timed (the honest timer)

Re-timed as built (`flow/dfx_retime.py`, hard-block timing on, placement and routing unchanged; nextpnr timer):

| seed | anchor flow (as built) | rv_ppt selection (as built) |
|---|---|---|
| 1 | 104.31 | 118.95 |
| 2 | 110.84 | 129.13 |
| 3 | 108.89 | 117.07 |

Every configuration of a build has the same value (a static ICAPE2 path); `retime/rv_pr_s{2,3}`, `retime/pptsel_s*`.

Built with hard-block timing on, so the HeAP placer sees the ICAPE2 path too (variants `rthb_t` for the anchor flow,
`pp3hb_t` for rv_ppt; same binaries as the re-timing; selection `static_try_unfixed` + `module_seeds 2` for rv_ppt):

| seed | anchor flow (rthb_t, region2v fails, see below) | anchor flow (pp3hb28_t) | rv_ppt (pp3hb_t), endpoints fixed only | rv_ppt (pp3hb_t), selection |
|---|---|---|---|---|
| 1 | 135.48 | 135.15 | 135.50 | **137.59** |
| 2 | 126.01 | 134.99 | 132.07 | **137.61** |
| 3 | 135.56 | 135.06 | 135.56 | **137.55** |

Checks of the pp3hb28_t anchor builds: native_check 20 PASS 0 FAIL at seeds 1 and 2 (seed 3 running), pr_check 6/6;
of the rv_ppt selection builds: native_check (GREY, partpins, proofs not run) 30 PASS 0 FAIL at seeds 1 and 2.

nextpnr timer with ICAPE2 timed; every configuration (xor, andn, add, rot) has the same value in each build; the
critical path is static FF -> `u_icap.RDWRB` (6.43 ns setup in the prjxray-db SDF), e.g. `ppthb/seed1/pp3hb_t/
rot_n/nextpnr.log`. **With the selection, rv_ppt is above the anchor flow at every seed for every RM, and its worst
seed (137.55) is above the anchor flow's best (135.56).** Without the selection it ties at seed 3 and is +0.02 MHz at
seed 1. Checks: anchor builds pr_check 6/6 at each seed; rv_ppt module pairs 6/6 and greybox `--hclk-full-column` 4/4
STATIC IDENTICAL, greybox strict 4/4 differ in the HCLK leaf word only (the unfixed greybox's clock-leaf FF uses the
other leaf, phase 15 §9), partpin_check 4/4, at each of the three seeds. Vivado's timer on these builds: §5.
Cost: the selection builds 2 greybox statics and 2 placements per RM. Wall times (with waits for other agents'
nextpnr runs, so only indicative): rv_ppt 346 / 1053 / 312 s, anchor flow 425 / 183 / 138 s.

### 4.4 `ofx dfx` with `timed = true`

`[dfx] timed = true` (opt-in) builds with the ICAPE2 pins timed: anchors mode uses `rthb_t`; automatic partition
pins use the rv_ppt model (union RM placement, endpoint slices, module-end pin cost, wrap-exit filter, greybox
clock leaf) with `static_try_unfixed` and `module_seeds 2` on variant `pp3hb28_t` (= `pp3hb` + release patch 0028:
without 0028 the greybox build of dfxpp_a50 stops with `Partition pins: no route outside the pblocks ... 'ready'`,
the case 0028 fixes). Check on a copy of `examples/dfxpp_a50` (xc7a50t): `ofx dfx build --run` exit 0,
`ofx dfx verify --run` 12 PASS, 0 FAIL, 2 INFO (`timedrun/`). Without `timed` nothing changes: `ofx dfx build` dry
runs of examples/dfx_a50 and dfxpp_a50 skip every step.

## 5. Where DFX loses against a flat build (nextpnr timer)

The same static RTL built flat (rv_soc with the default `rm_slot` of `designs/rv_soc/sim`, so the RM logic differs:
an `add` with registered outputs), same nextpnr stacks, seeds 1-3 (`flat_nohb/`, `flat_hb/`):

| seed | timer | flat | anchor flow | rv_ppt (best setting of §4) |
|---|---|---|---|---|
| 1 | ICAPE2 untimed (partpin3 binary) | 159.92 | 141.16 | 175.32 / 153.89 / 152.11 |
| 2 | ICAPE2 untimed | 181.39 | 148.48 / 146.54 (rot) | 159.44 (rd registered) |
| 3 | ICAPE2 untimed | 146.20 | 158.38 / 153.42 (rot) | 159.29 |
| 1 | ICAPE2 timed in the build (pp3hb / rthb) | 134.14 | 135.48 | 137.59 |
| 2 | ICAPE2 timed | 133.69 | 126.01 | 137.61 |
| 3 | ICAPE2 timed | 135.30 | 135.56 | 137.55 |

- With the ICAPE2 timed, no DFX-specific loss is visible: every build is limited by the same static path into
  `u_icap.RDWRB` (6.43 ns setup in the prjxray-db SDF), so the region, the pins and the module do not show.
- With it untimed, Fmax depends on the seed by up to 35 MHz in every flow (flat 146-181), more than the differences
  between the flows; one seed per flow does not measure a DFX loss. The anchor flow is below flat at seeds 1 and 2
  (static placement around the pblock with the anchor LUTs/FFs fixed), the partition-pin flow above flat at seeds 1
  and 3. A seed-independent measure needs Vivado's timer without the ICAPE2 paths (§6).

**Correction to the anchor rows of §4.3.** The anchor builds with `rthb_t` (router stack + hard-block draft) route
RM nets out of the region through LUT route-throughs, which region2v cannot follow: `native_check` 4 PASS, 16 FAIL
(region2v FAIL-SIM on all four RMs, e.g. `slot_rd[15]` through `X33Y22` D6; every partial, CRC, simulated load and
byteman result exact; `anchb_native_check_s1.log`). The router stack lacks the pblock-routethru patch (release 0004)
that the partpin3 stack has. Rebuilt on `pp3hb28_t` (partpin3 stack + hard-block draft + 0028): 20 PASS, 0 FAIL at
seed 1 (`anchb28_native_check.log`), pr_check 6/6; nextpnr with ICAPE2 timed seed 1 135.15, seed 2 134.99 MHz (every
RM). `ofx dfx` `timed = true` uses `pp3hb28_t` in both modes.

## 6. Vivado's timer on the DFX builds (exact placement import)

`flow/dfx_exact_src.py` exports each configuration build's own placement (every cell of nextpnr's netlist, LUT pin
locks) and `flow/dfx_exact_vivado.sh` runs `vivado/build_rte.tcl` in "fixed" mode on slot 3: Vivado keeps the
placement, routes, and times at 5 ns (`flow/dfx_exact_table.py`). So these numbers measure our placement with
Vivado's router and timer.

**First result, and why the nextpnr numbers of §4.3 do not carry over.** The anchor flow as built (HeAP, ICAPE2
untimed) gets 100.72 MHz from Vivado (108.72 without ICAPE2 paths; xor, andn, add; rot 102.36). The anchor flow
built with the ICAPE2 timed (`anchb1`, rthb_t) gets **95.15 MHz**, with or without ICAPE2 paths: Vivado's worst
path is FF -> FF reset, 6 LUT levels, 8.13 ns of routing. nextpnr's own timer gave that build 135.48 MHz. With the
ICAPE2 path timed, nextpnr's criticality (relative to the worst path, the 6.43 ns ICAPE2 setup) makes every other
path look uncritical to HeAP, so the logic spreads: the effect Finding 17 measured for the static placer and fixed
there with `--placer-static-crit-quantile`. HeAP has no such option. **So the "honest" nextpnr numbers of §4.3 rank
builds by the ICAPE2 path only; Vivado's timer is the measure.**

The raw table is `python3 flow/dfx_exact_table.py` (one row per exported build: Fmax over all paths, Fmax without
ICAPE2 start/end points, worst path). Everything below is Vivado 2025.2's router and timer on our placement, 5 ns
constraint, Fmax = 1000 / (5 - WNS) MHz, seeds 1-3, the `xor` configuration unless a row says otherwise. Where the
value without ICAPE2 paths differs it is in brackets. `ppt_grey_s_p5` (a greybox static build) cannot be imported:
the greybox leaves the RP outputs undriven and Vivado stops in place_design with DRC NDRV-1.

### 6.1 Old stack: the builds of 2026-11-08 (HeAP, or the static placer with `tu10 + cq02`)

None of these is today's release placer (§6.2). The queue finished in the night of 2026-11-08/09 (40 names).

| build (nextpnr stack) | seed 1 | seed 2 | seed 3 | mean |
|---|---|---|---|---|
| flat rv_soc, HeAP, ICAPE2 timed in the build (`flat_hb`, pp3hb) | 90.04 | 96.08 | 90.78 | 92.30 |
| anchor flow as built, HeAP, ICAPE2 untimed (`router`: what `ofx dfx` builds by default) | 100.72 (108.72) | 101.74 (103.04) | 102.80 (103.63) | 101.75 (105.13) |
| same, `rot` | 100.72 (102.36) | 100.42 | 102.72 (103.55) | 101.29 |
| rv_ppt as built, endpoints fixed (`partpin3`) | 102.57 | 87.85 | not exported | |
| rv_ppt with the selection of §4.2 (`pptsel`) | 102.57 (a) | 96.71 | 102.89 | 100.72 |
| same, `rot` | 102.73 | 96.53 | 102.55 | 100.60 |
| rv_ppt, `rd` registered + selection (`pptreg`) | 93.60 | 100.28 | not exported | |
| anchor flow, HeAP, ICAPE2 timed (`rthb_t`; region2v fails, §5) | 95.15 | 103.85 | 98.83 | 99.28 |
| anchor flow, HeAP, ICAPE2 timed (`pp3hb28_t`) | 94.14 | 97.45 | 94.87 | 95.49 |
| rv_ppt selection, HeAP, ICAPE2 timed (`pp3hb_t`) | 92.82 | 93.53 | 97.33 | 94.56 |
| anchor flow, static placer `tu10 + cq02` (`pp3pl_tu`) | 100.53 | 96.53 | 97.48 | 98.18 |

(a) `pptsel1_xor_n` was not run; the selection kept the partpin3 build at seed 1 (its `rot` result is rv_ppt's to
the path: 102.73, same start and end point, same logic and net delay), so rv_ppt's `xor` value stands in.

- **nextpnr's timer and Vivado's rank these builds in opposite order.** The builds placed with the ICAPE2 timed are
  the best for nextpnr (§4.3: 135-138 MHz) and the worst for Vivado (92.8-97.5 MHz, against 96.7-102.9 for the same
  flows as built). The reason is the one of the first result above (HeAP's criticality relative to the ICAPE2 path).
- **Partition pins against the anchor flow, like for like:** as built, +1.8 % / -4.9 % / +0.1 % at seeds 1 / 2 / 3
  (mean 100.72 against 101.75); without the anchor flow's ICAPE2 paths -5.7 % / -6.1 % / -0.7 %; with the ICAPE2
  timed (`pp3hb_t` against `pp3hb28_t`) -1.4 % / -4.0 % / +2.6 %. Partition pins are not above the anchor flow at
  every seed in any pairing, and the mean is 1 % lower.
- **Cost of the partition against a flat build** (same HeAP stack with the ICAPE2 timed): anchor flow +4.6 % / +1.4 %
  / +4.5 %, rv_ppt +3.1 % / -2.7 % / +7.2 %. No cost shows; the flat build's own seed spread (90.0-96.1) is larger
  than any of these differences. (The flat RM is a registered `add`, §5.)

### 6.2 New stack: the release placer (nextpnr 0001-0039, static placer, `placer_tuning`)

Since 2026-11-09 the release default for a flat build is the static placer with the `placer_tuning` arguments
(cb_all2) on the tuned chipdb, and patch 0039 lets the static placer run with partition pins. `ofx dfx` has not
followed: its variants are still the dev binaries of phases 13-17 (`ofx/project.py`: auto -> `partpin2`, anchors ->
`router`, timed -> `pp3hb28_t`), all HeAP. So §6.1 is what `ofx dfx` builds today, and this section is what it
would build on the release placer.

Builds (`build/dfxgaps/n39/`, runner `n39_run.py`, variant `rel39`): the test install's nextpnr
(`~/ofx-test/prefix-cb2`, patches 0001-0039) and tuned chipdb, `--router2-region-keep-out --placer static -o
hardblock-timing -o dsp-cascade-place` + `ofx/defaults.py` `placer_tuning_args`, `--timing-allow-fail`; rv_ppt
with `static_try_unfixed`. Seeds 1-3 each of: flat rv_soc, the anchor flow (rv_pr, RMs xor/andn/add/rot), rv_ppt.

**The anchor flow does not build on the release stack.** At all three seeds the first replay build (`xor_n`) stops:
`ERROR: Failed to route arc 276.0 of net '$PACKER_VCC_NET', from X0Y0/VCC to X30Y22/SLICE_X0Y0.A6, inside routing
region 'pblock_rm'`. Cause: `-o lut-a6-perm` (release patch 0038) lets a logical input 1-5 of a LUT alone on its
6LUT take the physical A6 pin. The static pass does that for a static net into an input-anchor LUT
(`X30Y22/SLICE_X0Y0.A1/CLBLM_M_A6` in `static.prerouted`); the replay locks the route; the module build then needs
A6 of that LUT held high. Checked: without `-o lut-a6-perm` in every pass the flow completes (`anc_noa6/seed1`,
pr_check 6/6); removing it or `-o lut6-first` from the replay build alone does not help (`dbg/`).

**Fix `docs/drafts/nextpnr-a6perm-pblock.{patch,md}`** (12 lines; release patch 0041 since 2026-11-10 evening, §6.2b): the rule
release patch 0004 has for LUT route-throughs now also covers the A6-for-another-input pip: in a routing-contained
pblock only a net wholly inside the pblock may take it; nets with a partition pin are exempt. Binary
`build/nextpnr-build/a6pb` ("release + a6pb" below). Checks:

- flat rv_soc seed 1: `.frames` identical to the release binary's (`flat_a6pb/s1`);
- rv_ppt seed 1: `grey_s` and the four module builds `.frames` identical to the release binary's (`ppt_a6pb`; only
  the discarded routing of the placement-only `union_p` build differs);
- anchor flow seeds 1-3 (`anc_a6pb`): all builds complete, pr_check 6/6 STATIC IDENTICAL OUTSIDE REGION at every
  seed; native_check (partials gate + CRC + simulated load, byteman = target, region2v sim + proof):
  20 PASS, 0 FAIL at each of seeds 1, 2 and 3 (`native_check_anc_a6pb_s<N>.log`).

rv_ppt on the release binary: every build completes at seeds 1-3; module pairs 6/6 and greybox
`--hclk-full-column` 4/4 STATIC IDENTICAL, partpin_check 4/4 at every seed; greybox strict 4/4 identical at seeds 2
and 3, HCLK leaf word only at seed 1 (as §4.3); the unfixed greybox is selected at every seed. native_check seed 1
(GREY, partition pins, proofs not run): 30 PASS, 0 FAIL. The numbers equal the placer agents' run
`build/dfxfix/dfx/dfxfix_cb` (the pre-release binary), so the release binary reproduces it.

| build (release stack) | timer | seed 1 | seed 2 | seed 3 | mean |
|---|---|---|---|---|---|
| flat rv_soc | Vivado, exact import | 102.82 | 115.53 | 111.37 | 109.91 |
| anchor flow, release + a6pb, `xor` | Vivado, exact import | 119.55 | 112.60 | 120.09 (123.56) | 117.41 (118.57) |
| rv_ppt (partition pins), release, `xor` | Vivado, exact import | 114.40 | 110.57 | 113.13 | 112.70 |
| anchor flow, release + a6pb, `rot` | Vivado, exact import | 111.48 | 111.23 | 109.88 | 110.86 |
| rv_ppt (partition pins), release, `rot` | Vivado, exact import | 114.65 | 110.58 | 113.13 | 112.79 |
| flat rv_soc | nextpnr, tuned chipdb, ICAPE2 timed | 97.96 | 99.31 | 96.34 | 97.87 |
| anchor flow, release + a6pb, xor/andn/add (rot) | nextpnr, same | 96.78 (89.69) | 93.62 (89.07) | 100.85 (83.40) | 97.08 |
| rv_ppt, release, xor/andn/add (rot) | nextpnr, same | 100.42 (92.02) | 100.40 (98.12) | 92.91 (92.91) | 97.91 |

- **The release placer carries over to DFX builds.** Against the old stack as built (§6.1), same timer: anchor flow
  101.75 -> 117.41 MHz mean (+15.4 %), rv_ppt 100.72 -> 112.70 (+11.9 %), flat 92.30 -> 109.91 (+19.1 %).
- **Partition pins against the anchor flow, per seed.** `xor`: -4.3 % / -1.8 % / -5.8 % (mean 112.70 against
  117.41, -4.0 %): below the anchor flow at every seed. `rot`: +2.8 % / -0.6 % / +3.0 % (mean 112.79 against 110.86,
  +1.7 %). The slower of the two configurations, which is what one clock for every RM has to meet: rv_ppt 114.40 /
  110.57 / 113.13, anchor flow 111.48 / 111.23 / 109.88 (+2.6 % / -0.6 % / +3.0 %). Neither flow is above the other at
  every seed.
- **What limits each flow.** rv_ppt: the same static CPU path in every configuration (FF -> FF set/reset, 9 logic
  levels, 5.0-5.5 ns of routing), so `xor` and `rot` time alike (at seed 3 to the picosecond): the module does not
  show. Anchor flow: `xor` is limited by a static path too (7 or 9 levels), `rot` by the path into the RM's `rd`
  register (static FF -> anchors -> barrel shifter -> `u_rm.q_rd`, 7 levels, 7.1-7.5 ns of routing). The shells differ
  as in §4.1: the anchor RM registers `rd`, which splits the path for a small RM and adds the anchor LUT hop for a
  deep one.
- **Cost of the partition against the flat build, per seed:** rv_ppt +11.3 % / -4.3 % / +1.6 % (mean +2.5 %), anchor
  flow +16.3 % / -2.5 % / +7.8 % (mean +6.8 %). No cost shows on this design; the flat build's seed spread
  (102.8-115.5) is larger than the differences. (The flat RM is a registered `add`, §5.)
- **nextpnr's timer does not rank them:** on the tuned chipdb the three flows are within 1 % of each other in the mean
  (97.87 / 97.08 / 97.91) and the per-seed order differs from Vivado's at every seed.
- Not run on Vivado: `andn`/`add` (exported for rv_ppt: `n39ppt<N>_add_n_p5`) and the release binary's first-pass
  anchor builds (`n39anc<N>_xor_a_p5`; `build/dfxgaps/n39/queue_later.txt`).

### 6.2b Release patches 0040 / 0041 and `[dfx] stack = "release"` (2026-11-10 evening)

The draft fix is in the release series as patch 0041, together with 0040 (CARRY4 DI -> O/CO timing arcs in every
chipdb); release regression on the test install `~/ofx-test/prefix` (docs/wip/release-0040.md). The builds of §6.2
were repeated on that install (`build/rel0040/dfx/`, runner `build/rel0040/dfx_run.py`, variant `rel41`, the same
arguments as §6.2, `--timing-allow-fail`, 100 MHz constraint):

- anchor flow (rv_pr, xor/andn/add/rot), seeds 1-3: every build completes on the release binary itself, pr_check 6/6
  STATIC IDENTICAL OUTSIDE REGION at every seed; native_check 20 PASS 0 FAIL at each of seeds 1, 2 and 3 (`build/rel0040/dfx/native_check_anc_s<N>.log`); rv_ppt seed 1: 30 PASS 0 FAIL.
- rv_ppt, seeds 1-3: every build completes; module pairs 6/6 and greybox `--hclk-full-column` 4/4 STATIC IDENTICAL,
  partpin_check PASS at every seed; strict greybox identical at seeds 2 and 3, HCLK leaf word only at seed 1 (as §6.2).
- 0041 alone changes nothing on a flat build: release binary 0041 with the tuned chipdb of the 0039 install, rv_soc
  seed 1, `.frames` sha256-identical to `build/dfxgaps/n39/flat/s1` (`build/rel0040/flat41_old_s1.out`).

nextpnr's timer on the tuned chipdb, MHz at the 100 MHz constraint, seeds 1 / 2 / 3 (0039 install -> 0041 install;
the difference is the carry DI arcs, which the timer and the router now see):

| build | 0039 install (§6.2) | 0041 install |
|---|---|---|
| flat rv_soc | 97.96 / 99.31 / 96.34 | 99.13 / not run / not run |
| anchor flow, xor/andn/add | 96.78 / 93.62 / 100.85 | 94.02 / 89.57 / 94.82 |
| anchor flow, rot | 89.69 / 89.07 / 83.40 | 90.44 / 84.53 / 85.38 |
| rv_ppt, slowest configuration | 92.02 / 98.12 / 92.91 | 90.53 / 94.42 / 96.81 |

**`ofx dfx` stays on the old variants by default; the release stack is opt-in with `[dfx] stack = "release"`.**
On nextpnr's timer the release stack misses rv_pr's 10 ns clock at all three seeds (table above: 94.02 / 89.57 /
94.82 MHz, FAIL at 100 MHz), so as the default it would fail `ofx dfx build` on examples/rv_pr; the timing gate
was not relaxed and the example clock not slowed. nextpnr's timer is the pessimistic one here: Vivado's timer on the
0039-install placements of the same builds reads 119.55 / 112.60 / 120.09 MHz for `xor` and 111.48 / 111.23 / 109.88
for `rot` (§6.2, exact import at 5 ns; not repeated on the 0041 install), against 100.72 / 101.74 / 102.80 for the
old stack (§6.1), which passes the gate on the stock chipdb's uncalibrated timer with the ICAPE2 untimed. So the
default keeps the placement that Vivado reads as the slower one, because the timer on the tuned chipdb reads this
design 15-25 % below Vivado, not because the release placement is worse.

`stack = "release"` (`ofx/defaults.py` `dfx_release`): the install's nextpnr with `--router2-region-keep-out
--placer static`, the `[build]` nextpnr options (`-o hardblock-timing -o dsp-cascade-place`) and
`placer_tuning_args` on the tuned chipdb; builds go to `build/dfx/release/`. It needs an install with patches 0039
and 0041 (read from BUILD-INFO), the calibrated part (xc7a35t-1) and one partition; otherwise `ofx dfx build` stops
with the reason. Checked in a repo copy linked to the test install (`build/rel0040/ofx_dfxrel.sh`, logs
`build/rel0040/ofxrel/`): examples/rv_pr + `stack = "release"` at 10 ns stops in the first build (`xor_a`: 94.02 MHz,
FAIL at 100 MHz, the number of the runner above); the same project at 12.5 ns: `dfx build` exit 0 (94.02 MHz, PASS
at 80 MHz), `dfx verify --run` 10 PASS 0 FAIL, `timing --dfx` PASS. Not done: DFX seed retries in the style of
`seeds = "auto"` (they would not have helped rv_pr: all three seeds miss), `partpins = "auto"` through `ofx` on the
release stack (the flow itself: rv_ppt above), several partitions.

### 6.3 Vivado's own DFX build of the same design (phase 16 §4, first run)

`vivado/run_dfx_rv.sh dfx_rv_p5 5.0`: Vivado's DFX flow (synth_design, opt_design, place_design, route_design, no
phys_opt; pblock `SLICE_X12Y100:SLICE_X15Y149`, the rv_ppt shell, HD.RECONFIGURABLE; static implemented with `xor`,
locked, then andn/add/rot/greybox) at the same 5 ns constraint, one run. pr_verify: all four additional
configurations compatible with the first. (The first attempt built `xor` and the greybox only: cmd.exe split the RM
list at the commas. The script now passes it with `:`; the records of that attempt are `xoronly_*`.)

Fmax in MHz, Vivado's timer on both sides; ours is Vivado's router and timer on our placement (release stack, seeds
1 / 2 / 3), so the right-hand columns still contain Vivado's routing:

| configuration | Vivado DFX, all paths | Vivado DFX, without ICAPE2 paths | open rv_ppt | open anchor flow (+ a6pb) |
|---|---|---|---|---|
| xor | 138.41 (FF -> `u_icap/RDWRB`) | 157.50 (through the RM) | 114.40 / 110.57 / 113.13 | 119.55 / 112.60 / 120.09 |
| andn | 138.41 | 157.85 (through the RM) | not run | not run |
| add | 138.41 | 139.08 (through the RM) | not run | not run |
| rot | 117.05 (through the RM) | 117.05 | 114.65 / 110.58 / 113.13 | 111.48 / 111.23 / 109.88 |
| greybox | 138.41 | 163.83 (static) | not importable | - |

| | Vivado DFX | open rv_ppt, release stack, seed 1 |
|---|---|---|
| RM LUTs in the pblock: xor / add / rot | 42 / 42 (+ 8 CARRY4) / 136 | 32 / 32 (+ 8 CARRY4) / 150 (+ 2 CARRY4) |
| partial bitstream, every configuration | 59,272 bytes | 59,272 bytes |
| partition pins | 109 (pr_verify) | 108 |
| build time | 936 s: synthesis 211, implementation 570 (xor with static 176, andn 113, add 86, rot 140, greybox 55), pr_verify 29, 5 bitstreams 126 | flow wall 839 s (9 nextpnr runs, with waits for other jobs; bitstreams and checks not included) |

- **The slowest configuration** (what the design can be clocked at with any RM loaded): Vivado 117.05 MHz (`rot`);
  open rv_ppt 114.40 / 110.57 / 113.13 over xor and rot (mean 112.70, 96 % of Vivado), anchor flow 111.48 / 111.23 /
  109.88 (mean 110.86, 95 %).
- **The static part is where we lose.** With a small RM Vivado's build is limited by the ICAPE2 path (138.41) or, without
  it, by the path through the RM (157.50); ours by a static CPU path at 110-120 MHz: 81 % (rv_ppt) and 85 % (anchor
  flow) of Vivado over all paths, 72 % and 75 % without the ICAPE2 paths. For the flat design the same ratio is 78 %
  (cb_all2, 6 seeds, against 148.8 MHz without ICAPE2; docs/RESUME.md), so DFX builds are not further from Vivado
  than flat builds are.
- Same partial size to the byte. Vivado counts 10 more LUTs in the pblock for `xor` and `add` and 14 fewer for `rot`,
  and one more partition pin (109 against 108; which one was not traced; our clock is not a partition pin, phase 15
  §4).
- One Vivado seed and one constraint (5 ns); a 10 ns run is not done.

### 6.4 Decision on the partition-pin default

**Partition pins stay opt-in; the anchor flow stays the default** (`ofx dfx` `partpins = "anchors"`).

- The condition set in docs/dfx-vs-vivado.md (partition pins above the anchor flow at every seed on Vivado's timer)
  is not met on either stack. Old stack, `xor`: +1.8 % / -4.9 % / +0.1 % (mean -1.0 %). Release stack: `xor` -4.3 % /
  -1.8 % / -5.8 % (below at every seed), `rot` +2.8 % / -0.6 % / +3.0 %, the slower of the two configurations +2.6 % /
  -0.6 % / +3.0 % (mean +1.7 %). Neither mode wins at every seed: the anchor flow is faster with a small RM, partition
  pins with a deep one, and the differences (up to 6 %) are of the size of the seed spread of one flow (anchor `xor`
  112.6-120.1).
- The partition itself costs nothing measurable against a flat build in either mode (§6.1, §6.2), so the choice is
  not about a DFX penalty.
- What partition pins do give is unchanged: no anchor cells (108 LUT + 32 FF fewer per module), outputs not
  registered in the region, the boundary as in Vivado's flow, HD.PARTPIN constraints. A project that wants those
  sets `partpins = "auto"`.
- The release placer in `ofx dfx`: `nextpnr-a6perm-pblock` is release patch 0041, and `[dfx] stack = "release"`
  selects the release stack (§6.2b). It is not the default: on nextpnr's timer it misses rv_pr's 10 ns clock at
  seeds 1-3. Without the option `ofx dfx` builds what §6.1 measured.
- Limits of the measurement: one design (rv_soc, one 4x50-slice pblock), three seeds, RMs xor and rot; the two
  shells differ in the `rd` register.
