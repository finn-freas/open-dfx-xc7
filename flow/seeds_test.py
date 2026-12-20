import argparse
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


def run(mod, work, name, spec, n=3, auto=True, parallel=False, mem=None):
    out = work / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    fake = work / "nextpnr-fake"
    if not fake.exists():
        fake.write_text(FAKE)
        fake.chmod(0o755)
    os.environ["FAKE_SPEC"] = json.dumps({str(k): v for k, v in spec.items()})
    a = argparse.Namespace(keep_best_seeds=None, seed=1, seeds=n, seeds_auto=auto, part="xc7a50tcsg324-1", freq=100,
                           seeds_parallel=parallel)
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
        assert m1 and "failed for every seed" in m1 and not (o1 / "t.fasm").exists(), (name, m1)
        o, m = run(NEW, work / "new", name, spec, auto=auto)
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


def ofx_build(d, run_=True):
    r = subprocess.run([sys.executable, str(ROOT / "bin" / "ofx"), "-p", str(d), "build"] + (["--run"] if run_ else []),
                       cwd=ROOT, capture_output=True, text=True,
                       env=dict(os.environ, OFX_MAX_NEXTPNR=os.environ.get("OFX_MAX_NEXTPNR", "4")))
    return r.returncode, r.stdout + r.stderr


def blinky(work, name, proj_extra, period):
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
            k = s.split("=", 1)[0].strip()
            ln = f"{k} = {period}"
        lines.append(ln)
    (d / "ofx.toml").write_text("\n".join(lines) + "\n")
    x = d / "constraints" / "blinky_a50.xdc"
    x.write_text(x.read_text().replace("-period 10.000", f"-period {period:.3f}"))
    return d


def check_dry(work):
    d = blinky(work, "dry_par", "seeds_parallel = true", 10.0)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--seeds-parallel" in out and "seeds_parallel: all 3 seeds start at once" in out, out[-3000:]
    d = blinky(work, "dry_plain", "", 10.0)
    rc, out = ofx_build(d, run_=False)
    assert rc == 0 and "--seeds-parallel" not in out and "seeds_parallel" not in out, out[-3000:]


def check_real(work):
    d = blinky(work, "miss", "", 1.0)
    rc, out = ofx_build(d)
    impl = d / "build" / "impl"
    assert rc != 0 and "no seed met timing; kept seed" in out, out[-3000:]
    doc = seeds_doc(impl)
    assert doc["missed"] and len(doc["runs"]) == 3 and doc["kept"] in (1, 2, 3), doc
    k = doc["kept"]
    assert (impl / "blinky_a50.fasm").read_bytes() == (impl / "seeds" / f"s{k}" / "blinky_a50.fasm").read_bytes()
    best = max(r["score"] for r in doc["runs"] if r["score"] is not None)
    assert next(r for r in doc["runs"] if r["seed"] == k)["score"] == best or "hold" in out, doc
    assert not (impl / "blinky_a50.bit").exists()
    d = blinky(work, "miss_par", 'seeds = "auto:2"\nseeds_parallel = true', 1.0)
    rc2, out2 = ofx_build(d)
    impl2 = d / "build" / "impl"
    doc2 = seeds_doc(impl2)
    assert rc2 != 0 and doc2["missed"] and [r["seed"] for r in doc2["runs"]] == [1, 2], out2[-3000:]
    k2 = doc2["kept"]
    assert [r["score"] for r in doc2["runs"]] == [r["score"] for r in doc["runs"][:2]], (doc, doc2)
    if k2 == k:
        assert (impl2 / "blinky_a50.fasm").read_bytes() == (impl / "blinky_a50.fasm").read_bytes()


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
