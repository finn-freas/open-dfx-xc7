# PROGRESS

## Current status (written 2026-12-20, build defaults updated 2026-12-23)

Still nothing has run on a real board. Everything below is only checked on my computer: builds, simulations,
bitstream decoders, and Vivado as the thing I measure against.

-- Hardware: no board run yet, on any device. The plan for the first board day (Arty A7-35T) is still
  `docs/hardware-test-plan.md`, step by step, with what I expect to see and when to stop.

-- What only a board can tell me is the same list as before: whether Vivado's 3 extra ICAP bits are needed, whether
  the run-end pad frame gets committed, what the pass-1 minors 24/25 and the RESET_AFTER_RECONFIG mask bits mean,
  and how much current the board pulls during a swap.

-- `bin/ofx` is now the normal way to use all this. One `ofx.toml` per project and one command, a bit like a Vivado
  project. The commands are `new`, `boards`, `device`, `build`, `hls`, `program`, `boot`, `timing`, `drc`, `power`,
  `check`, `report`, `dfx`, `ip` and `debug` (`python3 bin/ofx --help`). Anything that builds or touches hardware
  is a dry run until you add `--run`. Everything it does is in `docs/ofx.md`.

-- The installer (`install/install.sh`) builds the whole toolchain from pinned sources into `~/.local/ofx`, no root
  needed. On top of the pinned tools go my patches: 90 for nextpnr, 11 for yosys (built as plugins) plus 5 for the
  stock DSP pass, 2 for openFPGALoader (`--partial`), and 5 additions to prjxray-db. The lists are in
  `docs/install.md` and `install/patches/`. The version is still 0.1.

-- Devices: `ofx build` has built a blinky on every part that has a chipdb (Artix-7 35T/50T/100T/200T, Spartan-7
  25/50/75/100, Zynq-7000 PL from the 7z007s to the 7z100) and on a Kintex-7 xc7k70t, and most of those bitstreams
  decode back to the same frames. The DFX examples pass `ofx dfx verify` on most of these parts too. The details
  and the gaps are in `docs/ofx.md` (Results 4 and 5).

-- xc7a12t, xc7a15t, xc7a25t and xc7a75t can't be built at all for now, because no prjxray-db has their part files.

-- The default install only makes the chipdb for the xc7a50t die (Arty A7-35T and other 35T/50T parts). Other parts
  need `--devices` at install time, and in the test install only xc7a50t was generated (`docs/install.md`).

-- Board presets: 13 Digilent boards in `boards/` (Arty A7-35T/100T, Arty S7-25/50, Arty Z7-10, Basys 3,
  Cmod A7-35T, Cmod S7-25, Cora Z7-07S, Nexys A7-50T, Nexys Video, Zybo Z7-10/20). The pins are checked against
  Digilent's master XDC files, not on the boards.

-- DFX: `docs/dfx-vs-vivado.md` goes through Vivado's DFX feature by feature. On Vivado's own full bitstreams my
  partials are word-identical to Vivado's, also with RESET_AFTER_RECONFIG and with compression. The one difference
  on purpose is still the run-end pad frame.

-- Also working offline: regions with BRAM and DSP, more than one partition, greybox modules, a decoupler, and
  partition pins (those stay opt-in because they're not faster than the anchor flow at every seed).

-- Every DFX build is checked the same way: pr_check (static identical outside the region), byteman applying each
  partial, region2v (region bits back to a netlist, simulated and proven against the RTL) and a simulated load.
  `ofx dfx verify` runs all of it.

-- `ofx dfx build` picks the release placer stack by itself when it can (one partition, an xc7a35t-1 or xc7a50t-1
  part, a release install), and the older variants otherwise (`docs/ofx.md`, `[dfx] stack`).

-- DFX against Vivado's own DFX build of the same RISC-V design, both timed by Vivado: my slowest configuration gets
  to about 95-96 % of Vivado's, and the partials are the same size. That's one Vivado seed at 5 ns, so not much
  data yet (`docs/dfx-vs-vivado.md`, row 15).

-- Loading partials: over UART into ICAP, by the CPU itself from SPI flash, or over JTAG with the patched
  openFPGALoader `--partial`. None of it on a board, and the JTAG path is only traced on a virtual TAP.

-- `ofx build` defaults (the "Release defaults" table in `docs/ofx.md`, each row with its evidence): hard-block
  timing, DSP cascade placement, DSP pipelining in yosys, a depth-aware LUT mapping where it helps
  (`synth_depth = "auto"`), ASYNC_REG handling, the static placer with timing data I fitted against Vivado,
  critical-cell re-placement, critical-bel repair, a critical re-route after routing, the `o5-exit` slice rule,
  the routing bundle (`route_bundle`, below) and a hold fix that warns about what it couldn't fix. With all of them
  off you get the plain flow.

-- The fitted timing, placer tuning, routing bundle and hold fix only apply on xc7a35t-1 / xc7a50t-1 parts, since
  that's the one die I calibrated.

-- New default: `route_bundle`. With the hold fix on, `ofx build` now also passes the router passes of patch 0066
  (`tdNeg`, `pinRoute`), a hold fix that keeps going until nothing is left below 0 (`-o hold-converge=1`, patch 0076;
  0078-0083 bound its re-routes and keep them off the routing already in place), computed timing for routing
  (`-o timer-fix=rcon -o timer-fix-parts=route`, 0077), LUT input pin exchange (`-o pin-exchange=1`) and the arc
  search ported from upstream nextpnr (`upSearch`, 0082). It runs whole or not at all; `route_bundle = false` turns
  it off. Details in `docs/ofx.md`.

-- What it measured, paired on the seed against the default line before it: +10.10 % Fmax on my own computed timer
  (aes, sha256, vtr_sha, epfl_mult x 6 seeds, 24 of 24 runs better) and +10.67 % on Vivado's timer on 4 full imports
  (one seed per design, 4 of 4 better). Controls on my timer: or1200 -0.36 %, hft_tick +11.77 %, bram +7.02 %. Hold
  was left open in 1 of 34 runs, against 10 of 34 before. It costs about 1.2x the nextpnr time. Not measured on DFX
  builds, other parts, or rv_soc / rv_mul / rv_big.

-- The hold fix also passes `-o hold-noclock` now (patch 0084): a clock net no clock reaches (a latch gate decoded
  from flip-flops, a register-divided clock without a buffer or a generated clock) gets no hold check, like Vivado's
  `no_clock`. raygentop went from hold open (892 checks the model couldn't bound) to closed at the same Fmax;
  designs whose clocks all come from clock buffers build exactly as before.

-- And `-o hold-shared-pin` (patch 0067): LUT-RAM write-address pins that end on one physical pin get one hold detour
  instead of one each. Same Fmax in all 48 pairs (16 designs x 3 seeds, my timer); on mkpktmerge (LUT-RAM FIFOs) the
  hold fix now finishes, where all three seeds without it ran into a 2-hour limit.

-- Synthesis: `synth_depth = "auto"` has a third stage, `synth_select` (on by default). Where the netlist has few
  carry chains and another LUT mapping cuts the logic levels by at least 25 % at no more than 1.25x the LUTs, `ofx
  build` places and routes both netlists and keeps the faster one (a tie keeps the old one). On 21 designs it acts on
  6; there, 3 seeds each against it off: +12.38 % pooled on my timer (13 pairs up, 0 down, 5 equal), from +26.18 %
  (axi_xbar) to 0 (epfl_sin). The other 15 build exactly as before. Where it acts the build takes about 1.7x the
  wall time. `synth_select = false` turns it off.

-- DSP synthesis fixes (yosys patches 0010 and 0011, also in the stock DSP pass the default path uses): an adder in
  front of a multiplier only goes into the DSP pre-adder when its result can't wrap (a wrapping one gave a wrong
  product without any warning), and pre-adder input registers are folded in once and keep their fabric init (a shift
  register into the pre-adder could be moved twice and read the wrong bits).

-- Seeds: with `seeds = "auto"` (the default) the first seed runs alone, and only when it misses timing two more runs
  follow and the fastest is kept. Those two aren't plain seeds anymore (switches `reset_fold_member2` and
  `tdgp_member` in `ofx/defaults.py`, both on):
  - the folded member: seed 1 again on a netlist where synchronous sets / resets that drive just one flip-flop are
    folded into the logic in front of it. A second yosys process has to prove the fold first, otherwise it isn't used.
  - the tdgp member: a seed placed with timing-driven global placement (`--placer-static-tdgp ...:blk=1`, patches 0064
    and 0089), on the folded netlist when there is one. Best-of-3 with it: +1.74 % on my timer (17 designs, 3 fresh
    seeds), +0.29 % on the designs I held out. It only runs with the static placer, the routing bundle and the hold
    fix, so on xc7a35t-1 / xc7a50t-1.
  - where nothing folds, the tdgp member takes the second run and the third is the plain second seed. Without the tdgp
    member the third run is the plain second seed too, and where neither applies it's seeds 2 and 3 like before.

  A build that meets timing on seed 1 is the same as without them. `[build] reset_fold = 0` turns the folded member
  off for a project (`docs/ofx.md`, "The folded member" and "The tdgp placer member").

-- When every one of those runs misses timing, the best one (hold closed first, then the fastest) is now installed in
  `build/impl/`, instead of installing nothing (how the build then ends is the next point). Best of 3 plain seeds is
  +2.7 % over the first seed on my timer (17 designs, 195 runs at targets most runs miss).
  `[project] seeds_parallel = true` (opt-in) starts all the seeds at once when there's memory for them; only the wall
  time changes.

-- A build that misses setup timing with hold closed now still writes its bitstream, with a
  `CRITICAL WARNING: timing not met` line and exit status 3 (`[build] bitstream_on_miss = false` goes back to no
  bitstream and exit 1). A build with hold violations left, or one that crashed, gets no bitstream.

-- A design with no clock constraint (no `[clocks]` entry and no `create_clock`) is built for speed: a nominal
  500 MHz target, all three runs (the same members as above) from the start, the fastest kept, exit 0 when hold is
  closed, and the achieved Fmax per clock in the report. Before, it was timed at 100 MHz and a design below that failed. The 500 MHz target is no faster than
  the 100 MHz one (+0.6 % on 6 designs x 2 seeds, my timer, which is noise); the gain is from the three runs, and
  it costs three place and route runs.

-- Two more things go along with the hold fix now: `-o hold-reuse` (patch 0086), which reuses detours when a hold pass
  runs again (24-27 % less hold-fix time where passes run again, same result), and `--router2-opt timeAll=1` (patch
  0088), so the router already sees the LUT-RAM / SRL and block RAM endpoints that only the final report timed before.
  That one is a correctness fix, not a speedup: bgm went from 43.07 to 49.92 MHz, bram lost 1.2 %.

-- XDC (patch 0085): `create_generated_clock` on a register whose net yosys renamed (a divider that clocks other
  cells, an `output reg`) now finds it by its Vivado name, and every XDC line that matches nothing gets a warning,
  which `ofx build`, `ofx report` and `ofx timing` print.

-- Opt-in nextpnr options still without an `ofx` key: `-o timer-fix=rc` only reports the computed timing,
  `-o hold-casc-entry` (patch 0081) is for hold buffers whose pin can only be reached through a block RAM address
  cascade, and `-o lut-perm` (patch 0087) reorders the LUTs of a slice (+3 to +6 % on epfl_mult, about zero on aes,
  sha256 and vtr_sha).

-- More opt-in options with their numbers (timing-driven global placement for every run, `keep_best`, `reset_fold = N`
  to fold the first netlist too, ...) are in `docs/ofx.md`, including some I don't recommend.

-- How far from Vivado: on the Artix-7 QoR scoreboard (`docs/qor-scoreboard.md`, run on 2026-11-24) my default build
  (before the routing bundle and `synth_select`) gets 0.81 of Vivado's Fmax as a geometric mean, timed by Vivado on
  my placement and routing. So Vivado is still faster on most designs.

-- `ofx timing` prints a Vivado-style timing summary, `ofx drc` checks 46 of Vivado's DRC rules under Vivado's own
  IDs, and `ofx power` is a vectorless estimate fitted to Vivado's report_power (`docs/timing-reports.md`,
  `docs/drc.md`, `docs/power.md`).

-- `ofx check equiv` proves with EQY that synthesis kept the RTL's function, and that place, route and bitstream kept
  the netlist's (`docs/equiv.md`). `ofx build --incremental` reuses an earlier build after a small change
  (`docs/incremental.md`).

-- Debug: `ofx debug insert` / `capture` is my version of an ILA, a LiteScope analyzer on MARK_DEBUG nets over JTAG.
  `--via sim` simulates the whole synthesized design with open models only and refuses by name any cell it has no
  model for. `--via jtag` hasn't run on a board, and the installer doesn't ship LiteX yet (`docs/ip.md`).

-- IP generators: `ofx ip clk`, `fifo`, `bram` and `gt` stand in for the Clocking Wizard, FIFO Generator, Block
  Memory Generator and the GTP settings of the transceiver wizard. They're checked in simulation, but the
  comparison with Vivado's generated IP is still pending, and a real GTP link needs analog values that aren't in
  the public docs (`docs/ip.md`).

-- VHDL works through GHDL, also mixed with Verilog and for DFX modules. SystemVerilog goes through yosys's own
  parser first and yosys-slang only when that fails (`docs/ofx.md`, `docs/sv-frontend.md`).

-- HLS: `ofx hls` turns C into Verilog with Bambu and co-simulates the C testbench. Bambu is built by its own script,
  `install/bambu.sh` (`docs/hls.md`).

-- Zynq: `ofx boot` makes the boot files (U-Boot SPL `boot.bin`, a FIT with the PL bitstream and the app, an SD
  image, an OpenOCD script) for the Zybo Z7-20. Checked in QEMU and in simulation only, nothing booted on a board.

-- `install/release_regress.sh` checks a release: it installs into a fresh prefix, checks that the patch series
  apply and that the default options change nothing where they mustn't, runs the DSP corner cases, runs `ofx` on
  the example projects (build, timing, drc, power, equiv, debug capture in simulation, DFX build and verify), and
  then the smoke tests, the DFX rebuilds and the `.frames` identity checks.

-- Upstream: fixes I found while working on this, sent as pull requests against current Yosys and nextpnr
  (states as of 2026-12-20):
  - Yosys #6683 (merged): `xilinx_dsp` no longer puts an add or subtract that wraps into the DSP48E1 pre-adder.
  - Yosys #6697 (open): `xilinx_dsp` no longer takes the pre-adder when its register also drives other logic.
  - nextpnr #2007 (merged): the static placer sets up its FFT tables before the parallel density solve (a data race).
  - nextpnr #2021 (merged): the static placer gives an error for a cell it can't place (issue #2005) instead of an
    assert.
  - nextpnr #2022 and #2023 (open): the static placer no longer loops forever in strict legalisation, and xilinx DSP
    cascades can step over the HCLK and BRKH rows (issue #2006).
  The larger patches (the series in `install/patches/` and the drafts in `docs/drafts/`, listed in
  `docs/drafts/README.md`) are not upstream.

## Status on 2026-11-05
- Everything is offline; nothing has run on hardware (as of 2026-11-05).
- **Feature checklist against Vivado DFX:** docs/dfx-vs-vivado.md.
- **Default flow:** native confinement in a patched nextpnr (docs/phase8, 9, 11).
  - Regions: CLB only, bottom half, two clock rows (shared frames), CLB+BRAM+DSP, and two independent partitions.
- **Fallback flow:** stock openXC7 with the external confinement scripts (docs/phase3–7).
- **Partial format:** on Vivado's own full bitstreams, partial.py output is word-identical to Vivado's partials in every reference: default, RESET_AFTER_RECONFIG, compressed, both together; CLB, BRAM/DSP and two-row regions.
  - The one deliberate exception is the run-end pad frame: we write the static content, Vivado writes zeros (docs/phase10).
- **Loading:** ICAP over UART, ICAP from SPI flash with the CPU loading its own partials (docs/phase6), and patched openFPGALoader --partial (JTAG trace on a virtual TAP only).
- **Rebuild from scratch:** `DRY_RUN=0 flow/full_check.sh` (2026-11-05, logs build/full_check/):
  - regress: 11/11 pairs show static identical outside the region;
  - partials: 24/24;
  - byteman against the original target: 24/24;
  - icapbits: 8/8;
  - gl_sim: 33/33, plus greybox 11/11;
  - region2v: 48 PASS, and the 4/4 corrupted controls are detected.
- **Native rv_pr:** 42/42 (docs/phase8). Native rv_b, rv_c and rv_m, and rv_soc2: all checks pass (docs/phase9, 11).
- **Board day:** docs/hardware-test-plan.md, ordered, with expected values and stop conditions.
- **Unknown until hardware:**
  - the 3 Vivado ICAP bits (the bit order itself matches UG470);
  - whether the pad frame is committed;
  - the meaning of the RAR mask and pass-1 minors 24/25;
  - board current during reconfiguration.
- **Upstream:** six small fixes are posted (three merged, see the status section above); the patch series and the drafts in docs/drafts/ are still local.

## Done
- Phase 0 prior-art gate. Full findings with evidence: `docs/phase0-prior-art.md`.
- Upstream clones (blob:none) in `upstream/`: f4pga/openXC7/antmicro prjxray, openXC7/nextpnr, openXC7 + gatecat nextpnr-xilinx, f4pga-arch-defs, byteman. PR #1492 is fetched as branch `pr1492` in `upstream/f4pga_prjxray`.

## Verified (in code)
- prjxray (openXC7 a5589d51 and f4pga c9f02d85): xc7frames2bit and xc7patch emit only full bitstreams. The partial work (6212c4a7 → f4pga/prjxray PR #1492) is open and unmerged, last touched 2021.
- nextpnr (openXC7 ce3f7c18): cell regions constrain placement only. `Region::constr_wires/pips` are never read by any router. RegionPlug (partition-pin pseudo-cell) is used only by gowin. There is no pblock XDC. ICAPE2 is packed and written to FASM.
- f4pga-arch-defs PR doc: "does not support partial bitstream generation"; PR #1534 was closed unmerged.
- byteman writes region-only Series-7 bitstreams itself. Maverick needs a Vivado static design and partial template.
- openFPGALoader always issues JPROGRAM before a JTAG load.

## Verdict
GO (see docs/phase0-prior-art.md). Phase 1 approved and started 2026-11-04.

## Phase 1 (done, hardware load pending)

### Toolchain, pinned
- toolchain/openxc7 (link to ~/xc7-qor/toolchain/openxc7-20261104/root), nightly upstream-2026-11-04:
  - nextpnr-xilinx ce3f7c18
  - prjxray a5589d51
  - prjxray-db a8b09269
  - fasm 2f57ccb1
- toolchain/oss-cad-suite 20261021: Yosys 0.70+186 (3718f7f13), openFPGALoader v1.2.0.
- byteman 1.3 build 226, built from FPGA-Research/byteman 24752871 into toolchain/byteman-build.

### Board and part
- Project X-Ray has Arty harness configs: minitests/roi_harness/arty-*.sh, with XRAY_PART=xc7a35tcsg324-1.
- xc7a35tcsg324-1 is in the openXC7 parts inventory (it uses the xc7a50t chipdb).

### Blinky, openXC7 (verified by build)
- Build: flow/build_openxc7.py blinky --run, output in build/openxc7/blinky/xc7a35tcsg324-1_s1/.
- Resources: 56 LUTs, 28 FFs, 7 CARRY4.
- Timing: nextpnr reports 372.58 MHz against a 100 MHz target.
- Bitstream: 2,192,181 bytes. byteman parses it without errors.
- Not loaded on hardware; there is no board yet.

### Blinky, Vivado (reference only, verified by build)
- Vivado v2025.2 (64-bit), SW Build 6299465, ML Standard, installed at C:\AMDDesignTools\2025.2. 2026.1's free BASIC tier excludes DFX (UG973 2026.1).
- Scripts: vivado/run_vivado.ps1 (Windows, DryRun by default), vivado/build_full.tcl, vivado/ingest.py. Results in build/vivado/blinky/.
- Resources: 1 LUT, 28 FFs, 7 CARRY4 (util.rpt).
- Timing: WNS +7.461 ns at 100 MHz (timing.rpt).
- Bitstream: 2,192,130 bytes, written with a .ll logic-location file.

### Cross-check: prjxray-db decodes both bitstreams (verified by run)
- flow/bit2fasm.py runs bitread and bit2fasm's bits_to_fasm directly. The packaged bit2fasm's shell=True call hits a hardcoded /nix/store sh path.
- Results in build/compare/blinky/. Both bitstreams have 5408 configuration frames.
  - Vivado: 510 FASM lines, 0 unknown bits.
  - openXC7: 526 FASM lines, 0 unknown bits.
- So prjxray-db a8b09269 accounts for every bit Vivado set for this design on xc7a35t.

### Phase 1 status
- Done 2026-11-04, except the hardware load (no board).

## Phase 2: Vivado DFX reference, analysed (done offline)
- Full write-up with evidence: docs/phase2-vivado-partial.md.
- Region SLICE_X12Y100:SLICE_X15Y149 = 72 frames (columns 10 and 11, top row 1). The first choice, X8..X11, split an INT pair, and Vivado refused it.
- Vivado partial:
  - packet sequence: RCRC, IDCODE, CTL0 writes, two FDRI passes of 73 frames, CTL0, FAR, CRC, DESYNC;
  - no START/GRESTORE;
  - the CRC rule is verified.
- Pass 2 equals the full bitstream's region frames.
- Pass 1 has the same logic, only the 24 static route-through pips, and minors 24/25 all-ones. The all-ones bits are undocumented in prjxray-db (12,800 unknown bits).
- flow/partial.py reproduces Vivado's partial from Vivado's full bitstream except 13 pass-1 words (pip-ownership choice).

## Phase 3: open-tools swap (done offline; hardware pending)
- Full write-up and exact hardware commands: docs/phase3-open-swap.md.
- flow/build_pr.py does five things:
  - synthesizes the static design once;
  - synthesizes the RMs out of context;
  - links the netlists;
  - pins the RM shell and fills the region with blocker LUTs;
  - replays static placement and routing (PR #30).
- Result: configurations A and B differ in 16 frames, all inside the region, 0 outside (flow/pr_check.py).
- Open partials build/partials/open_{shift,count}.bit:
  - region gate passed;
  - CRC passed;
  - the simulated load A+partial(B) equals B exactly.
- Not done: the JTAG load. There is no board, and openFPGALoader needs the drafted `--partial` patch, which isn't built (no cmake, libftdi or libusb headers here).

## Self-loading path (designs/pr_uart, done offline)
- A UART-to-ICAPE2 bridge in the static part. It passes simulation.
- The open PR build gives static frames identical outside the region.
- Partials are written with .check.json safety records. host/icap_load.ps1 refuses unchecked or tampered partials; this was tested.
- This is the preferred first hardware test, with the stock openFPGALoader (docs/phase3-open-swap.md).

## ICAPE2 bits (verified by Vivado vs prjxray decode)
- Vivado sets 3 bits in CFG_CENTER_MID that prjxray-db does not know (26_2206, 26_2207, 27_2205) for every ICAP_WIDTH.
- openXC7 does not set them.
- A variant with the bits set is ready for the hardware test (docs/drafts/prjxray-db-icap-bits.md).

## Phases 4 and 5 (offline; see docs/phase4-5-status.md)
- Phase 4 confinement is done without modifying nextpnr:
  - rm_place.py pins the RM cells inside the region;
  - region_route.py routes the RM nets through region INT tiles only;
  - nextpnr takes both as -o preplaced/-o prerouted (0 collided).
  - CARRY4 RMs work: packer-made carry and DI feed-through LUTs are pinned via `--pack-only` (packer_pins.py).
- RISC-V SoC (PicoRV32 + PCPI custom-instruction slot), `build_pr.py --design rv_pr --run`:
  - xor/andn configurations: static identical outside the region (71 frames differ, all inside);
  - partials pass the region gate and CRC, and the simulated swap is exact;
  - 160 MHz against 100 MHz;
  - hardware steps are in docs/phase4-5-status.md.

## Phase 6: CPU loads partials from SPI flash itself (offline; docs/phase6-flash-selfload.md)
- designs/rv_flash: firmware 'S n' checks the slot header and sum, then streams flash → ICAP. 'A' loads the slots in turn and runs custom0 after each.
- Sim: the ICAP word stream is identical to the partial (sha256 match). Erased and bit-flipped slots are rejected before any ICAP write.
- Open PR build: static identical outside the region, 152 MHz.
- rm_bridge_fenced fixes the late-answer-after-timeout tagging.
- STARTUPE2/USRCCLKO is supported by openXC7 (built and decoded). The Arty also routes SCK to L16 (not checked against the schematic).

## Phase 7: any region, shared frames, static routing (offline; docs/phase7-regions.md)
- Region is a per-design setting; the shell is generated for it.
  - rv_b (bottom half) and rv_c (spans two clock rows, 144 frames): static identical outside the region; partials exact.
- Shared frames: rv_c's first build put the CPU register file (LUTRAM) in frames the partial rewrites.
  - partial.py now refuses that case (negative test: refused).
  - gen_shell2 adds keep-outs.
  - Pass-1 all-ones is limited to region words (aligned partials byte-identical to before).
- rm_place handles INV (as LUT1).
- New RMs rot/popc/minmax. rot fails to route in replay because 545 static nets cross the region. Built first (no fixed static), it routes in 7 iterations.
  - flow/static_detour.py re-routes static around the region: A* with rip-up rounds; constants, clock and RM egress are kept; LUT route-throughs in the region are handled. In progress.

## Verification added 2026-11-05
- flow/gl_sim.sh: real firmware on each linked gate-level netlist; 66/66 custom0 vectors pass (6 RMs × 11). Only funct=0 is exercised.
- flow/byteman_check.sh: byteman, an independent tool, applies each partial to its base. 18/18 match byteman's own round trip of the target in the 5295 frames byteman writes; strengthened: the 113 frames byteman omits are kept from the base (asserted equal in base and target), then compared with the ORIGINAL target: 18/18 match in all 5408 frames. A wrong-target control differs in 72 frames.
  - Correction (found by the fasm2bels check): byteman's full output omits 113 of the 5408 frames. Those are I/O column 43 of row 0 and column 37 of top row 1, far from the region.
  - So this check covers 5295/5408 frames, including all region frames. The real partials never pass through byteman.
- flow/bit2netlist.sh: f4pga fasm2bels 24d1e31a rebuilds a netlist from the bitstream alone, and the firmware test runs on it. Three launcher-side patches: ICAPE2 stub; orphan REGCLK allowed by an allow-list; zero-source BRAM pins.
  - rv_pr xor/andn/add full bitstreams: 11/11 each.
  - 31 byteman-applied bitstreams: 11/11 each. The frames byteman omitted are filled from the base; each filled frame is asserted identical in base and target.
  - Negative controls fail.
- flow/region2v.py: region bits → netlist from prjxray-db only. Sim (3582 vectors) plus Yosys SAT equivalence against the RTL: all builds and byteman results PASS/PROVED; 6/6 corrupted controls detected.

## Drafts (as of 2026-11-05, nothing sent)
- docs/drafts/prjxray-db-icap-bits.md: issue draft.
- docs/drafts/nextpnr-router-region.{md,patch}: router confinement (being drafted).
- docs/drafts/openfpgaloader-partial.{md,patch}: local branch partial-load in upstream/trabucayre_openFPGALoader. It passes a syntax check only.
- docs/drafts/nextpnr-pblock-xdc.{md,patch}: local branch pblock-xdc in upstream/openXC7_nextpnr. It is not compiled (no boost/eigen); it was syntax-checked against stub headers.

## Blocked on hardware
- A board (Arty A7-35T). The hardware test is deliberately deferred until the offline evidence is complete (decided 2026-11-05).

## Open questions
- Board not bought yet (Arty A7-35T planned).
- Does byteman produce a correct region-only partial from an openXC7 bitstream? Parsing works (blinky). This is no longer on the critical path: flow/partial.py writes partials.
- Does ICAPE2 from nextpnr work on hardware (Arty)? Does the FASM need any extra bits?
- Can openFPGALoader load a partial bitstream? Not as-is (JPROGRAM at src/xilinx.cpp:978). A `--partial` patch is drafted. OpenOCD `virtex2` with `-no_jstart` is unverified.
- Does PR #1492 rebase onto openXC7/prjxray (which has changed xc7frames2bit since: findFramesNotInPart, input checks)?
- PR #30 replay with OOC-synthesized RMs gave 0 static diffs on pr_open. Larger designs are untested.
- Static routes through the RM region: they are replayed, and partial pass 1 keeps exactly those pips.
- CTL0 0x100/0x400 meaning; the minor 24/25 all-ones in pass 1; whether the run-end pad frame is committed (docs/phase2-vivado-partial.md).
- Is UG470 ch.5 RCRC/no-GRESTORE sequencing plus the GSR/GLUTMASK behaviour needed for LUTRAM/SRL in the RM?
- IPRDF (MCSoC 2018) full text was not read; AutoPR and "Dreams (TU Dresden)" were not found.

## Gap analysis vs Vivado (2026-11-05, offline)
- Write-up: docs/gap-vivado.md. Primitive table, QoR table and prioritised gaps, all from runs in build/gap/.
- Scripts: flow/gap_designs.py, flow/gap_build.py, flow/gap_report.py, flow/gap_xadc_segbits.py, vivado/build_gap.tcl, vivado/run_gap.ps1. Designs are in designs/gap/.
- openXC7 build failures:
  - FIFO18E1/36E1 and XADC have no bel;
  - BUFH loads are placed outside the clock region;
  - BUFIO/BUFR inputs get a yosys BUFG when the pin also clocks fabric;
  - ISERDESE2 constant ties do not route;
  - MUXF7 dual fanout fails to place.
- Silent differences:
  - DSP MASK[47:46] and AREG/BREG_1;
  - DIFF_TERM;
  - IOBUF DRIVE parameter;
  - DNA_PORT CFG bits.
- Drafts:
  - nextpnr-dsp-mask-areg, nextpnr-iserdes-const-pins (patches, not compiled);
  - prjxray-db-vivado-unknown-bits.md;
  - prjxray-db-xadc-init.segbits (512 XADC INIT bits, mapped from 11 Vivado builds).

## Phase 9: native flow on rv_b/rv_c, BRAM/DSP region (offline; docs/phase9-native-bram-dsp.md)
- build_pr_native.py takes --design rv_pr|rv_b|rv_c|rv_m. rv_b, rv_c: 0 static pips in region, 0 RM pips outside, static identical, native_check 9/9 each. rv_c uses an empty exclusive pblock over the shared SLICEMs (no-pblock control: partial refused).
- Region spec now takes RAMB36/RAMB18/DSP48 ranges. rv_m = SLICE_X8Y100:SLICE_X11Y149,RAMB36_X0Y20:RAMB36_X0Y29,DSP48_X0Y40:DSP48_X0Y59 with BRAM+DSP RMs (tbl, tbl2) and xorc: static identical, native_check 12/12 incl. BRAM INIT vs yosys and a 1024-entry table sweep; needs the nextpnr draft docs/drafts/nextpnr-pblock-replay.patch.
- Vivado DFX reference with BRAM/DSP analysed (designs/dfx_bram, dfx_bram_pad); partial.py matches Vivado's packet layout, pass 2 and the BRAM bursts word for word; partial.py gained a refusal for frames holding static LUTRAM/SRL/BRAM state.
