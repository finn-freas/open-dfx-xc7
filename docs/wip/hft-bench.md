# hft_tick benchmark (wip note)

One more placement / Fmax benchmark next to rv_soc, bram, rv_big, rv_mul. Its shape is a short, wide hot path
(parser -> top of book -> decision / risk -> order encoder) instead of a CPU or a memory. The flow itself gets
nothing design-specific: the bench is registered in its own file and built with the same commands as the others.

## State (2026-11-10 22:06)
- Design + testbenches done, simulation PASS. Committed 5995243.
- nextpnr baseline (cb_all2, 4 ns target, seeds 1-3) done. Exact sources + vref source exported.
- Vivado: all four runs done (3 exact imports + vref), 2026-11-10 22:50. Mean of the three seeds: 110.8 MHz,
  18.05 ns for the 2 cycles, 84.0 % of Vivado placing the same netlist (132.0 MHz, 15.15 ns). Pin-locked exact
  import; the lock-free form (flow/pk_mix.py --tags nfree) was not run for this design.
- set_max_delay check: done, 18 nextpnr runs (section below).
- `vivado/build_rte.tcl` has a new opt-in switch, RTE_NET_DELAYS=0 (skips net_delays.txt; default unchanged).
  On this design the dump took 32 min after 4 min of place + route.

## Files
- `designs/hft/hft_tick/hft_core.v` one channel: header filter, 20-byte messages, per-symbol book / thresholds /
  position in distributed RAM, decision + risk, order encoder with CRC-32, latency counter.
- `designs/hft/hft_tick/hft_tick.v` bench wrapper, pins as designs/qor/* (clk, uart_txd_in, uart_rxd_out, led[3:0]):
  LFSR packet generator, config loader, NCH = 4 channels, outputs folded.
- `designs/hft/hft_tick/arty_a7_35t.xdc` (the one `create_clock -period` line is rewritten per bench period).
- `designs/hft/tb/tb_hft_core.v`, `tb_hft_tick.v`, `designs/hft/run_sim.sh` (Icarus).
- `flow/hft_bench.py` registration (place_bench.py and exact_src.py untouched) + `vref`, `table`, `maxdelay`
  helpers and the set_max_delay variants (cb_all2 + one XDC line each).

## Design facts
- Latency of the hot path = 2 clock cycles: last message byte on rx_data (cycle 0) -> input register (cycle 1:
  four 32-bit compares, decision, book / position write) -> first order byte in the tx_data register (cycle 2).
  Checked on the ports by the testbench and reported by the core's own counter. Everything that does not depend on
  the price (the last 4 message bytes) is precomputed in registers.
- yosys `synth_xilinx -flatten -abc9`, NCH = 4, SYM_W = 6: 5102 LUT, 736 LUT-RAM cells (648 RAM64X1S, 88 RAM64M),
  4678 FF, 459 CARRY4, no BRAM / DSP. After nextpnr packing: 8906 LUT bels (incl. LUT-RAM and route-through),
  4678 FF, 479 CARRY4.
- Simulation: tb_hft_core 1376 messages, 176 orders checked byte for byte (CRC included), 42 risk rejects,
  34 filtered packets, latency 2 cycles on every order; tb_hft_tick 4 channels, 353-388 orders each in 120 k cycles,
  CRC residue correct on all.
- First version had dead book quantities (yosys removed 64 of 162 RAM bits per channel); fixed before any baseline
  by making an add at the best price a trade candidate with the level quantity.

## Baseline (4 ns target, cb_all2)
nextpnr timer: 85.08 / 86.40 / 87.34 MHz (seeds 1-3), 173-198 s per run. Critical path in all three: the decision
cone (price register or book register -> compare carry chain -> 3-4 LUTs -> clock enable of the order registers or
write enable of the position RAM), 2.1-2.6 ns logic and 9.2-9.5 ns routing.

Vivado timer (exact import; vref = Vivado places and routes the same exported netlist, no opt_design):

| design | run | nextpnr timer MHz | Vivado timer MHz | WNS ns | latency ns (pipeline cycles x period) | share of Vivado |
|---|---|---|---|---|---|---|
| hft_tick | cb_all2 s1, exact import | 85.08 | 109.27 | -5.152 | 18.30 | 82.8 % |
| hft_tick | cb_all2 s2, exact import | 86.40 | 110.60 | -5.042 | 18.08 | 83.8 % |
| hft_tick | cb_all2 s3, exact import | 87.34 | 112.64 | -4.878 | 17.76 | 85.3 % |
| hft_tick | Vivado places the same netlist (vref) | - | 132.00 | -3.576 | 15.15 | 100.0 % |

Latency = 2 cycles x the period the Vivado timer allows. 4 ns was the target; neither tool is near it.

- s1 exact import: WNS -5.152 ns at 4 ns -> 109.3 MHz, 18.3 ns for the 2 cycles. Worst path: decision cone to the
  position RAM write enable (logic 2.235, net 6.222, 8 levels). place_cell refused 11 cells (5FF bels, "DFFMUX is not
  routable"); Vivado placed those itself.
- vref: WNS -3.576 ns -> 132.0 MHz, 15.15 ns. Worst path: the same decision cone, ending at the synchronous reset of
  an order register (logic 2.063, net 5.086, 8 levels). place 159 s, route 109 s.
- In both, the 200 worst paths end in order-encoder / counter registers (about 130) and the position RAM
  (write enable about 50, data about 20). The gap is net delay on the same 8 logic levels: 6.2 ns ours, 5.1 ns Vivado.
- This is Vivado on the yosys netlist. Vivado's own synthesis of the RTL was not run (one more Vivado run:
  flow/qor_bench.py --prep + vivado/run_qor.ps1, as for the other designs).

## set_max_delay on a group of paths: what reaches nextpnr
Binary build/nextpnr-build/combo (the cb_all2 one; it has the xdc-timing / xdc2 patches 0013 / 0014, as the release).
Probe: build/hft/p2.xdc through build/hft/probe_xdc.sh; runs: `hft_bench.py ... --variants cb2_hot_t|m|l cb2_crc_t|l`.

Accepted and applied (the log says how many cells each side matched):
- `set_max_delay N -from [get_cells ...] -to [get_cells ...]`, `-from` alone, `-to` alone, `-from/-to [get_pins]`,
  `-from [get_clocks]`, `get_cells -hier`, `-filter {NAME =~ ...}`; `set_multicycle_path -from -to`;
  `set_false_path -from -to`.
- The group gets its own line in every timing report ("Max delay for set_max_delay (line 9) ...: 12.74 ns (FAIL at
  requirement 3.00 ns, slack -9.74 ns)") and leaves the clock's Fmax line.
- It reaches placement: with only the XDC line changed, the placement differs (12973-13937 of 14080 cells on another
  bel than the unconstrained run), and the requirement value matters after placement (table).

NOT applied, each with a warning unless noted:
- Vivado's name of a register in a generate scope, `ch[0].u_core/d_r_reg[0]`: "matches no cell". nextpnr's name is
  `ch[0]/u_core/d_r_reg[0]` (every '.' of the flattened yosys name becomes '/'). A glob that covers the scope,
  `*u_core/d_r_reg[*]`, works in both tools.
- Registers that lost their own net name: `sh_reg` does not exist, yosys kept the alias `price` for those bits.
- `-through [get_nets ...]`: "matches no pin" (only pins are taken for -through).
- `-from [get_ports ...]`: "only clocks, cells and pins are taken".
- `group_path`: "unsupported XDC command".
- `-to` LUT-RAM cells: accepted, then "some of its cells or pins are gone after packing; the rest is applied".
- A second `create_clock` on a register clock pin (a tighter clock for the hot registers only): NO message at all
  and no clock of that name in the log of a 50 s probe. Silent; not followed further.

Does tightening steer the result? Delay of the constrained group, nextpnr timer, ns:

| run | seed | requirement | group after placement | group routed | clock Fmax of the other paths, placed / routed MHz |
|---|---|---|---|---|---|
| cb_all2 (no exception; decision cone = clock critical path) | 1 | - | 9.78 | 11.75 | 102.28 / 85.08 |
| cb_all2 | 2 | - | 9.25 | 11.57 | 108.05 / 86.40 |
| cb_all2 | 3 | - | 9.95 | 11.45 | 100.46 / 87.34 |
| hot (from the 32 price registers per channel) | 1 | 3 | 9.20 | 12.74 | 112.88 / 80.60 |
| hot | 2 | 3 | 10.17 | 12.22 | 105.67 / 81.89 |
| hot | 1 | 8 | 9.18 | 12.67 | 105.57 / 77.27 |
| hot | 2 | 8 | 9.56 | 12.38 | 101.82 / 79.87 |
| hot | 1 | 20 | 9.74 | 12.56 | 110.17 / 86.00 |
| hot | 2 | 20 | 9.24 | 12.45 | 113.56 / 89.21 |
| crc (from the CRC register, not critical) | 1 | 1.5 | 4.56 | 7.91 | 99.99 / 79.48 |
| crc | 2 | 1.5 | 5.95 | 8.61 | 99.99 / 80.83 |
| crc | 3 | 1.5 | 5.52 | 8.44 | 105.34 / 81.49 |
| crc | 1 | 20 | 5.24 | 8.70 | 99.88 / 83.56 |
| crc | 2 | 20 | 6.96 | 8.91 | 103.91 / 83.02 |
| crc | 3 | 20 | 5.57 | 8.68 | 101.63 / 83.55 |

Reading:
- No gain on the hot path. Tight (3), middle (8) and loose (20) all route to 12.2-12.7 ns; the unconstrained runs
  have the same cone at 11.5-11.8 ns. The six exception runs are all slower on the group than the three plain runs.
- The decision cone is already the critical path of the only clock, so the timing-driven placer already gives it
  full weight; an exception cannot add priority. The price registers are also only half of the cone's start points:
  the book and threshold registers feed the same compares, stay in the clock group and become its critical path
  (80-82 MHz in the tight runs).
- A group that is not critical (crc) does move with its requirement, in 3 of 3 seeds: routed 7.91 / 8.61 / 8.44 ns
  at 1.5 ns against 8.70 / 8.91 / 8.68 ns at 20 ns (mean -5 %); after placement mean 5.34 against 5.92 ns (-10 %).
  The rest of the design pays about 3 % (79.5-81.5 against 83.0-83.6 MHz).
- In every run routing adds 2-3.5 ns to the placement-time estimate, and routing is about 80 % of the path delay.
  Vivado's router on our s1 placement: 9.15 ns for what our router leaves at 11.75 ns (different timers).

Gaps, not implemented here:
1. Generate-scope names differ from Vivado's ('.' -> '/'), so a Vivado XDC written with full names silently
   loses its exception (a warning in the log, no error).
2. No way to give the critical path of the main clock more weight than "critical": criticality is relative to the
   worst path, the period only enters pass / fail (`--tmg-crit-target` exists as an option, not tried here).
3. `-through` nets, `-from` ports, `group_path`, and a second clock on register pins are not applied.
4. An exception on half of the critical cone made that group slower in 6 of 6 runs here (12.2-12.7 against
   11.5-11.8 ns). Not explained. Next step would be the same pair on a design that meets its clock.
5. Whether the router uses the exception's requirement was not checked separately; only routed totals were compared.

## Resume commands
```bash
cd ~/open-dfx-xc7
bash designs/hft/run_sim.sh                                   # must end with two PASS lines
python3 flow/hft_bench.py --designs hft_tick --periods 4 --variants cb_all2 --seeds 1 2 3 --run
python3 flow/hft_bench.py exact hft_tick cb_all2 1 --period 4 --run     # also seeds 2, 3
python3 flow/hft_bench.py vref hft_tick cb_all2 1 --period 4
bash build/hft/run_viv2.sh        # or, by hand:
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
export WSLENV="${WSLENV:+$WSLENV:}RTE_NET_DELAYS"
SRC=$W/designs/exact RTE_OUT=$W/build/exact RTE_ROUTE_DUMP=0 RTE_ANY_SLOT=1 RTE_NET_DELAYS=0 \
  bash flow/rte_dump_vivado.sh --run hft_tick_p4_vref_exact hft_tick_p4_cb_all2_s2_exact hft_tick_p4_cb_all2_s3_exact
python3 flow/hft_bench.py table --period 4 --variants cb_all2 --seeds 1 2 3
python3 flow/hft_bench.py --designs hft_tick --periods 4 --variants cb2_hot_t cb2_hot_m cb2_hot_l --seeds 1 2 --run
python3 flow/hft_bench.py maxdelay --period 4 --seeds 1 2 3
```
A name left in build/exact/claims/ blocks a rerun of that Vivado name; remove it if a run was stopped.
(build/hft/ holds the helper scripts and logs of this session; build/ is not committed.)
