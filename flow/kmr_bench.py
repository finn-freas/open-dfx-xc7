"""Bench variants of the k-means replication mode (docs/wip/replication.md): cb_all2 on the "kmr" nextpnr build
(build/src/nextpnr-kmr) plus -o replicate=cc=0:kmr=1:... A thin wrapper so that flow/place_bench.py stays untouched:

  kmr_bench.py --designs rv_soc bram rv_big --variants cb2_kmg0 --seeds 1 --run     (place_bench.py arguments)
  kmr_bench.py exact rv_soc cb2_kmg0 1 --run                                        (exact_src.py arguments)
rv_mul uses the <variant>_dq names, as cb_all2_dq does. hft_tick (flow/hft_bench.py registers the design) runs at
4 ns:  kmr_bench.py --designs hft_tick --periods 4 --variants cb2_kmy4 --seeds 1 2 3 --run
       kmr_bench.py exact hft_tick cb2_kmy4 1 --period 4 --run
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_bench as pb

if "hft_tick" in sys.argv:
    import hft_bench

KM = "cc=0:kmr=1:verbose=1"
EXTRA = {
    "cb2_kmnoop": None,
    "cb2_kmg0": KM,
    "cb2_kmg1": KM + ":kmgate=1",
    "cb2_kmg3": KM + ":kmgate=3",
    "cb2_kmg3b": KM + ":kmgate=3",
    "cb2_kmg0r": KM + ":resa=1",
    "cb2_kmg1r": KM + ":kmgate=1:resa=1",
    "cb2_kmg3r": KM + ":kmgate=3:resa=1",
    "cb2_kmh0": KM + ":kmminfo=30:kmmincrit=10",
    "cb2_kmh3": KM + ":kmminfo=30:kmmincrit=10:kmgate=3",
    "cb2_kml0": KM + ":kmlut=1",
    "cb2_kml1": KM + ":kmlut=1:kmgate=1",
    "cb2_kml3": KM + ":kmlut=1:kmgate=3",
    "cb2_kmc3": KM + ":kmmincrit=1:kmgate=3",
    "cb2_kmo0": KM + ":kmminfo=12:kmmincrit=1",
    "cb2_kmo1": KM + ":kmminfo=12:kmmincrit=1:kmgate=1",
    "cb2_kmo3": KM + ":kmminfo=12:kmmincrit=1:kmgate=3",
    "cb2_kmo3r": KM + ":kmminfo=12:kmmincrit=1:kmgate=3:resa=1",
    "cb2_kmx3": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmgate=3",
    "cb2_kmy3": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300:kmgate=3",
    "cb2_kmy0": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300",
    "cb2_kmy1": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300:kmgate=1",
    "cb2_kmyl3": KM + ":kmminfo=2:kmmincrit=1:kmcrit=1:kmcwin=300:kmgate=3:kmlut=1",
    "cb2_kmn8": KM + ":kmgate=3:kmnets=8",
    "cb2_kmhn8": KM + ":kmminfo=12:kmmincrit=2:kmgate=3:kmnets=8",
}

pb.CONFIG["binaries"]["kmr"] = "build/nextpnr-build/kmr/nextpnr-himbaechel"
pb.CONFIG["max_nextpnr"] = 6
for k, extra in EXTRA.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "kmr"
        v["args"] = list(v["args"]) + (["-o", "replicate=" + extra] if extra else [])
        pb.CONFIG["variants"][k + dq] = v

EXTRA2 = {
    "cb2_kmy4": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300:kmgate=4",
    "cb2_kmyl4": KM + ":kmminfo=2:kmmincrit=1:kmcrit=1:kmcwin=300:kmgate=4:kmlut=1",
    "cb2_kmg4": KM + ":kmgate=4",
}
pb.CONFIG["binaries"]["kmr2"] = "build/nextpnr-build/kmr2/nextpnr-himbaechel"
for k, extra in EXTRA2.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "kmr2"
        v["args"] = list(v["args"]) + ["-o", "replicate=" + extra]
        pb.CONFIG["variants"][k + dq] = v

EXTRA3 = {
    "cb2_kmznoop": None,
    "cb2_kmz0": KM,
    "cb2_kmzy0": KM + ":kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300",
    "cb2_kmz4": EXTRA2["cb2_kmy4"],
    "cb2_kmzl4": EXTRA2["cb2_kmyl4"],
}
pb.CONFIG["binaries"]["kmr3"] = "build/nextpnr-build/kmr3/nextpnr-himbaechel"
for k, extra in EXTRA3.items():
    for dq in ("", "_dq"):
        v = dict(pb.CONFIG["variants"]["cb_all2" + dq])
        v["bin"] = "kmr3"
        v["args"] = list(v["args"]) + (["-o", "replicate=" + extra] if extra else [])
        pb.CONFIG["variants"][k + dq] = v

if __name__ == "__main__":
    if sys.argv[1:2] == ["exact"]:
        sys.argv.pop(1)
        import exact_src
        exact_src.main()
    else:
        pb.main()
