# Draft: yosys-slang, a variable declaration initializer that reads a net is a warning, not an error

Files: `yosys-slang-decl-init-net.patch` (against yosys-slang 3e15213, the plugin in oss-cad-suite 20261021 that the
flow uses), `yosys-slang-decl-init-net-master.patch` (the same change on yosys-slang master fc13171, 2026-11-13,
diagnostic code renumbered; not built: master needs a newer yosys than the flow's 0.70+186).

## What it fixes
lowRISC ibex `rtl/ibex_top.sv:659` (626034d) declares a lint sink with an initializer that reads input ports:

    logic unused_scramble_inputs = scramble_key_valid_i & (|scramble_key_i) & ...;

yosys-slang evaluates a variable declaration initializer as design initialization (correct: IEEE 1800-2017 6.8 /
10.5, the initializer runs once at time zero, before any process) and stops with the error
`reading net state during design initialization unsupported`, so ibex_top cannot be read at all. A net has no value
at time zero (its driver has not run yet; x for a 4-state net), so the LRM result is a variable whose initial value is
x, i.e. for synthesis no initial value. The plugin already substitutes x for the read; the patch only makes the
diagnostic a warning when it comes from a declaration initializer. Initial procedures that read nets keep the error.

## Measured (build/svfe, 2026-11-15)
- Built under build/svfe/ys-3e15213 (`SRC=... bash build/svfe/build_plugin.sh b-fix`), g++ 15.2, against the flow's
  yosys-config; loaded with `plugin -i build/svfe/plugins/slang-3e15213-declinit.so`. Not installed in any prefix.
- Reproducer below: shipped 3e15213 and release 2026-11-09 (2cfcfbe, built here): error; patched: one warning,
  `unused` driven by x.
- ibex_top (unmodified, 63 files): reads and synthesizes through `ofx build`'s release synthesis in 65 s; RTL
  (Verilator) vs netlist (Icarus) random lockstep 19936 cycles, 0 mismatches, negative control detected
  (docs/wip/sv-frontend.md).
- sv-tests with the patched plugin: no test changes result against the shipped plugin (607 chapter tests with both
  flag sets, 14 core tests without scr1 with the ofx fallback flags).

## Upstream report text (not filed)
Title: Variable declaration initializer that reads a net is a hard error ("reading net state during design
initialization unsupported")

Versions: yosys-slang 3e15213 (as shipped in oss-cad-suite 2026-10-21) and the 2026-11-09 release (2cfcfbe), yosys
0.70+186. By code inspection unchanged on master fc13171 (src/slang_frontend.cc, NamedValue case).

Reproducer (`decl_init_net.sv`):

    module top(input logic a, input logic b, output logic y);
      logic unused = a & b;
      assign y = a ^ b;
    endmodule

    yosys -p "plugin -i slang; read_slang decl_init_net.sv"

Observed: `decl_init_net.sv:2: ERROR: reading net state during design initialization unsupported` (twice), design
elaboration fails.

Expected: the initializer of a static variable is evaluated once at time zero before any process runs (1800-2017
6.8, 10.5); `a` and `b` are nets with no value yet at that point, so `unused` starts as x. Lowering that to "no
initial value" (with a warning) is a faithful netlist; refusing the design is not needed. Real-world case: lowRISC
ibex `ibex_top.sv` (`logic unused_scramble_inputs = ...`, a lint sink) cannot be read by yosys-slang because of this
one declaration.

Proposed change: keep the error for `initial` procedures, emit a warning for declaration initializers (patch
attached: a `declaration_initializer` flag on ProceduralContext set by evaluate_decl_initializers, a new warning
diagnostic `ReadingNetStateInDeclInitializer`).
