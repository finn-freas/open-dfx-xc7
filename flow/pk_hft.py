"""The packing agent's variants (flow/pk_bench.py) on the hft_tick benchmark (flow/hft_bench.py); same command lines
as hft_bench.py:

  pk_hft.py --designs hft_tick --periods 4 --variants pk_psx10 --seeds 1 2 3 --run
  pk_hft.py exact hft_tick pk_psx10 1 --period 4 --run
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hft_bench
import pk_bench
import place_bench as pb

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "exact":
        import exact_src
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        exact_src.main()
    else:
        pb.main()
