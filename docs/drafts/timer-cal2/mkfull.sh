cd ~/open-dfx-xc7 || exit 1
W="${OFX_WIN_HOME:-/mnt/c/Users/${HOME##*/}}/open-dfx-xc7-vivado/designs/exact"
for n in "$@"; do
  src=build/exact/src/${n}_exact
  dst=$W/${n}_tmrf_exact
  [ -f $src/routes.txt ] || { echo "no export $n"; continue; }
  [ -f $dst/routes.txt ] && { echo "exists $dst"; continue; }
  mkdir -p $dst
  cp $src/netlist.edf $src/constraints.xdc $src/top.txt $src/place.txt $src/macros.txt $src/lockpins.txt $src/const_routes.txt $dst/
  echo fixed > $dst/mode.txt
  cp $src/routes.txt $dst/routes.txt
  echo "${n}_tmrf_exact $(wc -l < $dst/routes.txt) routes"
done
