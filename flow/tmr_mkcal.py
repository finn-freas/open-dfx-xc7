"""Timer accuracy: turn a fitted correction model (flow/tmr_fit.py + cell values) into the chipdb generator's inputs,
on top of the release inputs install/patches/chipdb/{route-timing,cell-timing,lut-pin-delay}-<dev>.* (read only):

  tmr_mkcal.py MODEL.json OUTDIR [--dev xc7a50t] [--guard PS]

  OUTDIR/route-timing-<dev>.json   classes of the model; pip_add = release add + fitted add (+ guard on the classes
                                   every routed arc ends in: imux, byp, ctrl)
  OUTDIR/lut-pin-delay-<dev>.txt   release table + fitted add per physical pin
  OUTDIR/cell-timing-<dev>.json    release values with the LUT, CE / SR setup and SITE_CARRY values of the model"""
import argparse, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REL = ROOT / "install/patches/chipdb"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--dev", default="xc7a50t")
    ap.add_argument("--guard", type=int, default=15)
    a = ap.parse_args()
    m = json.loads(Path(a.model).read_text())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rt = json.loads((REL / f"route-timing-{a.dev}.json").read_text())
    old = {k: v[1] for k, v in rt["pip_add"].items()}
    add = {}
    for name, _ in m["classes"]:
        d = m["add"].get(name)
        if d is None and name not in old:
            continue
        v = old.get(name, 0) + (d or 0.0) + (a.guard if name in ("imux", "byp", "ctrl") else 0)
        add[name] = [0, int(round(v))]
    new_rt = {"classes": [c for c in m["classes"] if c[0] in add], "pip_add": add,
              "note": f"fitted by flow/tmr_fit.py on {', '.join(m.get('train', []))}; release adds {old}; "
                      f"guard {a.guard} ps on imux / byp / ctrl (one per routed arc); the release class clb_site_out "
                      f"(-56 ps, clamped to 0 on every pip it matched but the LUT route-through pips) is dropped"}
    (out / f"route-timing-{a.dev}.json").write_text(json.dumps(new_rt, indent=1) + chr(10))
    pd = [int(x) for x in (REL / f"lut-pin-delay-{a.dev}.txt").read_text().replace(" ", "").strip().split(",")]
    npd = [int(round(pd[i] + m["pin"].get(f"A{i + 1}", 0.0))) for i in range(6)]
    (out / f"lut-pin-delay-{a.dev}.txt").write_text(",".join(str(x) for x in npd) + chr(10))
    ct = json.loads((REL / f"cell-timing-{a.dev}.json").read_text())
    c = m.get("cell", {})
    for i in range(1, 7):
        if "lut_o6" in c:
            ct["lut"][f"A{i}_O6"] = [min(ct["lut"][f"A{i}_O6"][0], c["lut_o6"]), c["lut_o6"]]
        if "lut_o5" in c and i <= 5:
            ct["lut"][f"A{i}_O5"] = [min(ct["lut"][f"A{i}_O5"][0], c["lut_o5"]), c["lut_o5"]]
    if "ff_ce_setup" in c:
        ct["ff"]["CE_setup"] = [min(ct["ff"]["CE_setup"][0], c["ff_ce_setup"]), c["ff_ce_setup"]]
    if "ff_sr_setup" in c:
        ct["ff"]["SR_setup"] = [100, c["ff_sr_setup"]]
    if "site_carry" in c:
        ct.setdefault("site_pips", {})["SITE_CARRY"] = [c["site_carry"], c["site_carry"]]
    (out / f"cell-timing-{a.dev}.json").write_text(json.dumps(ct, indent=1) + chr(10))
    print("route adds:", {k: v[1] for k, v in add.items()})
    print("lut pin delay:", pd, "->", npd)
    print("cell:", {k: ct["lut"][k] for k in ("A1_O6", "A1_O5")}, ct["ff"], ct.get("site_pips"))


main()
