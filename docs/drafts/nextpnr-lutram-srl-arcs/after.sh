#!/usr/bin/env bash
cd ~/open-dfx-xc7
DB=build/lram/chipdb-lram; B5=build/lram/bin/nextpnr-lram5
for d in build/lram/spec/designs/*; do n=$(basename $d); mkdir -p build/lram/run/after/$n
  bash flow/lram_run.sh after $B5 $DB $d -o lutram-timing-dump=$PWD/build/lram/run/after/$n/lutram_dump.txt; done
python3 flow/lram_replay.py final $DB/chipdb-xc7a50t.bin hft_tick_p4_cb_all2_s1_exact rv_soc_p5_ua_dxy_s1_exact bram_p5_ua_dxy_s1_exact --bin $B5 --dump --run
rm -rf build/lram/noop/blinky/*/new
bash flow/lram_noop.sh $B5 $DB run blinky
for n in sp_lram_ram32m sp_lram_srl16; do mkdir -p build/lram/run/cal2lram/$n
  bash flow/lram_run.sh cal2lram $B5 build/lram/chipdb-cal2-lram build/lram/spec/designs/$n -o lutram-timing-dump=$PWD/build/lram/run/cal2lram/$n/lutram_dump.txt; done
python3 flow/lram_fullbuild.py final $DB build/qor/oxc7/cb_all2/hft_tick_p4/s1 build/qor/oxc7/ua_dxy/rv_soc_p5/s1 build/qor/oxc7/ua_dxy/bram_p5/s1 --bin build/lram/bin/nextpnr-lram4 --run
echo AFTER_DONE
