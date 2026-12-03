"""Timer accuracy: apply a correction model (flow/tmr_fit.py JSON) to nextpnr's own arcs, pip by pip and clamped at
zero exactly as the chipdb generator would (--route-timing adds, --lut-pin-delay, --cell-timing), so that a candidate
calibration can be judged on identical routes before a chipdb is generated.

Model JSON:
  classes  [[name, regex on a tile pip's destination wire], ...]   first match wins
  add      {class: ps added to every pip of the class}
  pin      {"A1".."A6": ps added to the LUT permutation pip of that physical pin}
  cell     {"lut_o6": ps, "lut_o5": ps, "ff_ce_setup": ps, "ff_sr_setup": ps, "ff_d_setup": ps, "ff_ck_q": ps,
            "site_carry": ps for the whole COUT -> CIN hop, "margin": ps added per routed arc,
            "uncertainty": ps of clock uncertainty on every setup check}   (absent = unchanged)"""
import re
from functools import lru_cache

LUTPIN = re.compile(r"^CLB[LM]{2}_(?:L|LL|M)_[A-D]([1-6])$")
LUTIN = re.compile(r"^A[1-6]$")


def callbacks(model, design):
    cre = [(n, re.compile(p)) for n, p in model.get("classes", [])]
    add = model.get("add", {})
    pin = model.get("pin", {})
    cell = model.get("cell", {})
    margin = cell.get("margin", 0)
    unc = cell.get("uncertainty", 0)
    rc = 1.0 + add.get("rc", 0.0)
    tap = {k: v for k, v in add.items() if k.startswith("tap_")}

    @lru_cache(maxsize=None)
    def cls(dst):
        for n, r in cre:
            if r.match(dst):
                return n
        return None

    def net_delay(k, a):
        if a.ovr:
            return a.total
        if a.site_only:
            if k[1] == "CIN" and "site_carry" in cell:
                return cell["site_carry"]
            return a.total
        t = 0.0
        dsts = [name.split("/", 1)[1].partition("/")[0] for name, _, _ in a.pips]
        for i, ((name, intr, tot), br) in enumerate(zip(a.pips, a.branch)):
            dst, _, src = name.split("/", 1)[1].partition("/")
            if "." in dst or "." in src:
                m = LUTPIN.match(src) if a.phys else None
                t += (tot - intr) * rc + (max(0.0, intr + pin.get(a.phys, 0.0)) if m else intr)
                continue
            c = cls(dst)
            t += (tot - intr) * rc + max(0.0, intr + add.get(c, 0.0))
            if br and tap:
                up = cls(dsts[i + 1]) if i + 1 < len(dsts) and "." not in dsts[i + 1] else None
                t += br * tap.get("tap_" + (up or "x"), 0.0)
        return t + margin

    def cell_delay(inst, a, b, d):
        if LUTIN.match(a):
            if b == "O6" and "lut_o6" in cell:
                return cell["lut_o6"]
            if b == "O5" and "lut_o5" in cell:
                return cell["lut_o5"]
        return d

    def launch_delay(inst, b, d, clk):
        if b == "Q" and clk == "CK" and "ff_ck_q" in cell:
            return cell["ff_ck_q"]
        return d

    def setup_delay(inst, port, d):
        key = {"CE": "ff_ce_setup", "SR": "ff_sr_setup", "D": "ff_d_setup"}.get(port)
        if key and key in cell and (inst, "CK", "Q") in design.iopath:
            return cell[key] + unc
        return d + unc

    return net_delay, cell_delay, launch_delay, setup_delay
