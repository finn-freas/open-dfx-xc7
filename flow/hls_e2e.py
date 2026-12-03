#!/usr/bin/env python3
"""End-to-end check of `ofx hls` (scratch projects in build/hls_e2e; docs/hls.md "Checks"): isqrt example, and a two-kernel project (fir with a
ROM + dotprod) through ofx hls --sim and ofx build to a bitstream; ROM contents checked in yosys."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.home() / "open-dfx-xc7"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
import hls_compare as hc

E = ROOT / "build" / "hls_e2e"
OFX = [sys.executable, str(ROOT / "bin" / "ofx")]
ENV = dict(os.environ, OFX_MAX_NEXTPNR="6")
results = []


def run(tag, cmd, cwd, log):
    t0 = time.time()
    with open(log, "w") as f:
        rc = subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=ENV).returncode
    txt = Path(log).read_text(errors="replace")
    keep = [l for l in txt.splitlines() if re.match(r"hls (sim|rtl)|\[skip\] hls|\[run\] hls", l)]
    print(f"{'PASS' if rc == 0 else 'FAIL'} {tag}: exit {rc}, {time.time() - t0:.0f}s  ({log})", flush=True)
    for l in keep:
        print("     " + l, flush=True)
    results.append((tag, rc))
    return rc, txt


def impl_summary(tag, d, top):
    impl = d / "build" / "impl"
    bits = sorted(impl.glob("*.bit"))
    log = (impl / "nextpnr.log").read_text(errors="replace") if (impl / "nextpnr.log").exists() else ""
    fmax = re.findall(r"Max frequency for clock\s+'?([^':]+)'?:\s+([\d.]+) MHz \((PASS|FAIL)", log)
    ok = bool(bits) and bits[0].stat().st_size > 0
    print(f"{'PASS' if ok else 'FAIL'} {tag}: bitstream {bits[0].name + ' ' + str(bits[0].stat().st_size) + ' bytes' if bits else 'missing'}"
          f"; nextpnr timer Fmax {fmax[-1][1] + ' MHz ' + fmax[-1][2] if fmax else '?'}", flush=True)
    results.append((tag + "_bit", 0 if ok else 1))


def rom_check(gen):
    js = E / "rom.json"
    ys = f"read_verilog -sv {gen}; hierarchy -top fir; proc; memory_collect; write_json {js}"
    subprocess.run([str(hc.CONFIG["yosys"]), "-q", "-p", ys], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    data = json.loads(js.read_text())
    mems = [(m, n, c) for m, mod in data["modules"].items() for n, c in mod["cells"].items() if c["type"] == "$mem_v2"]
    refs = re.findall(r'"(/[^"]+\.mem)"', Path(gen).read_text())
    print(f"     init files named in {Path(gen).name}: {[Path(r).name for r in refs]}; all exist: {all(Path(r).is_file() for r in refs)}")
    ok = bool(mems) and all(Path(r).is_file() for r in refs)
    hit = False
    for m, n, c in mems:
        p = c["parameters"]
        w, size = int(p["WIDTH"], 2), int(p["SIZE"], 2)
        init = p["INIT"]
        words = [init[len(init) - (i + 1) * w: len(init) - i * w] for i in range(size)]
        for r in refs:
            want = Path(r).read_text().split()
            if len(want) == size and len(want[0]) == w:
                same = words == want
                hit = hit or same
                print(f"     yosys $mem_v2 in {m}: {size} x {w} bits, INIT {'==' if same else '!='} {Path(r).name}"
                      f" (word 0 {words[0]}, word {size - 1} {words[-1]})")
    ok = ok and hit
    print(f"{'PASS' if ok else 'FAIL'} rom_init: the ROM yosys elaborates holds the words of Bambu's array_<n>.mem", flush=True)
    results.append(("rom_init", 0 if ok else 1))


def main():
    if E.exists():
        shutil.rmtree(E)
    E.mkdir(parents=True)
    d = E / "hls_isqrt"
    shutil.copytree(ROOT / "examples" / "hls_isqrt", d, ignore=shutil.ignore_patterns("build"))
    run("isqrt_hls_sim", OFX + ["-p", str(d), "hls", "--sim", "--run"], ROOT, E / "isqrt_hls.log")
    d_isqrt = d
    d = E / "hls_two"
    (d / "src").mkdir(parents=True)
    (d / "constraints").mkdir()
    for k in ("fir", "dotprod"):
        shutil.copytree(ROOT / "designs" / "hls" / k, d / "c" / k)
    (d / "constraints" / "hls_two.xdc").write_text(hc.xdc())
    toml = ('[project]\nname = "hls_two"\ntop = "hls_two"\nboard = "arty-a7-35t"\n'
            'sources = ["src/hls_two.v", "src/hlsw_fir.v", "src/hlsw_dotprod.v"]\n'
            'constraints = ["constraints/hls_two.xdc"]\nseed = 1\n\n[clocks]\nclk = 10.0\n')
    for k in ("fir", "dotprod"):
        toml += f'\n[[hls]]\ntop = "{k}"\nsources = ["c/{k}/{k}.c"]\ntestbench = "c/{k}/tb.c"\ninclude = ["c/{k}"]\n'
    (d / "ofx.toml").write_text(toml)
    (d / "src" / "hls_two.v").write_text(
        "module hls_two (input wire clk, input wire sin, output wire sout);\n  wire a, b;\n"
        "  hlsw_fir u_fir (.clk(clk), .sin(sin), .sout(a));\n  hlsw_dotprod u_dot (.clk(clk), .sin(sin), .sout(b));\n"
        "  assign sout = a ^ b;\nendmodule\n")
    for k in ("fir", "dotprod"):
        (d / "src" / f"hlsw_{k}.v").write_text("")
    rc, txt = run("two_hls_sim", OFX + ["-p", str(d), "hls", "--sim", "--run"], ROOT, E / "two_hls.log")
    gens = {}
    for k in ("fir", "dotprod"):
        g = sorted((d / "build" / "hls" / k).glob(f"{k}_*.v"))
        if g:
            gens[k] = g[0]
            text, _ = hc.wrapper(k, hc.ports([g[0]], k))
            (d / "src" / f"hlsw_{k}.v").write_text(text)
            print(f"     {k}: {g[0].name}, files next to it: {sorted(p.name for p in g[0].parent.glob('*.mem'))}")
    if "fir" in gens:
        rom_check(gens["fir"])
    rc, txt = run("two_hls_again", OFX + ["-p", str(d), "hls", "--run"], ROOT, E / "two_hls2.log")
    skipped = len(re.findall(r"^\[skip\] hls", txt, re.M))
    print(f"{'PASS' if skipped == 2 else 'FAIL'} cache: second `ofx hls` skipped {skipped} of 2 kernels")
    results.append(("cache", 0 if skipped == 2 else 1))
    run("isqrt_build", OFX + ["-p", str(d_isqrt), "build", "--run"], ROOT, E / "isqrt_build.log")
    impl_summary("isqrt", d_isqrt, "hls_isqrt")
    run("two_build", OFX + ["-p", str(d), "build", "--run"], ROOT, E / "two_build.log")
    impl_summary("two", d, "hls_two")
    ylog = d / "build" / "impl" / "yosys.log"
    if ylog.exists():
        t = ylog.read_text(errors="replace")
        m = re.findall(r"^\s+(DSP48E1|RAMB18E1|RAMB36E1|RAM\w+|FDRE|LUT\d)\s+(\d+)\s*$", t, re.M)
        print("     yosys cells (last stat):", dict(m[-12:]))
    bad = [t for t, rc in results if rc != 0]
    print(f"== e2e: {len(results) - len(bad)} PASS, {len(bad)} FAIL {bad if bad else ''}")
    sys.exit(1 if bad else 0)


main()
