"""keep_best: ranking of build variants (seed x synthesis mapping) by their own post-route result, log parsing, report.

Rank: a variant that finished (nextpnr wrote its outputs and a timing report) beats one that did not; a variant
whose nextpnr exit status is non-zero for a reason other than a missed clock constraint or hold violations (status
"other") ranks after every other finished variant; hold violations left after the hold fix disqualify a variant
unless every remaining variant has them (then fewest wins); all clocks met beats not met; then the higher
worst-clock Fmax / target (the minimum over the clocks of achieved / constraint, a ratio, not a slack); ties go to
the lowest seed, then the earlier variant."""
import json
import re

FMAX_RE = r"Max frequency for clock\s+'([^']+)': ([\d.]+) MHz \((?:PASS|FAIL) at ([\d.]+) MHz\)"
HOLD_VERDICT_RE = r"Hold-fix verdict: (\d+) hold violation"
HOLD_LINE = "Hold/min time violation for clock"


def parse_log(text):
    """(score, {clock: fmax}, met, hold) of a nextpnr log: score = worst Fmax / target over the clocks (last report
    per clock), None without a timing report; hold = violations left by the hold fix (the last verdict), else the
    number of hold violation reports when there was no hold fix."""
    clocks = {c: (float(f), float(t)) for c, f, t in re.findall(FMAX_RE, text)}
    score = min(f / t for f, t in clocks.values()) if clocks else None
    verdict = re.findall(HOLD_VERDICT_RE, text)
    hold = int(verdict[-1]) if verdict else text.count(HOLD_LINE)
    met = score is not None and score >= 1.0
    return score, {c: f for c, (f, _) in clocks.items()}, met, hold


def status(text, rc):
    """"clean" (exit 0), "timing" (non-zero exit explained only by a missed clock constraint and / or hold violations)
    or "other" (any other error: a failed max-delay or cross-clock check, an ERROR line, an unexplained exit)."""
    if rc == 0:
        return "clean"
    for ln in text.splitlines():
        if re.search(FMAX_RE, ln) and "->" not in ln:
            continue
        low = ln.lower()
        if "hold" in low and ("violation" in low or "hold-fix" in low or "after hold" in low):
            continue
        if ln.startswith("ERROR:") or "(FAIL at" in ln:
            return "other"
    score, _, met, hold = parse_log(text)
    return "timing" if (not met or hold > 0) else "other"


def rank(variants):
    """variants: dicts with ok, met, score, hold_violations, seed. Returns (ordered best first, disqualified ids): each variant
    gets "dq" (hold-disqualified) and "rank" (1 = winner, None for a variant that did not finish)."""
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
    """Whether a nextpnr log ends with its normal footer (the run was not cut off)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            lines = [x.strip() for x in f.read().decode(errors="replace").splitlines() if x.strip()]
    except OSError:
        return False
    return bool(lines) and lines[-1] == "Info: Program finished normally."


def parse_keys(build, seed):
    """The keep_best keys of a [build] table (removed from it): {"n", "seeds", "synth", "jobs"}, or None when keep_best
    is absent or 1. Raises ValueError with the message to show."""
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
    """The synth_depth values to build: the project's own setting, then the timing and depth mapping where they differ."""
    return [setting] + [m for m in SYNTH_VARIANTS if m != setting]


def variant_name(setting):
    return {True: "depth", False: "stock"}.get(setting, setting)


def write_report(path, variants, winner, extra=None):
    doc = {"selected_by": "own post-route timer (nextpnr): all constraints met, then worst clock Fmax / target, "
                          "hold violations left by the hold fix disqualify; no Vivado involved",
           "winner": winner, "variants": variants}
    doc.update(extra or {})
    path.write_text(json.dumps(doc, indent=1) + "\n")
