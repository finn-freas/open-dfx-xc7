#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
M="${1:-$ROOT/build/qor/synarea/mt}"; shift || true
DESIGNS="${*:-rv_soc sha256 aes}"
ABC="${ABC:-$ROOT/toolchain/oss-cad-suite/bin/yosys-abc}"
MT="${MT_LUT:-$ROOT/build/mt_lut/mt_lut}"
[ -x "$MT" ] || bash "$ROOT/tools/mt_lut/build.sh" "$MT"
for d in $DESIGNS; do
  [ -f "$M/$d.plain.aig" ] || "$ABC" -c "&r $M/$d.xaig; &w $M/$d.plain.aig" > /dev/null
  for scr in "&if -K 6; &ps" "&dc2; &dch -f -r; &if -K 6; &mfs; &ps" "&dc2; &dch -f -r; &if -K 6 -a; &mfs; &ps" \
             "&syn2; &dc2; &dch -f -r; &if -K 6; &mfs; &ps"; do
    r=$( { /usr/bin/time -f "t=%es" timeout 600 "$ABC" -c "&r $M/$d.plain.aig; $scr" 2>&1; } | grep -E "lut =|t=" \
         | sed 's/\x1b\[[0-9;]*m//g' | tr -s ' ' | tr '\n' ' ')
    echo "ABC $d [$scr] $r"
  done
  for opt in none fr rw resub all; do
    for mode in delay area; do
      r=$( { /usr/bin/time -f "t=%es" timeout 900 "$MT" "$M/$d.plain.aig" "$M/$d.mt_${opt}_${mode}.blif" $opt $mode 2>&1; } \
           | grep -E "RESULT|opt |t=" | tr '\n' ' ')
      echo "MT  $d opt=$opt mode=$mode $r"
    done
  done
  r=$( { /usr/bin/time -f "t=%es" timeout 900 "$MT" "$M/$d.plain.aig" "$M/$d.mt_relax.blif" none delay 20 16 2>&1; } \
       | grep -E "RESULT|t=" | tr '\n' ' ')
  echo "MT  $d opt=none mode=delay relax=20 cuts=16 $r"
done
