# Draft: `ctl2d`, late synchronous set / reset / enable back into D (synthesis round 3, opt-in, not wired into ofx)

Wired as the opt-in key `[build] ctl2d` on branch `ctl2d` (ofx/ctl2d.py, 2026-11-23); on today's default mapping
through `ofx build` it measured +0.58 % (t 0.82, n 30), not adopted: docs/wip/ctl2d-product.md.

Evidence and verdict: docs/wip/synth-round3.md. Reference copies of the prototype scripts: docs/drafts/synth-ctl2d/
(they were run from build/syn3/, whose layout their paths assume: `ROOT = parents[2]`).

## What it does
On top of the `[build] synth_depth = "timing"` mapping (recipe sgrtnw7):
1. Synthesize once. Model every flip-flop endpoint with flow/synth_depth.py's placement-free arrival plus a pin
   setup difference against D taken from Vivado's reports of our routed builds: CE +0.31 ns, S / R +0.54 ns.
2. Select the flip-flops whose binding pin is CE / S / R and lies within 1.0 ns of the design's worst pin-aware endpoint.
3. Synthesize again with these commands between synth_xilinx's `fine` and `map_ffs` steps (one `select` per kind;
   names are Q wire names, `[ ] * ? \` escaped with a backslash):
   ```
   synth_xilinx -flatten -abc9 -arch xc7 -top TOP -run :map_ffs
   setattr -set init <W>'b<power-up bits> w:<wire>      # per selected wire: the value the mapped primitive came up with
   select -set s3_srst w:<wire> ... %ci1 t:$_SDFF* t:$_SDFFE* t:$_SDFFCE* t:$_DFFE* t:$_DFFSRE* t:$_ALDFFE* %u %u %u %u %u %i
   dffunmap -srst-only @s3_srst
   select -set s3_ce ... ; dffunmap -ce-only @s3_ce
   synth_xilinx -flatten -abc9 -arch xc7 -top TOP -run map_ffs:map_luts
   <the timing mapping's map_luts commands>; synth_xilinx ... -run finalize:
   ```
   The `setattr init` matters: an FDSE without INIT comes up 1, the FDRE that replaces it would come up 0.
4. Keep a wire only if its pin-aware figure drops by > 0.05 ns (third synthesis with the kept wires); accept the result
   only if the pin-aware worst does not rise and the worst-50 mean rises by <= 0.05 ns; else keep step 1's netlist.

## Function check
flow/synth_timing_equiv.py `check_regcorr` after normalizing the gold netlist (synth-ctl2d/equiv.py): each gold
FDSE / FDRE whose same-name gate cell became an FDRE with R = 0, CE = 1 is rewritten as that FDRE plus a LUT4 holding
its UNISIM next-state function (S ? 1 : CE ? D : Q; FDRE: R ? 0 : ...). Negative control (the LUT4 without the set
term) must not prove.

## What an ofx option would need
- ofx already resynthesizes after a first yosys run (`synth_redo`); ctl2d needs the same plus the pin-aware model
  (flow/synth_depth.py analyse) on the first netlist, and one or two more yosys runs.
- The selection is per netlist draw: the same RTL under another source naming selects different registers.
- A default would need the rule's full product check (docs/wip/synth-round3.md, "What a default would need").
