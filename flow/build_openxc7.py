import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device
import dm_cache
import keepbest

CONFIG = {
    "root": Path(__file__).resolve().parent.parent,
    "part": device.get("part"),
    "family": device.get("family"),
    "seed": 1,
    "freq_mhz": os.environ.get("OFX_FREQ_MHZ") or 100,
    "dry_run": True,
    "nextpnr": None,
    "chipdb": None,
    "seed_jobs": int(os.environ.get("OFX_SEED_JOBS") or 4),
    "fmax_re": r"Max frequency for clock '([^']+)': ([\d.]+) MHz \((?:PASS|FAIL) at ([\d.]+) MHz\)",
    "drop": (".fasm", "_routed.json", "delay_matrix.txt"),
    "rc_file": "nextpnr.rc",
    "log_done": "Info: Program finished normally.",
    "log_footer": r"\d+ warnings?, (\d+) errors?",
    "slang_plugin": os.environ.get("OFX_SLANG_PLUGIN") or "slang",
    "frontend_steps": ("Verilog-2005 frontend", "AST frontend", "HIERARCHY pass"),
    "error_re": r"(?:[^\s:][^:]*:\d+(?:[.:-]\d+)*: )?ERROR:|[^\s:][^:]*:\d+(?:[.:-]\d+)*: error: ",
    "auto_slang_args": ["-DYOSYS", "--ignore-timing", "--single-unit", "--ignore-assertions"],
    "names": {"builtin": "yosys read_verilog -sv", "slang": "yosys-slang"},
}

ROOT = CONFIG["root"]
OXC7 = ROOT / "toolchain" / "openxc7"
OCS = ROOT / "toolchain" / "oss-cad-suite"
DB = OXC7 / "share" / "nextpnr" / "external" / "prjxray-db"


def tool(name):
    for base in (OXC7 / "bin", OCS / "bin"):
        if (base / name).exists():
            return str(base / name)
    sys.exit(f"missing tool {name}")


def stage(name, out, cmd, log, dry, cwd=None, done=None, rc_file=None, fatal=True):
    """Run cmd for out unless done (default: out exists). With rc_file the exit code is written there and out stays
    when the run fails (nextpnr: its outputs show why); otherwise a failed run's out is removed, so a tool that
    wrote it before failing does not leave a file the next run skips on. fatal=False: a failed run returns False
    (out removed the same way) instead of ending the build; True when out is there (run or skipped)."""
    if out.exists() if done is None else done:
        print(f"[skip] {name}: {out.name} exists")
        return True
    print(f"[{'dry' if dry else 'run'}] {name}: {' '.join(cmd)}" + (f" (in {cwd})" if cwd else ""))
    if dry:
        return True
    t0 = time.time()
    with open(log, "w") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=cwd)
    print(f"        {time.time() - t0:.1f}s, log {log.name}")
    if rc_file:
        rc_file.write_text(f"{r.returncode}\n")
    if r.returncode != 0 or not out.exists():
        if not rc_file:
            out.unlink(missing_ok=True)
        if not fatal:
            return False
        if name == "nextpnr":
            crossing_warnings(log)
        sys.exit(f"{name} failed, see {log}")
    return True


def crossing_warnings(log):
    """nextpnr's clock-crossing warnings (MMCM / PLL crossings not signed off; crossings the hold model cannot bound),
    repeated when a build stops on a nextpnr failure (a build that finishes shows them in its summary)."""
    keys = ("clock crossings through an MMCM / PLL", "clock crossings between clock buffers",
            "hold is not checked across clock buffers",
            "hold-model: not modelled:")
    seen = []
    for line in (Path(log).read_text(errors="ignore").splitlines() if Path(log).exists() else []):
        if any(k in line for k in keys) and line not in seen:
            seen.append(line)
            print(f"        {line}")


def nextpnr_done(out, fasm):
    """Whether fasm in out comes from a nextpnr run that exited 0: CONFIG["rc_file"], or without it the end of
    nextpnr.log (CONFIG["log_done"])."""
    if not fasm.exists():
        return False
    try:
        return (out / CONFIG["rc_file"]).read_text().strip() == "0"
    except FileNotFoundError:
        pass
    except OSError:
        return False
    try:
        with open(out / "nextpnr.log", "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            lines = [l.strip() for l in f.read().decode(errors="replace").splitlines() if l.strip()]
    except OSError:
        return False
    if not lines or lines[-1] != CONFIG["log_done"]:
        return False
    m = re.fullmatch(CONFIG["log_footer"], lines[-2]) if len(lines) > 1 else None
    return m is None or int(m.group(1)) == 0


def seed_score(log):
    """Worst routed Fmax / target over the clocks (last report per clock), or None without a timing report."""
    try:
        text = Path(log).read_text(errors="ignore")
    except OSError:
        return None, {}
    clocks = {c: (float(f), float(t)) for c, f, t in re.findall(CONFIG["fmax_re"], text)}
    if not clocks:
        return None, {}
    return min(f / t for f, t in clocks.values()), {c: f for c, (f, _) in clocks.items()}


def keep_best_finish(res, out, names, show):
    """--keep-best-seeds: rank every seed that wrote its outputs (also one that missed timing) with flow/keepbest.py,
    install the winner's nextpnr outputs in out, write out/keep_best.json. A winner that failed nextpnr (misses its
    clocks, hold violations) leaves nextpnr.rc non-zero and ends the build as a single failed seed does."""
    variants = []
    for s, done, score, clk, rc in res:
        d = out / "seeds" / f"s{s}"
        log = d / names[3]
        text = log.read_text(errors="ignore") if log.exists() else ""
        sc, fm, met, hold = keepbest.parse_log(text)
        ok = (d / names[1]).exists() and keepbest.log_finished(log) and (sc is not None or rc == 0)
        variants.append({"name": f"s{s}", "seed": s, "ok": ok, "met": met or (sc is None and rc == 0), "score": sc,
                         "fmax_mhz": fm or None, "hold_violations": hold, "rc": rc, "dir": f"seeds/s{s}",
                         "status": keepbest.status(text, rc)})
    order = keepbest.rank(variants)
    if not order:
        keepbest.write_report(out / "keep_best.json", variants, None)
        for r in res:
            print(f"        seed {r[0]}: {show(r)}")
        crossing_warnings(out / "seeds" / f"s{res[0][0]}" / names[3])
        sys.exit(f"nextpnr failed for every seed, see {out / 'seeds'}/s*/nextpnr.log and {out / 'keep_best.json'}")
    w = order[0]
    keepbest.write_report(out / "keep_best.json", variants, {"name": w["name"], "seed": w["seed"]})
    for v in variants:
        print(f"        seed {v['seed']}: " + (", ".join(f"{c} {f:.2f} MHz" for c, f in (v["fmax_mhz"] or {}).items())
              or "no clock report") + f", rc {v['rc']}, hold {v['hold_violations']}"
              + ("  (disqualified: hold)" if v["dq"] else "") + ("  <- kept" if v is w else ""))
    src = out / w["dir"]
    for n in names:
        shutil.copyfile(src / n, out / n)
    (out / CONFIG["rc_file"]).write_text(f"{w['rc']}\n")
    for v in variants:
        if v is not w and (out / v["dir"]).exists():
            for p in (out / v["dir"]).iterdir():
                if p.name.endswith(CONFIG["drop"]):
                    p.unlink()
    if w["rc"] != 0:
        crossing_warnings(out / names[3])
        sys.exit(f"nextpnr failed for the best seed {w['seed']} (rc {w['rc']}), see {out / names[3]}")


def best_of_seeds(a, npnr, js, xdc, top, out, extra, dm_key, dry):
    """Place and route seeds a.seed .. a.seed+a.seeds-1 in parallel (out/seeds/s<N>), keep the one with the best
    worst-clock routed Fmax / target, and copy its nextpnr outputs into out. Measured on the exact placement import
    (Vivado routes our placement): best of 3 +2.8 % mean Fmax over rv_soc/bram/rv_big/rv_mul, best of 4 +3.7 %.
    With a.seeds_auto, a.seed runs alone first and the other seeds only run when it misses timing or fails."""
    seeds = list(a.keep_best_seeds) if a.keep_best_seeds else list(range(a.seed, a.seed + a.seeds))
    batches = [seeds[:1], seeds[1:]] if a.seeds_auto else [seeds]
    names = (f"{top}_routed.json", f"{top}.fasm", "report.json", "nextpnr.log")

    def one(s):
        d = out / "seeds" / f"s{s}"
        if a.keep_best_seeds:
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        ex = list(extra)
        dm = dm_cache.prepare(dm_key, d)
        if dm:
            ex += ["-o", f"delay-matrix={dm}"]
        cmd = [npnr, "--device", a.part, "--json", str(js), "-o", f"xdc={xdc}", "--seed", str(s), "--freq", str(a.freq),
               "--write", str(d / names[0]), "-o", f"fasm={d / names[1]}", "--report", str(d / names[2])] + ex
        if dry:
            print(f"[dry] nextpnr seed {s}: {' '.join(cmd)}")
            return s, False, None, {}, None
        with open(d / names[3], "w") as f:
            rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
        done = rc == 0 and (d / names[1]).exists()
        if done:
            dm_cache.publish(dm_key, d)
        return s, done, *seed_score(d / names[3]), rc

    def show(r):
        s, done, score, clk, rc = r
        txt = ", ".join(f"{c} {f:.2f} MHz" for c, f in clk.items()) or "no clock report"
        if not done:
            log = out / "seeds" / f"s{s}" / names[3]
            hold = log.exists() and "Hold/min time violation" in log.read_text(errors="ignore")
            txt = (f"failed (rc {rc}" + ("; misses timing: " + txt if score is not None and score < 1.0 else "") +
                   ("; nextpnr reports a hold violation" if hold else "") + ")")
        return txt

    def record(best):
        (out / "seeds.json").write_text(json.dumps({"kept": best, "auto": bool(a.seeds_auto), "max": a.seeds, "runs": [
            {"seed": s, "ok": done, "score": score, "fmax_mhz": clk or None, "rc": rc}
            for s, done, score, clk, rc in res]}, indent=1) + "\n")

    how = "the others only if it misses timing" if a.seeds_auto else "keeping the best routed Fmax"
    print(f"[{'dry' if dry else 'run'}] nextpnr: seeds {seeds[0]}..{seeds[-1]}, {how}")
    t0 = time.time()
    res = []
    for i, batch in enumerate(batches):
        if not batch:
            break
        if i:
            if dry:
                print(f"[dry] seeds {batch[0]}..{batch[-1]} only if seed {seeds[0]} misses timing or fails")
                break
            _, done, score, _, _ = res[0]
            if done and (score is None or score >= 1.0):
                break
            why = f"misses timing ({score:.3f} of the target)" if score is not None and score < 1.0 else "failed"
            print(f"        seed {seeds[0]} {why}, trying seeds {batch[0]}..{batch[-1]}")
        with ThreadPoolExecutor(max_workers=max(1, min(CONFIG["seed_jobs"], len(batch)))) as ex:
            res += list(ex.map(one, batch))
    if dry:
        return
    if a.keep_best_seeds:
        keep_best_finish(res, out, names, show)
        return
    ok = [r for r in res if r[1]]
    if not ok:
        for r in res:
            print(f"        seed {r[0]}: {show(r)}")
        record(None)
        crossing_warnings(out / "seeds" / f"s{res[0][0]}" / names[3])
        sys.exit(f"nextpnr failed for every seed, see {out / 'seeds'}/s*/nextpnr.log and {out / 'seeds.json'}")
    best = max(ok, key=lambda r: (r[2] if r[2] is not None else float("-inf"), -r[0]))[0]
    for r in res:
        print(f"        seed {r[0]}: {show(r)}" + ("  <- kept" if r[0] == best else ""))
    src = out / "seeds" / f"s{best}"
    for n in names:
        shutil.copyfile(src / n, out / n)
    (out / CONFIG["rc_file"]).write_text("0\n")
    for s, *_ in res:
        if s != best:
            for p in (out / "seeds" / f"s{s}").iterdir():
                if p.name.endswith(CONFIG["drop"]):
                    p.unlink()
    record(best)
    print(f"        {time.time() - t0:.1f}s, kept seed {best}")


def rtl_root_differs(rtl, rel, root, reads, top, out, name="rtl_root_check", cwd_relative=False):
    """Why yosys reading the sources by their path relative to the rtl root, in it (--rtl-root), may elaborate another
    design than reading them by their absolute paths in this process's directory (the way without --rtl-root), or None.
    The two differ only in a file yosys looks up by a relative name: an `include or a $readmemh / $readmemb file, which
    yosys searches in its working directory first. Without either in the sources nothing is looked up; otherwise both
    frontends run (read + hierarchy) and their RTLIL must be equal once the source paths are mapped to the relative
    names (an include in a source directory shadowed by one in the rtl root, a memory file found relative to the old
    directory: the RTLIL differs, or one side fails). The sources are searched for the word "include", "readmem" and
    the macro token-paste operator anywhere, so a directive or system task spelled through a macro (`RM($read, memh))
    does not skip the check. reads gives the commands of the front end that will read the sources (yosys-slang looks
    up an `include next to the including file first, read_verilog in its working directory first; both look up a
    $readmem file in the working directory first), name the directory of the logs under out. cwd_relative: the front
    end writes source paths relative to its working directory (yosys-slang: `../src/a.sv` for /abs/src/a.sv), so
    those forms are mapped to the relative names too."""
    if not any(re.search(r"\binclude\b|readmem|``", Path(p).read_text(errors="replace")) for p in rtl):
        return None
    d = out / name
    d.mkdir(exist_ok=True)
    il = {}
    for side, files, cwd in (("old", rtl, None), ("root", rel, root)):
        f = d / f"{side}.il"
        f.unlink(missing_ok=True)
        with open(d / f"{side}.log", "w") as lf:
            r = subprocess.run([tool("yosys"), "-p", f"{reads(files)}; hierarchy -top {top}; write_rtlil {f}"],
                               cwd=cwd, stdout=lf, stderr=subprocess.STDOUT)
        if r.returncode != 0 or not f.exists():
            return (f"the frontend fails {'without' if side == 'old' else 'with'} --rtl-root "
                    f"({d / (side + '.log')})")
        il[side] = f.read_text(errors="replace")
        f.unlink()
    subs = {}
    for p, q in zip(rtl, rel):
        subs[p] = q
        pd, qd = os.path.dirname(p), os.path.dirname(q)
        subs[pd + "/"] = qd + "/" if qd else ""
        if cwd_relative:
            subs[os.path.relpath(p)] = q
            if os.path.relpath(pd) != ".":
                subs[os.path.relpath(pd) + "/"] = qd + "/" if qd else ""
    subs[f"{root}/"] = ""
    old = il["old"]
    for p in sorted(subs, key=len, reverse=True):
        old = old.replace(p, subs[p])
    if old != il["root"]:
        return (f"the frontend elaborates another design in the rtl root than without it (an `include or $readmem "
                f"file resolves to another file; {d})")
    return None


def is_error_line(line):
    """Whether a yosys log line is an error message (CONFIG["error_re"]), not a line that merely contains the word
    (yosys echoes the command and the source paths: a path like .../ERROR_CORR/top.v is not an error)."""
    return re.match(CONFIG["error_re"], line) is not None


def first_error(text):
    for line in text.splitlines():
        if is_error_line(line):
            return line.strip()[:200]
    return text.strip().splitlines()[-1][:200] if text.strip() else "no output"


def failed_in_frontend(text):
    """Whether a failed yosys run stopped while reading or elaborating the sources: the last step yosys announced in
    its log is one of CONFIG["frontend_steps"] (or none was announced). yosys stops at the error, so the last step is
    the one that failed; an error-looking line before it (a design's own `$display("ERROR: ...")`, printed while the
    sources are read) does not decide it, nor does where yosys' stderr lands among its buffered stdout."""
    step = None
    for line in text.splitlines():
        m = re.match(r"\d+(?:\.\d+)*\. Executing (.+)", line)
        if m:
            step = m.group(1)
    return step is None or step.startswith(CONFIG["frontend_steps"])


def slang_plugin():
    """The yosys-slang plugin file `plugin -i` loads: CONFIG["slang_plugin"] when it is a path (absolute: yosys may run
    in the rtl root), else <name>.so in the plugin directory of the yosys this script runs (ofx/defaults.py
    slang_plugin follows the same rule for the build key)."""
    p = CONFIG["slang_plugin"]
    if "/" in p:
        return Path(p).resolve()
    return Path(tool("yosys")).resolve().parent.parent / "share" / "yosys" / "plugins" / f"{p}.so"


def slang_sha256():
    try:
        return hashlib.sha256(slang_plugin().read_bytes()).hexdigest()
    except OSError:
        return None


def read_cmd(fe, slang_args, rtl, top, a):
    """The yosys commands that read the sources; --incdir / --define go to either front end (none given: the
    commands are the ones before those options existed)."""
    if fe == "slang":
        opts = [x for d in a.incdir for x in ("-I", d)] + [x for d in a.define for x in ("-D", d)]
        sargs = " ".join(["-DSYNTHESIS", "--top", top] + opts + slang_args)
        so = CONFIG["slang_plugin"] if "/" not in CONFIG["slang_plugin"] else slang_plugin()
        return f"plugin -i {so}; read_slang {sargs} {' '.join(rtl)}"
    opts = "".join(f" -I{d}" for d in a.incdir) + "".join(f" -D{d}" for d in a.define)
    return f"read_verilog -sv{opts} {' '.join(rtl)}"


def sources_digest(rtl):
    h = hashlib.sha256()
    for f in rtl:
        p = Path(f)
        h.update(f.encode() + b"\0" + (p.read_bytes() if p.exists() else b"") + b"\0")
    return h.hexdigest()[:16]


def frontend_record(rec):
    """frontend.json as written by yosys_stage, or None when it is missing, unreadable or lacks a field this version
    reads (an older layout)."""
    try:
        r = json.loads(rec.read_text())
    except (OSError, ValueError):
        return None
    ok = (isinstance(r, dict) and r.get("frontend") in CONFIG["names"] and isinstance(r.get("why"), str)
          and isinstance(r.get("slang_args"), list) and all(isinstance(x, str) for x in r["slang_args"]))
    return r if ok else None


def yosys_stage(a, rtl, where, top, synth, js, out, dry):
    """The yosys stage with the front end of --frontend; returns (frontend, read_slang arguments, why, the directory
    yosys ran in). Every run asks where(frontend, read_slang arguments, quiet) for the directory and the source names
    of that front end (the rtl root check runs with the front end that reads). auto: the stage runs exactly as with
    --frontend builtin (same command, same netlist); only when that run fails while reading or elaborating the sources
    (failed_in_frontend) does it run again with yosys-slang, the built-in run's log kept as yosys_builtin.log. The
    choice is recorded in frontend.json; a later run on the same sources goes to yosys-slang directly."""
    log, rec = out / "yosys.log", out / "frontend.json"

    def run(fe, sargs, fatal=True, quiet=False):
        cwd, files = where(fe, sargs, quiet)
        ok = stage("yosys", js, [tool("yosys"), "-p", f"{read_cmd(fe, sargs, files, top, a)}; {synth}; write_json {js}"],
                   log, dry, cwd=cwd, fatal=fatal)
        return ok, cwd
    if a.frontend != "auto":
        fe, sargs = a.frontend or "builtin", (list(a.slang_arg) if a.frontend == "slang" else [])
        if a.frontend:
            print(f"frontend: {CONFIG['names'][fe]} (--frontend {a.frontend})", flush=True)
        _, cwd = run(fe, sargs)
        return fe, sargs, "--frontend " + a.frontend if a.frontend else "default", cwd
    if dry:
        print(f"[dry] frontend auto: {CONFIG['names']['builtin']}; {CONFIG['names']['slang']} if it fails to read "
              f"the design")
        _, cwd = run("builtin", [])
        return "builtin", [], "auto (dry run)", cwd
    old = frontend_record(rec)
    if js.exists() and rec.exists() and old is None:
        print(f"[redo] yosys: {rec.name} is unreadable or of an older layout, the front end of {js.name} is unknown")
        for p in [js, out / CONFIG["rc_file"]] + [out / f"{top}{e}" for e in ("_routed.json", ".fasm", ".frames", ".bit")]:
            p.unlink(missing_ok=True)
    if js.exists():
        old = old or {"frontend": "builtin", "slang_args": [], "why": "auto: netlist of an earlier run"}
        print(f"[skip] yosys: {js.name} exists")
        print(f"frontend: {CONFIG['names'][old['frontend']]} ({old['why']})", flush=True)
        return old["frontend"], old["slang_args"], old["why"], None
    digest = sources_digest(rtl) + "".join(f" I{d}" for d in a.incdir) + "".join(f" D{d}" for d in a.define)
    slang_args = CONFIG["auto_slang_args"] + list(a.slang_arg)
    if old and old.get("sources") == digest and old["frontend"] == "slang":
        why = old["why"]
    else:
        ok, cwd = run("builtin", [], fatal=False, quiet=True)
        if ok:
            why = "auto: the built-in parser reads the design"
            rec.write_text(json.dumps({"frontend": "builtin", "slang_args": [], "why": why, "sources": digest},
                                      indent=1) + "\n")
            print(f"frontend: {CONFIG['names']['builtin']} ({why})", flush=True)
            return "builtin", [], why, cwd
        text = log.read_text(errors="replace")
        if not failed_in_frontend(text):
            sys.exit(f"yosys failed after reading the design (not a front-end failure), see {log}")
        js.unlink(missing_ok=True)
        log.replace(out / "yosys_builtin.log")
        why = f"auto: the built-in parser fails: {first_error(text)} (yosys_builtin.log)"
    rec.write_text(json.dumps({"frontend": "slang", "slang_args": slang_args, "why": why, "sources": digest,
                               "slang_plugin_sha256": slang_sha256()}, indent=1) + "\n")
    print(f"frontend: {CONFIG['names']['slang']} ({why})", flush=True)
    _, cwd = run("slang", slang_args)
    return "slang", slang_args, why, cwd


def versions():
    info = json.loads((ROOT / "toolchain" / "openxc7-BUILD-INFO.json").read_text())
    ys = subprocess.run([tool("yosys"), "-V"], capture_output=True, text=True).stdout.strip()
    return {
        "yosys": ys,
        "oss_cad_suite": (OCS / "VERSION").read_text().strip(),
        "openxc7_release": info["release-tag"],
        "nextpnr_xilinx": info["nextpnr-xilinx-revision"],
        "prjxray": info["prjxray-revision"],
        "prjxray_db": info["prjxray-db-revision"],
        "fasm": info["fasm-revision"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("--top")
    ap.add_argument("--xdc")
    ap.add_argument("--part", default=CONFIG["part"])
    ap.add_argument("--family", help="prjxray-db family (default: the configured family, or looked up for a --part "
                                     "other than the configured one)")
    ap.add_argument("--freq", default=CONFIG["freq_mhz"], help="nextpnr --freq target in MHz")
    ap.add_argument("--seed", type=int, default=CONFIG["seed"])
    ap.add_argument("--seeds", type=int, default=1, help="place and route this many seeds (--seed upwards) in "
                    "parallel and keep the one with the best routed Fmax")
    ap.add_argument("--keep-best-seeds", type=lambda x: [int(t) for t in x.split(",")],
                    help="comma list of seeds: place and route all of them, rank them with flow/keepbest.py (also "
                         "seeds that miss timing), install the best and write keep_best.json")
    ap.add_argument("--seeds-auto", action="store_true", help="with --seeds N: run --seed alone first, and the "
                    "other N-1 seeds only if it misses timing (or fails)")
    ap.add_argument("--rtl", nargs="+", help="source files relative to the design dir (default: all .v/.sv)")
    ap.add_argument("--rtl-root", help="run yosys in this directory and give it the source files relative to it: "
                                       "yosys names cells after the source file name, and ABC's mapping follows "
                                       "those names, so the netlist then does not depend on where the sources live")
    ap.add_argument("--name", help="build name (default: <part>_s<seed>)")
    ap.add_argument("--opt", action="append", default=[], help="extra nextpnr -o option, e.g. preplaced=FILE")
    ap.add_argument("--stop-after", choices=["yosys"], help="stop after this stage")
    ap.add_argument("--json", help="use this synthesized json instead of running yosys")
    ap.add_argument("--nextpnr", default=CONFIG["nextpnr"], help="nextpnr binary to use instead of the toolchain's nextpnr-xilinx")
    ap.add_argument("--chipdb", default=CONFIG["chipdb"], help="chipdb file passed to nextpnr as --chipdb")
    ap.add_argument("--out", help="output directory (default: build/openxc7/<design>/<name>)")
    ap.add_argument("--nextpnr-arg", action="append", default=[], help="extra nextpnr argument, e.g. --nextpnr-arg=--router2-region-keep-out")
    ap.add_argument("--synth", help="yosys synthesis commands instead of 'synth_xilinx -flatten -abc9 -arch xc7 -top TOP' "
                                     "({top} is replaced)")
    ap.add_argument("--db-root", help="prjxray-db root (with the family directories) for fasm2frames and xc7frames2bit")
    ap.add_argument("--frontend", choices=["builtin", "slang", "auto"],
                    help="SystemVerilog front end: yosys read_verilog -sv (builtin, the default) or the yosys-slang "
                         "plugin shipped with oss-cad-suite (slang: plugin -i slang; read_slang); auto: builtin when "
                         "it reads the design, else slang (what ofx build uses); docs/sv-frontend.md")
    ap.add_argument("--slang-arg", action="append", default=[],
                    help="extra read_slang option, e.g. --slang-arg=--ignore-initial")
    ap.add_argument("--incdir", action="append", default=[], help="include directory for either front end")
    ap.add_argument("--define", action="append", default=[], help="macro (NAME or NAME=VALUE) for either front end")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    dry = CONFIG["dry_run"] and not a.run
    if a.keep_best_seeds:
        a.seeds, a.seeds_auto = len(a.keep_best_seeds), False
    family = a.family or (CONFIG["family"] if a.part == CONFIG["part"] else device.resolve(a.part)["family"])
    src = ROOT / "designs" / a.design
    top = a.top or a.design
    xdc = Path(a.xdc) if a.xdc else next(src.glob("*.xdc"))
    out = Path(a.out).resolve() if a.out else ROOT / "build" / "openxc7" / a.design / (a.name or f"{a.part}_s{a.seed}")
    out.mkdir(parents=True, exist_ok=True)
    if a.rtl:
        rtl = [str(src / p) for p in a.rtl]
    else:
        rtl = sorted(str(p) for p in src.glob("*.v")) + sorted(str(p) for p in src.glob("*.sv"))
    extra = [x for o in a.opt for x in ("-o", o)] + a.nextpnr_arg
    npnr = str(Path(a.nextpnr).resolve()) if a.nextpnr else tool("nextpnr-xilinx")
    if a.chipdb:
        extra += ["--chipdb", str(Path(a.chipdb).resolve())]
    js, rjs, fasm, frames, bit = (out / f"{top}{e}" for e in (".json", "_routed.json", ".fasm", ".frames", ".bit"))
    synth = a.synth.replace("{top}", top) if a.synth else f"synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
    if a.rtl_root:
        root = Path(a.rtl_root).resolve()
        rel = [os.path.relpath(Path(p).resolve(), root) for p in rtl]

    def where(fe, sargs, quiet=False):
        """(directory, source names) for yosys reading the sources with front end fe: the rtl root and the names
        relative to it, unless rtl_root_differs finds that this front end elaborates another design there; then this
        process's directory and the absolute paths, as without --rtl-root. quiet: no line when the front end cannot read
        the sources at all (auto's built-in attempt: the frontend line that follows says why)."""
        if not a.rtl_root:
            return None, rtl
        why = None if dry or js.exists() else rtl_root_differs(
            rtl, rel, root, lambda files: read_cmd(fe, sargs, files, top, a), top, out,
            "rtl_root_check" if fe == "builtin" else f"rtl_root_check_{fe}", fe == "slang")
        if not why:
            return root, rel
        if not (quiet and why.startswith("the frontend fails without")):
            print(f"rtl root {root}: {why}; yosys reads the sources by their absolute paths in {Path.cwd()} instead, "
                  f"as without --rtl-root (cell names then depend on where the project lives)")
        return None, rtl
    db = Path(a.db_root).resolve() if a.db_root else DB
    if a.json:
        fe, slang_args, fe_why = "builtin", [], "--json"
        stage("copy-json", js, ["cp", a.json, str(js)], out / "copy.log", dry)
    else:
        ran = not dry and not js.exists()
        fe, slang_args, fe_why, ycwd = yosys_stage(a, rtl, where, top, synth, js, out, dry)
        if ran:
            (out / "yosys.cwd").write_text(f"{ycwd or Path.cwd()}\n")
    if not dry and js.exists() and not fasm.exists() and os.environ.get("OFX_GT_DEFAULTS") != "0":
        subprocess.run([sys.executable, str(ROOT / "flow" / "gt_json_defaults.py"), str(js)], check=True)
    if not dry and js.exists() and os.environ.get("OFX_GT_CLOCKS") != "0":
        gx = out / f"{top}.gtclk.xdc"
        gx.unlink(missing_ok=True)
        rc = subprocess.run([sys.executable, str(ROOT / "flow" / "gt_clocks.py"), str(js), top, str(xdc), str(gx)]).returncode
        if rc != 0:
            print(f"gt_clocks failed (rc {rc}): GT output clocks are not derived, the XDC is used as it is")
        elif gx.exists():
            xdc = gx
    if a.stop_after == "yosys":
        return
    dm_key = None
    base_extra = extra
    done = nextpnr_done(out, fasm)
    if not done and fasm.exists():
        print(f"[redo] nextpnr: {fasm.name} is from a nextpnr run that failed or was cut off "
              f"(no exit 0 in {CONFIG['rc_file']} or nextpnr.log)")
    if not dry and not done:
        for p in (out / CONFIG["rc_file"], out / "nextpnr.log", frames, bit):
            p.unlink(missing_ok=True)
        try:
            dm_key = dm_cache.key(npnr, a.part, device.resolve(a.part)["fabric"], extra, a.chipdb)
        except (ValueError, OSError):
            dm_key = None
        dm_file = dm_cache.prepare(dm_key, out)
        if dm_file:
            extra = extra + ["-o", f"delay-matrix={dm_file}"]
    if a.seeds > 1 and not done:
        best_of_seeds(a, npnr, js, xdc, top, out, base_extra, dm_key, dry)
        if dry:
            return
        done = True
    stage("nextpnr", fasm, [npnr, "--device", a.part, "--json", str(js), "-o", f"xdc={xdc}",
                            "--seed", str(a.seed), "--freq", str(a.freq),
                            "--write", str(rjs), "-o", f"fasm={fasm}", "--report", str(out / "report.json")] + extra,
          out / "nextpnr.log", dry, done=done, rc_file=out / CONFIG["rc_file"])
    dm_cache.publish(dm_key, out)
    f2f = tool("fasm2frames")
    py, script = OXC7 / "libexec" / "tabbypy3", OXC7 / "libexec" / "fasm2frames"
    if os.environ.get("OFX_FAST_F2F") != "0" and Path(f2f) == OXC7 / "bin" / "fasm2frames" and py.exists() and script.exists():
        f2f = (f"PATH={OXC7 / 'bin'}:$PATH PYTHONEXECUTABLE={py} {py} {ROOT / 'flow' / 'fasm2frames_fast.py'} {script}")
    tmp = Path(f"{frames}.tmp")
    done = frames.exists() and frames.stat().st_size > 0
    if not dry and not done:
        bit.unlink(missing_ok=True)
    stage("fasm2frames", frames, ["bash", "-c", f"{f2f} --part {a.part} --db-root {db / family} {fasm} > {tmp} && "
                                                f"mv {tmp} {frames}"],
          out / "fasm2frames.log", dry, done=done)
    stage("xc7frames2bit", bit, [tool("xc7frames2bit"), f"--part_file={db / family / a.part / 'part.yaml'}",
                                 f"--part_name={a.part}", f"--frm_file={frames}", f"--output_file={bit}"],
          out / "xc7frames2bit.log", dry)
    if not dry:
        v = versions()
        if a.nextpnr:
            v["nextpnr_binary"] = npnr
            v["nextpnr_version"] = subprocess.run([npnr, "--version"], capture_output=True, text=True).stderr.strip()
        if a.chipdb:
            v["chipdb"] = str(Path(a.chipdb).resolve())
        if a.synth:
            v["synth"] = synth
        if a.db_root:
            v["prjxray_db_root"] = str(db)
        if fe != "builtin":
            v["frontend"] = fe
            v["slang_args"] = slang_args
            v["slang_plugin"], v["slang_plugin_sha256"] = str(slang_plugin()), slang_sha256()
            if a.frontend == "auto":
                v["frontend_why"] = fe_why
        (out / "versions.json").write_text(json.dumps(v, indent=2) + "\n")
        print(f"bitstream: {bit}")


if __name__ == "__main__":
    main()
