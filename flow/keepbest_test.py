import argparse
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
import keepbest as K

FM = "Info: Max frequency for clock '{c}': {f:.2f} MHz ({s} at {t:.2f} MHz)\n"
HOLD = "Warning: Hold/min time violation for clock 'posedge clk':\n"


def verdict(n):
    return f"Info: Hold-fix verdict: {n} hold violation(s) remain.\n"


def V(seed, score=1.2, met=True, hold=0, ok=True, status="clean"):
    return {"seed": seed, "score": score, "met": met, "hold_violations": hold, "ok": ok, "status": status}


def winner(vs):
    order = K.rank(vs)
    return order[0]["seed"] if order else None


RANK_CASES = [
    ("best_score", [V(1, 1.1), V(2, 1.3), V(3, 1.2)], 2),
    ("tie_lowest_seed", [V(3, 1.2), V(2, 1.2), V(4, 1.2)], 2),
    ("met_beats_higher_unmet", [V(1, 0.99, False), V(2, 1.01)], 2),
    ("unmet_best_slack", [V(1, 0.90, False), V(2, 0.97, False), V(3, 0.95, False)], 2),
    ("hold_disqualifies", [V(1, 1.5, hold=3), V(2, 1.1)], 2),
    ("all_hold_fewest", [V(1, 1.5, hold=3), V(2, 1.1, hold=1), V(3, 1.2, hold=2)], 2),
    ("all_hold_tie_by_score", [V(1, 1.1, hold=2), V(2, 1.3, hold=2)], 2),
    ("failed_skipped", [V(1, None, False, ok=False), V(2, 0.8, False)], 2),
    ("all_failed", [V(1, None, False, ok=False), V(2, None, False, ok=False)], None),
    ("no_report_met_run", [V(1, None, True), V(2, 1.2)], 2),
    ("other_failure_ranks_last", [V(1, 2.0, status="other"), V(2, 1.1)], 2),
    ("other_failure_not_met_vs_timing_miss", [V(1, 1.5, status="other"), V(2, 0.9, False, status="timing")], 2),
    ("only_other_failures", [V(1, 1.1, status="other"), V(2, 1.3, status="other")], 2),
    ("other_does_not_make_hold_clean", [V(1, 1.1, hold=0, status="other"), V(2, 1.5, hold=2), V(3, 1.2, hold=1)], 3),
    ("unmet_hold_clean_beats_met_hold", [V(1, 1.5, True, hold=2), V(2, 0.9, False, hold=0)], 2),
]


def check_rank():
    for name, vs, want in RANK_CASES:
        got = winner(vs)
        assert got == want, (name, got, want)
    vs = [V(1, 1.5, hold=3), V(2, 1.1)]
    K.rank(vs)
    assert [v["dq"] for v in vs] == [True, False] and [v["rank"] for v in vs] == [2, 1], vs
    vs = [V(1, ok=False), V(2)]
    K.rank(vs)
    assert vs[0]["rank"] is None and vs[0]["dq"] is False


def check_log():
    s, clk, met, hold = K.parse_log(FM.format(c="a", f=120, s="PASS", t=100) + FM.format(c="b", f=95, s="FAIL", t=100))
    assert abs(s - 0.95) < 1e-9 and not met and hold == 0 and clk == {"a": 120.0, "b": 95.0}, (s, clk, met, hold)
    s, clk, met, hold = K.parse_log(FM.format(c="a", f=90, s="FAIL", t=100) + FM.format(c="a", f=110, s="PASS", t=100))
    assert abs(s - 1.1) < 1e-9 and met, "the last report per clock counts"
    s, clk, met, hold = K.parse_log("Info: padded\n" + "Info: Max frequency for clock       'a': 120.00 MHz (PASS at 100.00 MHz)\n")
    assert met and clk == {"a": 120.0}, "padded clock names"
    assert K.parse_log("nothing\n") == (None, {}, False, 0)
    assert K.parse_log(HOLD + HOLD)[3] == 2, "no hold fix: the reports count"
    assert K.parse_log(HOLD + verdict(5) + verdict(2))[3] == 2, "with a hold fix the last verdict counts"
    assert K.parse_log(HOLD + verdict(0))[3] == 0


def check_status():
    fm_ok = FM.format(c="a", f=120, s="PASS", t=100)
    fm_bad = FM.format(c="a", f=90, s="FAIL", t=100)
    assert K.status(fm_ok, 0) == "clean"
    assert K.status(fm_bad, 1) == "timing"
    assert K.status("ERROR: " + fm_bad, 1) == "timing", "the Fmax miss itself may be an ERROR line"
    assert K.status(fm_ok + HOLD + verdict(2) + "ERROR: Hold/min time violation: 2 remain after hold-fix\n", 1) == "timing"
    assert K.status(fm_ok + "ERROR: some check failed\n", 1) == "other"
    assert K.status(fm_bad + "ERROR: some check failed\n", 1) == "other"
    assert K.status(fm_ok + "Warning: Max delay for set_max_delay a -> b (worst at x): 5 ns (FAIL at requirement 4 ns, "
                    "slack -1 ns)\n", 1) == "other"
    assert K.status(fm_ok, 1) == "other", "non-zero exit nothing explains"
    xpair = "ERROR: Max frequency for posedge clk -> negedge clk: 90.00 MHz (FAIL at 100.00 MHz)\n"
    xpair_w = "Warning: Max frequency for  posedge clk  -> negedge clk : 80.00 MHz (FAIL at 100.00 MHz)\n"
    xdly = "ERROR: Max delay for posedge c1 -> posedge c2: 2.50 ns (FAIL at requirement 2.00 ns, slack -0.50 ns)\n"
    assert K.status(fm_ok + xpair, 1) == "timing"
    assert K.status(fm_ok + xpair_w, 1) == "timing"
    assert K.status(fm_ok + xdly, 1) == "timing"
    assert K.status(fm_bad + xpair + xdly, 1) == "timing"
    assert K.status(fm_ok + xpair + "ERROR: some check failed\n", 1) == "other"
    assert K.status(fm_ok + xpair + "Warning: Max delay for set_max_delay a -> b (worst at x): 5 ns (FAIL at "
                    "requirement 4 ns, slack -1 ns)\n", 1) == "other"
    assert K.status(fm_ok + xpair + "Warning: Min delay (set_min_delay) for posedge clk -> posedge clk (worst at x): "
                    "0.10 ns (FAIL at requirement 0.50 ns, slack -0.40 ns)\n", 1) == "other"
    sc, _, met, _ = K.parse_log(fm_ok + xpair)
    assert not met and abs(sc - 0.9) < 1e-9, (sc, met)
    sc, _, met, _ = K.parse_log(fm_ok + xdly)
    assert not met and abs(sc - 0.8) < 1e-9, (sc, met)
    later_pass = ("Info: Max frequency for posedge clk -> negedge clk: 90.00 MHz (FAIL at 100.00 MHz)\n" + fm_ok +
                  "Info: Max frequency for posedge clk -> negedge clk: 130.00 MHz (PASS at 100.00 MHz)\n")
    assert K.parse_log(later_pass) == K.parse_log(fm_ok), "the last report per pair counts"
    assert K.pair_misses(later_pass) == {}
    assert K.pair_misses(fm_ok + xpair) == {"posedge clk -> negedge clk": (0.9, "90.00 MHz, target 100.00 MHz")}
    assert K.parse_log(fm_ok + "Info: Max frequency for posedge clk -> negedge clk: 130.00 MHz (PASS at 100.00 "
                       "MHz)\n")[0] == 1.2, "a passing pair does not change the score"
    crafted = [dict(V(1, 1.4, status=K.status(fm_ok + "ERROR: max-delay check failed\n", 1))), V(2, 1.1)]
    assert winner(crafted) == 2, "a variant with a non-timing failure must not beat a clean one"
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "nextpnr.log"
        f.write_text("Info: x\nInfo: Program finished normally.\n")
        assert K.log_finished(f)
        f.write_text("Info: x\nInfo: placing\n")
        assert not K.log_finished(f)
        assert not K.log_finished(Path(t) / "none")


def check_timing_miss():
    fm_bad = FM.format(c="a", f=90, s="FAIL", t=100)
    fm_ok = FM.format(c="a", f=120, s="PASS", t=100)
    end = "Info: Program finished normally.\n"
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        fasm = d / "t.fasm"
        fasm.write_text("x\n")
        for text, rc, want in ((fm_bad + end, 1, True), ("ERROR: " + fm_bad + end, 1, True),
                               (fm_bad + verdict(0) + end, 1, True), (fm_ok + end, 0, False),
                               (fm_bad + end, 0, False), (fm_bad + verdict(2) + end, 1, False),
                               (fm_bad + HOLD + end, 1, False), (fm_bad + "ERROR: some check failed\n" + end, 1, False),
                               (fm_bad + "Info: placing\n", 1, False), (end, 1, False), (fm_ok + end, 1, False)):
            (d / "nextpnr.log").write_text(text)
            (d / "nextpnr.rc").write_text(f"{rc}\n")
            got = K.timing_miss(d, fasm)
            assert (got is not None) == want, (text, rc, got)
            if want:
                assert got["clocks"] == {"a": (90.0, 100.0)} and abs(got["score"] - 0.9) < 1e-9, got
        xpair = "ERROR: Max frequency for posedge clk -> negedge clk: 90.00 MHz (FAIL at 100.00 MHz)\n"
        (d / "nextpnr.log").write_text(fm_ok + verdict(0) + xpair + end)
        (d / "nextpnr.rc").write_text("1\n")
        got = K.timing_miss(d, fasm)
        assert got is not None and got["pairs"] == {"posedge clk -> negedge clk": (0.9, "90.00 MHz, target 100.00 MHz")}
        assert K.miss_warning(got) == ("CRITICAL WARNING: timing not met (90.00 MHz, target 100.00 MHz, clock pair "
                                       "posedge clk -> negedge clk); bitstream written anyway"), K.miss_warning(got)
        (d / "nextpnr.log").write_text(fm_ok + verdict(1) + xpair + end)
        assert K.timing_miss(d, fasm) is None, "hold left"
        (d / "nextpnr.log").write_text(fm_bad + end)
        fasm.unlink()
        assert K.timing_miss(d, fasm) is None, "no fasm"
        fasm.write_text("x\n")
        (d / "nextpnr.rc").unlink()
        assert K.timing_miss(d, fasm) is None, "no nextpnr.rc"


def check_synth_fallback(work):
    import argparse as ap_
    from ofx import cli
    from ofx import project as P
    d = work / "synthfb"
    d.mkdir()
    pr = P.Project(project_file(d, "keep_best = 2\nkeep_best_synth = true"))
    scores = {"auto": (1.5, False), "timing": (1.2, True), "depth": (1.1, True)}

    def make(fail_all=False, fail_timing=False):
        def fake(a, v, synth_only=False):
            name = v.build.name
            if synth_only:
                return "sha_" + name
            impl = cli.impl_dir(v)
            impl.mkdir(parents=True, exist_ok=True)
            sc, ok = scores[name]
            ok = ok and not fail_all and not (fail_timing and name == "timing")
            runs = [{"name": f"s{s}", "seed": s, "ok": True, "met": True, "score": sc - 0.01 * s, "fmax_mhz": {"c": 100.0},
                     "hold_violations": 0, "rc": 0, "dir": f"seeds/s{s}", "status": "clean"} for s in (1, 2)]
            (impl / "keep_best.json").write_text(json.dumps({"winner": {"name": "s1", "seed": 1}, "variants": runs}))
            (impl / "t.fasm").write_text(name)
            (impl / "nextpnr.rc").write_text("0\n")
            if ok:
                (impl / "t.bit").write_text(name)
            else:
                raise SystemExit("fasm2frames failed")
        return fake

    orig = cli.build_project
    a = ap_.Namespace(run=True)
    try:
        cli.build_project = make()
        cli.keep_best_synth(a, pr)
        out = cli.impl_dir(pr)
        doc = json.loads((out / "keep_best.json").read_text())
        assert doc["winner"]["synth"] == "timing" and (out / "t.bit").read_text() == "timing", doc
        assert {"synth": "auto", "why": "failed after place and route"} in doc["skipped"], doc["skipped"]
        for fail in ({"fail_all": True},):
            shutil.rmtree(out)
            cli.build_project = make(**fail)
            try:
                cli.keep_best_synth(a, pr)
            except SystemExit as e:
                assert "every variant failed" in str(e), e
            else:
                raise AssertionError("exit 0 without a bitstream")
    finally:
        cli.build_project = orig


def check_keys():
    def p(b, seed=1):
        b = dict(b)
        return K.parse_keys(b, seed), b

    assert p({}) == (None, {})
    assert p({"keep_best": 1}) == (None, {})
    r, rest = p({"keep_best": 3, "hold_fix": True}, 5)
    assert r == {"n": 3, "seeds": [5, 6, 7], "synth": False, "jobs": 2} and rest == {"hold_fix": True}, (r, rest)
    r, _ = p({"keep_best": 2, "keep_best_seeds": [4, 9], "keep_best_synth": True, "keep_best_jobs": 4})
    assert r == {"n": 2, "seeds": [4, 9], "synth": True, "jobs": 4}, r
    for bad in ({"keep_best": 0}, {"keep_best": "2"}, {"keep_best": True}, {"keep_best": 2.0},
                {"keep_best": 2, "keep_best_seeds": [1]}, {"keep_best": 2, "keep_best_seeds": [1, 1]},
                {"keep_best": 2, "keep_best_seeds": "1,2"}, {"keep_best": 2, "keep_best_synth": "yes"},
                {"keep_best": 2, "keep_best_jobs": 0}, {"keep_best_seeds": [1, 2]}, {"keep_best": 1, "keep_best_jobs": 2}):
        try:
            K.parse_keys(dict(bad), 1)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")
    assert K.synth_variants("auto") == ["auto", "timing", True]
    assert K.synth_variants("timing") == ["timing", True]
    assert K.synth_variants(False) == [False, "timing", True]
    assert [K.variant_name(x) for x in K.synth_variants(True)] == ["depth", "timing"]


def project_file(d, build, extra=""):
    (d / "src").mkdir(exist_ok=True)
    (d / "src" / "t.v").write_text("module t(input clk, output q); reg r; always @(posedge clk) r <= ~r; assign q = r; endmodule\n")
    (d / "c.xdc").write_text("")
    (d / "ofx.toml").write_text(f'[project]\nname = "t"\ntop = "t"\npart = "xc7a50tcsg324-1"\nsources = ["src/t.v"]\n'
                                f'constraints = ["c.xdc"]\n{extra}\n[build]\n{build}\n')
    return d / "ofx.toml"


def check_project(work):
    from ofx import project as P
    d = work / "proj"
    d.mkdir()
    f = project_file(d, "keep_best = 2")
    pr = P.Project(f)
    assert pr.keep_best["seeds"] == [1, 2] and "keep_best" not in pr.build_opts
    assert P.Project(project_file(d, "hold_fix = false")).keep_best is None
    for build, extra, msg in (("keep_best = 2", "\n[dfx]\nstack = \"auto\"", "not supported with [dfx]"),
                              ("keep_best = 2", "seeds = 3", "both choose among seeds"),
                              ("keep_best = 2\nkeep_best_seeds = [1]", "", "keep_best_seeds has 1")):
        try:
            P.Project(project_file(d, build, extra))
        except P.ProjectError as e:
            assert msg in str(e), (msg, str(e))
        else:
            raise AssertionError(f"accepted {build!r} {extra!r}")


def sh(cmd, cwd, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=dict(os.environ, **(env or {})), capture_output=True, text=True)
    assert r.returncode == 0, (cmd, r.stdout[-2000:], r.stderr[-2000:])
    return r.stdout


def payload(bit):
    b = Path(bit).read_bytes()
    i = b.index(bytes.fromhex("aa995566"))
    return b[i:]


def build_copy(repo, work, name, build_table):
    d = work / name
    shutil.copytree(repo / "examples" / "blinky_a50", d, ignore=shutil.ignore_patterns("build"))
    if build_table:
        t = (d / "ofx.toml").read_text().replace("[clocks]", f"[build]\n{build_table}\n\n[clocks]")
        (d / "ofx.toml").write_text(t)
    out = sh([sys.executable, str(repo / "bin" / "ofx"), "-p", str(d), "build", "--run"], repo,
             {"OFX_MAX_NEXTPNR": os.environ.get("OFX_MAX_NEXTPNR", "5")})
    return d / "build" / "impl", out


def make_baseline(work, ref):
    base = work / "baseline_repo"
    base.mkdir()
    r = subprocess.run(f"git -C '{ROOT}' archive {ref} | tar -x -C '{base}'", shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"cannot export git ref {ref!r} of {ROOT} for the baseline build: {r.stderr.strip()} "
                             f"(give --baseline-repo DIR, a checkout linked to the same toolchain)")
    (base / "toolchain").mkdir(exist_ok=True)
    for e in (ROOT / "toolchain").iterdir():
        if not (base / "toolchain" / e.name).exists():
            os.symlink(e.resolve(), base / "toolchain" / e.name)
    nb = ROOT / "build" / "nextpnr-build"
    if nb.exists():
        (base / "build").mkdir(exist_ok=True)
        os.symlink(nb, base / "build" / "nextpnr-build")
    return base


def check_real(work, baseline, ref):
    impl, out = build_copy(ROOT, work, "kb2", "keep_best = 2")
    kb = json.loads((impl / "keep_best.json").read_text())
    assert [v["seed"] for v in kb["variants"]] == [1, 2] and kb["winner"]["seed"] in (1, 2), kb
    assert all(v["ok"] and v["rank"] for v in kb["variants"]), kb
    assert (impl / "blinky_a50.bit").exists() and (impl / "blinky_a50.fasm").exists() and (impl / "report.json").exists()
    w = kb["winner"]["seed"]
    assert (impl / "nextpnr.rc").read_text().strip() == "0"
    impl2, out = build_copy(ROOT, work, "kb2s", "keep_best = 2\nkeep_best_synth = true")
    kb = json.loads((impl2 / "keep_best.json").read_text())
    assert len(kb["variants"]) + len(kb["skipped"]) >= 2 and kb["winner"], kb
    w = kb["winner"]
    wd = impl2 / "keep_best" / w["synth"] / "impl"
    assert (impl2 / "blinky_a50.fasm").read_bytes() == (wd / "blinky_a50.fasm").read_bytes()
    assert (impl2 / "blinky_a50.bit").read_bytes() == (wd / "blinky_a50.bit").read_bytes()
    assert (impl2 / "keep_best.json").exists() and (impl2 / "nextpnr.rc").read_text().strip() == "0"
    if True:
        baseline = baseline or make_baseline(work, ref)
        a, _ = build_copy(ROOT, work, "nokey", "")
        b, _ = build_copy(baseline, work, "base", "")
        assert not (a / "keep_best.json").exists()
        for n in ("blinky_a50.json", "blinky_a50.fasm", "blinky_a50.frames", "report.json", "seeds.json", "nextpnr.rc"):
            assert (a / n).read_bytes() == (b / n).read_bytes(), n
        assert payload(a / "blinky_a50.bit") == payload(b / "blinky_a50.bit"), "bitstream payload"
        ign = {"delay_matrix.txt"}
        assert {p.name for p in a.iterdir()} - ign == {p.name for p in b.iterdir()} - ign


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--real", action="store_true")
    ap.add_argument("--baseline-repo", help="checkout to compare the build without the key against (default: git "
                                            "ref --baseline-ref exported next to the test, same toolchain links)")
    ap.add_argument("--baseline-ref", default="master")
    a = ap.parse_args()
    work = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="keepbest_test_"))
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    steps = [("rank", check_rank), ("log", check_log), ("status", check_status), ("timing_miss", check_timing_miss),
             ("keys", check_keys),
             ("project", lambda: check_project(work)), ("synth_fallback", lambda: check_synth_fallback(work))]
    if a.real:
        steps.append(("real", lambda: check_real(work, Path(a.baseline_repo).resolve() if a.baseline_repo else None,
                                                         a.baseline_ref)))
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
