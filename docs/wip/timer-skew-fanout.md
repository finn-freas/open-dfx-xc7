# WIP: clock skew, fanout / load and xMUX exits in our timer (tsf agent, 2026-11-11)

## VERDICT (keep current; 2026-11-11 13:40)
- NOT ADOPTED for builds. The combined model (clock table + fanout table + in-slice D term + xMUX chipdb) moves
  Fmax by -0.34 % (sd 3.6, t -0.37, n 15) against cal2 alone (c2_all2) under Vivado's exact import; design means
  rv_soc -0.1, bram +1.9, rv_big -1.3, rv_mul +2.0, hft_tick -4.3 % (hft_tick below on all three seeds). Accuracy
  improved; Fmax did not move. Nothing installed; draft patch and generator inputs stay drafts.
- Accuracy on identical routes (the shipped draft binary's own arcs): clean worst paths TRAIN MAE 202 -> 138 ps,
  HELD (9 imports never used in a fit) MAE 166 -> 150 ps, mean -30 -> -11; per sink HELD sd 90 -> 80. The +-100 ps
  worst-10 target is met on bram s1 (+35) only; bram s2 -146, rv_soc s1 -226, rv_big s1 -219 (cal2: +92, -58,
  -296, -404).
- Clock skew: measured and modelled. Vivado's setup skew on this die is -68 ps on average (sd 58) over 23311
  distinct paths; nextpnr had 0. A per-register arrival table (clock region, site kind, distance from the HROW
  column and the HCLK row) plus a constant 44 ps setup derating brings the per-path skew error from MAE 71.5 to
  23.0 ps on held-out seeds (2-3). Draft: `-o clock-tree=table` (docs/drafts/nextpnr-timer-skew-fanout.patch).
- Fanout: real, and it is a load effect seen per sink against get_net_delays (ours - Vivado +50 ps at fanout 1 to
  -60..-90 ps above fanout 32). Per-branch (taps on the sink's own path) fits best per sink, a per-net table by
  driver kind is nearly as good and is known before routing; per-load linear is worse; the bounding-box term adds
  nothing. On PATHS no anchoring of the fanout term is consistently better than none (see "What the paths say").
  Draft: `-o fanout-delay=on` (per-net table, sink-mean centred).
- xMUX exits (per exit-type site pip classes, chipdb build/xmx/chipdb-xmx): with skew and the in-slice D endpoint
  term in the model they no longer worsen bram on balance (bram mean |worst-10 error| over 5 imports 75 -> 75 ps),
  kept in the combined model.
- New term found on the way: in-slice LUT / carry -> FF D. Vivado's (site net + setup) is -37 (O6), -83 (O5),
  -93 (carry O) ps against our +21: we were 58 / 104 / 114 ps pessimistic at those endpoints. This pessimism had
  been hiding the missing skew on bram. Draft: `-o ff-d-site-delay=-58,-104,-114`.
- Accuracy target (+-100 ps on the worst-10 clean paths of rv_soc s1, rv_big s1, bram s1 / s2) is NOT met by the
  shipped combined model on rv_soc s1 / rv_big s1 (-340 / -257 ps); met on bram (+35 / -146 borderline). See the
  table; the remaining rv_soc / rv_mul optimism is on CE / SR endpoints fed by high-fanout nets and on xMUX-heavy
  LUT chains, and the per-sink and per-path frames disagree on how to anchor the fanout term.

## Recovery of the xmx agent's work (crash 08:15)
- Tools in build/xmx run (hops.py, pathdec.py, sinks.py, fit.py, evalx.py, ftx.py, mkinputs.py, gen.sh, chain.sh,
  vq.sh, rep_tmr.sh, rep_all.sh); no file truncated (all non-empty, no NUL bytes).
- Truncated replays (no done.json) rerun 10:40: c2cal hft_tick s2, rv_mul s3, rv_soc s2; xmx bram cb2_cdi s2,
  rv_mul ua_dxy s2. All reproduce placement and routing; Fmax = original for the c2cal ones.
- No-op chipdb: build/xmx/chipdb-noop (generator copy build/xmx/src + installed tuned inputs) sha256 59914138...
  = build/tmr/chipdb-cal2 (verified; the bin was then deleted, DELETED.txt). xmx chipdb build/xmx/chipdb-xmx sha256
  a0fbf97b... (= cal2 inputs + SITE_OUTMUX_{O6 [20,61], O5 [20,62], 5Q [20,53], XOR [20,41]}).
- build/vivwd/heavy.lock: already removed by the release-finishing agent (10:28). The xmx chain/vq for xmx_all2
  (started 08:10-08:13) had produced nothing; not restarted (the combined model below replaces it).

## xMUX findings (the xmx agent's, written down here)
- A 6LUT / 5LUT / x5FF / carry output leaving the slice through the xMUX pin: cal2 charges 166 ps on the way out,
  Vivado about 190-210: residual 20-40 ps per exit (per sink against get_net_delays, exit type controlled for
  fanout, sink pin and run: O6 +41, O5 +42, 5Q +33, XOR +21 ps over SITE_NULL 20; CY / F7 / F8: no data).
- Generator change: slice_outmux_class() gives the xOUTMUX site pips a class by input (docs/drafts/timer-tsf/
  xilinx_gen-outmux.patch, applies on the release tree; a no-op without the classes: sha 59914138 reproduced).
  Inputs: docs/drafts/timer-tsf/cell-timing-tuned-xc7a50t.json (installed tuned + the four classes).
- Alone, per path: rv_soc -336 -> -225, rv_big -151 -> -63, rv_mul -291 -> -149 (clean paths, all), but bram
  +59 -> +92 / +37 -> +63 worse.
- Caution (trap 3 of timer-accuracy.md): Vivado's printed path moves the xMUX exit cost from the net into the next
  cell (a LUT reads 0.30-0.36 instead of 0.124); compare against get_net_delays per sink, never against report
  lines. In the get_net_delays frame the LUT hop is 124 ps whatever the exit (build/xmx/hops_all.txt).

## Clock skew
### How nextpnr-himbaechel xilinx times the clock today
- chipdb: the global clock path (BUFG, spine, HROW, HCLK, leaf) has prjxray's flat delays: every sink of a BUFG
  net reads the same routed delay (896 ps on this chipdb; Vivado 1.53-1.83 ns late, rise).
- Timer: router2 and the final report run with with_clock_skew = true (launch adds the clock pin's routed delay,
  capture adds it to the required time), so skew would be computed if the clock delays differed. The placers'
  analysers only do so with the setting timing/clockSkew, which clock_tree.cc sets for a die with measured rates
  (only xc7vx485t; a50t: "no clock delays measured").
- Arc delays are one scalar (Context::getNetinfoRouteDelay returns the max; TimingAnalyser stores DelayPair(d)),
  so launch-late / capture-early (Vivado's OCV pair) cannot be carried per pin, and there is no CPR. Hence a
  single arrival per register plus a constant.
### Vivado's per-register clock arrival (no new Vivado runs)
- Source: the detailed setup paths of 1185 exact imports and the full imports (paths_noicap.rpt +
  paths_setup.rpt, `build/tsf/clkrep.py`, build/tsf/clk_all.json): per path SCD, DCD, CPR, the launch clock net
  (late) and capture clock net (early), sites. 35475 paths, 23311 distinct.
- Pre-BUFG part (IBUF, net, BUFG): late - early = 180 ps, sd 1, recovered entirely by CPR.
- Clock net: skew = E(capture) - L(launch) + cn, cn = CPR share inside the clock net: same column 88, same side of
  the HROW 81, other side same row 8, other region row 2 ps.
- By type (Vivado's mean skew): slice -> slice -46, BRAM -> slice -84, DSP -> slice -153, BRAM -> BRAM -196 ps;
  hft_tick slice -> slice -126.
- get_net_delays SLOW_MAX of a clock pin is NOT the late rise arrival (it reads ~130 ps more for slices: max of
  rise / fall); do not use net_delays.txt for clock arrivals.
- Position (late rise arrival, fit on seed-1 paths, residual sd 11 ps): region row Y2 (top) +170..+190 ps over
  Y0 / Y1; X1 +13..+18 over X0; block RAM clock pin +37, DSP +84 over a slice; 0.87 ps per tile column from the
  HROW; 0.9 ps per row from the HCLK row. SLICEM vs SLICEL: 2 ps (the +40 ps per SLICEM column seen in
  get_net_delays is the fall edge).
### Models of the setup skew, ours - Vivado per path (train = seed-1 imports, test = seeds 2-3; `build/tsf/clkmodel.py fit`)
| model | test mean | sd | MAE |
|---|---|---|---|
| nextpnr today (0) | +69.1 | 58.4 | 71.5 |
| constant only (68) | +1.1 | 58.4 | 40.7 |
| anchor distance only (|dy| from HCLK row, |dx| from HROW; coordinator's cheap variant), const 70 | +1.9 | 51.7 | 35.4 |
| + site kind (slice / BRAM / DSP), const 42 | +4.4 | 50.7 | 29.8 |
| + clock region, const 44 (CHOSEN: one arrival T(site), constant on setup) | +1.4 | 34.4 | 23.5 |
| + column segment | +1.4 | 32.4 | 23.0 |
| launch late, capture early + 81 (needs min / max per arc) | +11.7 | 29.5 | 19.5 |
| early / late + CPR by relation (needs path-based CPR) | +1.3 | 14.6 | 9.9 |
### Implementation (draft)
`-o clock-tree=table` in clock_tree.cc: xc7a50t die only; insertion = T(site) - T(slice next to the HROW in X0Y1),
the constant 44 ps as a setup-only clock term (new setting timing/setupClockDerate, read in clock_uncertainty
of common/kernel/timing.cc without interning: hold untouched). It switches on timing/clockSkew, so the static
placer's / sa-refine's analysers, the router and the report all see the arrivals (as the xc7vx485t rates do).
Not done: real clock-wire delays in the chipdb. The router and report would compute positional skew by
themselves, but the placers would not see it without the same clock_tree.cc hook, and a chipdb cannot carry the
derating constant either; so the table is the cheaper sound form.

## Fanout / load
Data: 36001 training sinks (seed 1: rv_soc cb2_cdi fimp1, bram cb2_cdi fimp1, rv_big cb2_cdi fimpa1, rv_mul
cb2_cdi fimp1, rv_mul ua_dxy pcrfimp1), 12325 test sinks (seed 2: bram cb2_cdi fimp1, rv_mul ua_dxy pcrfimp1); every
sink verified ours (verify_pins OURS), site-only and clock arcs excluded; ours = cal2 replay arc; base terms
always in the fit: driver exit type + sink pin class (`build/tsf/load2.py`, rows build/tsf/load2_rows.json).
cal2 as is, test: mean -7, sd 103, MAE 70; by fanout +50 (1) +37 (2) +43 (3-4) -2 (5-8) -17 (9-16) -52 (17-32)
-87 (33-64) -63 (65+) for slice drivers; block RAM outputs +19 (1), -6 (3-4), -16 (5-8).
| form (coordinator's list) | params | test sd | test MAE | fanout > 16 mean / MAE |
|---|---|---|---|---|
| none | 22 | 100.2 | 66.3 | -66.8 / 89.3 |
| fanout table, one for all drivers | 29 | 89.5 | 52.8 | -24.8 / 76.7 |
| fanout table per driver kind (slice / carry / BRAM / DSP), bins 1,2,3-4,5-8,9-16,17-32,33-64,65+ | 37 | 89.4 | 52.4 | -25.0 / 76.8 |
| per-load linear (fanout) per kind | 26 | 96.1 | 58.6 | -50.2 / 83.6 |
| log2(fanout) per kind | 26 | 90.3 | 52.8 | -30.8 / 76.6 |
| net size (unique pips, driver load) per kind | 26 | 90.4 | 55.8 | -43.2 / 78.0 |
| per-branch: taps on the sink's own path (one slope, -10.7 ps / tap) | 23 | 86.6 | 49.9 | -33.5 / 68.5 |
| table + taps | 38 | 86.2 | 49.1 | -24.2 / 69.5 |
| table + bounding-box half-perimeter (fanout >= 9) | 40 | 89.5 | 52.3 | -25.2 / 76.8 |
Leave-one-design-out (MAE): rv_soc none 66.2, table 53.7, log 51.7, taps 50.3; rv_big none 67.4, table 56.8,
log 56.5, taps 51.3. Within a net (net fixed effects), error vs taps slopes -8.9 ps / tap, vs path length -1.7:
so the load acts per branch on the sink's path (Elmore-like), not as one driver-load term per net; the per-net
table captures most of it because taps grow with fanout. Bounding box: no gain.
Block RAM outputs (coordinator's question, bram loses 5.5 % to detours on RAM output nets): per sink, our timer
prices RAM output nets within -6..-16 ps of Vivado at fanout 3-8 (n 1208, test) and +19 at fanout 1; after a
per-design leave-out the BRAM table does not transfer (rv_soc's RAM outputs end -57 ps with it). So our timer
does not misprice RAM output nets by much; the detour loss is a router matter (docs/wip/router-reroute-adopt.md).
### What the paths say (identical routes, worst clean paths at the endpoint; `build/tsf/evalsets.sh`)
TRAIN = the five imports above (their sinks were fitted; paths were not), HELD = nine other imports never used in
any fit (cal2 replays tag c2x of: rv_soc / bram / rv_big / rv_mul cb2_cdi s3, bram ua_dxy s1, bram cr_crp s1,
rv_soc / rv_big sk_crp s1, rv_mul cm_crp s1). w10 = mean of the 10 worst clean paths (rv_soc s1 / bram s1 /
bram s2 / rv_big s1); MAE over all clean paths of the 200 worst; T = clock table; dsite = in-slice D term.
| model | TRAIN w10 rv_soc / bram1 / bram2 / rv_big | TRAIN MAE (mean) | HELD MAE (mean) |
|---|---|---|---|
| cal2 (release) | -296 / +92 / -58 / -404 | 202 (-96) | 166 (-30) |
| T | -211 / +175 / +12 / -328 | 208 (-28) | 184 (+40) |
| T + dsite | -292 / +61 / -102 / -359 | 183 (-103) | 154 (-26) |
| T + xMUX + dsite | -127 / +102 / -61 / -194 | 154 (-38) | 154 (+22) |
| T + full per-sink refit (exit, sink, fanout table) + xMUX + dsite | -271 / +70 / -122 / -224 | 155 (-101) | 138 (-44) |
| same with taps instead of the table | -238 / +56 / -117 / -195 | 142 (-89) | 119 (-38) |
| T + table centred on the sink mean + xMUX + dsite (= THE DRAFT) | -340 / +35 / -146 / -257 | 155 (-117) | 143 (-58) |
| T + table relative to fanout 1 (no centring) + xMUX + dsite | +65 / +140 / -37 / +131 | 154 (+96) | 220 (+171) |
| T + table centred per net + xMUX + dsite | -35 / +137 / -44 / +78 | 134 (+67) | 196 (+139) |
Reading: skew + dsite + xMUX make every set better than cal2 (HELD MAE 166 -> 154, bram fixed). The fanout term
lowers per-sink error in every form, but at path level the result depends entirely on where the table is
anchored: the per-sink fit says low-fanout arcs are 50-70 ps too slow, the TRAIN paths say they are not (anchoring
at fanout 1 or per net helps TRAIN, hurts HELD). No form meets +-100 on rv_soc s1 / rv_big s1 AND keeps HELD at
or below 154. Code check: the draft binary replays the TRAIN imports at rv_soc 106.8, bram 139.4 / 142.1, rv_big
101.8 MHz; the offline model said 108.2, 139.3 / 142.1, 102.9 (BRAM exact, the CPUs within 1.3 %: LUT RAM sites
are approximated offline).
Per sink (TRAIN imports, site-only excluded): cal2 mean -4 sd 137 -> draft +5 sd 129; HELD sinks -6 / 90 -> +8 / 79.
### The draft binary itself (arcs from its own replays, tag tsfall = build/tsf/replay/tsfall; skew added offline
with the same table because the Python STA has no clock arcs)
| set | cal2: clean paths mean / MAE | draft: mean / MAE | w10 rv_soc s1 / bram s1 / bram s2 / rv_big s1 |
|---|---|---|---|
| TRAIN (4 imports, rv_mul apart) | -96 / 202 (5 imports) | -84 / 138 | cal2 -296 / +92 / -58 / -404 -> draft -226 / +35 / -146 / -219 |
| HELD (9 imports) | -30 / 166 | -11 / 150 | rv_soc s3 -127, bram s3 -179, rv_big s3 +29, bram ua_dxy s1 -40, bram crp s1 -281, rv_soc crp s1 +81, rv_big crp s1 -30 |
| rv_mul cb2_cdi s1 (upper bound) | -291 | -221 | -273 |
Per sink, draft binary: TRAIN mean +10 sd 144 (cal2 -4 / 137, here site-only arcs included), HELD +12 / 80 (cal2 -6 / 90).
nextpnr's own Fmax on the same routes, draft vs Vivado's faithful import: rv_soc s1 106.8 / 104.0, bram s1 139.4 /
139.9, bram s2 142.1 / 140.3, rv_big s1 101.8 / 100.3 (cal2: 108.0, 138.9, 139.6, 102.6). Hold: 0 hold
violations reported by nextpnr on every replay and build, before and after.

## Build quality (exact import, Vivado's timer, against c2_all2 on the seed)
Variant tsfb_all2 = cb_all2's arguments on build/nextpnr-build/tsf (release 0001-0045 + the draft patch) with
chipdb build/xmx/chipdb-xmx and `-o clock-tree=table -o fanout-delay=on -o ff-d-site-delay=-58,-104,-114`
(build/tsf/tsf_bench.py). (tsf_all2 = a first build in which carry-chain CO3 -> CIN arcs got the fanout term:
discarded before any export.) Neutrality: tsf_noop (options off, cal2 chipdb) FASM = c2_all2 on rv_soc s1 and
rv_mul s1 (first binary); final binary tsfb_noop FASM = c2_all2 on rv_soc s1 and bram s1 (comment lines excluded).
`python3 flow/cal2_cmp.py tsfb_all2 --ctl c2_all2` (all 15 imports rc 0, finished 12:22-13:35):
| design | c2_all2 MHz s1 / s2 / s3 | tsfb_all2 MHz s1 / s2 / s3 | % s1 / s2 / s3 | design mean |
|---|---|---|---|---|
| rv_soc | 131.84 / 125.99 / 129.42 | 124.55 / 132.77 / 129.10 | -5.5 / +5.4 / -0.2 | -0.1 |
| bram | 147.30 / 148.46 / 147.71 | 148.41 / 150.69 / 152.86 | +0.8 / +1.5 / +3.5 | +1.9 |
| rv_big | 102.69 / 101.86 / 98.84 | 99.38 / 101.73 / 98.39 | -3.2 / -0.1 / -0.5 | -1.3 |
| rv_mul (_dq) | 122.80 / 129.74 / 122.94 | 127.31 / 126.71 / 128.82 | +3.7 / -2.3 / +4.8 | +2.0 |
| hft_tick (4 ns) | 107.94 / 110.28 / 116.39 | 102.32 / 105.67 / 112.41 | -5.2 / -4.2 / -3.4 | -4.3 |
| all 15 pairs | | | | **-0.34 % (sd 3.6, t -0.37)** |
Validity (place_log "failed N", tsfb / control): rv_soc 2/2, 4/2, 3/2; bram 1/0, 1/2, 2/2; rv_big 5/20, 4/1, 14/17;
rv_mul 1/2, 3/2, 2/1; hft_tick 11/10, 10/9, 10/9. rv_big s1 does not match its control (5 vs 20). Without rv_big
seeds 1 and 3: -0.09 % over 13 pairs (rv_big s2 alone -0.1 %). Either way below the acceptance rule.
Hold: nextpnr reports 0 hold violations on every tsfb build and every control; Vivado's whs on the exact imports
(Vivado routes there) 0.024-0.085 ns, controls 0.013-0.089 ns.
Reading: rv_mul and bram gain a little, hft_tick loses on every seed; the clock table moves almost nothing on these
compact designs (positional skew sd ~30 ps), so what the build sees is mainly the fanout table and the xMUX
classes, and at path level those did not have a stable sign either (section "What the paths say").
Open: the same bench with the clock table + dsite only (no fanout, no xMUX) would isolate the parts; not run (the
Vivado queue was saturated, ~1.3 h for 15 imports).

## Resume commands
```bash
cd ~/open-dfx-xc7
# chain (nextpnr + exact export, restartable) and Vivado queue (2 workers, waits for sources)
pgrep -af "build/tsf/(chain|vq)" || { setsid nohup bash build/tsf/chain.sh tsfb_all2 > build/tsf/chain_tsfb_all2.out 2>&1 < /dev/null &
  setsid nohup bash build/tsf/vq.sh 2 "tsfb_all2" > build/tsf/vq_tsfb.out 2>&1 < /dev/null & sleep 5; }
python3 flow/cal2_cmp.py tsfb_all2 --ctl c2_all2          # Fmax table against cal2 alone
bash build/xmx/failed.sh tsfb_all2 c2_all2                # refused placements (validity)
# accuracy
python3 build/tsf/clkmodel.py fit                          # clock models, train seed 1 / test seeds 2-3
python3 build/tsf/load2.py --rows build/tsf/load2_rows.json # fanout forms (sink level)
bash build/tsf/evalall.sh; bash build/tsf/evalall2.sh; bash build/tsf/evalall3.sh   # path tables
# binary
CRP_SRC=build/src/nextpnr-tsf bash build/nextpnr-build/crp_build.sh tsf   # worktree branch tsf = c2rel + draft
```
