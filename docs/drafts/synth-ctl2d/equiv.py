"""Function check of a ctl2d netlist against its base netlist (strict checker, flow/synth_timing_equiv.py).

  python3 build/syn3/equiv.py GOLD.json GATE.json OUT [--negctl]

The prototype changes flip-flop types where it moves a set / reset or enable into D (FDSE -> FDRE with the FDSE's
power-up value as INIT). check_regcorr needs the same register cells by name, type and parameters, so the gold side
is normalized first: every gold flip-flop whose same-name gate cell is an FDRE with R = 0 and CE = 1 while the gold
one is an FDSE / FDRE with live S / R / CE gets its UNISIM next-state function spelled out as a LUT4 in front of D
(FDSE: S ? 1 : CE ? D : Q; FDRE: R ? 0 : CE ? D : Q; no pin inversions allowed), INIT = the gold power-up value.
--negctl: the LUT4 leaves out the set / reset term (must NOT prove).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "flow"))
import synth_timing_equiv as ste


def top(d):
    return max(d["modules"].values(), key=lambda m: len(m.get("cells", {})))


def const(b):
    return not isinstance(b, int)


def lut4_init(f):
    return "".join(str(f(i & 1, (i >> 1) & 1, (i >> 2) & 1, (i >> 3) & 1)) for i in range(15, -1, -1))


def normalize(gold, gate, out, negctl=False):
    g = json.loads(Path(gold).read_text())
    h = json.loads(Path(gate).read_text())
    mg, mh = top(g), top(h)
    nxt = 1 + max(b for m in (mg,) for n in m["netnames"].values() for b in n["bits"] if isinstance(b, int))
    changed = []
    for name, c in list(mg["cells"].items()):
        t = c["type"]
        o = mh["cells"].get(name)
        if not o or t not in ("FDSE", "FDRE") or o["type"] != "FDRE":
            continue
        oc, gc = o["connections"], c["connections"]
        if not (oc.get("R") == ["0"] and oc.get("CE") == ["1"]):
            continue
        if all(const(b) for p in ("S", "R", "CE") for b in gc.get(p, [])) and t == "FDRE":
            continue
        p = c.get("parameters", {})
        assert not any(int(str(v), 2) if set(str(v)) <= set("01") else 1 for k, v in p.items() if k.startswith("IS_")), (name, p)
        cc = c["connections"]
        sr = cc["S"] if t == "FDSE" else cc["R"]
        val = 1 if t == "FDSE" else 0
        init = str(p.get("INIT", "x"))[-1:]
        init = init if init in "01" else str(val)
        if negctl:
            f = lambda s, ce, d, q: d if ce else q
        else:
            f = lambda s, ce, d, q, v=val: v if s else (d if ce else q)
        dn = nxt
        nxt += 1
        mg["cells"][name + "$syn3_ns"] = {
            "hide_name": 1, "type": "LUT4", "parameters": {"INIT": lut4_init(f)}, "attributes": {},
            "port_directions": {"I0": "input", "I1": "input", "I2": "input", "I3": "input", "O": "output"},
            "connections": {"I0": sr, "I1": cc["CE"], "I2": cc["D"], "I3": cc["Q"], "O": [dn]}}
        mg["cells"][name] = {**c, "type": "FDRE", "parameters": {"INIT": init},
                             "port_directions": {"C": "input", "CE": "input", "D": "input", "R": "input", "Q": "output"},
                             "connections": {"C": cc["C"], "CE": ["1"], "D": [dn], "R": ["0"], "Q": cc["Q"]}}
        mg["netnames"][f"$syn3_ns_{name}"] = {"hide_name": 1, "bits": [dn], "attributes": {}}
        changed.append((name, t, init))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    gn = out / "gold_norm.json"
    gn.write_text(json.dumps(g))
    return gn, changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gold")
    ap.add_argument("gate")
    ap.add_argument("out")
    ap.add_argument("--negctl", action="store_true")
    a = ap.parse_args()
    gn, ch = normalize(a.gold, a.gate, a.out, a.negctl)
    print(f"normalized {len(ch)} gold flip-flops: {ch[:8]}")
    r = ste.check_regcorr(a.out, gn, a.gate)
    r["normalized"] = ch
    r["checker_sha"] = ste.sha(Path(ste.__file__).read_bytes()) if hasattr(ste, "sha") else None
    (Path(a.out) / "result.json").write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps({k: r.get(k) for k in ("proven", "failed", "not_applicable", "inconclusive", "registers", "cut_diff",
                                            "x_tied_zero", "undecided", "log")}))


if __name__ == "__main__":
    main()
