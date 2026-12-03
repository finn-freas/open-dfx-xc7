# dfxrr: critical re-route in DFX builds (A) and placer nondeterminism (B)

Started 2026-11-15 01:45. Scratch: `build/dfxrr/` only. Nothing installed, nothing pushed, ofx gate unchanged.

## Binaries (pinned at start, `build/dfxrr/hashes_start.txt`)
- installed nextpnr `~/ofx-test/prefix/bin/nextpnr-himbaechel` sha 3f7cea47 (= release 0047, = build/r47/bin/nextpnr-rel47);
  copy `build/dfxrr/bin/nextpnr-rel47` used for every dfxrr run with "0047" in it (DFX runs, B repeats, FASM refs).
- my builds (build/dfxrr/nextpnr-build from build/src/nextpnr-dfxrr): `nextpnr-fftfix` sha 1fc091f8 (= the B
  draft), `nextpnr-fftdiag` sha f710f077 (0047 + env-gated diagnostics, not a draft). Installed binary still
  3f7cea47 at the end (checked).
- installed tuned chipdb xc7a50t sha 795bcabe; copy `build/dfxrr/bin/tuned-xc7a50t.bin` (same file the r47 DFX runs used).

## A. Does critReroute break DFX builds?
Harness `build/dfxrr/dfx_run.py` (= build/r47/dfx_run.py with the binary and chipdb pinned, the release args frozen,
on/off switch) + `build/dfxrr/dfx.sh` (build, then native_check, then `build/dfxrr/summ.py`).

### Reading of the r47 failure before any run (r47 artifacts, read only)
The three "failures" in build/r47/dfx/summary.txt for rv_ppt seed 1 are harness artifacts:
1. "RM pips outside the region 7278 / 7284 / 6611": build/r47/dfx.sh prints the LAST `pips_outside_region` of each
   pips log. For add_n / rot_n that is the `rm` class line (0). xor_n, andn_n and grey_s have no rm-internal nets
   (xor/andn are combinational between partition pins, grey is empty), so the last line is the `boundary` class:
   the locked static part of the 101-108 crossing nets, outside the region by construction. The same 7278 appears on
   add_n's boundary line. Per class: static pips in region 0 and rm pips outside 0 in all 6 builds.
2. "pr_check 10 / 14": the 4 failing checks are the plain `grey_s vs <module>` ones. rv_ppt has `grey_clock_leaf`
   (the greybox owns the region's HCLK leaf), so the plain check reports the HCLK word 50 of 3 CLB_IO_CLK frames as
   FOREIGN-WORDS; build_pr_native.py runs the `--hclk-full-column` check for exactly these pairs, and those pass 4/4.
   Module pairs 6/6. This is the documented rv_ppt state (phase 17: STATIC IDENTICAL 6/6 + greybox 4/4).
3. "native_check 4 PASS / 16 FAIL": dfx.sh ran native_check with the anchor-flow defaults. region2v then looks for
   `rm_shell_native.v`, which a partition-pin build does not have (FileNotFoundError in r2v_full_*.log), so every
   region2v fails (all four RMs, not only rot/add). The partials themselves passed: gate + CRC + simulated load exact,
   byteman = target 0 frames differ, 12/12. rv_ppt needs `GREY=grey_s PARTPINS=static_pp.json
   STATIC_PIPS=static_pp.prerouted SHELLV=rm_shell_pp.v` (docs/phase15-partpin-timing.md table).
partpin_check of the r47 run: 4/4 builds with outside route == locked route.

### Code reading (0047 patch, router2.cc)
The pass only touches arcs with `contain_region == -1 && part_pin == WireId()` (cr_arc_is_eligible), and every hop
goes through the main router's `hop_allowed_for_arc` (region keep-out for static arcs). So module arcs are never
re-routed and static arcs obey the same keep-out as in the main routing.

### Runs (fresh dirs, same binary + chipdb, rv_ppt seed 1, 01:48-02:25)
`bash build/dfxrr/dfx.sh ppt 1 off dfxrr_ppt_off` and `... on dfxrr_ppt_on` in parallel (2 nextpnr jobs), summary
`build/dfxrr/dfx/summary.txt`:
| check | control (no pass) | with critReroute=3 |
|---|---|---|
| build | exit 0 | exit 0 |
| static pips in region / rm pips outside (6 builds) | 0 / 0 everywhere | 0 / 0 everywhere |
| pr_check module pairs (plain) | 6/6 | 6/6 |
| pr_check greybox vs module, `--hclk-full-column` | 4/4 | 4/4 |
| pr_check greybox vs module, plain (HCLK word 50, expected to differ) | 0/4 | 0/4 |
| partpin_check (outside route == locked route) | 4/4 | 4/4 |
| native_check with GREY/PARTPINS/STATIC_PIPS/SHELLV | **30 PASS / 0 FAIL** (region2v SIM+PROVED 16/16 module targets) | **30 PASS / 0 FAIL** |
| re-routes kept | - | greybox static 98 (241 searched), union 111; 0 eligible in module builds |
| nextpnr Fmax static (grey_s / modules) / rot | 113.47 / 113.47 | 117.18 / 112.68 |

The "on" run is the r47 run: its `.frames` equal build/r47/dfx/ppt/seed1/r47 for grey_s, xor_n, andn_n, add_n, rot_n
(5/5 sha-identical). The bitstreams r47 reported as failing pass every check once the checks are invoked as the
partition-pin flow needs.

The r47 harness on the CONTROL (no pass): `bash build/dfxrr/oldnc.sh dfxrr_ppt_off` (native_check with NAT only, as
build/r47/dfx.sh, and its summary lines; `build/dfxrr/dfx/summary_oldform.txt`) gives exactly the r47 "failure"
without the pass: pr_check "10 of 14", pips "7284 / 6611 / 7278" on andn_n / grey_s / xor_n, native_check 4 PASS /
16 FAIL (region2v FileNotFoundError rm_shell_native.v). So the harness, not the pass, produced it.

**Verdict A: the pass does not break DFX builds; the r47 "failure" was the harness (summary parsing + native_check
invoked with anchor-flow inputs).** No nextpnr change is needed, so no draft patch for A. The gate in ofx/defaults.py
(dfx_release sets crit_reroute off) is left as is; lifting it is the reviewer's call. Evidence for lifting it:
rv_pr anchor flow seeds 1-3 with the pass (r47: pr_check 6/6, native_check 20/0 each), rv_ppt seed 1 here, rv_ppt
seeds 2-3 with the pass (below).

## B. Placer nondeterminism

### Cause (code + reproducer): a data race on the shared Ooura FFT tables in placer_static's first step
`StaticPlacer::update_gradients` runs `compute_density(g); run_fft(g);` for every cell group in parallel
(`pool.run(groups.size(), ...)`, groups COMB / FF / RAM / DSP on xc7). Every group's `run_fft` passes the SAME
`work_area_fft` (Ooura `ip`) and `cs_table_fft` (Ooura `w`) to ddct2d / ddsct2d / ddcst2d. Those arrays are zeroed in
`prepare_density_bins` and the cos/sin tables are built lazily inside the first transform:
`ddct2d` checks `ip[0]` / `ip[1]`, and `makewt()` stores `ip[0] = nw` (and `makect()` stores `ip[1] = nc`) BEFORE
it fills the table (3rdparty/oourafft/fftsg.cc:679, :757). A second group that enters ddct2d while the first is
filling sees ip[0] / ip[1] already set, skips the init and transforms with a partly written table. That only can
happen in the very first `update_gradients` call (the tables are complete afterwards), i.e. exactly in
`initialise()`: the "initial density penalty" (= wirelength / density-force sum) and the first "next steplen" are
the first numbers to change, which is what both sightings show (bram s1: penalty 0.000026 vs 0.000021 in every other
run, steplen 1.017707 vs 1.534505; hft_tick: steplen 1.370914 vs 1.375870). The density is the only FFT-dependent
term; nothing else in the first step is threaded with shared writes (update_nets / wirelen_grad write per index).

Standalone reproducer `build/dfxrr/detB/fftrace/repro.cc` (nextpnr's own fftsg.cc / fftsg2d.cc, the run_fft
sequence, G threads started together on shared fresh tables, compared bitwise with a serial transform):
| m | groups | trials | trials with a wrong group result |
|---|---|---|---|
| 256 | 4 | 2000 | 92 (4.6 %) |
| 128 | 4 | 2000 | 48 (2.4 %) |
| 256 | 6 | 2000 | 60 (3.0 %) |
| 256 | 4, tables built serially first | 2000 | **0** |
In nextpnr the rate is lower: the pool's workers wake one by one through the mutex and each first runs
compute_density over all cells, so two groups rarely reach the ~1-2 us init window together; a thread descheduled
inside makewt/makect (heavy load, WSL vCPU preemption) widens the window. Both sightings were under heavy load.

### Fix (draft, not installed): `docs/drafts/nextpnr-placer-static-fft-init.patch` (+6 lines)
Build the tables once, serially, at the end of `prepare_density_bins` (one ddct2d on a zero m x m scratch array).
Worktree `build/src/nextpnr-dfxrr`, branch dfxrr, commit d88dcfe6 on d493c819 (the 0047 release commit, tree
a8ea2af6); binary `build/dfxrr/bin/nextpnr-fftfix` (sha 1fc091f8, build/dfxrr/nextpnr-build, same cmake options as
r47). The tables it builds are the ones the first transform would have built, so a run that did not hit the race
is unchanged.

FASM proof against the installed 0047 binary (same command, `run1.sh ... full`, no-option release-placer args of the
r47i_c2 proofs, pinned tuned chipdb, seed 1, comment lines excluded):
| design | 0047 (3f7cea47) | fftfix (1fc091f8) |
|---|---|---|
| bram | 07c290efb89c, 143.80 MHz | 07c290efb89c IDENTICAL |
| rv_soc | 4818b8bcdb80, 121.92 MHz | 4818b8bcdb80 IDENTICAL |
| hft_tick (4 ns) | 574b0a92d880, 89.12 MHz | 574b0a92d880 IDENTICAL |

### Repeats with the installed binary (results `build/dfxrr/detB/results.tsv`)
- `run1.sh` = the identical nextpnr command (frozen inputs build/dfxrr/detB/in, pinned binary + chipdb), place mode
  (`--no-route`, hash of every cell's NEXTPNR_BEL).
- 0047, threads 8, 2 jobs of mine + other agents (load 11-28): bram 6/6 identical (penalty 0.000021, steplen
  1.534505, place hash 14b08b8df7b5), hft_tick 6/6 identical (steplen 1.375870, dc38e78c1183). 0 divergences in 12.
- Diagnostic binary `build/dfxrr/bin/nextpnr-fftdiag` (0047 + env-gated check, NOT a draft; source
  build/dfxrr/detB/placer_static.diag.cc): `NPNR_FFT_RACE_CHECK=1` re-runs each group's run_fft serially with
  private fresh tables after the first parallel call, compares bitwise, logs the count and restores the parallel
  result (so the run stays the 0047 run); `NPNR_FFT_STOP_AFTER_INIT=1` exits after the first-step line (4-20 s per
  repeat); `NPNR_FFT_SERIAL_INIT=1` applies the fix. Other agents' load was present throughout (load average 11-28
  on 16 cores).

| design | threads | fix | my parallel jobs | runs | race detected | first step off the common value | both |
|---|---|---|---|---|---|---|---|
| bram | 1 | no | 1-2 | 30 | 0 | 0 | 0 |
| bram | 2 | no | 1-2 | 50 | 0 | 0 | 0 |
| bram | 4 | no | 1-2 | 50 | 0 | 0 | 0 |
| bram | 8 | no | 1-2 | 101 | 0 | 0 | 0 |
| bram | 16 | no | 1-2 | 50 | 0 | 0 | 0 |
| hft_tick | 8 | no | 1-2 | 30 | 1 | 1 | 1 |
| hft_tick | 8 | no | 4 (load experiment) | 400 | 3 | 3 | 3 |
| hft_tick | 8 | **yes** | 4 (interleaved with the 300 runs above) | 400 | 0 | 0 | 0 |
The 4 hits (hft_tick, race check / penalty / steplen against the common 2.76725837e-06 / 1.375870):
FF 3.029e-06 / 1.372597; COMB+RAM 7.408e-06 / 1.240161; RAM 2.767e-06 / 1.372781; DSP 2.767e-06 / 1.374187 (each
hit group: all 3 x 256 x 256 field values differ from the serial transform). The perturbed steplens are the same
kind of value as the history's outliers (1.370914, and the cal2 hft_tick runs at 1.375740 / 1.375824 / 1.375834 in
the bench logs).

Reading: every first-step divergence seen (4) coincides with a detected race and every detected race diverged (4/4);
no divergence without a race in 1111 diagnostic runs (711 without the fix, 400 with it). Rate: hft_tick 4 / 430 = 0.9 % without the fix, 0 / 400 with it (this
count alone is weak, Fisher p about 0.07 one-sided; the fix's effect is by construction: after the serial build the
transforms only read the tables). bram: 0 / 281 here, 1 known in history. Threads: with 1 thread the pool runs the
groups one after another, so no race is possible; at 2-16 threads the bram rate was too low to compare; the load
experiment (4 of my jobs) did not raise the hft rate (3/400 against 1/30). History (`python3 build/dfxrr/detB/hist.py
<design>_p5|hft_tick_p4`, read-only scan of build/qor/oxc7 runs grouped by the arguments that can affect the first
step): 2 off-mode runs in 340 (bram 1/61, hft_tick 1/67, rv_soc 0/88, rv_big 0/47, rv_mul 0/77) = the two sightings.

### Wall-clock caps (the backlog's `crptime`)
Not the cause of these divergences (they happen in placer_static's first step, before sa-refine). Two caps exist in
himbaechel/uarch/xilinx/sa_refine.cc: `crptime` (crp pass, default 300 s; the pass takes 2-8 s on the bench designs)
and `time` (SA, default 900 s; hft_tick's SA took 154-200 s under load here, 22 % of the cap). A run that reaches
either becomes machine-speed dependent. Proposed (not implemented): replace both by work limits, i.e. crp by a
candidate-evaluation count (crp_eval is already counted) and SA by its temperature count (`temps`, default 300,
already there) or a move count, with the wall clock kept only as a logged warning.

### Verdict B
Cause: data race on the shared FFT tables in placer_static's first parallel run_fft (code, standalone reproducer,
and a 4/4 match between detected races and divergent runs inside nextpnr). Fix: draft
`docs/drafts/nextpnr-placer-static-fft-init.patch` (+6 lines), FASM-identical to 0047 on bram / rv_soc / hft_tick
seed 1. Not installed; the roadmap's "reproducible builds: ok" needs this patch to be true (rate about 1 % per run on
hft_tick under load).

## A, seeds 2 and 3 with the pass (evidence for lifting the gate)
`bash build/dfxrr/dfx.sh ppt 2|3 on dfxrr_ppt_on`:
| seed | pips (static in region / rm outside) | pr_check plain / hclk | partpin_check | native_check | re-routes kept (grey_s) | Fmax static / rot |
|---|---|---|---|---|---|---|
| 2 | 0 / 0 | 10/10, 4/4 | 4/4 | 30 PASS / 0 FAIL | 80 | 118.75 / 100.62 |
| 3 | 0 / 0 | 10/10, 4/4 | 4/4 | 30 PASS / 0 FAIL | 89 | 121.70 / 111.82 |
(At seeds 2-3 the plain greybox checks pass too: the HCLK leaf word differs only at seed 1, as phase 17 notes.)
No-pass controls were not run at seeds 2-3, so these rows say nothing about the pass's Fmax effect there.

## Not verified
- The `ofx dfx` CLI path with the pass on rv_ppt (only build_pr_native through the harness). r47's cli stage ran
  `ofx dfx` on rv_pr, dfx_a50, dfxpp_a50, dfx_vhdl with the pass: verify 10/0 each.
- rv_pr (anchor flow) with the pass was not rerun here (r47: seeds 1-3 pr_check 6/6, native_check 20/0, read from
  build/r47/dfx/summary.txt, whose anchor-flow checks use the right inputs).
- The draft was not built into the shared prefix or run through release_regress.

## Resume commands
```bash
cd ~/open-dfx-xc7
cat build/dfxrr/dfx/summary.txt build/dfxrr/dfx/summary_oldform.txt         # A
bash build/dfxrr/dfx.sh ppt SEED on|off TAG                                  # one DFX run + correct checks
cat build/dfxrr/detB/results.tsv                                             # B, every run
build/dfxrr/detB/fftrace/repro 256 4 2000 [fixed]                            # B reproducer
NPNR_FFT_RACE_CHECK=1 NPNR_FFT_STOP_AFTER_INIT=1 bash build/dfxrr/detB/run1.sh dfxrr_x hft_tick \
  $PWD/build/dfxrr/bin/nextpnr-fftdiag 8 place                               # one diagnostic repeat
python3 build/dfxrr/detB/hist.py hft_tick_p4                                 # history scan
```

## Disk / cleanup (end of run)
Deleted my derived bulk: byteman outputs, routed/linked JSONs over 1 MB in build/dfxrr/dfx (checks kept),
build/region2v/check/dfxrr_* (96 dirs, 119 MB), build/dfxrr/nextpnr-build (rebuild: `bash build/dfxrr/np_build.sh`
on the clean worktree build/src/nextpnr-dfxrr at d88dcfe6). Kept: binaries in build/dfxrr/bin (fftfix, fftdiag,
rel47 copy, chipdb copy), logs, .frames, partials, results.tsv; build/dfxrr is 847 MB. C: 228 GB free.
