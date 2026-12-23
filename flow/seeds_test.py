import argparse
import contextlib
import io
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flow"))
sys.path.insert(0, str(ROOT))
import build_openxc7 as NEW

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
seed = a[a.index("--seed") + 1]
spec = json.loads(os.environ["FAKE_SPEC"])[seed]
mhz, rc, hold, fin = spec
def opt(k):
    for i, x in enumerate(a):
        if x == "-o" and a[i + 1].startswith(k + "="):
            return a[i + 1].split("=", 1)[1]
    return None
if fin:
    open(a[a.index("--write") + 1], "w").write(f"routed {seed}\n")
    open(opt("fasm"), "w").write(f"fasm {seed}\n")
    open(a[a.index("--report") + 1], "w").write(json.dumps({"seed": seed}) + "\n")
    if mhz is not None:
        st = "PASS" if mhz >= 100 else "FAIL"
        print(f"{'Info' if st == 'PASS' else 'ERROR'}: Max frequency for clock 'clk': {mhz:.2f} MHz ({st} at 100.00 MHz)")
    if hold is not None:
        print(f"Info: Hold-fix verdict: {hold} hold violation(s) remain.")
    print("Info: Program finished normally.")
else:
    print("Info: placing")
sys.exit(rc)
'''


def load_ref(ref, work):
    src = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:flow/build_openxc7.py"], capture_output=True,
                         text=True, check=True).stdout
    p = work / "build_openxc7_ref.py"
    p.write_text(src)
    spec = importlib.util.spec_from_file_location("build_openxc7_ref", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(mod, work, name, spec, n=3, auto=True, parallel=False, mem=None, **flags):
    out = work / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    fake = work / "nextpnr-fake"
    if not fake.exists():
        fake.write_text(FAKE)
        fake.chmod(0o755)
    os.environ["FAKE_SPEC"] = json.dumps({str(k): v for k, v in spec.items()})
    a = argparse.Namespace(keep_best_seeds=None, seed=1, seeds=n, seeds_auto=auto, part="xc7a50tcsg324-1", freq=100,
                           seeds_parallel=parallel, **flags)
    orig = getattr(mod, "mem_available_kb", None)
    if mem is not None:
        mod.mem_available_kb = lambda: mem
    msg = None
    try:
        mod.best_of_seeds(a, str(fake), work / "t.json", work / "t.xdc", "t", out, [], None, False)
    except SystemExit as e:
        msg = str(e)
    finally:
        if orig is not None:
            mod.mem_available_kb = orig
    return out, msg


def tree(out):
    return {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}


INSTALLED = ("t_routed.json", "t.fasm", "report.json", "nextpnr.log", "nextpnr.rc")


def installed(out):
    return {n: (out / n).read_bytes() if (out / n).exists() else None for n in INSTALLED}


def seeds_doc(out):
    return json.loads((out / "seeds.json").read_text())


MET1 = {1: [120, 0, 0, True], 2: [130, 0, 0, True], 3: [125, 0, 0, True]}
MISS1_MET3 = {1: [90, 1, 0, True], 2: [95, 1, 0, True], 3: [105, 0, 0, True]}
MISS1_MET23 = {1: [90, 1, 0, True], 2: [101, 0, 0, True], 3: [110, 0, 0, True]}
CRASH1_MET2 = {1: [0, 139, None, False], 2: [101, 0, 0, True], 3: [99, 1, 0, True]}
NOREPORT1 = {1: [None, 0, None, True], 2: [130, 0, 0, True], 3: [125, 0, 0, True]}
ALLMISS = {1: [90, 1, 0, True], 2: [97, 1, 0, True], 3: [95, 1, 0, True]}
ALLMISS_HOLD = {1: [90, 1, 0, True], 2: [105, 1, 2, True], 3: [95, 1, 0, True]}
ALLHOLD = {1: [90, 1, 3, True], 2: [97, 1, 1, True], 3: [99, 1, 2, True]}
ALLCRASH = {1: [0, 139, None, False], 2: [0, 139, None, False], 3: [0, 139, None, False]}

SAME_CASES = [("met1", MET1, True), ("miss1_met3", MISS1_MET3, True), ("miss1_met23", MISS1_MET23, True),
              ("crash1_met2", CRASH1_MET2, True), ("met1_numeric", MET1, False),
              ("miss1_met3_numeric", MISS1_MET3, False), ("allcrash", ALLCRASH, True)]


def check_same(ref, work):
    for name, spec, auto in SAME_CASES + [("noreport1", NOREPORT1, True)]:
        o1, m1 = run(ref, work / "ref", name, spec, auto=auto)
        o2, m2 = run(NEW, work / "new", name, spec, auto=auto)
        assert (m1 or "").replace(str(work / "ref"), str(work / "new")) == (m2 or ""), (name, m1, m2)
        assert tree(o1) == tree(o2), (name, sorted(tree(o1)), sorted(tree(o2)))
    o, m = run(NEW, work / "new", "met1", MET1)
    assert seeds_doc(o)["kept"] == 1 and [r["seed"] for r in seeds_doc(o)["runs"]] == [1]
    o, m = run(NEW, work / "new", "miss1_met3", MISS1_MET3)
    assert m is None and seeds_doc(o)["kept"] == 3 and "missed" not in seeds_doc(o)


def check_allmiss(ref, work):
    for name, spec, auto, want, rc in (("allmiss", ALLMISS, True, 2, "1"), ("allmiss_hold", ALLMISS_HOLD, True, 3, "1"),
                                       ("allhold", ALLHOLD, True, 2, "1"), ("allmiss_numeric", ALLMISS, False, 2, "1")):
        o1, m1 = run(ref, work / "ref", name, spec, auto=auto)
        o, m = run(NEW, work / "new", name, spec, auto=auto)
        if m1 and "no seed met timing" in m1:
            assert m1.replace(str(work / "ref"), str(work / "new")) == m and tree(o1) == tree(o), (name, m1, m)
        else:
            assert m1 and "failed for every seed" in m1 and not (o1 / "t.fasm").exists(), (name, m1)
        assert m and f"no seed met timing; kept seed {want}, the best of 3" in m, (name, m)
        assert (o / "t.fasm").read_text() == f"fasm {want}\n", name
        assert (o / "t_routed.json").read_text() == f"routed {want}\n", name
        assert (o / "nextpnr.rc").read_text().strip() == rc, name
        assert (o / "nextpnr.log").read_bytes() == (o / "seeds" / f"s{want}" / "nextpnr.log").read_bytes()
        doc = seeds_doc(o)
        assert doc["kept"] == want and doc["missed"] is True and len(doc["runs"]) == 3, (name, doc)
        for s in (1, 2, 3):
            assert (o / "seeds" / f"s{s}" / "t.fasm").exists() == (s == want), (name, s)
        assert not NEW.nextpnr_done(o, o / "t.fasm"), "a kept missed seed must run again on the next build"
    o, m = run(NEW, work / "new", "allhold", ALLHOLD)
    assert "1 hold violation(s) left" in m, m


def check_parallel(ref, work):
    big, small = 64 * 1024 * 1024, 1024
    o1, _ = run(ref, work / "ref", "met1", MET1)
    o, m = run(NEW, work / "new", "met1_par", MET1, parallel=True, mem=big)
    assert m is None and installed(o) == installed(o1), "parallel, seed 1 met: seed 1 kept"
    assert [r["seed"] for r in seeds_doc(o)["runs"]] == [1, 2, 3] and seeds_doc(o)["kept"] == 1
    for s in (2, 3):
        assert not (o / "seeds" / f"s{s}" / "t.fasm").exists() and (o / "seeds" / f"s{s}" / "nextpnr.log").exists()
    for name, spec in (("miss1_met3", MISS1_MET3), ("miss1_met23", MISS1_MET23), ("crash1_met2", CRASH1_MET2),
                       ("noreport1", NOREPORT1)):
        o1, m1 = run(ref, work / "ref", name, spec)
        o, m = run(NEW, work / "new", name + "_par", spec, parallel=True, mem=big)
        assert m == m1 and installed(o) == installed(o1), name
        assert seeds_doc(o)["kept"] == seeds_doc(o1)["kept"], name
    o1, m1 = run(NEW, work / "new", "allmiss", ALLMISS)
    o, m = run(NEW, work / "new", "allmiss_par", ALLMISS, parallel=True, mem=big)
    assert installed(o) == installed(o1) and m.replace("allmiss_par", "allmiss") == m1, (m, m1)
    o1, _ = run(ref, work / "ref", "met1", MET1)
    o, m = run(NEW, work / "new", "met1", MET1, parallel=True, mem=small)
    assert tree(o) == tree(o1), "parallel without the memory: the build of seeds = auto"
    o, m = run(NEW, work / "new", "met1", MET1, parallel=True, mem=None)
    assert NEW.mem_available_kb() is None or m is None
    js = work / "new" / "t.json"
    js.write_text("x" * 2048)
    keep = NEW.CONFIG["seed_mem_per_json_kb"]
    try:
        assert NEW.seed_mem_kb(js) == NEW.CONFIG["seed_mem_kb"], "a small netlist: 2 GB per nextpnr"
        NEW.CONFIG["seed_mem_per_json_kb"] = 8 * 1024 * 1024
        assert NEW.seed_mem_kb(js) == 16 * 1024 * 1024
        o, m = run(NEW, work / "new", "met1_bignl", MET1, parallel=True, mem=40 * 1024 * 1024)
        assert m is None and [r["seed"] for r in seeds_doc(o)["runs"]] == [1], "3 x 16 GB + 2 GB > 40 GB: one at a time"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            o, m = run(NEW, work / "new", "met1_bignl_fm", MISS1_MET3, mem=40 * 1024 * 1024, fmax_mode=True)
        assert m is None and [r["seed"] for r in seeds_doc(o)["runs"]] == [1, 2, 3]
        assert "51200 MB, seed 1 runs alone first" in buf.getvalue(), buf.getvalue()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run(NEW, work / "new", "met1_bignl_fm", MISS1_MET3, mem=60 * 1024 * 1024, fmax_mode=True)
        assert "all 3 seeds at once" in buf.getvalue(), buf.getvalue()
    finally:
        NEW.CONFIG["seed_mem_per_json_kb"] = keep
        js.unlink()


def check_bitstream_on_miss(ref, work):
    for name, spec, auto in SAME_CASES + [("noreport1", NOREPORT1, True)]:
        o1, m1 = run(ref, work / "ref", name, spec, auto=auto)
        o2, m2 = run(NEW, work / "new", name, spec, auto=auto, bitstream_on_miss=True)
        assert (m1 or "").replace(str(work / "ref"), str(work / "new")) == (m2 or ""), (name, m1, m2)
        assert tree(o1) == tree(o2), (name, sorted(tree(o1)), sorted(tree(o2)))
    for name, spec, auto, want in (("allmiss", ALLMISS, True, 2), ("allmiss_hold", ALLMISS_HOLD, True, 3),
                                   ("allmiss_numeric", ALLMISS, False, 2)):
        o, m = run(NEW, work / "new", name + "_bom", spec, auto=auto, bitstream_on_miss=True)
        assert m is None, (name, m)
        assert (o / "t.fasm").read_text() == f"fasm {want}\n" and (o / "nextpnr.rc").read_text().strip() == "1", name
        miss = NEW.keepbest.timing_miss(o, o / "t.fasm")
        assert miss and abs(miss["score"] - {2: 0.97, 3: 0.95}[want]) < 1e-9, (name, miss)
        assert seeds_doc(o)["missed"] is True and seeds_doc(o)["kept"] == want
        w = NEW.keepbest.miss_warning(miss)
        assert w.startswith("CRITICAL WARNING: timing not met (achieved ") and "target 100.00 MHz" in w, w
        assert w.endswith("bitstream written anyway"), w
    for name, spec in (("allhold", ALLHOLD), ("allcrash", ALLCRASH)):
        o1, m1 = run(NEW, work / "new", name, spec)
        o2, m2 = run(NEW, work / "new2", name, spec, bitstream_on_miss=True)
        assert m1 and m2 and m1.replace(str(work / "new"), str(work / "new2")) == m2, (name, m1, m2)
        assert NEW.keepbest.timing_miss(o2, o2 / "t.fasm") is None, name
    for spec, ret in ((ALLMISS, True), (ALLHOLD, False)):
        out = work / "new" / f"kb_{ret}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        os.environ["FAKE_SPEC"] = json.dumps({str(k): v for k, v in spec.items()})
        a = argparse.Namespace(keep_best_seeds=[1, 2, 3], seed=1, seeds=3, seeds_auto=False, part="xc7a50tcsg324-1",
                               freq=100, seeds_parallel=False, bitstream_on_miss=True)
        try:
            NEW.best_of_seeds(a, str(work / "new" / "nextpnr-fake"), work / "t.json", work / "t.xdc", "t", out, [],
                              None, False)
            m = None
        except SystemExit as e:
            m = str(e)
        assert (m is None) == ret, (ret, m)
        assert (out / "t.fasm").read_text() == "fasm 2\n" and json.loads((out / "keep_best.json").read_text())["winner"]


def check_fmax(ref, work):
    big, small = 64 * 1024 * 1024, 1024
    for name, spec, want in (("met1", MET1, 2), ("miss1_met3", MISS1_MET3, 3), ("allmiss", ALLMISS, 2),
                             ("crash1_met2", CRASH1_MET2, 2), ("allmiss_hold", ALLMISS_HOLD, 3),
                             ("noreport1", NOREPORT1, 2)):
        kept = set()
        for mem in (big, small):
            o, m = run(NEW, work / "new", f"fm_{name}_{mem}", spec, parallel=False, mem=mem, fmax_mode=True)
            doc = seeds_doc(o)
            assert m is None and doc["kept"] == want and doc["fmax_mode"] is True, (name, mem, m, doc)
            assert [r["seed"] for r in doc["runs"]] == [1, 2, 3], (name, mem, doc)
            assert (o / "nextpnr.rc").read_text().strip() == str(spec[want][1]), (name, mem)
            assert (o / "t.fasm").read_text() == f"fasm {want}\n"
            kept.add((o / "t.fasm").read_bytes())
        assert len(kept) == 1, name
    o, m = run(NEW, work / "new", "fm_allhold", ALLHOLD, mem=big, fmax_mode=True)
    assert m and "no seed met timing" in m and "hold violation(s) left" in m, m
    assert NEW.keepbest.timing_miss(o, o / "t.fasm") is None
    o, m = run(NEW, work / "new", "fm_allcrash", ALLCRASH, mem=big, fmax_mode=True)
    assert m and "failed for every seed" in m, m
    o1, m1 = run(ref, work / "ref", "met1_numeric", MET1, auto=False)
    o, m = run(NEW, work / "new", "fm_met1_numeric", MET1, auto=False, fmax_mode=True)
    assert m is None and installed(o) == installed(o1)
    o, m = run(NEW, work / "new", "fm_allmiss_numeric", ALLMISS, auto=False, fmax_mode=True)
    assert m is None and seeds_doc(o)["kept"] == 2 and "missed" not in seeds_doc(o)
    from ofx import reports
    d = work / "new" / "fm_xdcwarn"
    d.mkdir(parents=True, exist_ok=True)
    (d / "nextpnr.log").write_text("Warning: Clock net 'clk' has no timing constraint and will be timed at the "
                                   "default 500.00 MHz.\nWarning: XDC: get_ports matched no objects (on line 3)\n")
    w = reports.xdc_warnings(d)
    assert w[0][0] and "has no timing constraint" in w[0][1] and w[1][0], w
    (d / "fmax_mode.json").write_text("{}\n")
    w = reports.xdc_warnings(d)
    assert w[0] == (False, "clock 'clk' has no constraint: as fast as possible mode, timed at the nominal 500.00 MHz "
                           "target (not a requirement)") and w[1][0], w
    from ofx import cli
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.fmax_off_note(d)
    assert buf.getvalue() == "", buf.getvalue()
    (d / NEW.CONFIG["fmax_off_record"]).write_text("x.xdc has a create_clock (a GT output clock derived from the "
                                                   "netlist)\n")
    with contextlib.redirect_stdout(buf):
        cli.fmax_off_note(d)
    assert buf.getvalue().startswith("ofx: as fast as possible mode turned off: x.xdc has a create_clock") and \
        "exit status 3" in buf.getvalue(), buf.getvalue()
    assert cli.CONFIG["fmax_off_record"] == NEW.CONFIG["fmax_off_record"]


def check_keepbest_helpers():
    K = NEW.keepbest
    fm = "Info: Max frequency for clock '{c}': {f:.2f} MHz ({s} at {t:.2f} MHz)\n"
    two = fm.format(c="a", f=90, s="FAIL", t=100) + fm.format(c="b$x:3", f=150, s="PASS", t=100)
    assert K.miss_only(two, 1) and not K.miss_only(two, 0)
    assert not K.miss_only(two + "Info: Hold-fix verdict: 2 hold violation(s) remain.\n", 1)
    assert not K.miss_only(two + "ERROR: something else\n", 1)
    assert not K.miss_only(fm.format(c="a", f=110, s="PASS", t=100), 1)
    w = K.miss_warning({"clocks": {"a": (90.0, 100.0), "b$x:3": (150.0, 100.0)}, "score": 0.9})
    assert w == ("CRITICAL WARNING: timing not met (achieved 90.00 MHz, target 100.00 MHz, clock 'a'); bitstream "
                 "written anyway"), w
    w = K.miss_warning({"clocks": {"a": (90.0, 100.0), "b": (80.0, 125.0)}, "score": 0.64})
    assert "achieved 80.00 MHz, target 125.00 MHz, clock 'b'; 1 more clock(s) missed" in w, w
    assert K.miss_warning({"clocks": {"a": (71.9, 100.0)}, "score": 0.719}) == (
        "CRITICAL WARNING: timing not met (achieved 71.90 MHz, target 100.00 MHz); bitstream written anyway")
    assert K.TIMING_MISS_RC == 3


def project_file(d, proj_extra, build=""):
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "src" / "t.v").write_text("module t(input clk, output q); reg r; always @(posedge clk) r <= ~r; assign q = r; endmodule\n")
    (d / "c.xdc").write_text("")
    (d / "ofx.toml").write_text(f'[project]\nname = "t"\ntop = "t"\npart = "xc7a50tcsg324-1"\nsources = ["src/t.v"]\n'
                                f'constraints = ["c.xdc"]\n{proj_extra}\n[build]\n{build}\n')
    return d / "ofx.toml"


def check_project(work):
    from ofx import project as P
    d = work / "proj"
    pr = P.Project(project_file(d, ""))
    assert pr.seeds_parallel is False and pr.seeds_auto and pr.seeds == 3
    pr = P.Project(project_file(d, "seeds_parallel = true"))
    assert pr.seeds_parallel is True
    pr = P.Project(project_file(d, 'seeds = "auto:2"\nseeds_parallel = true'))
    assert pr.seeds_parallel and pr.seeds == 2
    for extra, build, msg in (("seeds_parallel = 1", "", "true or false"),
                              ('seeds_parallel = "yes"', "", "true or false"),
                              ("seeds = 1\nseeds_parallel = true", "", "applies to seeds"),
                              ("seeds = 3\nseeds_parallel = true", "", "applies to seeds"),
                              ('seeds = "auto:1"\nseeds_parallel = true', "", "applies to seeds"),
                              ("seeds_parallel = true", "keep_best = 2", "applies to seeds")):
        try:
            P.Project(project_file(d, extra, build))
        except P.ProjectError as e:
            assert msg in str(e), (extra, str(e))
        else:
            raise AssertionError(f"accepted {extra!r} {build!r}")
    assert P.Project(project_file(d, "seeds_parallel = false\nseeds = 1")).seeds_parallel is False
    pr = P.Project(project_file(d, ""))
    assert pr.bitstream_on_miss is True and "bitstream_on_miss" not in pr.build_opts
    pr = P.Project(project_file(d, "", "bitstream_on_miss = false"))
    assert pr.bitstream_on_miss is False and "bitstream_on_miss" not in pr.build_opts
    for v in ("1", '"no"'):
        try:
            P.Project(project_file(d, "", f"bitstream_on_miss = {v}"))
        except P.ProjectError as e:
            assert "bitstream_on_miss must be true or false" in str(e), str(e)
        else:
            raise AssertionError(f"accepted bitstream_on_miss = {v}")


def ofx_build(d, run_=True):
    r = subprocess.run([sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(d), "build"] + (["--run"] if run_ else []),
                       cwd=ROOT, capture_output=True, text=True,
                       env=dict(os.environ, OFX_MAX_NEXTPNR=os.environ.get("OFX_MAX_NEXTPNR", "4")))
    return r.returncode, r.stdout + r.stderr


def blinky(work, name, proj_extra, period, build=""):
    d = work / name
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(ROOT / "examples" / "blinky_a50", d, ignore=shutil.ignore_patterns("build"))
    t = (d / "ofx.toml").read_text()
    lines, sec = [], None
    for ln in t.splitlines():
        s = ln.strip()
        if s.startswith("["):
            sec = s
            lines.append(ln)
            if s == "[project]" and proj_extra:
                lines.append(proj_extra)
            continue
        if sec == "[clocks]" and "=" in s and not s.startswith("#"):
            if period is None:
                continue
            k = s.split("=", 1)[0].strip()
            ln = f"{k} = {period}"
        lines.append(ln)
    if build:
        lines += ["", "[build]", build]
    (d / "ofx.toml").write_text("\n".join(lines) + "\n")
    x = d / "constraints" / "blinky_a50.xdc"
    if period is None:
        x.write_text("".join(ln for ln in x.read_text().splitlines(True) if "create_clock" not in ln))
    else:
        x.write_text(x.read_text().replace("-period 10.000", f"-period {period:.3f}"))
    return d


def check_dry(work):
    d = blinky(work, "dry_par", "seeds_parallel = true", 10.0)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--seeds-parallel" in out and "seeds_parallel: all 3 seeds start at once" in out, out[-3000:]
    d = blinky(work, "dry_plain", "", 10.0)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--seeds-parallel" not in out and "seeds_parallel" not in out, out[-3000:]
    assert "--bitstream-on-miss" in out and "--fmax-mode" not in out and "no clock constraint" not in out, out[-3000:]
    d = blinky(work, "dry_off", "", 10.0, "bitstream_on_miss = false")
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--bitstream-on-miss" not in out, out[-3000:]
    d = blinky(work, "dry_free", "", None)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--fmax-mode" in out and "ofx: no clock constraint" in out, out[-3000:]
    assert "all 3 seeds run" in out and "seeds_parallel: all 3 seeds start at once" in out, out[-3000:]
    d = blinky(work, "dry_free1", "seeds = 1", None)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--fmax-mode" in out and "one seed (1)" in out and "--seeds " not in out, out[-3000:]
    d = blinky(work, "dry_comment", "", None)
    x = d / "constraints" / "blinky_a50.xdc"
    x.write_text("# create_clock -period 10 [get_ports clk]\n" + x.read_text())
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--fmax-mode" in out, out[-3000:]
    d = blinky(work, "dry_tomlclk", "", None)
    (d / "ofx.toml").write_text((d / "ofx.toml").read_text().replace("[clocks]", "[clocks]\nclk = 10.0"))
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--fmax-mode" not in out, out[-3000:]


def check_real(work):
    d = blinky(work, "miss", "", 1.0)
    rc, out = ofx_build(d)
    impl = d / "build" / "impl"
    assert rc == 3 and "no seed met timing; kept seed" in out, out[-3000:]
    assert "CRITICAL WARNING: timing not met (achieved " in out and "target 1000.00 MHz" in out, out[-3000:]
    assert "ofx: exit status 3" in out, out[-3000:]
    doc = seeds_doc(impl)
    assert doc["missed"] and len(doc["runs"]) == 3 and doc["kept"] in (1, 2, 3), doc
    k = doc["kept"]
    assert (impl / "blinky_a50.fasm").read_bytes() == (impl / "seeds" / f"s{k}" / "blinky_a50.fasm").read_bytes()
    best = max(r["score"] for r in doc["runs"] if r["score"] is not None)
    assert next(r for r in doc["runs"] if r["seed"] == k)["score"] == best or "hold" in out, doc
    assert (impl / "blinky_a50.bit").exists() and (impl / "blinky_a50.bit").stat().st_size > 100000
    assert (impl / "nextpnr.rc").read_text().strip() == "1"
    d = blinky(work, "miss_par", 'seeds = "auto:2"\nseeds_parallel = true', 1.0)
    rc2, out2 = ofx_build(d)
    impl2 = d / "build" / "impl"
    doc2 = seeds_doc(impl2)
    assert rc2 == 3 and doc2["missed"] and [r["seed"] for r in doc2["runs"]] == [1, 2], out2[-3000:]
    k2 = doc2["kept"]
    assert [r["score"] for r in doc2["runs"]] == [r["score"] for r in doc["runs"][:2]], (doc, doc2)
    if k2 == k:
        assert (impl2 / "blinky_a50.fasm").read_bytes() == (impl / "blinky_a50.fasm").read_bytes()
    d = blinky(work, "miss_off", "seeds = 1", 1.0, "bitstream_on_miss = false")
    rc3, out3 = ofx_build(d)
    impl3 = d / "build" / "impl"
    assert rc3 == 1 and "nextpnr failed" in out3 and "CRITICAL WARNING" not in out3, out3[-3000:]
    assert not (impl3 / "blinky_a50.bit").exists() and (impl3 / "blinky_a50.fasm").exists()
    if k == 1:
        assert (impl3 / "blinky_a50.fasm").read_bytes() == (impl / "blinky_a50.fasm").read_bytes()
    d = blinky(work, "miss1", "seeds = 1", 1.0)
    rc4, out4 = ofx_build(d)
    impl4 = d / "build" / "impl"
    assert rc4 == 3 and "CRITICAL WARNING: timing not met" in out4 and (impl4 / "blinky_a50.bit").exists(), out4[-3000:]
    assert (impl4 / "blinky_a50.fasm").read_bytes() == (impl3 / "blinky_a50.fasm").read_bytes()
    d = blinky(work, "free", "", None)
    rc5, out5 = ofx_build(d)
    impl5 = d / "build" / "impl"
    assert rc5 == 0 and "ofx: no clock constraint" in out5, out5[-3000:]
    assert "no clock constraint: built as fast as possible" in out5 and "CRITICAL WARNING: timing not met" not in out5 \
           and "ofx: exit status" not in out5, out5[-3000:]
    doc5 = seeds_doc(impl5)
    assert doc5["fmax_mode"] and [r["seed"] for r in doc5["runs"]] == [1, 2, 3], doc5
    rec = json.loads((impl5 / "fmax_mode.json").read_text())
    fm = {r["seed"]: min(r["fmax_mhz"].values()) for r in doc5["runs"]}
    assert doc5["kept"] == rec["seed"] and fm[rec["seed"]] == max(fm.values()), (doc5, rec)
    assert (impl5 / "blinky_a50.bit").exists() and "no clock constraint; nominal target" in out5, out5[-3000:]
    rc6, out6 = ofx_build(d)
    assert rc6 == 0 and "[skip] nextpnr" in out6 and "nextpnr seed" not in out6, out6[-3000:]
    print(f"   real: 1 ns kept seed {k} ({best:.3f}); unconstrained Fmax by seed {fm}, kept {doc5['kept']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--real", action="store_true")
    ap.add_argument("--baseline-ref", default="master")
    a = ap.parse_args()
    work = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="seeds_test_"))
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "t.json").write_text("{}\n")
    (work / "t.xdc").write_text("")
    ref = load_ref(a.baseline_ref, work)
    steps = [("same_as_ref", lambda: check_same(ref, work)), ("all_missed", lambda: check_allmiss(ref, work)),
             ("parallel", lambda: check_parallel(ref, work)), ("project", lambda: check_project(work)),
             ("bitstream_on_miss", lambda: check_bitstream_on_miss(ref, work)),
             ("fmax_mode", lambda: check_fmax(ref, work)), ("keepbest_helpers", check_keepbest_helpers),
             ("dry", lambda: check_dry(work))]
    if a.real:
        steps.append(("real", lambda: check_real(work)))
    bad = 0
    for name, fn in steps:
        try:
            fn()
            print(f"PASS {name}")
        except Exception:
            bad += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print("ok" if not bad else f"{bad} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
