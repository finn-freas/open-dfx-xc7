"""DSP48E1 register settings: yosys netlist vs nextpnr FASM vs the bitstream (docs/wip/dsp-pipeline-default.md).

For every DSP48E1 of a place_bench run (build/qor/oxc7/<variant>/<design>_p<ns>/s<seed>): the cell's parameters in
the yosys netlist (the netlist the run read) give the prjxray features its DSP48.DSP_<0|1> site must carry
(AREG_<n>, BREG_<n>, ZAREG_2_ACASCREG_1, ZBREG_2_BCASCREG_1, Z<x>REG for every unused register, ZIS_CLK_INVERTED,
A_INPUT / B_INPUT for a cascade input, USE_DPORT); the site comes from the routed JSON (NEXTPNR_BEL). The FASM's
DSP48 features of that site must be exactly these. Then the FASM is assembled (fasm2frames, xc7frames2bit, the
install's prjxray-db) and the bitstream decoded again (flow/bit2fasm.py): its DSP48 features must equal the FASM's
(features without bits in segbits_dsp_*.db cannot appear in a decoded bitstream and are left out of that compare).

  python3 flow/dsp_fasm_check.py RUN_DIR [RUN_DIR ...]        -> prints a line per run, exit 1 on a mismatch
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFIX = Path.home() / "ofx-test" / "prefix"
DB = PREFIX / "share" / "nextpnr" / "external" / "prjxray-db" / "artix7"
PART = "xc7a35tcsg324-1"
REGS = ("ADREG", "ALUMODEREG", "CARRYINREG", "CARRYINSELREG", "CREG", "DREG", "INMODEREG", "MREG", "OPMODEREG", "PREG")


def iv(p, k, d=0):
    v = str(p.get(k, d))
    return int(v, 2) if v and set(v) <= {"0", "1"} else v


def expected(p):
    a, b = iv(p, "AREG", 1), iv(p, "BREG", 1)
    ac, bc = iv(p, "ACASCREG", 1), iv(p, "BCASCREG", 1)
    f = {f"AREG_{a}", f"BREG_{b}"}
    if not (a == 2 and ac == 1):
        f.add("ZAREG_2_ACASCREG_1")
    if not (b == 2 and bc == 1):
        f.add("ZBREG_2_BCASCREG_1")
    for r in REGS:
        if iv(p, r, 1) == 0:
            f.add("Z" + r)
    if iv(p, "IS_CLK_INVERTED", 0) == 0:
        f.add("ZIS_CLK_INVERTED")
    if str(p.get("A_INPUT", "DIRECT")).strip() == "CASCADE":
        f.add("A_INPUT")
    if str(p.get("B_INPUT", "DIRECT")).strip() == "CASCADE":
        f.add("B_INPUT")
    if str(p.get("USE_DPORT", "FALSE")).strip() == "TRUE":
        f.add("USE_DPORT")
    return f


CHECKED = re.compile(r"^(Z?AREG.*|Z?BREG.*|Z(" + "|".join(REGS) + r")|ZIS_CLK_INVERTED|A_INPUT|B_INPUT|USE_DPORT)$")


def site_tiles():
    tg = json.loads((DB / "xc7a50t" / "tilegrid.json").read_text())
    out = {}
    for tile, v in tg.items():
        for site, typ in (v.get("sites") or {}).items():
            if typ == "DSP48E1":
                y = int(re.search(r"Y(\d+)$", site).group(1))
                out[site] = (tile, y % 2)
    return out


def fasm_features(path):
    feats = {}
    for ln in Path(path).read_text().splitlines():
        m = re.match(r"\s*(DSP_[LR]_X\d+Y\d+)\.DSP48\.DSP_([01])\.([A-Z_0-9]+)", ln)
        if m:
            feats.setdefault((m.group(1), int(m.group(2))), set()).add(m.group(3))
    return feats


def bit_features(segbits_tags):
    return {t for t in segbits_tags}


def segbit_tags():
    tags = set()
    for f in ("segbits_dsp_l.db", "segbits_dsp_r.db"):
        for ln in (DB / f).read_text().splitlines():
            m = re.match(r"DSP_[LR]\.DSP48\.DSP_[01]\.([A-Z_0-9]+)", ln)
            if m:
                tags.add(m.group(1))
    return tags


def top_module(j):
    for m in j["modules"].values():
        if str(m.get("attributes", {}).get("top", "0")).strip("0") != "":
            return m
    return next(iter(j["modules"].values()))


def check_run(rd, sites, tags):
    st = json.loads((rd / "status.json").read_text())
    js = Path(st["cmd"][st["cmd"].index("--json") + 1])
    fasm = next(rd.glob("*.fasm"))
    routed = next(rd.glob("*_routed.json"))
    net = {n: c for n, c in top_module(json.loads(js.read_text()))["cells"].items() if c["type"] == "DSP48E1"}
    placed = {n: c for n, c in top_module(json.loads(routed.read_text()))["cells"].items() if "DSP48E1" in c["type"]}
    ff = fasm_features(fasm)
    bad = []
    for n, c in net.items():
        if n not in placed:
            bad.append(f"{n}: not in the routed JSON")
            continue
        site = placed[n]["attributes"]["NEXTPNR_BEL"].split("/")[0]
        key = sites[site]
        got = {f for f in ff.get(key, set()) if CHECKED.match(f)}
        exp = expected(c["parameters"])
        if got != exp:
            bad.append(f"{n} @ {site}: netlist wants {sorted(exp - got)} missing, FASM has extra {sorted(got - exp)}")
    with tempfile.TemporaryDirectory(dir=str(ROOT / "build" / "dq")) as td:
        td = Path(td)
        frames, bit, dec = td / "x.frames", td / "x.bit", td / "x.fasm"
        subprocess.run(f"{PREFIX / 'bin' / 'fasm2frames'} --part {PART} --db-root {DB} {fasm} > {frames}", shell=True,
                       check=True, stderr=subprocess.DEVNULL)
        subprocess.run([str(PREFIX / "bin" / "xc7frames2bit"), f"--part_file={DB / PART / 'part.yaml'}",
                        f"--part_name={PART}", f"--frm_file={frames}", f"--output_file={bit}"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        r = subprocess.run([str(ROOT / "toolchain" / "openxc7" / "libexec" / "tabbypy3"), str(ROOT / "flow" / "bit2fasm.py"),
                            "--db-root", str(DB), str(bit), str(dec)], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"bit2fasm failed: {r.stdout[-1500:]}{r.stderr[-1500:]}")
        df = fasm_features(dec)
    for key in sorted(set(ff) | set(df)):
        a = {f for f in ff.get(key, set()) if f in tags}
        b = df.get(key, set())
        if a != b:
            bad.append(f"{key}: FASM vs decoded bitstream: only FASM {sorted(a - b)}, only bits {sorted(b - a)}")
    return len(net), bad


def main():
    sites, tags = site_tiles(), segbit_tags()
    ok = True
    for r in sys.argv[1:]:
        n, bad = check_run(Path(r), sites, tags)
        ok &= not bad
        print(f"{'PASS' if not bad else 'FAIL'} {r}: {n} DSP48E1, " + ("netlist = FASM = bitstream" if not bad else "; ".join(bad)))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
