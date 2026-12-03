# nextpnr-a6perm-pblock (draft, not posted; release patch 0041 since 2026-11-10)

Base: the release tree, install/patches/nextpnr 0001-0039 (TREE 114b9705 = commit 9c382b6e of the worktree
build/src/nextpnr-cb2rel). Worktree build/src/nextpnr-a6pb (uncommitted diff = this patch), build
build/nextpnr-build/a6pb (cmake flags of build/nextpnr-build/dfxfix_build.sh, ninja -j4). One file:
himbaechel/uarch/xilinx/xilinx.cc, 12 lines. Evidence: build/dfxgaps/n39/ (docs/phase17-dfx-quality.md §6.2).

## What fails without it

The DFX anchor flow (build_pr_native without partition pins; `ofx dfx` `partpins = "anchors"`) on the release placer
stack (`-o lut-a6-perm` and the tuned chipdb, release patches 0037/0038 and the `placer_tuning` default) stops in the
first replay build, at every seed tried (1, 2, 3):

    ERROR: Failed to route arc 276.0 of net '$PACKER_VCC_NET', from X0Y0/VCC to X30Y22/SLICE_X0Y0.A6, inside routing
    region 'pblock_rm': both of its ends are in the region, so it may not leave it, and the region has no route
    between them that is not reserved or locked for another net.

Cause: `-o lut-a6-perm` lets a logical input 1-5 of a LUT that sits alone on its 6LUT use the physical A6 pin. In
the static pass (`xor_a`) the router does that for a static net into an input-anchor LUT of the RM shell
(`X30Y22/SLICE_X0Y0.A1/CLBLM_M_A6` in `static.prerouted`). The replay locks every static route. In the module build
the same LUT site is used with A6 held high (`$PACKER_VCC_NET` -> A6), and the locked static route holds the pin.
Checked: with `-o lut-a6-perm` removed from every pass (tuned chipdb kept) the flow completes (`n39/anc_noa6/seed1`,
pr_check 6/6); removing it, or `-o lut6-first`, from the replay build alone does not help (`n39/dbg/`).

## Change

`XilinxImpl::is_routethru_closed_to_net` (release patch 0004: a LUT route-through in a routing-contained pblock is
closed to a net that crosses the pblock's edge) now applies the same rule to the A6-for-another-input permutation
pip: in a logic tile of such a pblock only a net whose driver and users are all members may take it. A net with a
partition pin (`-o partition-pins`) is exempt, because its locked route ends at the pin and the part inside the
pblock is routed again for every module. Designs without a routing-contained pblock are untouched
(`pblock_site_tiles` is empty).

## Checks (all offline; nextpnr's timer on the tuned chipdb, ICAPE2 timed)

- Flat no-op: rv_soc seed 1, release binary vs this binary, same arguments: `.frames` sha256-identical
  (`n39/flat/s1`, `n39/flat_a6pb/s1`; the FASM differs in the version comment only).
- Anchor flow rv_pr (xor, andn, add, rot), seeds 1-3 (`n39/anc_a6pb/seed<N>/rel39`): results in phase 17 §6.2.
- Partition-pin flow rv_ppt seed 1 (`n39/ppt_a6pb` against `n39/ppt`): see phase 17 §6.2.

## Open

- In install/patches/nextpnr as 0041 (0040 is the carry-DI arcs patch); release regression: docs/wip/release-0040.md.
- The rule is by pblock membership of the net's cells. An output anchor's net is closed too, although only its
  driver is in the pblock; that costs nothing here (the A6 pin in question would be at a static LUT outside).
