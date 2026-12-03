import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ofx import ip_gt

CONFIG = {
    "yosys": ROOT / "toolchain" / "oss-cad-suite" / "bin" / "yosys",
    "designs": {
        "gtp_lbm": {"spec": dict(line_rate=2.5, refclk=125.0, encoding="8b10b"),
                    "chosen": ["PLL0_FBDIV", "PLL0_FBDIV_45", "PLL0_REFCLK_DIV", "TXOUT_DIV", "RXOUT_DIV",
                               "TX_DATA_WIDTH", "RX_DATA_WIDTH", "TX_CLK25_DIV", "RX_CLK25_DIV"]},
        "gtp_1000x": {"spec": dict(line_rate=1.25, refclk=125.0, encoding="8b10b", clk_cor="K28.5,D16.2",
                                   cc_min_lat=8, cc_max_lat=10), "chosen": None, "inputs": ["CLK_COR_MIN_LAT", "CLK_COR_MAX_LAT"]},
        "gtp_1000x_ll": {"spec": dict(line_rate=1.25, refclk=125.0, encoding="raw20", tx_buffer=False,
                                      rx_buffer=False), "chosen": None},
    },
    "port_checks": ("TXOUTCLKSEL", "RXOUTCLKSEL", "TX8B10BEN", "RX8B10BEN"),
}


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "lowlat" / "ipgt"
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    for name, cfg in CONFIG["designs"].items():
        text = (ROOT / "examples" / name / "src" / f"{name}.v").read_text()
        have = {**ip_gt.instance_params(text, "GTPE2_COMMON"), **ip_gt.instance_params(text, "GTPE2_CHANNEL")}
        res = ip_gt.solve(**cfg["spec"])
        want = {**res["common"], **res["channel"]}
        chosen = cfg["chosen"] or sorted(have)
        inputs = set(cfg.get("inputs", []))
        equal, differ, extra_design, at_default = [], [], [], []
        for k in sorted(set(chosen) | set(want)):
            if k in chosen and k in want and k in have:
                (equal if ip_gt.same(have[k], want[k]) else differ).append(k)
            elif k in chosen and k not in want:
                extra_design.append(k)
            elif k in want:
                d = have.get(k)
                if d is None or not ip_gt.same(d, want[k]):
                    at_default.append((k, d, want[k]))
        ports = []
        for p in CONFIG["port_checks"]:
            m = ip_gt.re.search(r"\." + p + r"\(([^)]*)\)", text)
            if m and not ip_gt.same(m.group(1), res["ports"][p]):
                ports.append((p, m.group(1), res["ports"][p]))
        derived = [k for k in equal if k not in inputs]
        print(f"{name}: chosen attributes {len(chosen)}: equal {len(equal)} ({len(derived)} derived, "
              f"{len(equal) - len(derived)} given as input), differ {len(differ)}, not produced by the calculator "
              f"{len(extra_design)}; port selects that differ {len(ports)}")
        for k in differ:
            print(f"    DIFFER {k}: design {have[k]}  calculator {want[k]}")
        for k in extra_design:
            print(f"    NOT PRODUCED {k} = {have[k]}")
        for p, a, b in ports:
            print(f"    PORT {p}: design {a}  calculator {b}")
        for k, d, w in at_default:
            print(f"    design at default, calculator derives: {k} = {w}" + (f" (design writes {d})" if d else ""))
        bad += len(differ) + len(extra_design) + len(ports)
        v = out / f"{name}_ipgt.v"
        v.write_text(ip_gt.verilog(f"{name}_ipgt", res))
        r = subprocess.run([str(CONFIG["yosys"]), "-q", "-p",
                            f"read_verilog {v}; synth_xilinx -flatten -arch xc7 -top {name}_ipgt; check -assert"],
                           capture_output=True, text=True)
        print(f"    wrapper {v.relative_to(ROOT)}: yosys synth_xilinx rc {r.returncode}"
              + ("" if r.returncode == 0 else "\n" + (r.stdout + r.stderr)[-600:]))
        bad += r.returncode != 0
    print("RESULT " + ("PASS" if bad == 0 else f"FAIL ({bad})"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
