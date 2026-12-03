"""Bench variants of the synthesis-for-Fmax recipes (docs/wip/synthesis-depth.md): the cb_all2 placement stack on a
netlist of flow/synth_depth.py. A thin wrapper so that flow/place_bench.py stays untouched:

  sd_bench.py --designs rv_big --variants sd_dq --seeds 1 2 3 --run       (place_bench.py arguments)
  sd_bench.py exact rv_big sd_dq 1 --run                                  (exact_src.py arguments)
  sd_bench.py chain DESIGN RECIPE SEED [...]                              nextpnr + export, prints the exact names

Variant sd_<recipe> = cb_all2 arguments, netlist = synth_depth.netlist(design, recipe) (must have been synthesised:
`synth_depth.py synth --recipes <recipe> --run`). Extra netlist sets (post-processed netlists, e.g. the fanout pass)
are registered in build/qor/syndepth/netlists.json: {"<recipe>": {"<design>": "<path to json>"}}.
Vivado: SRC=$W/designs/exact RTE_OUT=$W/build/exact RTE_ROUTE_DUMP=0 RTE_ANY_SLOT=1 bash flow/rte_dump_vivado.sh --run NAME...
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb
import synth_depth as sd

EXTRA = sd.CONFIG["out"] / "netlists.json"


class Netlists(dict):
    """design -> netlist path of one recipe, looked up on first use (a lookup hashes the recipe's script and sources)."""

    def __init__(self, recipe, extra):
        super().__init__()
        self.recipe, self.extra = recipe, extra

    def get(self, design, default=None):
        if design not in self:
            js = None
            if design in self.extra.get(self.recipe, {}):
                js = Path(self.extra[self.recipe][design])
            elif self.recipe in sd.RECIPES and design in sd.CONFIG["designs"]:
                js = sd.netlist(design, self.recipe)
            self[design] = str(Path(js).resolve().relative_to(pb.ROOT)) if js and Path(js).exists() else None
        return self[design] or default


def install():
    extra = json.loads(EXTRA.read_text()) if EXTRA.exists() else {}
    pb.CONFIG["max_nextpnr"] = 6
    for r in list(sd.RECIPES) + list(extra):
        v = dict(pb.CONFIG["variants"]["cb_all2"])
        v["netlist"] = f"sd_{r}"
        pb.CONFIG["variants"][f"sd_{r}"] = v
        pb.CONFIG["netlists"][f"sd_{r}"] = Netlists(r, extra)
    pnr_one = pb.pnr_one

    def pnr_checked(design, period, vname, seed, dry):
        if vname.startswith("sd_") and not pb.CONFIG["netlists"][vname].get(design):
            sys.exit(f"{design} {vname}: no netlist (run synth_depth.py synth first); refusing to fall back to the default synthesis")
        return pnr_one(design, period, vname, seed, dry)

    pb.pnr_one = pnr_checked


install()

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    elif sys.argv[1:2] == ["chain"]:
        import subprocess
        args = sys.argv[2:]
        for i in range(0, len(args), 3):
            d, r, s = args[i], args[i + 1], args[i + 2]
            per = str(sd.CONFIG["designs"][d])
            me = str(Path(__file__).resolve())
            subprocess.run([sys.executable, me, "--designs", d, "--periods", per, "--variants", f"sd_{r}", "--seeds", s, "--run"], check=False)
            subprocess.run([sys.executable, me, "exact", d, f"sd_{r}", s, "--period", per, "--run"], check=False)
            print("NAME " + sd.exact_name(d, f"sd_{r}", int(s)), flush=True)
    else:
        pb.main()
