#!/usr/bin/env bash
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${REPO:-$(cd "$HERE/.." && pwd)}"
PREFIX="${OFX_PREFIX:-$HOME/ofx-test/prefix}"
CACHE="${OFX_CACHE:-$HOME/ofx-test/cache}"
WORK="${WORK:-$HOME/ofx-test/regress}"
JOBS="${OFX_JOBS:-2}"
DEVICES="${OFX_DEVICES:-xc7a50t}"
STAGES="${STAGES:-install series noop defaults dsp ofx cli smoke smoke_rvpr identity revalidate}"
DSP_OLD_REV="${DSP_OLD_REV:-617ab84}"
PREV_RELEASE_REV="${PREV_RELEASE_REV:-d743b96}"
CTL2D_OLD_REV="${CTL2D_OLD_REV:-$PREV_RELEASE_REV}"
GATE_OLD_REV="${GATE_OLD_REV:-$PREV_RELEASE_REV}"
CLI_FLAT="${CLI_FLAT:-blinky_a50 blinky_b3 blinky_cma7 vhdl_blinky vhdl_mixed}"
CLI_DFX="${CLI_DFX:-rv_pr dfx_a50 dfxpp_a50 dfx_vhdl dfx_rvm dfxppt_a50}"
CLI_DFX_SEED="${CLI_DFX_SEED:-dfx_a50:3}"
CLI_EQUIV="${CLI_EQUIV:-vhdl_blinky}"
CLI_EQUIV_BRAM="${CLI_EQUIV_BRAM:-axi_xbar}"
CLI_DEBUG="${CLI_DEBUG:-dbg_ila dbg_ila:--trigger,dq=0b1111xxxxxxxx0000,--offset,32 dbg_rtl:--set,sw=1,--trigger,u_core.state=0x2,--offset,4 dbg_mmcm:--trigger,cnt=0x40,--offset,16}"
CLI_HIDE="${CLI_HIDE:-/mnt/c /opt/Xilinx /tools/Xilinx}"
OFX_BOARD="${OFX_BOARD:-arty-a7-35t}"
REVAL_DESIGNS="${REVAL_DESIGNS:-rv_pr rv_b rv_c rv2 rv_ppa rv_ppt rv_m}"
NATIVE_DESIGNS="${NATIVE_DESIGNS:-rv_pr rv_b rv_c rv2 rv_ppa rv_ppt}"
NOOP_DESIGNS="${NOOP_DESIGNS:-blinky rv_soc rv_pp rv_ppa rv_ppt}"
IDENTITY="${IDENTITY:-blinky/stock rv_soc/stock}"
OLD_NPNR="${OLD_NPNR:-$REPO/build/nextpnr-build/ofx/nextpnr-himbaechel}"
ID_DESIGN="${ID_DESIGN:-rv_pr}"
ID_VARIANT="${ID_VARIANT:-router}"
ID_RMS="${ID_RMS:-xor andn}"
EXPECTED_FASM="${EXPECTED_FASM:-+CFG_CENTER_MID_X46Y32.ICAP.IN_USE}"
NIGHTLY_SKIP="${NIGHTLY_SKIP:-0040-xilinx-gen-imports-the-CARRY4-DI-O-CO-timing-arcs.patch}"
NIGHTLY_DEV="${NIGHTLY_DEV:-xc7a50t}"
FORMAL_MEM_KB="${FORMAL_MEM_KB:-3000000}"
MAX_NEXTPNR="${OFX_MAX_NEXTPNR:-2}"
DRY_RUN=1

usage() {
    cat <<EOF
usage: release_regress.sh [--run] [--prefix DIR] [--cache DIR] [--work DIR] [--stages "stage ..."]

Release regression for the ofx toolchain built from install/patches:
  install     install/install.sh into the prefix (cached steps are skipped)
  series      the nextpnr, yosys and openFPGALoader series apply with git am on the pinned revs; tree = TREE
  noop        the stock chipdb generated without $NIGHTLY_SKIP
              is the openXC7 nightly's (sources.toml [chipdb-sha256-nightly]; the release stock chipdb differs from
              it by that patch's carry DI timing arcs, on purpose); then install/noop_check.py on $NOOP_DESIGNS:
              the release nextpnr with that nightly chipdb on each recorded netlist against the variant's .frames
              (the older variants router/replay/rtkeep predate patches 0004/0007, which change pblock designs on
              purpose; those designs are covered by revalidate and identity)
  defaults    install/defaults_noop.py: the ofx default-on options are no-ops on designs they must not change,
              and all options off is the plain flow
  dsp         dsp_pipeline (default on): flow/dsp_pipeline_check.py on 29 corner cases (wide_const is simulation-
              only), flow/dsp_mul_lockstep.py (rv_mul, rv_big product netlists off vs on, MUL firmware; this tree's
              ofx/defaults.py, the prefix's yosys and plugins, netlists made afresh in the stage's work), and
              install/dsp_default_rebuild.sh (a DSP project built with $DSP_OLD_REV is rebuilt with this tree)
  ofx         bin/ofx new $OFX_BOARD + ofx build --run, with the release defaults and with every option off
  cli         the ofx CLI end to end in a copy of the repo linked to the prefix: on $CLI_FLAT
              build --run, timing, drc, power, report, program (dry run), on $CLI_EQUIV also
              check equiv --from synth --negctl --run (RTL vs netlist, EQY); on $CLI_EQUIV_BRAM build --run and
              check equiv --from all --negctl --run (block RAM: both negative controls, the INIT one and the
              hard-cell pin one, must be detected in each mode); flow/dfx_select_test.py (the dfx
              candidate choice: fastest timing-clean build, on crafted builds); flow/dbg_sim_models_test.py (the
              open block RAM / cell models of the debug simulation against RTL and a reference model; 8 broken
              copies of the block RAM model must each be caught); flow/dbg_sim_cells_test.py (the own clock
              buffer, DDR, differential I/O and MMCM / PLL models: directed checks, refusals, netlist binding,
              20 broken copies must each be caught); flow/dbg_sim_cells2_test.py (the own FIFO18E1 / FIFO36E1,
              IDELAYE2 / ODELAYE2 / IDELAYCTRL, ISERDESE2 / OSERDESE2, STARTUPE2 / DNA_PORT / ICAPE2 / XADC models:
              directed checks, refusals, netlist binding, broken copies must each be caught); on $CLI_DEBUG debug insert --run and
              debug capture --via sim --run with $CLI_HIDE hidden (no vendor files readable); on $CLI_DFX dfx build --run,
              dfx verify --run (0 FAIL), timing --dfx, dfx load (dry run); on $CLI_DFX_SEED (example:seed) a copy at
              that [project] seed: dfx build --run, every nextpnr run with that seed
  smoke       install/smoke_test.sh (rv_ppt): blinky + DFX design from RTL in the prefix, native_check, .frames
  smoke_rvpr  the same for rv_pr (router)
  revalidate  install/revalidate.sh: DFX builds, pr_check STATIC IDENTICAL OUTSIDE REGION, region pips 0/0
  identity    .frames identity against the current builds: $IDENTITY from the noop summary (recorded netlists,
              nightly nextpnr), and $ID_DESIGN native ($ID_VARIANT, RMs $ID_RMS) built from RTL twice in one work
              directory, with the previous release nextpnr ($OLD_NPNR) and with the prefix's
              (cell names carry the source path, so both builds must come from the same directory)
  native      (not in the default list) flow/native_check*.sh on the revalidate builds: partials, byteman, region2v
Every stage after install/series runs against \$WORK/gated: the prefix with nextpnr-himbaechel (and the old
nextpnr) replaced by ofx/npwait.sh wrappers, so at most OFX_MAX_NEXTPNR=$MAX_NEXTPNR nextpnr run machine-wide.
stages: $STAGES
prefix: $PREFIX  cache: $CACHE  work: $WORK
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --run) DRY_RUN=0 ;;
        --prefix) PREFIX="$2"; shift ;;
        --cache) CACHE="$2"; shift ;;
        --work) WORK="$2"; shift ;;
        --stages) STAGES="$2"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done
PREFIX="$(realpath -m "$PREFIX")"
CACHE="$(realpath -m "$CACHE")"
WORK="$(realpath -m "$WORK")"
LOGS="$WORK/logs"
GATED="$WORK/gated"
CLEAN_PATH="$GATED/bin:$GATED/opt/oss-cad-suite/bin:$GATED/py3bin:/usr/bin:/bin"
REAL_NPNR="$PREFIX/bin/nextpnr-himbaechel"
NPNR="$GATED/bin/nextpnr-himbaechel"
GATED_OLD_NPNR="$GATED/old/nextpnr-himbaechel"
CHIPDB="$PREFIX/share/nextpnr/himbaechel/xilinx/chipdb-xc7a50t.bin"
DB="$PREFIX/share/nextpnr/external/prjxray-db"
M=SLICE_X8Y100:SLICE_X11Y149,RAMB36_X0Y20:RAMB36_X0Y29,DSP48_X0Y40:DSP48_X0Y59

declare -A STATUS
ORDER=()
record() { STATUS[$1]=$2; ORDER+=("$1"); echo "== $1: $2"; }
stage_cmd() {
    local name=$1; shift
    echo "[$([ "$DRY_RUN" = 1 ] && echo dry || echo run)] $* > $LOGS/$name.log"
    [ "$DRY_RUN" = 1 ] && return 0
    local t0=$SECONDS
    "$@" > "$LOGS/$name.log" 2>&1
    local rc=$?
    echo "   exit $rc, $((SECONDS - t0))s"
    return $rc
}

gate_wrapper() {
    printf '#!/usr/bin/env bash\nOFX_NEXTPNR_BIN=%q OFX_MAX_NEXTPNR=%q exec %q "$@"\n' "$1" "$MAX_NEXTPNR" "$REPO/ofx/npwait.sh" > "$2"
    chmod +x "$2"
}

make_gated() {
    [ "$DRY_RUN" = 1 ] && { echo "[dry] $GATED: links to $PREFIX, nextpnr-himbaechel/-xilinx and $OLD_NPNR through ofx/npwait.sh"; return 0; }
    local e
    rm -rf "$GATED"
    mkdir -p "$GATED/bin" "$GATED/old"
    for e in "$PREFIX"/*; do
        case "${e##*/}" in bin|env.sh) ;; *) ln -s "$e" "$GATED/${e##*/}" ;; esac
    done
    for e in "$PREFIX"/bin/*; do
        case "${e##*/}" in nextpnr-himbaechel|nextpnr-xilinx) gate_wrapper "$REAL_NPNR" "$GATED/bin/${e##*/}" ;;
            *) ln -s "$e" "$GATED/bin/${e##*/}" ;; esac
    done
    gate_wrapper "$OLD_NPNR" "$GATED_OLD_NPNR"
    sed "s#$PREFIX#$GATED#g" "$PREFIX/env.sh" > "$GATED/env.sh"
}

st_install() {
    stage_cmd install bash "$HERE/install.sh" --run --prefix "$PREFIX" --cache "$CACHE" --jobs "$JOBS" --devices "$DEVICES" &&
        { [ "$DRY_RUN" = 1 ] || { grep -E 'WARNING|sha256|plugin ' "$LOGS/install.log" || true; [ -x "$REAL_NPNR" ] &&
            ! grep -q 'WARNING .*chipdb.* differs from' "$LOGS/install.log"; }; }
}

series_am() {
    local name=$1 src="$CACHE/src/$1" tmp rev ok=0
    rev="$(awk -v s="[$name]" '/^\[/ {i = ($0 == s); next} i && $1 == "rev" {gsub(/"/, "", $3); print $3; exit}' "$HERE/sources.toml")"
    tmp="$(mktemp -d "$WORK/series.XXXX")"
    git -C "$src" worktree add -q --detach "$tmp/w" "$rev" || return 1
    if git -C "$tmp/w" -c user.name=ofx -c user.email=ofx@localhost am -q "$HERE/patches/$2"/[0-9]*.patch; then
        local tree n
        tree="$(git -C "$tmp/w" rev-parse 'HEAD^{tree}')"
        n="$(git -C "$tmp/w" rev-list --count "HEAD" "^$rev")"
        if [ "$tree" = "$(cat "$HERE/patches/$2/TREE")" ]; then echo "PASS $name: $n patches apply with git am on $rev, tree $tree = TREE"
        else echo "FAIL $name: tree $tree differs from TREE $(cat "$HERE/patches/$2/TREE")"; ok=1; fi
    else
        echo "FAIL $name: git am stopped"; git -C "$tmp/w" am --abort; ok=1
    fi
    git -C "$src" worktree remove --force "$tmp/w"
    rm -rf "$tmp"
    return $ok
}

st_series() {
    [ "$DRY_RUN" = 1 ] && { echo "[dry] git am install/patches/{nextpnr,yosys,openfpgaloader} on the pinned revs, compare with TREE"; return 0; }
    { series_am nextpnr nextpnr && series_am yosys yosys && series_am openfpgaloader openfpgaloader; } > "$LOGS/series.log" 2>&1
    local rc=$?
    cat "$LOGS/series.log"
    return $rc
}

nightly_chipdb() {
    local w="$WORK/nightly" src="$CACHE/src/nextpnr" rev p want got fam=artix7
    rev="$(awk '/^\[/ {i = ($0 == "[nextpnr]"); next} i && $1 == "rev" {gsub(/"/, "", $3); print $3; exit}' "$HERE/sources.toml")"
    want="$(awk -v d="$NIGHTLY_DEV" '/^\[/ {i = ($0 == "[chipdb-sha256-nightly]"); next} i && $1 == d {gsub(/"/, "", $3); print $3; exit}' "$HERE/sources.toml")"
    rm -rf "$w"
    mkdir -p "$w"
    git -C "$src" worktree prune
    git -C "$src" worktree add -q --detach "$w/src" "$rev" || return 1
    for p in "$HERE"/patches/nextpnr/[0-9]*.patch; do
        case " $NIGHTLY_SKIP " in *" ${p##*/} "*) echo "skipped ${p##*/}"; continue ;; esac
        git -C "$w/src" apply --whitespace=nowarn "$p" || return 1
    done
    env PYTHONDONTWRITEBYTECODE=1 "$PREFIX/env/bin/python3" "$w/src/himbaechel/uarch/xilinx/gen/xilinx_gen.py" \
        --xray "$CACHE/src/prjxray-db/$fam" --device "$NIGHTLY_DEV" --metadata "$CACHE/src/nextpnr-xilinx-meta/$fam" \
        --bba "$w/chipdb.bba" > "$w/gen.log" 2>&1 || return 1
    "$PREFIX/bin/bbasm" --le "$w/chipdb.bba" "$w/chipdb-$NIGHTLY_DEV.bin" || return 1
    rm -f "$w/chipdb.bba"
    git -C "$src" worktree remove --force "$w/src"
    got="$(sha256sum "$w/chipdb-$NIGHTLY_DEV.bin" | cut -d' ' -f1)"
    if [ -n "$want" ] && [ "$got" = "$want" ]; then
        echo "PASS the stock chipdb without $NIGHTLY_SKIP is the openXC7 nightly's: sha256 $got"
    else
        echo "FAIL the stock chipdb without $NIGHTLY_SKIP: sha256 $got, the nightly's is ${want:-not in sources.toml}"
        return 1
    fi
}

fresh_work() {
    [ "$DRY_RUN" = 1 ] || [ "${REGRESS_KEEP_WORK:-0}" = 1 ] || [ ! -e "$1" ] && return 0
    rm -rf "${1:?}.prev" && mv "$1" "$1.prev" && echo "   moved the previous run's $1 to $1.prev"
}

st_noop() {
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] $WORK/nightly/chipdb-$NIGHTLY_DEV.bin: the generator without $NIGHTLY_SKIP, sha256 = [chipdb-sha256-nightly]"
    else
        nightly_chipdb > "$LOGS/noop_nightly.log" 2>&1 || { cat "$LOGS/noop_nightly.log"; return 1; }
        tail -1 "$LOGS/noop_nightly.log"
    fi
    fresh_work "$WORK/noop"
    stage_cmd noop python3 "$HERE/noop_check.py" --run --candidate "$NPNR" \
        --candidate-chipdb "$WORK/nightly/chipdb-$NIGHTLY_DEV.bin" \
        --candidate-db "$DB" --out "$WORK/noop" --only $NOOP_DESIGNS
    local rc=$?
    [ "$DRY_RUN" = 1 ] || tail -1 "$LOGS/noop.log"
    return $rc
}

st_defaults() {
    fresh_work "$WORK/defaults"
    stage_cmd defaults env OFX_PREFIX="$PREFIX" OFX_MAX_NEXTPNR="$MAX_NEXTPNR" python3 "$HERE/defaults_noop.py" --run --prefix "$PREFIX" \
        --out "$WORK/defaults"
    local rc=$?
    [ "$DRY_RUN" = 1 ] || grep -E '^(PASS|FAIL|==)' "$LOGS/defaults.log"
    rebuild_case ctl2d ctl2d_regress.sh "$CTL2D_OLD_REV" || rc=1
    rebuild_case synth_gate synth_gate_regress.sh "$GATE_OLD_REV" || rc=1
    stage_cmd cal_parts python3 "$HERE/cal_parts_check.py" --prefix "$PREFIX" || rc=1
    [ "$DRY_RUN" = 1 ] || grep -E '^(PASS|FAIL|==)' "$LOGS/cal_parts.log"
    return $rc
}

rebuild_case() {
    local name=$1 script=$2 old=$3 w="$WORK/defaults/$1" rc=0
    echo "$name: old revision ${old:-?} (the last installed release)"
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] git worktree of ${old:-?} in $w/old linked to $GATED; install/$script --old $w/old --new <copy of $REPO>"
        return 0
    fi
    if [ -z "$old" ]; then
        echo "FAIL $name: no old revision (PREV_RELEASE_REV unset)"
        return 1
    fi
    git -C "$REPO" worktree add -q --detach "$w/old" "$old" || return 1
    mkdir -p "$w/new"
    cp -a "$REPO/bin" "$REPO/ofx" "$REPO/flow" "$REPO/designs" "$REPO/boards" "$REPO/VERSION" "$REPO/install" "$w/new/"
    find "$w/new" -name __pycache__ -prune -exec rm -rf {} +
    for r in old new; do bash "$HERE/link_repo.sh" --run --prefix "$GATED" --repo "$w/$r" > "$LOGS/${name}_link_$r.log" || rc=1; done
    stage_cmd "$name" env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" OFX_MAX_NEXTPNR="$MAX_NEXTPNR" \
        bash "$HERE/$script" --old "$w/old" --new "$w/new" --work "$w/work" --run || rc=1
    grep -E '^(PASS|FAIL|==)' "$LOGS/$name.log" | cut -c1-300
    git -C "$REPO" worktree remove --force "$w/old"
    return $rc
}

st_smoke() {
    fresh_work "$WORK/smoke"
    stage_cmd smoke bash "$HERE/smoke_test.sh" --run --prefix "$GATED" --work "$WORK/smoke"
    local rc=$?
    [ "$DRY_RUN" = 1 ] || grep -E '^(PASS|FAIL|INFO|==)' "$LOGS/smoke.log" | cut -c1-240
    return $rc
}

st_smoke_rvpr() {
    fresh_work "$WORK/smoke_rvpr"
    stage_cmd smoke_rvpr env PR_DESIGN=rv_pr PR_VARIANT=router bash "$HERE/smoke_test.sh" --run --prefix "$GATED" \
        --work "$WORK/smoke_rvpr"
    local rc=$?
    [ "$DRY_RUN" = 1 ] || grep -E '^(PASS|FAIL|INFO|==)' "$LOGS/smoke_rvpr.log" | cut -c1-240
    return $rc
}

st_revalidate() {
    fresh_work "$WORK/reval"
    stage_cmd revalidate env MAX_NEXTPNR="$MAX_NEXTPNR" bash "$HERE/revalidate.sh" --run --prefix "$GATED" --work "$WORK/reval" \
        --designs "$REVAL_DESIGNS"
    local rc=$?
    [ "$DRY_RUN" = 1 ] || cat "$LOGS/revalidate.log"
    return $rc
}

st_identity() {
    local w="$WORK/identity" side npnr rc=0
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] read $WORK/noop/summary_${NOOP_DESIGNS// /_}.json for $IDENTITY"
        echo "[dry] in $w: build_pr_native --design $ID_DESIGN --variant $ID_VARIANT --rms $ID_RMS from RTL twice, with $OLD_NPNR (old) and $NPNR (new); cmp every .frames"
        return 0
    fi
    identity_recorded || rc=1
    fresh_work "$w"
    mkdir -p "$w"
    cp -a "$REPO/flow" "$REPO/designs" "$w/"
    find "$w/flow" -name __pycache__ -prune -exec rm -rf {} +
    NATIVE_VARIANTS=" " bash "$HERE/link_repo.sh" --run --prefix "$GATED" --repo "$w" > "$LOGS/identity_link.log"
    for side in old new; do
        npnr="$NPNR"
        [ "$side" = old ] && npnr="$GATED_OLD_NPNR"
        mkdir -p "$w/build/nextpnr-build/$ID_VARIANT"
        ln -sfn "$npnr" "$w/build/nextpnr-build/$ID_VARIANT/nextpnr-himbaechel"
        stage_cmd "identity_$side" env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" bash -c \
            "cd '$w' && python3 flow/build_pr_native.py --design $ID_DESIGN --variant $ID_VARIANT --rms $ID_RMS --out build/identity/$side --run" || rc=1
    done
    python3 - "$w/build/identity/old" "$w/build/identity/new" "$EXPECTED_FASM" <<'PY' | tee -a "$LOGS/identity.log" || rc=1
import sys
from pathlib import Path
old, new, expected = Path(sys.argv[1]), Path(sys.argv[2]), set(sys.argv[3].split())


def fasm(p):
    return {l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")} if p.exists() else set()


bad = n = 0
for f in sorted(old.rglob("*.frames")):
    rel = f.relative_to(old)
    g = new / rel
    n += 1
    if f.stat().st_size and g.exists() and f.read_bytes() == g.read_bytes():
        print(f"PASS {rel.parent}: .frames identical (old {f}, new {g})")
        continue
    a, b = fasm(g.with_suffix(".fasm")), fasm(f.with_suffix(".fasm"))
    extra = sorted("+" + x for x in a - b) + sorted("-" + x for x in b - a)
    if a and b and g.exists() and g.stat().st_size and set(extra) <= expected:
        print(f"PASS {rel.parent}: .frames differ only by {' '.join(extra)}")
    else:
        bad += 1
        print(f"FAIL {rel.parent}: {len(extra)} FASM lines differ (e.g. {' '.join(extra[:3])})")
print(f"{n - bad}/{n} from-RTL builds identical apart from {sorted(expected)}")
sys.exit(1 if bad or not n else 0)
PY
    return $rc
}

st_dsp() {
    local w="$WORK/dsp" rc=0 cases
    cases="basic_u signed_pipe wide_mixed wide_en wide_rst wide_rst1 wide_init wide_fanout init1_slice init1_in fanout
           ab_shared enable rst_en async_rst preadd preadd_shared acc macc_c neg_edge mixed_edge two_clk two_clk_in
           cascade2 inv_dsp clkpol_inv clkpol_neg_inv clkpol_rise xneg_inv"
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] flow/dsp_pipeline_check.py --prefix $PREFIX --out $w/cases --cases <29 cases>"
        echo "[dry] flow/dsp_mul_lockstep.py --prefix $PREFIX --out $w/lockstep (rv_mul rv_big; ofx/defaults.py of $REPO)"
        echo "[dry] git worktree of ${DSP_OLD_REV:-?} in $w/old linked to $GATED; install/dsp_default_rebuild.sh --old $w/old --new <copy of $REPO>"
        return 0
    fi
    fresh_work "$w"
    mkdir -p "$w"
    stage_cmd dsp_cases python3 "$REPO/flow/dsp_pipeline_check.py" --prefix "$PREFIX" --out "$w/cases" --cases $cases || rc=1
    tail -1 "$LOGS/dsp_cases.log"
    stage_cmd dsp_lockstep python3 "$REPO/flow/dsp_mul_lockstep.py" --prefix "$PREFIX" --out "$w/lockstep" || rc=1
    grep -E '^(PASS|FAIL)' "$LOGS/dsp_lockstep.log" | cut -c1-300
    if [ -z "${DSP_OLD_REV:-}" ]; then
        echo "FAIL dsp_rebuild: DSP_OLD_REV (a commit with the previous dsp_pipeline default) is not set"
        return 1
    fi
    git -C "$REPO" worktree add -q --detach "$w/old" "$DSP_OLD_REV" || return 1
    mkdir -p "$w/new"
    cp -a "$REPO/bin" "$REPO/ofx" "$REPO/flow" "$REPO/designs" "$REPO/boards" "$REPO/VERSION" "$REPO/install" "$w/new/"
    find "$w/new" -name __pycache__ -prune -exec rm -rf {} +
    for r in old new; do bash "$HERE/link_repo.sh" --run --prefix "$GATED" --repo "$w/$r" > "$LOGS/dsp_link_$r.log" || rc=1; done
    stage_cmd dsp_rebuild env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" bash "$HERE/dsp_default_rebuild.sh" \
        --old "$w/old" --new "$w/new" --work "$w/rebuild" --run || rc=1
    grep -E '^(PASS|FAIL|old|new|again)' "$LOGS/dsp_rebuild.log"
    git -C "$REPO" worktree remove --force "$w/old"
    return $rc
}

identity_recorded() {
    python3 - "$WORK/noop/summary_${NOOP_DESIGNS// /_}.json" $IDENTITY <<'PY' | tee "$LOGS/identity.log"
import json, sys
rows = json.load(open(sys.argv[1]))
ok = {"identical", "identical-to-rerun", "expected-difference", "expected-difference-to-rerun"}
bad = 0
for want in sys.argv[2:]:
    sel = [r for r in rows if r["build"] == want or r["build"].startswith(want + "/")]
    if not sel:
        print(f"FAIL {want}: not in the noop summary")
        bad += 1
    for r in sel:
        extra = " ".join(r.get("fasm_only_candidate", []))
        print(f"{'PASS' if r['result'] in ok else 'FAIL'} {r['build']}: {r['result']}{' (+' + extra + ')' if extra and r['result'] in ok else ''}")
        bad += r["result"] not in ok
sys.exit(1 if bad else 0)
PY
}

st_ofx() {
    local w="$WORK/ofx" rc=0 p
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] in $w: ofx new $OFX_BOARD blinky; ofx build --run with the release defaults and with every option off"
        return 0
    fi
    rm -rf "$w"
    mkdir -p "$w"
    cp -a "$REPO/bin" "$REPO/ofx" "$REPO/flow" "$REPO/designs" "$REPO/boards" "$REPO/VERSION" "$w/"
    find "$w" -name __pycache__ -prune -exec rm -rf {} +
    bash "$HERE/link_repo.sh" --run --prefix "$GATED" --repo "$w" > "$LOGS/ofx_link.log"
    in_ofx() { env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" bash -c "cd '$w' && $1"; }
    in_ofx "python3 bin/ofx new $OFX_BOARD proj/blinky" > "$LOGS/ofx_new.log" 2>&1 || rc=1
    cp -a "$w/proj/blinky" "$w/proj/blinky_off"
    printf '\n[build]\nhardblock_timing = false\ndsp_cascade = false\ndsp_pipeline = false\nasync_reg = false\nclkbuf_keep_buffer_inputs = false\ndsp_init = false\ncarry_di_bypass = false\ncell_timing = "stub"\nplacer = "heap"\nplacer_tuning = false\nsynth_depth = false\ncrit_replace = false\ncrit_bel_repair = false\ncrit_reroute = false\nroute_bundle = false\no5_exit = "off"\nhold_fix = false\n' >> "$w/proj/blinky_off/ofx.toml"
    cp -a "$w/proj/blinky" "$w/proj/blinky_seeds"
    sed -i 's/^seed = 1$/seed = 1\nseeds = 2/' "$w/proj/blinky_seeds/ofx.toml"
    cp -a "$w/proj/blinky" "$w/proj/blinky_miss"
    sed -i 's/-period 10.000/-period 1.000/' "$w/proj/blinky_miss/constraints/blinky.xdc"
    for p in blinky blinky_off blinky_seeds; do
        stage_cmd "ofx_$p" in_ofx "python3 bin/ofx -p proj/$p build --run" || rc=1
    done
    p=eth_xc_undecl
    mkdir -p "$w/proj/$p/constraints"
    grep -Ev '^\s*(set_false_path|set_max_delay|set_clock_groups|set_property\s+INTERNAL_VREF)\b' \
        "$w/designs/eth/arty_eth/nextpnr/digilent_arty.xdc" > "$w/proj/$p/constraints/digilent_arty.xdc"
    printf '[project]\nname = "%s"\ntop = "digilent_arty"\nboard = "%s"\nsources = ["%s", "%s"]\nconstraints = ["constraints/digilent_arty.xdc"]\nseed = 1\nseeds = 1\n' \
        "$p" "$OFX_BOARD" "$w/designs/eth/arty_eth/VexRiscv.v" "$w/designs/eth/arty_eth/digilent_arty.v" > "$w/proj/$p/ofx.toml"
    printf '\n[build]\nhold_fix = false\n' >> "$w/proj/$p/ofx.toml"
    in_ofx "python3 bin/ofx -p proj/$p build --run" > "$LOGS/ofx_$p.log" 2>&1
    in_ofx "python3 bin/ofx -p proj/$p timing" > "$LOGS/ofx_${p}_timing.log" 2>&1
    for q in eth_xc eth_xc_hold; do
        mkdir -p "$w/proj/$q/constraints"
        cp "$w/designs/eth/arty_eth/nextpnr/digilent_arty.xdc" "$w/proj/$q/constraints/"
        printf '[project]\nname = "%s"\ntop = "digilent_arty"\nboard = "%s"\nsources = ["%s", "%s"]\nconstraints = ["constraints/digilent_arty.xdc"]\nseed = 1\nseeds = 1\n' \
            "$q" "$OFX_BOARD" "$w/designs/eth/arty_eth/VexRiscv.v" "$w/designs/eth/arty_eth/digilent_arty.v" > "$w/proj/$q/ofx.toml"
    done
    printf '\n[build]\nhold_fix = false\n' >> "$w/proj/eth_xc/ofx.toml"
    printf '\n[build]\nhold_fix = true\n' >> "$w/proj/eth_xc_hold/ofx.toml"
    for q in eth_xc eth_xc_hold; do
        in_ofx "python3 bin/ofx -p proj/$q build --run" > "$LOGS/ofx_$q.log" 2>&1
    done
    python3 - "$w/proj" "$LOGS/ofx_${p}_timing.log" <<'PY' | tee "$LOGS/ofx_eth_xc_check.log" || rc=1
import sys
from pathlib import Path
root, bad = Path(sys.argv[1]), 0
def log(p):
    f = root / p / "build" / "impl" / "nextpnr.log"
    return f.read_text(errors="replace") if f.exists() else ""
u = log("eth_xc_undecl")
t = Path(sys.argv[2]).read_text(errors="replace")
warn = [l for l in u.splitlines() if "clock crossings through an MMCM / PLL" in l]
checks = [("eth_xc_undecl: nextpnr ran", "Program finished" in u),
          ("eth_xc_undecl: one MMCM / PLL crossing warning", len(warn) == 1),
          ("eth_xc_undecl: it names the PLL reset pair, 1 endpoint",
           bool(warn) and "1 register input(s) on 1 clock pair(s)" in warn[0]
           and "'etherbone_clk' -> 'main_crg_clkin_signal'" in warn[0]),
          ("eth_xc_undecl: a NOT SIGNED OFF slack line in nextpnr's log", "NOT SIGNED OFF" in u),
          ("eth_xc_undecl: ofx timing says NOT SIGNED OFF", "NOT SIGNED OFF" in t),
          ("eth_xc_undecl: check_timing row clock_crossings_not_signed_off is 1",
           "checking clock_crossings_not_signed_off (1)" in t)]
a, h = log("eth_xc"), log("eth_xc_hold")
checks += [("eth_xc: nextpnr ran", "Program finished" in a),
           ("eth_xc: no clock crossing warning", "clock crossings" not in a),
           ("eth_xc: no NOT SIGNED OFF", "NOT SIGNED OFF" not in a),
           ("eth_xc_hold: crossings declared by constraint", "declared asynchronous (by constraint" in h),
           ("eth_xc_hold: none left not modelled", "hold-model: not modelled:" not in h)]
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
    bad += not ok
sys.exit(1 if bad else 0)
PY
    if stage_cmd ofx_blinky_miss in_ofx "python3 bin/ofx -p proj/blinky_miss build --run"; then
        echo "FAIL blinky_miss: the build passed a 1000 MHz clock"
        rc=1
    fi
    python3 - "$w/proj" <<'PY' | tee "$LOGS/ofx_seeds.log" || rc=1
import json, sys
from pathlib import Path
bad = 0
for p, runs, auto in (("blinky", 1, True), ("blinky_seeds", 2, False), ("blinky_miss", 3, True)):
    impl = Path(sys.argv[1]) / p / "build" / "impl"
    try:
        r = json.loads((impl / "seeds.json").read_text())
        k = r["kept"]
        if p == "blinky_miss":
            same = k is None and all(not x["ok"] and x["score"] is not None and x["score"] < 1 for x in r["runs"])
            ok = len(r["runs"]) == runs and r.get("auto") == auto and same
        else:
            same = (impl / "seeds" / f"s{k}" / "blinky.fasm").read_bytes() == (impl / "blinky.fasm").read_bytes()
            ok = len(r["runs"]) == runs and r.get("auto") == auto and same and any(impl.glob("*.bit"))
        print(f"{'PASS' if ok else 'FAIL'} {p}: {len(r['runs'])} run(s) (want {runs}, auto {r.get('auto')}), "
              f"kept seed {k}, " + ("every run misses timing" if p == "blinky_miss" else
                                    f"fasm {'is' if same else 'is NOT'} the kept run's"))
    except (OSError, KeyError, ValueError) as e:
        ok = False
        print(f"FAIL {p}: {e}")
    bad += not ok
sys.exit(1 if bad else 0)
PY
    python3 - "$w/proj/blinky" "$w/proj/blinky_off" "$LOGS/ofx_blinky_off.log" <<'PY' | tee "$LOGS/ofx.log" || rc=1
import json, sys
from pathlib import Path
bad = 0
for d in sys.argv[1:3]:
    impl = Path(d) / "build" / "impl"
    j = impl / "ofx_defaults.json"
    bits = sorted(impl.rglob("*.bit"))
    if not j.exists() or not bits:
        print(f"FAIL {Path(d).name}: no ofx_defaults.json or bitstream under {impl}")
        bad += 1
        continue
    r = json.loads(j.read_text())
    dec = r.get("decision", {})
    print(f"PASS {Path(d).name}: bitstream {bits[0].name}; release {r['release']}; synth {r['synth']!r}; nextpnr args "
          f"{r['nextpnr_args'] + dec.get('nextpnr_args', [])}; chipdb {dec.get('chipdb') or 'default'}; {'; '.join(dec.get('why', []))}")
    if d == sys.argv[2]:
        plain = r["synth"] is None and not r["nextpnr_args"] and not dec.get("nextpnr_args") and not dec.get("chipdb")
        log = Path(sys.argv[3]).read_text()
        cmdline = [l for l in log.splitlines() if "build_openxc7.py" in l]
        extra = [w for l in cmdline for w in ("--synth", "--nextpnr-arg", "--chipdb", "--db-root") if w in l]
        ok = plain and not extra
        print(f"{'PASS' if ok else 'FAIL'} all options off: plain flow ({'no' if not extra else ' '.join(sorted(set(extra)))} "
              f"extra build_openxc7 arguments)")
        bad += not ok
sys.exit(1 if bad else 0)
PY
    local bambu="${OFX_BAMBU:-$REPO/toolchain/bambu/install/bin/bambu}"
    if [ -x "$bambu" ]; then
        mkdir -p "$w/proj/hls_isqrt"
        cp -a "$REPO/examples/hls_isqrt/c" "$REPO/examples/hls_isqrt/src" "$REPO/examples/hls_isqrt/constraints" \
            "$REPO/examples/hls_isqrt/ofx.toml" "$w/proj/hls_isqrt/"
        stage_cmd ofx_hls_sim in_ofx "OFX_BAMBU='$bambu' python3 bin/ofx -p proj/hls_isqrt hls --sim --run" || rc=1
        stage_cmd ofx_hls_build in_ofx "OFX_BAMBU='$bambu' python3 bin/ofx -p proj/hls_isqrt build --run" || rc=1
        if grep -q '^hls sim isqrt: PASS' "$LOGS/ofx_hls_sim.log" && ls "$w/proj/hls_isqrt/build/impl/"*.bit > /dev/null 2>&1; then
            echo "PASS hls_isqrt: $(grep '^hls sim isqrt' "$LOGS/ofx_hls_sim.log" | sed 's/ (.*//'); bitstream $(basename "$w/proj/hls_isqrt/build/impl/"*.bit)" | tee "$LOGS/ofx_hls.log"
        else
            echo "FAIL hls_isqrt: no co-simulation PASS or no bitstream" | tee "$LOGS/ofx_hls.log"; rc=1
        fi
    else
        echo "SKIP hls_isqrt: no Bambu at $bambu (install/bambu.sh)" | tee "$LOGS/ofx_hls.log"
    fi
    return $rc
}

st_cli() {
    local w="$WORK/cli" rc=0 e d n
    if [ "$DRY_RUN" = 1 ]; then
        echo "[dry] in $w (repo copy linked to $GATED): flat $CLI_FLAT: build --run, timing, drc, power, report, program"
        echo "[dry] $CLI_EQUIV_BRAM: build --run, check equiv --from all --negctl --run (INIT and hard-cell pin controls)"
        echo "[dry] flow/dfx_select_test.py (dfx candidate choice on crafted candidate builds)"
        echo "[dry] flow/keepbest_test.py (keep_best ranking, log and key parsing, refusals)"
        echo "[dry] flow/timing_cli_test.py (ofx timing -n / --through on a synthetic report, dfx_argv report options)"
        echo "[dry] flow/dbg_sim_models_test.py, flow/dbg_sim_cells_test.py, flow/dbg_sim_cells2_test.py; debug $CLI_DEBUG: debug insert --run, debug capture --via sim --run ($CLI_HIDE hidden)"
        echo "[dry] dfx $CLI_DFX: dfx build --run, dfx verify --run, timing --dfx, dfx load (dry)"
        return 0
    fi
    rm -rf "$w"
    mkdir -p "$w"
    cp -a "$REPO/bin" "$REPO/ofx" "$REPO/flow" "$REPO/designs" "$REPO/boards" "$REPO/VERSION" "$REPO/host" "$w/" 2>/dev/null
    rsync -a --exclude build "$REPO/examples/" "$w/examples/"
    find "$w" -name __pycache__ -prune -exec rm -rf {} +
    bash "$HERE/link_repo.sh" --run --prefix "$GATED" --repo "$w" > "$LOGS/cli_link.log"
    in_cli() { env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" OFX_MAX_NEXTPNR="$MAX_NEXTPNR" bash -c "cd '$w' && $1"; }
    : > "$LOGS/cli.log"
    cli_step() {
        local tag=$1 cmd=$2 log="$LOGS/cli_$1.log" t0=$SECONDS r
        in_cli "$cmd" > "$log" 2>&1
        r=$?
        printf '%s %-34s exit %d, %4ds  %s\n' "$([ $r = 0 ] && echo PASS || echo FAIL)" "$tag" $r $((SECONDS - t0)) "$cmd" | tee -a "$LOGS/cli.log"
        return $r
    }
    for e in $CLI_FLAT; do
        d="examples/$e"
        cli_step "${e}_build" "python3 bin/ofx -p $d build --run" || { rc=1; continue; }
        n=$(find "$w/$d/build" -name '*.bit' | wc -l)
        [ "$n" -gt 0 ] || { echo "FAIL ${e}: no bitstream under $d/build" | tee -a "$LOGS/cli.log"; rc=1; }
        cli_step "${e}_timing" "python3 bin/ofx -p $d timing --paths 2" || rc=1
        cli_step "${e}_drc" "python3 bin/ofx -p $d drc" || rc=1
        if ! cli_step "${e}_power" "python3 bin/ofx -p $d power"; then
            if grep -q 'no model at' "$LOGS/cli_${e}_power.log"; then
                echo "SKIP ${e}_power: no fitted ofx/power_model.json in the release (known 0.1 gap)" | tee -a "$LOGS/cli.log"
            else
                rc=1
            fi
        fi
        cli_step "${e}_report" "python3 bin/ofx -p $d report" || rc=1
        if [[ " $CLI_EQUIV " == *" $e "* ]]; then
            if [ -x "$w/toolchain/oss-cad-suite/bin/eqy" ]; then
                cli_step "${e}_equiv_synth" "python3 bin/ofx -p $d check equiv --from synth --negctl --run" || rc=1
            else
                echo "SKIP ${e}_equiv_synth: no eqy under toolchain/oss-cad-suite of the linked repo" | tee -a "$LOGS/cli.log"
            fi
        fi
        cli_step "${e}_program_dry" "python3 bin/ofx -p $d program" || rc=1
    done
    for e in $CLI_EQUIV_BRAM; do
        d="examples/$e"
        if [ ! -x "$w/toolchain/oss-cad-suite/bin/eqy" ]; then
            echo "SKIP ${e}_equiv_all: no eqy under toolchain/oss-cad-suite of the linked repo" | tee -a "$LOGS/cli.log"
            continue
        fi
        cli_step "${e}_build" "python3 bin/ofx -p $d build --run" || { rc=1; continue; }
        local modes="synth bits" from=all
        if [ -x "$REPO/toolchain/fasm2bels/venv/bin/python" ]; then
            ln -sfn "$(readlink -f "$REPO/toolchain/fasm2bels")" "$w/toolchain/fasm2bels"
        else
            modes=synth; from=synth
            echo "SKIP ${e}_equiv_bits: no fasm2bels at $REPO/toolchain/fasm2bels (not part of the install): the bitstream-mode check did not run" | tee -a "$LOGS/cli.log"
        fi
        cli_step "${e}_equiv_$from" "python3 bin/ofx -p $d check equiv --from $from --negctl --run" || rc=1
        for m in $modes; do
            f="$w/$d/build/equiv/$m/summary.txt"
            if [ -f "$f" ] && grep -q "^equiv $m $e: PROVEN" "$f"; then
                echo "PASS ${e}_${m}_proven $(grep -o "PROVEN ([^)]*)" "$f" | head -1)" | tee -a "$LOGS/cli.log"
            else
                echo "FAIL ${e}_${m}_proven: no 'equiv $m $e: PROVEN' line in $f" | tee -a "$LOGS/cli.log"; rc=1
            fi
            if [ -f "$f" ] && grep -q 'negative control (.*: detected (counterexample)' "$f"; then
                echo "PASS ${e}_${m}_init_negctl detected" | tee -a "$LOGS/cli.log"
            else
                echo "FAIL ${e}_${m}_init_negctl: no detected INIT control in $f" | tee -a "$LOGS/cli.log"; rc=1
            fi
            if [ -f "$f" ] && grep -q 'negative control, hard-cell pin.*detected (counterexample)' "$f"; then
                echo "PASS ${e}_${m}_pin_negctl detected" | tee -a "$LOGS/cli.log"
            else
                echo "FAIL ${e}_${m}_pin_negctl: no detected hard-cell pin control in $f" | tee -a "$LOGS/cli.log"; rc=1
            fi
        done
    done
    cli_step "dfx_select_unit" "python3 flow/dfx_select_test.py --out '$w/dfx_select_test'" || rc=1
    cli_step "keepbest_unit" "python3 flow/keepbest_test.py --out '$w/keepbest_test'" || rc=1
    cli_step "timing_cli_unit" "python3 flow/timing_cli_test.py" || rc=1
    cli_step "dbg_sim_models_unit" "python3 flow/dbg_sim_models_test.py --out '$w/dbg_sim_models_test'" || rc=1
    cli_step "dbg_sim_cells_unit" "python3 flow/dbg_sim_cells_test.py --out '$w/dbg_sim_cells_test'" || rc=1
    cli_step "dbg_sim_cells2_unit" "python3 flow/dbg_sim_cells2_test.py --out '$w/dbg_sim_cells2_test'" || rc=1
    local hide=0 dbg_seen=" " es args ncap=0
    if unshare -rm true 2>/dev/null; then
        hide=1
    else
        echo "INFO debug steps: no user namespaces (unshare -rm), $CLI_HIDE not hidden" | tee -a "$LOGS/cli.log"
    fi
    hidden() {
        unshare -rm bash -c 'for d in $1; do [ -d "$d" ] && { mount -t tmpfs ofx-hidden "$d" || exit 90; }; done
            shift; exec "$@"' hidden "$CLI_HIDE" "$@"
    }
    dbg_step() {
        local tag=$1 cmd=$2 log="$LOGS/cli_$1.log" t0=$SECONDS r
        if [ $hide = 1 ]; then
            hidden env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" bash -c "cd '$w' && $cmd" > "$log" 2>&1
        else
            in_cli "$cmd" > "$log" 2>&1
        fi
        r=$?
        printf '%s %-34s exit %d, %4ds  %s\n' "$([ $r = 0 ] && echo PASS || echo FAIL)" "$tag" $r $((SECONDS - t0)) "$cmd" | tee -a "$LOGS/cli.log"
        return $r
    }
    if [ -n "$CLI_DEBUG" ] && [ ! -x "$REPO/toolchain/litex/venv/bin/python3" ]; then
        echo "SKIP debug ($CLI_DEBUG): no LiteX venv at $REPO/toolchain/litex (not part of the install)" | tee -a "$LOGS/cli.log"
    elif [ -n "$CLI_DEBUG" ]; then
        ln -sfn "$(readlink -f "$REPO/toolchain/litex")" "$w/toolchain/litex"
        for es in $CLI_DEBUG; do
            e=${es%%:*}; args=""
            [ "$e" != "$es" ] && args=$(echo "${es#*:}" | tr ',' ' ')
            d="examples/$e"
            if [[ "$dbg_seen" != *" $e "* ]]; then
                dbg_seen="$dbg_seen$e "
                dbg_step "${e}_debug_insert" "python3 bin/ofx -p $d debug insert --run" || { rc=1; continue; }
            fi
            ncap=$((ncap + 1))
            dbg_step "${e}_debug_capture$ncap" "python3 bin/ofx -p $d debug capture --via sim $args --run" || rc=1
            if [ -f "$w/$d/build/debug/sim/sim_models.json" ]; then
                echo "     ${e} sim models: $(python3 -c 'import json,sys,collections; c=collections.Counter(json.load(open(sys.argv[1])).values()); print(", ".join(f"{k} {v}" for k, v in sorted(c.items())))' "$w/$d/build/debug/sim/sim_models.json")" | tee -a "$LOGS/cli.log"
            fi
        done
    fi
    for e in $CLI_DFX; do
        d="examples/$e"
        cli_step "${e}_dfx_build" "python3 bin/ofx -p $d dfx build --run" || { rc=1; continue; }
        cli_step "${e}_dfx_verify" "python3 bin/ofx -p $d dfx verify --run" || rc=1
        echo "     ${e} verify: $(grep -c '^PASS' "$LOGS/cli_${e}_dfx_verify.log") PASS, $(grep -c '^FAIL' "$LOGS/cli_${e}_dfx_verify.log") FAIL, $(grep -c '^INFO' "$LOGS/cli_${e}_dfx_verify.log") INFO" | tee -a "$LOGS/cli.log"
        grep -q '^FAIL' "$LOGS/cli_${e}_dfx_verify.log" && rc=1
        cli_step "${e}_timing_dfx" "python3 bin/ofx -p $d timing --dfx" || rc=1
        n=$(find "$w/$d/build" -name '*.check.json' | head -1)
        if [ -n "$n" ]; then
            cli_step "${e}_load_dry" "python3 bin/ofx -p $d dfx load $(basename "${n%.check.json}") --via jtag" || rc=1
        else
            echo "FAIL ${e}: no partial with a .check.json safety record" | tee -a "$LOGS/cli.log"; rc=1
        fi
    done
    local es s k
    for es in $CLI_DFX_SEED; do
        e=${es%%:*}; s=${es#*:}; d="examples/${e}_seed$s"
        rsync -a --exclude build "$w/examples/$e/" "$w/$d/"
        sed -i "s/^seed = .*/seed = $s/" "$w/$d/ofx.toml"
        cli_step "${e}_seed${s}_dfx_build" "python3 bin/ofx -p $d dfx build --run" || { rc=1; continue; }
        n=$(grep -h '^\[run\] nextpnr: ' "$w/$d"/build/dfx/*/*/*.log | wc -l)
        k=$(grep -h '^\[run\] nextpnr: ' "$w/$d"/build/dfx/*/*/*.log | grep -c -- "--seed $s ")
        if [ "$n" -gt 0 ] && [ "$k" = "$n" ]; then
            echo "PASS ${e}_seed${s}_args: all $n nextpnr runs with --seed $s" | tee -a "$LOGS/cli.log"
        else
            echo "FAIL ${e}_seed${s}_args: $k of $n nextpnr runs with --seed $s ([project] seed not passed through)" | tee -a "$LOGS/cli.log"; rc=1
        fi
    done
    echo "== cli: $(grep -c '^PASS' "$LOGS/cli.log") PASS, $(grep -c '^FAIL' "$LOGS/cli.log") FAIL ($(grep -c '^SKIP' "$LOGS/cli.log") of them known-gap SKIPs)" | tee -a "$LOGS/cli.log"
    return $rc
}

native_cmd() {
    case "$1" in
        rv_pr) echo "NAT=build/patched/rv_pr_native/router FORMAL_SKIP_RMS=popc bash flow/native_check.sh" ;;
        rv_b) echo "NAT=build/patched/rv_b_native/router OUT=build/patched/partials/rv_b_native BMO=build/patched/byteman_check/rv_b_native REGION=SLICE_X12Y0:SLICE_X15Y49 TAGP=native_rv_b bash flow/native_check.sh" ;;
        rv_c) echo "NAT=build/patched/rv_c_native/router OUT=build/patched/partials/rv_c_native BMO=build/patched/byteman_check/rv_c_native REGION=SLICE_X12Y75:SLICE_X15Y124 TAGP=native_rv_c bash flow/native_check.sh" ;;
        rv_m) echo "NAT=build/patched/rv_m_native/replay OUT=build/patched/partials/rv_m_native BMO=build/patched/byteman_check/rv_m_native REGION=$M TAGP=native_rv_m FORMAL_TIMEOUT=300 BRAM_RMS='tbl tbl2' R2V_ARGS='--sweep 1024' FORMAL_SKIP_RMS='tbl tbl2' bash flow/native_check.sh" ;;
        rv2) echo "NAT=build/patched/rv2_native/rtkeep OUT=build/patched/partials/rv2/rtkeep BMO=build/patched/rv2_native/byteman/rtkeep TAGP=rv2rt bash flow/native_check_multi.sh" ;;
        rv_ppa|rv_ppt)
            local v=partpin2
            [ "$1" = rv_ppt ] && v=partpin3
            local nat="build/patched/${1}_native/$v"
            echo "NAT=$nat OUT=build/partials/$1 BMO=build/byteman_check/$1 TAGP=native_$1 PARTPINS=$nat/static_pp.json STATIC_PIPS=$nat/static_pp.prerouted SHELLV=$nat/rm_shell_pp.v bash flow/native_check.sh" ;;
    esac
}

st_native() {
    local fail=0 d
    for d in $NATIVE_DESIGNS; do
        stage_cmd "native_$d" env -i HOME="$HOME" LANG=C.UTF-8 PATH="$CLEAN_PATH" bash -c \
            "cd '$WORK/reval' && FORMAL_MEM_KB=$FORMAL_MEM_KB $(native_cmd "$d")" || fail=1
        [ "$DRY_RUN" = 1 ] || echo "   native $d: $(grep -c '^PASS' "$LOGS/native_$d.log") PASS, $(grep -c '^FAIL' "$LOGS/native_$d.log") FAIL"
    done
    return $fail
}

{
echo "== release regression $(cat "$REPO/VERSION" 2>/dev/null): prefix $PREFIX, cache $CACHE, work $WORK, stages '$STAGES'$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN (pass --run)')"
[ "$DRY_RUN" = 1 ] || mkdir -p "$LOGS"
gated=0
for s in $STAGES; do
    declare -F "st_$s" > /dev/null || { echo "unknown stage $s" >&2; exit 2; }
    case "$s" in install|series) ;; *) [ $gated = 1 ] || { make_gated; gated=1; } ;; esac
    echo "== stage $s"
    if "st_$s"; then record "$s" PASS; else record "$s" FAIL; fi
    if [ "$s" = install ] && [ "${STATUS[install]}" = FAIL ]; then echo "install failed; stopping"; break; fi
done
fail=0
echo "== summary"
for s in "${ORDER[@]}"; do
    printf '   %-11s %s\n' "$s" "${STATUS[$s]}"
    [ "${STATUS[$s]}" = PASS ] || fail=1
done
echo "== release regression $([ "$DRY_RUN" = 1 ] && echo 'dry run done' || { [ $fail = 0 ] && echo PASSED || echo FAILED; }); logs in $LOGS"
exit $fail
}
