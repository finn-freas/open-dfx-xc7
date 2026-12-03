# WIP: DFX toward Vivado parity (session of 2026-11-10, 11:45-16:00; nothing running at the end)

Results: docs/phase17-dfx-quality.md §6.1-6.4 (written), docs/dfx-vs-vivado.md (rows 6, 15, next steps, table of
rows that are not plain done), docs/phase16-dfx-gaps.md §4 (pointer), docs/drafts/nextpnr-a6perm-pblock.{patch,md}.
Nothing on hardware. Every Fmax names its timer.

## Done in this session

1. **Leftover runners of 2026-11-08: none alive** (`job_exactp/q2/q3.sh`, `job_reg3.sh` had ended; no lock left).
2. **Old-stack exact-import table: complete** (40 names; `ppt_grey_s_p5` cannot be imported: greybox outputs
   undriven, Vivado DRC NDRV-1). Old stack = HeAP dev binaries or pp3pl_tu, which is still what `ofx dfx` builds
   (`ofx/project.py` variants partpin2 / router / pp3hb28_t).
3. **Release-stack builds** (`build/dfxgaps/n39/`; nextpnr 0001-0039 of `~/ofx-test/prefix-cb2`, tuned chipdb,
   static placer + placer_tuning args, hardblock-timing), seeds 1-3: flat rv_soc, rv_ppt, anchor flow.
   - rv_ppt: builds at s1-3; module pairs 6/6, greybox `--hclk-full-column` 4/4, partpin_check 4/4 at each seed;
     native_check s1 30 PASS 0 FAIL (`n39/native_check_ppt_s1.log`).
   - **Anchor flow fails on the release binary** at s1-3 (`xor_n`: `$PACKER_VCC_NET` cannot reach an anchor LUT's A6;
     `-o lut-a6-perm` put a static net on that pin in the static pass). Draft fix
     `docs/drafts/nextpnr-a6perm-pblock.patch` (worktree `build/src/nextpnr-a6pb`, binary
     `build/nextpnr-build/a6pb`): anchor flow s1-3 builds, pr_check 6/6 at each seed, native_check 20 PASS 0 FAIL at
     s1, s2, s3; flat s1 and rv_ppt s1 (grey_s + 4 modules) `.frames` identical to the release binary.
4. **Vivado's timer, exact import, 5 ns, seeds 1 / 2 / 3 (MHz), release stack:**
   - flat 102.82 / 115.53 / 111.37 (mean 109.91)
   - rv_ppt xor 114.40 / 110.57 / 113.13 (112.70); rot 114.65 / 110.58 / 113.13 (112.79)
   - anchor flow + draft fix: xor 119.55 / 112.60 / 120.09 (117.41); rot 111.48 / 111.23 / 109.88 (110.86)
   - old stack for reference: anchor as built 100.72 / 101.74 / 102.80, rv_ppt 102.57 / 96.71 / 102.89, flat (HeAP,
     ICAPE2 timed) 90.04 / 96.08 / 90.78.
   - full table: `python3 flow/dfx_exact_table.py` (copy: `build/dfxgaps/n39/exact_table.md`, 55 rows).
5. **Decision: partition pins stay opt-in.** Against the anchor flow on the release stack: xor -4.3 % / -1.8 % /
   -5.8 %, rot +2.8 % / -0.6 % / +3.0 %; old stack xor +1.8 % / -4.9 % / +0.1 %. Not above at every seed anywhere.
   Cost of the partition against flat: rv_ppt +11.3 % / -4.3 % / +1.6 %, anchors +16.3 % / -2.5 % / +7.8 % (xor).
6. **Vivado's own DFX build of the design** (`dfx_rv_p5`, Vivado's timer on its own placement, 5 ns, one run): xor /
   andn / add 138.41 MHz over all paths (157.50 / 157.85 / 139.08 without ICAPE2), rot 117.05, greybox 163.83 without
   ICAPE2; pr_verify 4/4 compatible; partial 59,272 B (ours the same); 936 s. `vivado/run_dfx_rv.sh` /
   `build_dfx_rv.tcl` fixed (cmd.exe split the RM list at commas).
7. Regression for what changed: no file under flow/ or ofx/ changed, so `flow/regress.sh` was not rerun (dry run
   only is its default). The draft nextpnr patch was checked with the DFX checks named above (STATIC IDENTICAL,
   partpin_check, native_check incl. region2v simulation and proofs, frames no-op on flat and rv_ppt).

## Open, with commands

- DONE 2026-11-10 evening (docs/wip/release-0040.md): release patches 0040 (carry-DI arcs) + 0041 (a6perm-pblock),
  release regression, `[dfx] stack = "release"` (opt-in; the default stays on the old variants because the release
  stack misses rv_pr's 10 ns clock on nextpnr's timer at seeds 1-3, phase 17 §6.2b). The item as it was:
  Draft `nextpnr-a6perm-pblock` into the release series (would be 0040): apply
  `docs/drafts/nextpnr-a6perm-pblock.patch` to the release tree, rebuild the test install, run
  `install/release_regress.sh`; then point `ofx/project.py` `variants` / `timed_variants` at the release binary and
  rerun `ofx dfx build` + `ofx dfx verify --run` on examples/dfx_a50 and examples/dfxpp_a50. Needs the owner of the
  release series (user decision, as for 0001-0039).
- More exact rows (each ~10 min of Vivado once a slot is free), one Vivado job at a time:
  `cat build/dfxgaps/n39/queue_later.txt > build/dfxgaps/n39/queue.txt; rm -f build/dfxgaps/n39/queue.final build/dfxgaps/n39/viv.stop;
  setsid nohup bash build/dfxgaps/n39_master.sh >> build/dfxgaps/n39/viv.log 2>&1 &`
  (names: `n39anc<N>_xor_a_p5`; add `n39ppt<N>_add_n_p5` by hand; finished names are skipped; stop after the running
  job with `touch build/dfxgaps/n39/viv.stop`).
- Vivado's DFX build at 10 ns: `bash vivado/run_dfx_rv.sh dfx_rv_p10 10.0` (<= 900 s per batch, resumes).
- Rebuild any n39 build: `bash build/dfxgaps/n39_jobs3.sh KIND SEEDS` with KIND = flat | ppt | anc (release binary,
  fails) | anc_a6pb | ppt_a6pb | flat_a6pb | anc_noa6; exports `bash build/dfxgaps/n39_export.sh`; checks
  `bash build/dfxgaps/n39_nc.sh anc_a6pb|ppt SEED`. `OFX_MAX_NEXTPNR=6`, at most 2 chains of this workstream.
- Other rows that can move offline: table at the end of docs/dfx-vs-vivado.md.
