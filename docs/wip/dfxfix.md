# dfxfix: DFX defects found by the boundary-path measurement, and the 50T release plan

ofx branch `dfxfix` (worktree `build/dfxfix/wt`, rebased onto master 677ef1c, which contains rel55), nextpnr branch
`dfxfix54` (build/dfxfix/np: holdz `rel54n` 9b24caba = the installed series 0001-0054, + 0055, 0056; the patch numbers
are provisional, "next after 0054"). Checker items 44 / 47 (build/check/NOTE.txt). For the release batch after rel55;
not merged, not installed, not pushed.

## What changes for a user after the install (release-note text)

- **xc7a50t projects get the calibrated release plan** (`ofx/defaults.py` `cal_parts` = `^xc7a(35|50)t\w*-1$`).
  xc7a35t and xc7a50t are one die and share every chipdb file (the xc7a50t fabric: default, `cal/`, `tuned/`); until
  now the gate matched only xc7a35t names, so a Nexys A7-50T (or any xc7a50t-1) project got the static placer on the
  default chipdb with stub cell timing and none of the release placer arguments, and `ofx dfx` put it on the old
  variants stack (HeAP). **Every xc7a50t project rebuilds once after the install and gets a different, better-optimised
  bitstream**: the same plan as the same design on an xc7a35t name (FASM identical where measured), and `ofx dfx` takes
  the release stack. The -1 speed-grade restriction stays (-2, -3, -1L names keep today's plan). xc7a35t projects are
  unchanged.
- **`ofx dfx build` honours `[project] seed`** (it built every DFX project at seed 1). A DFX project with a seed other
  than 1 rebuilds once; seed-1 projects keep their builds.
- **A DFX module build no longer fails on a flip-flop whose constant CE / SR cannot be routed** (nextpnr 0055;
  dfx_rvm's RM xorc at seed 1). Such a pin is left unconnected, which the bitstream encodes the same way; builds that
  routed before are unchanged.
- **HeAP no longer crashes when a replayed static placement fills every flip-flop of a tile** (nextpnr 0056;
  dfx_a50 at seed 3, reachable now that the seed is passed through). Runs that did not crash are unchanged.
- **`[dfx] timed = true` builds in an installed checkout**: install/link_repo.sh links the pp3hb28 variant path.
- New examples: `dfx_rvm` (block RAM + DSP in the RM), `dfxppt_a50` (timed partition pins); both in the cli stage.

## Regression cases (install/release_regress.sh)

| defect | stage | case |
|---|---|---|
| D4 constant CE / SR | cli | `dfx_rvm` in `CLI_DFX` (dfx build at seed 1, dfx verify 0 FAIL) |
| D1 seed, D3 HeAP crash | cli | `CLI_DFX_SEED="dfx_a50:3"`: build passes, every nextpnr run at `--seed 3` |
| D2a timed variant path | cli | `dfxppt_a50` in `CLI_DFX` |
| D2b 50T plan | defaults | install/cal_parts_check.py: a 50T project's flat plan and DFX release variant equal a 35T one's; other speed grades excluded |

## Evidence

See build/dfxfix/NOTE.txt (scripts under build/dfxfix/s and build/dfxfix/r2) and the commit messages.

## Base

Rebased onto master 677ef1c (rel55 merged, nextpnr 0001-0054 installed). `install/patches/nextpnr/TREE` =
efc881b9d7bc6764dfaa50f0a17134b8506587ee = the tree of 0001-0054 + 0055 + 0056 (`git am` on the pinned rev;
equal to nextpnr branch `dfxfix54`). The rebase kept both the `deps` and the `seed` entries of the DFX build key
(ofx/cli.py `cmd_dfx_build`) and both sentences of the cli-stage help text in install/release_regress.sh.
