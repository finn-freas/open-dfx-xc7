# ofx: a project file and one command for the open 7-series flow

`bin/ofx` is a Vivado-like project flow on top of the scripts in `flow/`. It does not reimplement them: every step
calls the existing, verified script (`build_openxc7.py`, `build_pr_native.py`, `partial.py`, `region.py`,
`pr_check.py` through `build_pr_native.py`, `region2v.py`, byteman, openFPGALoader, `host/icap_load.ps1`).
The tools underneath are Yosys, nextpnr-xilinx (openXC7, and the patched builds for DFX), Project X-Ray and
openFPGALoader.

Everything that builds or touches hardware is a **dry run unless `--run`** is given. Nothing in this document was
run on hardware.

## Quickstart

```
bin/ofx boards                          # board presets
bin/ofx new arty-a7-35t myblinky        # skeleton: ofx.toml, src/, constraints/
cd myblinky
../bin/ofx build                        # dry run: prints every step
../bin/ofx build --run                  # yosys -> nextpnr -> fasm2frames -> xc7frames2bit
../bin/ofx report                       # utilisation, Fmax, bitstream
../bin/ofx timing [--paths N] [--hold]  # Vivado-style summary ([timing] in ofx.toml); exit 1 on a failing endpoint
../bin/ofx program                      # prints the openFPGALoader command
../bin/ofx program --run [--flash]      # programs SRAM (or SPI flash)
```

A part instead of a board also works (`ofx new xc7z020clg400-1 z`); the XDC then has no pins and ofx says so.
13 boards have presets (`ofx boards`), among them Arty A7-35T and A7-100T, Arty S7-50, Zybo Z7-20 (PL only) and Nexys Video.
Built offline so far: every part that has a chipdb (Artix-7, Spartan-7, Zynq-7000 PL) and the Kintex-7 xc7k70t (see Results 4 and 5).
`ofx device <part>` shows how a part maps to the prjxray-db family, the fabric and the chipdb.

`OFX_MAX_NEXTPNR=N` makes every nextpnr run wait until fewer than N nextpnr processes are running
(`ofx/npwait.sh`), for shared machines.

## Commands

| command | does | wraps |
|---|---|---|
| `ofx new <board\|part> [dir] [--dfx] [--partpins auto\|anchors]` | skeleton project; `--dfx` adds a partition with two RMs | |
| `ofx build [--run]` | synth, place and route, bitstream into `build/impl/` | `flow/build_openxc7.py` |
| `ofx report [--dfx]` | utilisation and Fmax from the nextpnr logs | |
| `ofx timing [--dfx] [--build DIR] [-n N | --max-paths N | --paths N] [--through G]... [--hold] [--from G] [--to G]` | Vivado-style timing summary: check_timing, WNS/TNS/WHS/THS with endpoint counts, clock summary, intra- and inter-clock tables, exceptions, ignored and unconstrained paths, slack histograms, the N worst paths with every cell and net delay (see "Timing reports") | nextpnr `--report` JSON (`--report-paths`, docs/drafts/nextpnr-timing-report.patch) |
| `ofx check equiv [--from synth\|bits\|all] [--gold auto\|rtl\|coarse] [--negctl] [--seq] [--run]` | formal equivalence with EQY: RTL vs the yosys netlist (`synth`), the yosys netlist vs the netlist decoded from the bitstream (`bits`); registers cut by name so the proof is combinational, hard blocks cut and their parameters compared, `--negctl` requires an inverted LUT to be caught; PROVEN / FAILED / TIMEOUT per mode in `build/equiv/<mode>/summary.txt` (docs/equiv.md) | `flow/equiv.py`, `flow/bit2netlist.sh` |
| `ofx program [--flash] [--board B] [--run]` | load the bitstream | openFPGALoader (oss-cad-suite) |
| `ofx boot [--qemu] [--sim] [--run]` | Zynq: U-Boot SPL `boot.bin` (ps7_init), FIT with the PL bitstream and the `[zynq]` app, SD image, OpenOCD JTAG script; `--qemu` boots it in QEMU, `--sim` replays the app's M_AXI_GP0 accesses on the PL (RTL and bitstream netlist) (see "Zynq-7000") | `flow/zynq_boot.py`, `flow/ps7init.py`, `flow/zynq_pl_sim.py`, `flow/zynq_app_trace.py` |
| `ofx ip clk --in MHz --out F[@phase][/duty%] ... [--primitive MMCM\|PLL\|auto] [--run]` | Clocking Wizard: MMCME2/PLLE2 parameters for the part's speed grade, Verilog with clk_wiz ports, XDC (see docs/ip.md) | `ofx/ip_clk.py` |
| `ofx ip fifo --width W --depth D [--impl ...] [--fwft] [flags] [--run]` | FIFO Generator: fabric or built-in FIFO with fifo_generator ports | `ofx/ip_fifo.py` |
| `ofx ip bram --type T --width W --depth D [--init f.coe] [--reg-a] [--run]` | Block Memory Generator: RAMB36E1/RAMB18E1 with INIT | `ofx/ip_bram.py` |
| `ofx ip gen [--run]` | generate every `[[ip.clk]]`, `[[ip.fifo]]`, `[[ip.bram]]` of ofx.toml into `build/ip/` (`ofx build` does it too) | `ofx/ip.py` |
| `ofx debug insert [--run]`, `ofx debug capture [--via sim\|jtag\|uart] [--trigger p=v] [--offset N] [--run]` | ILA: analyzer on MARK_DEBUG nets of the synthesized design over BSCANE2 JTAG; capture to VCD (`--via sim` simulates the whole design with open models: Yosys cells + ofx's TAP / BSCANE2 / block RAM) | `ofx/debug.py`, `flow/dbg_capture.py`, LiteScope |
| `ofx dfx build [--rms ...] [--run]` | region DRC, the native DFX flow for every RM, pr_check, then one partial per ordered RM pair with `--simulate` and a `.check.json` | `flow/region.py --drc`, `flow/build_pr_native.py`, `flow/partial.py` |
| `ofx dfx partials [--force] [--run]` | only the partials step | `flow/partial.py` |
| `ofx dfx verify [--formal] [--no-region2v] [--run]` | region DRC, pr_check results, every safety record (sha256, region gate, clean simulated load), byteman applied to each base and compared with the original target, region2v on each full build and byteman result, optional decoupler proof | `flow/region.py`, byteman, `flow/region2v.py`, `flow/decoupler_prove.sh` |
| `ofx dfx load <partial> [--via icap\|jtag] [--port COMx] [--run]` | refuses a partial without a clean safety record, then sends it | `host/icap_load.ps1` (UART to ICAPE2) or the patched openFPGALoader `--partial` (`docs/drafts/openfpgaloader-partial.md`) |

`ofx dfx load --via icap` without `--run` calls `icap_load.ps1` without `-Run`, which is its own dry run.

Caching: each step is skipped when its output exists (the scripts' own caching). ofx stores a hash of all inputs
in `build/impl/.ofx-inputs.json` and `build/dfx/.ofx-inputs.json`; when it changes, that build directory is deleted
and rebuilt.

## Project file reference (`ofx.toml`)

```toml
[project]
name = "dfx100"
top = "dfx100"
board = "arty-a7-100t"
sources = ["src/dfx100.v"]
constraints = ["constraints/dfx100.xdc"]
seed = 1

[clocks]
clk = 10.0

[dfx]
partpins = "anchors"
rar = false
compress = false
decoupler = false

[[dfx.partition]]
name = "rp0"
inst = "u_rm"
region = "SLICE_X12Y100:SLICE_X15Y149"
ports = "rm/ports.json"
register = ["ready"]
rms = { xor = "rm/rm_core_xor.v", andn = "rm/rm_core_andn.v" }
```

`[project]`

| key | meaning |
|---|---|
| `name`, `top` | project name; top module |
| `board` | a preset in `boards/` (gives the part and the openFPGALoader board name) |
| `part` | full part, e.g. `xc7a100tcsg324-1`; overrides the board's part |
| `sources` | Verilog/SystemVerilog (`.v`, `.sv`) and VHDL (`.vhd`, `.vhdl`) files of the static design, relative to `ofx.toml` (VHDL: see the VHDL section) |
| `vhdl_std`, `vhdl_units`, `vhdl_generics` | VHDL options (see the VHDL section) |
| `frontend` | SystemVerilog front end of `ofx build`: `"auto"` (default) synthesizes with yosys' built-in parser (`read_verilog -sv`) and, only when that run fails while reading or elaborating the sources, synthesizes again with the yosys-slang plugin (`read_slang -DYOSYS --ignore-timing --single-unit --ignore-assertions`: the macros and delay handling of the built-in parser, assertions dropped as Vivado synthesis drops them); a design the built-in parser reads gets exactly the netlist it got before. The build prints one `frontend:` line saying which front end read the design and why, and keeps the choice in `build/impl/frontend.json` (the failed built-in run's log in `yosys_builtin.log`). `"builtin"` / `"slang"` force one front end, as does `ofx build --frontend ...` (the command line wins). The rtl-root check (an `` `include `` or `$readmem` file found elsewhere in the rtl root) runs with the front end that reads the design. A build yosys-slang read is rebuilt when the plugin's bytes change (`OFX_SLANG_PLUGIN=/path/slang.so` selects another plugin build; `"slang"` keys the build on its sha256, `"auto"` cleans the build directory when `frontend.json` names other bytes). `ofx dfx build` takes the same setting (`flow/build_pr_native.py --frontend`): per file set (the static design; the shell and each RM file) it reads with `read_verilog -sv` and, only when that fails while reading or elaborating, with yosys-slang (same options; the generated shell and the stub, which instantiate Xilinx primitives, always by the built-in parser); a set the built-in parser reads is synthesized with the same command as before (netlists byte-identical), the choice per set is kept in `build/dfx/<variant>/frontend_dfx.json` and each set prints a `frontend:` line. Through yosys-slang the static top-level port order can differ and `signed` is dropped on top-level ports (module boundary ports are unaffected). `slang_args`, `include_dirs` and `defines` are passed to the DFX path as for `ofx build`; frontend_dfx.json also records the plugin sha256, and a changed plugin cleans a DFX build in which a file set was read by yosys-slang. A missing source file or a killed probe fails at once instead of falling back. Not covered: the union core of a `place_union` design and generated greybox shells. docs/sv-frontend.md |
| `slang_args` | extra `read_slang` options (yosys-slang only), e.g. `["--allow-use-before-declare"]` |
| `include_dirs`, `defines` | include directories (relative to `ofx.toml`) and macros (`NAME` or `NAME=VALUE`) for either front end |
| `constraints` | XDC files, concatenated in order |
| `seed` | nextpnr seed (default 1); `ofx dfx build` passes it to every DFX place and route (`build_pr_native.py --seed`, candidate builds seed + 1000 k), and a DFX build made with another seed is not reused |
| `seeds` | `"auto"` (default) or `"auto:N"`: place and route `seed` alone, and only when it misses timing (worst clock below its target) or fails, also seeds `seed`+1 .. `seed`+N-1 (N default 3) and keep the best; a number N: always place and route seeds `seed` .. `seed`+N-1; `1`: one seed, no `seeds/` directory. By default one of the later seeds is replaced by the first seed on the folded netlist, and one is placed with timing-driven global placement, where they apply ("The folded member" and "The tdgp placer member" below). The seeds run in parallel (up to `OFX_SEED_JOBS`, default 4, at once) and the one with the best routed Fmax (worst clock relative to its target) is kept; the runs are in `build/impl/seeds/`, the choice in `seeds.json`. Best of 3 raised Vivado-timed Fmax by 2.8 % on average over rv_soc / bram / rv_big / rv_mul (exact placement import, every 3-of-6-seed subset), best of 4 by 3.7 %; each extra seed costs one more nextpnr run. When no seed finishes with exit 0 (every one misses timing or leaves hold violations), the best finished one by `flow/keepbest.py`'s rank (hold closed first, then the highest worst-clock Fmax / target) is installed in `build/impl/` (routed json, FASM, report, log, its non-zero `nextpnr.rc`; `seeds.json` gets `"missed": true`) and the build ends as a single seed that misses does (with `[build] bitstream_on_miss`, the default, and hold closed, its bitstream is written, a CRITICAL WARNING printed and the exit status is 3; see "Timing not met"); before, nothing was installed. With the default nextpnr options (our timer, 17 designs, 195 runs at targets most runs miss) best of 3 is +2.7 % over the first seed (t 5.7), best of 2 +1.6 % (t 7.4). Without any clock constraint (no `[clocks]` entry, no `create_clock` in the XDC) the build runs as fast as possible: `"auto"` / `"auto:N"` then runs every seed (all at once when MemAvailable holds 2 GB per seed (or 100x the netlist JSON size) plus 2 GB, as with `seeds_parallel`, else the first seed and then the others) and keeps the one with the best worst-clock Fmax; a number N and `keep_best` run as above (see "No clock constraint: as fast as possible") |
| `seeds_parallel` | `false` (default) or `true`, with `seeds = "auto"` / `"auto:N"` only: all N seeds start at once when MemAvailable holds 2 GB per seed (or 100x the netlist JSON size, when more) plus 2 GB (else the first seed runs alone, as without the key). `seed` is still kept when it meets timing, and otherwise the same seed as without the key, so only the wall time (and `seeds.json`, which lists every run) changes: a build whose first seed misses takes about one nextpnr run instead of two (x1.1 against x2.1 of a single run), one whose first seed meets runs N-1 seeds for nothing |
| `build_dir` | default `build` |

`[clocks]`: `port = period_ns`. A `create_clock` is added for a port that no XDC already constrains, and the
fastest clock sets nextpnr's `--freq` (default 100 MHz when `[clocks]` is absent: it times every clock without a
`create_clock`). A project without any clock constraint (no `[clocks]` entry and no `create_clock` line in its XDC
files) is built as fast as possible, see "No clock constraint: as fast as possible".

XDC objects are found by Vivado's names: a register by `<reg>_reg` / `<reg>_reg[3]` (`u0/cnt_reg[3]` one level down,
`ch[0].u/q_reg[0]` in a generate scope), its pins by the primitive's pin names (`div_reg/Q`, `cnt_reg[0]/C`). An XDC
line whose objects match nothing is not applied, and `ofx build` (under the clocks, and before the error when the
build fails, a missed timing target included), `ofx report` and `ofx timing` list it
as `CRITICAL WARNING: XDC: ...` (also a clock left at the `--freq` default, and one pattern of several that matches
nothing); the other XDC warnings of nextpnr.log are listed as `WARNING: XDC: ...`, at most 12, the rest counted.

`[timing]` (optional): `nextpnr = "build/nextpnr-build/timrep/nextpnr-himbaechel"` (a nextpnr with docs/drafts/nextpnr-timing-report.patch, path relative to the repository or absolute) and `report_paths = 10` (worst paths per clock pair and check written to `report.json`). Without it `ofx timing` only has the Fmax per clock and says so.

The part decides the rest (`flow/device.py`): family from the openXC7 parts inventory, device and fabric from
prjxray-db `mapping/parts.yaml` and `mapping/devices.yaml` (xc7a35t uses the xc7a50t fabric), and the chipdb
`chipdb-<fabric>.bin`. ofx passes them to every script as `OFX_PART`, `OFX_FAMILY`, `OFX_FABRIC`, `OFX_PART_NAME`
and `OFX_FREQ_MHZ`. Unset, every script keeps its old defaults (xc7a35tcsg324-1, artix7, xc7a50t, 100 MHz).

`[dfx]`

| key | meaning |
|---|---|
| `partpins` | `"auto"` (default): automatic partition pins, `build_pr_native.py` `main_auto`, variant `partpin2` (docs/phase14). `"anchors"`: anchor LUT shell, variant `router` (docs/phase8) |
| `variant` | override the nextpnr variant (a key of `build_pr_native.py` `variants`) |
| `stack` | `"auto"` (default): `"release"` when the project can use it (one partition, no `variant` / `timed` set, `partpins` `"anchors"` or `"auto"`, and `ofx/defaults.py` `dfx_release` allows it: an ofx release install whose nextpnr has patches 0039 / 0041 and the cal2 timer of patch 0045, an xc7a35t-1 or xc7a50t-1 part (one die: the same calibrated chipdbs), `placer_tuning` on), else `"variants"`; `ofx dfx build` prints which one and why. `"variants"`: the variants above (HeAP, stock chipdb). `"release"`: the install's nextpnr on the release placer stack (static placer, `placer_tuning` arguments with `crit_replace`'s `crp=8` unless `[build] crit_replace = false` or the install's nextpnr predates patch 0044, and with `crit_bel_repair`'s `-o crit-bel-repair` when crp is on, unless `[build] crit_bel_repair = false` or the nextpnr predates patch 0046, and with `crit_reroute`'s `--router2-opt critReroute=3` unless `[build] crit_reroute = false` or the nextpnr predates patch 0047 (since release 0048; before, `ofx dfx` left it off); never `o5_exit` or `route_bundle`; `[build]` nextpnr options, tuned chipdb), builds in `build/dfx/release/`; needs an install with nextpnr patches 0039 and 0041, an xc7a35t-1 part and one partition. The critical-cell re-placement and the critical-bel repair run in the full build of the first module only (the replayed builds skip both) and move no pblock member: on rv_pr the repair marks nothing at 10 ns; forced to act (threshold 6000 ps) it changed the bel of 227 static cells, moved 0 module cells and 0 static cells into the region, pr_check 6 / 6, native_check 20 / 0. Default since patch 0045: on the cal2 tuned chipdb the release stack meets rv_pr's 10 ns clock on nextpnr's timer at seeds 1, 2 and 3 in every configuration (anchor flow xor / andn / add 121.95 / 122.16 / 119.82 MHz, rot 103.38 / 110.74 / 105.44; `ofx dfx build` of examples/rv_pr passes its timing gate at seed 1, verify 10 PASS; dfx_vhdl 268-283 MHz; rv_ppt modules and greybox 103-114 MHz at seeds 1-3; only its first greybox candidate `grey_s_cf0` misses at seed 3, 95.78; since release 0048 the greybox and module candidates of a `timed` build are built with `--timing-allow-fail` and the flow keeps the fastest one that meets timing, so such a miss no longer ends the build before the next candidate (there `grey_s_cu0`, 121.70); it stops only when no candidate meets timing, naming each one's failing clock), so no seed retry is needed. Before 0045 it read 94.02 / 89.57 / 94.82 MHz (FAIL) where Vivado's timer read the same stack at 112.6-120.1 MHz (docs/phase17-dfx-quality.md §6.2b) |
| `rar` | partials with `--reset-after-reconfig` (refused unless the region covers whole clock-row columns) |
| `compress` | partials with `--compress` |
| `decoupler` | adds `designs/common/dfx_decoupler.v` to the static sources and runs its proof in `ofx dfx verify`, with the partition's port widths |
| `timing_allow_fail` | RMs built with `--timing-allow-fail` |
| `configs` | several partitions only: the configurations, e.g. `[["xor", "add"], ["andn", "add"]]` (default: all combinations) |

`[[dfx.partition]]`

| key | meaning |
|---|---|
| `name`, `inst` | partition name; instance path of the reconfigurable module in the static top |
| `module` | the RM's module name in the static design (default `rm_slot`) |
| `region` | site ranges, e.g. `SLICE_X12Y100:SLICE_X15Y149` or with `RAMB36_…`/`DSP48_…` ranges; checked with `region.py --drc` first. ofx refuses a region with 0 frames on the part's fabric (e.g. `SLICE_X12Y100:SLICE_X15Y149` on xc7z020, where `region.py --drc` alone reports `0 tiles, 0 frames` and passes) |
| `ports` | the RM port spec: a `ports.json` path or an inline table `{clk = "clk", inputs = [["a", 8]], outputs = [["y", 8]]}` |
| `rms` | `name = "file.v"` (or `.vhd`); each file defines `module rm_core` (VHDL: `entity rm_core`) with the spec's ports minus `clk` |
| `shell` | anchors mode only: a hand-written `rm_slot` shell instead of a generated one |
| `register` | auto mode: outputs registered by an unplaced FF of the module |
| `stub` | the blackbox `rm_slot` used in static synthesis; generated from `ports` if no source defines the module |
| `default_rms` | which RMs `ofx dfx build` builds (default: all) |

Several partitions need `partpins = "anchors"`, one port spec shared by all partitions and unique RM names
(this is what `build_pr_native.py` `main_multi` supports). `ofx dfx verify` then checks the region DRC, pr_check
and the safety records, but does not run byteman and region2v for them.

Limits that come from the wrapped tools:

- region2v simulates the RM interface of the RISC-V custom-instruction slot (`valid`, `funct`, `rs1`, `rs2` to `rd`,
  `ready`). For other interfaces use `ofx dfx verify --no-region2v`.
- `partpins = "auto"` and region2v on a fabric other than xc7a50t: the device parameter is applied
  (`region2v.CONFIG["fabric"]` follows `region.CONFIG`), and since 2026-11-06 their caches are per fabric
  (`build/region2v/<fabric>/`, see Results 4, fix 3).
- `ofx dfx verify` reports pr_check pairs with the greybox static build (`grey_s`, auto mode) as INFO, not PASS/FAIL:
  that build differs from the module builds in the region's HCLK clock-leaf word by design and is never loaded
  (docs/phase14-auto-partpins.md section 6).

## Release defaults (`[build]`, ofx 0.1)

`ofx build` uses the options below when the toolchain under `toolchain/openxc7` is an ofx release install
(`share/ofx/VERSION` exists, i.e. a checkout linked to an `install/install.sh` prefix with `install/link_repo.sh`).
With any other toolchain (e.g. the openXC7 nightly) it prints that the release defaults are off and runs the plain
flow exactly as before. The flow scripts themselves (`flow/build_openxc7.py`, `flow/build_pr_native.py`, ...) keep
their old defaults, so every recorded result stays reproducible; `ofx dfx` builds also keep the variants of
`build_pr_native.py` unchanged (see "Open problems").

Rule for 0.1: a draft is opt-in unless it has been checked to be a no-op where it must not change anything, and
with every option off the build is the plain flow (`.frames` identical to the builds made before the release). A
default is on only where that check exists (column "evidence"); the rest are opt-in until a regression run against
Vivado's timer (`flow/release_bench.py`, variants `rel_new` and `rel_qor*`) has been made.

| key | default | what it does | evidence for the default |
|---|---|---|---|
| `hardblock_timing` | `true` (0.1) | nextpnr `-o hardblock-timing`: DSP48E1, ICAPE2 and RAMB36E1 pins are timed (otherwise those paths are untimed) | off = no-op (noop_check); on: blinky `.frames` identical; on the qor designs every blind placement replayed under the honest timer is equal or slower than the hardblock-timing placement (rv_soc +12.9 %, rv_mul +1.7 %, rv_big +3.6 %, bram +10.0 %, fir -1.5 %, 3 seeds, nextpnr timer; `install/hardblock_regress.py`, docs/release-0.1.md) |
| `dsp_cascade` | `true` | nextpnr `-o dsp-cascade-place`: DSP48E1 PCOUT->PCIN chains placed along the chipdb cascade wires | on = `.frames` identical to off on designs without a long chain (Finding 9: 5 designs; release binary: blinky, rv_soc in `install/defaults_noop.py`); FIR places only with it |
| `dsp_pipeline` | `true` | yosys: `xilinx_dsp_qor -pipeline` (plugin, install/patches/yosys 0001 + 0004-0009) instead of the default path's `xilinx_dsp_init`: registers already in the design move into DSP48E1 stages (split A/B input registers merged into AREG/BREG, a register after one fabric adder of DSP outputs moved into PREG; no stage added). The two-register A/B cascade (a fabric delay line into ACASCREG/BCASCREG = 2 cascades, which changes a FIR) is not part of it: opt-in key `dsp_pipeline_cascade = true` (`-pipeline-cascade`, patch 0008). Nor is the move of a register behind an adder tree of more than one adder (it puts the whole tree into the next stage; on vexriscvt the 52-bit partial-product adder lands in the write-back stage): opt-in key `dsp_pipeline_deep_move = true` (`-pipeline-deep-move`, patch 0009), function NOT proven (check_pcorr undecided on vexriscvt and raygentop, not applicable on eth; simulation found no mismatch). On by default only when the plugin directory has `xilinx_dsp_qor.default-safe` holding the sha256 of the `xilinx_dsp_qor.so` present (written by install.sh next to the fixed plugin) and that plugin has patches 0008 and 0009; otherwise the default is off with a note. `dsp_pipeline = true` set in `[build]` without the marker is refused: the plugin of releases up to 0047 asserts on diffeq2, moves a register across a constant 1 (power-up value), packs a moved register into the PREG of an inverted-clock DSP and drops a pre-adder a shared register still needs; set with a plugin older than 0008 it still includes the cascade. With it, synth_depth `"auto"` keeps the depth mapping on netlists with block RAM and DSP48E1. Not applied to `ofx dfx` builds | strict power-up proofs off vs on (partial register correspondence, DSP48E1 modelled): rv_mul, rv_big (both namings, product netlists), raygentop; vexriscv by lockstep simulation; fir's netlist is unchanged (identical yosys JSON), designs without DSP48E1 too (identical netlist and FASM: rv_soc, bram). Vivado timer, xr exact import of `ofx build`, 2 namings x 3 seeds: rv_mul +34.4 % (t 23.5), rv_big +23.2 % (t 15.5), every pair up. wide_const shape simulation-only |
| `synth_depth` | `"auto"` | yosys: synth_xilinx's LUT mapping step (`map_luts`) runs abc9 with arrival times (`abc9.xaiger 1`), a flat 200 ps LUT model, 450 ps per net and ABC `&syn2` before the mapper (files in `ofx/synth_depth/`); flip-flops, carry chains, memories and DSPs are mapped as before. `"auto"`: after the yosys stage the depth netlist is kept only if it has block RAM and, when it has DSP48E1, `dsp_pipeline` is on; otherwise yosys runs again with the stock mapping (one extra yosys run; `ofx_defaults.json` records the choice as `synth_auto`). Where `"auto"` keeps the depth mapping, yosys runs once more with the `"timing"` mapping described below and a two-part gate decides: the timing netlist replaces the depth one only when the placement-free depth model (`ofx/depth_model.py`: mean arrival of the 50 worst register / hard-block endpoints) puts it more than 0.05 ns (`synth_gate_ns`) earlier; otherwise the depth netlist stays byte for byte. `<impl>/synth_auto.txt` records the netlist kept, its mapping (stock / depth / timing) and the seconds the further syntheses and the model took (rv_soc 10-11 s, rv_mul 13 s, raygentop 18 s, mkdelayworker 21 s, rv_big 26 s); an unchanged build keeps that netlist without synthesizing again, so a project does not change mapping between runs without a change of its sources or plan. The timing script, the gate constants and the depth model's delay constants are part of the plan, hence of the build key. Third stage (the mapping selector, `synth_select`): where the netlist kept so far has a carry share <= 0.15, yosys runs twice more with only the LUT mapping step changed (ABC scripts `abc_t_synch2.abc`, `abc_t_sopb.abc`); a candidate that cuts LUT + MUXF levels by >= 25 % at <= 1.25x LUTs is placed and routed next to the netlist kept so far (`<impl>/synth_select/<mapping>/`, each a full build with its own nextpnr options), and the faster by flow/keepbest.py's rank (hold closed first, then all clocks met, then worst Fmax / target; a tie keeps the two-stage netlist) becomes the build. The build output prints both arms; `<impl>/synth_select.json` records the selector's measurements, both arms (MHz per clock, nextpnr rc, hold) and `kept`; the loser's netlist and logs stay in its directory. A candidate whose synthesis fails is ineligible; an arm that fails place and route or the bitstream is passed over; both failing fails the build. Elsewhere the build is the two-stage one byte for byte. Cost where the selector picks a candidate: two more yosys runs and a second place and route (side by side when MemAvailable covers both arms at once: per arm as many nextpnr as the project starts at once, `[project] seeds` or `keep_best` up to `OFX_SEED_JOBS`, each counted at 2 GB or 100x its netlist JSON, plus 2 GB; else one after the other, so never more nextpnr at once than without the selector; `OFX_MAX_NEXTPNR` still caps nextpnr runs). With `[project] seeds` or `keep_best` each arm runs all its seeds and the arms compare their own winners (an arm whose seeds all fail or miss timing installs none and counts by its best seed; when it is kept the build fails as it does without the selector, with that arm's `seeds/` and `seeds.json` in `<impl>`); with `keep_best_synth` the `"auto"` variant does this inside; `ctl2d` and `ofx build --incremental` turn the stage off; `--incremental` synthesizes with the candidate the reference build kept (its `synth_auto.txt`) when the first two stages still keep that candidate's base mapping, else as the two-stage auto. `synth_select = false` in `[build]` turns it off (the two-stage auto). The helpers that mirror `ofx build` (flow/ofx_netlist.py, dsp_pipeline_check.py, dsp_mul_lockstep.py, frontend_identity.py) take the same decision (defaults.auto_mapping) up to the selector: where it picks a candidate they return it, while `ofx build` may keep the two-stage netlist after placing and routing both (`--set synth_select=false` in ofx_netlist.py gives that one). Netlists without block RAM, and with DSP48E1 while `dsp_pipeline` is off, never reach the gate (their netlists are byte-identical to before), an explicit `synth_depth` value skips it, and `ofx dfx` builds keep the stock mapping (flow/build_pr_native.py never reads `synth_depth`). `true` / `false` force it; `false` belongs to the all-off set. `"timing"` (opt-in): the same step as recipe `sgrtnw7`: ABC without `&scorr; &sweep`, `&if -t` (each output keeps its own arrival time during area recovery instead of the global maximum), no LUT7 / LUT8 (`abc9 -maxlut 6`), 700 ps per net, and every block RAM data output behind a 2150 ps delay box for the time of the abc9 run (the RAM clock-to-out ABC does not see otherwise; files `abc_timing.abc`, `ramdly_*` in `ofx/synth_depth/`). The boxes are removed after abc9 and every RAM cell keeps its parameters; the RAMB36E1 cascade / ECC-inject inputs the stock netlist leaves unconnected are connected to constant x, which nextpnr reads as unconnected | Vivado timer, exact import of the cb_all2 placement, 3 seeds paired against the current recipe: rv_soc +16.3 % (t 5.2), bram +0.7 %, rv_mul +9.0 % (`dsp_pipeline` on both sides), rv_big +7.7 % over `dsp_pipeline` alone (+21.2 % over the plain default) but -4.7 % without it, hft_tick (no block RAM) -2.0 % (t -3.9): `auto` keeps the mapping exactly where it gained. Function: firmware lockstep simulation (rv_soc, rv_mul, rv_big), sequential proof (bram), gate-level simulation and EQY on hft_tick and the QoR suite. LUT cells: rv_soc +3.1 %, rv_mul +0.4 %, rv_big -0.1 %, bram -1.0 %; on designs without block RAM (where `auto` keeps the stock mapping) up to +28.5 % (aes). `"timing"`: Vivado timer, `ofx build` on the release-0047 stack (placement-complete exact import), 2 source namings x 3 seeds, paired against `auto`: rv_soc +9.9 % (t 2.3), rv_mul +5.3 % (t 3.6; with `dsp_pipeline` +14.9 %), rv_big -1.3 % (t -0.9; with `dsp_pipeline` +10.0 %), hft_tick +0.5 %, bram -0.2 %; QoR suite (stock control, 3 seeds) aes +11.4, axi_xbar +27.0, serv +9.5, sha512 +6.2 %. Forced on every netlist it is not the default (rv_big and bram below `auto` on their means, round 2); `"auto"` uses it behind the gate: Vivado timer, xr exact import of `ofx build` (release 0053, dsp_pipeline on), 2 source namings x 3 seeds, gated timing against the depth mapping: rv_soc +9.9 % (t 2.3), rv_mul +9.5 % (t 3.8), rv_big +8.1 % (t 4.8), pooled +9.2 % (t 5.5, n 18); fresh designs (chosen on the default netlist only, importer branch xrram): raygentop +8.0 % (t 2.8, n 6), mkdelayworker naming a +1.4 % (t 1.1, n 6; naming b keeps the depth mapping); all 30 changed points +7.4 % (t 5.8, 26 up / 4 down); unchanged by construction: bram (model 5.755 = 5.755 ns), hft_tick and every netlist without block RAM, vexriscv, spree, mkdelayworker naming b. Function: every non-LUT / MUXF / CARRY4 cell identical to stock in type and parameters on the bench designs, aes, serv, sha512 (axi_xbar: 24 of 3021 flip-flops fewer, as with the depth mapping), ABC `&verify`, unbounded sequential proofs against stock (register correspondence) on rv_soc, rv_mul, rv_big, hft_tick, bram, aes, serv, sha512 (axi_xbar: simulated, not proven: strict miter undecided, 20 cycles bounded + 102400 random 500-cycle sequences clean), firmware lockstep on the CPUs, 438-register gate-level bench on hft_tick. Mapping selector (`synth_select`, on by default): our computed timer, `ofx build` with the default nextpnr options including `route_bundle`, 21 designs: the selector picks a candidate on 6 (aes, axi_xbar, epfl_mult, epfl_sin, or1200, serv); the other 15 give FASM identical to `synth_select = false`. On the 6, seeds 901-903 paired against `synth_select = false`: +12.38 % pooled (13 pairs up, 0 down, 5 equal where the two-stage netlist was kept and the FASM is identical; per design epfl_mult +23.87, axi_xbar +26.18, aes +15.10, serv +8.23, or1200 +0.90, epfl_sin 0.00 %), hold closed in all 36 runs; each kept candidate netlist is byte-identical to one proven equivalent to the two-stage netlist (register correspondence, or a sequential miter on axi_xbar); wall time x1.67 (0.70-3.08) on those 6, x1.03 elsewhere. The candidate alone, without placing and routing both, lost on epfl_sin (-4.52 %, 3 of 3 seeds; +11.06 % pooled over the 6), hence the dual build; Vivado timer on that candidate of aes (seed 701, faithful full import): +13.2 % (our timer +13.5 %) |
| `async_reg` | `true` | yosys: `xilinx_asyncreg -xdc <the project XDC>` (plugin) after flatten: ASYNC_REG flip-flops are kept as flip-flops | JSON identical to plain synth_xilinx on designs without ASYNC_REG (blinky, rv_soc in `install/defaults_noop.py`); x_async_* match Vivado (3 FDRE, no SRL) |
| `clkbuf_keep_buffer_inputs` | `false` | yosys: `clkbufmap_gapfix` instead of `clkbufmap` (BUFIO/BUFR inputs stay on the unbuffered clock) | not a no-op: rv_soc's netlist differs only in the inserted BUFG's `$auto$` name, which changes nextpnr's hash order and the bitstream; fixes bufio_iddr and oserdes; bufr then stops on a hold violation (`install/defaults_noop.py --candidates`, docs/release-0.1.md) |
| `carry_di_bypass` | `false` | nextpnr `-o carry-di-bypass` (release patch 0031): a CARRY4 DI comes in through the slice X pin (AX..DX) instead of a feed-through LUT, and the S LUT may be a LUT6, as in Vivado | off = no-op; on: `.frames` identical on fir (no carry chain; `install/defaults_noop.py`); slices -6 to -16 %; Fmax with the exact placement import (flow/exact_src.py, Vivado timer, 3 seeds, paired): rv_soc -3.6 %, bram +1.3 %, rv_mul -0.3 %, rv_big -1.3 % (mean -1.0 %), so opt-in. The earlier +1.7 % came from the placed mode, which drops nextpnr's feed-through LUTs and leaves the LUT-RAMs and LUT pins to Vivado (Finding 15, round 3) |
| `cell_timing` | `"stub"` | `auto`: the calibrated chipdb (`cal/chipdb-xc7a50t.bin`) for xc7a35t*-1 and xc7a50t*-1 parts (one die); `stub`: never | changes placement everywhere; Vivado's timer on the calibrated placements is better on 4 designs and worse on bram (155.09 -> 149.88), one seed each (Finding 10) |
| `placer_tuning` | `true` | with the static placer on an xc7a35t*-1 or xc7a50t*-1 part: the tuned chipdb (`tuned/chipdb-xc7a50t.bin`: cell + route calibration, LUT A6 permutation pips and pin delays; since patch 0045 the cal2 timing data, which puts nextpnr's Fmax at 0.94-0.97 of Vivado's on the same placement and gave +5.4 % under Vivado's timer, docs/install.md) and `ofx/defaults.py` `placer_tuning_args` (anchored start, target utilisation 1.0, `sa-refine` with the route-calibrated arc model, `lut-a6-perm`, `lut6-first`, fitted static-placer delay; release patches 0033-0039) | Vivado timer +2.6 % over the stack before it (6 seeds x 4 designs); `false` (or another part, or `placer = "heap"`) = the build without it |
| `crit_replace` | `true` | with `placer_tuning`: appends `crp=8` (`crit_replace_key`) to the `sa-refine` argument, the critical-cell re-placement pass of release patch 0044: after the annealing, up to 8 rounds take the cells within 0.3 ns of the critical slack, worst first, try each at every legal position near it, near its connections and near its worst neighbours (alone, with its LUT + flip-flop pair, or its whole slice swapped), and keep a move only if nextpnr's own timing analysis shows the worst and the 0.5 % slack no worse; 2-8 s. It does not run in replayed builds (`-o preplaced` / `-o prerouted`), does not move pblock members and moves nothing into an EXCLUDE_PLACEMENT pblock. Turn it off with `crit_replace = false` | Vivado timer, exact placement import, 3 seeds x 5 designs: +1.8 % mean over the stack without it (t 2.3, n 15), no design below on its seed mean (rv_soc +1.4, bram +2.9, rv_big +2.7, rv_mul +1.5, hft_tick +0.4 %); `false` gives the stack's arguments unchanged (`install/defaults_noop.py`) |
| `crit_bel_repair` | `true` | with `crit_replace` (never without it): appends `-o crit-bel-repair` (`crit_bel_repair_args`), the critical-bel repair of release patch 0046, which runs after sa-refine and its crp pass. Cells with negative setup slack on the placement estimate leave the secondary positions of a slice, whose xMUX exit Vivado routes 50-320 ps slower: a critical LUT goes off the 5LUT and off a physical LUT shared with a LUT of another cluster, a critical flip-flop off the x5FF, by moving to the primary bel of its letter, swapping halves, or moving the less critical cell to the nearest legal bel within 6 tiles; from then on these rules are part of the slice's validity (since patch 0074 the marks follow their cells when the hold fix adds or removes buffers). A design that meets its clock on the placement estimate is left alone. It does not run in replayed builds (`-o preplaced` / `-o prerouted`), does not move pblock members, fixed cells, LUT RAM / SRL, and moves nothing into an EXCLUDE_PLACEMENT pblock. An install whose nextpnr predates 0046 keeps the old arguments with a note; `crit_bel_repair = false` turns it off | Vivado timer, exact placement import, 3 seeds x 5 designs: +2.3 % over crp alone (sd 2.6, t 3.4, n 15), every seed mean up (rv_soc +3.4, bram +0.7, rv_big +0.5, rv_mul +2.9, hft_tick +4.1 %); +3.1 % over the stack without both (t 5.1). Without crp it loses on bram (-0.3 %), hence the coupling. `false` gives the crit_replace stack unchanged (`install/defaults_noop.py`) |
| `crit_reroute` | `true` | with `placer_tuning`: appends `--router2-opt critReroute=3` (`crit_reroute_args`), the post-route critical re-route of release patch 0047 (independent of `crit_replace`). Once routing is legal, per round the worst 5 % of the timed sink pins (at most 400), most critical first, are ripped up one at a time and routed again for minimum delay over free wires or the net's own tree; a re-route is kept only when nextpnr's timing model rates it faster, nothing else moves, and the pass is undone if the worst slack ends worse; 3 rounds, at most 3 M search steps (deterministic), 2-12 s on the bench designs and 4-5 s on the LiteX DDR / Ethernet SoCs. Clock, constant, pre-routed, region-contained and partition-pin arcs are never re-routed, and a 6LUT output never newly leaves its slice through both pins. An install whose nextpnr predates 0047 keeps the old arguments with a note; `crit_reroute = false` turns it off. `ofx dfx` builds on the release stack use it too (since release 0048; before, `dfx_release` turned it off), and `crit_reroute = false` turns it off there as well: module builds have nothing it may re-route (region-contained and partition-pin arcs), and `ofx dfx build` + `verify` with and without it on rv_ppt seeds 1-4, rv_pr seeds 1-3 and dfx_vhdl passed every check, with no static pip in the region and no module pip outside it. It is no Fmax gain for DFX builds: the slowest configuration (a module build) stays as it was, +0.4 % mean on rv_ppt | Vivado timer, faithful full import (our routes, every net checked), paired on the seed against the crp + repair stack, 9 certified pairs: +4.3 % (sd 3.7, t 3.4), every design's seed mean up (rv_soc +2.2, bram +8.3, rv_big +1.2, rv_mul +5.8 %; no pair below); nextpnr's own timer on 15 points +4.7 % (hft_tick +12.9 %, not importable). Against crp alone: +5.1 %. `false` gives the crp + repair stack unchanged (`install/defaults_noop.py`) |
| `o5_exit` | `"strict"` | with `placer_tuning`: appends `-o o5-exit=<mode>` (`o5_exit_arg`), release patches 0069, 0071, 0072 and 0075 (described under "LUT outputs forced out through an xMUX pin" below). `"strict"`: a LUT input fed from a 5LUT (O5) or an x5FF is charged 190 ps (setup only) in placement timing, the sa-refine arc model and the routed delays, and no LUT or flip-flop that drives a LUT input may sit on a 5LUT / x5FF, nor such a LUT share its letter with a LUT of another cluster (a slice validity rule; cells whose bel is fixed by their cluster and LUT-RAM / SRL cells are exempt). Patch 0075 guards it on full designs: when the rule would need more than 80 % of the slices (flip-flops: 4 allowed positions per slice and control set) or of the LUT sites, nextpnr keeps it only for the most critical cells that fit (log line `o5-exit: guard: strict would need ...`), and a placement legalisation that still stalls on it is undone and restarts in mode `hard`, then `soft` (log line `o5-exit: guard: ... restarts in mode hard`); a design that places without the option places with it. Not run on DFX or pblock-confined builds. `"hard"`, `"soft"`, `"report"` pass that mode; `"off"` passes nothing. The default needs an install whose BUILD-INFO lists patches 0069, 0071, 0072 and 0075 and whose nextpnr has the option and `-o o5-exit-guard`; otherwise it is off with a note, and an explicit mode without the option is an error. Not applied to `ofx dfx` builds (not measured there; an explicit mode prints a note) | Vivado timer, faithful full imports (every net on our pips), paired on the seed, `-o o5-exit=strict` against the same build without it, 11 designs x 3 seeds (or1200, rv_soc, vexriscv, rv_mul, rv_big, bram, hft_tick, epfl_mult, aes, vtr_sha, sha256): +4.72 % pooled (sd 5.06, t 5.35, 26 of 33 pairs up); the seven bench / core designs alone +3.42 % (t 2.91, n 21). Gains on seven designs (or1200 +10.2, vexriscv +8.4, vtr_sha +7.8, aes +7.8, epfl_mult +7.0, rv_soc +5.6, sha256 +5.3 %), flat on four (rv_mul -0.33, rv_big -0.08, bram +0.03, hft_tick +0.18 %); single builds from -4.8 % to +13.9 %, so an individual seed can lose a few percent. Hold-failing imports 0 with it, 2 without. Measured on top of the 0063-0067 nextpnr settings (`-o hold-undo-fallback=0`, `--placer-static-tdgp`, `-o hold-we-group`, `-o lane-x-o5carry-check`, the 0066 router passes, `-o hold-shared-pin`), which are not `ofx` defaults; not measured on the `ofx` default stack alone, on DFX builds, or on designs near full LUT or flip-flop use. `"off"` gives the crp + repair + re-route stack unchanged (`install/defaults_noop.py`) |
| `route_bundle` | `true` | with `placer_tuning` and the hold fix (`hold_fix` unset or `"warn"` on xc7a35t-1 / xc7a50t-1, or `true`): appends, after `-o o5-exit`, `-o hold-undo-fallback=0 --router2-opt postWork=1.2 --router2-opt postIterK=0.8 --router2-opt postFloor=450000 --router2-opt pinRouteHold=20 --router2-opt tdNeg=6 --router2-opt pinRoute=12 -o timer-fix=rcon -o timer-fix-parts=route -o hold-converge=1 -o pin-exchange=1 --router2-opt upSearch=1` (`route_bundle_args`): the router2 passes of patch 0066 (timing-driven negotiation and LUT pin re-choice, sections below), the hold fix that converges (0076; its protected re-route kept off the routing in place by 0083), computed timing for routing and nextpnr's report with the LUT pin exchange (0077), and the arc search of upstream nextpnr 55126b25 (0082, `upSearch`: visits compared by cost, the cheapest of several meeting points, existing routing seeded with its cost). One bundle: the 0066 passes leave more hold for the fix (they ship only with `hold-converge`), `pin-exchange` needs `timer-fix`, and `timer-fix` knows only the xc7a35t / xc7a50t die, so the bundle runs whole or not at all (no part of it on other parts, without `placer_tuning`, or with `hold_fix = false`; a note where it was asked for or `placer_tuning` is on). Under `-o timer-fix=rcon` nextpnr's `Max frequency` line is the computed model's. The default needs a nextpnr with every option (needles `upSearch`, `tdNeg`, `pinRoute`, `pinRouteHold`, `postWork`, `postIterK`, `postFloor`, `timer-fix rcon`, `timer-fix-parts`, `hold-converge`, `pin-exchange`, `hold-undo-fallback`: `--router2-opt` takes any key without a check); otherwise it is off with a note, and an explicit `route_bundle = true` without them is an error. Cost: about 1.2 x the nextpnr wall time (1.45 x on the control designs). Not applied to `ofx dfx` builds (not measured there; DFX builds run no hold fix; an explicit `true` prints a note) | paired on the seed against the `ofx` default nextpnr options of release 0081 (without the bundle), our computed timer, aes / sha256 / vtr_sha / epfl_mult x seeds 211-216: +10.10 % (t 18.9, 24 of 24 pairs up, worst +5.04 %), fresh seeds 214-216 alone +9.59 % (t 14.3); controls or1200 -0.36 %, hft_tick +11.77 %, bram +7.02 % (seeds 231-234). Vivado timer, faithful full imports at seed 214 (picked before the results): aes +12.81 %, sha256 +11.45 %, vtr_sha +9.36 %, epfl_mult +9.06 % (mean +10.67 %, 4 of 4; our timer on the same runs +10.75 %). Hold left open in 1 of 34 runs (hft_tick, 3 endpoints) against 10 of 34 without it. Not measured on DFX / partition builds, other devices, rv_soc / rv_mul / rv_big or pblocks. `false` gives the crp + repair + re-route + o5-exit stack unchanged (`install/defaults_noop.py`) |
| `placer` | `"auto"` | `auto`: `--placer static` at every size (0.1; was: up to 3000 cells, else heap); `static`, `heap` force one | upstream placer, no draft; Vivado's timer on the static placements is 3-34 % better than on heap placements on all 5 qor designs (Finding 7); LiteX DDR/eth SoCs equal within 2 % under Vivado's timer and HeAP does not route mc12_a100 |

All options off (`hardblock_timing`, `dsp_cascade`, `dsp_pipeline`, `async_reg`, `clkbuf_keep_buffer_inputs`, `carry_di_bypass`,
`placer_tuning`, `crit_replace`, `crit_bel_repair`, `crit_reroute`, `route_bundle` false, `o5_exit = "off"`, `cell_timing = "stub"`, `placer = "heap"`) gives the plain flow: no yosys script change, no nextpnr argument and the
default chipdb (`install/defaults_noop.py` checks this).

Chipdb: the default `chipdb-<fabric>.bin` (the openXC7 nightly's plus the CARRY4 DI timing arcs of patch 0040). The `ofx/` chipdb (with the XADC bel)
is used only when the yosys netlist has an XADC cell, because the extra bel changes placement of designs without one
(docs/install.md, "prjxray-db and nextpnr-xilinx-meta additions"); the calibrated chipdb only with
`cell_timing = "auto"`.

`ofx build` writes what it used to `build/impl/ofx_defaults.json` (options, yosys script, nextpnr arguments, the
placer and chipdb decisions). With `placer = "auto"`, or when the fabric has an XADC chipdb, it runs yosys first
(`build_openxc7.py --stop-after yosys`), reads the cell count and cell types of the top module, then runs the rest.
The options are part of the input hash, so changing one rebuilds.

Example, all QoR drafts on:

```toml
[build]
hardblock_timing = true
dsp_pipeline = true
cell_timing = "auto"
```

### Opt-in: late set / reset / enable into D (`ctl2d`)

`ctl2d = true` in `[build]` runs ofx/ctl2d.py after the synthesis (and after the `synth_depth` redo and gate): a
pin-aware placement-free model selects the flip-flops whose binding pin is S / R / CE within 1.0 ns of the worst
endpoint, yosys runs again with their set / reset / enable unmapped into the D cone (`dffunmap -srst-only` /
`-ce-only` before `map_ffs`, power-up value kept), a keep check and an accept check decide; the pass netlists stay in
`<impl>/ctl2d/`. Flip-flops carrying async_reg, keep, dont_touch or IOB (on the cell or its Q wire) are never
selected, and the enable of an asynchronous flip-flop (FDCE / FDPE) is never folded. With the key absent nothing
changes: the plan, the build key and the netlist are those without it
(checked on 9 designs x 2 namings, byte-identical yosys JSON). Its gain exists only on top of the timing mapping:
Vivado timer, xr import, ctl2d on the gated timing netlist vs the gated timing netlist: rv_soc +3.5 %, rv_mul +3.9 %,
rv_big +5.8 %, pooled +4.4 % (t 3.5, n 18; it changes 4 of the 7 timing design-namings and selects nothing on
mkdelayworker and raygentop); on the depth / stock mapping of the default before 0053 (dsp_pipeline off) it gave
+0.58 % (t 0.82, n 30). Every changed netlist was proven (strict register correspondence, negative
controls). Not applied to `ofx dfx` builds (a WARNING says so).

### Opt-in: low-fanout synchronous set / reset into D (`reset_fold`)

`reset_fold = N` in `[build]` (a whole number of flip-flops; `0` or absent = off) adds one step to the yosys script,
right before synth_xilinx's `map_ffs` step: a synchronous set / reset whose net is driven by logic (fine gates or
CARRY4, not a flip-flop, a port or a hard block) and reaches at most N flip-flops is unmapped into the D logic
(`dfflegalize ... -minsrst N+1` on that selection; existing yosys passes only), so abc9 maps it into the D LUT and the
slice SR pin stays unused. Asynchronous set / reset is never touched. A folded set flip-flop whose power-up value is
undefined gets INIT 1 (the power-up of the FDSE it was); every other flip-flop keeps its INIT. One synthesis and no
model (unlike `ctl2d`). A folded flip-flop whose enable has lower priority than its
set / reset (the usual form) loses its CE pin as well: the enable becomes a feedback mux in the D logic. The measured
setting is `reset_fold = 1`. The fanout limit N counts every flip-flop of the design on that set / reset bit
(dfflegalize counts the whole module, guarded flip-flops included), not only those left after the guards: e.g. a
reset net that reaches one keep flip-flop and one other flip-flop folds nothing at N = 1 (count 2), and folds the other
one at N = 2.
Which flip-flops fold is found on a trial copy of the design, and only those are rewritten. Where nothing folds the
build synthesizes the design again without the fold step and uses that netlist, byte for byte the one without
`reset_fold` (the fold step's own commands reorder yosys' internal names even when they change nothing, and abc9
then maps a different netlist: serv, or1200 and blob_merge before this rule). To keep that cheap the build's
folded synthesis stops right after the fold decision when the fold list is empty (`select -assert-any` on it, before
abc9; not with `reset_fold_ce`), so such a build pays the front of one more synthesis, not a whole one;
`rfold.json` then has "stopped_early".

Guards: never folded are flip-flops with ASYNC_REG, keep, dont_touch or IOB (attribute names in any letter case:
KEEP, Keep ...) on the cell or on its Q wire, the flip-flop fed by an ASYNC_REG flip-flop's Q (a synchroniser stage),
any flip-flop whose Q drives a flip-flop D pin (shift-register guard: a folded chain head would become a plain
flip-flop that xilinx_srl could pack into a shift register), any flip-flop whose D an input buffer drives (an input
register: nextpnr packs it into the IOB only while its D comes from the IBUF alone, and an IOB TRUE in the XDC is not
visible to yosys), and any flip-flop whose set / reset net (or the register itself) a `-through` of the XDC names
(`get_nets`, `get_pins`, `get_cells`; the net then survives synthesis, so the constraint still finds it). The XDC is
read as nextpnr reads it: a comment runs from `#` to the end of the line, and a line that then ends in a backslash
continues on the next one. Only nets that drive a set / reset pin directly are protected this way; a `-through` on a
net further upstream of the reset logic is not looked at. A
`-through` ofx cannot resolve by name (nested commands, `-of_objects`, `-filter`) gets a WARNING; the net it means
may be folded, and nextpnr then reports that the constraint matches no pin. Synchronisers without ASYNC_REG (H3): a
flip-flop whose D is the Q of a plain flip-flop (no set / reset / enable) that is itself fed straight from an input
buffer or a flip-flop Q is not folded (stage 2 of a synchroniser: a fold would put a LUT in front of D inside the
metastability window). The guard cannot tell a synchroniser from a same-clock pipeline of the same shape, so it also
keeps such a pipeline tail's reset: on the pool it costs rv_soc, rv_mul and rv_big one fold each (the UART's `valid`,
the flip-flop after its two-stage `rx` synchroniser); CONFIG["reset_fold_sync_guard"]
= 0 turns it off. A narrower variant (guard only where stage 1 is fed from an input buffer or from a flip-flop of
another clock) would keep those three folds; it is not built (yosys select cannot compare two flip-flops' clocks; it
would need the xilinx_asyncreg plugin to tag the stages). Marking synchronisers with ASYNC_REG (RTL or XDC) remains the reliable way. `reset_fold_ce = true` does the
same for clock enables (not recommended: not measured on Vivado's timer; on our own timer it cost hft_tick 10.7 % in
one screen run, seed 1, `reset_fold = 4`, before the guards). Refused with an
error: `reset_fold_ce` without `reset_fold = N > 0`, `reset_fold` together with `ctl2d` (both fold at `map_ffs`, and
ctl2d would find nothing left to select), and a value that is not a whole number >= 0. With the key absent the yosys
script, the plan and the netlist are those without it. Not applied to `ofx dfx` builds (their synthesis does not use
this script; no warning is printed).

In-build check and fold log: wherever something folds, a second yosys process checks the fold step alone (the design
right before and right after it, flow/rfold.py): every flip-flop's hardware power-up value bit by bit, then
equiv_make / equiv_struct / equiv_simple / equiv_induct with `equiv_status -assert`. The power-up compare reads the
init value per net (any wire of a flip-flop's Q net: yosys may keep it on another alias after the fold). A check that
fails, errors or uses more than its CPU-time bound prints why ("in-build check TIMED OUT: ... CPU-time bound ...;
fold not applied, the unfolded netlist is kept") and the build synthesizes the netlist again without the fold step (the same
netlist as a build without `reset_fold`) and goes on with it. The bound is CPU time, not wall time, so a loaded
machine does not change which netlist a build gets. The bound scales with the design: 120 s + 10 s per MB of the
design right before the fold (`rfold_pre.il`), at most 1800 s (rv_soc: 8 MB, 202 s bound, about 4 s used; lstm: 91 MB,
1026 s bound, 166 to 299 s used; mcml: 168 MB, the 1800 s cap, 249 s used); `OFX_RFOLD_CHECK_S` sets it outright. A
check that is still under its CPU bound after ten times as
many wall-clock seconds, at most its CPU bound + 1200 s (starved or stuck; at the 1800 s cap a build waits at most
50 min), is ended with the verdict "starved" in `rfold.json` and a WARNING, and the
build goes on with the unfolded netlist (a fold never fails a build; only a failing synthesis does). INIT guard: when
the check fails on the power-up value of folded flip-flops alone (the rest proven), those flip-flops are left out and
the fold step runs once more without them (`rfold_skip.txt`, the first run's log in `yosys.init1.log`); that netlist
is checked again and kept only if proven; the line and `rfold.json` ("init_skipped") say how many were left out.
`rfold.json` vouches for the netlist by its sha256: a
folded netlist only after its check proved the fold, the netlist without the fold step only after that synthesis
finished. A build that finds a `<top>.json` no finished record vouches for (a build cut off during the check or the
resynthesis, a netlist copied in) synthesizes it again ("[redo] yosys") instead of using it. The build prints one
line per synthesis ("reset_fold: K flip-flop(s) folded
on M set / reset net(s) ..., in-build check proven ..."), appends it to `yosys.log` and writes `rfold.json` next to
the netlist (candidates, folded count, the folded flip-flops, the count per set / reset net, the guards' counts, the
check, `netlist` = "folded" / "unfolded"); `ofx_defaults.json` gets `reset_fold_result` {folded, netlist, check,
and where the fold was not applied `fold_not_applied` with the reason}, `ofx report` prints it, and
`ofx.cli.fold_count(<impl>)` returns (count, netlist): a count of 0 means the fold changed nothing.

Seeds with the fold: where the netlist is folded (count > 0, check proven), the second member of the seed list is
the UNFOLDED netlist at the first seed, in place of the last seed: seed-1 run = folded; on a timing miss under
`seeds = "auto"` (3): seed 1 unfolded and seed 2 folded; in the as fast as possible mode and with
`[project] seeds = N` (all run) the same members from the start; a single run (`seeds = 1`) is folded. The unfolded
netlist is synthesized only when its member runs (one more yosys run, in `yosys.unfolded.log`). The best member is
kept as among seeds (a tie keeps the folded netlist); when the unfolded one wins it becomes `<top>.json` (the folded
one stays as `<top>.folded.json`, `rfold.json` "installed": "unfolded"). The run budget is unchanged: the fold
replaces a seed, it never adds a place-and-route run. With the synthesis selector's two netlists (`synth_select`,
P and S1) each arm builds its own member list from its own netlist's fold, so a miss costs 2 arms x the seeds, as
without the fold. `keep_best` seed lists keep their seeds, all folded. Nothing of this happens where the count is 0.
Where the unfolded member cannot run although the netlist may be folded (`keep_best` seed lists, a netlist given
with `--json` as by `ofx build --incremental`, a build folder without `rfold.json`), the build says so in one line.
The default: `reset_fold_default` in `ofx/defaults.py` CONFIG is the N of a build without the key (0: seed 1 is the
unfolded netlist); setting it to 1 makes the folded netlist seed 1 (not for `ctl2d` builds, which keep their own
fold).

The folded member (the default shape, `reset_fold_member2` in `ofx/defaults.py` CONFIG, 1):
a build whose `[build]` has no `reset_fold` key (and no `ctl2d`) keeps the unfolded netlist as seed 1, so a build
that meets timing on seed 1 is the build without the fold, byte for byte. When seed 1 misses timing under
`seeds = "auto"` (in the as fast as possible mode, with `seeds_parallel` and with `[project] seeds = N` from the
start), the second member is seed 1 on the netlist of the same synthesis with the fold step (`reset_fold = 1`),
synthesized then in `<impl>/fold_member/` and checked in-build like any fold (INIT guard included), where something
folds and the check proves it; otherwise (nothing folds, check failed, past its bound, starved, synthesis failed) the
build says why in one line and the second member is the plain second seed, as without the switch. Member 3 is the
next plain seed, or with the tdgp placer member (`tdgp_member`, see "The tdgp placer member" below) that member on the
folded netlist; where the folded netlist cannot be used the tdgp member takes the second slot. No place-and-route
run is added. The best member is kept (a tie keeps the build's netlist); when the
folded one wins it becomes `<top>.json` (the build's own one stays as `fold_member/<top>.unfolded.json`,
`fold_member/rfold.json` "installed": "folded"), and a later redo of place and route starts from the build's own
netlist again. The member is made again unless `fold_member/rfold.json` has the same member key (sha256 of the
member script, the build's own netlist, the fold check and gt_json_defaults code, the yosys version and its plugins):
then a proven netlist, or a verdict of "nothing folds" / "check failed", is reused without a new synthesis. Any
exception while it is made (a full disk, a permission error) is the verdict "error" with its text: the member is
then the plain seed, never a failed build. Where the seeds start at once (`seeds_parallel`, the as fast as possible
mode) the memory gate counts the member's synthesis and check too (at least 2 GB; mcml peaked at 2.47 GB). When the
folded member is kept, `versions.json` "synth" names the member's script. `seeds.json` "fold_member" and `ofx_defaults.json` "reset_fold_member" record the fold count, the check
and why the fold was not used; `ofx report` prints it. With `synth_select` each arm makes its own folded member from
its own script (2 arms x 3 runs at most, as before). Not with `keep_best` seed lists, `ofx build --incremental`,
`seeds = 1` or a build with `reset_fold` in `[build]`: `reset_fold = 0` there turns the member off for that project,
`reset_fold = N` gives the explicit shape above. `reset_fold_member2 = 0` gives the seed list of a build without it,
byte for byte. The switch is in the build key only when it differs from the shipped value (1;
`reset_fold_member2_keyfree`): builds at 1 keep their keys (an install rebuilds nothing), and setting it to 0 (or
another N) builds every project again, so no folder keeps a folded member's netlist. A custom synthesis script
without a single synth_xilinx range that holds map_ffs gets no member, with one line saying why. An XDC
`-through` the fold cannot resolve by name gives a WARNING (set `reset_fold = 0` to turn the member off). `flow/reset_fold_test.py` checks the keys, the guards (also with each guard taken out:
`--without iob|keep|xdc|negedge|xdcjoin|sync|trust|init` must fail), the in-build check and its fallbacks, the record
that vouches for the netlist (a build killed during the check), the CPU-time bound; `flow/reset_fold_fuzz.py` runs
random designs through the shipped script (proof from power-up incl. falling-edge flip-flops, co-simulation, three
broken folds that must be caught) and fixed INIT cases (set flip-flops with INIT 1 / x / 0, reset ones with INIT 0 / 1,
behind submodule ports; `--without init` must fail them); run both after every yosys or plugin change.

Evidence (`reset_fold = 1` against the same build without it): Vivado timer, our placement and routing imported (a
run counts only if the import of both arms was faithful), seeds 11, 12 and 13, both arms with every other option on
and the same nextpnr command line, one synthesis netlist per arm. Design means: rv_soc +10.7 %, rv_mul +7.3 %, rv_big
+7.9 %, hft_tick +5.3 %, vexriscv +2.5 %, or1200 +7.8 %, axi_xbar -2.2 %. Unchanged (identical netlists): bram, bgm and
fir. raygentop could not be imported (every run of both arms was rejected by the importer). Mean over the 7 measured
designs +5.6 %; over the 10 designs with a number (the 7 measured
plus the 3 unchanged at 0), +3.9 %. Three of the gainers (rv_soc, rv_mul, rv_big) are
the same CPU core, so the evidence is narrower than seven designs. The pre-registered verdict was inconclusive:
axi_xbar's mean is below the registered -1.5 % floor per design (its worst path is in logic the fold did not touch
but abc9 mapped differently), and raygentop had no valid run. Three further seeds for axi_xbar (14, 15, 16; a
separate rule written before they ran) gave +2.2, +2.9 and +9.9 % (mean +5.0 %); all six seeds pooled give +1.4 %
(sd 5.5), so the three-seed loss is within seed noise. The registered verdict stays inconclusive (the extra seeds
were not part of it, and raygentop has no valid run). With one netlist per arm the seeds vary placement and
routing only, not the synthesis. No counted run had a hold violation that the build without the option did not have. Every
timed netlist with the option was proven equivalent from power-up to the one without it (flow/ctl2d_equiv.py, strict
register correspondence; its negative controls did not prove); the proofs above were run by hand with
flow/ctl2d_equiv.py, which now also proves folded falling-edge flip-flops. axi_xbar was proven on copies of both
netlists with the $print cells removed. Those measurements predate the trial-copy fold: then the option changed a
netlist even where it folded nothing (abc9 mapped a reordered netlist: raygentop, or1200, mkpktmerge, blob_merge);
now such netlists are the ones without the option.

### Hold fix (`hold_fix`): default warnings, `true` = failing verdict

- `hold_fix` not set (the default, with an install whose nextpnr has `-o hold-warn`, on xc7a35t-1 / xc7a50t-1): the
  hold model and the fix run (`-o hold-model -o hold-fix -o hold-fix-search -o hold-warn`, and `-o hold-noclock` /
  `-o hold-shared-pin` / `-o hold-reuse` / `--router2-opt timeAll=1` when the install's nextpnr has them, see below); what the model leaves after
  the fix is printed as warnings (count and the five worst; checks the model cannot bound are listed on their own)
  and does not fail the build. It adds 0-30 s of nextpnr time on small designs and several minutes on designs
  with many LUT-RAMs (hft_tick: about 3.6 -> 9-11 min for the whole build). On other parts, with an older
  nextpnr and in `ofx dfx` builds it is off with a note.
- `hold_fix = "warn"`: the same, set explicitly (refused with a nextpnr that lacks `-o hold-warn`).
- `hold_fix = true`: the failing verdict described below (unchanged meaning).
- `hold_fix = false`: no hold options at all, the build as before this default (identical FASM).
- `hold_fix_budget = S` (opt-in, seconds, 0 = none; with the fix on): the fix starts no pass and places no buffer
  once S seconds are used up; the flags left are then warnings and the routing is that of the last finished step.
  There is no default cap. The fix's seconds and counts (detours, buffers, flags left, unbounded checks) are printed
  in nextpnr.log ("Hold-fix summary:") and in the `ofx build` report ("hold fix:").
- The fix checks setup after every pass, against the start of the fix: a pass after which a clock that met its
  constraint misses it, a clock that missed it lost more than 20 ps of period, or the setup WNS over all paths
  (between clocks, `set_max_delay`, I/O included) went from >= 0 to < 0 or fell by more than 20 ps, is undone (its
  detours, buffers and reroute: the netlist and routing of before the pass come back) and the fix stops ("Hold-fix
  pass N undone"). An undone build is the unfixed build as a netlist and routing; its FASM lines may come in another
  order, so an identity check on such a build compares the sorted FASM lines or the frames (the FASM writer does not
  sort and must not).
- Opt-in, nextpnr only: `-o hold-undo-fallback[=PS]` (patch 0063; off unless given, no `ofx` key; on a direct
  build pass it with `flow/build_openxc7.py --nextpnr-arg`). Where the rule above would undo a pass whole (undo by
  target, patch 0061, found none of the pass's fixes on the setup path that lost, or used its reruns), the pass is
  kept when its setup loss against the start of the fix is within PS. The default is the larger of 50 ps and 0.5 % of
  the clock's achieved period at the start of the fix, i.e. about 0.5 % of its Fmax; the tolerance only ever applies
  to a clock that already misses its constraint, so it is measured on what the build reaches, not on the target. A
  clock that met its constraint, and an all-paths WNS that was >= 0, get no tolerance: the option never makes a
  passing clock fail. Above the tolerance, the half of the pass's fixes nearest the path that lost is taken back and
  the pass runs again with the other half, until the loss is within the rule or the tolerance (at most 24 rounds,
  then the whole-pass undo). `=0` keeps only what the 20 ps rule allows. Each step and each early exit prints a line
  ("Hold-fix pass N kept ...", "... (hold-undo bisect round r)", "... undone after ..."), and the summary names them.
  The one failing case found so far is hft_tick at placement seed 2 with the draft router option `--router2-opt
  critRip=3` (not in the release): in Vivado's timer on the faithful import it leaves 28 failing hold endpoints (WHS
  -0.160 ns) without the option and 0 (WHS +0.016 ns) with it, at 102.27 -> 102.12 MHz with the default tolerance and
  102.27 MHz with `=0`. `=0` bisects three passes there and its hold step takes about 1.7-1.9 times as long as with
  the default (805 s against 423 s; a later pass makes again fixes an earlier bisect took back, and is bisected
  again). On the five bench designs (seed 1) no pass reaches it.
- The verdict line names what the closing analysis leaves below 0 hold slack (since 0063, with or without the
  option): `Hold-fix verdict: N hold violation(s) counted; M endpoint(s) left below 0 hold slack (the worst X ps),
  reported as warnings, not failing (-o hold-warn).` under the default form; `Hold-fix verdict: N hold violation(s)
  remain.` only when nothing is below 0. Under `hold_fix = true` and `-o hold-strict` the count is taken against the
  20 ps guard, not against 0: an endpoint with 0 to 20 ps of hold slack is named as left below 0 and the worst value
  reads 20 ps too low (the pass/fail result is not affected). Before 0063 the default form printed `0 hold violation(s) remain.` also when
  the warning lines above it listed endpoints below 0.
- The fix aims at the 20 ps guard band (unchanged). A cross-clock-buffer hold violation that the timer reports
  without a data path (e.g. BUFR to BUFG crossings) cannot be fixed: it stays a flag ("no arc outside one site on the
  path" with `hold_fix = true`, a warning under the default form). This is a documented limit.
- A buffer for a sink inside a pblock is placed inside that pblock (as its member) or not at all.
- Under the default form the timing reports up to the end of routing are nextpnr's own (as without the model: the
  same ERROR lines and exit status); the hold model comes in after routing and nothing it or the fix does raises an
  error. A build with a real partition (prerouted / preplaced / partition pins, a pblock with CONTAIN_ROUTING,
  partition pins or EXCLUDE_PLACEMENT) is not fixed and its model flags are warnings; a pblock that only places its
  cells (e.g. a BUFR clock-region constraint) is fixed.
- The model also checks a flip-flop fed only by an SRL / LUT-RAM read at a constant address; that start has no
  measured setup clock-to-out (the setup report was unchanged on the measured runs).

- Clocks no clock reaches (since 0084): with an install whose nextpnr has `-o hold-noclock`, the hold fix also passes
  it (`hold_fix` unset, `"warn"` or `true`). A clock net whose combinational fan-in ends only at register outputs and
  constants, with no clock constraint, clock buffer, pad or MMCM / PLL on the way -- a latch gate decoded from
  flip-flops (yosys makes latches from incomplete `always @(*)` cases), a register-divided clock without a BUFG or a
  `create_generated_clock` -- gets no hold check: paths from or to its registers and latches are not timed, as
  Vivado's `no_clock`. Each such net is named in a nextpnr warning (`hold-model: -o hold-noclock: no clock reaches
  clock net '...' (its fan-in ends at register outputs and constants): its N register input(s) get no hold check`) and the crossing report lists the endpoints as "not
  timed". Latch transparency (D to Q while the gate is open) is not checked, by us or by Vivado. Before 0084 such a
  startpoint made every endpoint it reached unmodelled, and the build reported "HOLD NOT CLOSED" with checks the model
  cannot bound (raygentop: 892); now those endpoints are checked against their real clocks and fixed. On designs
  whose clocks all come from clock buffers the option changes nothing (identical FASM); the build key changes once.
  `hold_fix = false` passes no hold option at all.

The rest of this section describes `hold_fix = true`.

`hold_fix = true` in `[build]` turns on nextpnr `-o hold-model -o hold-fix` (release patch 0050, model refitted in
0051). It is off by
default and kept outside the defaults above, so a project that does not set it keeps its build key and its
bitstream. Without it nextpnr's hold check on these parts is optimistic: it takes the slow-corner route delay as the
shortest one, sees no clock skew between clock regions and uses stub hold times, so it reports no hold violation on
builds that fail Vivado's hold check (faithful imports of release builds: 7 of 12 bench runs failed, down to
-0.135 ns, all on paths that cross a clock region).

- What it does: the hold model times hold the way Vivado's fast-corner check does on one BUFG: a lower bound of each
  route's fast-corner delay per sink class, the clock skew between clock regions per capture site (flip-flop,
  LUT-RAM, block RAM, DSP), Vivado's hold times, and every startpoint within 4 cells of the endpoint. The fix then
  lengthens each flagged path, on the arc with the most setup slack, by a routing detour or a LUT1 feed-through
  buffer, and skips an arc where the added delay would bring it within 50 ps of the worst setup slack. The log ends
  with `Hold-fix: setup WNS ... before the fix, ... after.` (a warning if it got worse) and
  `Hold-fix verdict: N hold violation(s) remain.` (since 0063, with endpoints below 0: `Hold-fix verdict: N hold
  violation(s) counted; M endpoint(s) left below 0 hold slack (the worst X ps).`).
- Guard band (since 0051): an endpoint counts as failing when the model's hold slack is below 20 ps, not below 0, and
  the fix pads to that. The model was refitted in 0051 on faithful Vivado imports of the bench builds and its
  per-endpoint margin on held-out seeds was as small as 5 ps, so the 20 ps stay until more than one die and one clock
  buffer are measured. `ofx` passes no `-o hold-guard`, so the default 20 applies; nextpnr `-o hold-guard=0` gives
  the zero-slack rule back.
- Detour search (since 0054): with an install whose nextpnr has `-o hold-fix-search` (patch 0054), `hold_fix` also
  passes it. When the fix's ordinary detour cannot reach the guard band, a bounded search over free wires looks for a
  loop-free detour of the needed length (within the room the setup guard allows); a RAMB36 address pin's two halves
  are detoured together or buffered. On the 20-run bench (4 designs x 5 seeds, 5 ns) runs whose model verdict fails
  after the fix went from 8 to 3 and the one real Vivado hold failure of the 0053 fixer (rv_big seed 5, WHS -0.052 ns)
  was removed (+0.109); hft_tick's flags left went from 410 / 571 / 325 to 15 / 41 / 7 (seeds 1-3). Vivado setup WNS
  was equal on all 15 changed bench runs, setup TNS worse on 8 of them (up to 4 %).
- Verdict (with a nextpnr that has `-o hold-strict`): after the fix the build fails when a modelled hold endpoint has
  model slack below 0, or below the guard band on an endpoint class whose measured model margin is under 20 ps (today:
  ICAPE2 pins). Endpoints with model slack in [0, guard) on other classes are warnings: their count and the five worst
  are printed. Endpoints the model cannot bound fail as before. The fix still aims at the guard band.
  `hold_strict = true` (with `hold_fix`) restores failing below the guard band everywhere. Evidence: endpoint-level
  comparison of the 20 fixed bench builds and hft_tick seed 1 against Vivado's hold dumps (30,430 endpoints, the model
  above Vivado's slack on none, thinnest margin 5 ps on an ICAPE2 pin, 20 ps on every other class); on the bench the
  failing runs go from 3 to 1.
- Parts: xc7a35t-1 and xc7a50t-1 only (one die, where the skew was measured). `ofx build` refuses the key on any
  other part and with a nextpnr that lacks `-o hold-model`.
- The build fails when the model still flags an endpoint after the fix: nextpnr exits non-zero with
  `ERROR: Hold/min time violation: N remain after hold-fix`, `ofx build` prints `seed N: failed (rc 1)`, and with
  `seeds = "auto"` the next seeds are tried as for a seed that misses its clock (the build keeps the fastest seed
  that passes, which can be slower than a dropped one). This is not rare: with 0051 at 5 ns on the bench (4 designs x
  5 seeds) it happened on 10 of 20 runs (1 to 11 endpoints left; 4 of them only because of the guard band; with
  0050: 7 of 12 runs). Of the 6 such builds checked in Vivado, 5 were hold-clean and one (rv_mul seed 1) had a real
  violation, on the endpoint the model had flagged. The model is
  conservative on purpose (at its closest 5 ps below Vivado's slack on held-out seeds, about 170-200 ps at the
  median), and the guard band adds 20 ps.
- "Clean" means clean by this conservative model. It is not a Vivado sign-off; check hold in Vivado where it
  matters.
- An endpoint the model cannot bound is reported as a hold violation (`hold not modelled for ...`) and never fixed,
  so the build fails: a capture clock driven by anything but a BUFG (BUFR, BUFH, BUFIO, BUFMR, fabric), launch and
  capture on two clock nets (also two BUFGs of one MMCM), a path from an input port or a clockless startpoint. A
  design whose LUT-RAMs are written across a clock region row on many paths cannot be fixed and fails too (hft_tick:
  2598 flagged endpoints with 0050; with 0051's model at a 0 ps guard 1372 flagged and 325 left after the fix, mostly
  LUT-RAM inputs that get no detour; not run with the 20 ps guard).
- DFX: `ofx dfx build` does not apply it (the fix is not region-aware) and prints a warning saying so; check the
  hold timing of a DFX design in Vivado.

Evidence: on 12 bench runs (bram, rv_big, rv_mul, rv_soc x 3
seeds, 5 ns clock) every build with `hold_fix` is hold-clean in Vivado (faithful import, WHS +0.046 to +0.098 ns)
and its Vivado Fmax is unchanged to the picosecond. At a clock the design meets, `ofx build` of the bench's block-RAM
design at 7 ns gives 144.51 MHz with and without `hold_fix` (7 detours, 1 buffer, 0 left), qor_rv_soc at 8 ns
128.09 MHz both ways (16 detours, 1 buffer); in Vivado (faithful import of the bench build of the block-RAM design at
7 ns, seed 1) the build has 2 failing hold endpoints without the fix (WHS -0.033 ns) and none with it
(WHS +0.113 ns), setup met in both. With 0051: on the 20 bench runs the fix's setup WNS
and nextpnr Fmax are unchanged on all 20; in 11 faithful imports of these builds no build the model passes fails in
Vivado (5 pass in both, WHS +0.066 to +0.103 ns), 5 that the model fails are hold-clean in Vivado, and the one
Vivado failure (rv_mul seed 1, WHS -0.101 ns) is on the endpoint the model flags, so that build fails; the Vivado
setup WNS of every imported build equals that of the same seed built without the guard. `ofx build` of the block-RAM design at 7 ns: 144.51 MHz, 7 detours + 4 buffers, 0 left.

### Opt-in, nextpnr only: timing-driven global placement (`--placer-static-tdgp`)

`--placer-static-tdgp W[:key=value...]` (patch 0064) and the two legality checks `-o lane-x-o5carry-check` and
`-o hold-we-group` (patch 0065) are off unless given and have no `ofx` key. On a direct build pass them with
`flow/build_openxc7.py --nextpnr-arg` and `--opt` (or on the nextpnr command line). The measured setting, with the
static placer and the hold fix of the release defaults:

```
--nextpnr-arg=--placer-static-tdgp=64:te=200:tau=100:cap=256:lord=1
--opt hold-undo-fallback --opt hold-we-group --opt lane-x-o5carry-check
```

- What it does: the static placer's global placement minimises wirelength + lambda * phi, where phi = te * ln(sum
  over endpoints of exp(-slack / te)) is a soft worst path delay on the placer's own delay estimate (lambda = W / the
  mean delay slope). The derivative of phi gives each driver-to-sink arc a weight, its share of the near-critical
  endpoints (the worst endpoint counts 1, one te better 1/e; at a cell an output's share is split between its inputs
  by exp(-(slack_in - slack_min) / tau)), so an arc that feeds many near-worst endpoints is pulled hardest. Every arc
  is pulled together with min(cap, W * share), smoothed over the timing updates. `lord=1`: in the logic
  legalisation, among cells of one cluster size, those with the largest share take their sites first.
- Keys: `te` (ps, default 500), `tau` (ps, 200), `mom` (smoothing, 0.5), `cap` (64), `lord` (0), and `start`,
  `every`, `ramp`, `netw`, `pre`, which the measured setting leaves at their defaults (active from the first
  iteration, timing every 10 iterations, no ramp, the placer's usual criticality net weights kept, the arc weights in
  the preconditioner). Only the measured setting has been checked against Vivado.
- `-o lane-x-o5carry-check`: a slice position whose 6LUT and 5LUT both have 5 inputs, with the 5LUT output on the
  carry DI of that position, takes no flip-flop fed through the X bypass pin, neither of that position nor of the next
  position of the same CARRY4. Vivado refused such slices on import 7 of 7 times and accepted the same LUT pair
  without the X use 769 of 769 times; the rule is empirical (the next-position case rests on one observation) and may
  be wider or narrower than Vivado's.
- `-o hold-we-group` (acts only with the hold fix): when the fix buffers a block RAM write-enable pin (WEA* /
  WEBWE*), every pin of that group on the same net moves to the buffer too. With a narrow port one logical write
  enable drives several physical pins; buffering only some of them is a split the netlist cannot express.
- Multi-clock designs: every endpoint counts with its worst slack over the clock pairs the timing analysis times with
  a known requirement: a clock edge to itself, opposite edges of one clock, two clocks of one primary, and multicycle
  / max-delay paths. Paths between unrelated clocks, false paths and paths from or to an unclocked port carry no
  weight. All five bench designs have one clock edge, so the weighting of the other pairs is untested against Vivado.
- Measured (Vivado's timer on faithful full imports of our placement and routing, 15 runs: bram, rv_soc, rv_mul,
  rv_big at placement seeds 4-6, hft_tick at seeds 4, 5, 9; the measured setting above against the release build of
  the same seed): mean Fmax +2.5 % (sd 3.1, paired t 3.1); per design rv_soc +4.5 %, rv_big +3.7 %, rv_mul +3.7 %,
  bram +0.3 %, hft_tick +0.2 %; single runs from -3.0 % to +7.5 %; no failing hold endpoint in any run. The noise of
  one run is about 1.5 %, so the gain is in the mean, not in every build.
- Cost: the router takes about 1.5 times as long (router2 time on the 15 runs 489 s -> 736 s in all).
- Without the options of 0064 and 0065 the placement, routing and FASM are those of patch 0063.
- Key `blk=1` (patch 0089): the arcs with an end on a movable DSP48E1 / RAMB18E1 / RAMB36E1 get no pull until the
  DSP / BRAM legalisation step. `ofx` uses this setting with `blk=1` as its tdgp placer member (see "The tdgp placer
  member" below), not as a default for every run.

### Opt-in, nextpnr only: timing-driven negotiation and LUT pin re-choice after routing (`tdNeg`, `pinRoute`)

Two router2 passes of patch 0066 run after the first legal routing, before the critical re-route. Since patch 0082
the `ofx` default `route_bundle` (table above) passes the measured setting below together with `-o hold-converge`,
the computed timing and pin exchange and `upSearch`; on their own (nextpnr only) they are off unless their keys are
given. On a direct build pass them with `flow/build_openxc7.py
--nextpnr-arg` and `--opt` (or on the nextpnr command line). The measured setting, with the release defaults:

```
--opt hold-undo-fallback=0
--nextpnr-arg=--router2-opt=postWork=1.2 --nextpnr-arg=--router2-opt=postIterK=0.8
--nextpnr-arg=--router2-opt=postFloor=450000 --nextpnr-arg=--router2-opt=pinRouteHold=20
--nextpnr-arg=--router2-opt=tdNeg=6 --nextpnr-arg=--router2-opt=pinRoute=12
```

- `tdNeg=N` (timing-driven negotiation): up to N rounds. A round rips up the connections within `tdNegWindow`
  (0.4 ns) of the worst setup slack and routes them again with the negotiated router, now weighted by their routed
  criticality; the legal result is judged by one critical re-route round and the timer. The best routing seen is
  kept; the pass stops after two rounds in a row without a better worst slack, or at its budget.
- `pinRoute=ROUNDS` (LUT pin re-choice): each round takes the LUT sites with an input in the critical band of the
  routed timing, rips up their inputs and routes them again site by site, most critical input first, through the
  LUT's permutation pips, so the physical pin and the route are chosen together. A round is kept when the worst
  slack goes up (or ties and the total negative slack goes up), else restored; the next round takes half as many
  sinks.
- Hold: the pin re-choice makes some inputs faster and has no hold protection of its own beyond `pinRouteHold=PS`
  (with the hold model, a LUT site is put back when an input that got faster would end below PS of model hold
  slack; in the 30 screen runs it never fired). It relies on the hold fix after routing, which is why the measured
  setting runs the hold fix with `-o hold-undo-fallback=0`. On the 15 measured runs Vivado found no failing hold
  endpoint; our own hold model left 20 endpoints below 0 on one run (hft_tick seed 5, worst -146 ps, against 2 without
  the passes), where Vivado's worst hold slack was +0.010 ns.
- Work budget (deterministic, no clock): the two passes share postWork x (the main loop's search steps + its
  iterations x postIterK x arcs) + postFloor search steps; tdNeg gets half of it when both run (`postShare`), the
  pin re-choice the rest. Other keys (`tdNeg*`, `pinRoute*`) are listed in the patch's description; only the
  measured setting has been checked against Vivado.
- Measured (Vivado's timer on faithful full imports of our placement and routing, 15 runs: bram, rv_soc, rv_mul,
  rv_big at placement seeds 4-6, hft_tick at seeds 4, 5, 9; the measured setting against the same build without
  it): mean Fmax +2.5 % (sd 2.7, paired t 3.7); per design bram +2.7 %, rv_soc +0.0 %, rv_mul +5.1 %, rv_big +3.4 %,
  hft_tick +1.4 %; single runs from -0.3 % to +8.7 %. The gain is in the mean, not in every build.
- Cost: the router takes about 1.3 times as long (router2 time on the 15 runs 490 s -> 651 s in all).
- Not yet measured together with `--placer-static-tdgp`.
- Without the keys the placement, routing and FASM are those of patch 0065.

### One hold detour per shared pin (`-o hold-shared-pin`, passed by `ofx` with the hold fix)

`-o hold-shared-pin` (patch 0067) acts only with the hold model and the hold fix. `ofx` passes it with the hold fix
(`hold_fix` unset, `"warn"` or `true`, on the parts the hold model is measured for) when the install's nextpnr has
the option, right after `-o hold-noclock`; a nextpnr without it gets the line without it. It has no `ofx` key of its
own (`hold_fix = false` drops it with the other hold options) and `ofx dfx` builds do not get it. The build key
changes once. On a direct build pass it with `flow/build_openxc7.py --opt hold-shared-pin` (or on the nextpnr command
line).

- Measured with the `ofx` default nextpnr options (our timer, nextpnr 0085, with and without the option, seeds
  501-503): on aes, bgm, blob_merge, bram, diffeq2, epfl_mult, fir, hft_tick, or1200, raygentop, rv_big,
  rv_mul, rv_soc, sha256, vexriscv and vtr_sha the Fmax is the same in all 48 pairs (FASM the same in 39; the others
  differ only in hold detours off the critical paths), hold closed in every run, build time -3 %. On mkpktmerge
  (LUT-RAM FIFOs) all three seeds without the option hit the 2-hour limit inside the hold fix (1539-2083 hold
  violations left, no bitstream); with it the hold fix closes and the builds end in 1357-1555 s. The `ofx` build of
  mkpktmerge seed 321: 168.32 MHz with 48 hold endpoints open in 1096 s -> 173.85 MHz, hold closed, 617 s.

- What it does: the write-address pins of the LUT-RAM cells of one slice end on one physical pin, so one net can
  have several hold targets on the same pin. Without the option each of them takes its own detour, each one starting
  from the branch already detoured and adding the full deficit again; the pin is also a setup-timed address, the pass
  loses setup, and undo by target (patch 0061) takes all fixes on that net back, which leaves the endpoints below 0.
  With the option the targets of one net on one physical pin take one detour per pass, sized for the largest deficit
  among them and bounded by the least setup budget, and the others share its result (and its take-back); the setup
  guard of such a target uses the least setup slack of every timed sink on that pin.
- Measured (Vivado's timer on faithful full imports, two builds, both with the 0064-0065 setting above and the
  option, against the same build without it): rv_big placement seed 8: 8 failing hold endpoints (WHS -0.089 ns,
  the write-address pins of one slice's LUT-RAMs) -> 0 (WHS +0.093 ns), Fmax 141.12 MHz unchanged; hft_tick seed 9:
  Fmax 106.92 -> 114.01 MHz, WHS +0.058 ns in both, no failing hold endpoint in either. Our own model on the rv_big
  build: 18 endpoints left below 0 (worst -223 ps) -> 0, no fix taken back by undo by target. Two builds are not a
  measured mean; the hft_tick gain is one run.
- What it does not cover: a block RAM address pin that the fix buffered and that is short again after the re-timing
  once the passes are used up (seen once in Vivado, rv_big seed 6 with the timing-driven negotiation of 0066, WHS
  -0.024 ns), and endpoints left for other reasons (on the hft_tick build our model still leaves 12 below 0, worst
  -155 ps, against 14 without the option; Vivado found none failing). Not measured together with the 0066 router
  passes.
- Without the option the placement, routing and FASM are those of patch 0066.

### Hold-fix passes that run again reuse their detours (`-o hold-reuse`, passed by `ofx` with the hold fix)

`-o hold-reuse` (patch 0086) acts only with the hold model and the hold fix. `ofx` passes it with the hold fix
(`hold_fix` unset, `"warn"` or `true`, on the parts the hold model is measured for) when the install's nextpnr has
the option, right after `-o hold-shared-pin`; a nextpnr without it gets the line without it. It has no `[build]` key
of its own (`hold_fix = false` drops it with the other hold options; the switch `hold_reuse` in `ofx/defaults.py`
CONFIG, 1, set to 0 gives the line without it) and `ofx dfx` builds do not get it. The build key changes once. On a direct build pass it with `flow/build_openxc7.py --opt hold-reuse` (or on the nextpnr command
line).

- What it does: undo by target (patch 0061), the hold-undo bisect and a pass held out under `-o hold-converge` put
  back the routing of before the pass and run the pass again, which searched every hold detour again. With the
  option, when the detour step starts from the same routing and placement as the run before, a detour search whose
  inputs did not change (same target, its net untouched, no wire in its search box changed by a search that differs
  between the two runs) binds the detour of the run before again instead of searching.
- Measured (our timer, 20 pairs with and without the option on hft_tick, mkpktmerge, bram, rv_soc, or1200, fir and
  raygentop, 19 of them with the `ofx` default nextpnr options): the FASM is the same in every pair. Hold-fix time
  -24 to -27 % on builds whose passes run again (hft_tick seed 232: 612 -> 445 s, build 890 -> 736 s; mkpktmerge
  seed 321 without `-o hold-shared-pin`: -24 %), no change on the others.
- Exception: with `hold_fix_budget` (`-o hold-fix-budget`, opt-in) the fix stops on time, and with reuse it gets
  further within the same budget, so the FASM can differ from a run without reuse there. Without a budget it is exact.

### Endpoints of the final report timed from routing on (`--router2-opt timeAll=1`, passed by `ofx` with the hold fix)

`--router2-opt timeAll=1` (patch 0088) acts only with `-o hold-model`. `ofx` passes it with the hold fix (`hold_fix`
unset, `"warn"` or `true`, on the parts the hold model is measured for) when the install's nextpnr has it, right
after `-o hold-reuse`; the switch `time_all` in `ofx/defaults.py` CONFIG (1) set to 0 gives the line without it.
`ofx dfx` builds do not get it. The build key changes once: with an install whose nextpnr has the option (and
`-o hold-reuse`, and the tdgp member below) every project on the hold-fix line is built again once; projects off
that line (`hold_fix = false`, other parts) keep their key and their outputs.

- What it does: under `-o hold-model` the final timing report times three endpoint classes the chipdb leaves untimed:
  the LUT-RAM / SRL data input DI2, the RAMB36 address halves without a chipdb arc (mirrored from the other half) and
  the clocked LUT outputs of LUT-RAM / SRL with a constant read address. Without the key these were timed only from
  postRoute on, so the router (and critReroute, tdNeg, pinRoute, pin exchange) treated their arcs as non-critical
  while the report timed them. With the key they are timed from preRoute on. It includes the routing, hold-fix and
  report part of `-o di2-timed-early` (that option also times DI2 during placement).
- Which builds it changes (report endpoints the main router never checked without it, the `ofx` default line, seed
  2001): mkpktmerge 1824, bgm 107, rv_big 52, bram 49, rv_soc 38, rv_mul >= 38 (the first audit's method counted too few), or1200 32, fir 2, vexriscv 2. Designs
  with none of these endpoints (aes, blob_merge, diffeq2, epfl_mult, hft_tick, sha256, vtr_sha) give the same FASM.
- Measured (our timer, 17 designs x 3 seeds, same placement on both sides): bgm 43.07 -> 49.92 MHz (the vendor timer
  has the same SRL D endpoint class worst without the key); without bgm the mean is +0.2 %; bram -1.2 %, fir -0.8 %
  (the router now serves endpoints it ignored). It is a correctness fix, not an Fmax option.
- `NPNR_TIMEALL_AUDIT=FILE` (report only) writes the report endpoints the router had no setup check for.

### The tdgp placer member of a build that misses timing (`tdgp_member` in `ofx/defaults.py`)

When seed 1 misses timing under `seeds = "auto"` (from the start in the as fast as possible mode, with
`seeds_parallel` and with `[project] seeds = N`), one member of the seed list places with timing-driven global
placement and the block-arc rule (patch 0089) instead of being a plain seed:
`--placer-static-tdgp 64:te=200:tau=100:cap=256:lord=1:blk=1 -o lane-x-o5carry-check -o hold-we-group` (the
setting measured as a member; `lane-x-o5carry-check` is part of the member only). No place-and-route run is added
and seed 1 is never the member, so a build that meets timing on seed 1 is unchanged. The slots:

- reset_fold's folded member in use (something folds and the check proves it): member 2 = seed 1 on the folded
  netlist, member 3 = seed 2 with the tdgp member on the folded netlist (`seeds/s2fp`).
- otherwise (nothing folds, the fold not proven, no folded member): member 2 = the last seed with the tdgp member on
  the build's netlist (`seeds/s3p` with 3 seeds), member 3 = the plain second seed. With 2 seeds the folded member,
  when in use, takes the second slot and there is no tdgp member.
- with `reset_fold = N` in `[build]` (seed 1 folded, member 2 the unfolded netlist): member 3 = seed 2 with the tdgp
  member on the build's (folded) netlist.
- with `synth_select` (two netlists placed and routed, the faster kept): each arm has its own seed list with the same
  slots, so at most 2 arms x 3 runs as before.

The best run is kept as among seeds (a tie keeps the plain run; a run that ends hold-open loses to any run that
closed). `seeds.json` marks the member's run with `"member": "tdgp"` and, when it is kept, `"kept_member"`. It runs
only on the measured line: `placer_tuning` (the static placer on a calibrated part) with `route_bundle` and the hold
fix, and with a nextpnr that has the key; elsewhere the plan has no member. Not with `keep_best` seed lists or
`ofx build --incremental`. The switch `tdgp_member` (1) set to 0 gives the seed list of a build without it and the
build key of a build without it. Wall time: on a miss the tdgp member on the folded netlist waits for the folded
member's synthesis and check (both use that one netlist), so with `seed_jobs` >= 2 a fold design's miss path takes
that much longer than before, where the plain second seed started at once; the run count and the results do not
change. With the member in use the `ofx report` line of the folded member, `seeds.json` and `fmax_mode.json` name
the member when its run is kept. Measured as a best-of-3 member (our timer, build/tconf, fresh seeds 2007-2009 on
17 designs): mixed gain +1.74 %, +1.29 % without the best design, hold-out designs +0.29 %; 8 designs gain >= 1 %; no
run left hold open. On a direct build: `flow/build_openxc7.py --seeds 3 --seeds-auto
--placer-member-arg=--placer-static-tdgp --placer-member-arg=64:te=200:tau=100:cap=256:lord=1:blk=1 ...`
(`--placer-member-name` names it).

### Opt-in, nextpnr only: LUT-RAM data input DI2 timed from placement on (`-o di2-timed-early`)

`-o di2-timed-early` (patch 0068) is off unless given and has no `ofx` key. On a direct build pass it with
`flow/build_openxc7.py --opt di2-timed-early` (or on the nextpnr command line).

- What it does: the data input DI2 of LUT-RAM and SRL cells is timed as DI1 (the chipdb's DI1 setup and hold, 100 ps)
  from placement on, so placement, routing and the passes after them see it. Without the option only the final
  analysis after routing times DI2, under `-o hold-model`.
- `-o lutram-di-dump=FILE` (report only, changes nothing): FILE.place and FILE.route list the slack of every
  connected DI1 / DI2 input, with its bel and net, after placement and after routing and the hold fix.
- Measured (Vivado's timer on faithful full imports, 24 pairs: rv_soc, rv_mul, rv_big at placement seeds 31-38, the
  option on top of the 0063-0067 settings above against the same build without it): mean Fmax +0.79 % (sd 6.1,
  paired t 0.63); per design rv_soc +2.4 %, rv_mul -0.2 %, rv_big +0.1 %; no failing hold endpoint in any of the 48
  builds. That is neutral: this is a timing-correctness option and no Fmax gain is claimed. Without it Vivado's worst
  path ended on a LUT-RAM / SRL cell in 2 of the 24 builds, with it in none. bram and hft_tick: FASM identical with
  and without (no DI2 in use).
- Without the option the placement, routing and FASM are those of patch 0067.

### LUT outputs forced out through an xMUX pin (`-o o5-exit`; `ofx` default `strict`)

`-o o5-exit=MODE[,PS[,FRAC]]` (patch 0069) is off unless given. `ofx build` passes `-o o5-exit=strict` by default
with the release placer stack (`[build] o5_exit`, table above; `o5_exit = "off"` turns it off). On a direct build
pass it with `flow/build_openxc7.py --opt o5-exit=strict` (or on the nextpnr command line).

- What it does: a LUT on a 5LUT bel (O5) or a flip-flop on an x5FF bel can leave its slice only through the
  AMUX..DMUX pin, and Vivado's timer makes every LUT input fed that way about 190 ps slower. The option charges PS
  (default 190) on such arcs:
  - `report`: nothing changes; after routing the timer runs without and with the charge and logs both.
  - `soft`: the charge is part of the placement timing, the sa-refine arc model and the routed arc delays.
  - `hard`: soft, and from before legalisation the FRAC (default 0.3) most critical cells that drive a LUT input may
    not sit on a 5LUT or an x5FF; the rule is part of the slice's validity, so the legaliser and every later move
    keep it.
  - `strict`: soft, and the rule holds for every cell that drives a LUT input; such a LUT also shares its letter with
    no LUT of another cluster.
  Cells whose bel inside the letter is fixed by their cluster, and LUT-RAM / SRL cells, are exempt.
- The charge is setup-only: the hold model takes its minimum route delay from the delay without it. Without
  `-o hold-model` the timer's minimum delay of a charged arc is also the delay without it; that part is implemented
  and inert without the option, but no run has shown its effect yet (the one build without the hold model had no hold
  violation to fix).
- Measured (Vivado's timer on faithful full imports, `-o o5-exit=hard` on top of the 0063-0067 settings above against
  the same build without it): or1200 at placement seeds 31-36: mean Fmax +6.22 % (sd 5.11, paired t 2.98), single
  runs from -2.55 % to +13.04 %; rv_soc, rv_mul, rv_big at seeds 31-34 (12 runs): +1.66 % (se 1.01), so no harm
  shown there and no gain claimed. No failing hold endpoint in any of the 36 builds. Measured on these four designs
  and in mode `hard` only.
- Measured for `strict` (the `ofx` default; Vivado's timer on faithful full imports, `-o o5-exit=strict` on top of
  the 0063-0067 settings above against the same build without it, 11 designs x 3 seeds): pooled +4.72 % (sd 5.06,
  paired t 5.35, 26 of 33 builds better); gains on or1200, vexriscv, vtr_sha, aes, epfl_mult, rv_soc and sha256
  (+5.3 to +10.2 % per design), flat on rv_mul, rv_big, bram and hft_tick (-0.33 to +0.18 %); single builds from
  -4.8 % to +13.9 %, so one seed can lose a few percent. Failing hold endpoints in 0 of the 33 imports with it, in 2
  without. Not measured on the `ofx` default stack without the 0063-0067 settings, on DFX builds, or on designs near
  full LUT / flip-flop use (there patch 0075 keeps the rule for the most critical cells only, or restarts the
  legalisation in mode `hard` / `soft`; `-o o5-exit-guard=FRAC[,PROBES]` sets its limits, `off` turns it off).
- Since patch 0071 the cells under the rule in `hard` and `strict` are kept by name, so a mark stays on its cell when
  the hold fix inserts or removes buffers (before, after the first hold buffer a mark could point at another cell).
  Since patch 0072, when a clock passes through a charged LUT input (a gated clock), the charge is added to its
  maximum latency only (before, to the minimum too, which made the I/O checks that use its early latency
  optimistic by the charge).
- Without the option the placement, routing and FASM are those of patch 0068.

### Opt-in, nextpnr only: router avoidance of the xMUX exit (`xmuxAvoid`, `xmuxStrip`)

Two router2 keys of patch 0070, off unless given and with no `ofx` key. On a direct build pass them with
`flow/build_openxc7.py --nextpnr-arg` (or on the nextpnr command line). The measured setting:

```
--opt o5-exit=hard
--nextpnr-arg=--router2-opt=xmuxStrip=200 --nextpnr-arg=--router2-opt=xmuxAvoid=186
```

- `xmuxAvoid=PS`: in the router's search, the AMUX..DMUX exit of a LUT-driven net with LUT sinks costs PS times the
  worst criticality of those sinks, since leaving through that pin slows every LUT sink of the net.
- `xmuxStrip=N`: after routing, up to N such nets that use the exit and whose LUT sinks are within `xmuxStripWindow`
  (1.0 ns) of the worst slack, with `xmuxSlew` (186 ps) charged on each LUT sink, are routed again from the direct pin
  only, and kept when their worst sink slack in that model improves. The pass has no hold check of its own and
  relies on the hold fix; the hold fix's own re-route does not run it.
- With `critBranch` (patch 0062) also on, the strip pass runs before the own-branch pass (patch 0073), so a hold fix
  that takes the own-branch pass back keeps the `xmuxStrip` changes; without `xmuxAvoid` an own-branch move can still
  route a stripped net back through the xMUX pin. Patches 0070-0072 instead warned when both keys were on (under
  `--Werror` that warning stopped the run).
- Measured (Vivado's timer on faithful full imports, the two keys on top of `-o o5-exit=hard` and the 0063-0067
  settings against the same build without the keys): or1200 at placement seeds 31-48 (18 runs): mean Fmax +2.36 %
  (sd 2.41, paired t 4.16), 17 of 18 runs better, single runs from -4.70 % to +6.24 %. rv_soc, rv_mul, rv_big at
  seeds 31-34 (12 runs): mean -1.90 % (sd 4.00; rv_soc -0.2 %, rv_mul -3.5 %, rv_big -2.0 %), single runs from
  -8.8 % to +4.6 %. No failing hold endpoint in any of the 30 builds with the keys, or in the 30 baseline builds. The keys help or1200 and cost the rv designs:
  not recommended in general. Not measured without `-o o5-exit`.
- Without the keys the placement, routing and FASM are those of patch 0069.

### Opt-in, nextpnr only: computed timing, pin exchange and a hold fix that converges (`timer-fix`, `pin-exchange`, `hold-converge`)

Options of patches 0076-0077, off unless given; since patch 0082 the `ofx` default `route_bundle` (table above)
passes the measured setting below together with the 0066 passes and `upSearch` (against the previous default options the bundle
measured +10.67 % on Vivado's timer; the "Not a default" verdict below is that of the options alone). On a direct build pass them with
`flow/build_openxc7.py --opt` (or on the nextpnr command line). The measured setting, on top of the release defaults
(hold model and hold fix on) and the 0063-0067 settings above:

```
--opt timer-fix=rcon --opt timer-fix-parts=route --opt hold-converge=1 --opt pin-exchange=1
```

- `-o timer-fix=rc` (report only): after routing, setup timing computed from the open device database (routed nets
  as RC trees, cell arcs and end checks from the bel timing files) and logged as `timer-fix rc report: clock ...`.
  `-o timer-fix=rcon`: placement and routing use that computed model; `-o timer-fix-parts=route` keeps placement on
  the default model and uses it from routing on (router search on the computed pip delays including the xMUX exit,
  critical re-route and LUT pin re-choice judged on the routed tree). The hold side stays on uncorrected delays.
  xc7a50t / xc7a35t only: on any other device the option is an error.
- `-o pin-exchange=1` (needs `rc` or `rcon`): after routing, before the hold fix, the physical pins of every LUT with
  an input near the worst slack are exchanged so its critical inputs get the fast pins, judged with the computed
  timing. Only routing changes; LUT-RAM / SRL letters are never exchanged (the guard is per LUT letter).
- `-o hold-converge=1` (with the hold model and the hold fix): the hold fix runs until nothing is left below 0 model
  slack or no pass gains: a re-route that moves only what a moved sink left, every startpoint of the model's cone
  fixed on its own path, fixes taken back for setup retried with a wider search, then the rest fixed without a
  per-endpoint setup guard (a pass that costs more than `-o hold-converge-cost`, default 100 ps, or makes a met clock
  miss is undone). Closing line `Hold-fix result: ... remaining R` or the warning `HOLD NOT CLOSED: ...`.
  Since patch 0078 each re-route of a pass is bounded (500 router2 iterations, or 100 in a row with neither fewer
  nets left nor a lower wire overuse, 0080): a re-route that cannot become legal fails into the recovery instead of
  running forever. Since 0079 the router2 wire reservation walk stops (warning `the reservation walk ... comes back
  to wire ...`) on a cycle of the routing graph that used to hang it.
- Measured, the setting above against the same build with `-o timer-fix=rc` (report only), aes, sha256, vtr_sha,
  epfl_mult at seeds 101-103: our computed timer +3.04 % pooled (paired t 5.75, 12 of 12 runs better; per design aes
  +5.07 %, sha256 +2.48 %, vtr_sha +3.18 %, epfl_mult +1.42 %); controls rv_soc +0.03 % (seeds -4.38 / +4.43 %),
  or1200 +0.50 %. Every screen run with the setting (16 of 16) ended hold-closed (remaining 0); the builds without it
  left 18 endpoints below 0 in all. Run time 0.88 x. The gain is this pooled +3.04 %, measured on our meter only.
  Vivado's timer on faithful full imports of 4 of the 12 screen pairs, picked after the screen and among its larger
  gainers (our meter +5.12 % mean on the same 4; no import of epfl_mult): aes +5.43 % / +6.92 %, sha256 +3.80 %,
  vtr_sha +4.19 % (4 of 4 better), each within 0.5 point of our meter; the imports show that our meter agrees with
  Vivado's timer, they are not an estimate of the pooled gain.
- Limits: on aes seed 122 the setting left 42 hold endpoints open (`HOLD NOT CLOSED`), so the fix does not close
  every seed; checks the model cannot bound (logic-gated latches) are counted as remaining but leave the exit status
  0 under the warning form of the hold fix; rv_soc moved -4.4 % on one seed on our timer. Not a default.
- Without the options the placement, routing and FASM are those of patch 0075; under the hold model the log has the
  new closing line and the verdict line ends `; remaining R` in every build.

### Opt-in: keep the best of several builds (`keep_best`)

```toml
[build]
keep_best = 3                  # integer >= 2; absent or 1 = one build, as before
keep_best_seeds = [1, 4, 9]    # optional: explicit seeds (as many as keep_best); default seed, seed+1, ...
keep_best_synth = true         # optional: also build the other LUT mapping(s); default false
keep_best_jobs = 2             # optional: nextpnr runs at once (default 2)
```

`ofx build` places and routes every seed (one synthesis, shared by the seeds), ranks the results and installs the
winner's bitstream, FASM, routed JSON and reports at the normal paths in `build/impl`; `build/impl/keep_best.json`
lists every variant (seed, clock Fmax, hold violations left, return code, rank) and the winner. The runs go through
the usual nextpnr wait wrapper (`OFX_MAX_NEXTPNR`), `keep_best_jobs` at a time. With `keep_best_synth = true` each
synthesis mapping (the project's own `synth_depth`, then `"timing"` and the depth mapping where they differ; a
mapping that gives the same netlist is built once) gets its own directory `build/impl/keep_best/<mapping>/` with all
seeds, and the best of all of them is installed.

- Cost: keep_best times the place-and-route time (and with `keep_best_synth` the number of mappings times that);
  nothing else changes. Failed variants are skipped with a warning; the build fails when all fail, or when the best
  variant itself misses its clocks, as a single build does (with `bitstream_on_miss`, the default, a best variant that
  misses setup timing only gets its bitstream and the build exits 3; see "Timing not met").
- Selection is by our own post-route timer (nextpnr), not Vivado. A variant whose nextpnr run failed for any reason
  other than a missed clock constraint or hold violations (a failed max-delay check, another error) ranks after all
  others and is installed only when nothing else exists. Among the rest: hold violations left by the hold fix pass a
  variant over unless every variant has them (then the fewest wins); all clocks met beats not met; then the higher
  worst-clock ratio, the minimum over the clocks of achieved Fmax / constraint (a ratio, not a slack); ties go to the
  lowest seed. Every seed directory is cleared before its run, and a variant counts only when its log ends normally.
  With `keep_best_synth`, a mapping whose build failed after place and route (no bitstream) is passed over for the
  next-ranked one; the build fails when none is left, or when the best variant itself misses its clocks, as a single
  build does.
- Measured on five benchmark designs (bram, rv_soc, rv_mul, rv_big, hft_tick; 5 seeds each; Vivado-certified Fmax of
  the seed our timer picks, against the mean seed): best of 2 / 3 / 5 seeds gave +1.3 / +1.9 / +2.4 % (a perfect picker:
  +1.7 / +2.6 / +3.5 %); our timer finds the truly best seed about 2 times in 3. Building both LUT mappings
  instead of trusting the gate would not have helped on the 4 breadth designs measured (-0.04 %).
- Not available for `[dfx]` projects (the key is refused: the static design and the modules must be built
  consistently), and not together with `[project] seeds`, which is the older seed sweep (`seeds = N` keeps the best
  routed Fmax of N seeds without the report, ranking or hold rule).

### Timing not met: bitstream anyway, exit status 3 (`bitstream_on_miss`)

```toml
[build]
bitstream_on_miss = false      # optional: no bitstream when timing is missed (exit 1), as before; default true
```

When the nextpnr run `ofx build` keeps (the single seed, the best of `seeds`, the `keep_best` winner, or the kept
`synth_select` arm) misses setup timing on a clock and nothing else is wrong (hold closed, no other nextpnr error:
`flow/keepbest.py` `timing_miss`), the FASM, frames and bitstream are written anyway, as Vivado writes a bitstream
for a design that misses timing. The build prints

```
CRITICAL WARNING: timing not met (achieved 71.90 MHz, target 100.00 MHz); bitstream written anyway
```

(with several clocks: the worst one relative to its target, its name and how many other clocks missed) from
`flow/build_openxc7.py` and once more under the `ofx build` summary, and exits with status 3, so a script that
checks for 0 does not take it for a pass. A run with hold violations left by the hold fix, a crash, a run cut off or
any other nextpnr error gets no bitstream, as before. `nextpnr.rc` keeps nextpnr's own exit status (1), so the next
`ofx build` of the unchanged project places and routes again, as it did after a miss before.

Exit status of `ofx build`:

| status | meaning |
|---|---|
| 0 | built; every clock met its target (or no clock constraint, see below), bitstream in `build/impl/` |
| 3 | built, but setup timing missed with hold closed; bitstream written anyway (CRITICAL WARNING); with `bitstream_on_miss = false` this is 1 and there is no bitstream |
| 1 | failed: an error in any step, hold violations left, a nextpnr failure other than a missed target, or a miss with `bitstream_on_miss = false`; no new bitstream |
| 2 | command-line usage error (argparse) |

`flow/build_openxc7.py` behaves the same with `--bitstream-on-miss` (which `ofx build` passes unless the key is
false); without the flag it keeps its old behaviour (exit 1, no bitstream, on a miss), so benches that call it
directly are unchanged. The key is not part of the build key and changes nothing for a build that meets timing.

### No clock constraint: as fast as possible

A project without any clock constraint (no `[clocks]` entry, no `create_clock` line outside a comment in its XDC
files) has no timing target to meet: `ofx build` then builds it for the highest Fmax it can get and never fails on
timing. It prints one line saying so, e.g.

```
ofx: no clock constraint (no create_clock in the XDC, no [clocks] in ofx.toml): as fast as possible mode: nextpnr runs at a nominal 500 MHz target for every clock (...); all 3 seeds run (in parallel when memory allows) and the fastest is kept; a timing target missed is no failure (exit 0 when hold is closed), the achieved Fmax per clock is reported
```

and passes `--fmax-mode` to `flow/build_openxc7.py`:

- nextpnr runs with `--freq 500` (`CONFIG["fmax_freq_mhz"]`; `OFX_FREQ_MHZ` does not apply in this mode), a
  target above what most designs reach on these parts, so the timing-driven steps (placement, critical-cell
  re-placement, routing, the post-route passes) keep working on the critical paths; with a target that is met,
  stock nextpnr gives every arc criticality 1 and those steps stop favouring the critical paths. A clock that does
  reach 500 MHz (small designs do; a review build had an MMCM output at 817 MHz) simply passes. nextpnr exits 1 on
  the missed nominal target; a run that missed it only (hold closed, no other error) counts as a finished run,
  written to FASM, frames and bitstream, and the build exits 0. A missed setup check between two related clock
  events (`Max frequency for posedge clk -> negedge clk`, `Max delay for posedge c1 -> posedge c2` between clocks
  of one primary) counts as such a setup miss too, as with `bitstream_on_miss`; a failed `set_max_delay` / I/O delay
  check or any other error still fails the build.
- `seeds = "auto"` (the default) runs every seed (default 3), all at once when MemAvailable holds 2 GB per seed (or 100x the netlist JSON size) plus
  2 GB (the `seeds_parallel` gate), else the first seed and then the others, and keeps the one with the best
  worst-clock Fmax (`seeds.json` gets `"fmax_mode": true`). Under `synth_select` both arms do this; the arms run side
  by side only when memory holds both arms' seeds (`select_jobs`). A number `seeds = N` and `keep_best` keep their
  rules; `seeds = 1` is one run.
- A run with hold violations left, a crash or another nextpnr error still fails the build without a bitstream.
  This is stricter than a constrained build that meets its target: there nextpnr exits 0 and the hold fix's
  warnings (`hold_fix` default) do not stop the bitstream, while in this mode nextpnr always exits non-zero on the
  nominal target and a run with hold violations left is not counted as finished. Hold at the 2 ns nominal period:
  the hold fix's setup guards are relative to the setup WNS at its entry, so the uniform shift is neutral; checked
  on mkpktmerge, 2 seeds (464 / 459 and 725 / 661 hold violations fixed at 100 / 500 MHz, 0 left, setup cost 0 ps) and on all 24 runs
  of the measurement below.
- `[build] bitstream_on_miss` has no effect in this mode (a missed nominal target is no failure either way).
- The end of the build prints the achieved Fmax per clock (`no clock constraint: built as fast as possible
  (nominal target 500 MHz ...); achieved Fmax: clk 74.10 MHz`) and writes it to `build/impl/fmax_mode.json`; `ofx
  report` / `ofx build` show each clock as `(no clock constraint; nominal target 500.00 MHz)` instead of FAIL, and
  the log-only `ofx timing` summary does not count it as failing. The per-endpoint report of `[timing]
  report_paths` still shows setup slack against the nominal target, says so, and fails (`ofx timing` exit 1) on hold
  violations only. nextpnr's "clock has no timing constraint and will be timed at the default" warning is shown as a
  plain WARNING naming the mode, not as a CRITICAL WARNING.
- Measured (build/fastmode/meas: the `ofx` default nextpnr line on fixed netlists, the XDC without `create_clock`,
  6 designs x 2 seeds): a nominal 500 MHz against today's 100 MHz default gave +0.6 % mean worst-clock Fmax, a
  noise-level gain (or1200
  +3.2 / -0.8 %, aes +0.6 / -0.1 %, vexriscv +1.3 / +2.2 %, rv_big -0.7 / +1.7 %; diffeq2 and fir identical
  routing), +1.1 % on the designs above 100 MHz, where 100 MHz is met; hold closed in every run, run time the same.
  A two-pass retarget (a second run at 1.05 or 1.15 x the Fmax of the first) gave nothing over one run at 500 MHz
  (or1200 72.44 / 72.44 against 73.84 MHz; diffeq2 identical) for twice the wall time, so it is not used.
  mkpktmerge (hold-heavy, above 100 MHz): 186.88 -> 196.04 and 191.20 -> 196.12 MHz. Best of 3 seeds adds
  about +2.7 % over one seed on our timer (build/bseed). Cost: every seed runs, so 3 nextpnr runs (6 under
  `synth_select`'s two arms) where a design that met the 100 MHz default on its first seed took 1 (2); the wall
  time grows less when memory lets the seeds run at once (or1200: 268 s against 185 s with `seeds = 1`).
- The seeds start at once only when MemAvailable holds, per nextpnr, 2 GB or 100x the netlist JSON size, whichever
  is more, plus 2 GB (the estimate `synth_select` uses); otherwise the first seed runs alone and the others after it.
- The mode is part of the build key of such projects only; a project with a clock constraint builds exactly as
  before (`--fmax-mode` is not passed). A GT output clock derived from the netlist (`flow/gt_clocks.py`) is a clock
  constraint: `flow/build_openxc7.py` turns the mode off there (`build/impl/fmax_off.txt`) and `ofx build` says
  that the note printed at the start does not apply (a miss then exits 3 as in any constrained build). Not applied
  to `ofx dfx` builds.

### Clock crossings (with a nextpnr that has the clock-crossing check)

- Every build warns about register-to-register paths between two clocks of one source that nextpnr times without
  their clock insertion difference: a clock and a clock derived from it through an MMCM / PLL (or two such derived
  clocks), and two clock nets of one pad through different plain buffers (BUFG and BUFR / BUFH / BUFIO, two BUFRs).
  Measured on xc7a35t-1: an MMCM / PLL output is -2.9 to +4.6 ns away from its input clock, and on a BUFG -> BUFR
  crossing Vivado's setup slack was 1.69 ns below nextpnr's. Setup and hold on those endpoints are not signed off:
  nextpnr's slack lines for these clock pairs say NOT SIGNED OFF instead of PASS, and `ofx build` / `ofx report` /
  `ofx timing` repeat the warning and list each such clock pair.
- Not covered by the warning: clocks whose path starts in the fabric (a divider register, a gated clock), two pads
  with their own create_clock (nextpnr does not relate them and times no path between them; Vivado times them as
  "unsafe"), and pairs the design declares asynchronous (below).
- Run time: the search walks the fan-in cone of every register input, before placement and again before routing;
  on the largest bench design (hft_tick) the two took 0.026 and 0.023 s of a 231 s nextpnr run.
- With `hold_fix`, crossings the hold model cannot bound are counted per clock-buffer pair; they fail the build.
- A crossing the design declares asynchronous is listed apart with its reason and never fails: "by constraint"
  (`set_clock_groups -asynchronous`, `set_false_path` or `set_max_delay -datapath_only` between the clocks or to the
  capture cell) or "by attribute" (an ASYNC_REG capture flip-flop). Treating an ASYNC_REG capture flip-flop as a
  declaration is our policy; Vivado and other tools time such paths unless a constraint says otherwise.

### Opt-in: late set / reset / enable into D (`ctl2d`, experimental)

`ctl2d = true` in `[build]` runs one or two more yosys passes after the synthesis: a placement-free model picks the
flip-flops whose set / reset or enable pin is the late one on the design's worst paths, and those get their set /
reset / enable folded into the D logic (`dffunmap` before synth_xilinx's map_ffs step, each with its power-up value
kept as INIT). A flip-flop stays changed only if the model says it got faster, and the result is used only if the
model's worst path does not get worse; otherwise the build keeps its first netlist. Off by default and outside the
defaults, so a project that does not set it keeps its build key and bitstream; the passes are kept in
`build/impl/ctl2d/`. Not applied by `ofx dfx build`.
Evidence: every netlist it changed is proven equivalent from power-up, but on today's
defaults it is not faster: Vivado timer, 5 designs x 2 namings x 3 seeds, +0.58 % (t 0.82); it changes the netlist
only on 2 of the 5 designs.

The XDC and primitive drafts in the release nextpnr (XDC timing commands, ASYNC_REG/IOB/I/O delays/exceptions,
DIFF_TERM, FIFO, XADC, BUFH, IO buffer parameters, MMCM/PLL ties and unused outputs, ICAPE2/DNA_PORT enables) have
no option: they are in the binary for every flow. ICAPE2 designs therefore need the release prjxray-db (installed in
the same prefix).

## Timing reports (`ofx timing`)

`ofx timing` prints a report in the layout of Vivado's `report_timing_summary` (ofx/timing.py). Its data is
nextpnr's `--report` JSON. The per-endpoint parts need nextpnr with docs/drafts/nextpnr-timing-report.patch and
`--report-paths N`; set `[timing] nextpnr` and `report_paths` in ofx.toml (variant `timrep`,
build/nextpnr-build/timrep). Without them `ofx timing` prints the Fmax lines as before and says what is missing.

Clock uncertainty: since nextpnr patch 0045 every constrained clock carries Vivado's default system jitter
(`-o system-jitter=0.050`, i.e. 35 ps of setup uncertainty between two clocks without input jitter, the value
Vivado reports as "Clock Uncertainty 0.035"); an XDC `set_system_jitter` overrides it (`set_system_jitter 0` turns
it off, as nextpnr's `-o system-jitter=0` does). A uniform uncertainty shifts every setup slack by
the same amount: on the static placer + router2 flow the builds were bit-identical with and without it (15 / 15
cal2 builds, 12 / 12 on the release chipdb), and the noop stage's HeAP / DFX builds (blinky, rv_soc, rv_pp, rv_ppa,
rv_ppt) are unchanged; only the reported Fmax / slack moves (e.g. 8.202 -> 8.167 ns). Post-route reports and the SDF
also carry the routed delay of LUT inputs now (before 0045 an estimate, on average 0.3-0.4 ns below the routed value
where they differed), so `ofx sim --sdf` sees longer LUT-input interconnect delays.

```
ofx timing [-n N | --max-paths N | --paths N] [--through GLOB]... [--hold] [--from GLOB] [--to GLOB] [--list K] [--build DIR] [--dfx]
```

`-n N` (also `--max-paths`, `--paths`): paths printed per path group and check (default 1). `report.json` holds at most
`[timing] report_paths` paths per clock pair and check; when fewer are stored than requested the group says
`note: N paths requested, K available: ...` (the note names the cause, the stored count or `--through`).
`--through GLOB` (repeatable, matched in path order) keeps the stored paths that pass a pin or net matching GLOB: pins
by their nextpnr name (`cell/PORT`) and their Vivado name, nets by name; `*` and `?` are wildcards, `[ ]` are literal.
The tables above Timing Details stay unfiltered, and a path can only match what nextpnr stored (the paths of
`report_paths`), so `--through` filters those N paths and does not search the design. `ofx dfx build` passes
`[timing] report_paths` to every nextpnr run of the DFX flow, and `[timing] nextpnr` replaces the nextpnr binary of the DFX builds too, so setting it changes placement, routing and the
bitstream (every fasm, frames and partial of a build differed from one without `[timing]`); `report_paths` alone changes
nothing but the report. The build prints a note saying so, and the build key changes, so a build made without it is not reused; the module and static `report.json` files then carry the
same paths as `ofx build`'s, and `ofx timing --dfx` prints them. Without `[timing]` nothing changes in a DFX build.

| section | what | Vivado counterpart |
|---|---|---|
| check_timing | `no_clock` (endpoints of a clock with no create_clock; nextpnr times them at the `--freq` default), `constant_clock` (clock pins on `$PACKER_VCC/GND`), `unconstrained_internal_endpoints`, `no_input_delay`, `no_output_delay` (top ports from the routed JSON, clock ports of the XDC excluded), `generated_clocks` (create_generated_clock warnings), `ignored_constraints` (every XDC line the reader accepted but did not apply), `unrelated_clocks` | check_timing items 1, 2, 4, 5, 6, 8; the last two are not in Vivado |
| Design Timing Summary | WNS, TNS, failing and total endpoints; WHS, THS, failing and total | the same (no pulse width) |
| Clock Summary | name (create_clock -name), waveform, period, frequency, master of a generated clock | Clock Summary |
| Intra / Inter Clock Table | the summary per capture clock and per launch -> capture pair | Intra / Inter Clock Table |
| Timing Exceptions | the summary per exception (set_max_delay, set_multicycle_path, ...) | in Vivado these paths stay in their clock tables |
| User Ignored Paths, Unconstrained Paths | endpoints per clock pair that a false path removes, or that have no launch/capture clock | the same tables |
| Slack histogram | worst slack per endpoint, setup (and hold with `--hold`) | report_design_analysis / the histogram in the GUI |
| Timing Details | the N worst setup (and hold) paths: source, destination, requirement, data path delay (logic/route), logic levels, every cell and net with incremental and cumulative delay and tile | report_timing -max_paths N |

- Endpoints are nextpnr cell pins (FF D/CE/SR, LUTRAM WE/WA/DI, BRAM and DSP pins), counted once with their worst
  slack, like Vivado's endpoint counts.
- `--from`/`--to` match start/end cells, `cell/pin` or clock names (glob). The endpoint tables honour `--to`; paths
  exist only for the N worst endpoints per clock pair that nextpnr wrote.
- Exit code 1 when an endpoint fails setup or hold.
- Paths on a clock with no create_clock (timed by nextpnr at the `--freq` default) are left out of Timing Details and
  counted in one line, as Vivado does not time them; they are in check_timing `no_clock` and Unconstrained Paths.
- DFX builds: `--dfx` reads the module builds. The DFX variants (partpin*, router) have no `--report-paths`, so by
  default they get the Fmax fallback. Opt-in: `flow/build_pr_native.py --variant rel01tr --report-paths N` uses
  build/nextpnr-build/rel01tr (the release head 86fe629a, i.e. install/patches/nextpnr 0001-0027, plus
  nextpnr-timing-report, which applies to it unchanged) and the release prjxray-db (build/prjxray-db-prim-xadc, needed
  for the ICAPE2 enable bits); then `ofx timing --build <out>/rel01tr` reports every module build. On rv_pr
  (xor, andn) the FASM and `.frames` of all 3 builds are identical between `rel01`, `rel01tr` and
  `rel01tr --report-paths 10`, and the report JSON is identical in all old keys (build/timing/dfx_rv_pr). Default
  (`--report-paths 0`) unchanged; `ofx dfx build` does not pass it yet.

Example (rv_soc at 5 ns, the qor netlist, `build/timing/rv_soc/ofx_timing.txt`, from
build/timing/rv_soc/timrep_paths/report.json):

```
check_timing
  1. checking no_clock (0)
  2. checking constant_clock (1): clock pins tied to a constant ($PACKER_VCC_NET)
  3. checking unconstrained_internal_endpoints (9)
  4. checking no_input_delay (1): uart_txd_in
  5. checking no_output_delay (5): led[0..3], uart_rxd_out
Design Timing Summary
      WNS(ns)     TNS(ns)  TNS Fail  TNS Tot      WHS(ns)     THS(ns)  THS Fail  THS Tot
     -2.097     -55.625       98     2268      0.398       0.000        0     2268
Unconstrained Paths
  (none)            sys_clk                   9  no launch clock
1. Slack (VIOLATED) : -2.097ns  (setup)
   Requirement:     5.000ns
   Data Path Delay: 6.997ns  (logic 2.204ns, route 4.793ns)
   Logic Levels:    10
     clk-to-q         0.350     0.350     X30Y101  $auto$ff.cc:337:slice$10792/Q
     routing          0.764     1.114      X24Y92  u_cpu.latched_branch
     ...
     setup            0.100     7.097      X17Y91  $auto$ff.cc:337:slice$11111/D
```

### Comparison with Vivado (2026-11-06)

The full comparison of the report format (check_timing items, pulse width, clock summary, path groups, CDC,
endpoint sets, ordering, histograms) on the same placement, and the remaining gaps, is in docs/timing-reports.md.
Since then hold and pulse width are always reported, and names are Vivado's cell/pin names.

`flow/timing_report_check.py --run` places and routes each netlist with the timrep nextpnr (and with xdc2 for the no-op
check) into build/timing/<design>/; `flow/timing_vivado_compare.py` reads ofx's numbers and Vivado's
`report_timing_summary` and writes build/timing/compare.json. The timers differ (docs/qor-vivado.md Findings 3 and
10), so slacks are not expected to agree; what is compared is the report structure and the endpoint counts.

**Vivado's own synthesis and P&R of the same RTL and XDC** (%USERPROFILE%\open-dfx-xc7-vivado\build\xdc\<d>\timing.rpt):

| design | check | ofx timing (nextpnr) | Vivado |
|---|---|---|---|
| x_gen_none (create_generated_clock missing) | check_timing no_clock / unconstrained_internal / no_input_delay / no_output_delay | 20 / 20 / 4 / 4 | 20 / 20 / 4 / 4 |
| | timed endpoints (setup, hold) | 1, 1 (clk only; the 20 clk_div endpoints are listed as unconstrained) | 1, 1 |
| x_mmcm_none (c1 100 MHz, c2 200 MHz from one MMCM) | intra c1 / intra c2 / inter c1 -> c2 endpoints | 16 / 4 / 4 | 16 / 4 / 4 |
| | failing endpoints, inter c1 -> c2 | 4 of 4, WNS -0.844 | 4 of 4, WNS -1.806 |
| | WHS inter c1 -> c2 | +1.320 | +0.311 |
| x_iodly (set_input/output_delay 7 ns) | no_input_delay / no_output_delay | 0 / 4 | 0 / 4 |
| | setup: WNS, failing / total | -7.824, 8 / 20 | -7.764, 8 / 20 |
| | hold: WHS, failing / total | +1.502, 0 / 20 | +0.999, 0 / 20 |

## Board presets (`boards/*.toml`)

| preset | part | pins |
|---|---|---|
| `arty-a7-35t` | xc7a35tcsg324-1 | verified: Digilent `Arty-A7-35-Master.xdc` (github.com/Digilent/digilent-xdc) and the existing designs |
| `arty-a7-100t` | xc7a100tcsg324-1 | verified: Digilent `Arty-A7-100-Master.xdc` ("Rev. D and Rev. E"), same pins as the 35T for clock, LEDs and UART |
| `arty-s7-50` | xc7s50csga324-1 | verified: Digilent `Arty-S7-50-Master.xdc` ("Arty S7-50 Rev. E"). Clock: the 12 MHz `CLK12MHZ` (F14, LVCMOS33); the 100 MHz `CLK100MHZ` (R2) is in the DDR3 bank with SSTL135 and is not used. LEDs E18 F13 E13 H15, UART V12 (in) / R12 (out) |
| `zybo-z7-20` | xc7z020clg400-1 | verified: Digilent `Zybo-Z7-Master.xdc` ("Zybo Z7 Rev. B", Z7-10 and Z7-20). PL only: `sysclk` K17 (125 MHz), LEDs M14 M15 G14 D18; no UART pins in Digilent's file |
| `nexys-video` | xc7a200tsbg484-1 | verified: Digilent `Nexys-Video-Master.xdc` ("Nexys Video Rev. A"). Clock R4 (LVCMOS33, 100 MHz); LEDs T14 T15 T16 U16 (led[0..3] of 8) with **LVCMOS25** as in Digilent's file (new preset key `led_iostandard`); UART V18 (in) / AA19 (out) |
| `nexys-a7-50t` | xc7a50tcsg324-1 | verified: Digilent `Nexys-A7-50T-Master.xdc`. Clock E3 (100 MHz); LEDs H17 K15 J13 N14 (LED[0..3] of 16); UART C4 (in) / D4 (out). Digilent's `board.xml` names the part xc7a50ti**csg324-1L** (industrial, -1L), which is not in the openXC7 parts inventory; the preset uses xc7a50tcsg324-1 (same die, IDCODE and package pins) |
| `basys3` | xc7a35tcpg236-1 | verified: Digilent `Basys-3-Master.xdc` ("Basys3 rev B"). Clock W5 (100 MHz); LEDs U16 E19 U19 V19 (led[0..3] of 16); UART `RsRx` B18 (in) / `RsTx` A18 (out) |
| `cmod-a7-35t` | xc7a35tcpg236-1 | verified: Digilent `Cmod-A7-Master.xdc` ("CmodA7 rev. B"). Clock `sysclk` L17 (12 MHz); led[0..1] = the two LEDs A17 C16, led[2..3] = the RGB LED's blue B17 and green B16; UART J17 (in) / J18 (out) |
| `arty-s7-25` | xc7s25csga324-1 | verified: Digilent `Arty-S7-25-Master.xdc` ("Arty S7-25 Rev. E"). Same pins as the Arty S7-50 (12 MHz F14, LEDs E18 F13 E13 H15, UART V12 / R12) |
| `cmod-s7-25` | xc7s25csga225-1 | verified: Digilent `Cmod-S7-25-Master.xdc` ("Cmod S7-25 Rev. B"). Clock `clk` M9 (12 MHz); LEDs E2 K1 J1 E1; UART `uart_rx` K15 (in) / `uart_tx` L12 (out) |
| `zybo-z7-10` | xc7z010clg400-1 | verified: Digilent `Zybo-Z7-Master.xdc` (the Z7-10 and Z7-20 share it). PL only, same pins as `zybo-z7-20` |
| `arty-z7-10` | xc7z010clg400-1 | verified: Digilent `Arty-Z7-10-Master.xdc` ("ARTY Z7-10 Rev.B"). PL only: clock H16 (125 MHz), LEDs R14 P14 N16 M14; no PL UART pins in Digilent's file |
| `cora-z7-07s` | xc7z007sclg400-1 | verified: Digilent `Cora-Z7-07S-Master.xdc` ("Cora Z7-07S Rev. B"). PL only: clock H16 (125 MHz); no single LEDs, so led[0..3] = `led0_b` L15, `led0_g` G17, `led0_r` N15, `led1_b` G14; no PL UART pins; no openFPGALoader board name (`ofx program` needs `--board` or a cable). xc7z007s is the xc7z010 die |

Each preset pin was checked by `build/ofx/devices/pincheck.py` (2026-11-06, `build/ofx/devices/pincheck.json`): the
`PACKAGE_PIN` in Digilent's master XDC carries the expected port (clock, LED index, UART direction) and the same
`IOSTANDARD` as the preset, the preset part equals the `board.xml` part (except `nexys-a7-50t`, see above), and the
`openfpgaloader_board` name is in `openFPGALoader --list-boards`. All 8 new presets pass. The digilent-xdc and
vivado-boards files were downloaded again from GitHub on 2026-11-06 (`build/ofx/ref/fresh_20261106/`) and are
byte-identical to the copies below.

The part of each new preset is the `part_name` in Digilent's vivado-boards `board.xml`
(`new/board_files/arty-s7-50/B.0`, `zybo-z7-20/A.0`, `nexys_video/A.0/1.2`, `nexys-a7-50t/D.0/1.3`, `basys3/C.0`,
`cmod_a7-35t/B.0`, `arty-s7-25/E.0`, `cmod-s7-25/B.0`, `zybo-z7-10/A.0`, `arty-z7-10/A.0`, `cora-z7-07s/B.0`). Digilent's files were read on
2026-11-06 (digilent-xdc master `c8644a9f`, vivado-boards master `d8d43ed9`). Copies, with `SHA256SUMS`, are in
`build/ofx/ref/` (not in git):

| file | sha256 |
|---|---|
| `Arty-S7-50-Master.xdc` | `26d472164373dff063f3cbdc3c10e958d1e8251d9e3b86776e5ab6889ba53ab5` |
| `Zybo-Z7-Master.xdc` | `63a843355f360ce2594cec40952c46fd9498002e0044a18a8b711ee1bdced478` |
| `Nexys-Video-Master.xdc` | `2debf0afb537c0a9f8f2c1569aa99e0366629a354f2fbdf369bd5142670086cc` |
| `board_arty-s7-50_B.0.xml` | `e015e1521707498225517b2d7ff3ecbb792577039106061d96250ac197e3b97a` |
| `board_zybo-z7-20_A.0.xml` | `650c4ca19979c156f059eee2b2f9a1862cbc1eb25927f2ab1d1904968ab342cc` |
| `board_nexys_video_A.0_1.2.xml` | `5fe56998aaae57825f28e999b1415126be8ce273030398d38678912af6f14a58` |
| `Nexys-A7-50T-Master.xdc` | `7c395ac9bb104fdbd805d805d8e3cf7f2b7674cd4aa02dcc511a64ad831677f4` |
| `Basys-3-Master.xdc` | `f6f289e967f1dab96349a8c7aaee9c7e9db1c0a5346848635ec2f056b922d89c` |
| `Cmod-A7-Master.xdc` | `56568df3868ef359e938ef8defab33e1814fe4153435e99e13da9260d9db4eaf` |
| `Arty-S7-25-Master.xdc` | `a2bdf7e355e21f179ac5789631de7e7ceda694d5efa87e8213704fdd8d4243c8` |
| `Cmod-S7-25-Master.xdc` | `212ad0209c3d61af8d07cc8d4ecb1147025691896404298b84ec82d965c956aa` |
| `Arty-Z7-10-Master.xdc` | `431481b25be07a87c83bf5950f1ec618b8a99b22c57e7bfa9795639e85e646d2` |
| `Cora-Z7-07S-Master.xdc` | `7d689e023461834428a4f3b2b803ac94c66efb8d6994947d583bc4f5095c6eb5` |
| `board_nexys-a7-50t_D.0_1.3.xml` | `6e16bf49652244953ddcf805594df0003df58c609cbf9c9af7b3a50595c1ebb0` |
| `board_basys3_C.0.xml` | `c97c8ee883ff02fa7d324e6e8eb29a2376632d5c8e429c1e1aa2ea774cd1ee7a` |
| `board_cmod_a7-35t_B.0.xml` | `0f8ead5f1161170374aa6f0777da82ed6c27eb132ee741dc966b390baa33aabb` |
| `board_arty-s7-25_E.0.xml` | `26602f194fcf847dbb74fb15e835d971de6f2c123fa8201dd644f3b71502db89` |
| `board_cmod-s7-25_B.0.xml` | `2af490267a34e052d9b98926b7bf6c0d9de2f11bbcaa2130d13604d1d5ee5490` |
| `board_zybo-z7-10_A.0.xml` | `42719beb0128dd3a4f36a997d31bdffbe92d93c1f3303957e62dc0a13f40fd25` |
| `board_arty-z7-10_A.0.xml` | `89a3b94370c8ecdc31bf9615b81c7929721342d53ce1dfcc401482fa66cbac28` |
| `board_cora-z7-07s_B.0.xml` | `590e97354f625e2fdd28ca4e033a110f0dbfb6ca0bf247dc9188e56f7af46247` |

Preset keys: `[board]` `name`, `part`, `openfpgaloader_board` (checked against `openFPGALoader --list-boards`:
`arty_s7_50`, `zybo_z7_20`, `nexysVideo`, `nexys_a7_50`, `basys3`, `cmoda7_35t`, `arty_s7_25`, `cmod_s7`,
`zybo_z7_10`, `arty_z7_10`), `iostandard`, `led_iostandard` (optional, default `iostandard`),
`pins_verified`, `pin_source`, `notes`; `[clock]`; `[leds]`; `[uart]`; `[dfx] example_region` (checked with
`region.py --drc` on the preset's fabric: 200 tiles, 72 frames each).

## Worked DFX example

See the results section below for the numbers of each run.

```
bin/ofx new arty-a7-100t examples/dfx100 --dfx --partpins anchors
cd examples/dfx100
../../bin/ofx dfx build            # dry run
../../bin/ofx dfx build --run      # static + 2 RMs + pr_check + 2 partials
../../bin/ofx dfx verify --run     # DRC, pr_check, records, byteman, region2v
../../bin/ofx report --dfx
../../bin/ofx dfx load rm_xor_from_andn            # dry run through icap_load.ps1
../../bin/ofx dfx load rm_xor_from_andn --via jtag  # dry run of openFPGALoader --partial
```

The static design drives the partition from an LFSR and an adder and folds `rd` onto the four LEDs.

## Results (2026-11-06, offline, all verified by run)

### 1. ofx reproduces the existing rv_pr native build
`examples/rv_pr/ofx.toml` declares rv_pr (static rv_soc, region `SLICE_X12Y100:SLICE_X15Y149`, the hand-written
anchor shell, RMs xor and andn). `ofx dfx build --run` (log `build/ofx/rv_pr_dfx_build.log`; outputs in
`examples/rv_pr/build/dfx/router/`), compared with the verified build `build/patched/rv_pr_native/router/`
(`build/ofx/rv_pr_proof.txt`):

- `.frames` identical (`cmp`) for xor_a, xor_n and andn_n;
- `static.prerouted`, `static.preplaced`, `pblock.xdc`, `replay.xdc`, `rm_shell_native.v` identical;
- partials `rm_xor_from_andn.bin` and `rm_andn_from_xor.bin` identical to `build/partials/rv_native/` (59,272 B);
- pr_check xor_n vs andn_n: 69 frames differ, all inside the region;
- Fmax 141.16 MHz for all three builds (`ofx timing --dfx`), the same as docs/phase8.

`ofx dfx verify --run` (`build/ofx/rv_pr_verify.log`): 10 PASS, 0 FAIL (region DRC, pr_check, 2 safety records,
byteman 0 frames differ from the original target ×2, region2v 3582/3582 vectors on 2 full builds and 2 byteman
results). Negative control: the xor build checked as andn through the same wrapper fails
(`examples/rv_pr/build/dfx/router/verify/neg_xor_as_andn.log`, exit 1, MISMATCH lines).

`ofx dfx load` refuses a partial with one flipped byte ("sha256 does not match the safety record") and one with no
record (`build/ofx/neg/`).

Dry runs of `ofx dfx build` for a two-partition project equal to rv2 and an auto-partpin project equal to rv_ppa
give the same step lists as `build_pr_native.py --design rv2` (47 steps) and `--design rv_ppa` (58 steps)
(`build/ofx/try/rv2/`, `build/ofx/try/ppa/`). Neither was built through ofx.

### 2. Second device: xc7a100t (Arty A7-100T)

| | result | evidence |
|---|---|---|
| blinky (`examples/blinky100`, `ofx build --run`) | 56 LUT, 28 FF, 7 CARRY4; 375.94 MHz at 100 MHz; 3,825,951 B; IDCODE 0x03631093 in the bitstream, equal to prjxray-db `xc7a100tcsg324-1/part.json`; byteman parses it (exit 0) | `build/ofx/blinky100_build.log`, `build/ofx/blinky100_bitparse.txt`, `build/ofx/blinky100_byteman.log` |
| DFX design (`examples/dfx100`, made by `ofx new arty-a7-100t --dfx --partpins anchors`) | region `SLICE_X12Y100:SLICE_X15Y149` on the xc7a100t fabric: DRC 0 split INT pairs, 200 tiles, 72 frames (columns 10/11 of top row 0) | `build/ofx/dfx100_build.log` |
| builds | static + xor/andn, 270 LUT, 140 FF, 11 CARRY4; Fmax 366.17 (xor_a), 365.23 (xor_n), 356.00 (andn_n) MHz | `ofx report --dfx`, `*/nextpnr.log` |
| pr_check xor_n vs andn_n | STATIC IDENTICAL OUTSIDE REGION, 63 frames differ, all inside | `checks/pr_check_xor_n_andn_n.log` |
| partials | 2 × 59,272 B, 72 region frames + 1 run-end static pad, CRC OK, simulated base + partial = target (0 frames differ, also with the last frame uncommitted); header part `7a100tcsg324`, IDCODE 0x03631093 | `partials/*.log`, `*.check.json` |
| `ofx dfx verify --run` | 10 PASS, 0 FAIL; byteman: 0 frames differ from the original target (144 frames byteman omits kept from the base, asserted equal); region2v PASS on 2 full builds and 2 byteman results | `build/ofx/dfx100_verify.log` |
| load / program | dry runs only (`icap_load.ps1` without `-Run`, openFPGALoader `--partial -b arty_a7_100t`) | `build/ofx/dfx100_load_dry.log` |

The dfx100 static design has no UART-to-ICAP bridge, so the ICAP loader is not usable with it on a board; JTAG
`--partial` is. Nothing ran on hardware.

### 3. The device parameter does not change existing results
After the `flow/device.py` changes (`build/ofx/regress/`):

- `DESIGNS="pr_uart rv_pr rv_b rv_c rv_flash" flow/make_partials.sh`: 24 OK, exit 0, all 24 `.bin` sha256 identical
  to before (`before/bins.txt`, `after/bins.txt`).
- `python3 flow/regen_check.py --run`: 48 identical, 0 differ, before and after, with identical hash lines.
- Dry runs of `flow/build_pr_native.py` for all 8 designs, with the original and the new core modules at the same
  moment: identical (`drycmp/`). A plain before/after comparison differed for rv_ppt only because another job was
  rebuilding rv_ppt in between.
- `flow/build_openxc7.py blinky --run`: `.frames` identical to `build/openxc7/blinky/xc7a35tcsg324-1_s1/`.

### 4. Spartan-7, Zynq-7000 PL and Artix-7 200T (2026-11-06)
Projects made with `ofx new <preset> [--dfx --partpins anchors|auto]` and built with `ofx build --run`,
`ofx dfx build --run` and `ofx dfx verify --run` (`OFX_MAX_NEXTPNR=2`). Logs in `build/ofx/devices/`; build outputs
under each `examples/<name>/build/`. Nothing ran on hardware.

**blinky** (`examples/blinky_s7`, `blinky_z7`, `blinky_nv`): 56 LUT, 28 FF, 7 CARRY4 on all three (as on xc7a100t).

| | Arty S7-50 (xc7s50csga324-1) | Zybo Z7-20 PL (xc7z020clg400-1) | Nexys Video (xc7a200tsbg484-1) |
|---|---|---|---|
| Fmax (nextpnr) | 391.54 MHz (target 12 MHz) | 391.54 MHz (target 125 MHz) | 372.58 MHz (target 100 MHz) |
| bitstream | 2,192,174 B | 4,045,726 B | 9,730,815 B |
| IDCODE in the bitstream = prjxray-db `part.json` | 0x0362F093 = 0x0362F093 | 0x03727093 = 0x03727093 | 0x03636093 = 0x03636093 |
| byteman round trip (`-o full`): frames byteman writes that differ / non-zero frames byteman omits | 0 / 0 | 1 / 24 (column `T r0 c73`) | 0 / 3 (column `B r0 c105`) |
| nextpnr peak RSS (`ofx build`) | 0.65 GB | 1.29 GB | 2.50 GB |
| evidence | `blinky_s7_build.log`, `blinky_s7.json`, `.bitparse.txt`, `.byteman.log` | `blinky_z7_*` | `blinky_nv_*` |

The byteman omissions are its device model, not the bitstreams: byteman writes only 1 frame for the right-hand IO
column of the row (42 in the prjxray-db bitstream). The same happens on the earlier xc7a100t blinky (12 non-zero
frames of `c57` omitted, `build/ofx/devices/blinky100.json`). `ofx dfx verify` handles this already (`_bmcmp.py`
keeps the frames byteman omits from the base and asserts that base and target agree there). The full bitstreams of
all three end with FAR 0x03BE0000, the value `partial.py` writes (`end_far`).

**DFX with anchors** (`examples/dfx_s7`, `dfx_z7`, `dfx_nv`; static LFSR + adder, RMs xor/andn, 2 RMs):

| | Arty S7-50 | Zybo Z7-20 PL | Nexys Video |
|---|---|---|---|
| region (preset `example_region`) | `SLICE_X12Y100:SLICE_X15Y149` (top row 1, columns 10/11) | `SLICE_X40Y50:SLICE_X43Y99` (bottom row 0, columns 28/29) | `SLICE_X12Y100:SLICE_X15Y149` (bottom row 0, columns 10/11) |
| region DRC | 0 split INT pairs, 200 tiles, 72 frames | same | same |
| builds (static + RM) | 270 LUT, 140 FF, 11 CARRY4 | same | same |
| Fmax xor_a / xor_n / andn_n | 366.17 / 343.29 / 342.23 MHz | 366.17 / 364.43 / 366.17 MHz | 366.17 / 363.24 / 332.23 MHz |
| pr_check xor_n vs andn_n | STATIC IDENTICAL OUTSIDE REGION, 64 frames, all inside | 66, all inside | 65, all inside |
| partials (×2) | 59,272 B, 72 region frames + 1 run-end pad, CRC OK, simulated base + partial = target (0 frames differ, also with the last frame uncommitted); header `7s50csga324`, IDCODE 0x0362F093 | same; `7z020clg400`, 0x03727093 | same; `7a200tsbg484`, 0x03636093 |
| `ofx dfx verify --run` | 10 PASS, 0 FAIL | 10 PASS, 0 FAIL | 10 PASS, 0 FAIL |
| byteman base + partial vs original target | 0 frames differ (113 omitted by byteman kept from the base) | 0 (1867) | 0 (205) |
| region2v | PASS 3582/3582 vectors on 2 full builds + 2 byteman results | same | same |
| `ofx dfx build` peak RSS | 0.72 GB | 1.33 GB | 2.64 GB |
| logs | `dfx_s7_build.log`, `dfx_s7_verify.log`, `summary_s7_z7.txt` | `dfx_z7_*` | `dfx_nv_*`, `summary_nv.txt` |

The verify results above were first computed with a shared region2v cache (fix 3 below) and were re-run after the
fix: `*_verify_fabcache.log`, same PASS/FAIL counts.

**DFX with automatic partition pins** (`examples/dfxpp_s7`, `dfxpp_z7`, `dfxpp_nv`, `--partpins auto`, variant `partpin2`):

| | Arty S7-50 | Zybo Z7-20 PL | Nexys Video |
|---|---|---|---|
| pins (`partpin_assign`) | 108 (75 in, 33 out) in 44 tiles, band rows 29..51, static distance mean 12.3 / max 26 tiles | 108 in 38 tiles, rows 76..99, mean 32.4 / max 96 | 108 in 42 tiles, rows 109..132, mean 16.8 / max 31 |
| greybox static routed to the pins | 75 + 33 nets, 692 pips locked | 877 pips | 736 pips |
| partpin_check (xor_n, andn_n) | 2 PASS: 108 nets, outside route == locked route | 2 PASS | 2 PASS |
| Fmax grey_s / xor_n / andn_n | 322.37 / 257.07 / 247.83 MHz | 366.17 / 191.31 / 171.35 MHz | 349.53 / 240.27 / 215.52 MHz |
| pr_check xor_n vs andn_n | STATIC IDENTICAL OUTSIDE REGION, 58 frames inside | same, 58 | same, 58 |
| partials (×2) | 59,272 B, CRC OK, simulated exact, IDCODE 0x0362F093 | same, 0x03727093 | same, 0x03636093 |
| `ofx dfx verify --run` | 10 PASS, 0 FAIL, 2 INFO (greybox pairs) | 10 PASS, 0 FAIL, 2 INFO | 10 PASS, 0 FAIL, 2 INFO |
| logs | `dfxpp_s7_verify_fabcache.log` | `dfxpp_z7_verify.log` | `dfxpp_nv_build_fabcache.log`, `dfxpp_nv_verify_fabcache.log` |

All in `build/ofx/devices/summary_auto.txt`. dfxpp_s7 rebuilt after fix 3 is byte-identical to the build before it
(pins, both `.frames`, both partials), because the xc7s50 and xc7a50t candidate caches for this region are equal.
dfxpp_nv only builds after fix 3. dfxpp_z7 was built before fix 3 from caches that the xc7z020 run had computed
itself (no other design uses that region), so it was not rebuilt.

**Fixes made for these devices** (all in ofx except fix 3; each with a no-op check on the existing designs):

1. `ofx dfx build`/`verify` refuse a region that has 0 frames on the part's fabric. `SLICE_X12Y100:SLICE_X15Y149`
   (the Arty example region) does not exist on xc7z020; `region.py --drc` printed `0 tiles, 0 frames` and exited 0,
   so the build would have gone on with an empty pblock (`build/ofx/devices/neg_empty_region_z7.log`: refused, exit 1).
2. `ofx dfx verify` counted the pr_check of the greybox static build (`grey_s`, auto mode) against each module as
   FAIL. Those pairs differ by design in the region's HCLK clock-leaf word (docs/phase14 section 6) and are now
   INFO (first seen on dfxpp_s7: `dfxpp_s7_verify.log` 10 PASS 2 FAIL, `dfxpp_s7_verify2.log` 10 PASS 0 FAIL 2 INFO).
3. **region2v, partpins and partpin_assign caches were keyed by the region string only.** `cand3_<region>.pkl`,
   `nodes_<region>.pkl` and `uf_<box>.pkl` under `build/region2v/` are computed from one fabric's tilegrid and
   tileconn, but reused for any fabric with the same region string. dfxpp_nv (xc7a200t) loaded the xc7a50t
   candidates of `SLICE_X12Y100:SLICE_X15Y149` and nextpnr stopped:
   `ERROR: Partition pin X31Y51/ER1END0 of net 'v' reaches no pblock that contains its routing`
   (`examples/dfxpp_nv/build/dfx_sharedcache_*/partpin2/grey_s/nextpnr.log`). Fix: `flow/region2v.py`
   `CONFIG["cache"]` is `build/region2v/<fabric>/` when the fabric is not the default xc7a50t (one line;
   `build/ofx/devices/noop_r2v/region2v_cache.patch`); `partpins.py` and `partpin_assign.py` derive their caches
   from it, so they follow. No-op: with no `OFX_*` variables and with `OFX_FABRIC=xc7a50t` the three cache paths are
   identical before and after (`noop_r2v/cfg_*`), and `ofx dfx verify --run` on rv_pr gives the same PASS/FAIL lines
   as `build/ofx/rv_pr_verify.log` (`noop_r2v/rv_pr_verify_after.log`).
   What it had affected: the xc7s50 graph for that region is equal to the xc7a50t one (compared after unpickling),
   so dfx_s7 was unaffected; the xc7a100t graph is not (40,447 vs 40,251 nodes: Y149 is the top edge of xc7a50t but
   not of xc7a100t), so the earlier region2v PASS of dfx100 and dfx_nv used a wrong graph. With the right graphs:
   dfx100 10 PASS 0 FAIL (`build/ofx/devices/dfx100_verify_fabcache.log`), dfx_nv 10 PASS 0 FAIL, dfx_s7 and dfx_z7 also 10 PASS 0 FAIL (`*_verify_fabcache.log`). Three files that the
   xc7z020 runs had written into the xc7a50t cache (region `SLICE_X40Y50:SLICE_X43Y99`) were moved to
   `build/ofx/devices/cache_quarantine_xc7z020/`.
4. Board presets: `led_iostandard` (Nexys Video LEDs are LVCMOS25); the XDCs written for the two Arty presets are
   unchanged (`ofx/cli.py` `xdc_from_board`, compared with `examples/blinky100/constraints/blinky100.xdc`).

No-op of the ofx changes: dry runs of `ofx build`, `ofx dfx build`, `ofx dfx verify` for blinky100, dfx100 and rv_pr
with the committed ofx (`git archive HEAD`) and the new one are identical, and no input stamp changed
(`build/ofx/devices/noop/*.old`, `*.new3`); `ofx dfx verify --run` on dfx100 gives the same lines as
`build/ofx/dfx100_verify.log` (`noop/dfx100_verify_run.log`).

### 5. All other parts, Kintex-7 and GTP (2026-11-06)
Status: Artix-7 comes first. Results for the other families are recorded as they stand.
Unfinished items are marked "deprioritised (user: Artix-7 first)".

Every blinky and DFX example was rebuilt from an empty `build/` (`build/ofx/devices/v3/drive3.sh`, `OFX_MAX_NEXTPNR=2`).
- Logs and tables: `build/ofx/devices/v3/` (`summary.py` prints the tables).
- Kintex-7 logs: `build/ofx/devices/k7/`.
- Nothing ran on hardware.

**Bitstream decode check** (new `flow/device_bitcheck.py <example>...`). For each build it runs two checks:
1. **Frames:** it parses the `.bit` and compares every frame with the `.frames` file that fasm2frames wrote. The ECC word is masked.
2. **Decode and re-encode:** it decodes the `.bit` back to FASM (prjxray `bit2fasm`), then encodes that FASM again with fasm2frames. The frames must be identical to the build's own.

If both pass, every set bit decodes to a known prjxray-db feature and nothing is lost on the way back. "Unknown-bit lines" is the count of `unknown` lines in the decoded FASM.

The decoded feature set never equals nextpnr's `.fasm` line for line, on any family. Each blinky shows about 215 lines that only nextpnr writes and 92-128 lines that only the decoder writes. These are aliases: pips without bits, `PRECYINIT` and BUFG input aliases written in a different form. The re-encode check shows they encode the same bits. Results are in `build/ofx/devices/bitcheck/<example>.json` and `summary1.txt`.

**blinky on every part with a chipdb** (56 LUT, 28 FF, 7 CARRY4 on each):

| example | part | IDCODE bit = prjxray-db | bitstream | Fmax (nextpnr) | frames check | decoded FASM re-encoded | unknown bits | byteman round trip (differ / omitted) | peak RSS |
|---|---|---|---|---|---|---|---|---|---|
| blinky_a50 | xc7a50tcsg324-1 | 0x0362C093 | 2,192,176 B | 391.54 MHz | match | 0 frames differ | 0 | 0 / 3 | 0.62 GB |
| blinky_b3 | xc7a35tcpg236-1 | 0x0362D093 | 2,192,174 B | 391.54 | match | 0 | 0 | 0 / 3 | 0.62 GB |
| blinky_cma7 | xc7a35tcpg236-1 | 0x0362D093 | 2,192,178 B | 372.58 | match | 0 | 0 | 0 / 0 | 0.62 GB |
| blinky_s25 | xc7s25csga324-1 | 0x037C4093 | 1,241,968 B | 372.58 | match | 0 | 0 | 0 / 0 | 0.39 GB |
| blinky_cms7 | xc7s25csga225-1 | 0x037C4093 | 1,241,970 B | 391.54 | match | 0 | 0 | 0 / 20 | 0.39 GB |
| blinky_s75 | xc7s75fgga484-1 | 0x037C8093 | 3,686,976 B | 391.54 | match | 0 | 0 | 0 / 0 | 1.22 GB |
| blinky_s100 | xc7s100fgga484-1 | 0x037C7093 | 3,686,979 B | 391.54 | match | 0 | 0 | 0 / 0 | 1.22 GB |
| blinky_z10 | xc7z010clg400-1 | 0x03722093 | 2,083,904 B | 372.58 | match | 0 | 0 | 1 / 26 | 0.39 GB |
| blinky_az10 | xc7z010clg400-1 | 0x03722093 | 2,083,906 B | 391.54 | match | 0 | 0 | 0 / 36 | 0.39 GB |
| blinky_cora | xc7z007sclg400-1 | 0x03723093 | 2,083,907 B | 391.54 | match | 0 | 0 | 0 / 20 | 0.39 GB |
| blinky_z030 | xc7z030sbg485-1 | 0x0372C093 | 5,980,082 B | 372.58 | match | 0 | 0 | 0 / 0 | 1.32 GB |
| blinky_z035 | xc7z035ffg676-1 | 0x03732093 | 13,321,570 B | 391.54 | match | 0 | 0 | 0 / 0 | 4.65 GB |
| blinky_z045 | xc7z045ffg900-1 | 0x03731093 | 13,321,570 B | 391.54 | not run (deprioritised) | | | 0 / 0 | 4.65 GB |
| blinky_z100 | xc7z100ffg900-1 | 0x03736093 | 17,416,514 B | 391.54 | not run (deprioritised) | | | 0 / 0 | 4.66 GB |
| blinky_k70t | xc7k70tfbg676-1 | 0x03647093 | 3,011,490 B | 399.04 | match | 0 | 0 | 0 / 0 | 0.75 GB |

Rebuild determinism: these blinkies were also built in an earlier, unverified run (`build/ofx/devices/v2/`).
- For the 12 parts in both runs (a50, b3, cma7, s25, cms7, s75, s100, z10, az10, cora, z030, z035), the `.frames` are byte-identical (`v2/*.after.sha` vs `v3/*.after.sha`).
- The `.bit` files differ only in the date in the header.

Notes on the parts:
- xc7s75 uses the xc7s100 fabric and xc7z035 uses the xc7z045 fabric, so they have the same frame counts. xc7z007s is the xc7z010 die.
- The byteman "omitted" frames come from its device model, as described in Results 4.

**DFX** (`ofx dfx build --run` + `ofx dfx verify --run`; static LFSR + adder; RMs xor/andn):

| example | part | verify | `ofx dfx build` peak RSS |
|---|---|---|---|
| dfx_a50, dfxpp_a50 | xc7a50tcsg324-1 | 10 PASS 0 FAIL; auto pins 10 PASS 0 FAIL 2 INFO (re-run 2026-11-06 20:4x, `v3/dfx_a50_verify.log`) | |
| dfx_b3 | xc7a35tcpg236-1 | 10 PASS 0 FAIL | 0.67 GB |
| dfx_cms7 | xc7s25csga225-1 | 10 PASS 0 FAIL | 0.35 GB |
| dfx_s75 | xc7s75fgga484-1 | 10 PASS 0 FAIL | 1.26 GB |
| dfxpp_s100 | xc7s100fgga484-1 | 10 PASS 0 FAIL 2 INFO | 1.27 GB |
| dfx_z035 | xc7z035ffg676-1 | 10 PASS 0 FAIL | 4.89 GB |
| dfxpp_cora | xc7z007sclg400-1 | 10 PASS 0 FAIL 2 INFO | 0.37 GB |
| dfxpp_z030 | xc7z030sbg485-1 | 10 PASS 0 FAIL 2 INFO | 1.35 GB |
| dfx_k70t | xc7k70tfbg676-1 | 10 PASS 0 FAIL | 0.77 GB |

Not re-run in this pass (deprioritised, user: Artix-7 first):
- dfx_s25, dfxpp_s25, dfx_z10, dfxpp_z10, dfx_cora, dfx_z030, dfx_s100, dfx_z045: 10 PASS 0 FAIL in the earlier unverified run (`v2/`, `drive_devices.out`).
- dfx_z100 and dfxpp_z045/z100: never verified.

**Kintex-7.** Two separate sources:
- **The installed openXC7 package (`upstream-2026-11-04`) has no kintex7 directory.**
- **openXC7's prjxray-db at the same revision (a8b09269) has one.** It has fabrics xc7k70t, xc7k160t, xc7k325t and xc7k480t (the xc7k420t parts map to the xc7k480t fabric), plus their parts. It also has the core segbits: CLB, INT, BRAM, DSP, IOB33/IOB18/IOI, clocking, CMT, CFG, GTX, PCIe.
  - A project-local sparse checkout is in `build/src/meta-openXC7-prjxray-db`, holding the xc7k70t and xc7k325t fabrics.
  - Tile types in the xc7k70t tilegrid that have config bits but no segbits: `GTX_INT_INTERFACE`, `HCLK_*_BOT_UTURN`, `LIOB33_SING`, `LIOI3_SING`, `RIOB18_SING`, `RIOI_SING`, `MONITOR_BOT_FUJI2`.
- `flow/device.py` now falls back to that checkout for families missing from the installed package:
  - new `extra_dbs` and `extra_chipdb_dirs`;
  - `db_root()` and the `OFX_DB_ROOT` variable, which bitparse and bit2fasm now use.
  - `ofx build` and `ofx dfx build` pass `--chipdb`/`--db-root` for such parts. `ofx/design.py` reads their package pins.
  - With an installed part nothing changes: `device.env()` is the same and `bitparse.DB` is the same path.
- **xc7k70t: works offline.**
  - The chipdb is generated with the stock nextpnr-xilinx generator and openXC7's kintex7 metadata (meta 8a3f5a0): 57 s, 2.4 GB peak, `build/chipdb/k7/chipdb-xc7k70t.bin`.
  - The generator reports 1918 of 31067 tile pips (6.17 %) "NOT expressible", against 6.04 % on xc7a50t.
  - `examples/blinky_k70t` builds with `ofx build`: 399 MHz, IDCODE 0x03647093 = prjxray-db, the decode check passes. Pins are HR bank 16 pins from the prjxray-db package file, not a board.
  - `examples/dfx_k70t` (region `SLICE_X12Y100:SLICE_X15Y149`, region DRC 0 split INT pairs, 200 tiles, 72 frames) gives verify 10 PASS 0 FAIL.
  - Partial headers say `7k70tfbg676` with IDCODE 0x03647093. region2v ran on the xc7k70t graph (`build/region2v/xc7k70t/`).
  - No Vivado cross-check is possible: the installed Vivado has no Kintex-7 part data. So the prjxray kintex7 bits themselves are unchecked against Vivado.
- **xc7k325t: not built, deprioritised (user: Artix-7 first).**
  - The chipdb generator was OOM-killed at 5.9 GB RSS while other jobs ran on this 12 GB machine.
  - A retry with an 8 GB cap was stopped by the change of priority.
  - `examples/blinky_k325t` exists (bank 12 HR pins, xc7k325tffg900-2) and is not built.
- **Virtex-7:** openXC7's prjxray-db has `virtex7` (xc7vx485t, the VC707 part), and nextpnr-xilinx ships VC707 examples. Not fetched or tried; deprioritised.

**Artix-7 dies.**
- prjxray-db (installed and openXC7) has only the xc7a50t, xc7a100t and xc7a200t fabrics, with parts xc7a35t/a50t/a100t/a200t.
- The openXC7 inventory has nothing more.
- **xc7a12t, xc7a15t, xc7a25t and xc7a75t have no part files in any prjxray-db, so no open build is possible today.**
  - xc7a15t and xc7a75t are the xc7a50t and xc7a100t dies, so they would need only `part.json`/`part.yaml`/`package_pins.csv` (IDCODE, packages). prjxray generates these from Vivado, which has Artix-7 data here.
  - xc7a12t and xc7a25t are a separate die and need a fuzzed fabric.
- The Vivado cross-check of the Artix-7 blinkies (a35t cpg236, a50t, a100t, a200t) and of `gtp_b3` is below, under "Vivado cross-check".

**GTP (transceivers).**
- Which of our parts have usable GT data (`build/ofx/devices/gt_survey.txt`):
  - **artix7:** GTP_CHANNEL_0..3 / GTP_COMMON segbits (with the xc7a200t MID_LEFT/RIGHT variants) and PCIE_BOT. The chipdbs have the GTPE2/IBUFDS_GTE2 site types. **Usable:** xc7a35t/a50t (cpg236: 2 lanes, csg325/fgg484: 4; csg324 bonds none), xc7a100t, xc7a200t.
  - **spartan7:** the xc7s25/xc7s50 tilegrids contain GTP tiles but the family has no segbits. Spartan-7 parts have no transceivers.
  - **zynq7:** the xc7z030/045/100 tilegrids have GTX tiles, but there are no zynq7 GT segbits or site metadata. **Not usable.**
  - **kintex7 (openXC7 db):** GTX_CHANNEL/COMMON segbits, and the generated xc7k70t chipdb has GTXE2 site types. Not built.
- **`examples/gtp_b3` builds** (xc7a35tcpg236-1, Basys 3 part, MGT pins from prjxray-db; the Basys 3 board does not wire the MGTs). It contains:
  - IBUFDS_GTE2 on MGTREFCLK0 (B8/A8);
  - GTPE2_COMMON PLL0;
  - GTPE2_CHANNEL 0 (TX D2/D1, RX B4/A4), 16-bit TX/RX, TXOUTCLK through a BUFG clocking a TX counter;
  - RX data folded into the LEDs.
  
  Results:
  - nextpnr places the COMMON at GTP_COMMON_X97Y127 and the channel at GTP_CHANNEL_0_X97Y110, and routes them. 464 MHz usrclk.
  - The FASM has 171 GTPE2_CHANNEL and 21 GTPE2_COMMON parameter lines.
  - The decode check passes: frames match, 135 non-zero frames, decoded FASM re-encodes to 0 differing frames, 0 unknown bits.
- **Bug found: nextpnr-xilinx's GT FASM writer does not use the UNISIM defaults.**
  - yosys writes only the parameters an instance sets. For every missing parameter, nextpnr's writer (`fasm.cc` `write_gtp_channel`/`write_gtp_pll`, and the same for GTX) uses its own default, mostly 0.
  - `build/ofx/devices/gt_defaults.py` compares those defaults with yosys `cells_xtra.v`:

    | primitive | defaults that differ from UNISIM | parameters never read |
    |---|---|---|
    | GTPE2_CHANNEL | 114 of the 227 parameters it reads | 15 |
    | GTPE2_COMMON | 4 of 24 (PLL0/1_FBDIV 1 vs 4, PLL0/1_FBDIV_45 4 vs 5) | 9 |
    | GTXE2_CHANNEL | 111 of 195 | 15 |
    | GTXE2_COMMON | 3 of 13 | 16 |

    Examples: CHAN_BOND_MAX_SKEW 0 vs 7, RX_DATA_WIDTH 0 vs 20, RX/TX_CLKMUX_EN 0 vs 1, PMA_RSV 0 vs 0x333.
  - **Impact:** a GTP instance that relies on defaults either stops with `ERROR: CHAN_BOND_MAX_SKEW may only range from 1 to 14, but is: 0` (the first gtp_b3 build), or gets wrong configuration bits silently.
  - **Workaround in the example:** `examples/gtp_b3/gt_params.py` writes every UNISIM parameter with its default, and the design carries the full lists. Not fixed in nextpnr, not reported upstream.
  - Nothing GT-related is timed, simulated or tried on silicon.

### Zynq-7000: PL, PS7 and booting the PS (2026-11-06)

ofx builds the Zynq **programmable logic (PL)**, including a design that instantiates the `PS7` cell, and makes
the files that boot the **processing system (PS)** from open sources. Nothing here has run on a board yet.

**PS7 in the PL flow.** The toolchain already has what is needed; no patch was required:

- yosys: `PS7` is a blackbox in `cells_xtra`. nextpnr-xilinx (openXC7 himbaechel): `pack_io.cc` maps it to the
  `PS7_PS7` bel, `pack_clocking.cc` places it on the one PS7 site, and `xilinx_place.cc` ties every unused PS7
  input to GND (except `TEST*`, `DEBUGSELECT*`, `MIO*`, `DDR*` and the `_PAD_` pins). prjxray-db `zynq7` has
  `site_type_PS7.json`, `ps7_ports.json` (690 ports), the `PSS0..4` tiles and `INT_INTERFACE_PSS_L`. The PSS tiles
  have no configuration bits: all their pips are pseudo-pips, so the PS-PL connection is set by ordinary INT pips.
- `examples/ps7_axi_z7` (Zybo Z7-20 preset): `PS7` with `FCLKCLK[0]` through a `BUFG` as the PL clock,
  `FCLKRESETN[0]` (two-flop synchroniser) as reset, and `M_AXI_GP0` connected to an AXI3 slave (`axi_regs.v`:
  LED, scratch, free-running counter, ID `0x0F5A7020` at `0x40000000 + 0x0/0x4/0x8/0xC`). The four LEDs show
  the LED register. `create_clock -period 20.000 [get_nets clk]` gives FCLK0's 50 MHz (IO PLL 1000 MHz / 5 / 4,
  from the board's `ps7_init`).
- Result (seed 1): 131 LUTs, 165 FFs, 9 CARRY4, 1 BUFGCTRL, 1 PS7; `clk` 285.63 MHz against the 50 MHz
  constraint; bitstream 4045728 bytes.

**PS configuration and boot files: `ofx boot`** (`flow/zynq_boot.py`, dry run unless `--run`). The board
preset's `[zynq]` section names the U-Boot device tree and `ps7_init_gpl.c`; the project's `[zynq]` section
names the bare-metal app:

```toml
[zynq]
app = ["sw/start.S", "sw/main.c"]
app_ld = "sw/link.ld"
```

| Vivado/Vitis step | open replacement used by `ofx boot` |
|---|---|
| ZYNQ7 IP + `ps7_init.c/.tcl` (MIO, PLLs, clocks, DDR, UART) | U-Boot v2025.10 `board/xilinx/zynq/zynq-zybo-z7/ps7_init_gpl.c` (GPL-2.0+; its header says it was generated by Vivado 2018.2 from Digilent's Zybo-Z7-20 board preset) |
| FSBL | U-Boot SPL (`xilinx_zynq_virt_defconfig`, device tree `zynq-zybo-z7`), built with arm-none-eabi-gcc 14.2 into `build/zynq/uboot` (cached on the U-Boot rev and the config fragment) |
| `bootgen` BOOT.bin | `spl/boot.bin` from U-Boot's `mkimage -T zynqimage`; the PL bitstream and the app go in a FIT (`ofx.itb`, `u-boot.img` on the SD card) that SPL loads: `fpga` image (`u-boot,fpga-legacy`, PCAP) then the app as `firmware` |
| `ps7_init.tcl` for XSDB (JTAG boot) | `ps7_init.tcl` for OpenOCD, generated from the same C tables by `flow/ps7init.py` |
| Vitis bare-metal app | `arm-none-eabi-gcc -mcpu=cortex-a9 -marm`, the project's linker script; the app must not overlap SPL's areas (checked) |

Outputs in `build/boot/`: `boot.bin` (copied path in `manifest.json`), `ofx.itb`, `sd.img` (64 MiB, MBR, one FAT32
partition with `boot.bin` and `u-boot.img`), `app.elf`, `pl.bin` (the `.bit` without its header), `ps7_init.tcl`,
`jtag_boot.tcl`, `manifest.json` (sha256 of each file, checks below).

Memory map used: app at `0x04000000` (link.ld), FPGA image loaded to `0x06000000`, FIT at `0x10000000`
(`CONFIG_SPL_LOAD_FIT_ADDRESS`); SPL's BSS (`0x100000-0x200000`) and stack/malloc (`0x200000-0x2200000`) are
refused as app locations.

**Boot paths** (not run on a board):

1. **SD card**: write `sd.img` to a card (or copy `boot.bin` and `u-boot.img` to its FAT partition), set the
   boot-mode jumper to SD. BootROM runs SPL, SPL runs `ps7_init`, loads `u-boot.img`, programs the PL through PCAP,
   runs `ps7_post_config` (level shifters on, FPGA resets released) and jumps to the app. UART1 (MIO 48/49, the
   USB-UART) at 115200 8N1 shows SPL's banner and the app's output.
2. **JTAG**: set the boot-mode jumper to JTAG, then
   `openocd -f interface/ftdi/digilent_jtag_smt2.cfg -f target/zynq_7000.cfg -f build/boot/jtag_boot.tcl`.
   The script halts the CPU, runs `ps7_init`, loads the `.bit` with OpenOCD's `pld load` (virtex2 driver on the
   PL TAP), runs `ps7_post_config`, loads `app.elf` and resumes at its entry. The interface file is the one
   OpenOCD's `digilent_zedboard.cfg` uses; that it matches the Zybo Z7's on-board FTDI JTAG was not checked.
   `ofx program --run` (openFPGALoader `-b zybo_z7_20`) loads the PL alone.

**Checked offline** (`ofx boot --qemu --sim --run`):

| check | result |
|---|---|
| `boot.bin` header (width word `0xAA995566`, `XNLX`, header checksum, SPL fits the 192 KiB OCM) | ok; SPL 119636 bytes at offset `0x8C0` |
| `ps7_init.tcl` against the C tables: the C file compiled with host gcc and a register-file mock of `ps7_config()`, the Tcl run in OpenOCD's own Jim Tcl with the same mock | identical: 209 table ops, 203 register writes, 5 polls, 1 delay |
| QEMU 10.2.1 `xilinx-zynq-a9`, `boot-mode=jtag`: `u-boot-spl.bin` at 0, `ofx.itb` at `0x10000000` | SPL banner, "Trying to boot from RAM", app banner, `FPGA0_CLK_CTRL = 0x00400500` (the value `ps7_init` writes) |
| QEMU, `boot-mode=sd`, `sd.img` on SD0 | SPL banner, "Trying to boot from MMC1", app runs from the FIT read off the FAT partition |
| app in Unicorn 2.1.4 (Cortex-A9) against a register model of `axi_regs`, `DEVCFG_INT_STS.PCFG_DONE` set | ID, scratch, LED read back, counter advances, `ofx-app: PASS`; the 10 M_AXI_GP0 accesses are written to `trace.hex` |
| `sim/tb_axi_regs.v` (the AXI slave alone: bursts, byte strobes, W before AW, B/R back-pressure) | 48 checks, 0 errors |
| PL RTL with a PS7 bus-functional model (`sim/ps7_bfm.v`, 620 ports from `ps7_ports.json`) replaying `trace.hex` (AW and W together, varying IDs) | 10 accesses, 34 checks (data, BID/RID, BRESP/RRESP, RLAST, LED pins), 0 errors |
| the same BFM against the netlist decoded from the bitstream (`bit2fasm` + fasm2bels, which instantiates `PS7` from the PSS site) | 10 accesses, 34 checks, 0 errors; the decoded netlist has the `PS7` instance (`FPGAIDLEN` tied to `1'b0` as nextpnr routed it), 0 orphan sinks. Negative control: one wrong expected ID word in the trace gives 1 error, FAIL |

The netlist step builds a fasm2bels connection database for xc7z020clg400-1 once (`build/b2n/`, about 3 min,
4.7 GB peak RSS); `ofx boot --sim` refuses to start it with less than 4 GB available.

QEMU limits: upstream QEMU has no DDR controller model, so `ps7_init`'s DCI poll at `0xF8000B74` times out
(about 15 s) and SPL continues without the peripheral table; QEMU's SLCR IDCODE reads 0, so SPL registers no FPGA
device ("Invalid device number 0", "Cannot load the image to the FPGA"); QEMU has no PL, so the app sees
`PCFG_DONE=0` and stops before touching M_AXI_GP0. The QEMU runs therefore check SPL, the FIT, both boot media and
the app's start-up, not the PCAP load or the AXI path; those are covered by the Unicorn trace and the simulations,
and on silicon only by a board test.

Not done: other Zynq boards (only the Zybo Z7-20 preset has `[zynq]`; Zybo Z7-10 would need its own `ps7_init`
check), S_AXI/HP/ACP ports, interrupts (IRQF2P), EMIO, more than one FCLK, Linux. Vivado cross-check of the PS7
design: not possible with the installed Vivado 2025.2. Its `data/parts/xilinx` has `artix7` as the only 7-series
family directory (no `zynq`, and `devint` data only for Artix-7), so it has no xc7z020 to implement the same design
on; `get_parts xc7z*` was not run because Vivado was busy.

## VHDL

`[project] sources` may contain `.vhd`/`.vhdl` files next to Verilog. ofx turns the VHDL into a Verilog netlist
before anything else runs (`ofx/vhdl.py`): yosys with the GHDL plugin (`plugin -i ghdl; ghdl --std=<std> <files>
-e <unit>; write_verilog`), output cached in `build/stage/vhdl/vhdl_<unit>_<hash>.v` (hash of the VHDL files, unit,
standard). That file then goes to `build_openxc7.py` or the DFX flow like any Verilog source, so no flow script
changed and the same synthesis (`synth_xilinx -flatten -abc9`) runs for VHDL and Verilog.

| key (`[project]`) | meaning |
|---|---|
| `vhdl_std` | `"08"` (default), `"93"`, `"93c"`, `"87"`, `"00"`, `"02"`: GHDL `--std` |
| `vhdl_units` | entities to elaborate. Default: the top if it is a VHDL entity, otherwise every VHDL entity that no other VHDL file instantiates |
| `vhdl_generics` | generics of the elaborated entities, e.g. `{ WIDTH = 20 }` (GHDL `-gWIDTH=20`; vhdl_blinky with it: 20 FDRE instead of 28) |

- All VHDL files of a project are analysed together in the order given (put packages first) into library `work`.
- Mixed designs work both ways: a VHDL architecture can instantiate a Verilog module through a `component`
  declaration (GHDL leaves it unbound, yosys binds it to the Verilog module; the generic map becomes the Verilog
  parameters: `W => 12` gives a 12-FDRE counter, `build/ofx/vhdl/vparam/`), and a Verilog module can instantiate a VHDL entity (it becomes a module of the converted file; a Verilog top
  with two `vhdl_blinky` instances synthesizes to 56 FDRE, `build/ofx/vhdl/vtop/`).
- A VHDL entity is elaborated once, with its default generics (or `vhdl_generics`): the converted module has no
  parameters, so a Verilog parent cannot set them (`#(.WIDTH(26))` gives `does not have a parameter named 'WIDTH'`),
  and two Verilog instances cannot use different generic values. Two VHDL roots that share an entity are refused
  (the module would be defined twice); give a single root in `vhdl_units`.
- GHDL lower-cases VHDL names: write `top` in lower case.
- DFX: VHDL works for the static sources and for RMs (`rms = { a = "rm/rm_core_a.vhd" }`, entity `rm_core`), through
  the same conversion (each RM file converted on its own; `examples/dfx_vhdl`). region2v's reference model for a
  VHDL RM is the converted Verilog, so it checks the bitstream against GHDL's reading of the VHDL, not against an
  independent VHDL simulator.
- Toolchain: GHDL and its yosys plugin come with oss-cad-suite (`toolchain/oss-cad-suite/bin/ghdl`, `GHDL 7.0.0-dev
  (6.0.0.r546.g71b3e1ac7)`, `share/yosys/plugins/ghdl.so`). An installer prefix built with `--yosys source` has no
  GHDL, so no VHDL.

### VHDL results (2026-11-06, offline, Arty A7-35T preset)
Logs in `build/ofx/vhdl/`.

| design | sources | yosys (open flow) | nextpnr | evidence |
|---|---|---|---|---|
| `examples/vhdl_blinky` | one VHDL-2008 entity (28-bit counter, generic width) | 28 FDRE, 7 CARRY4, 1 INV (the same cells as the Verilog blinky) | 56 SLICE_LUTX, 28 FF; 372.58 MHz at 100 MHz; 2,192,178 B | `vhdl_blinky_build.log`, `examples/vhdl_blinky/build/impl/` |
| `examples/vhdl_mixed` | VHDL-2008 top (record-typed FSM state, enumerated type) + VHDL package (CRC-32 and fold functions) + Verilog `prbs32` instantiated as a VHDL component | 95 FF (94 FDRE, 1 FDSE), 87 LUT (41 LUT2, 14 LUT3, 16 LUT4, 11 LUT5, 5 LUT6), 6 CARRY4, 1 DSP48E1 | 120 SLICE_LUTX, 95 FF; 344.12 MHz at 100 MHz; 2,192,176 B | `vhdl_mixed_build.log` |
| `examples/dfx_vhdl` | Verilog static (template), both RMs in VHDL | | static + RM 270 LUT, 140 FF, 11 CARRY4; 349.90 MHz all three builds; pr_check 64 frames, all inside; partials 2 × 59,272 B simulated exact; `ofx dfx verify --run` 10 PASS 0 FAIL | `build/ofx/devices/dfx_vhdl_*.log`, `summary_dfx_vhdl.txt` |

- The converted VHDL RMs are proven equivalent to the hand-written Verilog RMs of `examples/dfx100`
  (`equiv_make`/`equiv_simple`/`equiv_induct`, 33 of 33 `$equiv` cells proven, both RMs; `equiv/rm_*.log`).
- Conversion vs GHDL in the same yosys session as synthesis: vhdl_blinky gives the same cells; vhdl_mixed gives the
  same totals (87 LUT, 95 FF, 6 CARRY4, 1 DSP48E1) with a slightly different LUT-size mix (direct: 43/12/17/11/4 for
  LUT2..LUT6, converted: 41/14/16/11/5) (`vhdl_mixed_direct.log`, `vhdl_mixed_conv.log`).
- The first version of vhdl_mixed made yosys abort in `xilinx_dsp` (`log_assert` at xilinx_dsp.cc:400) with both
  routes. The same happens with plain Verilog: a register whose wire has a 1 init bit feeding a multiplier
  (`yosys_dsp_init_assert/rep.v` aborts, `rep2.v` with init 0 builds). The example's LFSR now starts from 0 with XNOR
  feedback. This is a yosys bug, not a VHDL one; not reported upstream.

**Same VHDL in Vivado** (v2025.2, one batch run for both designs: `read_vhdl -vhdl2008`, `read_verilog`, same XDC,
`synth_design`/`opt_design`/`place_design`/`route_design` at the 10 ns clock, xc7a35tcsg324-1; `vivado/build_vhdl.tcl`
through `vivado/run_qor.ps1 -Tag vhdl -Script build_vhdl.tcl -SrcRel build\ofx\vhdl_src`; reports copied to
`build/ofx/vhdl/vivado/`, log `vivado_20261106_075004.log`):

| | open flow: yosys cells | Vivado (`util.rpt`, primitives) | open flow: nextpnr timer | Vivado timer |
|---|---|---|---|---|
| vhdl_blinky | 28 FDRE, 7 CARRY4, 1 INV | 28 FDRE, 7 CARRY4, 1 LUT1 (1 Slice LUT) | 372.58 MHz | WNS +7.461 ns at 10 ns (393.9 MHz) |
| vhdl_mixed | 95 FF (94 FDRE, 1 FDSE), 87 LUT (41/14/16/11/5 for LUT2..LUT6), 6 CARRY4, 1 DSP48E1 | 95 FDRE, 103 LUT primitives (2/39/7/11/13/31 for LUT1..LUT6) in 90 Slice LUTs, 8 CARRY4, 1 DSP48E1 | 344.12 MHz | WNS +5.833 ns at 10 ns (240.0 MHz) |

- The two Fmax columns come from different timers on different placements, and both tools stop optimizing once the
  10 ns constraint is met, so they are not a QoR comparison. nextpnr's timer reads optimistic against Vivado's
  (docs/qor-vivado.md Finding 10); timing the open placement in Vivado was not done here.
- Both front ends read the same VHDL without errors. Vivado warned once that the FSM state register
  `ctrl_reg[state]` has no reset (`Synth 8-13157`); GHDL/yosys gave no such warning.

**Standards and features** (each a small design run through `ghdl --std=93` and `--std=08` + `synth_xilinx`,
`build/ofx/vhdl/probe/`, `summary.txt` and `*.msg`):

| feature | `--std=93` | `--std=08` |
|---|---|---|
| inferred block RAM (array signal, sync read); `attribute ASYNC_REG` on signals; component instantiation of a Xilinx primitive (BUFG) | ok | ok (1 RAMB18E1; the converted Verilog keeps `(* ASYNC_REG = "TRUE" *)` on both wires, `p_attr_conv.v`) |
| `process (all)`, conditional assignment in a process, `case ... generate`, `ieee.numeric_std_unsigned`, generic packages, `ieee.fixed_pkg`, `ieee.float_pkg` | fail (not VHDL-93) | ok (float32 adder: 79 CARRY4, 575 LUT) |
| matching operators `?=`, `??`, unary reduction `and v` | fail | ok |
| external names `<< signal u.t : std_logic >>` | fail | fail: `cannot use signal value during elaboration` (GHDL synthesis) |
| `library unisim; use unisim.vcomponents.all;` | fail | fail: `cannot find resource library "unisim"` |

- Default standard is VHDL-2008 (`vhdl_std = "08"`); Vivado's default for `.vhd` files is VHDL-93 and VHDL-2008 is
  opt-in per file. ofx applies one standard to all VHDL files of a project.
- **unisim**: there is no unisim library. Declare each primitive as a `component` in the architecture, with only the
  generics you set and no defaults: GHDL passes only those generics, and yosys's own models supply the rest. Tested:
  MMCME2_BASE + BUFG (`p_comp2.vhd`): the MMCME2_BASE cell carries exactly `CLKFBOUT_MULT_F`, `CLKIN1_PERIOD`,
  `CLKOUT0_DIVIDE_F`. A stub `vcomponents` package analysed into `--work=unisim` also works with the plugin
  (`unisim_stub.vhd`), but GHDL then passes every generic with the stub's default, so a stub must copy Xilinx's
  defaults exactly; ofx does not ship one.
- GHDL lower-cases VHDL identifiers (top module name, instance names in nextpnr reports, XDC object names).

## Device audit
Every hard-coded device reference in `flow/` and what was done with it:

| file | reference | now |
|---|---|---|
| `bitparse.py` | part, family | `device.get()`; `OFX_PART`/`OFX_FAMILY`, default unchanged |
| `region.py` | fabric xc7a50t | `device.get("fabric")` |
| `partial.py` | header part name `7a35tcsg324` | `device.part_name()` (from the part) |
| `build_openxc7.py` | part, family, 100 MHz | `device.get()`, `OFX_FREQ_MHZ`; new `--family` and `--freq`; the family is looked up for a `--part` other than the configured one |
| `bit2fasm.py`, `packer_pins.py` | part, family | `device.get()` |
| `bit2netlist.sh`, `icap_variant.sh` | `PART`, `FAMILY` defaults | fall back to `OFX_PART`/`OFX_FAMILY` |
| `build_pr_native.py` | chipdb-xc7a50t | `chipdb-{device.get('fabric')}` (the device-param patch, applied in commit a718368); ofx also sets the chipdb in-process |
| `region2v.py` (and `partpins.py`, `partpin_assign.py` through it) | fabric xc7a50t; caches keyed by region only | `region.CONFIG["fabric"]` (commit a718368); cache root `build/region2v/<fabric>/` for fabrics other than xc7a50t (2026-11-06, Results 4 fix 3) |
| `b2n_multi.sh` | `conn_xc7a35tcsg324-1.db` | unchanged (fasm2bels connection database is built per part) |
| `xvc_trace.py` | simulated TAP with the xc7a35t IDCODE | unchanged (a test fixture) |
| `gap_*.py`, `qor_*.py`, `gap_patch_eval.py` | xc7a50t paths | unchanged (Vivado comparison research scripts) |
| `partial.py` `end_far` 0x03BE0000 | | unchanged: the xc7a100t, xc7s50, xc7z020 and xc7a200t full bitstreams from openXC7 write the same FAR |
| `host/icap_load.ps1` | IDCODE 0x0362D093 | unchanged; used only by the `-ReadIdcode` diagnostic |

## Open problems
- Nothing has run on hardware, on any device.
- Zynq-7000: PS7 + M_AXI_GP0 + FCLK0 and the PS boot files (SPL, FIT, SD image, JTAG script) are built and
  checked offline on the Zybo Z7-20 preset only; nothing booted on a board. QEMU cannot check the PCAP load or
  the AXI path. Other PS7 ports (S_AXI, HP, ACP, IRQ, EMIO) untested; partial loading on a Zynq board untested.
- byteman's device model writes 1 frame for the right-hand IO column of some rows (xc7a100t c57, xc7z020 c73,
  xc7a200t c105, xc7s50 c43 and T r1 c37), so a byteman `-o full` of a design with IOs there loses their
  configuration; `ofx dfx verify` compensates (`_bmcmp.py`), a plain byteman round trip does not.
- Built per family (Results 4 and 5): every part with an installed chipdb (xc7a35t/a50t/a100t/a200t, xc7s25/s50/s75/s100,
  xc7z007s/z010/z020/z030/z035/z045/z100) and xc7k70t from openXC7's kintex7 prjxray-db. Not possible: xc7a12t/a15t/a25t/a75t
  (no prjxray part files). Deprioritised (user: Artix-7 first): xc7k325t (chipdb generation needs > 6 GB), Virtex-7.
- nextpnr-xilinx's GT FASM writer uses its own defaults (mostly 0) for GT parameters missing from the netlist instead of
  the UNISIM defaults (Results 5, GTP); a GT design must set every parameter.
- region2v's simulation vectors are tied to the custom-instruction slot interface.
- VHDL: no `library unisim`; no external names; the GHDL/yosys path does not report what Vivado's VHDL front end
  would warn about. VHDL designs larger than the examples untested.
- ofx uses the in-repo `toolchain/` paths; it does not yet read the installer's prefix (`install/`, `~/.local/ofx`).
- `ofx debug` needs LiteX / LiteScope (`toolchain/litex`), which `install/install.sh` does not ship (product gap); without
  it `ofx debug insert` / `capture` cannot run and the release regression SKIPs the debug steps.
- `ofx debug capture --via sim` uses open models only (Yosys `cells_sim.v`, `ofx/sim/*.v`; ofx's own models cover
  block RAM, BSCANE2, BUFGCE / BUFGMUX / BUFR / BUFIO / BUFMR / BUFH, IDDR / ODDR, differential I/O buffers, a basic
  MMCM / PLL, FIFO18E1 / FIFO36E1, IDELAYE2 / ODELAYE2 / IDELAYCTRL, ISERDESE2 / OSERDESE2, STARTUPE2, DNA_PORT,
  ICAPE2 and XADC) and refuses by name every cell with no open model; modelled cells refuse the modes they do not
  simulate (FIFO ECC, SERDES cascade / MEMORY interfaces, delay pipelines, XADC event mode, ...: docs/ip.md); also an
  MMCM / PLL that uses DRP, dynamic or fine phase shift, CLKIN2, cascade or spread spectrum. The BSCANE2 model's DRCK level outside Capture-DR / Shift-DR is not settled by the public documentation
  (held high; unused by the debug core). Details: docs/ip.md "Known limitations of `ofx debug`".
