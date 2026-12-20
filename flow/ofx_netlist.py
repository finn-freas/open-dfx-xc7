"""The netlist `ofx build` makes, for a bench design.

ofx's own yosys script (ofx/defaults.py synth_script, synth_depth "auto" decided by defaults.synth_redo exactly as
ofx/cli.py does after the yosys stage) run through flow/build_openxc7.py's yosys stage with --rtl-root = the source
directory, i.e. the product path once ofx passes --rtl-root (docs/drafts/ofx-rtl-root.patch). Benches that take their
netlists from here measure what `ofx build` delivers instead of a netlist of their own making.

  python3 flow/ofx_netlist.py DESIGN [--period NS] [--set key=value ...] [--abs] [--run]   -> prints the JSON path
  --set: [build] options as in ofx.toml (dsp_pipeline=true, synth_depth=false, ...); --abs: absolute source paths
  without --rtl-root, i.e. what `ofx build` of HEAD (release 0046) gives
Where selector S1 picks a candidate this is the candidate's netlist; `ofx build` places and routes it and the
two-stage netlist and may keep the latter (--set synth_select=false gives that one).

From a bench wrapper (place_bench.py netlist sets are design -> JSON):
  import ofx_netlist; pb.CONFIG["netlists"]["ofx"] = ofx_netlist.NetlistSet(period={"hft_tick": 4}, default_period=5)
  and a variant with "netlist": "ofx".
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))
from ofx import defaults
import qor_bench

try:
    import hft_bench
    qor_bench.CONFIG["designs"].update(hft_bench.CONFIG["designs"])
except ImportError:
    pass

PREFIX = Path(os.environ.get("OFX_PREFIX", str(Path.home() / "ofx-test" / "prefix")))
OUT = ROOT / "build" / "ofxnet"


def _sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode())
        h.update(b"\0")
    return h.hexdigest()[:16]


def _parse(v):
    return {"true": True, "false": False}.get(v.lower(), v)


def netlist(design, period, overrides=None, absolute=False, dry=False):
    src = qor_bench.prepare_src(design, period)
    top = qor_bench.CONFIG["designs"][design]["top"]
    xdc = src / "constraints.xdc"
    opts = defaults.options(overrides or {})
    plugins = PREFIX / defaults.CONFIG["plugins"]
    auto = defaults.auto_scripts(opts, xdc, plugins)
    script, fallback = auto["synth"] or "", auto["synth_fallback"]
    files = qor_bench.rtl_files(src)
    ys = Path(qor_bench.tool("yosys")).resolve()
    ysx = ys.parent.parent / "libexec" / "yosys"
    key = _sha(_sha((ysx if ysx.exists() else ys).read_bytes()), script, fallback, absolute,
               json.dumps({k: auto.get(k) for k in ("synth_timing", "synth_gate", "synth_select")}, sort_keys=True),
               *[f.name + _sha(f.read_bytes()) for f in files + sorted(src.glob("*.hex"))])
    out = OUT / design / key
    js = out / f"{top}.json"
    meta = out / "meta.json"
    if meta.exists() and json.loads(meta.read_text()).get("ok"):
        return js
    if dry:
        print(f"[dry] {design}: {out}")
        return js
    out.mkdir(parents=True, exist_ok=True)
    py = [sys.executable, str(ROOT / "flow" / "build_openxc7.py"), str(src), "--top", top, "--xdc", str(xdc),
          "--out", str(out), "--stop-after", "yosys", "--run"]
    rtl = (["--rtl-root", str(src)] if not absolute else []) + ["--rtl"] + [str(f) for f in files]

    def run(s):
        js.unlink(missing_ok=True)
        cmd = py + (["--synth", s] if s else []) + rtl
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not js.exists():
            sys.exit(f"{design}: yosys stage failed ({out / 'yosys.log'})\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    run(script)
    why = None
    if fallback is not None:
        first = out / f"{top}.first.json"
        js.replace(first)

        def run_m(s, mapping):
            run(s)
            dst = out / f"{top}.{mapping}.json"
            js.replace(dst)
            return dst
        chosen, _, mapping, why = defaults.auto_mapping(auto, defaults.netlist_info(first, top)["types"], top, first,
                                                        run_m)
        chosen.replace(js)
    meta.write_text(json.dumps({"ok": True, "design": design, "period": period, "options": opts, "absolute": absolute,
                                "script": script, "fallback": fallback, "why": why, "json": str(js)}, indent=1) + "\n")
    return js


class NetlistSet(dict):
    """place_bench.py netlist set: design -> JSON path relative to the repo, made by netlist()."""

    def __init__(self, period=None, default_period=5, overrides=None, absolute=False):
        super().__init__()
        self.period, self.default_period, self.overrides, self.absolute = period or {}, default_period, overrides, absolute

    def get(self, design, default=None):
        if design not in self:
            js = netlist(design, self.period.get(design, self.default_period), self.overrides, self.absolute)
            self[design] = str(Path(js).resolve().relative_to(ROOT))
        return self[design]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=defaults.SELECT_NOTE)
    ap.add_argument("design")
    ap.add_argument("--period", type=float, default=None)
    ap.add_argument("--set", action="append", default=[], help="[build] option key=value")
    ap.add_argument("--abs", action="store_true", help="absolute source paths, no --rtl-root (ofx of release 0046)")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    period = a.period or (4.0 if a.design == "hft_tick" else 5.0)
    ov = {k: _parse(v) for k, v in (s.split("=", 1) for s in a.set)}
    print(netlist(a.design, period, ov, a.abs, dry=not a.run))


if __name__ == "__main__":
    main()
