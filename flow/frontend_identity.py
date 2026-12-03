"""Netlist identity of `ofx build`'s synthesis before and after a change to the front-end selection
(docs/sv-frontend.md, `[project] frontend`). The tracked files of the base revision are exported to one directory and
each project's synthesis is run with that revision's `ofx build` (the build_openxc7.py command `ofx build` prints, run
up to yosys); then the same directory is refilled with the new revision and everything is run again. Same paths on
both sides (yosys names cells after paths), so the yosys JSON of both must be byte-identical; when ofx's release
defaults re-synthesize (synth_depth "auto"), the second netlist is compared as well.

  frontend_identity.py --base REV --new REV [--toolchain prefix|repo] [--examples NAME ...] [--bench NAME ...]
                       [--out DIR] [--run]

--toolchain prefix: the export is linked to the installed release prefix (OFX_PREFIX, default ~/ofx-test/prefix;
install/link_repo.sh), so `ofx build` uses the release defaults; repo: linked to this checkout's toolchain/ (the
plain openXC7 flow, every installed part). --examples: flat projects under examples/ (default: all without [dfx]);
--bench: the QoR bench designs as ofx projects on the Arty A7-35T preset (rv_soc rv_mul rv_big bram at 5 ns,
hft_tick at 4 ns).
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {
    "out": ROOT / "build" / "frontend_identity",
    "prefix": Path(os.environ.get("OFX_PREFIX", str(Path.home() / "ofx-test" / "prefix"))),
    "toolchain_extra": ("bambu", "venv", "fasm2bels", "litex", "rapidwright", "zynq", "dl"),
    "board": "arty-a7-35t",
    "bench": {
        "rv_soc": ("designs/gap/qor_rv_soc", "qor_rv_soc", 5.0),
        "rv_mul": ("designs/gap/qor_rv_mul", "qor_rv_mul", 5.0),
        "rv_big": ("designs/qor/qor_rv_big", "qor_rv_big", 5.0),
        "bram": ("designs/qor/qor_bram", "qor_bram", 5.0),
        "hft_tick": ("designs/hft/hft_tick", "hft_tick", 4.0),
    },
    "dry_run": True,
}


def sh(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], text=True, capture_output=True, errors="replace", **kw)


def export(rev, dst, toolchain):
    """dst = the tracked files of REV, toolchain/ linked to the prefix or to this checkout's toolchain."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    arc = subprocess.run(["git", "-C", str(ROOT), "archive", rev], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dst)], input=arc, check=True)
    main_tc = ROOT / "toolchain"
    if toolchain == "prefix":
        r = sh(["bash", ROOT / "install" / "link_repo.sh", "--run", "--prefix", CONFIG["prefix"], "--repo", dst])
        if r.returncode:
            sys.exit(f"link_repo.sh failed for {dst}: {r.stdout}{r.stderr}")
        names = CONFIG["toolchain_extra"]
    else:
        names = [p.name for p in main_tc.iterdir() if p.name != "buildenv"]
    for n in names:
        src, lnk = main_tc / n, dst / "toolchain" / n
        if src.exists() and not (lnk.exists() or lnk.is_symlink()):
            lnk.symlink_to(os.path.realpath(src))


def bench_project(name, out):
    src, top, period = CONFIG["bench"][name]
    d = out / name
    (d / "src").mkdir(parents=True, exist_ok=True)
    s = ROOT / src
    files = sorted(s.glob("*.v")) + sorted(s.glob("*.sv"))
    for f in files + sorted(s.glob("*.hex")):
        shutil.copyfile(f, d / "src" / f.name)
    xdc = next(s.glob("*.xdc")).read_text()
    xdc, n = re.subn(r"-period\s+[0-9.]+", f"-period {period:.3f}", xdc)
    if n != 1:
        sys.exit(f"{name}: expected one create_clock -period, found {n}")
    (d / "constraints.xdc").write_text(xdc)
    srcs = ", ".join(f'"src/{f.name}"' for f in files)
    (d / "ofx.toml").write_text(f'[project]\nname = "{name}"\ntop = "{top}"\nboard = "{CONFIG["board"]}"\n'
                                f'sources = [{srcs}]\nconstraints = ["constraints.xdc"]\n')
    return d


def example_project(name, out):
    d = out / name
    if not d.exists():
        shutil.copytree(ROOT / "examples" / name, d, ignore=shutil.ignore_patterns("build"))
    return d


def stage_sources(repo, proj):
    """ofx's staging for real (generated sources: [debug] insert wrappers, VHDL conversion, HLS)."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from ofx import project as P; from ofx.stage import stage; "
            "stage(P.Project(sys.argv[2]), False)")
    return sh([sys.executable, "-c", code, repo, proj / "ofx.toml"], cwd=repo)


def build_cmd(repo, proj):
    """The build_openxc7.py command `ofx build` (dry run) prints for proj, run with repo's ofx."""
    r = sh([sys.executable, repo / "bin" / "ofx", "-p", proj, "build"], cwd=repo)
    lines = [ln for ln in r.stdout.splitlines() if "build_openxc7.py" in ln and re.match(r"\[(run|dry)\] ", ln)]
    if not lines:
        return None, r.stdout + r.stderr
    return shlex.split(lines[-1].split("] ", 1)[1]), r.stdout


def yosys_only(cmd, out, synth=None):
    c, skip = [], 0
    for x in cmd:
        if skip:
            skip -= 1
            continue
        if x in ("--out", "--stop-after") or (x == "--synth" and synth is not None):
            skip = 1
            continue
        if x == "--run":
            continue
        c.append(x)
    i = c.index("--rtl")
    extra = ["--out", str(out), "--stop-after", "yosys", "--run"] + (["--synth", synth] if synth else [])
    return c[:i] + extra + c[i:]


def redo(repo, proj, js, cmd, base):
    """ofx's synth_depth "auto" decision on this netlist, made by repo's own ofx (defaults.auto_mapping: synth_redo,
    then the timing gate; an older ofx without it: synth_redo alone). Every further synthesis runs through synth()
    below into <base>_<mapping>. Returns {"json": final netlist or None (= js), "mapping", "why"}."""
    code = ("import json,sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[5]); "
            "from ofx import project as P, defaults, stage; import frontend_identity as fi; "
            "p = P.Project(sys.argv[2]); st = stage.stage(p, True); dp = defaults.plan(p, st['xdc']); "
            "js = Path(sys.argv[3]); cmd = json.loads(sys.argv[4]); base = sys.argv[6]\n"
            "if not (dp['release'] and defaults.needs_netlist(dp)):\n"
            "    print(json.dumps({'json': None, 'mapping': None, 'why': []})); sys.exit(0)\n"
            "types = defaults.netlist_info(js, p.top)['types']\n"
            "def run(script, mapping):\n"
            "    out, _ = fi.synth(Path(sys.argv[1]), cmd, Path(base + '_' + mapping), script)\n"
            "    if out is None: raise SystemExit('synthesis failed: ' + mapping)\n"
            "    return out\n"
            "if hasattr(defaults, 'auto_mapping'):\n"
            "    ch, _, m, why = defaults.auto_mapping(dp, types, p.top, js, run)\n"
            "else:\n"
            "    s, w = defaults.synth_redo(dp, types)\n"
            "    ch, m, why = (run(s, 'redo'), 'stock', [w]) if s is not None else (js, None, [w] if w else [])\n"
            "print(json.dumps({'json': None if ch == js else str(ch), 'mapping': m, 'why': why}))")
    r = sh([sys.executable, "-c", code, repo, proj / "ofx.toml", js, json.dumps([str(c) for c in cmd]),
            Path(__file__).resolve().parent, base], cwd=repo)
    if r.returncode:
        return {"json": None, "mapping": None, "why": [f"auto decision failed: {(r.stdout + r.stderr).strip()[-300:]}"]}
    return json.loads(r.stdout.strip().splitlines()[-1])


def synth(repo, cmd, out, synth_script=None):
    """Synthesize into one fixed directory (net/run: the same command text on both sides; yosys' output can depend
    on the length of its command line, e.g. through the order of pointer-keyed containers), then move it to out."""
    run_dir = out.parent.parent / "run"
    for d in (run_dir, out):
        if d.exists():
            shutil.rmtree(d)
    r = sh(yosys_only(cmd, run_dir, synth_script), cwd=repo)
    out.parent.mkdir(parents=True, exist_ok=True)
    if run_dir.exists():
        run_dir.rename(out)
    js = out / f"{cmd[cmd.index('--top') + 1]}.json"
    return (js if js.exists() else None), r


def run_side(side, repo, projs, net):
    res = {}
    for proj in projs:
        e = res[proj.name] = {}
        st = stage_sources(repo, proj)
        if st.returncode:
            e["error"] = "staging failed: " + (st.stdout + st.stderr).strip()[-300:]
            continue
        cmd, txt = build_cmd(repo, proj)
        if cmd is None:
            e["error"] = "no build command: " + txt.strip()[-300:]
            continue
        js, r = synth(repo, cmd, net / proj.name / side)
        e["frontend"] = next((ln for ln in r.stdout.splitlines() if ln.startswith("frontend:")), "")
        if js is None:
            e["error"] = f"synthesis failed rc {r.returncode}: {(r.stdout + r.stderr).strip()[-300:]}"
            continue
        e["json"] = str(js)
        d = redo(repo, proj, js, cmd, str(net / proj.name / side))
        e["redo"] = d["why"]
        e["mapping"] = d["mapping"]
        if d["json"] is not None:
            e["json_redo"] = d["json"]
        print(json.dumps({"side": side, "project": proj.name, **{k: v for k, v in e.items() if k != "json"}}),
              flush=True)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--toolchain", choices=["prefix", "repo"], default="prefix")
    ap.add_argument("--examples", nargs="*")
    ap.add_argument("--bench", nargs="*", default=list(CONFIG["bench"]))
    ap.add_argument("--out", default=str(CONFIG["out"]))
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if a.examples is None:
        a.examples = sorted(p.parent.name for p in (ROOT / "examples").glob("*/ofx.toml")
                            if "dfx" not in tomllib.loads(p.read_text()))
    if CONFIG["dry_run"] and not a.run:
        print(f"[dry] {a.base} vs {a.new} ({a.toolchain}): examples {a.examples}, bench {a.bench} -> {out}")
        return
    projs = [example_project(e, out / "proj") for e in a.examples] + [bench_project(b, out / "proj") for b in a.bench]
    repo, net = out / "repo", out / "net"
    res = {}
    for side, rev in (("base", a.base), ("new", a.new)):
        export(rev, repo, a.toolchain)
        res[side] = run_side(side, repo, projs, net)
    rows = []
    for proj in projs:
        b, n = res["base"][proj.name], res["new"][proj.name]
        row = {"project": proj.name, "frontend_new": n.get("frontend"), "redo": n.get("redo")}
        if "json" in b and "json" in n:
            row["identical"] = Path(b["json"]).read_bytes() == Path(n["json"]).read_bytes()
            row["bytes"] = Path(b["json"]).stat().st_size
            if b.get("json_redo") or n.get("json_redo"):
                row["identical_redo"] = bool(b.get("json_redo") and n.get("json_redo") and
                                             Path(b["json_redo"]).read_bytes() == Path(n["json_redo"]).read_bytes())
        else:
            row["not_compared"] = b.get("error") or n.get("error")
            row["same_failure"] = "json" not in b and "json" not in n
        rows.append(row)
    (out / "results.json").write_text(json.dumps(rows, indent=1) + "\n")
    done = [r for r in rows if "identical" in r]
    bad = [r["project"] for r in done if not r["identical"] or r.get("identical_redo") is False]
    skipped = [r["project"] for r in rows if "identical" not in r]
    print(f"{len(done) - len(bad)} of {len(done)} compared projects identical" + (f"; NOT: {bad}" if bad else "")
          + (f"; not synthesized on either side: {skipped}" if skipped else ""))
    sys.exit(1 if bad or any(not r.get("same_failure", True) for r in rows) else 0)


if __name__ == "__main__":
    main()
