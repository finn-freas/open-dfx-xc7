"""ofx debug: ILA / MARK_DEBUG equivalent.

insert   Synthesize the user design with yosys (synth_xilinx -flatten, no I/O or clock buffers), keeping the
         nets marked for debug (RTL `(* mark_debug = "true" *)`, XDC `set_property MARK_DEBUG true [get_nets ..]`,
         Vivado `connect_debug_port .../probeN`, or `[debug] probes`), expose those nets as ports of the
         synthesized netlist, and wrap it with a LiteScope analyzer core whose host bridge is JTAGBone on a
         BSCANE2 (USER1 by default; no UART pins) or UARTBone. `ofx build` then builds the wrapper.
capture  Host side: arm a trigger, wait, upload the samples and write a VCD. Transports:
           sim   the full design (synthesized netlist + core + BSCANE2) in iverilog with open models only: Yosys's
                 7-series cell models (share/yosys/xilinx/cells_sim.v) and ofx's own models (ofx/sim/*.v: TAP +
                 BSCANE2, block RAM, clock buffers, IDDR / ODDR, differential I/O, MMCM / PLL); every clock
                 input port is driven at its constraint period; this tool drives TCK/TMS/TDI through the TAP
                 exactly as a cable would
           jtag  a running `litex_server --jtag` (openocd jtagstream) on the board (not tested on hardware)
           uart  UARTBone on a serial port (not tested on hardware)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import FLOW, ROOT

sys.path.insert(0, str(FLOW))

LX = ROOT / "toolchain" / "litex"
OSS = ROOT / "toolchain" / "oss-cad-suite"
CONFIG = {
    "yosys": OSS / "bin" / "yosys",
    "iverilog": OSS / "bin" / "iverilog",
    "vvp": OSS / "bin" / "vvp",
    "litex_python": LX / "venv" / "bin" / "python3",
    "litex_src": [],
    "core_gen": FLOW / "scope_core_gen.py",
    "cells_sim": OSS / "share" / "yosys" / "xilinx" / "cells_sim.v",
    "sim_models": ROOT / "ofx" / "sim",
    "tap_module": "ofx_jtag_tap",
    "out": "debug",
    "depth": 1024,
    "bridge": "jtag",
    "jtag_chain": 1,
    "user_ir": {1: 0x02, 2: 0x03, 3: 0x22, 4: 0x23},
    "ir_len": 6,
    "tck_ns": 20,
    "stream_word_bits": 11,
    "poll_words": 16,
    "trigger_latency": 2,
    "vivado_suffix": re.compile(r"(_IBUF_BUFG|_IBUF|_BUFG|_OBUF|_reg)$"),
}


class DebugError(Exception):
    pass


def vivado_to_rtl(net):
    base = re.sub(r"\[[^\]]*\]$", "", net.strip("{}"))
    return CONFIG["vivado_suffix"].sub("", base).replace("/", ".")


def nets_in(text):
    m = re.search(r"get_nets\s+(?:\[list\s+)?(.*?)\]+\s*$", text)
    if not m:
        return []
    return [t.strip("{}") for t in re.findall(r"\{[^}]*\}|\S+", m[1]) if t.strip("{}")]


def xdc_marks(files):
    marked, clk, depth = [], None, None
    for f in files:
        for ln in Path(f).read_text().splitlines():
            s = ln.split("#")[0].strip()
            if re.match(r"set_property\s+MARK_DEBUG\s+(true|1)\b", s, re.I):
                marked += nets_in(s)
            elif re.match(r"connect_debug_port\s+\S+/clk\b", s):
                clk = (nets_in(s) or [None])[0]
            elif re.match(r"connect_debug_port\s+\S+/probe\d+\b", s):
                marked += nets_in(s)
            elif m := re.match(r"set_property\s+C_DATA_DEPTH\s+(\d+)", s):
                depth = int(m[1])
    return [vivado_to_rtl(n) for n in marked], (vivado_to_rtl(clk) if clk else None), depth


def clock_ports(files):
    out = []
    for f in files:
        for m in re.finditer(r"create_clock\b[^\n]*-period\s+([\d.]+)[^\n]*get_ports\s+\{?(\w+)", Path(f).read_text()):
            out.append((m[2], float(m[1])))
    return out


def spec(proj, sources, xdc_files):
    d = proj.raw.get("debug", {})
    marks, xclk, xdepth = xdc_marks(xdc_files)
    probes = list(dict.fromkeys(list(d.get("probes", [])) + marks))
    clocks = clock_ports(xdc_files) + [(k, v) for k, v in proj.clocks.items()]
    clk = d.get("clock") or xclk or (clocks[0][0] if clocks else None)
    if not clk:
        raise DebugError("[debug] needs clock (no create_clock / [clocks] found)")
    period = dict(clocks).get(clk, d.get("period_ns", 10.0))
    bridge = d.get("bridge", CONFIG["bridge"])
    if bridge not in ("jtag", "uart"):
        raise DebugError(f"[debug] bridge must be jtag or uart, not {bridge!r}")
    return {"probes": probes, "rtl_marks": bool(d.get("rtl_marks", True)), "clk": clk, "period_ns": period,
            "depth": int(d.get("depth", xdepth or CONFIG["depth"])), "bridge": bridge,
            "clocks": [[k, v] for k, v in clocks],
            "jtag_chain": int(d.get("jtag_chain", CONFIG["jtag_chain"])), "uart_pins": d.get("uart_pins", {})}


def run(cmd, log, env=None, cwd=None):
    with open(log, "w") as f:
        r = subprocess.run([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT, env=env, cwd=cwd)
    if r.returncode:
        raise DebugError(f"failed, see {log}: {' '.join(map(str, cmd))}")


def synth_inner(sources, top, sp, out):
    """yosys: synthesize, keep + expose the debug nets. Returns ({port: (dir, width)}, [(probe, width)])."""
    rd = " ".join(str(s) for s in sources)
    keep = " ".join(f"w:{n}" for n in sp["probes"])
    script = [f"read_verilog -sv {rd}", f"hierarchy -top {top}", "proc"]
    if sp["rtl_marks"]:
        script.append("setattr -set keep 1 a:mark_debug=true a:mark_debug=TRUE a:MARK_DEBUG=true a:MARK_DEBUG=TRUE")
    script += ["flatten"]
    if keep:
        script.append(f"setattr -set keep 1 {keep}")
    script += [f"synth_xilinx -flatten -abc9 -arch xc7 -noiopad -noclkbuf -top {top}",
               f"tee -o {out / 'inner_marked.txt'} select -list a:keep w:* %i",
               f"write_json {out / 'inner_pre.json'}"]
    (out / "inner_pre.ys").write_text("\n".join(script) + "\n")
    run([CONFIG["yosys"], "-q", "-s", out / "inner_pre.ys"], out / "inner_pre.log")
    mod = json.loads((out / "inner_pre.json").read_text())["modules"][top]
    names = mod["netnames"]
    want = list(sp["probes"])
    if sp["rtl_marks"]:
        for n, v in names.items():
            a = {k.lower(): str(x).lower() for k, x in v.get("attributes", {}).items()}
            if a.get("mark_debug") in ("true", "1", "00000000000000000000000000000001") and n not in want:
                want.append(n)
    missing = [n for n in want if n not in names]
    if missing:
        raise DebugError(f"debug nets not in the synthesized netlist: {missing} (known: {sorted(names)[:20]} ...)")
    if not want:
        raise DebugError("no debug nets: mark nets MARK_DEBUG (XDC or RTL) or list [debug] probes")
    ports = {n: (p["direction"], len(p["bits"])) for n, p in mod["ports"].items()}
    clk = sp["clk"]
    sel = " ".join(f"w:{_esc(n)}" for n in want + ([clk] if clk not in ports else []))
    s2 = [f"read_json {out / 'inner_pre.json'}", f"select -assert-min 1 {sel}", f"expose {sel}",
          f"rename {top} {top}_dbg_inner", f"write_verilog -noattr {out / 'inner.v'}", f"write_json {out / 'inner.json'}"]
    (out / "inner_expose.ys").write_text("\n".join(s2) + "\n")
    run([CONFIG["yosys"], "-q", "-s", out / "inner_expose.ys"], out / "inner_expose.log")
    m2 = json.loads((out / "inner.json").read_text())["modules"][f"{top}_dbg_inner"]["ports"]
    probes = [(n, len(m2[n]["bits"])) for n in want]
    return ports, probes


def _esc(n):
    return n.replace("[", "\\[").replace("]", "\\]")


def vid(n):
    return n if re.fullmatch(r"[A-Za-z_]\w*", n) else f"\\{n} "


def flat(n):
    return "dbg_" + re.sub(r"\W", "_", n)


def wrapper(top, ports, probes, clk, bridge):
    io = [f"    {d} wire{f' [{w - 1}:0]' if w > 1 else ''} {vid(n)}" for n, (d, w) in ports.items()]
    if bridge == "uart":
        io += ["    input wire dbg_uart_rx", "    output wire dbg_uart_tx"]
    taps = probes + ([(clk, 1)] if clk not in ports and clk not in dict(probes) else [])
    sig = lambda n: vid(n) if n in ports else flat(n)
    wires = [f"    wire{f' [{w - 1}:0]' if w > 1 else ''} {flat(n)};" for n, w in taps if n not in ports]
    conn = [f".{vid(n)}({vid(n)})" for n in ports] + [f".{vid(n)}({flat(n)})" for n, _ in taps if n not in ports]
    cat = ", ".join(sig(n) for n, _ in reversed(probes))
    br = ", .dbg_serial_rx(dbg_uart_rx), .dbg_serial_tx(dbg_uart_tx)" if bridge == "uart" else ""
    return "\n".join([f"// generated by ofx debug insert", f"module {top} (", ",\n".join(io), ");"] + wires + [
        f"    {top}_dbg_inner u_dut ({', '.join(conn)});",
        f"    scope_core u_dbg (.dbg_clk({sig(clk)}), .dbg_probe({{{cat}}}){br});", "endmodule", ""])


def litex_env():
    e = dict(os.environ)
    e["PYTHONPATH"] = ":".join(str(p) for p in CONFIG["litex_src"] if p.exists()) + ":" + e.get("PYTHONPATH", "")
    return e


def core(probes, sp, out):
    cd = out / "core"
    cd.mkdir(parents=True, exist_ok=True)
    js = {"probes": [[re.sub(r"\W", "_", n), w] for n, w in probes], "depth": sp["depth"],
          "clk_freq": 1e9 / sp["period_ns"], "bridge": sp["bridge"], "jtag_chain": sp["jtag_chain"], "out_dir": str(cd)}
    (out / "core_spec.json").write_text(json.dumps(js, indent=1) + "\n")
    run([CONFIG["litex_python"], CONFIG["core_gen"], out / "core_spec.json"], out / "core_gen.log", env=litex_env(),
        cwd=out)
    v = (cd / "scope_core.v").read_text()
    v = v.replace('$readmemh("scope_core_mem.init"', f'$readmemh("{cd / "scope_core_mem.init"}"')
    (out / "scope_core.v").write_text(v)


def xdc_strip(files, sp):
    keep = []
    for f in files:
        for ln in Path(f).read_text().splitlines():
            if re.match(r"^\s*(create_debug_core|connect_debug_port|create_debug_port|set_property\s+.*get_debug_|"
                        r"set_property\s+MARK_DEBUG\b)", ln):
                continue
            keep.append(ln)
    if sp["bridge"] == "uart":
        for port, pin in sp["uart_pins"].items():
            keep.append(f"set_property -dict {{ PACKAGE_PIN {pin} IOSTANDARD LVCMOS33 }} [get_ports {port}]")
    return "\n".join(keep) + "\n"


def insert(proj, sources, xdc_files, out, dry):
    sp = spec(proj, sources, xdc_files)
    print(f"[{'dry' if dry else 'run'}] ofx debug insert: probes {sp['probes'] or '(MARK_DEBUG in RTL)'}, clock "
          f"{sp['clk']} ({sp['period_ns']} ns), depth {sp['depth']}, bridge {sp['bridge']}"
          + (f" (BSCANE2 USER{sp['jtag_chain']})" if sp["bridge"] == "jtag" else "") + f" -> {out}")
    files = [out / "wrapper.v", out / "inner.v", out / "scope_core.v"]
    if dry:
        return files, out / "debug.xdc"
    out.mkdir(parents=True, exist_ok=True)
    key = json.dumps({"sp": sp, "src": [Path(s).read_text() for s in sources],
                      "xdc": [Path(x).read_text() for x in xdc_files], "top": proj.top})
    stamp = out / "inputs.json"
    if stamp.exists() and stamp.read_text() == key and all(f.exists() for f in files):
        print(f"ofx debug: {out} is up to date")
        return files, out / "debug.xdc"
    ports, probes = synth_inner(sources, proj.top, sp, out)
    core(probes, sp, out)
    (out / "wrapper.v").write_text(wrapper(proj.top, ports, probes, sp["clk"], sp["bridge"]))
    (out / "debug.xdc").write_text(xdc_strip(xdc_files, sp))
    meta = {"top": proj.top, "part": proj.part, "probes": probes, "clk": sp["clk"], "period_ns": sp["period_ns"],
            "depth": sp["depth"], "bridge": sp["bridge"], "jtag_chain": sp["jtag_chain"], "ports": ports,
            "clocks": sp["clocks"],
            "csr_csv": str(out / "core" / "csr.csv"), "analyzer_csv": str(out / "core" / "analyzer.csv"),
            "sources": [str(f) for f in files]}
    (out / "debug.json").write_text(json.dumps(meta, indent=1) + "\n")
    stamp.write_text(key)
    print(f"ofx debug: {len(probes)} probes, {sum(w for _, w in probes)} bits: "
          + ", ".join(f"{n}[{w}]" for n, w in probes))
    return files, out / "debug.xdc"


def sim_tb(meta, stim, diff=()):
    """Testbench: every clock input port (create_clock / [clocks]) toggles at its period, the other inputs hold
    their --set value (0 by default), the negative pin of a differential input pair (`diff`: [((p port, bit),
    (n port, bit))]) follows the inverse of its positive pin. The probe bus is recorded at every rising edge of
    the analyzer clock: the debug clock port, or for an internal debug clock (an MMCM / PLL output, say) the
    analyzer's clock net in the netlist."""
    ports = meta["ports"]
    clk = meta["clk"]
    tap = CONFIG["tap_module"]
    tck_half = CONFIG["tck_ns"] // 2
    clocks = {n: float(p) for n, p in meta.get("clocks", [])}
    if clk in ports:
        clocks.setdefault(clk, meta["period_ns"])
    drive = {n: p for n, p in clocks.items() if ports.get(n, ("",))[0] == "input"}
    if not drive:
        raise DebugError(f"--via sim: no clock input port to drive (debug clock {clk}, create_clock / [clocks] "
                         f"ports {sorted(clocks)})")
    L = ["`timescale 1ns/1ps", "module tb_dbg;"]
    for n, (d, w) in ports.items():
        rng = f" [{w - 1}:0]" if w > 1 else ""
        if d == "input":
            L.append(f"    reg{rng} {vid(n)} = {stim.get(n, 0)};")
        else:
            L.append(f"    wire{rng} {vid(n)};")
    for (pn, pb), (nn, nb) in diff:
        sel = lambda n, b: vid(n) + (f"[{b}]" if ports[n][1] > 1 else "")
        L.append(f"    always @* {sel(nn, nb)} = ~{sel(pn, pb)};")
    for n, p in drive.items():
        L.append(f"    always #({int(p * 500) / 1000:.3f}) {vid(n)} = ~{vid(n)};")
    rec = vid(clk) if clk in ports else "dut.\\u_dbg.dbg_clk "
    L += [f"    {meta['top']} dut (" + ", ".join(f".{vid(n)}({vid(n)})" for n in ports) + ");",
          f"    wire tdo = {tap}.tdo;",
          "    integer pf, cyc = 0;",
          "    initial pf = $fopen(\"probe_trace.txt\", \"w\");",
          f"    always @(posedge {rec}) begin cyc = cyc + 1; $fdisplay(pf, \"%0d %h\", cyc, dut.\\u_dbg.dbg_probe ); end",
          "    task clk1(input m, input d, output o); begin",
          f"        {tap}.tms = m; {tap}.tdi = d; #{tck_half}; o = tdo; {tap}.tck = 1; #{tck_half}; {tap}.tck = 0;",
          "    end endtask",
          "    reg [8*2200-1:0] line; reg [8191:0] din, dout; reg [7:0] op; integer r, n, i; reg o;",
          "    task scan(input is_ir, input integer nb); begin",
          "        clk1(1, 0, o); if (is_ir) clk1(1, 0, o); clk1(0, 0, o); clk1(0, 0, o);",
          "        dout = 0;",
          "        for (i = 0; i < nb; i = i + 1) begin clk1(i == nb - 1, din[i], o); dout[i] = o; end",
          "        clk1(1, 0, o); clk1(0, 0, o);",
          "    end endtask",
          "    initial begin",
          "        #200;",
          "        forever begin",
          "            r = $fgets(line, 32'h8000_0000);",
          "            if (r == 0) $finish;",
          "            din = 0; n = 0;",
          "            r = $sscanf(line, \"%c %d %h\", op, n, din);",
          "            if (op == \"R\") begin repeat (6) clk1(1, 0, o); clk1(0, 0, o); $display(\"OK\"); end",
          "            else if (op == \"I\") begin scan(1, n); $display(\"OK %h\", dout); end",
          "            else if (op == \"D\") begin scan(0, n); $display(\"OK %h\", dout); end",
          "            else if (op == \"W\") begin repeat (n) clk1(0, 0, o); $display(\"OK\"); end",
          "            else if (op == \"T\") begin $display(\"OK %0d\", cyc); end",
          "            else if (op == \"Q\") begin $fclose(pf); $display(\"OK\"); $finish; end",
          "            $fflush;",
          "        end",
          "    end",
          "endmodule", ""]
    return "\n".join(L)


class SimJtag:
    """Drives the TB's TAP over stdin/stdout of vvp."""

    def __init__(self, vvp, cwd):
        self.p = subprocess.Popen([str(CONFIG["vvp"]), "-n", str(Path(vvp).resolve())], cwd=cwd, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, bufsize=1)
        self.scans = 0
        self.tck = 0

    def cmd(self, s):
        self.p.stdin.write(s + "\n")
        self.p.stdin.flush()
        said = []
        while True:
            ln = self.p.stdout.readline()
            if not ln:
                raise DebugError(f"simulation ended on {s!r}" + "".join(f"\n  {x}" for x in said[-5:]))
            if ln.startswith("OK"):
                return ln[2:].strip()
            if ln.startswith(("WARNING", "NOTE")):
                print(f"ofx debug capture: simulation model: {ln.rstrip()}", file=sys.stderr)
            said.append(ln.rstrip())

    def reset(self):
        self.cmd("R 0 0")

    def ir(self, bits, val):
        self.scans += 1
        self.tck += bits + 6
        return int(self.cmd(f"I {bits} {val:x}") or "0", 16)

    def dr(self, bits, val):
        self.scans += 1
        self.tck += bits + 5
        return int(self.cmd(f"D {bits} {val:x}") or "0", 16)

    def idle(self, n):
        self.tck += n
        self.cmd(f"W {n} 0")

    def cycle(self):
        return int(self.cmd("T 0 0"))

    def close(self):
        try:
            self.cmd("Q 0 0")
        except DebugError:
            pass
        self.p.wait(timeout=30)


class JtagStreamPort:
    """LiteX JTAGPHY wire format over USER chain DR scans (as openocd jtagstream_poll): 11 bits per word,
    host->target bit0 tx-ready, bits 1-8 data, bit 9 valid; target->host bit0 rx-ready, bits 1-8 data, bit 9 valid."""

    def __init__(self, jtag, chain):
        self.j = jtag
        self.rx = bytearray()
        self.j.reset()
        self.j.ir(CONFIG["ir_len"], CONFIG["user_ir"][chain])
        self.dropped = 0

    def _poll(self, tx):
        n = max(len(tx), CONFIG["poll_words"])
        wb = CONFIG["stream_word_bits"]
        v = 0
        for i in range(n):
            w = (0x201 | (tx[i] << 1)) if i < len(tx) else 0x001
            v |= w << (wb * i)
        r = self.j.dr(wb * n, v)
        got = 0
        for i in range(n):
            w = (r >> (wb * i)) & ((1 << wb) - 1)
            if i < len(tx) and not (w & 1) and self.j.scans > 2:
                self.dropped += 1
            if w & 0x200:
                self.rx.append((w >> 1) & 0xFF)
                got += 1
        return got

    def write(self, data):
        data = bytes(data)
        for k in range(0, len(data), 16):
            self._poll(data[k:k + 16])
        return len(data)

    def read(self, n):
        tries = 0
        while len(self.rx) < n and tries < 2000:
            if not self._poll(b""):
                tries += 1
                self.j.idle(32)
        out, self.rx = bytes(self.rx[:n]), self.rx[n:]
        return out

    def inWaiting(self):
        return len(self.rx)

    def reset_input_buffer(self):
        self.rx.clear()

    def close(self):
        pass


def comm_for_port(port, csr_csv):
    """A litex CommUART (UARTBone protocol) whose byte stream is `port`."""
    from litex.tools.remote.comm_uart import CommUART
    from litex.tools.remote.csr_builder import CSRBuilder

    class CommStream(CommUART):
        def __init__(self):
            CSRBuilder.__init__(self, comm=self, csr_csv=csr_csv)
            self.debug = False
            self.addr_bytes = 4
            self.timeout = 3600.0
            self.max_write_burst_length = 64
            self.port = port

        def _resync(self):
            self.port.reset_input_buffer()
    return CommStream()


def synth_full(meta, out):
    """The whole design as the build synthesizes it (synth_xilinx, I/O and clock buffers), as a netlist of 7-series
    primitives; the analyzer's probe bus is kept so the testbench can record it. Undefined (x) parameter bits, the
    INIT of flip-flops and block RAM contents that synthesis left open, become 0, as in the bitstream."""
    script = [f"read_verilog -sv {' '.join(meta['sources'])}", f"hierarchy -top {meta['top']}", "proc", "flatten",
              "setattr -set keep 1 w:u_dbg.dbg_probe" + ("" if meta["clk"] in meta["ports"] else " w:u_dbg.dbg_clk"),
              f"synth_xilinx -flatten -abc9 -arch xc7 -top {meta['top']}",
              f"setundef -zero -params {meta['top']}",
              f"write_verilog -noattr {out / 'full_syn.v'}", f"write_json {out / 'full_syn.json'}"]
    (out / "full_syn.ys").write_text("\n".join(script) + "\n")
    run([CONFIG["yosys"], "-q", "-s", out / "full_syn.ys"], out / "full_syn.log")
    net = out / "full_syn.v"
    net.write_text(real_params(net.read_text()))
    return net


def real_params(text):
    """Real-valued parameters of the MMCM / PLL cells (CLKFBOUT_MULT_F, CLKIN1_PERIOD, ...), of IDELAYE2 / ODELAYE2
    (REFCLK_FREQUENCY) and STARTUPE2 (SIM_CCLK_FREQ) as real literals. The
    inserted design passes through a yosys JSON netlist (inner.v), which keeps a real parameter only as its decimal
    string; written back as a string ("12.000000"), the simulation would read its characters as a number."""
    def fix(m):
        return re.sub(r'\.(\w+)\("(-?\d+\.\d+)"\)', r".\1(\2)", m[0])
    return re.sub(r"^\s*(MMCME2_ADV|MMCME2_BASE|PLLE2_ADV|PLLE2_BASE|IDELAYE2|ODELAYE2|STARTUPE2)\s+#\(.*?^\s*\)", fix, text, flags=re.M | re.S)


def verilog_modules(text):
    """{module name: (start, end, has behaviour)} of a Verilog file; a module whose body (after the port list,
    without specify blocks and comments) has no always / assign / initial and no instance is a port-only stub."""
    blank = lambda m: re.sub(r"[^\n]", " ", m[0])
    t = re.sub(r"/\*.*?\*/", blank, re.sub(r"//[^\n]*", blank, text), flags=re.S)
    out = {}
    for m in re.finditer(r"^[ \t]*module\s+(\w+)(.*?)^[ \t]*endmodule\b[^\n]*\n?", t, re.M | re.S):
        body = m[2][m[2].find(";") + 1:]
        body = re.sub(r"\bspecify\b.*?\bendspecify\b", "", body, flags=re.S)
        live = bool(re.search(r"\b(always|always_ff|always_comb|always_latch|assign|initial)\b", body) or
                    re.search(r"^\s*[A-Za-z_]\w*\s+(#\s*\(.*?\)\s*)?\\?[A-Za-z_][^\s(]*\s*\(", body, re.M | re.S))
        out[m[1]] = (m.start(), m.end(), live)
    return out


def sim_models(out):
    """The model files of the simulation: ofx's own (ofx/sim/*.v) and a copy of Yosys's cells_sim.v without the
    modules ofx models itself and without port-only stubs (written to `out`). Returns (own files, the Yosys copy,
    {module: model file it comes from})."""
    own = sorted(CONFIG["sim_models"].glob("*.v"))
    if not own or not CONFIG["cells_sim"].exists():
        raise DebugError(f"simulation models missing: {CONFIG['sim_models']}/*.v or Yosys {CONFIG['cells_sim']}")
    origin = {}
    for f in own:
        origin.update({n: f.name for n in verilog_modules(f.read_text())})
    text = CONFIG["cells_sim"].read_text(errors="replace")
    keep, pos = [], 0
    for n, (a, b, live) in sorted(verilog_modules(text).items(), key=lambda x: x[1][0]):
        if n in origin or not live:
            keep.append(text[pos:a])
            pos = b
        else:
            origin[n] = "yosys cells_sim.v"
    keep.append(text[pos:])
    lib = out / "yosys_cells_sim.v"
    lib.write_text("".join(keep))
    return own, lib, origin


def sim_cells(netjson, top, models):
    """Primitive types of the synthesized netlist (flat: the cells of `top`) with no open simulation model."""
    mods = json.loads(Path(netjson).read_text())["modules"]
    types = {c["type"] for c in mods[top].get("cells", {}).values()}
    return sorted(t for t in types if not t.startswith("$") and t not in models)


def _param_true(cell, name):
    return str(cell.get("parameters", {}).get(name, "")).strip().upper() == "TRUE"


def _pin_level(cell, pin, inv):
    """The constant level a 1-bit input pin sees after its IS_*_INVERTED inversion: 0 / 1, None when a net drives
    it (it may change), "open" when nothing is connected."""
    bits = cell.get("connections", {}).get(pin)
    if not bits:
        return "open"
    if bits[0] not in ("0", "1"):
        return None
    p = str(cell.get("parameters", {}).get(inv, "0")) if inv else "0"
    return int(bits[0]) ^ (int(p, 2) & 1 if re.fullmatch(r"[01]+", p) else 0)


_BOOL = ("TRUE", "FALSE")
_CLK_ENUMS = {"BANDWIDTH": ("OPTIMIZED", "HIGH", "LOW"), "COMPENSATION": ("ZHOLD", "BUF_IN", "EXTERNAL", "INTERNAL"),
              "CLKOUT4_CASCADE": _BOOL, "SS_EN": _BOOL, "CLKFBOUT_USE_FINE_PS": _BOOL,
              **{f"CLKOUT{n}_USE_FINE_PS": _BOOL for n in range(7)}}


def _param_number(v):
    """A parameter value of a yosys JSON netlist as a number: 32-bit binary string = integer, decimal string = real;
    None when it is neither."""
    v = str(v).strip()
    if re.fullmatch(r"[01]{1,64}", v):
        return int(v, 2)
    try:
        return float(v)
    except ValueError:
        return None


def clk_param_problems(cell):
    """Parameter values of an MMCM / PLL netlist cell that its open model refuses: ["PARAM value: why", ...]. A
    switch-like string outside its documented set; a fractional value on a multiplier / divider that must be an
    integer (everything but the MMCM's CLKFBOUT_MULT_F and CLKOUT0_DIVIDE_F, which take steps of 0.125)."""
    t = cell["type"]
    par = cell.get("parameters", {})
    out = []
    for name, allowed in _CLK_ENUMS.items():
        if name in par and str(par[name]) not in allowed:
            out.append(f'{name} "{par[name]}" is not a recognised value (allowed: {", ".join(allowed)})')
    ints = ["DIVCLK_DIVIDE"] + ([f"CLKOUT{n}_DIVIDE" for n in range(1, 7)] if t.startswith("MMCME2") else
                                [f"CLKOUT{n}_DIVIDE" for n in range(6)] + ["CLKFBOUT_MULT"])
    steps = ["CLKFBOUT_MULT_F", "CLKOUT0_DIVIDE_F"] if t.startswith("MMCME2") else []
    for name in ints + steps:
        if name not in par:
            continue
        v = _param_number(par[name])
        shown = v if isinstance(v, int) else par[name]
        if v is None:
            out.append(f"{name} {par[name]} is not a number")
        elif name in ints and v != int(v):
            out.append(f"{name} {shown} must be an integer")
        elif name in steps and v * 8 != int(v * 8):
            out.append(f"{name} {shown} is not a multiple of 0.125")
    return out


def sim_features(netjson, top):
    """Features of MMCM / PLL cells that the open models do not simulate or refuse (ofx/sim/ofx_clkgen.v): ["CELL
    name: feature", ...]. The models refuse these at run time as well; this check names them before the simulation."""
    cells = json.loads(Path(netjson).read_text())["modules"][top].get("cells", {})
    out = []
    for name, c in sorted(cells.items()):
        t = c["type"]
        if t not in ("MMCME2_ADV", "MMCME2_BASE", "PLLE2_ADV", "PLLE2_BASE"):
            continue
        bad = []
        if t.endswith("_ADV"):
            if _pin_level(c, "DEN", None) not in (0, "open"):
                bad.append("dynamic reconfiguration (DRP: DEN connected)")
            if _pin_level(c, "CLKINSEL", "IS_CLKINSEL_INVERTED") not in (1, "open"):
                bad.append("input clock switching (CLKINSEL not tied high: CLKIN2 selectable)")
        if t == "MMCME2_ADV":
            if _pin_level(c, "PSEN", "IS_PSEN_INVERTED") not in (0, "open"):
                bad.append("dynamic phase shift (PSEN connected)")
            fine = [p for p in c.get("parameters", {}) if p.endswith("_USE_FINE_PS") and _param_true(c, p)]
            if fine:
                bad.append(f"fine phase shift ({', '.join(sorted(fine))} TRUE)")
            if _param_true(c, "SS_EN"):
                bad.append("spread spectrum (SS_EN TRUE)")
        if t.startswith("MMCME2") and _param_true(c, "CLKOUT4_CASCADE"):
            bad.append("cascade (CLKOUT4_CASCADE TRUE)")
        bad += clk_param_problems(c)
        out += [f"{t} {name}: {b}" for b in bad]
    return out


def diff_pairs(netjson, top):
    """Top-level input bits on the I / IB pins of a differential input buffer: [((port, bit), (port, bit))]."""
    mod = json.loads(Path(netjson).read_text())["modules"][top]
    where = {b: (n, i) for n, p in mod["ports"].items() if p["direction"] == "input" for i, b in enumerate(p["bits"])}
    out = []
    for c in mod.get("cells", {}).values():
        if c["type"] in ("IBUFDS", "IBUFGDS", "IBUFDS_DIFF_OUT", "IBUFGDS_DIFF_OUT"):
            i, ib = c["connections"].get("I", [None])[0], c["connections"].get("IB", [None])[0]
            if i in where and ib in where:
                out.append((where[i], where[ib]))
    return sorted(out)


def build_sim(meta, out, stim):
    """iverilog: synthesized netlist of the full design + Yosys's 7-series cell models + ofx's own models (JTAG TAP,
    BSCANE2, block RAM, clock buffers, DDR registers, differential I/O, MMCM / PLL). No vendor library: a cell with
    no open model, or an MMCM / PLL feature the model does not simulate, stops the build with its name."""
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    net = synth_full(meta, out)
    own, lib, origin = sim_models(out)
    missing = sim_cells(out / "full_syn.json", meta["top"], origin)
    if missing:
        raise DebugError(f"--via sim: no open simulation model for {', '.join(missing)} (neither Yosys "
                         f"{CONFIG['cells_sim']} nor {CONFIG['sim_models']}/*.v models it); capture over jtag/uart "
                         f"on the board instead")
    feats = sim_features(out / "full_syn.json", meta["top"])
    if feats:
        raise DebugError(f"--via sim: not modelled by the open simulation models: {'; '.join(feats)}; capture over "
                         f"jtag/uart on the board instead")
    cells = json.loads((out / "full_syn.json").read_text())["modules"][meta["top"]]["cells"].values()
    used = sorted({c["type"] for c in cells if c["type"] in origin})
    (out / "sim_models.json").write_text(json.dumps({t: origin[t] for t in used}, indent=1) + "\n")
    (out / "tb_dbg.v").write_text(sim_tb(meta, stim, diff_pairs(out / "full_syn.json", meta["top"])))
    tap = CONFIG["tap_module"]
    par = [f"-P{tap}.IR_LEN={CONFIG['ir_len']}"] + [f"-P{tap}.USER{k}={v}" for k, v in CONFIG["user_ir"].items()]
    cmd = [CONFIG["iverilog"], "-g2012", "-o", out / "sim.vvp", "-s", "tb_dbg", "-s", tap] + par + [
        str(net), str(out / "tb_dbg.v")] + [str(f) for f in own] + ["-l", str(lib)]
    run(cmd, out / "iverilog.log")
    return out / "sim.vvp"


def capture(meta, via, trigger, offset, length, vcd, out, stim=None, server=("localhost", 1234), uart=None,
            baud=115200):
    sys.path[:0] = [str(p) for p in CONFIG["litex_src"]]
    from litescope.software.driver.analyzer import LiteScopeAnalyzerDriver
    t0 = time.time()
    jt = None
    if via == "sim":
        vvp = build_sim(meta, out, stim or {})
        jt = SimJtag(vvp, out)
        port = JtagStreamPort(jt, meta["jtag_chain"])
        bus = comm_for_port(port, meta["csr_csv"])
    elif via == "jtag":
        from litex import RemoteClient
        bus = RemoteClient(host=server[0], port=server[1], csr_csv=meta["csr_csv"])
        bus.open()
    else:
        from litex.tools.remote.comm_uart import CommUART
        bus = CommUART(uart, baudrate=baud, csr_csv=meta["csr_csv"])
        bus.open()
    an = LiteScopeAnalyzerDriver(bus.regs, "analyzer", config_csv=meta["analyzer_csv"], debug=False)
    an.configure_subsampler(1)
    an.configure_group(0)
    for cond in trigger or []:
        an.add_trigger(cond=cond)
    if not trigger:
        an.add_trigger(value=0, mask=0)
    lat = CONFIG["trigger_latency"] if trigger else 0
    off = min(offset + lat, meta["depth"] - 1)
    an.offset, an.length = off, length or meta["depth"]
    an._load_trigger_terms()
    an.storage_offset.write(off)
    an.storage_length.write(an.length)
    an.storage_enable.write(0)
    lo = jt.cycle() if jt else None
    an.storage_enable.write(1)
    an.trigger_enable.write(1)
    if jt:
        start = jt.cycle()
    while not an.done():
        if jt:
            jt.idle(200)
        else:
            time.sleep(0.05)
    data = an.upload()
    an.save(str(vcd))
    res = {"samples": len(data), "vcd": str(vcd), "wall_s": round(time.time() - t0, 1)}
    if jt:
        res.update({"jtag_scans": jt.scans, "tck_cycles": jt.tck, "dropped_tx": port.dropped, "arm_window_cycles": [lo, start]})
        jt.close()
        res["check"] = check_trace(out / "probe_trace.txt", list(data), offset, trigger, meta, lo, start)
    return res


def cond_match(v, cond, layout):
    """cond {probe: "0x..|0b..(x = don't care)|int"} against a sample word with the analyzer's layout."""
    pos = 0
    for name, w in layout:
        if name in cond:
            c = str(cond[name])
            f = (v >> pos) & ((1 << w) - 1)
            m = re.fullmatch(r"0([bx])([0-9a-fA-Fx]+)", c)
            if m:
                step = 1 if m[1] == "b" else 4
                bits = m[2][::-1]
                for i, ch in enumerate(bits):
                    if ch == "x":
                        continue
                    if ((f >> (i * step)) & ((1 << step) - 1)) != int(ch, 16):
                        return False
            elif f != int(c, 0):
                return False
        pos += w
    return True


def check_trace(trace, data, offset, trigger, meta, lo, hi):
    """The analyzer is armed somewhere in clock cycles [lo, hi] (the CSR writes of run()). The capture must be a
    contiguous window of the probe values the simulator recorded at every clock edge, starting at or after lo; with
    a trigger, sample `offset` meets the condition and no sample after hi and before it does (it is the first
    match once armed)."""
    vals = []
    for ln in Path(trace).read_text().splitlines():
        c, v = ln.split()
        vals.append(int(v, 16) if re.fullmatch(r"[0-9a-fA-F]+", v) else None)
    n = len(data)
    layout = [(re.sub(r"\W", "_", nm), w) for nm, w in meta["probes"]]
    hits = [i for i in range(lo - 1, len(vals) - n + 1) if vals[i:i + n] == data]
    out = {"trace_cycles": len(vals), "samples": n, "arm_window": [lo, hi], "windows_matching": len(hits), "pass": False}
    for i in hits:
        if not trigger:
            out.update({"first_sample_cycle": i + 1, "pass": i + 1 <= hi + 4})
            break
        t = i + offset
        if not all(cond_match(vals[t], c, layout) for c in trigger[:1]):
            continue
        if any(cond_match(vals[k], trigger[0], layout) for k in range(hi - 1, t)):
            continue
        out.update({"first_sample_cycle": i + 1, "trigger_cycle": t + 1, "pass": True})
        break
    return out
