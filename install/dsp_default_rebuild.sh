#!/usr/bin/env bash
set -uo pipefail
OLD= NEW= WORK= RUN=0
while [ $# -gt 0 ]; do
  case $1 in --old) OLD=$2; shift 2;; --new) NEW=$2; shift 2;; --work) WORK=$2; shift 2;; --run) RUN=1; shift;;
    *) echo "unknown $1"; exit 2;; esac
done
[ -n "$OLD" ] && [ -n "$NEW" ] && [ -n "$WORK" ] || { echo "usage: $0 --old REPO --new REPO --work DIR [--run]"; exit 2; }
P=$WORK/dspproj
echo "old $OLD, new $NEW, project $P"
[ $RUN = 1 ] || { echo "[dry] three builds of $P: old, new, new"; exit 0; }
rm -rf "$P"; mkdir -p "$P/src"
cat > "$P/src/mulr.v" <<'EOF'
module mulr(input clk, output [3:0] led);
  reg [31:0] x = 32'h1, y = 32'h9e3779b9;
  reg [1:0] sgn = 2'd0;
  reg [32:0] rs1, rs2;
  reg [63:0] rd;
  always @(posedge clk) begin
    x <= {x[30:0], x[31] ^ x[21] ^ x[1] ^ x[0]};
    y <= y + 32'h7f4a7c15;
    sgn <= sgn + 2'd1;
    if (x[5]) begin
      rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
      rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    end
    rd <= $signed(rs1) * $signed(rs2);
  end
  assign led = rd[63:60] ^ rd[35:32] ^ rd[3:0];
endmodule
EOF
mkdir -p "$P/constraints"
cat > "$P/constraints/mulr.xdc" <<'EOF'
set_property -dict { PACKAGE_PIN E3  IOSTANDARD LVCMOS33 } [get_ports clk]
create_clock -name sys_clk -period 10.000 [get_ports clk]
set_property -dict { PACKAGE_PIN H5  IOSTANDARD LVCMOS33 } [get_ports {led[0]}]
set_property -dict { PACKAGE_PIN J5  IOSTANDARD LVCMOS33 } [get_ports {led[1]}]
set_property -dict { PACKAGE_PIN T9  IOSTANDARD LVCMOS33 } [get_ports {led[2]}]
set_property -dict { PACKAGE_PIN T10 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]
EOF
cat > "$P/ofx.toml" <<EOF
[project]
name = "dspproj"
top = "mulr"
board = "arty-a7-35t"
sources = ["src/mulr.v"]
constraints = ["constraints/mulr.xdc"]
seed = 1

[clocks]
clk = 10.0
EOF
regs() { python3 - "$1" <<'PY'
import json, sys
j = json.load(open(sys.argv[1]))
m = j["modules"]["mulr"]
ff = sum(1 for c in m["cells"].values() if c["type"] in ("FDRE", "FDSE", "FDCE", "FDPE"))
st = 0
for c in m["cells"].values():
    if c["type"] == "DSP48E1":
        for k in ("AREG", "BREG", "PREG", "MREG"):
            st += int(str(c["parameters"].get(k, "0")), 2)
print(ff, st)
PY
}
rc=0
for step in old new again; do
  repo=$OLD; [ $step != old ] && repo=$NEW
  (cd "$repo" && python3 bin/ofx -p "$P" build --run) > "$WORK/build_$step.log" 2>&1 || true
  js=$P/build/impl/mulr.json
  read ff st <<< "$(regs "$js" 2>/dev/null || echo "- -")"
  eval "FF_$step=$ff ST_$step=$st"
  echo "$step: flip-flops $ff, DSP48E1 register stages $st, yosys runs $(grep -c 'yosys' "$WORK/build_$step.log"), $(grep -o 'inputs changed since the last build[^.]*' "$WORK/build_$step.log" | head -1)"
done
grep -q "inputs changed since the last build" "$WORK/build_new.log" || { echo "FAIL: the new default did not clean the old build"; rc=1; }
[ "$FF_new" != "-" ] && [ "$FF_old" != "-" ] && [ "$FF_new" -lt "$FF_old" ] && [ "$ST_new" -gt "$ST_old" ] || { echo "FAIL: the rebuilt netlist does not have the pipeline's registers"; rc=1; }
grep -q "inputs changed since the last build" "$WORK/build_again.log" && { echo "FAIL: the third build was not reused"; rc=1; }
[ "$FF_again" = "$FF_new" ] || { echo "FAIL: the third build changed the netlist"; rc=1; }
[ $rc = 0 ] && echo "PASS dsp_default_rebuild" || echo "FAIL dsp_default_rebuild"
exit $rc
