# open-dfx-xc7

> **This is still a work in progress!** It hasn't run on a real board yet - everything is only checked on my
> computer for now. Stuff will change. Boards are expensive :/

You know how Vivado lets you swap out one piece of your FPGA design while the rest keeps running? (they call it
DFX) I wanted to do that without Vivado. So this is that, made out of the open-source tools: Yosys, nextpnr and
Project X-Ray.


-- made for the Digilent Arty A7-35T (XC7A35T-CSG324-1)

-- the demo is a little RISC-V computer (PicoRV32) that swaps out its own custom-instruction hardware while it's
  running (over UART, or from the SPI flash)
  
-- the partial bitstreams get compared against the ones Vivado makes

-- no vendor IDE anywhere in the flow (my proudest accomplishment)!

`PROGRESS.md` has where things are at right now.

To try it you have to build the tools first. It takes a while, but you don't need root (just `git`, `curl`, `tar`
and `gzip`). The tools go in `~/.local/ofx` and the downloads and build files in `~/.cache/ofx`:

```bash
bash install/install.sh --run
source ~/.local/ofx/env.sh
bash install/link_repo.sh --run      # points this checkout at the tools you just built
```

After that it works pretty much like a Vivado project. You write one project file (`ofx.toml`) with your top
module, sources, XDC, board, clocks and the parts you want to swap, and then it's just one command:

```
bin/ofx new arty-a7-35t myproj [--dfx]   # skeleton project (board presets in boards/)
bin/ofx build --run                       # synth -> place and route -> bitstream
bin/ofx report / bin/ofx timing           # utilisation and Fmax
bin/ofx drc / bin/ofx power               # DRC and a power estimate, laid out like Vivado's reports
bin/ofx ip clk|fifo|bram|gt               # little IP generators (clocking, FIFO, block memory, GTP)
bin/ofx debug insert / capture            # my version of an ILA (LiteScope on MARK_DEBUG nets, over JTAG)
bin/ofx program [--flash]                 # openFPGALoader (dry run unless --run)
bin/ofx dfx build --run                   # native DFX flow, pr_check, partials with safety records
bin/ofx dfx verify --run                  # DRC, pr_check, records, byteman, region2v
bin/ofx dfx load <partial> [--via jtag]   # ICAP UART loader or openFPGALoader --partial (dry run unless --run)
```

Most of these don't build or program anything until you add `--run`. The bigger Arty (A7-100T, xc7a100t) builds
too, but you have to install with `--devices "xc7a50t xc7a100t"` for it, and that one is also only checked on my
computer so far. There are presets for more boards now (other Artys, Basys 3, Cmod, Nexys, a few Zynq ones;
`bin/ofx boards` lists them), same deal: install the chipdb for the part with `--devices`, and none of them have
been on real hardware either. Everything `ofx` can do is in `docs/ofx.md`.

`ofx build` has a bunch of defaults on top of the plain open flow, each one measured (the "Release defaults" table in
`docs/ofx.md` has the numbers and which timer they're from): DSP pipelining and a depth-aware LUT mapping in yosys
(where another mapping looks faster it places and routes both and keeps the faster one), the static placer with
timing I fitted against Vivado, a few critical-path passes, a routing bundle that routes on computed timing, a hold
fix, and up to two more runs when the first one misses timing: usually one on a netlist with some resets folded into
the logic and one with timing-driven placement, or a plain second or third seed where one of those doesn't apply. The
fastest run is kept. Most of that only applies on the xc7a35t / xc7a50t die for now, and with all of it off you get the
plain flow.

The install gets a bunch of stuff: nextpnr (openXC7, with my patches on top), the Project X-Ray tools and
database, the chipdbs, byteman, openFPGALoader with `--partial`, and a pinned yosys (oss-cad-suite) with my
plugins, all from pinned versions. If it breaks,
look at `docs/install.md`. The tools themselves aren't in the repo (`toolchain/`, `build/` and `upstream/` are
git-ignored), and `docs/buildenv.md` has the exact versions.

Here's what's in the repo:

-- `PROGRESS.md`: where things are at and what I've actually verified

-- `docs/dfx-vs-vivado.md`: Vivado DFX feature by feature: what this can do, what it can't yet, and the proof

-- `docs/hardware-test-plan.md`: the plan for the first time it goes on the board, step by step, with what I expect
  to see and when to stop

-- `docs/phase*.md`: the details, one file per phase

-- `docs/drafts/`: my patches for nextpnr, openFPGALoader, prjxray-db and yosys. `docs/drafts/README.md` lists
  them. A few fixes have gone upstream as their own pull requests (as of 2026-12-20): Yosys #6683 and nextpnr #2007
  and #2021 are merged, Yosys #6697 and nextpnr #2022 and #2023 are open

-- `flow/`: the actual tools. `build_pr_native.py` is the normal flow (it needs the patched nextpnr), `build_pr.py`
  works with stock nextpnr, `partial.py` writes the partials, and `full_check.sh` / `full_check_native.sh` run all
  the checks

-- `bin/ofx` and `ofx/`: the project command from above and the code behind it

-- `boards/`: the board presets

-- `examples/`: small `ofx` projects (blinkies and DFX for the different boards, the debug core, VHDL, a GTP one)

-- `install/`: the installer, and the patches it puts on top of the pinned tools

-- `designs/`: test designs, plus the ones I build in Vivado to compare against

-- `vivado/`: the Tcl and PowerShell that build those Vivado bitstreams
