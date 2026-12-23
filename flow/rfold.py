"""[build] reset_fold after the yosys run: the fold log and the in-build equivalence check of the fold step.

The fold step (ofx/defaults.py rfold_cmds) writes into the build directory the candidates (rfold_cand.txt), the
flip-flops folded (rfold_do.txt), the candidates left alone as input registers (rfold_iob.txt) or because an XDC
-through names their set / reset (rfold_xdc.txt), the folded flip-flops with their set / reset wires
(rfold_cells.il) and the design right before and after the fold (rfold_pre.il, rfold_post.il).

finish() reads them into rfold.json next to the netlist (fold count, per set / reset net), and where something
folded checks the fold step alone in a second yosys process: every flip-flop's hardware power-up value per bit, then
equiv_make / equiv_struct / equiv_simple / equiv_induct and equiv_status -assert between the two designs (the fold
changes no register set and no clock, so register correspondence is the induction; the power-up compare is its base
case; it reads the init value per net, from any wire of a flip-flop's Q net, as yosys may keep it on another alias of
the net after the fold). A check that fails, errors or uses more than its CPU-time bound gives the unfolded netlist
(flow/build_openxc7.py synthesizes it with the script without the fold step). The bound (bound()) scales with the
design: CONFIG bound_base_s + bound_per_mb_s per MB of rfold_pre.il, at most bound_cap_s (120 s + 10 s per MB, at most
1800 s); OFX_RFOLD_CHECK_S sets it outright. It is CPU time, not wall time, so the load of the machine does not decide
which netlist a build gets short of the extreme case: a check that has not used its CPU bound after
wall() wall-clock seconds (CONFIG wall_factor = 10 times its CPU bound, at most the CPU bound + 1200 s: a starved or
stuck process) is ended with the verdict "starved"
and a WARNING, and the build goes on with the unfolded netlist (a fold never fails a build). Every fold not applied
says so in one line (line()) and in the record (reason()).

The INIT guard: when the check fails on the power-up value of folded flip-flops alone (the rest proven), finish()
lists them (rec "init_skip"); flow/build_openxc7.py fold_verify runs the fold step once more without them (skip():
rfold_skip.txt) and checks that netlist; it holds only if proven, and the record says how many were left out
("init_skipped"). The check stays the backstop.

rfold.json vouches for the netlist by its sha256 ("sha256": the files the record stands for as <top>.json): a folded
netlist only after the check proved its fold, the netlist without the fold step only after that synthesis finished.
flow/build_openxc7.py synthesizes again when <top>.json is not one of them (a build cut off during the check or the
resynthesis, a netlist from elsewhere).

With the fold step and without reset_fold_ce, the build's synthesis stops right after the fold decision when nothing
folds (stop(): select -assert-any on the fold list, before abc9) and the netlist without the fold step is synthesized
at once: the same netlist as a full run of the folded script followed by the resynthesis, at less cost.

  python3 flow/rfold.py check BUILD_DIR TOP     the check alone on the files of BUILD_DIR (prints the record)
"""
import collections
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CONFIG = {
    "timeout_s": float(os.environ["OFX_RFOLD_CHECK_S"]) if os.environ.get("OFX_RFOLD_CHECK_S") else None,
    "bound_base_s": 120.0,
    "bound_per_mb_s": 10.0,
    "bound_cap_s": 1800.0,
    "init_alias": os.environ.get("RFT_NO_INIT_GUARD") != "1",
    "init_skip": os.environ.get("RFT_NO_INIT_GUARD") != "1",
    "wall_factor": float(os.environ.get("OFX_RFOLD_WALL_FACTOR") or 10),
    "wall_extra_s": 1200.0,
    "poll_s": 0.05,
    "record": "rfold.json",
    "files": {"cand": "rfold_cand.txt", "do": "rfold_do.txt", "xdc": "rfold_xdc.txt", "iob": "rfold_iob.txt",
              "cells": "rfold_cells.il", "pre": "rfold_pre.il", "post": "rfold_post.il", "q": "rfold_q.txt",
              "skip": "rfold_skip.txt"},
    "marker": "ofx_rf_sr",
    "end": "log ofx_rfold: end",
    "do_read": "select -set ofx_rf_do -read ",
    "stop_cmd": "select -assert-any @ofx_rf_do",
    "stop_msg": "ERROR: Assertion failed: selection is empty: @ofx_rf_do",
    "sr_cmd": "select -set ofx_rf_sr @ofx_rf_sr0 @ofx_rf_no %d",
    "set_types": "t:$_SDFF_??1_ t:$_SDFFE_??1?_ t:$_SDFFCE_??1?_ t:$_DFF_??1_ t:$_DFFE_??1?_ t:$_DFFSR* t:$_DFFSRE*",
}


def in_script(script):
    return bool(script) and CONFIG["marker"] in script and CONFIG["end"] in script


def unfolded(script):
    m = re.search(r"(synth_xilinx -flatten -abc9 -arch xc7 -top \S+) -run (\w*):map_ffs; select -set ofx_rf_ar .*?; "
                  + re.escape(CONFIG["end"]) + r"; \1 -run map_ffs:(\w*)", script)
    if not m:
        return None
    return script[:m.start()] + f"{m.group(1)} -run {m.group(2)}:{m.group(3)}" + script[m.end():]


def stop(script):
    if not in_script(script) or "-mince" in script or CONFIG["stop_cmd"] in script:
        return script
    m = re.search(re.escape(CONFIG["do_read"]) + r"[^;\s]+", script)
    if not m:
        return script
    return script[:m.end()] + "; " + CONFIG["stop_cmd"] + script[m.end():]


def skip(script, path):
    if not in_script(script) or CONFIG["sr_cmd"] not in script:
        return None
    return script.replace(CONFIG["sr_cmd"], f"{CONFIG['sr_cmd']}; select -set ofx_rf_skip -read {path}; "
                                            f"select -set ofx_rf_sr @ofx_rf_sr @ofx_rf_skip %d", 1)


def bound(out):
    if CONFIG["timeout_s"] is not None:
        return CONFIG["timeout_s"], "OFX_RFOLD_CHECK_S"
    try:
        mb = (Path(out) / CONFIG["files"]["pre"]).stat().st_size / 1e6
    except OSError:
        mb = 0.0
    t = min(CONFIG["bound_cap_s"], CONFIG["bound_base_s"] + CONFIG["bound_per_mb_s"] * mb)
    return round(t, 1), (f"{CONFIG['bound_base_s']:g} s + {CONFIG['bound_per_mb_s']:g} s per MB of the design before "
                         f"the fold ({mb:.1f} MB), at most {CONFIG['bound_cap_s']:g} s")


def stopped(log):
    try:
        text = Path(log).read_text(errors="replace")
    except OSError:
        return False
    return CONFIG["stop_msg"] in text


def fold_n(script):
    m = re.search(r"-minsrst (\d+) @ofx_rf_do", script or "")
    return int(m.group(1)) - 1 if m else None


def clean(out):
    for f in list(CONFIG["files"].values()) + [CONFIG["record"], CONFIG["record"] + ".tmp", "rfold_check.ys",
                                               "rfold_check.log", "rfold_init.json"]:
        (Path(out) / f).unlink(missing_ok=True)


def _names(p):
    try:
        return [ln.strip().split("/", 1)[-1] for ln in Path(p).read_text().splitlines() if ln.strip()]
    except OSError:
        return []


def _real(sig):
    return sig.split("#", 1)[1].strip() if "#" in sig else sig.strip()


def cells(il):
    res, cur = [], None
    try:
        text = Path(il).read_text(errors="replace")
    except OSError:
        return res
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("cell "):
            parts = s.split("#", 1)
            typ = parts[0].split()[1]
            name = parts[1].strip() if len(parts) > 1 else parts[0].split()[2]
            cur = {"cell": name, "type": typ, "R": None, "Q": None}
        elif cur is not None and s.startswith("connect \\R "):
            cur["R"] = re.sub(r"^\\R\s+", "", _real(s[len("connect "):]))
        elif cur is not None and s.startswith("connect \\Q "):
            cur["Q"] = re.sub(r"^\\Q\s+", "", _real(s[len("connect "):]))
        elif cur is not None and s == "end":
            res.append(cur)
            cur = None
    return res


def summary(out, script, early=False):
    out = Path(out).resolve()
    f = {k: out / v for k, v in CONFIG["files"].items()}
    do = _names(f["do"])
    cs = cells(f["cells"])
    nets = {}
    for c in cs:
        k = (c["R"] or "?").lstrip("\\")
        nets[k] = nets.get(k, 0) + 1
    ce = "-mince" in (script or "")
    rec = {"n": fold_n(script), "candidates": len(_names(f["cand"])), "folded": len(do),
           "iob_guarded": len(_names(f["iob"])), "xdc_excluded": len(_names(f["xdc"])),
           "nets": dict(sorted(nets.items(), key=lambda kv: (-kv[1], kv[0]))),
           "flip_flops": sorted((c["Q"] or c["cell"]).lstrip("\\") for c in cs)}
    if ce:
        rec["ce_fold"] = True
    complete = f["pre"].exists() and f["post"].exists()
    rec["changed"] = bool(do) or (ce and complete and f["pre"].read_bytes() != f["post"].read_bytes())
    rec["files_complete"] = complete
    if early:
        rec["stopped_early"] = True
    return rec


def _norm(m):
    s = " ".join(f"{m}/{x}" for x in CONFIG["set_types"].split())
    return f"setundef -one -init {s} %u; setundef -zero -init {m}/t:$_*FF*_ {m}/t:$_SDFF* %u"


def check_script(out, top):
    out = Path(out).resolve()
    f = {k: out / v for k, v in CONFIG["files"].items()}
    return "; ".join([
        f"read_rtlil {f['post']}", f"rename {top} rf_gate", "design -stash rf_post", f"read_rtlil {f['pre']}",
        f"rename {top} rf_gold", "design -copy-from rf_post -as rf_gate rf_gate", _norm("rf_gold"), _norm("rf_gate"),
        "select -set rfq rf_gold/t:$_*FF*_ %co1:+[Q] rf_gold/w:* %i rf_gate/t:$_*FF*_ %co1:+[Q] rf_gate/w:* %i %u"] +
        ([f"tee -q -o {f['q']} select -list @rfq",
          "select rf_gold/w:* rf_gate/w:* %u"] if CONFIG["init_alias"] else
         ["select @rfq"]) + [
        f"write_json -selected {out / 'rfold_init.json'}", "select -clear",
        "async2sync rf_gold rf_gate", "dffunmap rf_gold rf_gate",
        "equiv_make -inames rf_gold rf_gate rf_eq", "hierarchy -top rf_eq", "equiv_struct", "equiv_simple",
        "equiv_induct -seq 1", "equiv_status -assert"])


def init_compare(js, qlist=None):
    m = json.loads(Path(js).read_text())["modules"]
    q = None
    if qlist is not None:
        q = collections.defaultdict(set)
        for ln in Path(qlist).read_text(errors="replace").splitlines():
            mod, _, name = ln.strip().partition("/")
            if name:
                q[mod].add(name)

    def bits(mod, names):
        nn = m.get(mod, {}).get("netnames", {})
        res, net = {}, {}
        for n, w in nn.items():
            iv = w.get("attributes", {}).get("init")
            if iv is None:
                continue
            iv = str(iv)[::-1]
            for k, b in enumerate(w["bits"]):
                v = iv[k] if k < len(iv) else "x"
                if q is None:
                    res[(n, k)] = v
                elif isinstance(b, int) and v in "01":
                    net[b] = v if net.get(b, v) == v else "?"
        if q is None:
            return res
        for n in names:
            for k, b in enumerate((nn.get(n) or {}).get("bits", [])):
                res[(n, k)] = net.get(b, "x") if isinstance(b, int) else f"const {b}"
        return res
    names = (q["rf_gold"] | q["rf_gate"]) if q is not None else None
    g, h = bits("rf_gold", names), bits("rf_gate", names)
    bad = sorted((k, g.get(k, "x"), h.get(k, "x")) for k in set(g) | set(h) if g.get(k, "x") != h.get(k, "x"))
    return not bad, max(len(g), len(h)), [f"{n}[{k}] {a}->{b}" for (n, k), a, b in bad[:5]], [k for k, _, _ in bad]


def folded_q(il):
    res = {}
    for c in cells(il):
        qs = (c["Q"] or "").lstrip("\\")
        mm = re.fullmatch(r"(.*?) \[(\d+)\]", qs)
        res[(mm.group(1), int(mm.group(2))) if mm else (qs, 0)] = c["cell"].lstrip("\\")
    return res


def check(out, top, yosys, timeout=None):
    out = Path(out).resolve()
    rule = "the caller"
    if timeout is None:
        timeout, rule = bound(out)
    ys, log = out / "rfold_check.ys", out / "rfold_check.log"
    ys.write_text(check_script(out, top).replace("; ", "\n") + "\n")
    (out / "rfold_init.json").unlink(missing_ok=True)
    (out / CONFIG["files"]["q"]).unlink(missing_ok=True)
    t0 = time.monotonic()
    res = {"timeout_s": timeout, "bound": "cpu", "bound_rule": rule}
    try:
        with open(log, "w") as fh:
            rc, cpu, why = run_cpu_bounded([yosys, "-s", str(ys)], fh, out, timeout)
    except OSError as e:
        res.update(verdict="error", why=str(e), secs=round(time.monotonic() - t0, 1))
        return res
    res["secs"] = round(time.monotonic() - t0, 1)
    res["cpu_s"] = round(cpu, 2)
    if why == "wall":
        res.update(verdict="starved", why=f"the check used {cpu:.1f} s of CPU time in {res['secs']} s wall time, under "
                                          f"its CPU bound of {timeout} s but past the wall bound of "
                                          f"{wall(timeout):.0f} s (machine overloaded or yosys stuck)")
        return res
    text = log.read_text(errors="replace") if log.exists() else ""
    m = re.findall(r"Of those cells (\d+) are proven and (\d+) are unproven", text)
    if m:
        res["equiv"] = {"proven": int(m[-1][0]), "unproven": int(m[-1][1])}
    else:
        n = re.findall(r"Found (\d+) \$equiv cells", text)
        if n and "Equivalence successfully proven" in text:
            res["equiv"] = {"proven": int(n[-1]), "unproven": 0}
    ij, qf = out / "rfold_init.json", out / CONFIG["files"]["q"]
    keys = []
    if ij.exists():
        try:
            ok, nb, diff, keys = init_compare(ij, qf if CONFIG["init_alias"] else None)
            res["init"] = {"equal": ok, "bits": nb, "diff": diff}
            if CONFIG["init_alias"]:
                res["init"]["per_net"] = True
        except (OSError, ValueError, KeyError) as e:
            res["init"] = {"equal": False, "error": str(e)}
    if rc is None:
        res.update(verdict="timeout", why=f"the check used its CPU-time bound of {timeout} s ({cpu:.1f} s CPU, "
                                          f"{res['secs']} s wall; bound: {rule}"
                                          + ("" if rule == "OFX_RFOLD_CHECK_S" else "; OFX_RFOLD_CHECK_S overrides it")
                                          + ")")
    elif rc < 0:
        res.update(verdict="error", why=f"the check was ended by signal {-rc} after {cpu:.1f} s CPU")
    elif rc != 0:
        err = re.findall(r"^ERROR: (.*)$", text, re.M)
        res.update(verdict="failed", why=(err[-1] if err else f"yosys exit {rc}"))
    elif not res.get("init", {}).get("equal"):
        d = res.get("init", {})
        res.update(verdict="failed", why="power-up values differ: " + ", ".join(d.get("diff") or [d.get("error", "?")]))
        fq = folded_q(out / CONFIG["files"]["cells"])
        cs = {fq.get(k) for k in keys}
        if keys and None not in cs and (res.get("equiv") or {}).get("unproven") == 0:
            d["skip"] = sorted(cs)
    else:
        res["verdict"] = "proven"
    return res


def _cpu(pid):
    try:
        f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return sum(int(x) for x in f[11:15]) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return None


def wall(limit):
    return min(limit * CONFIG["wall_factor"], limit + CONFIG["wall_extra_s"])


def run_cpu_bounded(cmd, fh, cwd, limit):
    import resource
    import signal
    hard = int(limit) + 2

    def lim():
        resource.setrlimit(resource.RLIMIT_CPU, (hard, hard + 1))
    p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=cwd, preexec_fn=lim)
    t0, cpu, why = time.monotonic(), 0.0, None
    try:
        while True:
            pid, status, ru = os.wait4(p.pid, os.WNOHANG)
            if pid:
                p.returncode = os.waitstatus_to_exitcode(status)
                cpu = max(cpu, ru.ru_utime + ru.ru_stime)
                break
            c = _cpu(p.pid)
            cpu = c if c is not None else cpu
            if why is None and cpu >= limit:
                why = "cpu"
                p.kill()
            elif why is None and time.monotonic() - t0 > wall(limit):
                why = "wall"
                p.kill()
            time.sleep(CONFIG["poll_s"])
    except BaseException:
        p.kill()
        p.wait()
        raise
    rc = p.returncode
    if why == "cpu" or rc == -signal.SIGXCPU or (why is None and rc == -signal.SIGKILL and cpu >= hard):
        return None, cpu, None
    return rc, cpu, why


def finish(out, top, script, yosys, timeout=None, early=False):
    out = Path(out).resolve()
    rec = summary(out, script, early)
    if early and not rec["changed"]:
        rec["check"] = {"verdict": "skipped", "why": "nothing folded: the synthesis stopped at the fold decision"}
    elif not rec["files_complete"]:
        rec["check"] = {"verdict": "error", "why": "the fold step left no before / after design"}
    elif not rec["changed"]:
        rec["check"] = {"verdict": "skipped", "why": "nothing folded: the netlist is the one without the fold"}
    else:
        rec["check"] = check(out, top, yosys, timeout)
    rec["fallback"] = rec["changed"] and rec["check"]["verdict"] != "proven" or \
        rec["check"]["verdict"] == "error"
    rec["netlist"] = "unfolded" if rec["fallback"] or not rec["changed"] else "folded"
    sk = (rec["check"].get("init") or {}).get("skip")
    if CONFIG["init_skip"] and sk and not rec["check"].get("ce_fold") and not rec.get("ce_fold"):
        rec["init_skip"] = sk
    if rec["check"]["verdict"] in ("proven", "skipped"):
        for k in ("pre", "post"):
            (out / CONFIG["files"][k]).unlink(missing_ok=True)
        (out / "rfold_init.json").unlink(missing_ok=True)
    write(out, rec)
    return rec


def write(out, rec):
    p = Path(out) / CONFIG["record"]
    t = p.with_name(p.name + ".tmp")
    t.write_text(json.dumps(rec, indent=1) + "\n")
    os.replace(t, p)


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def vouch(out, js):
    rec = read(out)
    if rec is None:
        return
    h = sha256(js)
    if h not in rec.setdefault("sha256", []):
        rec["sha256"].append(h)
        write(out, rec)


def trusted(out, js):
    rec = read(out)
    if not rec or not rec.get("sha256"):
        return False
    if rec.get("netlist") == "folded" and (rec.get("check") or {}).get("verdict") != "proven":
        return False
    try:
        return sha256(js) in rec["sha256"]
    except OSError:
        return False


def read(out):
    try:
        return json.loads((Path(out) / CONFIG["record"]).read_text())
    except (OSError, ValueError):
        return None


def line(rec, kept="the unfolded netlist is kept", who="reset_fold"):
    if rec is None:
        return f"{who}: no record"
    nets = rec.get("nets") or {}
    extra = []
    if rec.get("iob_guarded"):
        extra.append(f"{rec['iob_guarded']} input-register candidates left alone")
    if rec.get("xdc_excluded"):
        extra.append(f"{rec['xdc_excluded']} left alone for an XDC -through")
    if rec.get("init_skipped"):
        extra.append(f"{len(rec['init_skipped'])} left out for their power-up value (INIT guard)")
    head = (f"{who}: {rec.get('folded', 0)} flip-flop(s) folded on {len(nets)} set / reset net(s) "
            f"({rec.get('candidates', 0)} candidates, N = {rec.get('n')}" + "".join(f"; {x}" for x in extra) + ")")
    c = rec.get("check") or {}
    v = c.get("verdict")
    if v == "skipped":
        return head + "; nothing folded: " + ("the netlist without the fold step is used" if kept ==
                                              "the unfolded netlist is kept" else kept)
    if v == "starved":
        return head + (f"; WARNING: in-build check STARVED: {c.get('why')}; fold not applied, {kept} (the build goes "
                       f"on; run it again on a less loaded machine to get the folded netlist)")
    if v == "timeout":
        return head + f"; in-build check TIMED OUT: {c.get('why')}; fold not applied, {kept}"
    if v == "proven":
        e = c.get("equiv") or {}
        return head + (f"; in-build check proven in {c.get('secs')} s ({c.get('cpu_s', '?')} s CPU of "
                       f"{c.get('timeout_s', '?')}; {e.get('proven', '?')} $equiv, "
                       f"{(c.get('init') or {}).get('bits', '?')} power-up bits equal)")
    return head + f"; in-build check {v}: {c.get('why')}; fold not applied, {kept}"


def reason(rec):
    if rec is None:
        return "no fold record"
    if rec.get("netlist") == "folded":
        return None
    c = rec.get("check") or {}
    v = c.get("verdict")
    if v == "skipped":
        return "nothing folds"
    if v == "timeout":
        return f"fold not applied: check exceeded its bound ({c.get('timeout_s')} s CPU)"
    if v == "starved":
        return "fold not applied: check starved (wall bound, machine overloaded)"
    return f"fold not applied: check {v}: {c.get('why')}"


def main(argv):
    if len(argv) >= 3 and argv[0] == "check":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import build_openxc7
        r = check(argv[1], argv[2], build_openxc7.tool("yosys"))
        print(json.dumps(r, indent=1))
        return 0 if r["verdict"] == "proven" else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
