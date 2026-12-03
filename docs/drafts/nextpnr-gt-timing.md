# nextpnr draft: GT timing arcs (`-o gt-timing`) and I/O logic arcs (`-o io-timing`)

Opt-in draft on the release head (9c382b6e, patches 0001-0039); not in `install/patches`. Patch:
`docs/drafts/nextpnr-gt-timing.patch` (hardblock_timing.cc, xilinx.cc, xilinx.h, CMakeLists.txt,
gen/gt_timing.py, gen/io_timing.py, plus the generated gt_timing.inc and io_timing.inc; +822 / -5). The second
option, `-o io-timing` (ISERDESE2, OSERDESE2, IDELAYE2, IDDR, ODDR), is described in
docs/low-latency-roadmap.md section 4.4; this page is about the GT part. Worktree `build/src/nextpnr-gtt`, build
`build/nextpnr-build/gtt` (`build/nextpnr-build/gtt_build.sh`).

## What it does

Without it every GTPE2_CHANNEL / GTPE2_COMMON pin is TMG_IGNORE: the fabric register that feeds TXDATA and the one
that takes RXDATA have no timed path to or from the GT. With `-o gt-timing`, hardblock_timing.cc (the DSP48E1 / ICAPE2
mechanism of patch 0015) also covers the two GT cells:

- a data input with a setup arc is a register input against its own clock pin (TXUSRCLK2, RXUSRCLK2, DRPCLK,
  TXPHDLYTSTCLK), with setup and hold;
- a data output with a clock-to-out arc is a register output of that clock pin;
- only pins that have a net, against clock pins that have a net; the asynchronous pins (resets, phase alignment
  controls and flags) have no arcs and stay untimed, as in Vivado.

Pins are matched by their own name (TXDATA0), not as a bus: RXUSRCLK2 would otherwise fold into RXUSRCLK.

## Where the numbers come from

prjxray-db has no SDF for the GT tiles. `gen/gt_timing.py` reads timing-arc dumps that Vivado 2025.2 writes for its
own cell library (`vivado/build_gt_timing.tcl`: `get_timing_arcs` on the GT cells, every property; this is Vivado's
reported output, nothing is taken from its files). Vivado disables, and gives no values for, the arcs of pins tied
to constants, so a normal design shows few of them (gtp_1000x_ll: 23 of 295). `flow/gt_timing_specimen.py` writes a
specimen in which each of the 413 data input bits has its own flip-flop and each of the 213 output bits is captured,
all on one BUFG clock: all 463 arcs of that dump are live.

Table (`gt_timing.inc`, 461 rows): GTPE2_CHANNEL 136 setup + 136 hold + 120 clock-to-out, GTPE2_COMMON 26 + 26 + 17.
Slow-corner maximum / fast-corner minimum, xc7a35t speed grade -1:

| clock pin | setup (ns, slow max) | clock-to-out (ns, slow max) |
|---|---|---|
| TXUSRCLK2 (82 input bits, 6 outputs) | 0.645 to 0.899 | 1.033 to 1.293 |
| RXUSRCLK2 (25 inputs, 82 outputs) | 0.378 to 0.899 | 0.963 to 1.181 |
| DRPCLK (27 inputs, 17 outputs) | 0.403 to 0.578 | 0.888 to 1.657 |
| TXPHDLYTSTCLK (2 inputs) | 0.925 to 1.102 | - |

Rows from several dumps are merged to the widest range (TXDATA12 setup is 0.897 in gtp_lbm's dump). Limits: one
speed grade and one device; whether an arc depends on GT attributes was not studied; USRCLK (as opposed to USRCLK2)
has no arcs in Vivado's library either.

## Evidence (build/lowlat/np/<design>_<tag>/, chipdb-rcal-a6pd, seed 1)

| design | clock | option off | `-o gt-timing` | critical path with the option |
|---|---|---|---|---|
| gtp_1000x_ll | rxusrclk (16 ns) | 353.98 MHz | 166.69 MHz | u_ch.RXDATA1 clock-to-out 1.127 -> 1.484 route -> LUTs -> err flip-flop, 5.999 ns |
| gtp_1000x_ll | txusrclk (16 ns) | 171.73 MHz | 174.98 MHz | fabric only (TXDATA is constant in this design) |
| gtp_lbm | usrclk (8 ns) | 299.13 MHz | 166.89 MHz | u_ch.RXDATA0 clock-to-out 1.127 -> 1.593 route -> checker, 5.992 ns |

- gtp_1000x_ll: `gt-timing: 139 pin(s) timed on 1 GTPE2 cell(s)`. gtp_lbm: the detailed report has 17 timed
  endpoints at the GT (TXDATA0..15, TXCHARISK0) where it had none.
- Cell arcs against Vivado's report of the same pins: RXDATA clock-to-out 1.127 = `Prop_gtpe2_channel_RXUSRCLK2_RXDATA`
  1.127; TXDATA[12] setup 0.897 = `Setup_gtpe2_channel_TXUSRCLK2_TXDATA[12]` 0.897.
- Option off against the unpatched base binary: FASM identical on gtp_1000x_ll and gtp_lbm (build/lowlat/np/*_base vs *_off2).

## Slack on one placement in both timers (2026-11-10 22:25)

`flow/gt_xtime.py` stages our synthesized netlist with the placement of the `-o gt-timing` build
(`build/lowlat/np/<design>_on2`), mode `xtime` of `vivado/build_gt_timing.tcl` routes and times it in Vivado 2025.2
with clocks on the GT output pins (all 75 / 59 cells taken at our BELs, none missed), and
`flow/gt_timing_compare.py` puts the paths side by side (`build/lowlat/cmp_xt_<design>.txt`).

Worst boundary path of each design, nextpnr's own timer against Vivado's:

| design, path | nextpnr datapath / slack | Vivado datapath / slack | slack ours - Vivado |
|---|---|---|---|
| gtp_1000x_ll, RXUSRCLK2 -> err flip-flop CE (16 ns) | 5.830 / 10.001 | 4.764 / 10.725 | -0.72 ns |
| gtp_lbm, RXUSRCLK2 -> err flip-flop CE (8 ns) | 5.823 / 2.008 | 4.659 / 2.816 | -0.81 ns |

Both worst paths are the same endpoint in both timers, and nextpnr is the pessimistic one. The GT cell arcs are
equal (clock-to-out 1.127 ns in both); the difference is fabric: Vivado re-routes the nets and picks its own LUT
input pins (net 3.03 / 2.66 ns), and its slack carries skew -0.27 / -0.29 ns and 0.035 ns uncertainty that the
zero-skew figure above does not.

Every boundary endpoint (ours from nextpnr's SDF of the same build: cell arcs plus routed net delays, zero skew;
the SDF leaves out the LUT-pin and route terms the timer adds, so it reads 0.14 / 0.84 ns shorter than the timer on
the two worst paths above):

| design | direction | endpoints | datapath ours - Vivado (mean, range) | slack ours - Vivado (mean, range) |
|---|---|---|---|---|
| gtp_lbm | fabric -> GT (TXDATA0..15, TXCHARISK0) | 17 | +0.109 ns, -0.403 .. +0.442 | -0.346 ns, -0.704 .. +0.215 |
| gtp_lbm | GT -> fabric | 2 | +0.064 ns, -0.201 .. +0.328 | +0.439 ns, +0.028 .. +0.850 |
| gtp_1000x_ll | GT -> fabric | 4 | +0.393 ns, +0.043 .. +0.929 | +0.067 ns, -0.587 .. +0.800 |

No endpoint is in one tool only. On the TX side Vivado's slack has +0.222 ns of skew in its favour, which is most
of the -0.35 ns mean. The per-path spread (about +-0.8 ns) is the size of the routing difference between the two
routers on single nets of 0.5 to 1.4 ns; it is not a GT arc effect.

Reading for adoption: with the option the GT boundary is timed with Vivado's own cell numbers, the worst path is the
same path in both tools, and nextpnr's figure for it is conservative by 0.7 to 0.8 ns. Nothing here argues against
shipping it as an opt-in next to `hardblock-timing`; making it a default needs the same check on more than two
designs and one device.

Vivado's own build of the same RTL (different placement, indicative only):

| path | Vivado's build | our build |
|---|---|---|
| gtp_1000x_ll RXUSRCLK2 -> err flip-flop (worst) | datapath 4.412 ns (logic 1.375, net 3.037), slack 11.099 at 16 ns | path 5.999 ns incl. setup, slack 10.0 |
| gtp_lbm RXUSRCLK2 -> err flip-flop (worst) | datapath 4.059 ns, slack 3.605 at 8 ns | path 5.992 ns incl. setup, slack 2.0 |
| gtp_lbm txword flip-flop -> TXDATA[12] | datapath 1.216 ns (net 0.797), setup 0.897, slack 6.074 | timed endpoint, setup 0.897 |
