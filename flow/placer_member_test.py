import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
import build_openxc7 as B
import rfold
from ofx import cli, defaults

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
seed = a[a.index("--seed") + 1]
j = a[a.index("--json") + 1]
net = "f" if "fold_member" in j else "u" if "unfolded" in j else "p"
pm = "t" if "--placer-static-tdgp" in a else ""
key = seed + ("" if pm and net == "p" else net) + pm
spec = json.loads(os.environ["FAKE_SPEC"]).get(key)
open(os.environ["FAKE_LOG"], "a").write(key + "\n")
mhz, rc = spec
open(a[a.index("--write") + 1], "w").write(f"routed {key}\n")
fasm = [x.split("=", 1)[1] for x in a if x.startswith("fasm=")][0]
open(fasm, "w").write(f"fasm {key}\n")
open(a[a.index("--report") + 1], "w").write("{}\n")
st = "PASS" if mhz >= 100 else "FAIL"
print(f"{'Info' if st == 'PASS' else 'ERROR'}: Max frequency for clock 'clk': {mhz:.2f} MHz ({st} at 100.00 MHz)")
print("Info: Program finished normally.")
sys.exit(rc)
'''
R = []
WITHOUT = None
PM = ("tdgp", ["--placer-static-tdgp", "64:te=200:tau=100:cap=256:lord=1:blk=1", "-o", "lane-x-o5carry-check",
               "-o", "hold-we-group"])


def check(name, cond, info=""):
    print(f"{'ok  ' if cond else 'FAIL'} {name}" + (f"  {info}" if not cond else ""), flush=True)
    R.append(bool(cond))
    return cond


def bos(spec, n=3, auto=True, fmax=False, member="ok", placer=True, par=False, mem=None, keep_best=None):
    work = Path(tempfile.mkdtemp(prefix="pmt_"))
    out = work / "impl"
    out.mkdir()
    fake = work / "np"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    (out / "t.json").write_text('{"plain": 1}')
    os.environ["FAKE_SPEC"] = json.dumps(spec)
    os.environ["FAKE_LOG"] = str(work / "ran.txt")
    made = []
    fd = out / "fold_member"

    def fake_fold():
        made.append(1)
        fd.mkdir(exist_ok=True)
        rec = {"folded": 4 if member == "ok" else 0, "netlist": "folded" if member == "ok" else "unfolded",
               "n": 1, "check": {"verdict": "proven" if member == "ok" else "skipped", "cpu_s": 1.0,
                                 "timeout_s": 130.0}}
        rfold.write(fd, rec)
        fake_fold.state["rec"] = rec
        if member != "ok":
            return None, "nothing folds"
        (fd / "t.json").write_text('{"folded": 1}')
        return fd / "t.json", None
    fake_fold.state = {}

    def fake_unfold():
        made.append(1)
        if member == "unfold_fail":
            return None
        (out / "t.unfolded.tmp.json").write_text('{"unfolded": 1}')
        return out / "t.unfolded.tmp.json"
    fold = fake_fold if member in ("ok", "none") else None
    unfold = fake_unfold if member in ("unfold", "unfold_fail") else None
    pm = PM if placer and WITHOUT != "placer" else None
    a = argparse.Namespace(keep_best_seeds=keep_best, seed=1, seeds=n, seeds_auto=auto, part="xc7a50tcsg324-1",
                           freq=100, seeds_parallel=par, fmax_mode=fmax, bitstream_on_miss=True)
    if keep_best:
        a.seeds, a.seeds_auto = len(keep_best), False
    exited = None
    old = B.mem_available_kb
    if mem is not None:
        B.mem_available_kb = lambda: mem
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            B.best_of_seeds(a, str(fake), out / "t.json", work / "t.xdc", "t", out, [], None, False, unfold, fold, pm)
    except SystemExit as e:
        exited = str(e)
    except Exception as e:
        exited = f"exception {type(e).__name__}: {e}"
    finally:
        B.mem_available_kb = old
    ran = (work / "ran.txt").read_text().split() if (work / "ran.txt").exists() else []
    sj = json.loads((out / "seeds.json").read_text()) if (out / "seeds.json").exists() else {}
    res = {"ran": ran, "kept": sj.get("kept"), "kept_netlist": sj.get("kept_netlist", "plain"),
           "kept_member": sj.get("kept_member"),
           "fasm": (out / "t.fasm").read_text().split()[-1] if (out / "t.fasm").exists() else None,
           "json": json.loads((out / "t.json").read_text()), "made": len(made), "sj": sj, "exit": exited,
           "log": buf.getvalue(),
           "seeddirs": sorted(p.name for p in (out / "seeds").iterdir()) if (out / "seeds").exists() else []}
    shutil.rmtree(work)
    return res


def m_cases():
    S = {"1p": (110, 0), "1f": (120, 0), "2ft": (140, 0), "2p": (130, 0), "3t": (150, 0), "3p": (90, 1)}
    r, m = bos(S), bos(S, placer=False)
    check("M1 auto, seed 1 meets: 1 run, no member made, seeds.json equal to the build without the placer member",
          r["ran"] == ["1p"] and r["made"] == 0 and r["sj"] == m["sj"] and r["ran"] == m["ran"] and
          "kept_member" not in r["sj"], (r, m))
    S = {"1p": (95, 1), "1f": (104, 0), "2ft": (101, 0), "2p": (130, 0), "3p": (130, 0), "3t": (130, 0)}
    r = bos(S)
    check("M2 [placer] fold count > 0, auto miss: members 1p / 1f / 2ft in that order (no 2p, no 3p), the folded "
          "member kept", r["ran"][0] == "1p" and sorted(r["ran"][1:]) == ["1f", "2ft"] and
          [(x["seed"], x.get("netlist"), x.get("member")) for x in r["sj"]["runs"]] ==
          [(1, None, None), (1, "folded", None), (2, "folded", "tdgp")] and r["kept"] == 1 and
          r["kept_netlist"] == "folded" and r["seeddirs"] == ["s1", "s1f", "s2fp"], r)
    S = {"1p": (95, 1), "1f": (101, 0), "2ft": (115, 0), "2p": (130, 0), "3p": (130, 0)}
    r = bos(S)
    check("M3 [placer] fold count > 0: the member on the folded netlist kept, its fasm and the folded netlist "
          "installed", r["kept"] == 2 and r["kept_netlist"] == "folded" and r["kept_member"] == "tdgp" and
          r["fasm"] == "2ft" and r["json"] == {"folded": 1}, r)
    S = {"1p": (95, 1), "2p": (101, 0), "3t": (99, 1), "3p": (130, 0), "2ft": (200, 0)}
    r = bos(S, member="none")
    check("M4 [placer] fold count 0: members 1p / 3t / 2p (member 2 = the placer member at the last seed, member 3 = "
          "the plain second seed); the folded slot is not run", r["ran"][0] == "1p" and
          sorted(r["ran"][1:]) == ["2p", "3t"] and r["kept"] == 2 and r["kept_member"] is None and
          r["fasm"] == "2p" and "the tdgp placer member" in r["log"] and
          [(x["seed"], x.get("netlist"), x.get("member")) for x in r["sj"]["runs"]] ==
          [(1, None, None), (2, None, None), (3, None, "tdgp")] and r["seeddirs"] == ["s1", "s2", "s3p"], r)
    S = {"1p": (95, 1), "2p": (101, 0), "3t": (120, 0), "3p": (130, 0)}
    r = bos(S, member="off")
    check("M5 [placer] no fold member: members 1p / 3t / 2p, the placer member kept, its fasm installed, the build's "
          "netlist kept", r["ran"][0] == "1p" and sorted(r["ran"][1:]) == ["2p", "3t"] and r["kept"] == 3 and
          r["kept_member"] == "tdgp" and r["kept_netlist"] == "plain" and r["fasm"] == "3t" and
          r["json"] == {"plain": 1}, r)
    S = {"1p": (95, 1), "1f": (104, 0), "2t": (200, 0), "2p": (130, 0)}
    r = bos(S, n=2)
    check("M6 2 seeds, fold count > 0: members 1p / 1f, no placer member", sorted(r["ran"]) == ["1f", "1p"] and
          r["kept_netlist"] == "folded", r)
    S = {"1p": (95, 1), "2t": (104, 0), "2p": (130, 0)}
    r = bos(S, n=2, member="none")
    check("M7 [placer] 2 seeds, fold count 0: members 1p / 2t (member 2 = the placer member)",
          sorted(r["ran"]) == ["1p", "2t"] and r["kept_member"] == "tdgp", r)
    S = {"1p": (95, 1), "2t": (104, 0), "2p": (130, 0)}
    r = bos(S, n=2, member="off")
    check("M8 [placer] 2 seeds, no fold member: members 1p / 2t", sorted(r["ran"]) == ["1p", "2t"], r)
    S = {"1p": (90, 1), "1f": (95, 1), "2ft": (99, 1), "2p": (130, 0), "3p": (130, 0)}
    r = bos(S, fmax=True)
    check("M9 [placer] fmax mode, fold count > 0: all three from the start (1p, 1f, 2ft), the best kept",
          sorted(r["ran"]) == ["1f", "1p", "2ft"] and r["kept"] == 2 and r["kept_member"] == "tdgp", r)
    S = {"1p": (110, 0), "3t": (115, 0), "2p": (101, 0)}
    r = bos(S, fmax=True, member="off")
    check("M10 [placer] fmax mode, no fold member: 1p, 3t, 2p from the start, the fastest kept",
          sorted(r["ran"]) == ["1p", "2p", "3t"] and r["kept"] == 3 and r["kept_member"] == "tdgp", r)
    S = {"1p": (95, 1), "2p": (110, 0), "3t": (110, 0)}
    r = bos(S, member="off")
    check("M11 a tie between the placer member and a plain seed keeps the plain run (lower seed here too)",
          r["kept"] == 2 and r["kept_member"] is None, r)
    S = {"1p": (95, 1), "2p": (110, 0), "2ft": (90, 1), "1f": (101, 0), "3t": (170, 1)}
    r = bos(S, member="none")
    check("M12 a placer member that fails (rc 1: missed timing, or hold left open) is not kept while another run "
          "finished", r["kept"] == 2 and r["kept_member"] is None, r)
    counts = []
    for n in (2, 3, 4):
        for mem in ("ok", "none", "off", "unfold", "unfold_fail"):
            S = {f"{s}{x}": (90, 1) for s in range(1, 6) for x in ("p", "f", "u", "pt", "ft", "t", "ut")}
            r = bos(S, n=n, member=mem, fmax=True)
            counts.append((n, mem, len(r["ran"]), len(set(r["ran"]))))
    check("M13 the run count equals the seeds (2, 3, 4) for every fold state, no member twice",
          all(c == n and d == n for n, _, c, d in counts), counts)
    S = {f"{s}{x}": (90, 1) for s in range(1, 6) for x in ("p", "f", "u", "t", "ft")}
    r4 = bos(S, n=4, member="ok", fmax=True)
    r4n = bos(S, n=4, member="none", fmax=True)
    check("M14 [placer] 4 seeds: fold > 0 runs 1p 1f 2ft 3p; fold 0 runs 1p 4t 2p 3p",
          sorted(r4["ran"]) == ["1f", "1p", "2ft", "3p"] and sorted(r4n["ran"]) == ["1p", "2p", "3p", "4t"],
          (r4["ran"], r4n["ran"]))
    S = {"1p": (95, 1), "1u": (101, 0), "2t": (130, 0), "2p": (140, 0), "3p": (140, 0)}
    r = bos(S, member="unfold")
    check("M15 [placer] explicit reset_fold (the build's netlist folded): members 1p / 1u / 2t (the member on the "
          "build's netlist)", r["ran"][0] == "1p" and sorted(r["ran"][1:]) == ["1u", "2t"] and r["kept"] == 2 and
          r["kept_member"] == "tdgp", r)
    S = {"1p": (95, 1), "3p": (101, 0), "2t": (130, 0), "3t": (140, 0)}
    r = bos(S, member="unfold_fail")
    check("M16 [placer] explicit reset_fold, no unfolded netlist: 1p / 3p / 2t (the member stays where it was)",
          sorted(r["ran"]) == ["1p", "2t", "3p"], r)
    S = {"1p": (95, 1), "1f": (104, 0), "2ft": (101, 0), "2p": (130, 0), "3p": (130, 0)}
    r, m = bos(S, placer=False), None
    check("M17 without the member (switch 0): 1p / 1f / 2p as before", sorted(r["ran"]) == ["1f", "1p", "2p"] and
          "kept_member" not in r["sj"] and all("member" not in x for x in r["sj"]["runs"]), r)
    S = {"1p": (95, 1), "2p": (101, 0), "3p": (130, 0)}
    r = bos(S, member="off", placer=False)
    check("M18 without the member and without a fold member: plain seeds 1 / 2 / 3",
          sorted(r["ran"]) == ["1p", "2p", "3p"], r)
    S = {"1p": (95, 1), "2p": (101, 0), "3p": (130, 0), "3t": (140, 0)}
    r = bos(S, member="off", keep_best=[1, 2, 3])
    check("M19 keep_best seed lists: no placer member", sorted(r["ran"]) == ["1p", "2p", "3p"], r)
    S = {"1p": (95, 1), "1f": (101, 0), "2ft": (115, 0), "2p": (130, 0), "3p": (130, 0)}
    r = bos(S)
    S2 = {"1p": (95, 1), "1f": (115, 0), "2ft": (101, 0), "2p": (130, 0), "3p": (130, 0)}
    r2 = bos(S2)
    check("M21 [report] the tdgp member on the folded netlist kept: seeds.json fold_member kept, kept_by tdgp; the "
          "folded member itself kept: no kept_by", r["sj"]["fold_member"].get("kept") is True and
          r["sj"]["fold_member"].get("kept_by") == "tdgp" and r2["sj"]["fold_member"].get("kept") is True and
          "kept_by" not in r2["sj"]["fold_member"], (r["sj"].get("fold_member"), r2["sj"].get("fold_member")))
    lines = {}
    for tag, extra in (("pm", {"placer_member_arg": PM[1], "placer_member_name": "tdgp"}), ("plain", {})):
        w = Path(tempfile.mkdtemp(prefix="pmt_f_"))
        fn = B.fold_member(argparse.Namespace(**extra), None, None, None, "t", "synth_xilinx -top {top}", w, [])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fn()
        lines[tag] = buf.getvalue()
        shutil.rmtree(w)
    check("M22 [report] the folded member's console line names the placer member that takes the second slot (a plain "
          "seed without one)", "the second member is the tdgp placer member" in lines["pm"] and
          "plain seed" not in lines["pm"] and "the second member is a plain seed" in lines["plain"], lines)
    work = Path(tempfile.mkdtemp(prefix="pmt_x_"))
    (work / "nextpnr.log").write_text("Info: Max frequency for clock 'clk': 172.98 MHz (FAIL at 200.00 MHz)\n")
    (work / "seeds.json").write_text(json.dumps({"kept": 2, "kept_netlist": "folded", "kept_member": "tdgp",
                                                 "runs": [{"seed": 1}, {"seed": 1, "netlist": "folded"},
                                                          {"seed": 2, "netlist": "folded", "member": "tdgp"}]}))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        B.fmax_summary(argparse.Namespace(freq=200, seed=1), work, None)
    fr = json.loads((work / B.CONFIG["fmax_record"]).read_text())
    check("M23 [report] fmax_mode.json and the as-fast-as-possible line name the kept member and netlist",
          fr.get("seed") == 2 and fr.get("member") == "tdgp" and fr.get("netlist") == "folded" and
          "kept seed 2 (folded netlist) (tdgp placer member)" in buf.getvalue(), (fr, buf.getvalue()))
    shutil.rmtree(work)
    S = {"1p": (95, 1), "1f": (101, 0), "2ft": (99, 1), "2p": (130, 0)}
    r = bos(S, mem=64 * 1024 * 1024, par=True)
    check("M20 [placer] seeds_parallel with memory: the three members start at once (1p, 1f, 2ft)",
          sorted(r["ran"]) == ["1f", "1p", "2ft"] and "all 3 seeds at once" in r["log"], r)


def p_cases():
    tc = ROOT / "toolchain" / "openxc7"
    orig = defaults.nextpnr_has
    new = {defaults.CONFIG["time_all_needle"], defaults.CONFIG["hold_reuse_needle"],
           *defaults.CONFIG["tdgp_member_needles"]}
    state = {"lack": set()}

    def has(binary, needle):
        if needle in state["lack"]:
            return False
        if needle in new:
            return True
        return orig(binary, needle)

    def plan(opts=None, part="xc7a50tcsg324-1", lack=(), **switch):
        old = {k: defaults.CONFIG[k] for k in switch}
        defaults.CONFIG.update(switch)
        state["lack"] = set(lack)
        defaults.nextpnr_has = has
        try:
            fab = "xc7a100t" if "100t" in part else "xc7a50t"
            p = defaults.plan(SimpleNamespace(build_opts=opts, part=part, device={"fabric": fab}), Path("x.xdc"),
                              toolchain=tc)
            return p, defaults.decide(p, {"cells": 1000, "types": []})
        finally:
            defaults.nextpnr_has = orig
            defaults.CONFIG.update(old)
    if not (tc / defaults.CONFIG["release_file"]).exists():
        check("P0 a release toolchain at toolchain/openxc7 for the plan cases", False, str(tc))
        return
    p, d = plan()
    ta = defaults.CONFIG["time_all_args"]
    na = p["nextpnr_args"]
    i = na.index(ta[1]) if ta[1] in na else -1
    check("P1 default plan: --router2-opt timeAll=1 once, right after -o hold-reuse; the tdgp member in the plan and "
          "the decision", na.count(ta[1]) == 1 and na[i - 3:i + 1] == ["-o", "hold-reuse"] + ta and
          p.get("placer_member", {}).get("args") == defaults.CONFIG["tdgp_member_args"] and
          d.get("placer_member") == p["placer_member"], (na, p.get("placer_member"), d.get("placer_member")))
    p0, d0 = plan(time_all=0, tdgp_member=0, hold_reuse=0)
    pl, dl = plan(lack=new)
    check("P2 every switch 0: the plan of a nextpnr without the three options (no timeAll, no hold-reuse, no member)",
          p0 == pl and d0 == dl and "placer_member" not in p0 and ta[1] not in p0["nextpnr_args"] and
          "hold-reuse" not in p0["nextpnr_args"], (p0, pl))
    p1, _ = plan(time_all=0)
    check("P3 time_all = 0: no timeAll, the rest unchanged", ta[1] not in p1["nextpnr_args"] and
          na[:i - 1] + na[i + 1:] == p1["nextpnr_args"] and p1["placer_member"] == p["placer_member"], p1)
    p2, _ = plan(hold_reuse=0)
    check("P4 hold_reuse = 0: no -o hold-reuse, timeAll still there",
          "hold-reuse" not in p2["nextpnr_args"] and ta[1] in p2["nextpnr_args"], p2["nextpnr_args"])
    p3, d3 = plan(tdgp_member=0)
    check("P5 tdgp_member = 0: no member in the plan or the decision, the nextpnr arguments unchanged",
          "placer_member" not in p3 and "placer_member" not in d3 and p3["nextpnr_args"] == na, p3)
    p4, _ = plan(lack={defaults.CONFIG["time_all_needle"]})
    check("P6 a nextpnr without timeAll: not passed, not refused", ta[1] not in p4["nextpnr_args"], p4)
    for k, nd in enumerate(defaults.CONFIG["tdgp_member_needles"]):
        p5, _ = plan(lack={nd})
        check(f"P7.{k} a nextpnr without {nd.decode()}: no member", "placer_member" not in p5, p5.get("placer_member"))
    p6, d6 = plan({"hold_fix": False})
    check("P8 hold_fix = false: no timeAll, no hold-reuse, no member (route_bundle is off there)",
          ta[1] not in p6["nextpnr_args"] and "hold-reuse" not in p6["nextpnr_args"] and "placer_member" not in p6,
          p6)
    p7, _ = plan({"route_bundle": False})
    check("P9 route_bundle = false: no member (not the measured line), timeAll still passed",
          "placer_member" not in p7 and ta[1] in p7["nextpnr_args"], p7)
    p8, d8 = plan({"placer": "heap"})
    check("P10 placer = heap: the plan may hold the member, the decision does not pass it",
          "placer_member" not in d8, d8)
    p9, _ = plan(part="xc7a100tcsg324-1")
    check("P11 xc7a100t (no tuning, no hold model): no member, no timeAll",
          "placer_member" not in p9 and ta[1] not in p9["nextpnr_args"], p9)
    proj = SimpleNamespace(keep_best=None, seeds=3)
    ca = cli.placer_member_args(proj, d)
    check("P12 cli: seeds 3 -> --placer-member-arg per argument and the name",
          ca == [f"--placer-member-arg={x}" for x in defaults.CONFIG["tdgp_member_args"]] +
          ["--placer-member-name", "tdgp"], ca)
    check("P13 cli: seeds 1, keep_best, a decision without the member -> nothing",
          cli.placer_member_args(SimpleNamespace(keep_best=None, seeds=1), d) == [] and
          cli.placer_member_args(SimpleNamespace(keep_best={"seeds": [1, 2]}, seeds=2), d) == [] and
          cli.placer_member_args(proj, d3) == [])
    w = Path(tempfile.mkdtemp(prefix="pmt_c_"))
    (w / "seeds" / "s3p").mkdir(parents=True)
    (w / "seeds.json").write_text(json.dumps({"runs": [
        {"seed": 1, "score": 0.9, "rc": 1}, {"seed": 3, "score": 0.97, "rc": 1, "member": "tdgp"},
        {"seed": 2, "score": 0.95, "rc": 1}]}))
    lg, rc, seed, inst = cli.arm_result(w, 1)
    check("P14 select_dual's fallback (no run installed) reads the placer member's run directory",
          lg == w / "seeds" / "s3p" / "nextpnr.log" and seed == 3 and not inst, (lg, seed))
    shutil.rmtree(w)
    from ofx import reports
    w = Path(tempfile.mkdtemp(prefix="pmt_r_"))
    rf = {"applied": False, "why_not": "nothing folds", "kept": False}
    (w / "ofx_defaults.json").write_text(json.dumps({"reset_fold_member": rf, "decision": {"placer_member":
                                                                                         d["placer_member"]}}))
    a1 = reports.fold_summary(w)
    (w / "ofx_defaults.json").write_text(json.dumps({"reset_fold_member": rf, "decision": {}}))
    a2 = reports.fold_summary(w)
    check("P15 ofx report: an unused folded member names the placer member that ran in its place (a plain seed "
          "without one)", a1 == ["reset_fold member: not used (nothing folds); the second member ran the tdgp placer "
                                 "member"] and a2 == ["reset_fold member: not used (nothing folds); the second member "
                                                      "ran a plain seed"], (a1, a2))
    shutil.rmtree(w)
    rec = {"folded": 12, "candidates": 226, "n": 1, "check": "proven", "applied": True, "why_not": None, "kept": True}
    want = ["reset_fold member: 12 flip-flop(s) folded, check proven; the tdgp placer member's run on the folded "
            "netlist was kept"]
    w = Path(tempfile.mkdtemp(prefix="pmt_r_"))
    (w / "ofx_defaults.json").write_text(json.dumps({"reset_fold_member": rec}))
    (w / "seeds.json").write_text(json.dumps({"kept": 2, "kept_netlist": "folded", "kept_member": "tdgp", "runs": [
        {"seed": 1, "score": 0.6961}, {"seed": 1, "netlist": "folded", "score": 0.8579},
        {"seed": 2, "netlist": "folded", "member": "tdgp", "score": 0.8649}]}))
    b1 = reports.fold_summary(w)
    (w / "seeds.json").unlink()
    (w / "ofx_defaults.json").write_text(json.dumps({"reset_fold_member": dict(rec, kept_by="tdgp")}))
    b2 = reports.fold_summary(w)
    (w / "ofx_defaults.json").write_text(json.dumps({"reset_fold_member": rec}))
    b3 = reports.fold_summary(w)
    check("P16 ofx report, the t_rv5 record (seed 2 + tdgp on the folded netlist kept): names the tdgp member, from "
          "seeds.json or from the record's kept_by; the folded member itself kept: its run",
          b1 == want and b2 == want and b3 == ["reset_fold member: 12 flip-flop(s) folded, check proven; its run was "
                                               "kept"], (b1, b2, b3))
    shutil.rmtree(w)
    t5 = next((x for x in (ROOT / "build" / "batch90" / "ob" / "keep" / "t_rv5", ROOT.parent / "ob" / "keep" / "t_rv5")
               if (x / "seeds.json").exists()), None)
    if t5 is not None:
        check("P17 ofx report on the reviewer's t_rv5 record itself names the tdgp member",
              reports.fold_summary(t5) == want, reports.fold_summary(t5))


def main():
    global WITHOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--without", choices=["placer", "fallback"])
    a = ap.parse_args()
    WITHOUT = a.without
    if WITHOUT == "fallback":
        B.CONFIG["placer_member_fallback"] = False
    m_cases()
    p_cases()
    n = len(R)
    bad = n - sum(R)
    print(("PASSED" if not bad else "FAILED") + f" {sum(R)} of {n} ok" + (f", {bad} FAIL" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
