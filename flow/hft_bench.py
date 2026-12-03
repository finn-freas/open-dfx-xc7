"""The hft_tick benchmark (designs/hft/hft_tick: market-data parser -> top of book -> decision / risk -> order
encoder, tick-to-trade 2 clock cycles) registered for flow/place_bench.py and flow/exact_src.py, so that those two
files stay untouched. Same command lines:

  hft_bench.py --designs hft_tick --periods 4 --variants cb_all2 --seeds 1 2 3 --run      (place_bench.py)
  hft_bench.py exact hft_tick cb_all2 1 --period 4 --run                                  (exact_src.py)
  hft_bench.py vref hft_tick cb_all2 1 --period 4      Vivado places the netlist of that exact source itself
  hft_bench.py table --period 4 --variants cb_all2 --seeds 1 2 3                          Fmax + latency ns
  hft_bench.py --designs hft_tick --periods 4 --variants cb2_hot_t cb2_hot_l --seeds 1 --run
      per-path constraint check: cb_all2 plus one set_max_delay on a group of paths ("xdc_variants" below, tight and
      loose); `hft_bench.py maxdelay --period 4 --variants ... --seeds ...` prints nextpnr's lines for the group

Vivado (after exact / vref):
  SRC=$W/designs/exact RTE_OUT=$W/build/exact RTE_ROUTE_DUMP=0 RTE_ANY_SLOT=1 bash flow/rte_dump_vivado.sh --run NAME...
"""
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb
import exact_mode
import qor_bench

CONFIG = {
    "designs": {
        "hft_tick": {"src": "designs/hft/hft_tick", "top": "hft_tick"},
    },
    "cycles": {"hft_tick": 2},
    "max_nextpnr": 6,
    "xdc_base": "cb_all2",
    "xdc_variants": {
        "cb2_hot_t": "set_max_delay 3.000 -from [get_cells {*u_core/price_reg[*]}]\n",
        "cb2_hot_m": "set_max_delay 8.000 -from [get_cells {*u_core/price_reg[*]}]\n",
        "cb2_hot_l": "set_max_delay 20.000 -from [get_cells {*u_core/price_reg[*]}]\n",
        "cb2_crc_t": "set_max_delay 1.500 -from [get_cells {*u_core/crc_reg[*]}]\n",
        "cb2_crc_l": "set_max_delay 20.000 -from [get_cells {*u_core/crc_reg[*]}]\n",
    },
    "win": Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado"),
}


def install():
    qor_bench.CONFIG["designs"].update(CONFIG["designs"])
    pb.CONFIG["max_nextpnr"] = CONFIG["max_nextpnr"]
    for name in CONFIG["xdc_variants"]:
        pb.CONFIG["variants"][name] = dict(pb.CONFIG["variants"][CONFIG["xdc_base"]])
    register = pb.register

    def register_with_xdc(name):
        register(name)
        if name in CONFIG["xdc_variants"]:
            qor_bench.CONFIG["variants"][name]["xdc_extra"] = CONFIG["xdc_variants"][name]

    pb.register = register_with_xdc


def maxdelay(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--designs", nargs="+", default=list(CONFIG["designs"]))
    ap.add_argument("--period", type=float, default=5)
    ap.add_argument("--variants", nargs="+", default=list(CONFIG["xdc_variants"]))
    ap.add_argument("--seeds", nargs="+", type=int, default=[1])
    a = ap.parse_args(argv)
    for d in a.designs:
        for v in a.variants:
            for s in a.seeds:
                log = pb.run_dir(d, a.period, v, s) / "nextpnr.log"
                if not log.exists():
                    continue
                txt = log.read_text(errors="replace")
                fm = re.findall(r"Max frequency for clock[^:]*: ([0-9.]+) MHz", txt)
                md = re.findall(r"Max delay for (set_max_delay[^:]*): ([0-9.]+) ns \((\w+) at requirement ([0-9.]+) ns", txt)
                print(f"{d} {v} s{s}: clock Fmax {fm[-1] if fm else '-'} MHz (lines: {len(fm)}); "
                      + ("; ".join(f"{m[0]} {m[1]} ns {m[2]} at {m[3]}" for m in md[-2:]) or "no Max delay line"))


def exact_name(design, period, variant, seed):
    return f"{design}_{qor_bench.ptag(period)}_{variant}_s{seed}_exact"


def vref_name(design, period):
    return f"{design}_{qor_bench.ptag(period)}_vref_exact"


def vref(argv):
    design, variant, seed = argv[0], argv[1], int(argv[2])
    period = float(argv[argv.index("--period") + 1]) if "--period" in argv else 5
    e = CONFIG["win"] / "designs" / "exact"
    src, dst = e / exact_name(design, period, variant, seed), e / vref_name(design, period)
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("netlist.edf", "constraints.xdc", "top.txt"):
        shutil.copyfile(src / f, dst / f)
    (dst / "mode.txt").write_text("vref\n")
    print(dst.name)


def vivado(name, period):
    d = CONFIG["win"] / "build" / "exact" / name
    exact_mode.seen(d)
    if not (d / "status.txt").exists() or not (d / "slack.txt").exists():
        return None
    m = re.search(r"WNS\(ns\).*?\n[- ]+\n\s*(-?[0-9.]+)", (d / "timing.rpt").read_text(errors="replace"))
    return {"wns": float(m.group(1)), "fmax": 1000.0 / (period - float(m.group(1)))} if m else None


def table(argv):
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--designs", nargs="+", default=list(CONFIG["designs"]))
    ap.add_argument("--period", type=float, default=5)
    ap.add_argument("--variants", nargs="+", default=["cb_all2"])
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    a = ap.parse_args(argv)
    print("| design | run | nextpnr timer MHz | Vivado timer MHz | WNS ns | latency ns (pipeline cycles x period) | share of Vivado |")
    print("|---|---|---|---|---|---|---|")
    for d in a.designs:
        n = CONFIG["cycles"][d]
        ref = vivado(vref_name(d, a.period), a.period)
        rows = []
        for v in a.variants:
            for s in a.seeds:
                st = pb.run_dir(d, a.period, v, s) / "status.json"
                npr = json.loads(st.read_text()).get("result", {}).get("fmax") if st.exists() else None
                rows.append((f"{v} s{s}, exact import", npr, vivado(exact_name(d, a.period, v, s), a.period)))
        rows.append(("Vivado places the same netlist (vref)", None, ref))
        for label, npr, x in rows:
            f = lambda y, nd=2: "-" if y is None else f"{y:.{nd}f}"
            print(f"| {d} | {label} | {f(npr)} | {f(x and x['fmax'])} | {f(x and x['wns'], 3)} | "
                  f"{f(x and n * 1000.0 / x['fmax'])} | {f(x and ref and 100 * x['fmax'] / ref['fmax'], 1)}{' %' if x and ref else ''} |")


install()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "exact":
        import exact_src
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        exact_src.main()
    elif len(sys.argv) > 1 and sys.argv[1] == "vref":
        vref(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "maxdelay":
        maxdelay(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "table":
        table(sys.argv[2:])
    else:
        pb.main()
