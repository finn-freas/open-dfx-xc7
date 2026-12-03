# High-level synthesis: C to bitstream with Bambu

`ofx` turns C/C++ functions into Verilog with PandA-Bambu (Politecnico di Milano), the open counterpart of
Vitis HLS (static scheduling, FSM + datapath, C testbench co-simulation), and feeds the RTL into the normal
Yosys / nextpnr-xilinx / Project X-Ray build. Without an `[[hls]]` table in `ofx.toml` nothing changes
(checked: see "No-change check").

## Usage

```toml
[[hls]]
top = "isqrt"                # C function to synthesize; also the Verilog module name
sources = ["c/isqrt.c"]      # C/C++ sources (relative to ofx.toml)
testbench = "c/tb.c"         # optional: a C main() that calls top and returns 0 on success
clock_ns = 10.0              # optional: default the fastest [clocks] period, else 10 ns
device = "xc7a100t-1csg324"  # optional: Bambu device model (default per family, see below)
args = ["-O3"]               # optional: extra Bambu options
include = ["c"]              # optional: include directories
```

```
ofx hls [--sim] [--run]      # Bambu for every [[hls]] kernel into build/hls/<top>/; --sim co-simulates the C testbench
ofx build --run              # runs the hls step first (cached), then synth/P&R/bitstream as usual
```

- Several `[[hls]]` tables may be given. The RTL of a kernel is `build/hls/<top>/<top>_<hash>.v`; the hash covers the
  C sources, the include directories, the options and the Bambu binary, so a change re-runs Bambu and the build,
  and an unchanged kernel is skipped. The generated file is part of the build's input digest like any source.
- Bambu writes `<top>.v` plus `panda_libtech.v` (the library modules it uses, named generically: `register_SE`,
  `ADD_EXPR_FU`, ...). ofx joins them into one file and prefixes every module but the top with `<top>__`, so several
  kernels (or a kernel and user RTL) can share a design. The user's Verilog instantiates the kernel under its C name.
- Constant arrays become ROMs initialised from `array_<n>.mem` files; ofx copies them next to the generated Verilog
  and points the RTL at them by absolute path (and writes a one-word placeholder for the library default
  `array.mem`, which yosys elaborates although nothing uses it).
- ofx always passes `--top-fname`, `--clock-period`, `--device-name` and `--generate-interface=INFER` (the
  interface follows the function signature and `#pragma HLS interface`, as in Vitis HLS: arrays become
  `ap_memory`-style ports `<arg>_address0/_ce0/_we0/_d0/_q0`, scalars plain inputs, the return value
  `return_port`); everything else is Bambu's default. Control ports: `clock`, `reset` (active low), `start_port`
  (pulse), `done_port` (pulse when the result is valid), `idle_port`.
- Bambu runs with `BAMBU_HLS` set to its install directory, `BAMBU_HLS_BACKEND_PATH` to the oss-cad-suite (for
  Verilator), and `CCC_OVERRIDE_OPTIONS=+-ffp-eval-method=source` (see "Bambu install": clang 19 with `-m32`
  otherwise evaluates `float`/`double` expressions as x87 long double).
- `ofx hls --sim` runs `bambu --generate-tb=<testbench> --simulate --simulator=VERILATOR` (Verilator from the
  toolchain's oss-cad-suite): the testbench's `main()` runs natively, each call of the top function is replayed on the
  generated RTL and its outputs are compared; the average simulated cycles per call are printed.
- Default Bambu device model by family: artix7 and spartan7 `xc7a100t-1csg324`, zynq7 `xc7z020-1clg484`, kintex7
  `xc7z045-2ffg900`. Bambu has no xc7a35t model; the -1 Artix-7 delay model is the same die family and speed grade.
  The device model only steers Bambu's scheduling and operator choice; the bitstream is for the project's part.
- `OFX_BAMBU=/path/to/bambu` overrides the Bambu binary (default `toolchain/bambu/install/bin/bambu`).

`examples/hls_isqrt` goes from C to a bitstream for the Arty A7-35T: `isqrt()` in C (bit-by-bit integer square
root), a Verilog top that starts it about six times a second on a counter and shows the low four result bits on
the LEDs. `ofx hls --sim --run` checks it against `c/tb.c`; `ofx build --run` makes the bitstream. Its `[[hls]]`
table sets `clock_ns = 7.0` for a 10 ns design clock (see "Notes and limits").

## Bambu vs Vitis HLS

### Method

- Kernels: `designs/hls/<kernel>/` — `fir` (128 samples, 16 constant taps, `short` in, `int` out), `matmul`
  (16x16 `short`, `int` result), `crc32` (256 bytes, bitwise, 8 steps per byte), `hist` (256 bytes into 16 bins,
  read-modify-write), `dotprod` (256 `short` pairs). Plain C, no pragmas, the same source for both tools; each has a
  self-checking `tb.c` (`main()` returns the error count; all pass natively, in Vitis csim and cosim).
- Both tools at 10 ns, defaults otherwise. Vitis HLS 2025.2: part xc7a35tcsg324-1, `csim_design`, `csynth_design`,
  `cosim_design -rtl verilog` (`flow/hls_vitis.sh`, one `vitis-run --mode hls --tcl` process in a Vivado slot).
  Bambu 2026.11: device model xc7a100t-1csg324, `--generate-interface=INFER`, co-simulation of the same `tb.c` in
  Verilator (`flow/hls_compare.py bambu`).
- Equal terms: each tool's RTL goes into the same generated wrapper (`flow/hls_compare.py`): every kernel input bit
  comes from a shift register fed by one pin, every output bit is XORed into a second shift register that drives one
  pin. All kernel ports become register-to-register paths and any kernel fits the package. The array ports
  (`ap_memory`-style address/ce/we/d/q) are left as ports, so no memory is counted for the tools' interfaces.
- Implementation of the wrapped design, xc7a35tcsg324-1, 10 ns clock:
  - ofx: `ofx build --run` (yosys `synth_xilinx`, nextpnr-xilinx, bitstream). Resources are the kernel alone through
    the same `synth_xilinx -flatten -abc9` (+ `-noiopad -noclkbuf`), counted per cell type. Fmax is nextpnr's
    ("Max frequency for clock"), and also Vivado's timer on our placement (`flow/hls_xtime.sh`: the yosys netlist
    with every cell fixed where nextpnr put it, routed by Vivado, `report_timing_summary`; the xtime method of
    docs/timing-reports.md).
  - Vivado 2025.2: `synth_design` (the kernel instance kept as a hierarchy), `opt/place/phys_opt/route_design`
    (`flow/hls_vivado.sh`, one Vivado process in a slot). Resources are the kernel instance's primitives per cell
    type; Fmax = 1000 / (10 - WNS).
- Fmax at a 10 ns target is the slack-derived figure both tools report; neither placer works harder once 10 ns is
  met, so differences of 10-20 % between runs are noise, not quality. LUT counts are LUT cells (Vivado's "Total LUTs"
  counts LUT sites and is lower when two LUT5s share a site); BRAM36 counts RAMB18 as 0.5; LUTRAM and SRL are not in
  the LUT column.

### Results

Latency is from co-simulation of the C testbench (Vitis: cosim, with the csynth estimate in brackets; Bambu:
Verilator co-simulation in Bambu's testbench), for one call of the kernel.

Measured 2026-11-10 (`python3 flow/hls_compare.py table`; raw data in `build/hls_eval/table.json`). Every run
passed: Vitis csim/csynth/cosim, Bambu co-simulation, ten `ofx build --run` bitstreams, ten Vivado implementations
(status OK, timing met), ten Vivado-timer runs on our placements (every cell placed where nextpnr put it).
Resources are LUT / FF / DSP / BRAM36 of the kernel alone. Each Fmax column names its timer.

| kernel | HLS tool | latency (cycles) | ofx flow: yosys cells | ofx flow: Fmax, nextpnr timer (MHz) | ofx flow: Fmax, Vivado timer on our placement (MHz) | Vivado flow: cells after route | Vivado flow: Fmax, Vivado timer (MHz) |
|---|---|---|---|---|---|---|---|
| fir | Bambu | 10258 | 45 / 78 / 1 / 0 | 311.3 | 204.0 | 47 / 46 / 1 / 0 | 217.2 |
| fir | Vitis HLS | 1038 (csynth 1040) | 885 / 771 / 8 / 0 | 186.2 | 131.8 | 800 / 602 / 8 / 0 | 139.1 |
| matmul | Bambu | 5154 | 43 / 80 / 1 / 0 | 252.0 | 161.1 | 34 / 48 / 1 / 0 | 210.7 |
| matmul | Vitis HLS | 2055 (csynth 2057) | 377 / 579 / 14 / 0 | 214.0 | 152.6 | 262 / 163 / 18 / 0 | 141.0 |
| crc32 | Bambu | 2818 | 65 / 91 / 0 / 0 | 328.1 | 173.5 | 68 / 91 / 0 / 0 | 318.0 |
| crc32 | Vitis HLS | 512 (csynth 514) | 110 / 79 / 0 / 0 | 309.4 | 192.7 | 116 / 79 / 0 / 0 | 316.8 |
| hist | Bambu | 531 | 60 / 34 / 0 / 0 | 285.3 | 196.8 | 65 / 34 / 0 / 0 | 202.3 |
| hist | Vitis HLS | 276 (csynth 280) | 114 / 69 / 0 / 0 | 272.6 | 168.7 | 172 / 69 / 0 / 0 | 182.6 |
| dotprod | Bambu | 260 | 27 / 50 / 1 / 0 | 329.7 | 162.0 | 26 / 18 / 1 / 0 | 209.3 |
| dotprod | Vitis HLS | 259 (csynth 261) | 51 / 47 / 1 / 0 | 291.0 | 182.2 | 27 / 16 / 1 / 0 | 297.5 |

Reading it:

- Latency: without pragmas Bambu takes 1.0x (dotprod), 1.9x (hist), 2.5x (matmul), 5.5x (crc32) and 9.9x (fir) the
  cycles of Vitis HLS. Vitis HLS unrolls and pipelines loops on its own; Bambu runs one loop iteration after the
  other on one multiplier.
- Area goes the other way: Bambu's kernels have 0.4x to 0.95x the LUT cells of Vitis HLS's, and far fewer on `fir`
  (0.05x to 0.06x, 1 DSP against 8) and `matmul` (0.11x to 0.13x, 1 DSP against 14 to 18). No kernel uses block RAM
  in either tool (the arrays are ports; Bambu's 16-word tap ROM in `fir` becomes LUTs in both flows).
- Fmax in the Vivado flow: Bambu's RTL is faster on `fir`, `matmul` and `hist`, equal on `crc32`, slower on
  `dotprod` (209 against 298 MHz). All twenty implementations meet 10 ns on Vivado's timer.
- Vivado packs registers into the DSP48E1 and removes more of them, hence the lower FF counts in its column for
  the kernels with a multiplier.
- Vitis HLS schedules against 7.3 ns here (its default clock uncertainty is 27 %: "Target 10.00 ns, Uncertainty
  2.70 ns" in the csynth report); Bambu schedules against the full 10 ns of its own delay model. See "Notes and
  limits" for what that means for timing closure.
- The ofx builds in this table are the development tree's plain flow (uncalibrated nextpnr timer, hence the
  optimistic nextpnr-timer column); the Vivado-timer columns are the comparable ones.
- The Bambu RTL of the table was generated before the include-guard fix in `ofx/hls.py` (see "Checks"); the fix
  only renames preprocessor guard macros, the modules are the same.

What Vitis HLS did without pragmas (csynth report): it pipelines loops by itself. `fir`: inner tap loop unrolled,
outer loop pipelined, II 8 (two reads per cycle from the 2-port `x` memory, 16 taps); `matmul`: `k` unrolled,
`i`/`j` flattened and pipelined, II 8; `crc32`: bit loop unrolled, byte loop II 2; `dotprod`: II 1; `hist`: the
read-modify-write on `bins` keeps it sequential.

### What Bambu supports, compared with Vitis HLS

| Vitis HLS feature | Bambu 2026.11 |
|---|---|
| automatic loop pipelining (default in Vitis HLS) | not by default: loop iterations run one after the other (FSM over basic blocks, operation chaining inside a block) |
| `#pragma HLS pipeline` on a loop | no ("Loop pipelining pragma not supported"); a loop body moved into a function can be pipelined |
| `#pragma HLS pipeline` on a function, `II=` | yes (`--pipelining=func[=II]` or the pragma at function scope) |
| `#pragma HLS unroll` | yes |
| `#pragma HLS inline` | yes (and `--inline-fname`) |
| `#pragma HLS interface` | yes: `ap_none`, `ap_vld`, `ap_ovld`, `ap_ack`, `ap_hs`, `ap_fifo`, `ap_memory`/`bram` (`array`), `m_axi`, `axis`; no `s_axilite` (Bambu has `--memory-mapped-top` instead) |
| `#pragma HLS array_partition` | yes |
| `#pragma HLS dataflow` | yes (task-level, with `hls::stream` / `ac_channel` FIFOs) |
| `#pragma HLS cache` (m_axi cache) | yes |
| `array_reshape`, `bind_op`, `bind_storage`, `allocation`, `latency`, `loop_tripcount`, `loop_flatten`, `loop_merge`, `dependence`, `stable`, `stream depth` and the `config_*` commands | no pragma; partly as options (`--channels-type`, `--memory-allocation-policy`, `--DSP-allocation-coefficient`, `--distram-threshold`) |
| `ap_int`/`ap_fixed`, `hls::stream` | `ac_int`/`ac_fixed` (Algorithmic C types) and `ac_channel`; `hls::stream` is accepted |
| floating point | yes (soft-float library or custom formats, `--fp-format`), no DSP-based FP cores |
| C/RTL co-simulation | yes: the same C `main()` testbench, Verilator, XSim, Modelsim or VCS |
| export to IP catalog / `export_design -flow impl` | no; ofx consumes the Verilog directly, and `ofx build` is the implementation |

## Bambu install

Built from source (no unsigned binaries): `install/bambu.sh`.

| item | value |
|---|---|
| source | https://github.com/ferrandi/PandA-bambu, tag `2026.11` (latest release, 2026-11-04) |
| commit | `cda4db2e724df357f749c0c41b12bdc065462ced` (checked: `git rev-parse HEAD` and the remote tag ref) |
| submodules (pinned by the tag's gitlinks) | ext/abseil/abseil-cpp 9ac7062b, ext/mockturtle/mockturtle 25beb0e2, ext/pugixml 27b68329, ext/buddy 678ac672, ext/gcem 012ae73c (v1.18.0), ext/glaze 2dfb3555, etc/ac_types 684c510a, etc/ac_math d49214e1; and the four benchmark suites examples/CHStone/CHStone 2b7e20ff, examples/MachSuite/MachSuite 4f5b1df1, examples/OpenMP/GAPBS/gapbs 2e324a6e, examples/PolyBench/PolyBenchC 7d31a759 (not built, but CMake refuses a tree with an uninitialised submodule). All twelve are shallow clones (`--depth 1`), as is the main tree (checked: `git submodule status` in `toolchain/bambu/src`) |
| licence | Apache-2.0 with LLVM exceptions (LICENSE, LICENSES/) |
| build | out of tree, CMake Release (Ninja when installed, else Make), `-DPANDA_BUILD_EUCALYPTUS=OFF -DPANDA_ENABLE_WERROR=OFF -DPANDA_SYNC_PARAMETER_METADATA=OFF`, `-j4` (`JOBS=n` to change), nice 10, then `cmake --install`; logs in `toolchain/bambu/{cmake,build,install}.log` |
| disk | 861 MB: `toolchain/bambu/src` 395 MB (97 MB of it `.git`), `build` 363 MB, `install` 103 MB (`du -sm`). The script itself refuses to start, and stops the build, when C: (which holds the WSL disk) has less than 40 GB free; that is this machine's shared guard, not what Bambu needs |
| time | the ninja log has 6131 steps and 133 minutes of job time, about 35 to 40 minutes of wall time at -j4 here; the build ran in more than one invocation (the longest 28.5 minutes), so there is no single start-to-finish figure. Peak memory was not measured |
| front end found | clang-19 19.1.7 (libbambu built with I386_CLANG19; clang-13, Bambu's preferred libbambu compiler, is not in Ubuntu 26.04) |
| local change | none to the sources. The build exports `CCC_OVERRIDE_OPTIONS=+-ffp-eval-method=source`: clang 14+ reports `FLT_EVAL_METHOD` 2 for `-m32` (x87), Bambu's musl libm then takes its long-double branches and `acosh.c` fails (`sqrtl` undeclared). Evaluating at the source type is what clang 13 did and what HLS wants; ofx sets the same when it runs Bambu |
| Ubuntu packages (26.04, Ubuntu's own repositories) | `sudo apt-get install -y cmake ninja-build bison flex libboost-dev zlib1g-dev clang-19 llvm-19 llvm-19-dev libclang-19-dev gcc-multilib g++-multilib` |

Why each package: cmake/ninja-build (Bambu 2026.11 builds with CMake), bison/flex (required by `src/CMakeLists.txt`),
libboost-dev (headers, at least 1.70) and zlib1g-dev (required by the top-level CMakeLists), clang-19, llvm-19,
llvm-19-dev, libclang-19-dev (Bambu's C/C++ front end is a clang plugin; 2026.11 accepts clang below 20),
gcc-multilib/g++-multilib (the 32-bit headers Bambu's I386 compiler targets use). The script checks for `git`,
`cmake`, `bison`, `flex`, `clang-19`, `clang++-19`, `llvm-config-19`, `opt-19` and `llvm-link-19` before it
clones anything. clang-19 and the multilib headers are also needed when Bambu runs (it compiles the kernel and
the testbench with them). Verilator for co-simulation comes from the toolchain's oss-cad-suite. All twelve
packages are installed here (`dpkg-query`, Ubuntu 26.04.1: cmake 4.2.3, ninja-build 1.13.2, bison 3.8.2, flex
2.6.4, libboost-dev 1.90.0, clang/llvm 19.1.7, gcc-multilib 15.2.0).

Steps of `install/bambu.sh`: free-space check, tool check, `git clone --depth 1 --branch 2026.11` into
`toolchain/bambu/src` (skipped when it exists), stop unless `HEAD` is the pinned commit, `git submodule update
--init --depth 1` for the twelve submodules, configure, build with `CCC_OVERRIDE_OPTIONS` exported (the clang-19
note above), install into `toolchain/bambu/install`, print the sizes and `bambu --version`. A rerun on a finished
tree is an incremental no-op build. `ofx` finds the binary at `toolchain/bambu/install/bin/bambu` (or
`OFX_BAMBU`); the release prefix (`install/install.sh`) does not contain Bambu.

Not used: the AppImage `https://release.bambuhls.eu/bambu-2024.10.AppImage` linked from the 2024.10 GitHub release
(no checksum or signature published; its AppImage signature section is empty), and there is no binary for 2026.11.

## Dynamatic (not installed)

Dynamatic (EPFL-LAP, dynamically scheduled, elastic dataflow circuits) has tagged releases on GitHub
(`dynamatic-v2.0.0`, 2024-03) but no binaries. A build compiles its pinned Polygeist/LLVM/MLIR/CIRCT tree from
source: tens of GB of disk for the LLVM build tree and many hours at -j4, with several GB of RAM per link job, plus
Ubuntu packages along the lines of clang, lld, cmake, ninja-build, libboost-dev, graphviz, a MILP solver
(coinor-cbc, or a Gurobi licence for its buffer placement) and a VHDL/Verilog simulator. It was left out here for
disk (C: holds the WSL disk) and memory; it would need a machine or WSL disk with about 100 GB to spare.

## No-change check

Projects without `[[hls]]` take no new code path (`stage.py` calls the hls step only when `ofx.toml` has an `hls`
key; `project.py` and the build commands are unchanged). Checked by building copies of `examples/axi_xbar` and
`examples/vhdl_blinky` with `ofx build --run` before and after the change: `.frames` and `.fasm` are byte-identical
(sha256 below); the `.bit` files differ only in the header, which holds the `.frames` path and the build date and
time.

| example | file | sha256 (before = after) |
|---|---|---|
| axi_xbar | axi_xbar.frames | 1d7697903b93ed528b62f23bad33d671bed9d9131b20e630cd9a8d44bc1988b5 |
| axi_xbar | axi_xbar.fasm | dc6b21bbbcef74b7ea0c64bb586abeea11ed51c495eaeba4eaac230df22356de |
| vhdl_blinky | vhdl_blinky.frames | 83d494c5b819f9981dcf5ed05d260c656fcb8b5495eb4a1a1be59f374290cc60 |
| vhdl_blinky | vhdl_blinky.fasm | 88926bb55f9bd8db41bbed688e1f861bd59333cae0115ee3342ad951d0fb1a79 |

## Checks

Run 2026-11-10 with the built Bambu (`flow/hls_e2e.py`, log `build/hls_e2e.log`: 9 of 9 PASS on the last run).

| check | result |
|---|---|
| `ofx hls --sim --run` on a copy of `examples/hls_isqrt` | PASS, 34 cycles per call at `clock_ns = 7.0` (18 at 10 ns) |
| `ofx build --run` on it (development tree, plain flow) | PASS, bitstream |
| two kernels in one project (`fir` with its tap ROM, `dotprod`), `ofx hls --sim --run` | PASS: fir 10258 cycles per call, dotprod 260 |
| ROM contents: the 16 x 16-bit memory yosys elaborates from the collected `fir_<hash>.v`, against Bambu's `array_<n>.mem` | PASS, identical words |
| second `ofx hls --run` | PASS, both kernels skipped (cached) |
| `ofx build --run` of the two-kernel design to a bitstream | FAIL at first, PASS after the fix below |
| `install/release_regress.sh --stages ofx` (release defaults, prefix `~/ofx-test/prefix-cb2`; the stage now runs `examples/hls_isqrt` through `ofx hls --sim --run` and `ofx build --run`) | FAIL at first (hls_isqrt missed timing), PASS after the fix below |

Found by these checks and fixed:
- Two kernels in one build failed in yosys ("Module `\dotprod__register_AR` ... is not part of the design"): Bambu
  wraps each library module in an include guard (`_register_AR_DEFINED`), ofx prefixed the module names but not
  the guard macros, and macros carry over between the files of one `read_verilog`. The guards get the prefix now.
- `examples/hls_isqrt` at Bambu's 10 ns reached only 90 to 92 MHz on the release flow's calibrated timer (three
  seeds) and the build failed timing; the development tree's uncalibrated timer said 125.5 MHz. The example now
  asks Bambu for 7 ns: 111.5 MHz on the calibrated timer (8 ns gives 103.9 MHz).

## Notes and limits

- Clock margin: Bambu's schedule fills its clock period according to its own device model and leaves nothing for
  our routing. Give the kernel a tighter `clock_ns` than the design clock (about 0.7x, which is also what Vitis HLS
  does by default with its 27 % uncertainty) when the build misses timing inside a kernel.
- yosys warns on Bambu's RTL ("Range select out of bounds", "Wire ... is used but has no driver" on the unused
  upper bits of 64-bit parameter-manager outputs: 66 such lines for `fir`); Vivado synthesis warns on the same
  code. The builds and the co-simulation pass, but the netlist yosys makes is not itself simulated against the C
  testbench (Bambu co-simulates its own copy of the RTL, before ofx joins the files and prefixes the modules).

- Vitis HLS 2025.2 from WSL: csynth stopped with "Dataflow strict check failed" (the dataflow checker exits with an
  error and no message, on kernels without any dataflow); `config_dataflow -strict_mode off` avoids it
  (`HLS_DF_STRICT=off flow/hls_vitis.sh ...`).
- nextpnr's timer is optimistic against Vivado's on the same placement (fir 186 vs 132 MHz, crc32 309 vs 193 MHz):
  the timer and route-delay gap of docs/timing-reports.md, not something HLS-specific. Compare the "Vivado timer"
  column with Vivado's own implementation.
