import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device
import dm_cache
import keepbest
import rfold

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
    "seed_mem_kb": 2 * 1024 * 1024,
    "seed_mem_reserve_kb": 2 * 1024 * 1024,
    "seed_mem_per_json_kb": 100,
    "create_clock_re": r"(?m)^[^#\n]*\bcreate_clock\b",
    "fmax_freq_mhz": 500,
    "fmax_record": "fmax_mode.json",
    "fmax_off_record": "fmax_off.txt",
    "fold_dir": "fold_member",
    "fold_member_key": os.environ.get("RFT_NO_FMKEY") != "1",
    "fold_member_catch": True,
    "fold_member_cached": ("skipped", "failed"),
    "fold_member_mem_factor": 1.0,
    "fold_member_mem_min_kb": 2 * 1024 * 1024,
    "placer_member_fallback": True,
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
    keys = ("clock crossings through an MMCM / PLL", "clock crossings between clock buffers",
            "hold is not checked across clock buffers",
            "hold-model: not modelled:")
    seen = []
    for line in (Path(log).read_text(errors="ignore").splitlines() if Path(log).exists() else []):
        if any(k in line for k in keys) and line not in seen:
            seen.append(line)
            print(f"        {line}")


def fmax_summary(a, out, miss):
    text = (out / "nextpnr.log").read_text(errors="ignore")
    clocks = {c: float(f) for c, f, _ in re.findall(keepbest.FMAX_RE, text)}
    try:
        sd = json.loads((out / "seeds.json").read_text())
    except (OSError, ValueError):
        sd = None
    try:
        kb = json.loads((out / "keep_best.json").read_text())
    except (OSError, ValueError):
        kb = None
    run = {}
    if kb and kb.get("winner"):
        seed, n = kb["winner"]["seed"], len(kb["variants"])
    elif sd and sd.get("kept") is not None:
        seed, n = sd["kept"], len(sd["runs"])
        if sd.get("kept_netlist"):
            run["netlist"] = sd["kept_netlist"]
        if sd.get("kept_member"):
            run["member"] = sd["kept_member"]
    else:
        seed, n = a.seed, 1
    pairs = {p: w for p, (_, w) in keepbest.pair_misses(text).items()}
    rec = {"mode": "as fast as possible: no clock constraint", "nominal_target_mhz": float(a.freq),
           "nominal_target_missed": miss is not None, "fmax_mhz": clocks, "clock_pairs_below_target": pairs,
           "seed": seed, "seeds_run": n, **run}
    (out / CONFIG["fmax_record"]).write_text(json.dumps(rec, indent=1) + "\n")
    got = ", ".join(f"{c} {f:.2f} MHz" for c, f in clocks.items()) or "no clock report"
    kept_what = ((f" ({run['netlist']} netlist)" if run.get("netlist") else "") +
                 (f" ({run['member']} placer member)" if run.get("member") else ""))
    if pairs:
        got += "; clock pairs: " + ", ".join(f"{p} {w}" for p, w in pairs.items())
    print(f"no clock constraint: built as fast as possible (nominal target {a.freq} MHz for every clock, not a "
          f"requirement; best of {n} seed(s), kept seed {seed}{kept_what}); achieved Fmax: {got}", flush=True)


def nextpnr_done(out, fasm):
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
    try:
        text = Path(log).read_text(errors="ignore")
    except OSError:
        return None, {}
    clocks = {c: (float(f), float(t)) for c, f, t in re.findall(CONFIG["fmax_re"], text)}
    if not clocks:
        return None, {}
    pairs = [r for r, _ in keepbest.pair_misses(text).values()]
    return min([f / t for f, t in clocks.values()] + pairs), {c: f for c, (f, _) in clocks.items()}


def seed_mem_kb(js):
    try:
        size = Path(js).stat().st_size
    except OSError:
        size = 0
    return max(CONFIG["seed_mem_kb"], CONFIG["seed_mem_per_json_kb"] * size // 1024)


def mem_available_kb():
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"):
                return int(ln.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def seed_variants(res, out, names, kind="unfolded", placer=None):
    variants = []
    for s, done, score, clk, rc, *u in res:
        pm = len(u) > 1 and u[1]
        name = member_name(s, kind if u and u[0] else None, pm)
        d = out / "seeds" / name
        log = d / names[3]
        text = log.read_text(errors="ignore") if log.exists() else ""
        sc, fm, met, hold = keepbest.parse_log(text)
        ok = (d / names[1]).exists() and keepbest.log_finished(log) and (sc is not None or rc == 0)
        variants.append({"name": name, "seed": s, "ok": ok, "met": met or (sc is None and rc == 0), "score": sc,
                         "fmax_mhz": fm or None, "hold_violations": hold, "rc": rc, "dir": f"seeds/{name}",
                         "status": keepbest.status(text, rc)})
        if u and u[0]:
            variants[-1]["netlist"] = kind
        if pm:
            variants[-1]["member"] = placer or "placer"
    return variants


def member_name(seed, kind=None, placer=False):
    return f"s{seed}" + {"unfolded": "u", "folded": "f"}.get(kind or "", "") + ("p" if placer else "")


def keep_best_finish(res, out, names, show, accept=False):
    variants = seed_variants(res, out, names)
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
        if accept and keepbest.timing_miss(out, out / names[1]):
            return
        crossing_warnings(out / names[3])
        sys.exit(f"nextpnr failed for the best seed {w['seed']} (rc {w['rc']}), see {out / names[3]}")


def best_of_seeds(a, npnr, js, xdc, top, out, extra, dm_key, dry, unfold=None, fold=None, placer=None):
    seeds = list(a.keep_best_seeds) if a.keep_best_seeds else list(range(a.seed, a.seed + a.seeds))
    alt, kind = (unfold, "unfolded") if unfold is not None else (fold, "folded") if fold is not None else (None, None)
    pname, pargs = placer if placer else (None, None)
    use_p = bool(pargs) and len(seeds) > 1 and not a.keep_best_seeds
    mems = [(s, False, False) for s in seeds]
    if alt is not None and len(seeds) > 1 and not a.keep_best_seeds:
        rest = [(s, False, False) for s in seeds[1:-1]]
        if use_p and rest:
            rest[0] = (rest[0][0], kind == "folded", True)
        mems = [(seeds[0], False, False), (seeds[0], True, False)] + rest
    elif use_p:
        mems = [(seeds[0], False, False), (seeds[-1], False, True)] + [(s, False, False) for s in seeds[1:-1]]
    p_elsewhere = any(p and not u for _, u, p in mems)
    batches = [mems[:1], mems[1:]] if a.seeds_auto else [mems]
    names = (f"{top}_routed.json", f"{top}.fasm", "report.json", "nextpnr.log")
    fmax = getattr(a, "fmax_mode", False)
    accept = getattr(a, "bitstream_on_miss", False) or fmax
    ujs = []
    alt_lock = threading.Lock()
    alt_memo = []

    def alt_net():
        with alt_lock:
            if not alt_memo:
                alt_memo.append(fold() if kind == "folded" else (unfold(), None))
            return alt_memo[0]

    def mdir(s, u, p=False):
        return out / "seeds" / member_name(s, kind if u else None, p)

    def label(s, u, p=False):
        t = f"{s} ({kind} netlist)" if u else f"{s}"
        return t + (f" ({pname} placer member)" if p else "")

    def span(batch):
        if any(u or p for _, u, p in batch):
            return ", ".join((f"the {kind} netlist at seed " if u else "seed ") + str(s) +
                             (f" with the {pname} placer member" if p else "") for s, u, p in batch)
        return f"seeds {batch[0][0]}..{batch[-1][0]}"

    def usable(r):
        s, done, _, _, rc, u, p = r
        if done or not fmax or rc is None:
            return done
        d = mdir(s, u, p)
        log = d / names[3]
        return (d / names[1]).exists() and keepbest.log_finished(log) and \
            keepbest.miss_only(log.read_text(errors="ignore"), rc)

    def one(m):
        s, u, p = m
        net = js
        if u and kind == "folded":
            net, why = (None, None) if dry else alt_net()
            if net is None and not dry:
                if p:
                    s, u, p, net = s, False, False, js
                else:
                    p = use_p and not p_elsewhere and CONFIG["placer_member_fallback"]
                    print(f"        reset_fold member: {why}; seed {seeds[-1]} on the build's netlist instead"
                          + (f" (the {pname} placer member)" if p else ""), flush=True)
                    s, u, net = seeds[-1], False, js
            elif not dry:
                print(f"        reset_fold member: seed {s} on the folded netlist ({net.relative_to(out)})"
                      + (f" with the {pname} placer member" if p else ""), flush=True)
                ujs[:] = [net]
        elif u:
            net = None if dry else alt_net()[0]
            if net is None and not dry:
                p = use_p and not p_elsewhere and CONFIG["placer_member_fallback"]
                print(f"        reset_fold: no unfolded netlist (see {out / 'yosys.unfolded.log'}); seed {seeds[-1]} "
                      f"on the folded netlist instead" + (f" (the {pname} placer member)" if p else ""), flush=True)
                s, u, net = seeds[-1], False, js
            else:
                ujs[:] = [net]
        d = mdir(s, u, p)
        if a.keep_best_seeds:
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        ex = list(extra) + (list(pargs) if p else [])
        dm = dm_cache.prepare(dm_key, d)
        if dm:
            ex += ["-o", f"delay-matrix={dm}"]
        cmd = [npnr, "--device", a.part, "--json", str(net or js), "-o", f"xdc={xdc}", "--seed", str(s), "--freq",
               str(a.freq), "--write", str(d / names[0]), "-o", f"fasm={d / names[1]}", "--report", str(d / names[2])] + ex
        if dry:
            print(f"[dry] nextpnr seed {label(s, u, p)}: {' '.join(cmd)}")
            return s, False, None, {}, None, u, p
        with open(d / names[3], "w") as f:
            rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
        done = rc == 0 and (d / names[1]).exists()
        if done:
            dm_cache.publish(dm_key, d)
        return s, done, *seed_score(d / names[3]), rc, u, p

    def show(r):
        s, done, score, clk, rc, u, p = r
        txt = ", ".join(f"{c} {f:.2f} MHz" for c, f in clk.items()) or "no clock report"
        if not done and usable(r):
            txt += f" (nominal {a.freq} MHz target missed, no constraint)"
        elif not done:
            log = mdir(s, u, p) / names[3]
            hold = log.exists() and "Hold/min time violation" in log.read_text(errors="ignore")
            txt = (f"failed (rc {rc}" + ("; misses timing: " + txt if score is not None and score < 1.0 else "") +
                   ("; nextpnr reports a hold violation" if hold else "") + ")")
        return txt

    def record(best, missed=False):
        doc = {"kept": best[0] if best else None, "auto": bool(a.seeds_auto), "max": a.seeds, "runs": [
            {"seed": s, "ok": done, "score": score, "fmax_mhz": clk or None, "rc": rc, **({"netlist": kind} if u
                                                                                          else {}),
             **({"member": pname} if p else {})}
            for s, done, score, clk, rc, u, p in res]}
        if best and best[1]:
            doc["kept_netlist"] = kind
        if best and best[2]:
            doc["kept_member"] = pname
        if kind == "folded" and getattr(fold, "state", {}).get("rec") is not None:
            doc["fold_member"] = fold_report(fold.state["rec"], bool(best and best[1]),
                                             pname if best and best[1] and best[2] else None)
        if missed:
            doc["missed"] = True
        if fmax:
            doc["fmax_mode"] = True
        (out / "seeds.json").write_text(json.dumps(doc, indent=1) + "\n")

    how = "the others only if it misses timing" if a.seeds_auto else "keeping the best routed Fmax"
    if fmax and a.seeds_auto:
        how = "all of them (no clock constraint: as fast as possible), keeping the best routed Fmax"
    print(f"[{'dry' if dry else 'run'}] nextpnr: seeds {seeds[0]}..{seeds[-1]}, {how}")
    if len(mems) > 1 and mems[1][1] and kind == "unfolded":
        print(f"        reset_fold: the second member is seed {seeds[0]} on the unfolded netlist (instead of seed "
              f"{seeds[-1]}); a tie keeps the folded netlist")
    if use_p:
        pm = [m for m in mems if m[2]]
        where = (f"member {mems.index(pm[0]) + 1}: " + label(*pm[0]) if pm else
                 f"member 2 where the {kind} netlist cannot be used")
        print(f"        {pname} placer member ({' '.join(pargs)}): {where}, in the place of a plain seed; a tie keeps "
              f"the plain run")
    if a.seeds_auto and (getattr(a, "seeds_parallel", False) or fmax) and len(seeds) > 1:
        need = len(seeds) * seed_mem_kb(js) + CONFIG["seed_mem_reserve_kb"]
        if kind == "folded" and len(mems) > 1 and mems[1][1]:
            need += max(CONFIG["fold_member_mem_min_kb"], int(CONFIG["fold_member_mem_factor"] * seed_mem_kb(js)))
        ma = mem_available_kb()
        kept = "the fastest is kept" if fmax else f"seed {seeds[0]} is kept when it meets timing"
        if dry:
            print(f"[dry] seeds_parallel: all {len(seeds)} seeds start at once when MemAvailable >= {need // 1024} MB "
                  f"({kept})")
        elif ma is not None and ma >= need:
            batches = [mems]
            print(f"        seeds_parallel: all {len(seeds)} seeds at once (MemAvailable {ma // 1024} MB); {kept}")
        else:
            print(f"        seeds_parallel: MemAvailable {'unknown' if ma is None else f'{ma // 1024} MB'} < "
                  f"{need // 1024} MB, seed {seeds[0]} runs alone first")
    t0 = time.time()
    res = []
    for i, batch in enumerate(batches):
        if not batch:
            break
        if i:
            if dry:
                print(f"[dry] {span(batch)} " + ("after it" if fmax else
                                                 f"only if seed {seeds[0]} misses timing or fails"))
                break
            _, done, score, _, _, _, _ = res[0]
            if fmax:
                print(f"        {span(batch)} (no clock constraint: every seed runs)")
            else:
                if done and (score is None or score >= 1.0):
                    break
                why = f"misses timing ({score:.3f} of the target)" if score is not None and score < 1.0 else "failed"
                print(f"        seed {seeds[0]} {why}, trying {span(batch)}")
        with ThreadPoolExecutor(max_workers=max(1, min(CONFIG["seed_jobs"], len(batch)))) as ex:
            res += list(ex.map(one, batch))
    if dry:
        return
    if kind == "folded" and not any(r[5] for r in res):
        res.sort(key=lambda r: r[0])
    if a.keep_best_seeds:
        keep_best_finish(res, out, names, show, accept)
        return
    ok = [r for r in res if usable(r)]
    if a.seeds_auto and not fmax and ok and ok[0] is res[0] and (res[0][2] is None or res[0][2] >= 1.0):
        ok = ok[:1]
    missed = None
    if not ok:
        order = keepbest.rank(seed_variants(res, out, names, kind or "unfolded", pname))
        if not order:
            for r in res:
                print(f"        seed {label(r[0], r[5], r[6])}: {show(r)}")
            record(None)
            crossing_warnings(mdir(res[0][0], res[0][5], res[0][6]) / names[3])
            sys.exit(f"nextpnr failed for every seed, see {out / 'seeds'}/s*/nextpnr.log and {out / 'seeds.json'}")
        missed = order[0]
    if missed:
        best = (missed["seed"], kind is not None and missed.get("netlist") == kind, "member" in missed)
    else:
        b = max(ok, key=lambda r: (r[2] if r[2] is not None else float("-inf"), -r[0], not r[5], not r[6]))
        best = (b[0], b[5], b[6])
    for r in res:
        print(f"        seed {label(r[0], r[5], r[6])}: {show(r)}" + ("  <- kept" if (r[0], r[5], r[6]) == best else ""))
    src = mdir(*best)
    for n in names:
        if missed and not (src / n).exists():
            (out / n).unlink(missing_ok=True)
            continue
        shutil.copyfile(src / n, out / n)
    (out / CONFIG["rc_file"]).write_text(f"{missed['rc'] if missed else next(r[4] for r in res if (r[0], r[5], r[6]) == best)}\n")
    for s, *_, u, pm in res:
        if (s, u, pm) != best:
            for p in mdir(s, u, pm).iterdir():
                if p.name.endswith(CONFIG["drop"]):
                    p.unlink()
    if best[1] and ujs and kind == "folded":
        fdir = ujs[0].parent
        shutil.copyfile(js, fdir / f"{top}.unfolded.json")
        shutil.copyfile(ujs[0], js)
        rec = rfold.read(fdir) or {}
        rec["installed"] = "folded"
        rfold.write(fdir, rec)
        fold.state["rec"] = rec
        print(f"        reset_fold member: the folded netlist is kept ({js.name}; the build's own netlist is "
              f"{fdir.name}/{top}.unfolded.json)")
    elif best[1] and ujs:
        shutil.copyfile(js, out / f"{top}.folded.json")
        shutil.copyfile(ujs[0], js)
        rec = rfold.read(out) or {}
        rec["installed"] = "unfolded"
        rfold.write(out, rec)
        rfold.vouch(out, js)
        print(f"        reset_fold: the unfolded netlist is kept ({js.name}; the folded one is {top}.folded.json)")
    record(best, missed is not None)
    print(f"        {time.time() - t0:.1f}s, kept seed {label(*best)}")
    if missed:
        hold = f", {missed['hold_violations']} hold violation(s) left" if missed["hold_violations"] else ""
        sc = "no timing report" if missed["score"] is None else f"{missed['score']:.3f} of the target"
        if accept and keepbest.timing_miss(out, out / names[1]):
            print(f"        no seed met timing; kept seed {label(*best)}, the best of {len(res)} ({sc})")
            return
        crossing_warnings(out / names[3])
        sys.exit(f"nextpnr: no seed met timing; kept seed {label(*best)}, the best of {len(res)} ({sc}{hold}), "
                 f"see {out / names[3]} and {out / 'seeds.json'}")


def rtl_root_differs(rtl, rel, root, reads, top, out, name="rtl_root_check", cwd_relative=False):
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
    return re.match(CONFIG["error_re"], line) is not None


def first_error(text):
    for line in text.splitlines():
        if is_error_line(line):
            return line.strip()[:200]
    return text.strip().splitlines()[-1][:200] if text.strip() else "no output"


def failed_in_frontend(text):
    step = None
    for line in text.splitlines():
        m = re.match(r"\d+(?:\.\d+)*\. Executing (.+)", line)
        if m:
            step = m.group(1)
    return step is None or step.startswith(CONFIG["frontend_steps"])


def slang_plugin():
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
    try:
        r = json.loads(rec.read_text())
    except (OSError, ValueError):
        return None
    ok = (isinstance(r, dict) and r.get("frontend") in CONFIG["names"] and isinstance(r.get("why"), str)
          and isinstance(r.get("slang_args"), list) and all(isinstance(x, str) for x in r["slang_args"]))
    return r if ok else None


def yosys_stage(a, rtl, where, top, synth, js, out, dry):
    log, rec = out / "yosys.log", out / "frontend.json"

    early = rfold.CONFIG["stop_cmd"] in synth

    def run(fe, sargs, fatal=True, quiet=False):
        cwd, files = where(fe, sargs, quiet)
        ok = stage("yosys", js, [tool("yosys"), "-p", f"{read_cmd(fe, sargs, files, top, a)}; {synth}; write_json {js}"],
                   log, dry, cwd=cwd, fatal=fatal and not early)
        if not ok and early and rfold.stopped(log):
            print("        reset_fold: nothing folds: the run stopped at the fold decision", flush=True)
            return True, cwd
        if not ok and fatal:
            sys.exit(f"yosys failed, see {log}")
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


def yosys_unfolded(a, where, fe, sargs, top, synth, dst, dlog, dry, what, out, rtl):
    us = rfold.unfolded(synth)
    if us is None:
        return False
    return yosys_script(a, where, fe, sargs, top, us, dst, dlog, dry, what, out, rtl)


def yosys_script(a, where, fe, sargs, top, us, dst, dlog, dry, what, out, rtl):
    cwd, files = where(fe, sargs, True)
    try:
        ycwd = Path((out / "yosys.cwd").read_text().strip())
        if a.rtl_root and ycwd != Path(a.rtl_root).resolve():
            cwd, files = None, rtl
    except OSError:
        pass
    return stage(what, dst, [tool("yosys"), "-p", f"{read_cmd(fe, sargs, files, top, a)}; {us}; write_json {dst}"],
                 dlog, dry, cwd=cwd, fatal=False)


def fold_members(a, where, fe, sargs, top, synth, js, out, rtl):
    rec = rfold.read(out)
    if not rec or rec.get("netlist") != "folded":
        return None
    fj, uj = out / f"{top}.folded.json", out / f"{top}.unfolded.json"
    if rec.get("installed") == "unfolded" and fj.exists():
        shutil.copyfile(js, uj)
        shutil.copyfile(fj, js)
        rec["installed"] = "folded"
        rfold.write(out, rec)

    def unfold():
        if not uj.exists():
            tmp = out / f"{top}.unfolded.tmp.json"
            tmp.unlink(missing_ok=True)
            if not yosys_unfolded(a, where, fe, sargs, top, synth, tmp, out / "yosys.unfolded.log", False,
                                  "yosys (unfolded netlist for the seeds)", out, rtl):
                return None
            if os.environ.get("OFX_GT_DEFAULTS") != "0":
                r = subprocess.run([sys.executable, str(ROOT / "flow" / "gt_json_defaults.py"), str(tmp)])
                if r.returncode != 0:
                    print(f"        reset_fold: gt_json_defaults failed on the unfolded netlist (rc {r.returncode})",
                          flush=True)
                    tmp.unlink(missing_ok=True)
                    return None
            tmp.replace(uj)
        return uj
    return unfold


def fold_verify(script, js, top, d, rerun, early=False):
    rec = rfold.finish(d, top, script, tool("yosys"), early=early)
    sk = rec.get("init_skip")
    if not sk or rerun is None:
        return rec
    f = d / rfold.CONFIG["files"]["skip"]
    do = (d / rfold.CONFIG["files"]["do"]).read_text(errors="replace").split("\n")
    mod = next((ln.split("/", 1)[0] for ln in do if "/" in ln), top)
    f.write_text("".join(f"{mod}/{c}\n" for c in sk))
    s2 = rfold.skip(script, f)
    print(f"reset_fold: INIT guard: {len(sk)} folded flip-flop(s) do not keep their power-up value "
          f"({', '.join(sk[:4])}{' ...' if len(sk) > 4 else ''}); the fold step runs again without them", flush=True)
    first = rec["check"]
    log = d / "yosys.log"
    if log.exists():
        log.replace(d / "yosys.init1.log")
    ok = s2 is not None and rerun(rfold.stop(s2))
    early2 = not ok and rfold.stopped(log)
    if not ok and not early2:
        rec["init_retry"] = "the synthesis without them failed"
        rfold.write(d, rec)
        return rec
    rec = rfold.finish(d, top, s2, tool("yosys"), early=early2)
    rec.pop("init_skip", None)
    rec["init_skipped"] = sk
    rec["init_first"] = {k: first.get(k) for k in ("verdict", "why", "secs", "cpu_s")}
    rfold.write(d, rec)
    return rec


def fold_report(rec, kept=False, kept_by=None):
    c = rec.get("check") or {}
    doc = {"folded": rec.get("folded"), "candidates": rec.get("candidates"), "n": rec.get("n"),
           "check": c.get("verdict"), "check_cpu_s": c.get("cpu_s"), "check_bound_s": c.get("timeout_s"),
           "applied": rec.get("netlist") == "folded", "why_not": rfold.reason(rec), "kept": kept}
    if kept_by:
        doc["kept_by"] = kept_by
    if rec.get("init_skipped"):
        doc["init_skipped"] = rec["init_skipped"]
    if c.get("verdict") not in (None, "proven", "skipped"):
        doc["check_why"] = c.get("why")
    return doc


def fold_member_key(script, js):
    import inspect
    h = hashlib.sha256()
    for part in (script, rfold.sha256(js), rfold.sha256(Path(rfold.__file__)),
                 rfold.sha256(ROOT / "flow" / "gt_json_defaults.py"), inspect.getsource(fold_member),
                 inspect.getsource(fold_verify),
                 subprocess.run([tool("yosys"), "-V"], capture_output=True, text=True).stdout.strip()):
        h.update(part.encode() + b"\0")
    for pl in re.findall(r"plugin -i (\S+)", script):
        try:
            h.update(rfold.sha256(pl).encode())
        except OSError:
            h.update(f"missing {pl}".encode())
    return h.hexdigest()


def fold_member(a, where, fe, sargs, top, script, out, rtl):
    d = out / CONFIG["fold_dir"]
    fj = d / f"{top}.json"
    script = script.replace("{top}", top).replace("{out}", str(d))
    state = {}
    pm = getattr(a, "placer_member_name", None) if getattr(a, "placer_member_arg", None) else None
    kept = f"the second member is the {pm} placer member" if pm else "the second member is a plain seed"
    js = out / f"{top}.json"

    def make():
        key = fold_member_key(script, js) if CONFIG["fold_member_key"] else None
        rec = rfold.read(d)
        same = rec is not None and (key is None or rec.get("member_key") == key)
        if same and fj.exists() and rec.get("netlist") == "folded" and rfold.trusted(d, fj):
            print(f"[skip] yosys (folded member): {fj.relative_to(out)} exists; "
                  + rfold.line(rec, kept, "reset_fold member"), flush=True)
            state["rec"] = rec
            return fj, None
        if same and key is not None and rec.get("netlist") != "folded" and \
                (rec.get("check") or {}).get("verdict") in CONFIG["fold_member_cached"]:
            print(f"[skip] yosys (folded member): the same member was made before; "
                  + rfold.line(rec, kept, "reset_fold member"), flush=True)
            state["rec"] = rec
            return None, rfold.reason(rec)
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        log = d / "yosys.log"

        def rerun(s):
            fj.unlink(missing_ok=True)
            return yosys_script(a, where, fe, sargs, top, s, fj, log, False, "yosys (folded member, INIT guard)", out,
                                rtl)
        ok = yosys_script(a, where, fe, sargs, top, rfold.stop(script), fj, log, False, "yosys (folded member)", out,
                          rtl)
        early = not ok and rfold.stopped(log)
        if not ok and not early:
            rec = {"folded": None, "netlist": "none", "n": rfold.fold_n(script),
                   "check": {"verdict": "error", "why": f"the synthesis with the fold step failed (see {log})"}}
            rfold.write(d, rec)
        else:
            rec = fold_verify(script, fj, top, d, rerun, early)
            if rec.get("netlist") == "folded" and os.environ.get("OFX_GT_DEFAULTS") != "0":
                r = subprocess.run([sys.executable, str(ROOT / "flow" / "gt_json_defaults.py"), str(fj)])
                if r.returncode != 0:
                    rec["netlist"] = "none"
                    rec["check"] = {**rec["check"], "verdict": "error",
                                    "why": f"gt_json_defaults failed on the folded netlist (rc {r.returncode})"}
                    rfold.write(d, rec)
            if rec.get("netlist") == "folded":
                rfold.vouch(d, fj)
            else:
                fj.unlink(missing_ok=True)
        rec = rfold.read(d) or rec
        if key is not None:
            rec["member_key"] = key
            rfold.write(d, rec)
        ln = rfold.line(rec, kept, "reset_fold member")
        print(ln, flush=True)
        with open(log, "a") as f:
            f.write(ln + "\n")
        state["rec"] = rec
        return (fj, None) if rec.get("netlist") == "folded" else (None, rfold.reason(rec))

    def safe():
        if not CONFIG["fold_member_catch"]:
            return make()
        try:
            return make()
        except Exception as e:
            rec = {"folded": None, "netlist": "none", "n": rfold.fold_n(script),
                   "check": {"verdict": "error", "why": f"{type(e).__name__}: {e}"}}
            state["rec"] = rec
            try:
                rfold.write(d, rec)
            except OSError:
                pass
            print(rfold.line(rec, kept, "reset_fold member"), flush=True)
            return None, rfold.reason(rec)
    safe.state = state
    return safe


def fold_finish(synth, js, top, out, unfolded, early=False, rerun=None):
    rec = fold_verify(synth, js, top, out, rerun, early)
    ln = rfold.line(rec)
    print(ln, flush=True)
    log = out / "yosys.log"
    with open(log, "a") as f:
        f.write(ln + "\n")
    if not rec["fallback"] and rec["changed"]:
        rfold.vouch(out, js)
        return rec
    if rec["fallback"]:
        print("reset_fold: the fold is not proven: synthesizing again without it (the build goes on with that netlist; "
              f"the check's log is {out / 'rfold_check.log'})", flush=True)
    else:
        print("reset_fold: nothing folded: synthesizing " + ("" if early else "again ") + "without the fold step (the "
              "netlist of a build without reset_fold)", flush=True)
        rec["resynth"] = True
    js.unlink(missing_ok=True)
    log.replace(out / "yosys.folded.log")
    if not unfolded(js, log, "yosys (without reset_fold)"):
        sys.exit(f"yosys failed, see {log}")
    with open(log, "a") as f:
        f.write(ln + "\n")
    rec["netlist"] = "unfolded"
    rfold.write(out, rec)
    rfold.vouch(out, js)
    return rec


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
    ap.add_argument("--freq", help="nextpnr --freq target in MHz (default CONFIG freq_mhz: OFX_FREQ_MHZ or 100; with "
                                   "--fmax-mode CONFIG fmax_freq_mhz)")
    ap.add_argument("--seed", type=int, default=CONFIG["seed"])
    ap.add_argument("--seeds", type=int, default=1, help="place and route this many seeds (--seed upwards) in "
                    "parallel and keep the one with the best routed Fmax")
    ap.add_argument("--keep-best-seeds", type=lambda x: [int(t) for t in x.split(",")],
                    help="comma list of seeds: place and route all of them, rank them with flow/keepbest.py (also "
                         "seeds that miss timing), install the best and write keep_best.json")
    ap.add_argument("--seeds-auto", action="store_true", help="with --seeds N: run --seed alone first, and the "
                    "other N-1 seeds only if it misses timing (or fails)")
    ap.add_argument("--seeds-parallel", action="store_true", help="with --seeds-auto: start all N seeds at once when "
                    "memory allows; --seed is still kept when it meets timing, so only the wall time changes")
    ap.add_argument("--bitstream-on-miss", action="store_true", help="when the kept nextpnr run misses setup timing "
                    "only (hold closed, no other error), still write the frames and the bitstream, print a CRITICAL "
                    f"WARNING and exit {keepbest.TIMING_MISS_RC}; a run with hold violations left or any other "
                    "nextpnr failure gets no bitstream (exit 1)")
    ap.add_argument("--fmax-mode", action="store_true", help="the design has no clock constraint: as fast as "
                    "possible. nextpnr runs at the nominal target CONFIG fmax_freq_mhz (unless --freq is given), a "
                    "missed target is no failure (exit 0 when hold is closed), with --seeds-auto every seed runs and "
                    "the fastest is kept; the achieved Fmax per clock goes to fmax_mode.json")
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
    ap.add_argument("--fold-member-synth", help="[build] reset_fold's folded member: the build's synthesis script with "
                    "the fold step ({top}, {out} replaced). With --seeds N > 1 (not --keep-best-seeds, not --json), the "
                    "second member is --seed on the netlist of this script where it folds something and the in-build "
                    "check proves the fold, instead of the last seed; with --seeds-auto it runs only when --seed "
                    "misses timing")
    ap.add_argument("--placer-member-arg", action="append", default=[],
                    help="with --seeds N > 1 (not --keep-best-seeds): one member places with these extra nextpnr "
                    "arguments in the place of a plain seed (best_of_seeds placer=; the tdgp member of ofx)")
    ap.add_argument("--placer-member-name", default="placer", help="the name of that member in the log and seeds.json")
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
    if rfold.in_script(synth):
        synth = synth.replace("{out}", str(out))
    if a.rtl_root:
        root = Path(a.rtl_root).resolve()
        rel = [os.path.relpath(Path(p).resolve(), root) for p in rtl]

    def where(fe, sargs, quiet=False):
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
        fold = rfold.in_script(synth)
        if fold and not dry and js.exists() and not rfold.trusted(out, js):
            print(f"[redo] yosys: no finished reset_fold record (rfold.json) vouches for {js.name}, it is synthesized "
                  f"again")
            for p in [js, out / CONFIG["rc_file"]] + [out / f"{top}{e}" for e in ("_routed.json", ".fasm", ".frames",
                                                                                   ".bit")]:
                p.unlink(missing_ok=True)
        ran = not dry and not js.exists()
        if fold and ran:
            rfold.clean(out)
            for p in (out / f"{top}.unfolded.json", out / f"{top}.unfolded.tmp.json", out / f"{top}.folded.json",
                      out / "yosys.unfolded.log", out / "yosys.folded.log"):
                p.unlink(missing_ok=True)
        if ran:
            shutil.rmtree(out / CONFIG["fold_dir"], ignore_errors=True)
        fe, slang_args, fe_why, ycwd = yosys_stage(a, rtl, where, top, rfold.stop(synth) if fold else synth, js, out,
                                                   dry)
        if ran:
            (out / "yosys.cwd").write_text(f"{ycwd or Path.cwd()}\n")
        early = fold and ran and not js.exists() and rfold.stopped(out / "yosys.log")
        if fold and ran and (js.exists() or early):
            def rerun(s):
                js.unlink(missing_ok=True)
                return yosys_script(a, where, fe, slang_args, top, s, js, out / "yosys.log", dry,
                                    "yosys (reset_fold, INIT guard)", out, rtl)
            fold_finish(synth, js, top, out, lambda dst, dlog, what: yosys_unfolded(
                a, where, fe, slang_args, top, synth, dst, dlog, dry, what, out, rtl), early=early, rerun=rerun)
    if not dry and js.exists() and not fasm.exists() and os.environ.get("OFX_GT_DEFAULTS") != "0":
        vouched = not a.json and rfold.in_script(synth) and rfold.trusted(out, js)
        subprocess.run([sys.executable, str(ROOT / "flow" / "gt_json_defaults.py"), str(js)], check=True)
        if vouched:
            rfold.vouch(out, js)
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
    (out / CONFIG["fmax_off_record"]).unlink(missing_ok=True)
    if a.fmax_mode and re.search(CONFIG["create_clock_re"], Path(xdc).read_text(errors="ignore")):
        why = f"{xdc} has a create_clock (a GT output clock derived from the netlist)"
        print(f"fmax mode off: {why}; the build is timed against its constraints")
        if not dry:
            (out / CONFIG["fmax_off_record"]).write_text(why + "\n")
        a.fmax_mode = False
    if a.freq is None:
        a.freq = CONFIG["fmax_freq_mhz"] if a.fmax_mode else CONFIG["freq_mhz"]
    dm_key = None
    base_extra = extra
    done = nextpnr_done(out, fasm) or (a.fmax_mode and keepbest.timing_miss(out, fasm) is not None)
    if not done and fasm.exists():
        print(f"[redo] nextpnr: {fasm.name} is from a nextpnr run that failed or was cut off "
              f"(no exit 0 in {CONFIG['rc_file']} or nextpnr.log)")
    if not dry and not done:
        for p in (out / CONFIG["rc_file"], out / "nextpnr.log", frames, bit, out / CONFIG["fmax_record"]):
            p.unlink(missing_ok=True)
        try:
            dm_key = dm_cache.key(npnr, a.part, device.resolve(a.part)["fabric"], extra, a.chipdb)
        except (ValueError, OSError):
            dm_key = None
        dm_file = dm_cache.prepare(dm_key, out)
        if dm_file:
            extra = extra + ["-o", f"delay-matrix={dm_file}"]
    unfold = None
    if a.seeds > 1 and not done and not dry and rfold.in_script(synth):
        rec = rfold.read(out)
        why = None
        if a.json:
            why = "the netlist comes from --json (e.g. ofx build --incremental), not from this build's synthesis"
        elif rec is None:
            why = f"this build folder has no fold record ({rfold.CONFIG['record']})"
        elif a.keep_best_seeds and rec.get("netlist") == "folded":
            why = "keep_best seed lists run every seed on the folded netlist"
        if why:
            print(f"        reset_fold: no unfolded-netlist member in the seeds: {why}", flush=True)
        else:
            unfold = fold_members(a, where, fe, slang_args, top, synth, js, out, rtl)
    fmem = None
    fdir = out / CONFIG["fold_dir"]
    frec = None if dry or done else rfold.read(fdir)
    if frec and frec.get("installed") == "folded" and (fdir / f"{top}.unfolded.json").exists():
        shutil.copyfile(fdir / f"{top}.unfolded.json", js)
        frec.pop("installed")
        rfold.write(fdir, frec)
        print(f"        reset_fold member: {js.name} is the build's own netlist again (the folded one stays in "
              f"{fdir.name}/)", flush=True)
    if a.fold_member_synth and a.seeds > 1 and not done and unfold is None and not a.keep_best_seeds and \
            not a.json and not rfold.in_script(synth) and rfold.in_script(a.fold_member_synth):
        fmem = fold_member(a, where, fe, slang_args, top, a.fold_member_synth, out, rtl)
    if a.seeds > 1 and not done:
        pm = (a.placer_member_name, a.placer_member_arg) if a.placer_member_arg and not a.keep_best_seeds else None
        best_of_seeds(a, npnr, js, xdc, top, out, base_extra, dm_key, dry, unfold, fmem, pm)
        if dry:
            return
        done = True
    accept = a.bitstream_on_miss or a.fmax_mode
    ran = stage("nextpnr", fasm, [npnr, "--device", a.part, "--json", str(js), "-o", f"xdc={xdc}",
                                  "--seed", str(a.seed), "--freq", str(a.freq),
                                  "--write", str(rjs), "-o", f"fasm={fasm}", "--report", str(out / "report.json")]
                + extra, out / "nextpnr.log", dry, done=done, rc_file=out / CONFIG["rc_file"], fatal=not accept)
    miss = None if dry or not accept else keepbest.timing_miss(out, fasm)
    if not ran and miss is None:
        crossing_warnings(out / "nextpnr.log")
        sys.exit(f"nextpnr failed, see {out / 'nextpnr.log'}")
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
        frec = rfold.read(out / CONFIG["fold_dir"])
        if a.fold_member_synth and frec and frec.get("installed") == "folded":
            v["synth"] = a.fold_member_synth.replace("{top}", top).replace("{out}", str(out / CONFIG["fold_dir"]))
            v["synth_member"] = "reset_fold folded member (seeds.json fold_member)"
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
        if a.fmax_mode:
            fmax_summary(a, out, miss)
        elif miss:
            print(keepbest.miss_warning(miss), flush=True)
            sys.exit(keepbest.TIMING_MISS_RC)


if __name__ == "__main__":
    main()
