# WIP: selective forms of the critical-bel repair (started 2026-11-11 ~07:05)

Brief: the repair (`-o crit-bel-repair`, docs/wip/pcr-adopt.md) lost on hft_tick on the old timing data. Find out
whether a more selective form (relative window, cap, over-constraint guard) passes the acceptance rule; if one does,
release it as patch 0046. Coordinator update (~07:15): judge on the cal2 base (chipdb build/tmr/chipdb-cal2, controls
c2_all2 and cal2+crp = sk_crp); the unmodified repair on cal2 is measured by the cal2 agent (sk_rep / sk_cr,
docs/wip/cal2-release.md); a selective form goes forward only if it beats the unmodified repair there.
Scratch: `build/pcs/`. Nothing pushed, nothing committed.

RELEASED 2026-11-11 (docs/wip/release-0046.md): the UNMODIFIED repair (worktree build/src/nextpnr-pcr46, commit
1f359a7f) is nextpnr release patch 0046, on by default with crp. None of this note's selective forms (cap, window,
guard; worktree build/src/nextpnr-pcs) went into it.

## VERDICT
(written 2026-11-11 by the collection agent from this agent's report, after checking build/pcs/vq_s1.res and
vq_s2.res against the result files)
**No selective form beats the unmodified repair on the corrected (cal2) timing data; none goes forward, no patch
0046 from this note.** CAP 100 lost 6.6 % on hft_tick seed 2 (and -0.8 % on rv_mul s2); WINDOW 1000 repairs only
1-2 positions on the CPUs (it is crp alone there) and loses rv_mul s2 by 2.2 %; the GUARD (30 % / 40 %) would
switch the repair off on hft_tick, where the unmodified repair gains on cal2 (inferred from sk_cr / sk_crp, no
Vivado run of its own). The default decision rests on sk_cr (cal2 + crp + repair) against sk_crp (cal2 + crp),
which the cal2 agent is measuring (build/stk; not touched here).
Screen points against sk_cr on the same seed (Vivado timer, exact import, MHz; all imports valid, refused
placements = sk_cr's):
| point | sk_cr | CAP 100 (pcs_k100) | WINDOW 1000 (pcs_w1000) |
|---|---|---|---|
| rv_soc s2 | 126.0 | 126.6 (+0.4) | 126.6 (+0.4) |
| rv_mul s2 | 135.2 | 134.1 (-0.8) | 132.2 (-2.2) |
| hft_tick s1 | 116.0 | 115.8 (-0.2) | 115.9 (-0.1) |
| hft_tick s2 | 116.7 | 109.0 (-6.6) | 117.4 (+0.7) |
| hft_tick s3 | 118.6 | 117.0 (-1.4) | 122.3 (+3.1) |
| mean | | -1.7 % (n 5) | +0.4 % (n 5) |
The hft_tick s3 pair finished at 08:17 / 08:18, after the stop, and was never written to vq_s1.res / vq_s2.res;
its files are complete (rc 0, slack, timing.rpt, place_log "failed 9" = sk_cr's, Vivado exit line), so it is
included. It does not change the verdict (WINDOW 1000 still loses rv_mul and is crp alone on the CPUs). The
release-candidate checks (`build/pcs/checks.sh`, log entry "08:35") left an empty checks.out (file time 08:14):
not run, and not needed now.

## State
- worktree `build/src/nextpnr-pcs` (branch pcs) from pcr46 (1f359a7f = 0001-0045 + repair); new option fields
  `-o crit-bel-repair=THR,RULES,RADIUS,WINDOW,CAP,GUARD` (0 = off, default), plus one diagnostic log line (cells
  below THR within 0.25 / 0.5 / 1 / 1.5 / 2 ns of the worst slack). Build `PCR_SRC=build/src/nextpnr-pcs bash
  build/nextpnr-build/pcr_build.sh pcs`, copy build/pcs/bin/nextpnr-pcs.
- bench wrapper `flow/pcs_bench.py` (variants pcs_n, pcs_d, pcs_g30, pcs_w300/600/1000, pcs_k20/50/100; all on
  cal2 + crp=8).

## Old-base v3 screens (hft_tick, vs cb_all2, exact import; `python3 build/pcr/table.py`) - complete
| form | MHz s1 s2 s3 | % vs cb_all2 (109.3 110.6 112.6) | seed mean |
|---|---|---|---|
| r0 `=0,7,0` (no relocation beyond the tile) | 108.0 109.9 108.9 | -1.1 -0.6 -3.3 | -1.7 (t -2.0) |
| r6 `=0,6` (rules 2 + 4, no pair breaking) | 107.6 110.1 111.0 | -1.5 -0.4 -1.5 | -1.1 (t -3.1) |
Both still below cb_all2 on every seed (imports valid: failed 11 8 10 = control's). Old base only; secondary now.

## Log
- 07:15 v3 queue (old base): r0 s1 -1.1, r6 s1 -1.5, r0 s2 -0.6, r6 s2 (in); s3 pending.
- 07:20 cal2 repair logs (sk_rep / sk_cr nextpnr.log, measured): on cal2 hft_tick has MORE critical LUTs than on
  the old data (4451-4690 of 8906 vs 3838-3925) and the repair touches 857-913 positions, relocating 251-303 cells
  per seed, as before. So the cal2 gain on hft_tick is NOT explained by fewer marks (the coordinator's inferred
  reason is refuted); why it gains on cal2 and lost on the old base is open.
- 07:40 pcs binary built (sha 17257ba1, worktree commit 7f001afc). Diagnostic (pcs_d = cal2 + crp + default repair):
  cells below 0 within 0.25 / 0.5 / 1 / 1.5 / 2 ns of the worst slack: hft_tick s1 23 / 30 / 307 / 1294 / 2401
  (worst -3.697), rv_soc s2 1 / 1 / 11 / 15 / 68 (worst -2.653), rv_mul s2 1 / 1 / 7 / 24 / 190 (worst -2.611).
  On the CPUs the worst slack is an outlier: a window of 300 or 600 ps marks ONE cell, 1000 ps 7-11 cells (of
  280-480 marked by the default). So WINDOW 300 / 600 are no-ops on the CPUs and are dropped without Vivado runs
  (inferred from the counts: they cannot keep the CPU gain); WINDOW 1000 and CAP 100 are screened.
- GUARD 30 %: on cal2 hft_tick 4451-4690 of 8906 LUTs (50-53 %) are below 0, the CPUs 10-34 %. A guard of 30 %
  turns the repair off on hft_tick (= sk_crp there) and leaves the CPUs untouched (= sk_cr): its table follows from
  sk_cr / sk_crp without Vivado runs once FASM identity is shown (pcs_g30 hft_tick s1 vs pcs_n). On cal2 the
  unmodified repair GAINS on hft_tick (sk_cr +7.5 / +5.8 % vs c2_all2), so the guard throws a gain away there.
  Correction: bram has 431-460 of 1370 LUTs below 0 (31-34 %), so 30 % would also switch it off on bram; the
  guard that separates the designs is 40 % (CPUs / bram <= 34 %, hft_tick >= 50 %).
- 07:55 FASM proofs (comment lines excluded, build/crp/fcmp.sh), cal2 chipdb:
  pcs_d (crp + default fields) = sk_cr on hft_tick s1 s2 s3, rv_soc s2, rv_mul s2 (5 / 5 IDENTICAL);
  pcs_n (crp, no repair option) = sk_crp on rv_soc s2, hft_tick s1 (2 / 2); pcs_g30 hft_tick s1 = pcs_n (guard
  skips: identical to no repair). So the cal2 agent's sk_cr / sk_crp Vivado numbers stand for this binary.
- Screen repair sizes (positions repaired / moved away; default sk_cr in brackets):
  CAP 100: hft_tick 11 / 2, 13 / 6, s3 (log) ; rv_soc s2 18 / 7 [59 / 15]; rv_mul s2 24 / 4 [109 / 21].
  WINDOW 1000: hft_tick 46 / 6, 131 / 28, s3 ; rv_soc s2 1 / 0; rv_mul s2 2 / 1 (= almost crp alone on the CPUs).
  Vivado: workers `build/pcs/vq.sh s1 ...` (k100) and `s2 ...` (w1000), results build/pcs/vq_s1.res, vq_s2.res.
- 08:30 screens vs the unmodified repair (sk_cr, same seed), MHz: rv_soc s2 k100 126.6 / w1000 126.6 (sk_cr 126.0,
  +0.4 / +0.4); rv_mul s2 134.1 / 132.2 (135.2: -0.8 / -2.2); hft_tick s1 115.8 / 115.9 (116.0: -0.2 / -0.1),
  s2 109.0 / 117.4 (116.7: -6.6 / +0.6); s3 running. CAP 100 DROPPED (hft_tick s2 -6.6 %, rv_mul -0.8 %).
  WINDOW 1000 does not beat sk_cr (rv_mul -2.2 %; on the CPUs it repairs 1-2 positions, i.e. it is crp alone there,
  and crp alone is below sk_cr on every CPU seed measured so far). Imports valid (failed 2 / 2 / 10 = controls).
  -> no selective form goes forward (coordinator's rule: only if it beats the unmodified repair on cal2).
- Side finding (measured): on hft_tick s1 CAP 100 repairs 11 positions (2 moved away) and still gets 115.8 MHz,
  the same as sk_cr's 900 positions (116.0) and sk_rep (115.8), all +7 % over c2_all2 s1 (107.9). So the hft_tick
  s1 gain over c2_all2 does not come from the bulk of the repair; c2_all2 s1 looks like a low draw (inferred).
  The decision therefore rests on sk_cr vs sk_crp (cal2 + crp alone), which the cal2 agent's queue is timing now.
- 08:35 release-candidate checks started (no Vivado): `bash build/pcs/checks.sh` (rv_soc firmware on sk_cr s1-3,
  DFX anchor rv_pr s1 on the pcr46 binary + cal2 tuned chipdb copy with crp + repair, threshold +2000 variant,
  native_check), log build/pcs/checks.out.
