import argparse
import copy
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import BOARDS, FLOW, ROOT, VERSION
from . import project as P
from . import defaults, reports, runner, templates, timing, vhdl
from . import ctl2d as ctl2dmod
from . import cli_ip
from . import hls as hlsmod
from . import drc as drcmod
from . import power as powermod
from .stage import stage
import keepbest

CONFIG = {
    "dry_run": True,
    "py": sys.executable,
    "openfpgaloader": ROOT / "toolchain" / "oss-cad-suite" / "bin" / "openFPGALoader",
    "openfpgaloader_partial": ROOT / "build" / "ofl-build" / "partial" / "openFPGALoader",
    "openfpgaloader_release": ROOT / "toolchain" / "openxc7" / "bin" / "openFPGALoader",
    "byteman": ROOT / "toolchain" / "byteman-build" / "byteman",
    "nextpnr_stock": ROOT / "toolchain" / "openxc7" / "bin" / "nextpnr-xilinx",
    "icap_loader": ROOT / "host" / "icap_load.ps1",
    "powershell": "powershell.exe",
    "decoupler_prove": FLOW / "decoupler_prove.sh",
    "formal_timeout_s": 600,
    "formal_mem_kb": 3000000,
    "greybox_builds": ("grey_s", "greybuf_p"),
    "equiv_dir": "equiv",
    "auto_done": "synth_auto.txt",
    "select_done": "synth_select.json",
    "select_dir": "synth_select",
    "select_nextpnr_kb": 2 * 1024 * 1024,
    "select_kb_per_json_kb": 100,
    "select_reserve_kb": 2 * 1024 * 1024,
    "ctl2d_dir": "ctl2d",
    "ctl2d_done": "ctl2d.json",
    "region_tiles_re": r"^(\d+) tiles, (\d+) frames",
    "create_clock_re": r"(?m)^[^#\n]*\bcreate_clock\b",
    "fmax_mode": "fmax1",
    "fmax_what": "nextpnr runs at a nominal 500 MHz target for every clock (above what most designs reach, so "
                 "timing-driven placement and routing keep working on the critical paths)",
    "fmax_record": "fmax_mode.json",
    "fmax_off_record": "fmax_off.txt",
}


def load(a):
    try:
        return P.Project(P.find(a.project))
    except P.ProjectError as e:
        sys.exit(f"ofx: {e}")


def is_dry(a):
    return CONFIG["dry_run"] and not getattr(a, "run", False)


def env_for(proj):
    e = proj.env()
    f = proj.freq_mhz()
    if f is not None:
        e["OFX_FREQ_MHZ"] = str(f)
    if proj.keep_best:
        e["OFX_SEED_JOBS"] = str(proj.keep_best["jobs"])
    return e


def npwait_args():
    lim = runner.nextpnr_limit()
    if lim is None:
        return [], {}
    return ["--nextpnr", str(runner.CONFIG["npwait"])], {"OFX_NEXTPNR_BIN": str(CONFIG["nextpnr_stock"])}


def timing_nextpnr_args(proj):
    npa, npe = npwait_args()
    binary = proj.timing["nextpnr"]
    if not binary:
        return npa, npe
    if npa:
        npe = {"OFX_NEXTPNR_BIN": str(binary)}
    else:
        npa = ["--nextpnr", str(binary)]
    npa += ["--chipdb", proj.device["chipdb"]]
    if proj.timing["report_paths"]:
        npa += ["--nextpnr-arg=--report-paths", f"--nextpnr-arg={proj.timing['report_paths']}"]
    return npa, npe


def staged(proj, dry):
    try:
        return stage(proj, False, tool_dry=dry)
    except P.ProjectError as e:
        sys.exit(f"ofx: {e}")


def region_drc(proj, region, dry=False):
    cmd = [CONFIG["py"], runner.flow("region.py"), region, "--drc"]
    print(f"[{'dry' if dry else 'run'}] {runner.show(cmd)}", flush=True)
    if dry:
        return None
    r = subprocess.run([str(c) for c in cmd], env=dict(os.environ, **env_for(proj)), cwd=ROOT, capture_output=True,
                       text=True)
    sys.stdout.write(r.stdout + r.stderr)
    m = re.search(CONFIG["region_tiles_re"], r.stdout, re.M)
    if r.returncode == 0 and m and int(m.group(2)) == 0:
        print(f"ofx: region {region} contains no sites of fabric {proj.device['fabric']} (0 frames)")
        return 1
    return r.returncode


def impl_dir(proj):
    return proj.build / "impl"


def dfx_root(proj):
    return proj.build / "dfx"


def dfx_out(proj):
    return dfx_root(proj) / proj.dfx["variant"]


def cmd_new(a):
    target = a.target
    board = None
    if (BOARDS / f"{target}.toml").exists():
        board = P.load_board(target)
        part = board["board"]["part"]
        tline = f'board = "{target}"'
    else:
        part = target
        tline = f'part = "{target}"'
    try:
        dev = P.device.resolve(part)
    except ValueError as e:
        sys.exit(f"ofx new: {e} (not a board preset either: {sorted(x.stem for x in BOARDS.glob('*.toml'))})")
    d = Path(a.dir or a.name).resolve()
    if (d / P.CONFIG["file"]).exists() and not a.force:
        sys.exit(f"ofx new: {d / P.CONFIG['file']} exists (use --force)")
    name = a.name or d.name
    top = re.sub(r"\W", "_", name)
    period = board["clock"]["period_ns"] if board else 10.0
    files = {"src/" + top + ".v": (templates.DFX_TOP if a.dfx else templates.BLINKY).format(top=top)}
    proj = templates.PROJECT.format(name=name, top=top, target=tline, period=period)
    if a.dfx:
        region = (board or {}).get("dfx", {}).get("example_region")
        if not region:
            sys.exit(f"ofx new --dfx: no example region for {target}; pick a CLB range and check it with "
                     f"`python3 flow/region.py <range> --drc` (OFX_FABRIC={dev['fabric']})")
        proj += templates.DFX.format(region=region, partpins=a.partpins)
        files["rm/ports.json"] = templates.PORTS_JSON
        files["rm/rm_core_xor.v"] = templates.RM_XOR
        files["rm/rm_core_andn.v"] = templates.RM_ANDN
    files[P.CONFIG["file"]] = proj
    files["constraints/" + top + ".xdc"] = xdc_from_board(board, top)
    for rel, text in files.items():
        f = d / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        print(f"wrote {f}")
    if board and not board["board"].get("pins_verified"):
        print("WARNING: this board preset's pins are not verified against an official board file")
    if not board:
        print(f"WARNING: no board preset: constraints/{top}.xdc has no PACKAGE_PIN lines; add your board's pins")
    print(f"device: part {dev['part']}, family {dev['family']}, fabric {dev['fabric']}, chipdb {dev['chipdb']}")


def xdc_from_board(board, top):
    if not board:
        return "create_clock -name sys_clk -period 10.000 [get_ports clk]\n"
    c = board["clock"]
    lines = [f"set_property -dict {{ PACKAGE_PIN {c['pin']} IOSTANDARD {c.get('iostandard', 'LVCMOS33')} }} "
             f"[get_ports {c['port']}]",
             f"create_clock -name sys_clk -period {c['period_ns']:.3f} [get_ports {c['port']}]"]
    led_std = board["board"].get("led_iostandard", board["board"].get("iostandard", "LVCMOS33"))
    for port, pin in board.get("leds", {}).items():
        lines.append(f"set_property -dict {{ PACKAGE_PIN {pin} IOSTANDARD {led_std} }} [get_ports {{{port}}}]")
    return "\n".join(lines) + "\n"


def cmd_boards(a):
    for name, b in P.boards().items():
        bb = b["board"]
        print(f"{name:16s} {bb['part']:20s} pins {'verified' if bb.get('pins_verified') else 'UNVERIFIED'}  "
              f"source: {bb.get('pin_source', '-')}")


def cmd_device(a):
    try:
        print(json.dumps(P.device.resolve(a.part), indent=1))
    except ValueError as e:
        sys.exit(f"ofx: {e}")


def cmd_build(a):
    proj = load(a)
    if proj.keep_best and proj.keep_best["synth"]:
        return keep_best_synth(a, proj)
    build_project(a, proj)


def build_project(a, proj, synth_only=False):
    dry = is_dry(a)
    st = staged(proj, dry)
    out = impl_dir(proj)
    extra = {"part": proj.part, "seed": proj.seed, "freq": proj.freq_mhz(), "top": proj.top}
    if proj.keep_best:
        extra["keep_best"] = proj.keep_best["seeds"]
    elif proj.seeds > 1:
        extra["seeds"] = f"auto:{proj.seeds}" if proj.seeds_auto else proj.seeds
    if st["inputs"] != st["sources"]:
        extra["vhdl"] = {"std": proj.vhdl_std, "units": proj.vhdl_units}
        if proj.vhdl_generics:
            extra["vhdl"]["generics"] = proj.vhdl_generics
    if proj.timing["nextpnr"]:
        extra["timing"] = {"nextpnr": str(proj.timing["nextpnr"]), "report_paths": proj.timing["report_paths"]}
    fe = getattr(a, "frontend", None) or proj.frontend
    if fe != P.CONFIG["frontend"] or proj.slang_args or proj.include_dirs or proj.defines:
        extra["frontend"] = {"frontend": fe, "slang_args": proj.slang_args, "include_dirs": proj.include_dirs,
                             "defines": proj.defines}
    if fe == "slang":
        extra["frontend"]["slang_plugin_sha256"] = defaults.slang_sha256()
    elif fe == "auto":
        slang_stale(out, dry)
    deps = dep_files(st["sources"], proj.include_dirs)
    if deps:
        extra["deps"] = deps
    try:
        dp = defaults.plan(proj, st["xdc"])
    except defaults.DefaultsError as e:
        sys.exit(f"ofx: {e}")
    if getattr(a, "incremental", None):
        dp.pop("synth_select", None)
    if dp["release"]:
        extra["defaults"] = dp
        if defaults.CONFIG["reset_fold_member2"] != defaults.CONFIG["reset_fold_member2_keyfree"]:
            extra["reset_fold_member2"] = defaults.CONFIG["reset_fold_member2"]
    ref = None
    if getattr(a, "incremental", None):
        ref = incremental_ref(proj, Path(a.incremental), dry)
        extra["incremental"] = runner.digest([ref / f"{proj.top}_routed.json"], {}) if not dry else str(ref)
    fmax = unconstrained(proj, st["xdc"])
    if fmax:
        extra["fmax_mode"] = CONFIG["fmax_mode"]
    key = runner.digest(st["inputs"] + [st["xdc"]], extra)
    runner.fresh(out, key, dry)
    npa, npe = timing_nextpnr_args(proj)
    cmd = [CONFIG["py"], runner.flow("build_openxc7.py"), st["dir"], "--top", proj.top, "--xdc", st["xdc"],
           "--part", proj.part, "--seed", str(proj.seed), "--out", out] + npa
    cmd += ["--frontend", fe] + [f"--slang-arg={x}" for x in proj.slang_args]
    cmd += [f"--incdir={d}" for d in proj.include_dirs] + [f"--define={x}" for x in proj.defines]
    if proj.keep_best:
        cmd += ["--keep-best-seeds", ",".join(str(x) for x in proj.keep_best["seeds"])]
    elif proj.seeds > 1:
        cmd += ["--seeds", str(proj.seeds)] + (["--seeds-auto"] if proj.seeds_auto else [])
        cmd += ["--seeds-parallel"] if proj.seeds_parallel else []
    cmd += ["--bitstream-on-miss"] if proj.bitstream_on_miss else []
    if fmax:
        cmd += ["--fmax-mode"]
        if not synth_only:
            print(f"ofx: {fmax_note(proj)}", flush=True)
    if proj.device.get("db_extra"):
        cmd += ["--chipdb", proj.device["chipdb"], "--db-root", proj.device["db_root"]]
    cmd += defaults_args(dp)
    rtl = rtl_root_args(st["sources"]) + ["--rtl"] + [str(s) for s in st["sources"]]
    for n in dp["notes"]:
        print(f"ofx: {n}")
    if dp["release"]:
        print(f"ofx {dp['release']} defaults: {json.dumps(dp['options'], sort_keys=True)}")
        net, parm = None, None
        if defaults.needs_netlist(dp):
            js = out / f"{proj.top}.json"
            c2rec = ctl2d_kept(out, proj.top) if "ctl2d" in dp and not dry else None
            rec = auto_record(out, proj.top) if dp.get("synth_fallback") is not None and not dry else None
            if dp.get("synth_fallback") is not None and not dry and js.exists() and c2rec is None and rec is None:
                js.unlink()
            runner.run(cmd + ["--stop-after", "yosys"] + ([] if dry else ["--run"]) + rtl, env={**env_for(proj), **npe})
            net = None if dry else defaults.netlist_info(js, proj.top)
            if dry and dp.get("synth_fallback") is not None:
                sel = ("; then, where the carry share is low and selector S1 finds a LUT mapping with at least 25 % "
                       "fewer LUT levels, both netlists are placed and routed and the faster is kept") \
                    if "synth_select" in dp else ""
                print("ofx: synth_depth: auto (depth mapping kept on netlists with block RAM and, with DSP48E1, only "
                      "with dsp_pipeline, else the stock one; where it is kept, the timing mapping replaces it when the "
                      f"depth-model gate says so{sel}; decided after synthesis)")
            if not dry and dp.get("synth_fallback") is not None and c2rec is None:
                script, mapping, whys, parm = auto_choose(proj, out, cmd, rtl, dp, net["types"], rec,
                                                          {**env_for(proj), **npe})
                if ref is not None:
                    script, mapping, whys = incremental_mapping(ref, proj.top, script, mapping, whys)
                for w in whys:
                    print(f"ofx: {w}")
                if script != dp["synth"]:
                    cmd = with_synth(cmd, script)
                    dp = {**dp, "synth": script or None}
                dp = {**dp, "synth_auto": {"mapping": mapping, "why": whys}}
                sel = out / CONFIG["select_done"]
                if "synth_select" in dp and sel.exists():
                    try:
                        dp["synth_auto"]["select"] = json.loads(sel.read_text())
                    except ValueError:
                        pass
                net = defaults.netlist_info(js, proj.top)
            if "ctl2d" in dp:
                cmd, dp = run_ctl2d(proj, out, cmd, rtl, dp, c2rec, dry, {**env_for(proj), **npe})
                net = None if dry else defaults.netlist_info(js, proj.top)
        dec = defaults.decide(dp, net)
        if parm is not None and not synth_only:
            return select_dual(proj, out, cmd, rtl, dp, dec, parm, {**env_for(proj), **npe})
        for w in dec["why"]:
            print(f"ofx: {w}")
        cmd += [f"--nextpnr-arg={x}" for x in dec["nextpnr_args"]]
        if dec["chipdb"]:
            cmd += ["--chipdb", dec["chipdb"]]
        if ref is None and not synth_only:
            cmd += fold_member_args(proj, dp, dp["synth"], st["xdc"])
            cmd += placer_member_args(proj, dec)
        if not dry:
            rf = fold_count(out) if dp["options"].get("reset_fold") else None
            fold = {"reset_fold_result": fold_result(out, rf)} if rf else {}
            (out / "ofx_defaults.json").write_text(json.dumps({**dp, "decision": dec, **fold}, indent=1) + "\n")
    if synth_only:
        js = out / f"{proj.top}.json"
        return None if dry or not js.exists() else defaults.file_sha256(js)
    if ref is not None:
        cmd = incremental_cmd(proj, cmd, rtl, ref, out, st["xdc"], dry, {**env_for(proj), **npe},
                              getattr(a, "incremental_routes", False))
    if not dry:
        cmd.append("--run")
    full = cmd + ([] if ref is not None else rtl)
    rc = runner.run(full, env={**env_for(proj), **npe}, check=False)
    if not dry:
        fold_sync(out, proj.top)
        fold_member_record(out)
    if fmax and not dry:
        fmax_off_note(out)
    if rc == keepbest.TIMING_MISS_RC and not dry:
        timing_miss_exit(proj, out)
    if rc != 0:
        reports.print_xdc_warnings(out, indent="")
        sys.exit(f"ofx: command failed (exit {rc}): {runner.show(full)}")
    if not dry:
        reports.print_report([out])


def unconstrained(proj, xdc):
    if proj.freq_mhz() is not None:
        return False
    try:
        text = Path(xdc).read_text(errors="ignore")
    except OSError:
        return False
    return re.search(CONFIG["create_clock_re"], text) is None


def fmax_note(proj):
    n = proj.keep_best["n"] if proj.keep_best else proj.seeds
    how = (f"keep_best: the best of {n} seeds" if proj.keep_best else
           f"all {n} seeds run (in parallel when memory allows) and the fastest is kept" if proj.seeds_auto else
           f"the fastest of seeds {proj.seed}..{proj.seed + n - 1}" if n > 1 else f"one seed ({proj.seed})")
    return (f"no clock constraint (no create_clock in the XDC, no [clocks] in ofx.toml): as fast as possible mode: "
            f"{CONFIG['fmax_what']}; {how}; a timing target missed is no failure (exit 0 when hold is closed), the "
            f"achieved Fmax per clock is reported")


def fmax_off_note(out):
    f = out / CONFIG["fmax_off_record"]
    if f.exists():
        print(f"ofx: as fast as possible mode turned off: {f.read_text().strip()}; the note above does not apply, the "
              f"build is timed against that clock constraint (a miss: exit status {keepbest.TIMING_MISS_RC} with the "
              f"bitstream, or no bitstream with [build] bitstream_on_miss = false)", flush=True)


def timing_miss_exit(proj, out):
    reports.print_report([out])
    miss = keepbest.timing_miss(out, out / f"{proj.top}.fasm")
    if miss:
        print(keepbest.miss_warning(miss))
    print(f"ofx: exit status {keepbest.TIMING_MISS_RC}: timing not met, bitstream {out / f'{proj.top}.bit'} written "
          f"anyway ([build] bitstream_on_miss = false: no bitstream on a miss, exit 1)", flush=True)
    sys.exit(keepbest.TIMING_MISS_RC)


def keep_best_synth(a, proj):
    dry = is_dry(a)
    out = impl_dir(proj)
    setting = proj.build_opts.get("synth_depth", defaults.CONFIG["defaults"]["synth_depth"])
    cfg = proj.keep_best
    key = runner.digest([], {"keep_best": cfg, "synth": [keepbest.variant_name(x) for x in keepbest.synth_variants(setting)]})
    runner.fresh(out, key, dry)
    vs = []
    for m in keepbest.synth_variants(setting):
        v = copy.copy(proj)
        v.build = out / "keep_best" / keepbest.variant_name(m)
        v.build_opts = dict(proj.build_opts, synth_depth=m)
        vs.append((keepbest.variant_name(m), v))
    skipped, seen, todo = [], {}, []
    for name, v in vs:
        print(f"ofx: keep_best: synthesis variant {name}", flush=True)
        try:
            sha = build_project(a, v, synth_only=True)
        except SystemExit as e:
            print(f"ofx: keep_best: variant {name} skipped: {e}")
            skipped.append({"synth": name, "why": f"synthesis failed: {e}"})
            continue
        if sha and sha in seen:
            print(f"ofx: keep_best: variant {name} has the netlist of {seen[sha]}: not built again")
            skipped.append({"synth": name, "why": f"same netlist as {seen[sha]}"})
            continue
        if sha:
            seen[sha] = name
        todo.append((name, v))
    built = {}
    for name, v in todo:
        print(f"ofx: keep_best: building variant {name}, seeds {cfg['seeds']}", flush=True)
        t0 = time.time()
        try:
            build_project(a, v)
            built[name] = True
        except SystemExit as e:
            built[name] = False
            print(f"ofx: keep_best: variant {name}: {e}")
        if not built[name]:
            f = impl_dir(v) / "keep_best.json"
            if f.exists() and f.stat().st_mtime < t0:
                f.unlink()
    if dry:
        return
    entries, locals_ = [], {}
    for name, v in todo:
        f = impl_dir(v) / "keep_best.json"
        try:
            doc = json.loads(f.read_text())
        except (OSError, ValueError):
            print(f"ofx: keep_best: warning: variant {name} left no result, skipped")
            skipped.append({"synth": name, "why": "no result"})
            continue
        for r in doc["variants"]:
            r = {k: x for k, x in r.items() if k not in ("dq", "rank")}
            r.update(synth=name, name=f"{name}/s{r['seed']}", dir=f"keep_best/{name}/impl/{r['dir']}")
            entries.append(r)
        if doc.get("winner"):
            locals_[name] = doc["winner"]["seed"]
    order = keepbest.rank(entries)
    order = [r for r in order if locals_.get(r["synth"]) == r["seed"]]
    usable = [r for r in order if built[r["synth"]] or r["rc"] != 0]
    for r in order:
        if r not in usable:
            skipped.append({"synth": r["synth"], "why": "failed after place and route"})
    order = usable
    if not order:
        keepbest.write_report(out / "keep_best.json", entries, None, {"skipped": skipped})
        sys.exit(f"ofx: keep_best: every variant failed, see {out / 'keep_best'} and {out / 'keep_best.json'}")
    w = order[0]
    for f in list(out.iterdir()):
        if f.name not in ("keep_best", runner.CONFIG["stamp"]):
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    src = impl_dir(next(v for n, v in todo if n == w["synth"]))
    for f in src.iterdir():
        if f.is_file() and f.name != runner.CONFIG["stamp"]:
            shutil.copyfile(f, out / f.name)
    keepbest.write_report(out / "keep_best.json", entries, {"name": w["name"], "synth": w["synth"], "seed": w["seed"]},
                          {"skipped": skipped})
    for r in entries:
        print(f"ofx: keep_best: {r['name']}: " + (", ".join(f"{c} {x:.2f} MHz" for c, x in (r["fmax_mhz"] or {}).items())
              or "no clock report") + f", rc {r['rc']}, hold {r['hold_violations']}" + ("  (disqualified: hold)" if r["dq"] else "")
              + ("  <- kept" if r is w else ""))
    miss = keepbest.timing_miss(out, out / f"{proj.top}.fasm") if (out / f"{proj.top}.bit").exists() else None
    if w["rc"] != 0 and not miss:
        sys.exit(f"ofx: keep_best: the best variant {w['name']} fails (rc {w['rc']}), see {out / 'nextpnr.log'}")
    if not (out / f"{proj.top}.bit").exists():
        sys.exit(f"ofx: keep_best: the best variant {w['name']} left no bitstream")
    fmax_off_note(out)
    if miss and not (out / CONFIG["fmax_record"]).exists():
        timing_miss_exit(proj, out)
    reports.print_report([out])


def cmd_hls(a):
    proj = load(a)
    dry = is_dry(a)
    out = proj.build / hlsmod.CONFIG["out_dir"]
    try:
        if not hlsmod.kernels(proj):
            sys.exit("ofx hls: the project has no [[hls]] kernel")
        files, _ = hlsmod.generate(proj, out, dry)
        res = hlsmod.simulate(proj, out, dry) if a.sim else {}
    except hlsmod.HlsError as e:
        sys.exit(f"ofx: {e}")
    for f in files:
        print(f"hls rtl: {f}")
    bad = 0
    for top, r in res.items():
        ok = r["rc"] == 0
        bad += not ok
        print(f"hls sim {top}: {'PASS' if ok else 'FAIL'}" + (f", {r['cycles']} cycles per call" if r["cycles"] else "")
              + f" ({r['log']})")
    if bad:
        sys.exit(1)


def incremental_ref(proj, ref, dry):
    ref = ref.resolve()
    need = [ref / f"{proj.top}.json", ref / f"{proj.top}_routed.json"]
    if not all(f.exists() for f in need):
        if dry:
            return ref
        sys.exit(f"ofx build --incremental: {ref} has no {need[0].name} and {need[1].name} (a finished ofx build)")
    if ref == impl_dir(proj).resolve():
        keep = proj.build / "incremental_ref"
        print(f"[{'dry' if dry else 'run'}] copy the reference {ref} to {keep}", flush=True)
        if not dry:
            keep.mkdir(parents=True, exist_ok=True)
            for f in need:
                shutil.copy(f, keep / f.name)
            rec = ref / CONFIG["auto_done"]
            if rec.exists():
                shutil.copy(rec, keep / rec.name)
            else:
                (keep / rec.name).unlink(missing_ok=True)
        ref = keep
    return ref


def incremental_mapping(ref, top, script, mapping, whys):
    try:
        rec = (ref / CONFIG["auto_done"]).read_text().split()
        if len(rec) < 2 or rec[0] != defaults.file_sha256(ref / f"{top}.json"):
            return script, mapping, whys
    except OSError:
        return script, mapping, whys
    base, _, cand = rec[1].partition("+")
    if not cand:
        return script, mapping, whys
    s = defaults.select_script(script, cand) if base == mapping and \
        cand in defaults.CONFIG["synth_select"]["candidates"] else None
    if s is None:
        return script, mapping, whys + [f"synth_depth: auto, --incremental: the reference kept the {rec[1]} netlist, "
                                        f"not applicable here: the {mapping} mapping is used"]
    return s, rec[1], whys + [f"synth_depth: auto, --incremental: the reference kept the {rec[1]} netlist (selector "
                              f"S1): the design is synthesized with that mapping"]


def incremental_cmd(proj, cmd, rtl, ref, out, xdc, dry, env, routes=False):
    syn, inc = out / "synth", out / "incremental"
    i = cmd.index("--out")
    scmd = cmd[:i + 1] + [syn] + cmd[i + 2:]
    runner.run(scmd + ["--stop-after", "yosys"] + ([] if dry else ["--run"]) + rtl, env=env)
    runner.run([CONFIG["py"], runner.flow("incremental.py"), ref, syn / f"{proj.top}.json", inc, "--top", proj.top,
                "--xdc", xdc, "--ripple", "0"] + ([] if routes else ["--whole-tiles"]), dry=dry)
    j = cmd.index("--xdc")
    cmd = cmd[:j + 1] + [inc / "inc.xdc"] + cmd[j + 2:]
    cmd = cmd + ["--json", inc / f"{proj.top}.json", "--opt", f"preplaced={inc / 'inc.preplaced'}"]
    return cmd + (["--opt", f"prerouted={inc / 'inc.prerouted'}"] if routes else [])


def with_synth(cmd, script):
    i = cmd.index("--synth")
    return cmd[:i] + (["--synth", script] if script else []) + cmd[i + 2:]


def auto_record(out, top):
    try:
        rec = (out / CONFIG["auto_done"]).read_text().split()
        if len(rec) >= 2 and (out / f"{top}.fasm").exists() and rec[0] == defaults.file_sha256(out / f"{top}.json"):
            return rec[1]
    except OSError:
        pass
    return None


def ctl2d_kept(out, top):
    try:
        rec = json.loads((out / CONFIG["ctl2d_dir"] / CONFIG["ctl2d_done"]).read_text())
        if (out / f"{top}.fasm").exists() and rec["sha256"] == defaults.file_sha256(out / f"{top}.json"):
            return rec
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def fold_record(out, js):
    parts = Path(js).name.split(".")
    return out / ("rfold.json" if len(parts) <= 2 else f"rfold.{'.'.join(parts[1:-1])}.json")


def fold_move(out, src, dst):
    a, b = fold_record(out, src), fold_record(out, dst)
    if a == b:
        return
    if a.exists():
        a.replace(b)
    else:
        b.unlink(missing_ok=True)


def fold_count(out):
    try:
        rec = json.loads((Path(out) / "rfold.json").read_text())
        return int(rec.get("folded", 0)), rec.get("installed") or rec.get("netlist")
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def fold_result(out, rf):
    doc = {"folded": rf[0], "netlist": rf[1]}
    try:
        rec = json.loads((Path(out) / "rfold.json").read_text())
    except (OSError, ValueError):
        return doc
    c = rec.get("check") or {}
    doc["check"] = c.get("verdict")
    if rec.get("netlist") != "folded" and c.get("verdict") not in (None, "skipped"):
        doc["fold_not_applied"] = c.get("why")
    if rec.get("init_skipped"):
        doc["init_skipped"] = rec["init_skipped"]
    return doc


def fold_member_args(proj, dp, script, xdc):
    if proj.keep_best or proj.seeds < 2 or not dp.get("release") or xdc is None:
        return []
    why = []
    fs = defaults.fold_member_script(dp["options"], script, xdc, why)
    if fs is None:
        if why:
            print(f"ofx: reset_fold member: not available for this synthesis script ({why[0]}); a timing miss runs the "
                  f"plain seeds")
        return []
    _, bad = defaults.xdc_through(xdc)
    if bad:
        print(f"ofx: WARNING: reset_fold member: XDC -through {', '.join(bad[:3])} cannot be resolved by name: when "
              f"seed 1 misses timing the folded member may fold a set / reset net it means; set [build] reset_fold = 0 "
              f"to turn the member off")
    return ["--fold-member-synth", fs]


def placer_member_args(proj, dec):
    pm = dec.get("placer_member")
    if not pm or proj.keep_best or proj.seeds < 2:
        return []
    return [f"--placer-member-arg={x}" for x in pm["args"]] + ["--placer-member-name", pm["name"]]


def fold_member_record(out):
    try:
        fm = json.loads((Path(out) / "seeds.json").read_text()).get("fold_member")
        p = Path(out) / "ofx_defaults.json"
        if fm is None or not p.exists():
            return
        doc = json.loads(p.read_text())
        doc["reset_fold_member"] = fm
        p.write_text(json.dumps(doc, indent=1) + "\n")
    except (OSError, ValueError, AttributeError):
        pass


def fold_sync(out, top):
    f = out / CONFIG["auto_done"]
    rec = fold_count(out)
    try:
        mrec = json.loads((out / "fold_member" / "rfold.json").read_text())
    except (OSError, ValueError):
        mrec = {}
    try:
        if ((rec and rec[1] == "unfolded") or mrec) and f.exists() and \
                (out / f"{top}.json").exists():
            w = f.read_text().split()
            sha = defaults.file_sha256(out / f"{top}.json")
            if len(w) >= 2 and w[0] != sha:
                f.write_text(" ".join([sha] + w[1:]) + "\n")
    except OSError:
        pass


def auto_choose(proj, out, cmd, rtl, dp, types, rec, env):
    top = proj.top
    js, log = out / f"{top}.json", out / "yosys.log"
    if rec is not None:
        print(f"[skip] yosys: {js.name} is the {rec} synthesis kept before ({CONFIG['auto_done']})")
        _, script, mapping, whys = defaults.auto_mapping(dp, types, top, js, None, rec)
        return script, mapping, whys, None
    t0 = time.time()
    (out / CONFIG["select_done"]).unlink(missing_ok=True)
    first, flog = out / f"{top}.first.json", out / "yosys.first.log"
    js.replace(first)
    if log.exists():
        log.replace(flog)
    logs = {first: flog}
    fold_move(out, js, first)

    def run(script, mapping):
        dst, dlog = out / f"{top}.{mapping}.json", out / f"yosys.{mapping}.log"
        dst.unlink(missing_ok=True)
        fold_record(out, dst).unlink(missing_ok=True)
        runner.run(with_synth(cmd, script) + ["--stop-after", "yosys", "--run"] + rtl, env=env)
        js.replace(dst)
        if log.exists():
            log.replace(dlog)
        logs[dst] = dlog
        fold_move(out, js, dst)
        return dst
    info = {}
    chosen, script, mapping, whys = defaults.auto_mapping(dp, types, top, first, run, info=info)
    if "select" in info:
        (out / CONFIG["select_done"]).write_text(json.dumps(info["select"], indent=1) + "\n")
    parm = info.get("p_arm")
    if parm is not None:
        parm = {**parm, "log": logs.get(parm["json"])}
    chosen.replace(js)
    if logs[chosen].exists():
        logs[chosen].replace(log)
    fold_move(out, chosen, js)
    secs = time.time() - t0
    (out / CONFIG["auto_done"]).write_text(f"{defaults.file_sha256(js)} {mapping} {secs:.1f}\n")
    if len(logs) > 1:
        whys = whys + [f"synth_depth: auto, further synthesis and model {secs:.1f} s"]
    return script, mapping, whys, parm


def mem_available_kb():
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"):
                return int(ln.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def select_jobs(proj, env, jsons):
    sj = int(env.get("OFX_SEED_JOBS") or os.environ.get("OFX_SEED_JOBS") or 4)
    n = len(proj.keep_best["seeds"]) if proj.keep_best else getattr(proj, "seeds", 1)
    n = max(1, min(sj, n))
    size = max((Path(j).stat().st_size for j in jsons if Path(j).exists()), default=0)
    per = max(CONFIG["select_nextpnr_kb"], CONFIG["select_kb_per_json_kb"] * size // 1024)
    need = 2 * n * per + CONFIG["select_reserve_kb"]
    ma = mem_available_kb()
    if ma is not None and ma >= need:
        return 2, "side by side"
    return 1, (f"one after the other (memory: {2 * n} nextpnr at once need ~{need / 1048576:.1f} GB, available "
               + ("unknown" if ma is None else f"{ma / 1048576:.1f} GB") + ")")


def arm_result(d, seed):
    def kept():
        for name, get in (("seeds.json", lambda j: j.get("kept")),
                          ("keep_best.json", lambda j: (j.get("winner") or {}).get("seed"))):
            try:
                s = get(json.loads((d / name).read_text()))
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(s, int) and not isinstance(s, bool):
                return s
        return seed
    try:
        return d / "nextpnr.log", int((d / "nextpnr.rc").read_text().strip()), kept(), True
    except (OSError, ValueError):
        pass
    try:
        runs = [r for r in json.loads((d / "seeds.json").read_text())["runs"]
                if isinstance(r.get("score"), (int, float)) and isinstance(r.get("rc"), int)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        runs = []
    if not runs:
        return d / "nextpnr.log", None, seed, False
    b = max(runs, key=lambda r: (r["score"], -r["seed"], "netlist" not in r, "member" not in r))
    sub = f"s{b['seed']}" + {"unfolded": "u", "folded": "f"}.get(b.get("netlist"), "") + ("p" if b.get("member") else "")
    return d / "seeds" / sub / "nextpnr.log", b["rc"], b["seed"], False


def select_dual(proj, out, cmd, rtl, dp, dec, parm, env):
    top = proj.top
    work = out / CONFIG["select_dir"]
    shutil.rmtree(work, ignore_errors=True)
    t0 = time.time()
    pdp = {**dp, "synth": parm["script"] or None, "synth_auto": {**dp["synth_auto"], "mapping": parm["mapping"]}}
    arms = [{"name": parm["mapping"], "role": "P", "json": parm["json"], "log": parm["log"], "script": parm["script"],
             "dp": pdp, "dec": defaults.decide(pdp, defaults.netlist_info(parm["json"], top))},
            {"name": dp["synth_auto"]["mapping"], "role": "S1", "json": out / f"{top}.json", "log": out / "yosys.log",
             "script": dp["synth"] or "", "dp": dp, "dec": dec}]

    def run(arm):
        d = work / arm["name"]
        try:
            d.mkdir(parents=True)
            shutil.copyfile(arm["json"], d / f"{top}.json")
            fr = fold_record(out, arm["json"])
            fm = fold_member_args(proj, arm["dp"], arm["script"] or None,
                                  Path(cmd[cmd.index("--xdc") + 1]) if "--xdc" in cmd else None)
            for src, name in ((arm["log"], "yosys.log"), (out / "yosys.cwd", "yosys.cwd"), (fr, "rfold.json"),
                              (out / "frontend.json" if fr.exists() or fm else None, "frontend.json")):
                if src is not None and Path(src).exists():
                    shutil.copyfile(src, d / name)
            c = with_synth(cmd, arm["script"]) + fm + placer_member_args(proj, arm["dec"])
            i = c.index("--out")
            c = c[:i + 1] + [d] + c[i + 2:] + [f"--nextpnr-arg={x}" for x in arm["dec"]["nextpnr_args"]]
            if arm["dec"]["chipdb"]:
                c += ["--chipdb", arm["dec"]["chipdb"]]
            return runner.run(c + ["--run"] + rtl, env=env, log=d / "build.log", check=False)
        except OSError as e:
            print(f"ofx: synth_select: arm {arm['name']} could not start: {e}")
            return None
    jobs, why = select_jobs(proj, env, [arms[0]["json"], arms[1]["json"]])
    print(f"ofx: synth_select: placing and routing both netlists ({arms[0]['name']}, the two-stage auto's, and "
          f"{arms[1]['name']}, selector S1's) {why}; "
          f"the faster is kept (logs {work}/<mapping>/build.log)", flush=True)
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        rcs = list(ex.map(run, arms))
    entries, seeds, unset = [], [], []
    for arm, rc in zip(arms, rcs):
        d = work / arm["name"]
        lg, nrc, seed, installed = arm_result(d, proj.seed)
        text = lg.read_text(errors="ignore") if lg.exists() else ""
        sc, fm, met, hold = keepbest.parse_log(text)
        ran = nrc is not None and (lg.parent / f"{top}.fasm").exists() and keepbest.log_finished(lg) and \
            (sc is not None or nrc == 0)
        built = rc == 0 and (d / f"{top}.bit").exists()
        entries.append({"name": arm["name"], "role": arm["role"], "seed": proj.seed, "ok": ran and (built or nrc != 0),
                        "met": met or (sc is None and nrc == 0), "score": sc, "fmax_mhz": fm or None,
                        "hold_violations": hold, "rc": nrc, "build_rc": rc,
                        "status": keepbest.status(text, 1 if nrc is None else nrc),
                        "dir": f"{CONFIG['select_dir']}/{arm['name']}"})
        seeds.append(seed)
        unset.append(not installed)
    order = [r for r in keepbest.rank(entries) if r["ok"]]
    for r, s, u in zip(entries, seeds, unset):
        r["seed"] = s
        if u and r["ok"]:
            r["installed"] = False
    selp = out / CONFIG["select_done"]
    try:
        rec = json.loads(selp.read_text())
    except (OSError, ValueError):
        rec = {}
    rec.update(arms=entries, kept=order[0]["name"] if order else None, dual_seconds=round(time.time() - t0, 1),
               selected_by="own post-route timer (flow/keepbest.py rank; tie keeps the two-stage auto's netlist)")
    selp.write_text(json.dumps(rec, indent=1) + "\n")
    for r in entries:
        print(f"ofx: synth_select: {r['name']} ({r['role']}): "
              + (", ".join(f"{c} {x:.2f} MHz" for c, x in (r["fmax_mhz"] or {}).items()) or "no clock report")
              + f", seed {r['seed']}, nextpnr rc {r['rc']}, hold {r['hold_violations']}"
              + ("" if r["ok"] else ", failed") + (", no seed installed" if r.get("installed") is False else "")
              + ("  (disqualified: hold)" if r["dq"] else "") + ("  <- kept" if order and r is order[0] else ""))
    if not order:
        sys.exit(f"ofx: synth_select: neither netlist was placed, routed and built, see {work}/*/build.log")
    w = order[0]
    arm = next(x for x in arms if x["name"] == w["name"])
    src = work / w["name"]
    for n in (f"{top}_routed.json", f"{top}.fasm", f"{top}.frames", f"{top}.bit", f"{top}.gtclk.xdc", "nextpnr.log",
              "nextpnr.rc", "report.json", "keep_best.json", "seeds.json", "versions.json", CONFIG["fmax_record"],
              CONFIG["fmax_off_record"]):
        (out / n).unlink(missing_ok=True)
    for f in list(src.iterdir()):
        if f.name == "build.log":
            continue
        if f.is_dir():
            shutil.rmtree(out / f.name, ignore_errors=True)
        f.replace(out / f.name)
    for r in entries:
        if r is not w:
            for f in (work / r["name"]).rglob("*"):
                if f.is_file() and f.name.endswith(("_routed.json", ".fasm", ".frames", ".bit")):
                    f.unlink()
    try:
        secs = (out / CONFIG["auto_done"]).read_text().split()[2]
    except (OSError, IndexError):
        secs = "0"
    (out / CONFIG["auto_done"]).write_text(f"{defaults.file_sha256(out / f'{top}.json')} {w['name']} {secs}\n")
    wdp = {**arm["dp"], "synth_auto": {**arm["dp"]["synth_auto"], "select": rec}}
    rf = fold_count(out) if (wdp.get("options") or {}).get("reset_fold") else None
    fold = {"reset_fold_result": fold_result(out, rf)} if rf else {}
    (out / "ofx_defaults.json").write_text(json.dumps({**wdp, "decision": arm["dec"], **fold}, indent=1) + "\n")
    fold_member_record(out)
    for x in arm["dec"]["why"]:
        print(f"ofx: {x}")
    if w.get("installed") is False:
        reports.print_xdc_warnings(out, indent="")
        sys.exit(f"ofx: synth_select: nextpnr failed for every seed of the kept netlist {w['name']} (best seed "
                 f"{w['seed']}; a missed clock target, hold violations or an error), see {out / 'seeds'}/s*/nextpnr.log "
                 f"and {out / 'seeds.json'}")
    miss = keepbest.timing_miss(out, out / f"{top}.fasm") if (out / f"{top}.bit").exists() else None
    if w["rc"] != 0 and not miss:
        reports.print_xdc_warnings(out, indent="")
        sys.exit(f"ofx: synth_select: nextpnr exit {w['rc']} on the kept netlist {w['name']} (a missed clock target, "
                 f"hold violations or an error), see {out / 'nextpnr.log'} and {src / 'build.log'}")
    print(f"bitstream: {out / f'{top}.bit'}")
    fmax_off_note(out)
    if miss and not (out / CONFIG["fmax_record"]).exists():
        timing_miss_exit(proj, out)
    reports.print_report([out])


def run_ctl2d(proj, out, cmd, rtl, dp, rec, dry, env):
    if dry:
        print("ofx: ctl2d: on (flip-flops selected and synthesized again after the synthesis)")
        return cmd, dp
    js = out / f"{proj.top}.json"
    work = out / CONFIG["ctl2d_dir"]
    if not dp["synth"]:
        print("ofx: ctl2d: not applied (the build has no synthesis script to split)")
        return cmd, dp
    if rec is not None:
        print(f"[skip] ctl2d: {js.name} is the netlist ctl2d chose ({rec['result']['chosen']})")
        return with_synth(cmd, rec["synth"]), {**dp, "synth": rec["synth"] or None, "ctl2d": {**dp["ctl2d"], **rec["result"]}}
    downstream = [out / "nextpnr.rc"] + [out / f"{proj.top}{e}" for e in ("_routed.json", ".fasm", ".frames", ".bit")]
    if work.exists():
        shutil.rmtree(work)
        js.unlink(missing_ok=True)
        for p in downstream:
            p.unlink(missing_ok=True)
        runner.run(cmd + ["--stop-after", "yosys", "--run"] + rtl, env=env)
    for p in downstream:
        p.unlink(missing_ok=True)
    work.mkdir(parents=True)
    base = dp["synth"]

    def keep(tag, script):
        shutil.copy(js, work / f"{tag}.json")
        if (out / "yosys.log").exists():
            shutil.copy(out / "yosys.log", work / f"yosys_{tag}.log")
        return ctl2dmod.Netlist(work / f"{tag}.json", proj.top), script

    def synth(tag, pick, inits):
        try:
            script = ctl2dmod.splice(base, ctl2dmod.unmap_cmds(pick, inits))
        except ctl2dmod.Ctl2dError as e:
            sys.exit(f"ofx: {e}")
        (work / f"{tag}.sel").write_text("\n".join(ctl2dmod.pick_lines(pick)) + "\n")
        js.unlink(missing_ok=True)
        runner.run(with_synth(cmd, script) + ["--stop-after", "yosys", "--run"] + rtl, env=env)
        return keep(tag, script)

    nets = {"pass1": keep("pass1", base)}
    p1 = nets["pass1"][0]
    pick = p1.select()
    res = {"selected": {k: len(v) for k, v in pick.items()}, "pass1": p1.summary()}
    chosen = "pass1"
    if any(pick.values()):
        inits = p1.inits(set().union(*pick.values()))
        nets["pass2"] = synth("pass2", pick, inits)
        kept, lines = ctl2dmod.keep_check(p1, nets["pass2"][0], pick)
        (work / "keep.txt").write_text("\n".join(lines) + "\n")
        res["kept"] = {k: len(v) for k, v in kept.items()}
        cands = []
        if kept == pick:
            cands = ["pass2"]
        elif any(kept.values()):
            nets["pass3"] = synth("pass3", kept, {n: b for n, b in inits.items() if any(n in v for v in kept.values())})
            cands = ["pass3", "pass2"]
        for c in cands:
            res[c] = nets[c][0].summary()
        chosen = ctl2dmod.accept(p1, [(c, nets[c][0]) for c in cands]) or "pass1"
    res["chosen"] = chosen
    nl, script = nets[chosen]
    res["moved"] = p1.moved(nl)
    shutil.copy(work / f"{chosen}.json", js)
    rec = {"sha256": defaults.file_sha256(js), "synth": script, "result": res}
    (work / CONFIG["ctl2d_done"]).write_text(json.dumps(rec, indent=1) + "\n")
    s0, s1 = res["pass1"], nl.summary()
    print(f"ofx: ctl2d: selected {res['selected']['srst']} set/reset + {res['selected']['ce']} enable wires"
          + (f", kept {res['kept']['srst']} + {res['kept']['ce']}" if "kept" in res else "")
          + f"; {chosen} chosen, {res['moved']} flip-flops changed; pin-aware model worst {s0['worst']:.2f} -> "
          f"{s1['worst']:.2f} ns, worst-50 {s0['top']:.2f} -> {s1['top']:.2f} ns")
    return with_synth(cmd, script) if script else cmd, {**dp, "synth": script or None,
                                                        "ctl2d": {**dp["ctl2d"], **res}}


def defaults_args(dp):
    args = []
    if dp["synth"]:
        args += ["--synth", dp["synth"]]
    args += [f"--nextpnr-arg={x}" for x in dp["nextpnr_args"]]
    return args


def slang_stale(out, dry):
    try:
        rec = json.loads((out / "frontend.json").read_text())
    except (OSError, ValueError):
        return
    if not isinstance(rec, dict) or rec.get("frontend") != "slang" or rec.get("slang_plugin_sha256") == defaults.slang_sha256():
        return
    print(f"[{'dry' if dry else 'run'}] the yosys-slang plugin changed since it read this build "
          f"({defaults.slang_plugin()}): clean {out}", flush=True)
    if not dry:
        shutil.rmtree(out)


def dfx_slang_stale(root, dry):
    for f in sorted(Path(root).glob("*/frontend_dfx.json")):
        try:
            rec = json.loads(f.read_text())
            sets = rec["sets"].values()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if any(isinstance(v, dict) and v.get("frontend") == "slang" for v in sets) \
                and rec.get("slang_plugin_sha256") != defaults.slang_sha256():
            print(f"[{'dry' if dry else 'run'}] inputs changed since the last build: the yosys-slang plugin changed "
                  f"since it read a file set of {f.parent}: clean {root}", flush=True)
            if not dry:
                shutil.rmtree(root)
            return


def rtl_root_args(sources):
    if not sources:
        return []
    return ["--rtl-root", os.path.commonpath([str(Path(s).resolve().parent) for s in sources])]


DEP_STR_RE = re.compile(r'"((?:[^"\\\n]|\\.){1,1024})"')
DEP_INC_RE = re.compile(r'`include\s+"([^"\n]+)"')
DEP_HDL = (".v", ".sv", ".vh", ".svh", ".h", ".inc")
DEP_WRITE_RE = re.compile(r"\$(?:dumpfile|writemem[hb]|fopen)\s*\(\s*$")
DEP_WRITE_LOOKBACK = 64
DEP_SKIP_DIRS = (Path("/proc"), Path("/sys"), Path("/dev"))


def dep_literals(text):
    return {m.group(1) for m in DEP_STR_RE.finditer(text)
            if not DEP_WRITE_RE.search(text[max(0, m.start() - DEP_WRITE_LOOKBACK):m.start()])}


def dep_files(sources, include_dirs):
    roots = [Path(p) for p in rtl_root_args(sources)[1:]] + [ROOT] + [Path(d) for d in include_dirs]
    todo, seen, out = [Path(s) for s in sources], set(), {}
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        incs = set(DEP_INC_RE.findall(text))
        for lit in dep_literals(text):
            name = Path(lit)
            for b in [Path("/")] if name.is_absolute() else [f.parent] + roots:
                p = b / name
                try:
                    if not p.is_file():
                        continue
                    r = p.resolve()
                    if any(x.is_relative_to(d) for x in (p, r) for d in DEP_SKIP_DIRS):
                        continue
                    if str(r) not in out:
                        out[str(r)] = defaults.file_sha256(r)
                        if lit in incs or r.suffix in DEP_HDL:
                            todo.append(r)
                except (OSError, ValueError):
                    continue
    return out


def board_ofl(proj, a):
    if a.board:
        return a.board
    if proj.board and proj.board["board"].get("openfpgaloader_board"):
        return proj.board["board"]["openfpgaloader_board"]
    sys.exit("ofx program: no openFPGALoader board name; give --board or a [project] board with openfpgaloader_board")


def cmd_program(a):
    proj = load(a)
    dry = is_dry(a)
    bit = Path(a.bit) if a.bit else impl_dir(proj) / f"{proj.top}.bit"
    if not bit.exists() and not dry:
        sys.exit(f"ofx program: {bit} does not exist (run `ofx build --run`)")
    cmd = [CONFIG["openfpgaloader"], "-b", board_ofl(proj, a)] + (["-f"] if a.flash else []) + [bit]
    runner.run(cmd, dry=dry)
    if dry:
        print("DRY RUN: nothing sent to a board. Add --run to program it.")


def cmd_boot(a):
    proj = load(a)
    run = [] if is_dry(a) else ["--run"]
    runner.run([CONFIG["py"], runner.flow("zynq_boot.py"), proj.file] + (["--qemu"] if a.qemu else []) + run)
    if a.sim:
        runner.run([CONFIG["py"], runner.flow("zynq_pl_sim.py"), proj.file] + run)


def cmd_timing(a):
    if a.paths < 0:
        sys.exit("ofx timing: -n / --max-paths must not be negative")
    if a.build:
        dirs = reports.build_dirs(a.build)
    else:
        proj = load(a)
        dirs = reports.build_dirs(dfx_out(proj) if a.dfx else impl_dir(proj))
    if not dirs:
        sys.exit("ofx timing: nothing built yet")
    bad = timing.print_timing(dirs, a)
    sys.exit(1 if bad else 0)


def checked_target(a, what):
    if a.build:
        return Path(a.build), [str(x) for x in (a.xdc or [])], a.part
    proj = load(a)
    b = dfx_out(proj) if getattr(a, "dfx", False) else impl_dir(proj)
    if not b.exists():
        sys.exit(f"ofx {what}: nothing built yet in {b}")
    return b, [str(x) for x in (a.xdc or proj.constraints)], a.part or proj.part


def cmd_drc(a):
    b, xdc, part = checked_target(a, "drc")
    rep = drcmod.main(b, xdc, part, a.json)
    errs = drcmod.errors(rep)
    sys.exit(1 if errs and not a.no_fail else 0)


def cmd_power(a):
    b, xdc, _ = checked_target(a, "power")
    powermod.main(b, xdc, a.json, a.model)


def cmd_check_equiv(a):
    proj = load(a)
    dry = is_dry(a)
    st = staged(proj, dry)
    b = impl_dir(proj)
    js, log = b / f"{proj.top}.json", b / "yosys.log"
    if not dry and not (js.exists() and log.exists()):
        sys.exit(f"ofx check equiv: nothing synthesized yet in {b} (run `ofx build --run`)")
    out = proj.build / CONFIG["equiv_dir"]
    modes = ["synth", "bits"] if a.from_ == "all" else [a.from_]
    results = []
    for m in modes:
        cmd = [CONFIG["py"], runner.flow("equiv.py"), m, "--top", proj.top, "--json", js, "--out", out / m]
        if m == "synth":
            ycwd = b / "yosys.cwd"
            cwd = (["--cwd", ycwd.read_text().strip()] if ycwd.exists() else
                   ["--cwd" if x == "--rtl-root" else x for x in rtl_root_args(st["sources"])])
            cmd += ["--log", log, "--gold", a.gold] + cwd
        else:
            cmd += ["--routed", b / f"{proj.top}_routed.json", "--bit", b / f"{proj.top}.bit", "--xdc", st["xdc"],
                    "--part", proj.part, "--family", proj.device["family"]]
        cmd += (["--negctl"] if a.negctl else []) + (["--seq"] if a.seq else []) + ([] if dry else ["--run"])
        results.append((m, runner.run(cmd, env=env_for(proj), dry=dry, check=False)))
    if dry:
        return
    bad = [m for m, rc in results if rc != 0]
    print(f"equiv: {len(results) - len(bad)} of {len(results)} proven"
          + (f"; not proven: {', '.join(bad)}" if bad else "") + f" (details under {out})")
    sys.exit(1 if bad else 0)


def cmd_report(a):
    proj = load(a)
    dirs = reports.build_dirs(dfx_out(proj) if a.dfx else impl_dir(proj))
    if not dirs:
        sys.exit("ofx report: nothing built yet")
    print(f"project {proj.name}: part {proj.part} (family {proj.device['family']}, fabric {proj.device['fabric']})")
    reports.print_report(dirs, [q["inst"] for q in proj.dfx["partitions"]] if a.dfx and proj.dfx else ())


def design_dict(proj, st):
    dfx = proj.dfx
    parts = dfx["partitions"]
    p = parts[0]
    d = {"src": str(st["dir"]), "top": proj.top, "rm_dir": str(proj.dir), "static_rtl": [str(s) for s in st["sources"]],
         "rm_inst": p["inst"], "rm_ports": P.port_regexes(p["spec"]), "region": p["region"],
         "out": str(dfx_root(proj)), "variant": dfx["variant"], "shared_frame_pblock": True,
         "rms": {k: str(v) for q in parts for k, v in st["rms"][q["name"]].items()}, "default_rms": p["default_rms"]}
    if len(parts) > 1:
        specs = {json.dumps(q["spec"], sort_keys=True) for q in parts}
        if len(specs) != 1:
            sys.exit("ofx: the multi-partition flow needs the same port spec for every partition")
        names = [k for q in parts for k in q["rms"]]
        if len(names) != len(set(names)):
            sys.exit("ofx: RM names must be unique across partitions")
        d["shell_spec"] = str(st["specs"][p["name"]])
        d["partitions"] = [{"name": q["name"], "inst": q["inst"], "module": q["module"], "region": q["region"],
                            "rms": list(q["rms"])} for q in parts]
        d["configs"] = dfx["configs"] or [list(c) for c in itertools.product(*[list(q["rms"]) for q in parts])]
        d.pop("shared_frame_pblock")
        return d
    if dfx["partpins"] == "auto":
        d.update({"shell_spec": str(st["specs"][p["name"]]), "partpins": "auto", "pp_register": p["register"]})
        ppx = [str(Path(c).resolve()) for c in proj.constraints if "HD.PARTPIN_" in Path(c).read_text()]
        if len(ppx) > 1:
            sys.exit(f"ofx: HD.PARTPIN constraints in more than one XDC ({ppx}); keep them in one file")
        if ppx:
            d["partpin_xdc"] = ppx[0]
        if dfx.get("timed"):
            d.update({"place_union": list(p["default_rms"]), "grey_clock_leaf": True, "fix_endpoints": True,
                      "pin_module_ends": True, "pin_w_module": 0.5, "pin_exclude_wrap_exits": True,
                      "static_try_unfixed": True, "module_seeds": 2})
    elif p["shell"]:
        d["rm_shell"] = str(p["shell"])
    else:
        d["shell_spec"] = str(st["specs"][p["name"]])
    return d


def dfx_inputs(proj, st):
    files = st["inputs"] + [st["xdc"]] + [v for q in proj.dfx["partitions"] for v in q["rms"].values()]
    files += [st["specs"][q["name"]] for q in proj.dfx["partitions"]] + [q["shell"] for q in proj.dfx["partitions"] if q["shell"]]
    return files


RM_OUTPUTS = ("{rm}_n", "{rm}_n_taf", "{rm}_p", "rm_{rm}_synth.*", "cfg_{rm}_linked.*", "cfg_{rm}_proxy.*",
              "{rm}_place.*", "{rm}_static_place.*", "partials/rm_{rm}_from_*", "partials/rm_*_from_{rm}.*",
              "checks/*_{rm}_n*", "verify/*{rm}*")


def static_rms(proj, a, dd):
    if dd.get("partpins") == "auto" and not dd.get("place_union"):
        return []
    if dd.get("place_union"):
        return list(dd["place_union"])
    return [(a.rms or proj.dfx["partitions"][0]["default_rms"])[0]]


def multi_outputs(out, rms, cfgs):
    if not out.exists():
        return []
    dirs = [out] + [p for p in out.iterdir() if p.is_dir() and not re.search(r"_[amn]$", p.name)]
    seqs = [[r] for r in rms] + [c.split("_") for c in cfgs]
    gone = []
    for d in dirs:
        for x in sorted(d.iterdir()):
            toks = re.split(r"[_.]", x.name)
            if any(toks[i:i + len(s)] == s for s in seqs for i in range(len(toks) - len(s) + 1)) or \
                    (seqs and x.name == "pr_check_multi.json"):
                gone.append(x)
    return gone


def child_runs(proj, st, dd, dkey, key, a, dry):
    root = dfx_root(proj)
    stamp = root / runner.CONFIG["stamp"]
    multi = len(proj.dfx["partitions"]) > 1
    rms = {r: f for q in proj.dfx["partitions"] for r, f in st["rms"][q["name"]].items()}
    if multi:
        srm = [q["rms"][0] for q in dd["partitions"]]
        sdd = {k: v for k, v in dd.items() if k not in ("rms", "default_rms", "configs", "partitions")}
        sdd["partitions"] = [dict(q, rms=q["rms"][:1]) for q in dd["partitions"]]
    else:
        srm = static_rms(proj, a, dd)
        sdd = {k: v for k, v in dd.items() if k not in ("rms", "default_rms")}
    sdd["static_rms"] = {r: str(rms[r]) for r in srm if r in rms}
    sfiles = [f for f in dfx_inputs(proj, st) if f not in rms.values()] + [rms[r] for r in srm if r in rms]
    skey = runner.digest(sfiles, dict(dkey, design=sdd))
    rkeys = {r: runner.digest([f], {}) for r, f in rms.items()}
    rec = {"inputs": key, "static": skey, "rms": rkeys}
    if multi:
        rec["configs"] = ["_".join(c) for c in dd["configs"]]
    old = json.loads(stamp.read_text()) if stamp.exists() else None
    if old is None or old.get("inputs") == key or old.get("static") != skey:
        if not dry:
            runner.fresh(root, key, dry)
            stamp.write_text(json.dumps(rec) + "\n")
        return False
    changed = sorted(r for r in set(old.get("rms", {})) | set(rkeys) if old.get("rms", {}).get(r) != rkeys.get(r))
    out = dfx_out(proj)
    if multi:
        gone_cfgs = sorted(set(old.get("configs", [])) - set(rec["configs"]))
        gone = multi_outputs(out, changed, gone_cfgs)
        changed += [f"configuration {c}" for c in gone_cfgs]
    else:
        gone = [x for r in changed for pat in RM_OUTPUTS for x in sorted(out.glob(pat.format(rm=r)))]
    print(f"[{'dry' if dry else 'run'}] static inputs unchanged: child runs for RM(s) {changed}; keeping static and "
          f"the other RM builds; removing {len(gone)} output(s) of the changed RMs", flush=True)
    if not dry:
        for x in gone:
            shutil.rmtree(x) if x.is_dir() else x.unlink()
        stamp.write_text(json.dumps(rec) + "\n")
    return True


def dfx_argv(proj, rms, dry):
    argv = []
    if len(proj.dfx["partitions"]) == 1:
        argv += ["--rms"] + (rms or proj.dfx["partitions"][0]["default_rms"])
        if proj.dfx["timing_allow_fail"]:
            argv += ["--timing-allow-fail"] + proj.dfx["timing_allow_fail"]
    argv += ["--seed", str(proj.seed)]
    if getattr(proj, "frontend", P.CONFIG["frontend"]) != P.CONFIG["frontend"]:
        argv += ["--frontend", proj.frontend]
    argv += [f"--slang-arg={x}" for x in getattr(proj, "slang_args", [])]
    argv += [f"--incdir={d}" for d in getattr(proj, "include_dirs", [])] + [f"--define={x}" for x in getattr(proj, "defines", [])]
    if proj.timing["report_paths"]:
        argv += ["--report-paths", str(proj.timing["report_paths"])]
    if not dry:
        argv.append("--run")
    return argv


def cmd_dfx_build(a):
    proj = load(a)
    if not proj.dfx:
        sys.exit("ofx dfx build: the project has no [dfx] section")
    for n in defaults.dfx_ignored(proj):
        print(f"ofx: {n}", flush=True)
    dry = is_dry(a)
    st = staged(proj, dry)
    for q in proj.dfx["partitions"]:
        rc = region_drc(proj, q["region"])
        if rc:
            sys.exit(f"ofx: command failed (exit {rc}): region DRC {q['region']}")
    dd = design_dict(proj, st)
    dkey = {"design": dd, "part": proj.part, "freq": proj.freq_mhz()}
    so = defaults.dfx_dsp_init()
    if so:
        dkey["synth_dsp"] = {"xilinx_dsp_init": defaults.file_sha256(so)}
    if st["inputs"] != st["sources"] or any(vhdl.is_vhdl(f) for q in proj.dfx["partitions"] for f in q["rms"].values()):
        dkey["vhdl"] = {"std": proj.vhdl_std, "units": proj.vhdl_units}
        if proj.vhdl_generics:
            dkey["vhdl"]["generics"] = proj.vhdl_generics
    deps = dep_files([f for f in dfx_inputs(proj, st) if Path(f).suffix in DEP_HDL], proj.include_dirs)
    if deps:
        dkey["deps"] = deps
    if proj.seed != P.CONFIG["seed"]:
        dkey["seed"] = proj.seed
    if proj.frontend != P.CONFIG["frontend"]:
        dkey["frontend"] = {"frontend": proj.frontend, "slang_plugin_sha256": defaults.slang_sha256()}
    if proj.slang_args or proj.defines:
        dkey["frontend_opts"] = {"slang_args": proj.slang_args, "defines": proj.defines}
    if proj.timing["nextpnr"]:
        dkey["timing"] = {"nextpnr": str(proj.timing["nextpnr"]), "report_paths": proj.timing["report_paths"]}
    key = runner.digest(dfx_inputs(proj, st), dkey)
    dfx_slang_stale(dfx_root(proj), dry)
    if not child_runs(proj, st, dd, dkey, key, a, dry):
        runner.fresh(dfx_root(proj), key, dry)
    argv = dfx_argv(proj, a.rms, dry)
    job = {"flow": str(FLOW), "design": dd, "argv": argv, "chipdb": proj.device["chipdb"],
           "variant": proj.dfx["variant"]}
    print(f"dfx {proj.dfx.get('stack_why', proj.dfx['stack'])}", flush=True)
    for n in defaults.dfx_notes():
        print(f"ofx: {n}", flush=True)
    if proj.timing["nextpnr"]:
        job["nextpnr"] = str(proj.timing["nextpnr"])
        print(f"dfx timing: [timing] nextpnr {proj.timing['nextpnr']} replaces the DFX variant's nextpnr binary "
              f"(placement, routing and bitstream can differ from a build without it); report_paths "
              f"{proj.timing['report_paths']}", flush=True)
    if proj.dfx["stack"] == "release":
        try:
            vdef, chipdb, why = defaults.dfx_release(proj)
        except defaults.DefaultsError as e:
            sys.exit(f"ofx: {e}")
        if vdef is None:
            sys.exit(f"ofx dfx build: [dfx] stack = \"release\" is not available: {why}")
        job.update(variant_def=vdef, chipdb=chipdb)
        print(f"dfx stack: release ({' '.join(vdef['args'])}; chipdb {chipdb})", flush=True)
    if proj.device.get("db_extra"):
        job["db_root"] = proj.device["db_root"]
    if runner.nextpnr_limit() is not None:
        job["npwait"] = str(runner.CONFIG["npwait"])
    jf = dfx_root(proj) / "ofx_job.json"
    jf.parent.mkdir(parents=True, exist_ok=True)
    jf.write_text(json.dumps(job, indent=1) + "\n")
    runner.run([CONFIG["py"], ROOT / "ofx" / "_native_run.py", jf], env=env_for(proj))
    make_partials(proj, a, dry)


def module_builds(proj):
    out = dfx_out(proj)
    found = {}
    for d in sorted(out.glob("*_n")) + sorted(out.glob("*_n_taf")):
        if (d / f"{proj.top}.bit").exists():
            found[re.sub(r"_n(_taf)?$", "", d.name)] = d
    return found


def static_pips(proj):
    out = dfx_out(proj)
    return out / ("static_pp.prerouted" if proj.dfx["partpins"] == "auto" else "static.prerouted")


def partial_args(proj):
    x = []
    if proj.dfx["rar"]:
        x.append("--reset-after-reconfig")
    if proj.dfx["compress"]:
        x.append("--compress")
    return x


def partial_jobs(proj):
    out = dfx_out(proj)
    top = proj.top
    parts = proj.dfx["partitions"]
    jobs = []
    if len(parts) == 1:
        b = module_builds(proj)
        for t, s in itertools.permutations(sorted(b), 2):
            jobs.append((f"rm_{t}_from_{s}", b[t], b[s], parts[0]["region"], []))
        return jobs
    cfgs = {}
    for d in sorted(out.glob("*_n")):
        if (d / f"{top}.bit").exists():
            cfgs[tuple(d.name[:-2].split("_"))] = d
    for ca, cb in itertools.permutations(sorted(cfgs), 2):
        diff = [k for k in range(len(parts)) if ca[k] != cb[k]]
        if len(diff) != 1:
            continue
        k = diff[0]
        others = [q["region"] for j, q in enumerate(parts) if j != k]
        name = f"{parts[k]['name']}_{ca[k]}_from_{cb[k]}_cfg_{'_'.join(ca)}"
        jobs.append((name, cfgs[ca], cfgs[cb], parts[k]["region"], [x for o in others for x in ("--other-region", o)]))
    return jobs


def make_partials(proj, a, dry):
    pd = dfx_out(proj) / "partials"
    jobs = partial_jobs(proj)
    if dry and not jobs:
        print(f"[dry] partials: one per ordered pair of module builds, into {pd} (partial.py, --simulate)")
        return
    top = proj.top
    fail = 0
    for name, t, s, reg, extra in jobs:
        o = pd / name
        if (o.with_suffix(".check.json")).exists() and not getattr(a, "force", False):
            print(f"[skip] partial {name}: {o.name}.check.json exists")
            continue
        cmd = [CONFIG["py"], runner.flow("partial.py"), t / f"{top}.bit", o, "--design", top, "--region", reg,
               "--fasm", t / f"{top}.fasm", "--static-pips", static_pips(proj), "--base", s / f"{top}.bit",
               "--simulate"] + extra + partial_args(proj)
        if not dry:
            pd.mkdir(parents=True, exist_ok=True)
        rc = runner.run(cmd, env=env_for(proj), dry=dry, log=o.with_suffix(".log"), check=False)
        if rc:
            fail += 1
            print(f"FAIL partial {name} ({o.with_suffix('.log')})")
        elif not dry:
            print(f"OK   partial {name}: {last_line(o.with_suffix('.log'), 'crc:')}")
    if fail:
        sys.exit(f"ofx: {fail} partial(s) refused or failed")


def last_line(f, prefix):
    lines = [l for l in Path(f).read_text().splitlines() if l.startswith(prefix)]
    return lines[-1] if lines else ""


def record_ok(rec_path, bin_path):
    import hashlib
    r = json.loads(Path(rec_path).read_text())
    sha = hashlib.sha256(Path(bin_path).read_bytes()).hexdigest()
    problems = []
    if sha != r["sha256"]:
        problems.append("sha256 does not match the safety record")
    if not r.get("outside_are_static_pads"):
        problems.append("the record says frames outside the region")
    sim = r.get("simulated")
    if not sim or sim.get("frames_differ") != 0 or not sim.get("crc_ok"):
        problems.append("not simulated clean")
    return r, problems


def cmd_dfx_partials(a):
    proj = load(a)
    if not proj.dfx:
        sys.exit("ofx: the project has no [dfx] section")
    make_partials(proj, a, is_dry(a))


def cmd_dfx_verify(a):
    proj = load(a)
    if not proj.dfx:
        sys.exit("ofx: the project has no [dfx] section")
    dry = is_dry(a)
    st = staged(proj, dry)
    out = dfx_out(proj)
    env = env_for(proj)
    results = []
    for q in proj.dfx["partitions"]:
        rc = region_drc(proj, q["region"], dry)
        results.append((f"region DRC {q['name']} {q['region']}", rc == 0 if not dry else None))
    for f, ok, ndiff, nin, nout in reports.pr_check_summary(out / "checks"):
        pair = f.stem[9:]
        if any(pair.startswith(g + "_") for g in CONFIG["greybox_builds"]):
            results.append((f"pr_check {pair}: {ndiff} frames differ, {nin} inside, {nout} outside, "
                            f"{'static identical' if ok else 'static differs'} (greybox static build, not a load "
                            f"target; docs/phase14-auto-partpins.md section 6)", "info"))
            continue
        results.append((f"pr_check {pair}: {ndiff} frames differ, {nin} inside, {nout} outside", ok))
    mj = out / "checks" / "pr_check_multi.json"
    if mj.exists():
        pairs = json.loads(mj.read_text()).get("pairs", [])
        npass = sum(1 for x in pairs if x.get("pass"))
        results.append((f"pr_check_multi: {npass}/{len(pairs)} configuration pairs pass ({mj})",
                        bool(pairs) and npass == len(pairs)))
    vd = out / "verify"
    single = len(proj.dfx["partitions"]) == 1
    p0 = proj.dfx["partitions"][0]
    shell = out / ("rm_shell_pp.v" if proj.dfx["partpins"] == "auto" else "rm_shell_native.v")
    pp = ["--partpins", str(out / "static_pp.json")] if proj.dfx["partpins"] == "auto" else []

    def r2v(bit, rm, tag, log):
        job = {"flow": str(FLOW), "argv": ["check", str(bit), p0["region"], "--shell", str(shell), "--rm", rm,
                                           "--tag", tag] + pp + (["--formal"] if a.formal else []),
               "rtl_dir": str(st["r2v_rtl"][p0["name"]]), "ports_json": str(st["specs"][p0["name"]]),
               "fabric": proj.device["fabric"]}
        jf = vd / f"{tag}.r2v.json"
        if not dry:
            vd.mkdir(parents=True, exist_ok=True)
            jf.write_text(json.dumps(job, indent=1) + "\n")
        cmd = [CONFIG["py"], ROOT / "ofx" / "_r2v_run.py", jf]
        if a.formal:
            cmd = ["bash", "-c", f"ulimit -v {CONFIG['formal_mem_kb']}; exec timeout {CONFIG['formal_timeout_s']} "
                   + runner.show(cmd)]
        return runner.run(cmd, env=env, dry=dry, log=log, check=False)

    tagp = re.sub(r"\W", "_", f"ofx_{proj.name}_{proj.dfx['variant']}")
    if single and not a.no_region2v:
        for rm, d in module_builds(proj).items():
            rc = r2v(d / f"{proj.top}.bit", rm, f"{tagp}_{rm}", vd / f"r2v_full_{rm}.log")
            results.append((f"region2v full build {rm}{' (+formal)' if a.formal else ''}", rc == 0 if not dry else None))
    for name, t, s, reg, extra in partial_jobs(proj):
        o = out / "partials" / name
        rec = o.with_suffix(".check.json")
        if not rec.exists():
            results.append((f"partial {name}: no safety record (run `ofx dfx build --run`)", False if not dry else None))
            continue
        r, problems = record_ok(rec, o.with_suffix(".bin"))
        results.append((f"partial {name}: {r['bytes']} B, {r['region_frames']} region frames, outside {r['outside_frames']}"
                        f"{'; ' + '; '.join(problems) if problems else ''}", not problems))
        if not single:
            continue
        bm = vd / f"bm_{name}.bit"
        rc = runner.run([CONFIG["byteman"], "XS7", "-w", "-i", "main", s / f"{proj.top}.bit", "-i", "main",
                         o.with_suffix(".bit"), "-o", "full", bm], dry=dry, log=vd / f"bm_{name}.log", check=False)
        if rc == 0 or dry:
            rc = runner.run([CONFIG["py"], ROOT / "ofx" / "_bmcmp.py", bm, t / f"{proj.top}.bit", s / f"{proj.top}.bit"],
                            env=env, dry=dry, log=vd / f"bmcmp_{name}.log", check=False)
        results.append((f"byteman {name}: base + partial vs original target"
                        + (f": {last_line(vd / f'bmcmp_{name}.log', '')}" if not dry and (vd / f'bmcmp_{name}.log').exists() else ""),
                        rc == 0 if not dry else None))
        if not a.no_region2v:
            rm = name.split("_from_")[0][3:]
            rc = r2v(bm, rm, f"{tagp}_bm_{name}", vd / f"r2v_{name}.log")
            results.append((f"region2v on byteman result {name}", rc == 0 if not dry else None))
    if proj.dfx["decoupler"]:
        spec = p0["spec"]
        w_in, w_out = sum(w for _, w in spec["inputs"]), sum(w for _, w in spec["outputs"])
        rc = runner.run(["bash", CONFIG["decoupler_prove"]], env={"W_TO_RP": str(w_in), "W_FROM_RP": str(w_out)},
                        dry=dry, log=vd / "decoupler_prove.log", check=False)
        results.append((f"dfx_decoupler proof (W_TO_RP={w_in}, W_FROM_RP={w_out})", rc == 0 if not dry else None))
    bad = 0
    for what, ok in results:
        tag = "DRY " if ok is None else "INFO" if ok == "info" else ("PASS" if ok else "FAIL")
        bad += ok is False
        print(f"{tag} {what}")
    if not dry:
        info = sum(1 for _, ok in results if ok == "info")
        print(f"verify: {sum(1 for _, ok in results if ok is True)} PASS, {bad} FAIL"
              f"{f', {info} INFO' if info else ''} (logs under {vd})")
    sys.exit(1 if bad else 0)


def find_partial(proj, name):
    p = Path(name)
    if p.exists():
        return p.with_suffix(".bin")
    q = dfx_out(proj) / "partials" / (name if name.endswith(".bin") else name + ".bin")
    if q.exists():
        return q
    sys.exit(f"ofx dfx load: no partial {name} (looked in {dfx_out(proj) / 'partials'})")


def winpath(p):
    r = subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else str(p)


def cmd_dfx_load(a):
    proj = load(a)
    dry = is_dry(a)
    b = find_partial(proj, a.partial)
    rec = b.with_suffix(".check.json")
    if not rec.exists():
        sys.exit(f"REFUSED: no safety record {rec} (partials must come from `ofx dfx build` / flow/partial.py)")
    r, problems = record_ok(rec, b)
    if problems:
        sys.exit(f"REFUSED: {b}: {'; '.join(problems)}")
    print(f"safety record OK: region {r['region']}, {r['region_frames']} frames, sha256 {r['sha256'][:16]}..., "
          f"simulated from {Path(r['simulated']['base']).parent.name}")
    if a.via == "jtag":
        ofl = next((x for x in (CONFIG["openfpgaloader_release"], CONFIG["openfpgaloader_partial"]) if x.exists()), None)
        if ofl is None:
            sys.exit(f"ofx: no openFPGALoader with --partial: neither the release install's {CONFIG['openfpgaloader_release']} "
                     f"nor {CONFIG['openfpgaloader_partial']} (docs/drafts/openfpgaloader-partial.md)")
        cmd = [ofl, "-b", board_ofl(proj, a), "--partial", b.with_suffix(".bit")]
        runner.run(cmd, dry=dry)
    else:
        cmd = [CONFIG["powershell"], "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", winpath(CONFIG["icap_loader"]),
               "-Partial", winpath(b), "-Target", a.target]
        if not dry:
            if not a.port:
                sys.exit("ofx dfx load --via icap --run needs --port COMx")
            cmd += ["-Run", "-Port", a.port]
        if dry and not shutil.which(CONFIG["powershell"]):
            runner.run(cmd, dry=True)
        else:
            runner.run(cmd)
    if dry:
        print("DRY RUN: nothing sent to a board. Add --run to load it.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ofx", description="open-dfx-xc7 project flow for Xilinx 7-series: synthesis "
                                 "(Yosys), place and route (nextpnr-xilinx), bitstream (Project X-Ray), programming "
                                 "(openFPGALoader) and partial reconfiguration")
    ap.add_argument("--version", action="version", version=f"ofx {VERSION}")
    ap.add_argument("-p", "--project", help="project file or directory (default: search upwards for ofx.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="create a skeleton project for a board preset or a part")
    n.add_argument("target", help="board preset (see `ofx boards`) or part, e.g. xc7a100tcsg324-1")
    n.add_argument("dir", nargs="?")
    n.add_argument("--name")
    n.add_argument("--dfx", action="store_true", help="also create a partition with two RMs")
    n.add_argument("--partpins", choices=["auto", "anchors"], default=P.CONFIG["partpins"])
    n.add_argument("--force", action="store_true")
    n.set_defaults(fn=cmd_new)
    sub.add_parser("boards", help="list board presets").set_defaults(fn=cmd_boards)
    dv = sub.add_parser("device", help="show how a part maps to family, fabric and chipdb")
    dv.add_argument("part")
    dv.set_defaults(fn=cmd_device)
    b = sub.add_parser("build", help="synth, place and route, bitstream (dry run unless --run)")
    b.add_argument("--run", action="store_true")
    b.add_argument("--incremental", metavar="REF",
                   help="reuse the placement and routing of a reference build (its impl directory) for every cell "
                        "and net the design change left alone, like Vivado's read_checkpoint -incremental "
                        "(flow/incremental.py)")
    b.add_argument("--incremental-routes", action="store_true",
                   help="with --incremental, also replay the reference's routes (slice-level reuse)")
    b.add_argument("--frontend", choices=P.CONFIG["frontends"],
                   help="SystemVerilog front end, overrides [project] frontend (default auto: yosys read_verilog -sv "
                        "when it reads the design, else yosys-slang)")
    b.set_defaults(fn=cmd_build)
    hl = sub.add_parser("hls", help="high-level synthesis: C/C++ [[hls]] kernels to Verilog with Bambu (ofx build "
                                     "runs it too); --sim co-simulates each kernel's C testbench against its RTL "
                                     "(dry run unless --run)")
    hl.add_argument("--sim", action="store_true", help="also run the C testbench against the RTL (Verilator)")
    hl.add_argument("--run", action="store_true")
    hl.set_defaults(fn=cmd_hls)
    pr = sub.add_parser("program", help="program the board with openFPGALoader (dry run unless --run)")
    pr.add_argument("--flash", action="store_true", help="write the SPI flash instead of SRAM")
    pr.add_argument("--bit")
    pr.add_argument("--board", help="openFPGALoader board name")
    pr.add_argument("--run", action="store_true")
    pr.set_defaults(fn=cmd_program)
    bo = sub.add_parser("boot", help="Zynq PS boot files: U-Boot SPL boot.bin (ps7_init), FIT with the PL bitstream and "
                                     "the [zynq] app, SD image, OpenOCD JTAG script (dry run unless --run)")
    bo.add_argument("--qemu", action="store_true", help="also boot it in QEMU xilinx-zynq-a9 (JTAG and SD modes)")
    bo.add_argument("--sim", action="store_true", help="also simulate the PL (RTL and bitstream netlist) against a PS7 "
                                                       "model replaying the app's M_AXI_GP0 accesses")
    bo.add_argument("--run", action="store_true")
    bo.set_defaults(fn=cmd_boot)
    t = sub.add_parser("timing", help="Vivado-style timing summary (check_timing, WNS/TNS/WHS/THS, clock tables, "
                                      "worst paths) from nextpnr's report")
    t.add_argument("--dfx", action="store_true", help="the DFX builds instead of the flat build")
    t.add_argument("--build", help="a build directory (or a directory of them) instead of the project's")
    t.add_argument("--paths", "--max-paths", "-n", dest="paths", type=int, default=1, metavar="N",
                   help="worst paths to print per path group and check (default 1; at most what report.json holds: "
                        "[timing] report_paths, said in the output when fewer exist)")
    t.add_argument("--through", action="append", metavar="GLOB",
                   help="only paths through a pin (cell/pin, Vivado or nextpnr name) or net matching GLOB; repeat "
                        "for several, in path order (the tables above stay unfiltered)")
    t.add_argument("--hold", action="store_true", help="also hold: histogram and worst hold paths")
    t.add_argument("--from", dest="from_", help="glob on the start cell or launch clock")
    t.add_argument("--to", help="glob on the end cell, cell/pin or capture clock")
    t.add_argument("--list", type=int, default=5, help="items listed per check_timing line (default 5)")
    t.set_defaults(fn=cmd_timing)
    dr = sub.add_parser("drc", help="Vivado-style report_drc on the routed (or synthesized) design; exit 1 on Error rules")
    pw = sub.add_parser("power", help="Vivado-style report_power estimate (vectorless) of the routed design")
    for x in (dr, pw):
        x.add_argument("--build", help="a build directory or netlist JSON instead of the project's")
        x.add_argument("--xdc", nargs="*", help="constraint files (default: the project's)")
        x.add_argument("--json", help="also write the result as JSON")
    dr.add_argument("--part", help="part for package pins/banks (default: the project's)")
    dr.add_argument("--no-fail", action="store_true", help="exit 0 even with Error rules")
    dr.set_defaults(fn=cmd_drc)
    pw.add_argument("--model", help="power model JSON (default ofx/power_model.json)")
    pw.set_defaults(fn=cmd_power, part=None)
    ck = sub.add_parser("check", help="formal checks of the built design")
    cks = ck.add_subparsers(dest="ccmd", required=True)
    eq = cks.add_parser("equiv", help="formal equivalence with EQY: RTL vs the yosys netlist (--from synth), the "
                                      "yosys netlist vs the netlist decoded from the bitstream (--from bits), or both "
                                      "(dry run unless --run)")
    eq.add_argument("--from", dest="from_", choices=["synth", "bits", "all"], default="synth")
    eq.add_argument("--gold", choices=["auto", "rtl", "coarse"], default="auto",
                    help="synth: RTL after prep (rtl) or through synth_xilinx up to fine (coarse; lines up inferred "
                         "BRAM/LUTRAM/DSP); default auto")
    eq.add_argument("--negctl", action="store_true", help="negative control: one LUT inverted must give a counterexample, else the check fails")
    eq.add_argument("--seq", action="store_true", help="always add the sequential strategies (induction depth 40, PDR)")
    eq.add_argument("--run", action="store_true")
    eq.set_defaults(fn=cmd_check_equiv)
    r = sub.add_parser("report", help="report summary from the nextpnr logs")
    r.add_argument("--dfx", action="store_true", help="the DFX builds instead of the flat build")
    r.set_defaults(fn=cmd_report)
    d = sub.add_parser("dfx", help="partial reconfiguration")
    ds = d.add_subparsers(dest="dcmd", required=True)
    db = ds.add_parser("build", help="native DFX flow: every configuration, pr_check, partials (dry run unless --run)")
    db.add_argument("--rms", nargs="+", help="build only these RMs (single partition)")
    db.add_argument("--force", action="store_true", help="rewrite partials that already have a safety record")
    db.add_argument("--run", action="store_true")
    db.set_defaults(fn=cmd_dfx_build)
    dp = ds.add_parser("partials", help="write the partials of finished builds (dry run unless --run)")
    dp.add_argument("--force", action="store_true")
    dp.add_argument("--run", action="store_true")
    dp.set_defaults(fn=cmd_dfx_partials)
    dvf = ds.add_parser("verify", help="region DRC, pr_check, safety records, byteman, region2v (dry run unless --run)")
    dvf.add_argument("--formal", action="store_true", help="also prove region2v equivalence (yosys sat)")
    dvf.add_argument("--no-region2v", action="store_true")
    dvf.add_argument("--run", action="store_true")
    dvf.set_defaults(fn=cmd_dfx_verify)
    dl = ds.add_parser("load", help="send a checked partial over JTAG or the ICAP UART loader (dry run unless --run)")
    dl.add_argument("partial", help="partial name (e.g. rm_xor_from_andn) or path")
    dl.add_argument("--via", choices=["jtag", "icap"], default="icap")
    dl.add_argument("--port", help="COM port for --via icap")
    dl.add_argument("--target", choices=["bridge", "rvsoc"], default="bridge", help="icap_load.ps1 -Target")
    dl.add_argument("--board", help="openFPGALoader board name for --via jtag")
    dl.add_argument("--run", action="store_true")
    dl.set_defaults(fn=cmd_dfx_load)
    cli_ip.add_parsers(sub)
    a = ap.parse_args(argv)
    a.fn(a)
