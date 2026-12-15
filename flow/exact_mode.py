"""Import mode of an exact-import result (vivado/build_rte.tcl output dir), and a guard against tables that pair results
of different modes.

Modes, from the output (import_mode.txt, place_log.txt, verify_place.txt, verify_all.txt, slack.txt, status.txt):
  old         no xf / lr lines: place_cell in the old order (plain names imported before 2026-11-15)
  xf          "xf_round" lines, "placed N failed 0", no macro_fail / macro_bel / missing lines, verify_place.txt
              "SUMMARY moved 0" (flow/exact_xf.sh xf_ / xrf_ names, RTE_XF=1)
  xr          as xf, plus exactly one "lr_placed N lr_failed 0" and verify_all.txt "moved 0 unlisted 0 missing 0"
              (flow/exact_lr.py xr_ names; the default of flow/exact_src.py from 2026-11-15)
  full        a full import (names *_full_exact / *_tmrf_exact, or full_import.tcl's place_log lines): its own class
  incomplete  a finished result that is none of the above: status.txt not "rc 0", route_error.txt, an xf / lr import
              that misses a condition above, a place_log.txt without its "placed N failed M lockpins K" line, slack.txt
              without place_log.txt (and not a vref import), slack.txt without status.txt for more than 4 hours
              (a killed import; measured slack -> status gap: median 93 s, max 8896 s)
  None        no slack.txt (not run, running, or failed before timing), a vref import (Vivado's own placement:
              import_mode.txt, written by build_rte.tcl from 2026-11-15, or the source's mode.txt)
A result with slack.txt and no status.txt yet (the import is still writing its reports) is classified from its files
like a finished one: place_log, verify_place and verify_all are written before slack.txt.
seen(DIR) ignores None and full, stops (exit 3) at once on incomplete, and stops when two results of one process are
not compatible: the same mode, or xf with an xr that placed 0 LUT-RAM macro cells (no RAM64M / RAM64X1S / RAM256X1S in
the design: the Tcl path is xf's, the results are identical).

Tcl provenance (since branch rtecopy): every launcher sources build_rte.tcl / full_import.tcl / mux_group.tcl from a
per-run directory (flow/tcl_stage.sh) and the Tcl copies that directory's tcl_md5.txt into each result. seen() also
stops when two results of one process sourced different Tcl versions, after mapping each to its canonical form with
TCL_EQUIV (versions shown to behave identically); a result without tcl_md5.txt (made before rtecopy) is "unrecorded":
two unrecorded results pass, a recorded and an unrecorded one stop unless EXACT_TCL_UNRECORDED=1.
flow/tcl_fingerprint.py writes an inferred tcl_md5.txt for an old result from the script echo in its Vivado log.

O6-exit description of a full import (fimp_desc): one full_import.tcl md5 gives several descriptions, chosen by the
environment, so for a full import the description is part of the Tcl key ("desc:v2", "desc:v1", "desc:X-free",
"desc:X-pins", "desc:X", "desc:?") and tcl_pair_check also refuses two full imports of different descriptions when
either side is unrecorded:
  fimp-v2                     the default since the fimp-v2 merge: a 6LUT output's xMUX exit by the tile pip
  fimp-v1 (site-pip O6 exit)  FIMP_O6EXIT=site, and EVERY full import made before the fimp-v2 merge
  X free pins / X our pins    FIMP_ROUTES=free / 0 (placement-faithful, the reference router routes); our-pins X keeps
                              the site-pip O6 exit (surcharge), free-pin X has the router's own form
Read from fimp_desc.txt (written by full_import.tcl from the fimp-v2 merge on); for older results derived from
verdict.txt: the token o6exit_tile_nets = fimp-v2 (branch impm opt-in imports), FAITHFUL_PLACEMENT / o6exit_tile_ignored
or a tag fimpf* / fimpx* = X, else fimp-v1. Rules: never compare v1 with v2 (re-import both sides); the routing loss
of a fimp-v2 import is measured against the free-pin X only (flow/fimp_cmp.py); the split / composed-pair paths are
fimp-v1 only (flow/fimp_compose.py, flow/fimp_merge.py refuse fimp-v2).

  python3 flow/exact_mode.py DIR...   prints the mode of each result
  python3 flow/exact_mode.py --tcl DIR...   prints the Tcl versions (canonical) of each result
  python3 flow/exact_mode.py --desc DIR...  prints the O6-exit description label of each full import
"""
import os
import re
import sys
import time
from pathlib import Path

SKIP = re.compile(r"_(full|tmrf)_exact$")
PLACED = re.compile(r"^\s*placed (\d+) failed (\d+) lockpins (\d+)(.*)$", re.M)
BADLINE = re.compile(r"^\s*(macro_fail|macro_bel|missing|lr_fail|lr_missing) ", re.M)
STALE_S = 4 * 3600
_seen = {}
_seen_tcl = {}
TCL_EQUIV = {
    frozenset({"build_rte.tcl:63bedc0d"}): frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"build_rte.tcl:3db2bf90", "mux_group.tcl:0496b981"}):
        frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:8cc58ea2", "mux_group.tcl:0496b981"}):
        frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}),
    frozenset({"build_rte.tcl:6d7e7dfa", "mux_group.tcl:94ace6ae"}):
        frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:8cc58ea2", "mux_group.tcl:94ace6ae"}):
        frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:d8de6479", "mux_group.tcl:94ace6ae"}):
        frozenset({"full_import.tcl:af91f048", "mux_group.tcl:94ace6ae"}),
}
TCL_CLASSES = {
    frozenset({"full_import.tcl:1913546b", "mux_group.tcl:94ace6ae"}):
        "full import, O6-exit description by FIMP_O6EXIT: default fimp-v2, site = fimp-v1",
    frozenset({"full_import.tcl:953df86d", "mux_group.tcl:94ace6ae"}):
        "full import, branch impm, opt-in FIMP_O6EXIT=tile",
    frozenset({"full_import.tcl:0a1a6a24", "mux_group.tcl:94ace6ae"}):
        "full import, branch impm, opt-in FIMP_O6EXIT=tile",
    frozenset({"full_import.tcl:af91f048", "mux_group.tcl:94ace6ae"}):
        "full import, multi-root nets chained (fimp-v1 default before the fimp-v2 merge)",
    frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}): "full import, old class (one root per split net)",
}
DESC_LABEL = {"v2": "fimp-v2", "v1": "fimp-v1 (site-pip O6 exit)", "X-free": "X free pins",
              "X-pins": "X our pins (site-pip O6 exit)", "X": "X (form not recorded)", "?": "description unknown"}


def _text(f):
    b = f.read_bytes()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", errors="replace")
    return b.decode("utf-8-sig", errors="replace")


def _vref(d):
    im = d / "import_mode.txt"
    if im.exists():
        return _text(im).split()[1:2] in (["vref"], ["vref_po"])
    src = d.parent.parent.parent / "designs" / "exact" / d.name / "mode.txt"
    return src.exists() and src.read_text().strip().startswith("vref")


def mode(d):
    """(mode, LUT-RAM macro cells placed by the import, reason)"""
    d = Path(d)
    if SKIP.search(d.name):
        return "full", 0, "full import (name)"
    sl, st = d / "slack.txt", d / "status.txt"
    if not sl.exists():
        return None, 0, "no slack.txt"
    if not st.exists():
        if time.time() - sl.stat().st_mtime > STALE_S:
            return "incomplete", 0, "slack.txt without status.txt for more than 4 hours"
    elif not _text(st).startswith("rc 0"):
        return "incomplete", 0, "status " + _text(st).split("\n", 1)[0].strip()
    if _vref(d):
        return None, 0, "vref"
    if (d / "route_error.txt").exists():
        return "incomplete", 0, "route_error.txt"
    f = d / "place_log.txt"
    if not f.exists():
        return "incomplete", 0, "slack.txt without place_log.txt"
    txt = _text(f)
    pl = PLACED.findall(txt)
    if "unplaced_before_place_design" in txt or re.search(r"^\s*placed_after_sitepips ", txt, re.M):
        return "full", 0, "full import (place_log)"
    if not pl:
        return "incomplete", 0, "place_log.txt without its final placed line"
    if len(pl) > 1:
        return "incomplete", 0, f"{len(pl)} placed lines"
    failed = int(pl[-1][1])
    xf = re.search(r"^\s*xf_round ", txt, re.M) is not None
    lr = re.findall(r"^\s*lr_placed (\d+) lr_failed (\d+)", txt, re.M)
    if not xf and not lr:
        return "old", 0, ""
    bad = BADLINE.findall(txt)
    n = int(lr[0][0]) if lr else 0
    if failed or bad:
        return "incomplete", n, f"{failed} refused cells, {len(bad)} macro_fail / missing lines"
    vp = d / "verify_place.txt"
    m = re.search(r"SUMMARY moved (\d+)", _text(vp)) if vp.exists() else None
    if not xf or not m or int(m.group(1)):
        return "incomplete", n, "lr without xf" if not xf else f"verify_place {'moved ' + m.group(1) if m else 'missing'}"
    if not lr:
        return "xf", 0, ""
    if len(lr) > 1:
        return "incomplete", 0, f"{len(lr)} lr_placed lines"
    if int(lr[0][1]):
        return "incomplete", n, f"xr with {lr[0][1]} failed LUT-RAM macros"
    va = d / "verify_all.txt"
    m = re.search(r"SUMMARY checked (\d+) moved (\d+) unlisted (\d+) missing (\d+)", _text(va)) if va.exists() else None
    if not m:
        return "incomplete", n, "xr without verify_all.txt SUMMARY"
    if int(m.group(2)) or (int(m.group(3)) or int(m.group(4))) and not _escape_artefact(d, _text(va)):
        return "incomplete", n, f"xr verify_all moved {m.group(2)} unlisted {m.group(3)} missing {m.group(4)}"
    return "xr", n, ""


def _src_place(d):
    want = {}
    src = d.parent.parent.parent / "designs" / "exact" / d.name
    for f in ("place.txt", "macros.txt", "macros_lr.txt", "io_lr.txt"):
        p = src / f
        if not p.exists():
            continue
        for ln in _text(p).splitlines():
            mm = re.match(r"^\{(.*?)\}\s+(.*)$", ln.strip())
            if not mm:
                continue
            if f in ("place.txt", "io_lr.txt"):
                want[mm.group(1)] = mm.group(2).split()[0]
            else:
                rest = re.findall(r"\{(.*?)\}\s+(\S+)", mm.group(2))
                for sub, loc in rest:
                    want[f"{mm.group(1)}/{sub}"] = loc
    return want


def _escape_artefact(d, va):
    """verify_all.txt of build_rte.tcl before 2026-11-15 keyed its table by the name string: a cell whose Vivado NAME
    carries an escaped backslash (DSP48E1 '$flatten\\\\u_cpu.\\\\...') was counted once UNLISTED and once MISSING. True
    when every UNLISTED cell is such a MISSING name and sits where the source's place.txt / macros put it."""
    unl = [ln.split(None, 1)[1].rsplit(None, 2) for ln in va.splitlines() if ln.startswith("UNLISTED ")]
    mis = [ln.split(None, 1)[1].strip() for ln in va.splitlines() if ln.startswith("MISSING ")]
    m = re.search(r"unlisted (\d+) missing (\d+)", va)
    if not unl or len(unl) != len(mis) or int(m.group(1)) != len(unl) or int(m.group(2)) != len(mis):
        return False
    want = _src_place(d)
    if not want:
        return False
    for name, _ref, loc in unl:
        n1 = name.replace("\\\\", "\\")
        if n1 not in mis or n1 not in want:
            return False
        w = want[n1]
        if (loc if "/" in w else loc.split("/")[0]) != w:
            return False
        mis.remove(n1)
    return not mis


def tcl_key(d):
    """canonical frozenset of 'file:md5[:8]' of the Tcl files a result sourced (tcl_md5.txt), None if unrecorded"""
    f = Path(d) / "tcl_md5.txt"
    if not f.exists():
        return None
    key = set()
    for ln in _text(f).splitlines():
        p = ln.split()
        if len(p) >= 2 and not ln.startswith("#"):
            key.add(f"{p[1].lstrip('*')}:{p[0][:8]}")
    key = frozenset(key)
    key = TCL_EQUIV.get(key, key)
    if any(k.startswith("full_import.tcl:") for k in key):
        key = key | {f"desc:{fimp_desc(d)[0]}"}
    return key


def fimp_desc(d):
    """(code, label) of a full import's O6-exit description: fimp_desc.txt, else derived from verdict.txt (docstring)"""
    d = Path(d)
    f = d / "fimp_desc.txt"
    if f.exists():
        lab = (_text(f).strip().splitlines() or [""])[0].strip()
        code = {v: k for k, v in DESC_LABEL.items()}.get(lab)
        return (code, lab) if code else ("?", f"description unknown ({lab})")
    v = d / "verdict.txt"
    if not v.exists():
        return "?", DESC_LABEL["?"]
    lines = _text(v).splitlines() + ["", ""]
    if (lines[0].startswith("FAITHFUL_PLACEMENT") or re.search(r"\bo6exit_tile_ignored\b", lines[1])
            or re.search(r"_fimp[fx]\d*$", d.name)):
        code = "X-free" if re.search(r"_fimpf\d*$", d.name) else "X-pins" if re.search(r"_fimpx\d*$", d.name) else "X"
        return code, DESC_LABEL[code]
    if re.search(r"\bo6exit_tile_nets\b", lines[1]):
        return "v2", DESC_LABEL["v2"]
    return "v1", DESC_LABEL["v1"]


def is_full(d):
    """a full import result (has fimp_desc.txt or verdict.txt)"""
    return (Path(d) / "fimp_desc.txt").exists() or (Path(d) / "verdict.txt").exists()


def tcl_pair_check(a, b):
    """(ok, note) for two results that a table compares: ok when both sourced the same Tcl (after TCL_EQUIV) or both
    are unrecorded; a recorded / unrecorded pair is ok only with EXACT_TCL_UNRECORDED=1 (note says so). Two full
    imports of different O6-exit descriptions (fimp_desc) are never ok, whatever their Tcl."""
    if is_full(a) and is_full(b) and fimp_desc(a)[0] != fimp_desc(b)[0]:
        return False, (f"different O6-exit descriptions (fimp-v1, fimp-v2 and the X forms are never compared with "
                       f"each other; re-import both sides in one description):\n"
                       f"  {a}: {fimp_desc(a)[1]}\n  {b}: {fimp_desc(b)[1]}")
    ka, kb = tcl_key(a), tcl_key(b)
    if ka == kb:
        return True, ""
    if None in (ka, kb) and os.environ.get("EXACT_TCL_UNRECORDED") == "1":
        return True, (f"NOTE EXACT_TCL_UNRECORDED=1: {a} ({tcl_label(ka)}) paired with {b} ({tcl_label(kb)})")
    return False, (f"different Tcl versions:\n  {a}: {tcl_label(ka)}\n  {b}: {tcl_label(kb)}\n"
                   f"(not in TCL_EQUIV; an unrecorded side: flow/tcl_fingerprint.py --write, or EXACT_TCL_UNRECORDED=1)")


def tcl_label(k):
    if k is None:
        return "unrecorded"
    files = frozenset(x for x in k if not x.startswith("desc:"))
    desc = [DESC_LABEL.get(x[5:], x[5:]) for x in k if x.startswith("desc:")]
    return (" + ".join(sorted(files)) + (f" ({TCL_CLASSES[files]})" if files in TCL_CLASSES else "")
            + "".join(f" [{x}]" for x in desc))


def compatible(a, b):
    if "incomplete" in (a[0], b[0]):
        return False
    if a[0] == b[0]:
        return True
    if {a[0], b[0]} == {"xf", "xr"}:
        return (a if a[0] == "xr" else b)[1] == 0
    return False


def label(m):
    if m[0] is None:
        return f"- ({m[2]})"
    s = m[0] + (f" ({m[1]} LUT-RAM cells placed by the import)" if m[0] == "xr" and m[1] else "")
    return s + (f": {m[2]}" if m[2] else "")


def _stop(msg):
    sys.stderr.write(f"\nERROR exact_mode: {msg}\nRe-import in one mode (flow/exact_lr.py --run NAME -> xr_NAME, "
                     f"flow/exact_xf.sh --run NAME -> xf_NAME) and read those names; never mix modes.\n")
    sys.exit(3)


def seen(d):
    d = Path(d)
    m = mode(d)
    if m[0] in (None, "full"):
        return None
    if m[0] == "incomplete":
        _stop(f"this table reads an import that is not a complete result:\n  {d}: {label(m)}")
    for o, om in _seen.items():
        if not compatible(m, om):
            _stop(f"this table pairs exact imports of different modes:\n  {o}: {label(om)}\n  {d}: {label(m)}")
    k = tcl_key(d)
    for o, ok in _seen_tcl.items():
        if k != ok and not (os.environ.get("EXACT_TCL_UNRECORDED") == "1" and None in (k, ok)):
            _stop(f"this table pairs imports that sourced different Tcl versions:\n  {o}: {tcl_label(ok)}\n"
                  f"  {d}: {tcl_label(k)}\n(an unrecorded side: flow/tcl_fingerprint.py, or EXACT_TCL_UNRECORDED=1)")
    _seen[str(d)] = m
    _seen_tcl[str(d)] = k
    return m[0]


def main():
    if sys.argv[1:2] == ["--tcl"]:
        for a in sys.argv[2:]:
            print(f"{a}\t{tcl_label(tcl_key(a))}")
        return
    if sys.argv[1:2] == ["--desc"]:
        for a in sys.argv[2:]:
            print(f"{a}\t{fimp_desc(a)[1]}")
        return
    for a in sys.argv[1:]:
        print(f"{a}\t{label(mode(a))}")


if __name__ == "__main__":
    main()
