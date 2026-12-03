# Re-import after 10ca76c (2026-11-19, runner)

15 of 16 names re-imported with the fixed build_rte.tcl (by the earlier "reimp" runner on 2026-11-15, 04:16-04:50, finished
and verified here). One name is NOT done: xf_hft_tick_s2_p4_r46_ofx_s1_exact.

State at write time:
- Results live in /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact/<name>; old results are `<name>.pre10ca76c` next to them
  (copies also in build/reimp/old/). WNS = wns_noicap (ns). "failed (final)" = last `placed N failed M` of place_log;
  "round-0 refused" = `xf_round 0 ... refused N`.
- The earlier import of xf_hft_tick_s2 was killed at 04:51 on 2026-11-15 (its WSL shell ended). Its partial dir was moved to
  build/reimp/killed/xf_hft_tick_s2_p4_r46_ofx_s1_exact; the stale claim (build/exact/claims/<name>, which makes
  rte_dump_vivado.sh skip the name silently) moved to build/reimp/claims_old/<name>.run2.
- The re-run was started 2026-11-19 01:08 and is waiting for a Vivado slot: a stale `C:\Users\finnf\vivado.lock` (created
  2026-11-15 04:51:22 by the killed run, no Vivado running, no owner record) holds slot 1 and Windows available memory was
  166-700 MB (gate 1500 MB). Removing the lock was refused by the permission system, so it was left. The waiting job is
  `bash flow/exact_xf.sh --run hft_tick_s2_p4_r46_ofx_s1_exact` (log build/reimp/runE.log); it dies if its WSL shell ends.
- xr_xrb_eth: re-imported (placed 0 failed, was 6), but the class stays `incomplete`: verify_all has 2 UNLISTED IOBUF halves
  (IOBUF/IBUF, IOBUF/OBUFT), the known gap of the check (export's io_lr.txt does not list IOBUF sub-cells; see exact-import-fix.md),
  not a placement fault. Not changed (no script edits).

## Table (build/reimp/tab2.py, output build/reimp/tab2.out)

| name | old WNS | new WNS | old failed (final) | new failed (final) | old round-0 refused | new round-0 refused | verify_place moved | verify_all moved/unl/miss | class |
|---|---|---|---|---|---|---|---|---|---|
| xf_dq_rv_big_p5_on_s1_exact | -2.982 | -2.982 | 3 | 0 | 8 | 5 | 0 | - | xf |
| xf_dq_rv_big_p5_on_s2_exact | -2.842 | -2.829 | 3 | 0 | 5 | 2 | 0 | - | xf |
| xf_dq_rv_big_p5_on_s3_exact | -2.515 | -2.430 | 3 | 0 | 6 | 3 | 0 | - | xf |
| xf_dq_rv_big_p5_ona_s1_exact | -2.657 | -2.669 | 3 | 0 | 4 | 1 | 0 | - | xf |
| xf_dq_rv_big_p5_ona_s2_exact | -2.746 | -2.746 | 3 | 0 | 4 | 1 | 0 | - | xf |
| xf_dq_rv_big_p5_ona_s3_exact | -2.618 | -2.635 | 3 | 0 | 5 | 2 | 0 | - | xf |
| xf_hft_tick_p4_r46_ofx_s1_exact | -4.919 | -4.903 | 6 | 0 | 7 | 1 | 0 | - | xf |
| xf_hft_tick_s2_p4_r46_ofx_s1_exact | -4.447 | missing | 6 | missing | 10 | missing | missing | - | - (no slack.txt) |
| xf_hft_tick_s3_p4_r46_ofx_s1_exact | -5.142 | -5.131 | 6 | 0 | 7 | 1 | 0 | - | xf |
| xf_sh_ofxo_hft_tick_ob_s1_p4_exact | -4.902 | -4.760 | 6 | 0 | 7 | 1 | 0 | - | xf |
| xf_sh_ofxo_hft_tick_ob_s2_p4_exact | -4.479 | -4.495 | 6 | 0 | 10 | 4 | 0 | - | xf |
| xf_sh_ofxo_hft_tick_ob_s3_p4_exact | -4.818 | -4.864 | 6 | 0 | 7 | 1 | 0 | - | xf |
| xf_sh_ofxo_rv_big_oqa_s1_p5_exact | -2.985 | -2.982 | 3 | 0 | 8 | 5 | 0 | - | xf |
| xf_sh_ofxo_rv_big_oqa_s2_p5_exact | -2.781 | -2.906 | 3 | 0 | 5 | 2 | 0 | - | xf |
| xf_sh_ofxo_rv_big_oqa_s3_p5_exact | -2.547 | -2.441 | 3 | 0 | 6 | 3 | 0 | - | xf |
| xr_xrb_eth_p10_r47_cro_s1_exact | -6.302 | -6.150 | 6 | 0 | 108 | 102 | 0 | 0/2/0 | incomplete: xr verify_all moved 0 unlisted 2 missing 0 |

## python3 flow/dq_tab.py (exit 0 now; was 3). Output: build/reimp/dq_tab.new.out
```
| design | naming | off s1 / s2 / s3 | on s1 / s2 / s3 | on vs off per seed | mean |
|---|---|---|---|---|---|
| rv_mul | rel | 97.30 / 102.59 / 98.77 | 132.63 / 134.79 / 132.43 | +36.3 / +31.4 / +34.1 | +33.93 % (sd 2.46, t 23.85, n 3) |
| rv_mul | abs | 104.98 / 99.58 / 102.56 | 137.68 / 134.72 / 136.87 | +31.2 / +35.3 / +33.5 | +33.30 % (sd 2.07, t 27.91, n 3) |
| rv_big | rel | 102.69 / 104.14 / 101.21 | 125.28 / 127.73 / 134.59 | +22.0 / +22.6 / +33.0 | +25.87 % (sd 6.16, t 7.28, n 3) |
| rv_big | abs | 107.91 / 107.43 / 104.48 | 130.40 / 129.10 / 130.98 | +20.8 / +20.2 / +25.4 | +22.12 % (sd 2.82, t 13.57, n 3) |
| fir | rel | - / - / - | - / - / - | - / - / - | n 0 |
| fir | abs | - / - / - | - / - / - | - / - / - | n 0 |

rv_mul: mean off 100.96 MHz, on 134.85 MHz (+33.57 %); paired +33.61 % (sd 2.06, t 39.91, n 6)
rv_big: mean off 104.65 MHz, on 129.68 MHz (+23.92 %); paired +24.00 % (sd 4.75, t 12.37, n 6)
fir: mean off nan MHz, on nan MHz (+nan %); paired n 0
all designs, paired on vs off: +28.81 % (sd 6.12, t 16.31, n 12)
```

## python3 build/sgsh/ptab.py (sh_ofxo product table, synth-gap.md section 7). Output: build/reimp/ptab.new.out
```
| design | naming | old -> new MHz per seed [refused old,new] | % per seed | mean |
|---|---|---|---|---|
| rv_soc | rtl-root (product) | 141.36 -> 155.42 [0,0] ; 139.88 -> 136.78 [0,0] ; 139.24 -> 142.88 [0,0] | +9.9 / -2.2 / +2.6 | +3.45 |
| rv_soc | absolute (2nd draw) | 124.35 -> 157.75 [0,0] ; 141.86 -> 148.32 [0,0] ; 131.51 -> 154.70 [0,0] | +26.9 / +4.6 / +17.6 | +16.35 |
| bram | rtl-root (product) | 150.31 -> - [0,None] ; 154.77 -> - [0,None] ; 152.49 -> - [0,None] | - / - / - | - |
| bram | absolute (2nd draw) | 154.27 -> - [0,None] ; 152.25 -> - [0,None] ; 150.40 -> - [0,None] | - / - / - | - |
| rv_big | rtl-root (product) | 102.69 -> 102.48 [0,0] ; 104.11 -> 105.22 [0,0] ; 103.28 -> 102.94 [0,0] | -0.2 / +1.1 / -0.3 | +0.18 |
| rv_big | absolute (2nd draw) | 107.91 -> 103.36 [0,0] ; 107.43 -> 100.31 [0,0] ; 105.85 -> 108.57 [0,0] | -4.2 / -6.6 / +2.6 | -2.76 |
| rv_mul | rtl-root (product) | 97.38 -> 106.12 [0,0] ; 102.73 -> 104.44 [0,0] ; 98.77 -> 106.43 [0,0] | +9.0 / +1.7 / +7.8 | +6.13 |
| rv_mul | absolute (2nd draw) | 104.98 -> 106.21 [0,0] ; 99.22 -> 108.12 [0,0] ; 102.56 -> 106.11 [0,0] | +1.2 / +9.0 / +3.5 | +4.54 |
| hft_tick | rtl-root (product) | 116.31 -> 118.33 [0,0] ; 112.27 -> 115.05 [0,0] ; 121.34 -> 114.51 [0,0] | +1.7 / +2.5 / -5.6 | -0.47 |
| hft_tick | absolute (2nd draw) | 114.16 -> 115.14 [0,0] ; 117.72 -> 116.25 [0,0] ; 112.82 -> 117.25 [0,0] | +0.9 / -1.2 / +3.9 | +1.18 |
| rv_mul | rtl-root, dsp_pipeline on | 136.56 -> 152.77 [0,0] ; 134.75 -> 155.13 [0,0] ; 132.43 -> 155.71 [0,0] | +11.9 / +15.1 / +17.6 | +14.86 |
| rv_big | rtl-root, dsp_pipeline on | 125.28 -> 138.20 [0,0] ; 126.49 -> 141.42 [0,0] ; 134.39 -> 145.20 [0,0] | +10.3 / +11.8 / +8.0 | +10.05 |
| bram | rtl-root, timing forced | 150.31 -> 149.97 [0,0] ; 154.77 -> 152.39 [0,0] ; 152.49 -> 154.97 [0,0] | -0.2 / -1.5 / +1.6 | -0.05 |
| bram | absolute, timing forced | 154.27 -> 151.75 [0,0] ; 152.25 -> 150.97 [0,0] ; 150.40 -> 152.81 [0,0] | -1.6 / -0.8 / +1.6 | -0.29 |

rv_soc: mean +9.90 %, sd 10.73, t 2.26, n 6
rv_big: mean -1.29 %, sd 3.45, t -0.92, n 6
rv_mul: mean +5.33 %, sd 3.65, t 3.58, n 6
hft_tick: mean +0.35 %, sd 3.40, t 0.26, n 6
rv_mul dq: mean +14.86 %, sd 2.86, t 8.98, n 3
rv_big dq: mean +10.05 %, sd 1.90, t 9.19, n 3
bram timing: mean -0.17 %, sd 1.47, t -0.28, n 6
five designs, default config, both namings: mean +3.57 %, sd 7.29, t 2.40, n 24
```

Both tables are identical to the outputs the earlier runner saved (dq_tab.out, ptab.out). Neither table reads the
hft_tick_s2 ofx name.

## Resume
```bash
cd ~/open-dfx-xc7
cmd.exe /c "dir C:\Users\finnf\vivado.lock"          # stale (2026-11-15 04:51) if no vivado process runs; free it, or let build/vivwd/watchdog.sh
ls build/exact/claims | grep xf_hft_tick_s2           # must not exist, else rte_dump_vivado.sh skips the name silently
bash flow/exact_xf.sh --run hft_tick_s2_p4_r46_ofx_s1_exact     # keep the shell open until it prints "rc 0"
python3 build/reimp/tab2.py                           # needs /tmp/names.txt = build/reimp/names.txt without CR
```
Run it in a foreground (or backgrounded-by-the-tool) shell: a `nohup ... &` job dies when `wsl -d Ubuntu -- bash -s` exits.
