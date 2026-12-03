# WIP: LUT-RAM / SRL timing arcs (nextpnr chipdb) + yosys xilinx_dsp clock polarity (2026-11-11)

Agent note. Drafts only: nothing goes into `install/patches`, `TREE`, the prefix or `build/chipdb*` / `build/tmr/*`.
Two defects (found by the xdc5 agent, docs/wip/xdc5.md):
1. SRL16E / SRLC32E data pins and every SRL / LUT-RAM output have no timing arcs in our chipdb.
2. yosys `xilinx_dsp` absorbs a rising-edge register into a DSP48E1 with `IS_CLK_INVERTED=1`.

## State (04:57): DONE. Both parts delivered, nothing running, no lock held
- yosys: docs/drafts/yosys-xilinx-dsp-clk-polarity.{patch,md}, yosys-xilinx-dsp-preadd-reg.patch, test dir
  docs/drafts/yosys-xilinx-dsp-clk-polarity/ (run_test.sh RESULT PASS, noop.sh NOOP PASS); worktree build/src/yosys-dspclk.
- nextpnr: docs/drafts/nextpnr-lutram-srl-arcs.{patch,md}, generator input docs/drafts/nextpnr-lutram-srl-arcs/;
  worktree build/src/nextpnr-lram commit af6533a2; chipdbs build/lram/chipdb-lram (release inputs + JSON),
  build/lram/chipdb-cal2-lram (cal2 + JSON); binaries build/lram/bin/nextpnr-lram5 (final code), nextpnr-lram4
  (same code without the routed slack dump, used for the full builds). Temp worktree build/lram/src-cal2lram
  (33a16c2a + cal2 patch + the lram diff; can be removed with `git -C upstream/openXC7_nextpnr worktree remove`).
- Vivado: 2 of 2 invocations used.
- Results: specimens 480 / 480 arcs equal to the generator input, every data input timed, every output with a
  clock-to-out; benchmarks same-route Fmax unchanged (hft_tick 83.58, rv_soc 97.73, bram 120.06), newly timed:
  hft_tick 912 outputs, rv_soc 84 outputs + 36 DI2 endpoints, bram 1 output; full builds 3 seeds (nextpnr timer)
  hft_tick -4.7 %, rv_soc +5.0 %, bram +0.3 % (within run noise). No-op: generator byte-identical without the
  option (release and cal2 inputs), blinky FASM identical. Details: docs/drafts/nextpnr-lutram-srl-arcs.md.

## Log (time order)
- 02:05 worktree `build/src/nextpnr-lram` (branch `lram`, from 33a16c2a = release TREE b146bc93, patches 0001-0042);
  build script `build/nextpnr-build/lram_build.sh` -> `build/nextpnr-build/lram/nextpnr-himbaechel`.
  "Before" binary: `build/lram/bin/nextpnr-base` (copy of build/xdc5/bin/nextpnr-final = 33a16c2a).
- Vivado invocation 1 of 2 queued ~03:10 (all 5 slots busy at the time): `flow/ip_vivado.sh --run
  vivado/build_lram_timing.tcl lram @.`, work dir /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/lram (12 specimens from
  `flow/lram_timing_specimen.py`), log build/lram/viv_lram.log. Tcl dry-run with stubs passed
  (`LRS_ROOT=... LRS_TCL=vivado/build_lram_timing.tcl yosys -q -c build/lram/lram_stub.tcl`).
- yosys part: drafts written (docs/drafts/yosys-xilinx-dsp-clk-polarity.patch, yosys-xilinx-dsp-preadd-reg.patch),
  test docs/drafts/yosys-xilinx-dsp-clk-polarity/run_test.sh (plugins built from the patch files; no yosys rebuild).

- 03:40 Vivado invocation 1 DONE (02:46 queue, ~03:00-03:27 run): 9 of 13 specimens OK (out copied to
  build/lram/viv/inv1); RAM32X1S / RAM64X1S / RAM128X1S / RAM256X1S failed in synthesis (generator bugs: one-output
  tail, RAM128X1S scalar pins; fixed). Finding: Vivado moves 0.17 ns between an input pin's arc and the net into it
  depending on the route (setup DI/WA/WE: library value or 0.171 less; hold +0.138), the same bookkeeping the timer
  agent found for LUT inputs (0.299 / 0.124). So invocation 2 (queued 03:28, work dir .../ip/lram2, log
  build/lram/viv_lram2.log) re-runs all 13 specimens with `nets` (get_net_delays per LUT-RAM pin, route.dcp), to
  move the arcs to nextpnr's full-net convention (flow/lram_mktiming.py --values fullnet).
- nextpnr draft in the worktree (uncommitted until final): generator `--lutram-timing FILE` (variants
  SLICE_LUTX_<SRL16|SRL32|RAM32|RAM64>_<A-D|X>[_N]; read arcs = the LUT values of the cell-timing input), uarch
  `assign_lutram_timing()` (before placement: cluster slot or X; before routing: the BEL), `-o lutram-timing-dump=F`
  (port classes and arcs; F.routed with slacks). Binary build/lram/bin/nextpnr-lram4.
- No-op so far: generator without --lutram-timing = b0e4dc65 (byte-identical to build/chipdb-rcal-a6pd-cdi); new
  binary on the old chipdb: FASM identical to the release binary apart from the version comment line.
- Provisional chipdb build/lram/chipdb-prov (inv1 routed values): every LUT-RAM / SRL arc in the specimens and the
  three benchmarks equals the generator input (lram_compare.py); same-route replays (flow/lram_replay.py) unchanged
  Fmax on hft_tick / rv_soc / bram (their critical paths do not touch LUT-RAM in these builds).

- 04:01 Vivado invocation 2 started (slot wait 03:28-04:01). First result (srl16) confirms the bookkeeping: where
  the routed arc equals the library value, get_net_delays is 0.173 ns longer than the report's net; the setup value
  in nextpnr's full-net convention is then the reduced one on every position (A 47, B 52, C 19, D 40 ps for SRL16E
  D; CE 513). At outputs the report shows an intra-site net (SRL -> its own slice's FF) as 0.000 and get_net_delays
  as ~0.105: clock-to-out arcs are taken as routed (= library), not shifted.
- Composition with cal2: the cal2 patch + this patch apply together on 33a16c2a (build/lram/src-cal2lram, a temp
  worktree); that generator with the cal2 inputs and no --lutram-timing = 59914138 = build/tmr/chipdb-cal2
  (byte-identical); with the provisional JSON it generates (build/lram/chipdb-cal2-prov).
- Full rebuilds (timing-driven placement sees the arcs), 3 seeds, binary build/lram/bin/nextpnr-lram4 (= lram3 code):
  release chipdb `flow/lram_fullbuild.py relb ...` running (build/lram/full_relb.log).
- Binary with the slack dump: build/lram/bin/nextpnr-lram5. Before-runs with it: build/lram/run/before (specimens),
  build/lram/replay/relb5 (benchmarks).

- 04:15 WSL service hiccup (Wsl/Service/0x8007274c): every running wsl.exe session got SIGTERM, including my
  flow/ip_vivado.sh runner of invocation 2. vivado.exe itself kept running (log growing, jobs 9-13 continue in
  .../ip/lram2), but the runner's trap released its lock directory, so that Vivado runs without a held slot until
  it ends (BUILD_LRAM_TIMING_DONE in .../ip/lram2/stdout.txt). Re-taking a lock by hand was refused by the
  permission classifier; left as is. The other agents' lock directories also disappeared at that moment.

- 04:11-04:27 WSL restarts (coordinator: an ld-linux process at 5 GB, OOM). Not this agent's: at 04:11 nothing of
  mine ran except the Vivado wait loop (my chipdb generations peak at 1.8 GB, the last ended ~03:50; the yosys
  plugin tests ended ~03:20). Invocation 2 had finished all 13 jobs (BUILD_LRAM_TIMING_DONE in .../ip/lram2/
  vivado.log, 04:25); outputs copied to build/lram/viv/inv2 (identical arcs to invocation 1 on the 9 common designs).
- 04:35 final generator input docs/drafts/nextpnr-lutram-srl-arcs/lutram-timing-xc7a50t.json (--values fullnet;
  every setup = library - 171 ps, measured on 534 cell arcs, library-171 fallback on 48 RAMS ADR arcs outside the
  D LUT whose A / WA pins are different site pins). Final chipdb build/lram/chipdb-lram, cal2-composed
  build/lram/chipdb-cal2-lram.

## Resume commands
```bash
cd ~/open-dfx-xc7
bash build/nextpnr-build/lram_build.sh lram          # rebuild after an edit (waits for 4 GB free); check "ninja rc=0"
bash docs/drafts/yosys-xilinx-dsp-clk-polarity/run_test.sh   # yosys DSP test (~6 min), out build/lram/dsp/test
bash docs/drafts/yosys-xilinx-dsp-clk-polarity/noop.sh       # needs run_test.sh's plugins
# generator input from the Vivado dumps (build/lram/viv/inv2 = copy of .../ip/lram2/out *.txt)
python3 flow/lram_mktiming.py docs/drafts/nextpnr-lutram-srl-arcs/lutram-timing-xc7a50t.json build/lram/viv/inv2   --table docs/drafts/nextpnr-lutram-srl-arcs/vivado-arcs.tsv
# chipdb (1.8 GB peak, 2.5 min): OUTDIR [JSON] [INPUTDIR]; GEN=<tree> for another generator
bash docs/drafts/nextpnr-lutram-srl-arcs/gen.sh build/lram/chipdb-lram docs/drafts/nextpnr-lutram-srl-arcs/lutram-timing-xc7a50t.json
bash docs/drafts/nextpnr-lutram-srl-arcs/after.sh > build/lram/after.log 2>&1   # every after-run (restartable)
python3 docs/drafts/nextpnr-lutram-srl-arcs/summ.py      # specimen before / after table
python3 docs/drafts/nextpnr-lutram-srl-arcs/fullsumm.py  # full builds relb vs final
python3 flow/lram_fullbuild.py final build/lram/chipdb-lram build/qor/oxc7/cb_all2/hft_tick_p4/s1   build/qor/oxc7/ua_dxy/rv_soc_p5/s1 build/qor/oxc7/ua_dxy/bram_p5/s1 --bin build/lram/bin/nextpnr-lram4 --run
cat build/lram/full/*/*/done.json | grep -A2 fmax       # relb (release chipdb) vs final
```

## Inventory before the change (release chipdb build/chipdb-rcal-a6pd-cdi = release inputs; `-o lutram-timing-dump`)
All LUT-RAM / SRL cells use the plain `SLICE_LUTX` timing variant of the generator (A1-A6 -> O6, A1-A5 -> O5 = the LUT
values; setup/hold of WA1-WA8 100/500, WE 100/600, DI1 100/100 against CLK: generic guesses, never measured):
- no clock-to-out arc on any output (CLK -> O6 / O5 / MC31): a write followed by a read (the path from the write
  clock through the RAM) starts nowhere; an SRL output is timed only from its address pins, and an SRL with a
  constant address (the usual case) has an untimed output; MC31 (SRLC32E Q31) has class IGNORE.
- data pins: DI2 has no arc: SRL16E D (packed to DI2) and the O6 half of a RAM32 pair (RAM32M / RAM32X1D, data on
  DI2) are untimed endpoints. DI1 (SRLC32E D, RAMD64E I, RAMD32 on O5) and WA / WE carry the generic values.
- falling write clock (IS_WCLK_INVERTED, IS_CLK_INVERTED of an SRL): the setup checks are on the rising edge.
- RAM32X1S does not pack in nextpnr ("no BELs remaining to implement cell type 'RAM32X1S'"; pack_dram.cc has no
  branch for it); yosys does not emit it, instantiations fail. (RAM128X1S packs; my first specimen of it was wrong.)
- yosys turned parts of the specimens' seed shift register into SRL16E / SRLC32E although it carries
  `shreg_extract = "no"` (Vivado honours it): the nextpnr specimens have a few extra SRLs.

## Log
- 02:05 worktree + base build. 02:30-03:05 yosys: reproduced (x_neg_dsp without keep: ADREG/BREG absorbed into the
  IS_CLK_INVERTED=1 DSP), patch + plugin test; found a second xilinx_dsp bug on the same reproducer (pre-adder removed
  while its ADREG register still drives other logic: the register's D input is left undriven, product 0).
