import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qor_xtime as qx

ROOT = qx.ROOT

CONFIG = {
    "gt_pad_pins": {"GTPTXP", "GTPTXN", "GTPRXP", "GTPRXN"},
    "synth": "synth_xilinx -flatten -abc9 -arch xc7 -top {top}",
}


def strip_gt_pad_buffers(mod):
    cells = mod["cells"]
    port_bits = {b for p in mod["ports"].values() for b in p["bits"]}
    removed = 0
    for gt in [c for c in cells.values() if c["type"] == "GTPE2_CHANNEL"]:
        for pin in CONFIG["gt_pad_pins"]:
            bits = gt["connections"].get(pin)
            if not bits:
                continue
            for name, c in list(cells.items()):
                if c["type"] == "OBUF" and c["connections"]["I"] == bits and c["connections"]["O"][0] in port_bits:
                    gt["connections"][pin] = c["connections"]["O"]
                elif c["type"] == "IBUF" and c["connections"]["O"] == bits and c["connections"]["I"][0] in port_bits:
                    gt["connections"][pin] = c["connections"]["I"]
                else:
                    continue
                del cells[name]
                removed += 1
    return removed


def main():
    ex, routed, out = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    clocks = [a.split("=") for a in sys.argv[4:]]
    src = ROOT / "examples" / ex
    out.mkdir(parents=True, exist_ok=True)
    js = out / "synth.json"
    ys = f"read_verilog -sv {src / 'src' / (ex + '.v')}; {CONFIG['synth'].format(top=ex)}; write_json {js}"
    subprocess.run([qx.tool("yosys"), "-q", "-p", ys], check=True)
    d = json.loads(js.read_text())
    mod = d["modules"][ex]
    ref = json.loads((src / "build" / "impl" / f"{ex}.json").read_text())["modules"][ex]["cells"]
    same = set(mod["cells"]) == set(ref)
    removed = strip_gt_pad_buffers(mod)
    js.write_text(json.dumps(d))
    edf = out / "netlist.edf"
    edf.unlink(missing_ok=True)
    qx.write_netlist(js, edf, False)
    rows, skipped = qx.placement(routed, set(mod["cells"]))
    (out / "place.txt").write_text("".join(f"{qx.tcl_quote(n)} {b}\n" for n, b in rows))
    xdc = (src / "constraints" / f"{ex}.xdc").read_text()
    xdc += "".join(f"create_clock -name {p.split('/')[-1].lower()} -period {t} [get_pins {p}]\n" for p, t in clocks)
    (out / "constraints.xdc").write_text(xdc)
    print(f"{ex}: cells {len(mod['cells'])} (same names as the build's netlist: {same}), GT pad buffers removed "
          f"{removed}, placement rows {len(rows)}, skipped {skipped}")


if __name__ == "__main__":
    main()
