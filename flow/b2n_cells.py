"""flow/b2n_time.sh gate part: every instance of the decoded design.v (fasm2bels) is in Vivado's design after
b2n_time.tcl's synth_design with the same type and the same INIT (cells_loaded.txt), and nothing else is.
usage: b2n_cells.py DESIGN_V CELLS_LOADED   (prints one summary line; exit 1 on any difference)"""
import re
import sys
from pathlib import Path

SKIP = {"module", "input", "output", "inout", "wire", "assign", "reg", "endmodule"}


def norm_init(s):
    s = s.strip().replace("_", "")
    m = re.match(r"(\d+)'[hH]([0-9a-fA-F]+)$", s)
    if m:
        return int(m.group(2), 16)
    m = re.match(r"(\d+)'[bB]([01]+)$", s)
    if m:
        return int(m.group(2), 2)
    if s.isdigit():
        return int(s)
    return s


def main():
    text = Path(sys.argv[1]).read_text()
    inst = {}
    for m in re.finditer(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*(#\((.*?)\))?\s*(\\\S+|[A-Za-z_][\w$]*)\s*\(", text, re.M | re.S):
        typ, params, name = m.group(1), m.group(3) or "", m.group(4)
        if typ in SKIP:
            continue
        init = re.search(r"\.INIT\(([^)]*)\)", params)
        inst[name.lstrip("\\")] = (typ, init.group(1).strip() if init else "")
    viv = {}
    for l in open(sys.argv[2]):
        p = l.rstrip("\r\n").split("\t")
        if len(p) >= 2:
            viv[p[0].lstrip("\\").strip("{}")] = (p[1], p[2] if len(p) > 2 else "")
    missing = [n for n in inst if n not in viv]
    consts = [n for n in viv if n not in inst and viv[n][0] in ("GND", "VCC")]
    extra = [n for n in viv if n not in inst and n not in consts]
    typ_diff = [n for n in inst if n in viv and inst[n][0] != viv[n][0]]
    init_diff = [n for n in inst if n in viv and inst[n][1] and norm_init(inst[n][1]) != norm_init(viv[n][1])]
    by = {}
    for t, _ in inst.values():
        by[t] = by.get(t, 0) + 1
    bad = len(missing) + len(extra) + len(typ_diff) + len(init_diff)
    print(f"cells {'SAME' if bad == 0 else 'DIFFER'}: design.v {len(inst)} instances "
          f"({' '.join(f'{k}={v}' for k, v in sorted(by.items()))}), linked {len(viv) - len(consts)} (+{len(consts)} GND/VCC "
          f"constant drivers); missing {len(missing)} "
          f"extra {len(extra)} type {len(typ_diff)} INIT {len(init_diff)} of {sum(1 for v in inst.values() if v[1])}")
    for x in (missing[:3] + extra[:3] + typ_diff[:3] + init_diff[:3]):
        print("  ", x, inst.get(x), viv.get(x))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
