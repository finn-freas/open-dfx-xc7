# nextpnr-placer-static-fft-init (draft, not posted, not installed; 2026-11-15, dfxrr agent)

Base: release 0047 (commit d493c819, tree a8ea2af6 = install/patches/nextpnr/TREE). Worktree
build/src/nextpnr-dfxrr, branch dfxrr, commit d88dcfe6; build build/dfxrr/nextpnr-build (cmake options of
build/nextpnr-build/r47), binary copy build/dfxrr/bin/nextpnr-fftfix (sha 1fc091f8). One file,
common/place/placer_static.cc, +6 lines. Evidence and commands: docs/wip/dfx-reroute-determinism.md, part B.

## What goes wrong without it

The same nextpnr command (same binary, chipdb, netlist, seed) sometimes places differently. The difference starts in
the static placer's first step: `initial density penalty` and the first `next steplen` differ, and everything after
it (placement, routing, FASM) follows. Seen twice in the bench history before this work (bram s1: penalty 0.000026 /
steplen 1.017707 against 0.000021 / 1.534505, FASM 50435 lines different; hft_tick s1: steplen 1.370914 against
1.375870), i.e. 2 of 340 past runs that have at least two repeats with identical arguments.

## Cause

`StaticPlacer::update_gradients` runs `compute_density(g); run_fft(g);` for the cell groups (COMB, FF, RAM, DSP) in
parallel. All groups pass the same Ooura work arrays (`work_area_fft` = ip, `cs_table_fft` = w) to
ddct2d / ddsct2d / ddcst2d. Those arrays start zeroed and the transforms build the cos/sin tables on first use; the
builders store the "table ready" marker first (`makewt`: `ip[0] = nw`, `makect`: `ip[1] = nc`) and fill the table
afterwards. A group that enters ddct2d while another group is still filling sees the marker, skips the build and
transforms with a partly written table. Only the first `update_gradients` call (in `initialise()`) can be hit.

## Change

At the end of `prepare_density_bins`, build the tables once on the calling thread (one ddct2d on a zero m x m scratch
array). The parallel transforms then only read them. The tables are the ones the first transform builds, so a run
that was not hit is unchanged.

## Evidence

- Standalone reproducer (build/dfxrr/detB/fftrace/repro.cc: nextpnr's fftsg.cc / fftsg2d.cc and the run_fft
  sequence, groups started together on shared fresh tables, compared bitwise with a serial transform): m=256, 4
  groups: 92 of 2000 trials give a wrong group field; with the tables built first: 0 of 2000.
- Inside nextpnr (diagnostic build, not part of the draft: the first parallel run_fft is compared with a serial
  transform on private tables, the parallel result is kept): 1111 first-step repeats of the identical command.
  Without the fix: hft_tick 4 races in 430 runs, each of the 4 with a different penalty / steplen, and no other
  divergence; bram 0 in 281. With the fix (interleaved under the same load): hft_tick 0 races and 0 divergences in
  400. Table in docs/wip/dfx-reroute-determinism.md.
- FASM against the installed 0047 binary, same command (no-option release-placer arguments, tuned chipdb, seed 1):
  bram, rv_soc, hft_tick IDENTICAL.

## Not covered

- Other threaded code (router2's threads, parallel_refine) was not audited. In the placer's first step the other
  parallel loops (update_nets, wirelen_grad, compute_density) write per index or per group only.
- The wall-clock caps in sa-refine (`time`, default 900 s; `crptime`, default 300 s) are a separate, latent source:
  a run that reaches one gives a machine-speed-dependent result. hft_tick's SA took 150-200 s under load here, the
  crp pass 2-8 s on the bench designs; neither was reached in any run here.
