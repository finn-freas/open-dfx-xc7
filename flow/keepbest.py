import json
import re

FMAX_RE = r"Max frequency for clock\s+'([^']+)': ([\d.]+) MHz \((?:PASS|FAIL) at ([\d.]+) MHz\)"
HOLD_VERDICT_RE = r"Hold-fix verdict: (\d+) hold violation"
HOLD_LINE = "Hold/min time violation for clock"
PAIR_FMAX_RE = r"Max frequency for\s+(?!clock\s)(.+?)\s+->\s+(.+?)\s*: ([\d.]+) MHz \((PASS|FAIL|NOT SIGNED OFF) at ([\d.]+) MHz\)"
PAIR_DELAY_RE = (r"Max delay for\s+(?!set_)([^(]+?)\s+->\s+([^(]+?)\s*: (-?[\d.]+) ns \((PASS|FAIL|NOT SIGNED OFF) at "
                 r"requirement (-?[\d.]+) ns")


def pair_line(ln):
    return bool(re.search(PAIR_FMAX_RE, ln) or (re.search(PAIR_DELAY_RE, ln) and "(worst at" not in ln))


def pair_misses(text):
    last = {}
    for ln in text.splitlines():
        m = re.search(PAIR_FMAX_RE, ln)
        if m:
            a, b, f, v, t = m.groups()
            last[f"{a.strip()} -> {b.strip()}"] = (v, float(f) / float(t) if float(t) > 0 else 0.0,
                                                   f"{float(f):.2f} MHz, target {float(t):.2f} MHz")
            continue
        m = re.search(PAIR_DELAY_RE, ln)
        if m and "(worst at" not in ln:
            a, b, dl, v, rq = m.groups()
            dl, rq = float(dl), float(rq)
            last[f"{a.strip()} -> {b.strip()}"] = (v, rq / dl if rq > 0 and dl > 0 else 0.0,
                                                   f"{dl:.2f} ns, requirement {rq:.2f} ns")
    return {k: (r, w) for k, (v, r, w) in last.items() if v == "FAIL"}


def parse_log(text):
    clocks = {c: (float(f), float(t)) for c, f, t in re.findall(FMAX_RE, text)}
    score = min(f / t for f, t in clocks.values()) if clocks else None
    pairs = pair_misses(text) if clocks else {}
    if pairs:
        score = min([score] + [r for r, _ in pairs.values()])
    verdict = re.findall(HOLD_VERDICT_RE, text)
    hold = int(verdict[-1]) if verdict else text.count(HOLD_LINE)
    met = score is not None and score >= 1.0 and not pairs
    return score, {c: f for c, (f, _) in clocks.items()}, met, hold


def status(text, rc):
    if rc == 0:
        return "clean"
    for ln in text.splitlines():
        if re.search(FMAX_RE, ln) and "->" not in ln:
            continue
        if pair_line(ln):
            continue
        low = ln.lower()
        if "hold" in low and ("violation" in low or "hold-fix" in low or "after hold" in low):
            continue
        if ln.startswith("ERROR:") or "(FAIL at" in ln:
            return "other"
    score, _, met, hold = parse_log(text)
    return "timing" if (not met or hold > 0) else "other"


def rank(variants):
    fin = [v for v in variants if v["ok"] and v.get("status", "clean") != "other"]
    clean = any(v["hold_violations"] == 0 for v in fin)

    def key(i):
        v = variants[i]
        hold = (v["hold_violations"] > 0) if clean else v["hold_violations"]
        score = v["score"] if v["score"] is not None else float("-inf")
        return (v.get("status", "clean") == "other", hold, not v["met"], -score, v["seed"], i)

    order = sorted((i for i, v in enumerate(variants) if v["ok"]), key=key)
    for v in variants:
        v["dq"] = bool(v["ok"] and clean and v["hold_violations"] > 0 and v.get("status", "clean") != "other")
        v["rank"] = None
    for n, i in enumerate(order):
        variants[i]["rank"] = n + 1
    return [variants[i] for i in order]


KEYS = ("keep_best", "keep_best_seeds", "keep_best_synth", "keep_best_jobs")
SYNTH_VARIANTS = ("timing", True)


def log_finished(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            lines = [x.strip() for x in f.read().decode(errors="replace").splitlines() if x.strip()]
    except OSError:
        return False
    return bool(lines) and lines[-1] == "Info: Program finished normally."


TIMING_MISS_RC = 3


def miss_only(text, rc):
    score, _, met, hold = parse_log(text)
    return rc != 0 and score is not None and not met and hold == 0 and status(text, rc) == "timing"


def timing_miss(d, fasm, rc_file="nextpnr.rc", log="nextpnr.log"):
    try:
        rc = int((d / rc_file).read_text().strip())
    except (OSError, ValueError):
        return None
    if rc == 0 or not fasm.exists() or not log_finished(d / log):
        return None
    text = (d / log).read_text(errors="ignore")
    if not miss_only(text, rc):
        return None
    clocks = {c: (float(f), float(t)) for c, f, t in re.findall(FMAX_RE, text)}
    return {"clocks": clocks, "pairs": pair_misses(text), "score": parse_log(text)[0]}


def miss_warning(miss):
    bad = sorted((f / t, f"clock '{c}'", f"achieved {f:.2f} MHz, target {t:.2f} MHz")
                 for c, (f, t) in miss["clocks"].items() if f < t)
    bad += sorted((r, f"clock pair {p}", w) for p, (r, w) in miss.get("pairs", {}).items())
    bad.sort(key=lambda x: x[0])
    _, where, what = bad[0]
    if len(miss["clocks"]) > 1 or where.startswith("clock pair"):
        what += f", {where}" + (f"; {len(bad) - 1} more clock(s) missed" if len(bad) > 1 else "")
    return f"CRITICAL WARNING: timing not met ({what}); bitstream written anyway"


def parse_keys(build, seed):
    vals = {k: build.pop(k) for k in KEYS if k in build}
    n = vals.get("keep_best", 1)
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"[build] keep_best must be an integer >= 2 (1 or absent: one build), not {n!r}")
    others = [k for k in KEYS[1:] if k in vals]
    if n == 1:
        if others:
            raise ValueError(f"[build] {others[0]} needs keep_best >= 2")
        return None
    seeds = vals.get("keep_best_seeds")
    if seeds is None:
        seeds = [seed + i for i in range(n)]
    elif (not isinstance(seeds, list) or not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0
                                                  for x in seeds) or len(set(seeds)) != len(seeds)):
        raise ValueError(f"[build] keep_best_seeds must be a list of distinct integers >= 0, not {seeds!r}")
    elif len(seeds) != n:
        raise ValueError(f"[build] keep_best_seeds has {len(seeds)} seeds but keep_best = {n}")
    synth = vals.get("keep_best_synth", False)
    if not isinstance(synth, bool):
        raise ValueError(f"[build] keep_best_synth must be true or false, not {synth!r}")
    jobs = vals.get("keep_best_jobs", 2)
    if isinstance(jobs, bool) or not isinstance(jobs, int) or jobs < 1:
        raise ValueError(f"[build] keep_best_jobs must be an integer >= 1, not {jobs!r}")
    return {"n": n, "seeds": seeds, "synth": synth, "jobs": jobs}


def synth_variants(setting):
    return [setting] + [m for m in SYNTH_VARIANTS if m != setting]


def variant_name(setting):
    return {True: "depth", False: "stock"}.get(setting, setting)


def write_report(path, variants, winner, extra=None):
    doc = {"selected_by": "own post-route timer (nextpnr): all constraints met, then worst clock Fmax / target, "
                          "hold violations left by the hold fix disqualify; no Vivado involved",
           "winner": winner, "variants": variants}
    doc.update(extra or {})
    path.write_text(json.dumps(doc, indent=1) + "\n")
