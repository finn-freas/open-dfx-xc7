"""Vivado timer on the exact import of the open-flow placements of the synthesis-area recipes (flow/qor_suite.py
vivado --modes placed), restricted to Vivado slot 1 (vivado.lock): slots 2 and 3 stay with the placement agents.

  synth_area_exact.py --variants base c_unit --designs rv_big axi_xbar serv [--seeds 1 2 3] [--run]

Open runs must exist (qor_suite.py open --variant sa_<recipe> --synth <script>); results are read by
`flow/synth_area.py suite`. Runs whose result exists are skipped by the Tcl script's own check."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qor_suite

SLOT1 = """source {helper}
vivado_acquire() {{
  while true; do
    a=$(win_avail_mb)
    if {{ [ -z "$a" ] || [ "$a" -ge 1500 ]; }} && _viv_mkdir vivado.lock; then VIV_HELD=vivado.lock; break; fi
    sleep 10
  done
  trap '_viv_rmdir "$VIV_HELD"' EXIT
}}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", default=["base", "c_unit"])
    ap.add_argument("--designs", nargs="+", default=["rv_big", "axi_xbar", "serv"])
    ap.add_argument("--seeds", nargs="+", default=["1", "2", "3"])
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    helper = qor_suite.ROOT / "build" / "qor" / "synarea" / "slot1_only.sh"
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.write_text(SLOT1.format(helper=qor_suite.CONFIG["slot_helper"]))
    qor_suite.CONFIG["slot_helper"] = helper
    for d in a.designs:
        for v in a.variants:
            sys.argv = ["qor_suite.py", "vivado", d, "--no-sweep", "--seeds", *a.seeds, "--variant", f"sa_{v}",
                        *(["--run"] if a.run else []), "--modes", "placed"]
            print(f"== {d} sa_{v}", flush=True)
            qor_suite.main()


if __name__ == "__main__":
    main()
