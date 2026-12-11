#!/usr/bin/env python3
"""
KurisuBench KB-EA-01 v1.0 -- score.py

Reads result.json files (one per model run), scores them with the KB-EA-01
rubric (compile 30 / spec 30 / result 20 / effort & cost 20) and writes the
weekly CSV. Optionally writes a Markdown leaderboard and puts the scores back
into each result.json.

Standard library only (Python 3.9+).
Exit code: 0 = ok, 2 = a result.json is missing data or still has REVIEW.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

# ---------------------------------------------------------------------------
# RUBRIC (KB-EA-01 v1.0) -- change here and bump the task version.
# ---------------------------------------------------------------------------
MAX_TRIES = 5
COMPILE_CLEAN = 30          # 0 errors, 0 warnings
COMPILE_WARNINGS = 25       # 0 errors, warnings left
SPEC_POINTS_EACH = 10
RESULT_MAX = 20
TRIES_POINTS = {1: 10, 2: 7, 3: 4, 4: 2, 5: 1}
TIME_BANDS = [(120, 5), (300, 4), (600, 3), (1200, 2)]          # seconds -> points, else 1
COST_BANDS = [(0.05, 5), (0.20, 4), (0.50, 3), (1.00, 2)]        # USD -> points, else 1
TIE_GAP = 5

CSV_COLUMNS = ["week", "model_display", "model_id", "total", "compile", "spec", "result",
               "effort_cost", "tries_to_compile", "spec_passed", "agreement", "time_sec",
               "cost_usd", "biggest_fail", "dnf", "cost_na"]


def half_up(x: float) -> int:
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def band(value: float, bands, floor: int = 1) -> int:
    for limit, pts in bands:
        if value <= limit:
            return pts
    return floor


class DataError(Exception):
    pass


def is_dnf(r: dict) -> bool:
    t = r.get("tries_to_compile")
    if t in (None, "DNF", "dnf"):
        return True
    try:
        t = int(t)
    except (TypeError, ValueError):
        return True
    if t < 1 or t > MAX_TRIES:
        return True
    log = r.get("compile_log") or []
    last = next((e for e in log if int(e.get("try", -1)) == t), None)
    return bool(last and int(last.get("errors", 0)) > 0)


def score(r: dict) -> dict:
    name = r.get("model_display", "?")
    if is_dnf(r):
        return {"compile": 0, "spec": 0, "result": 0, "effort_cost": 0, "total": 0,
                "dnf": True, "cost_na": r.get("cost_usd") is None, "spec_passed": 0}

    tries = int(r["tries_to_compile"])
    log = r.get("compile_log") or []
    last = next((e for e in log if int(e.get("try", -1)) == tries), None)
    if last is None:
        raise DataError(f"{name}: compile_log has no entry for try {tries}")
    compile_pts = COMPILE_CLEAN if int(last.get("warnings", 0)) == 0 else COMPILE_WARNINGS

    sc = r.get("spec_checks") or {}
    vals = [sc.get(k) for k in ("SC1", "SC2", "SC3")]
    if any(v == "REVIEW" for v in vals):
        raise DataError(f"{name}: a spec check is still REVIEW -- set it to true or false")
    if any(v is None for v in vals):
        raise DataError(f"{name}: spec_checks SC1-SC3 missing (run check_trades.py --update-result)")
    passed = sum(1 for v in vals if v is True)
    spec_pts = passed * SPEC_POINTS_EACH

    mr = r.get("match_rate")
    if mr is None:
        raise DataError(f"{name}: match_rate missing (run check_trades.py with --reference)")
    result_pts = half_up(RESULT_MAX * float(mr))

    sec = r.get("time_to_working_code_sec")
    if sec is None:
        raise DataError(f"{name}: time_to_working_code_sec missing")
    tries_pts = TRIES_POINTS[tries]
    time_pts = band(float(sec), TIME_BANDS)
    cost = r.get("cost_usd")
    if cost is None:
        effort = half_up((tries_pts + time_pts) * 20 / 15)
    else:
        effort = tries_pts + time_pts + band(float(cost), COST_BANDS)

    total = compile_pts + spec_pts + result_pts + effort
    return {"compile": compile_pts, "spec": spec_pts, "result": result_pts,
            "effort_cost": effort, "total": total, "dnf": False,
            "cost_na": cost is None, "spec_passed": passed}


def row(r: dict, s: dict) -> dict:
    return {
        "week": r.get("week", ""),
        "model_display": r.get("model_display", ""),
        "model_id": r.get("model_id", ""),
        "total": s["total"], "compile": s["compile"], "spec": s["spec"],
        "result": s["result"], "effort_cost": s["effort_cost"],
        "tries_to_compile": "DNF" if s["dnf"] else r.get("tries_to_compile"),
        "spec_passed": s["spec_passed"],
        "agreement": r.get("match_rate", ""),
        "time_sec": r.get("time_to_working_code_sec", ""),
        "cost_usd": "" if r.get("cost_usd") is None else r.get("cost_usd"),
        "biggest_fail": r.get("biggest_fail", ""),
        "dnf": s["dnf"], "cost_na": s["cost_na"],
    }


def markdown(rows: list[dict]) -> str:
    week = rows[0]["week"] if rows else ""
    lines = [f"# KurisuBench KB-EA-01 -- {week}", "",
             "| # | Model | Score | Compile | Spec | Result | Effort & cost | Notes |",
             "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        notes = ", ".join(x for x, on in (("DNF", r["dnf"]), ("cost n/a", r["cost_na"])) if on)
        lines.append(f"| {i} | {r['model_display']} | {r['total']} | {r['compile']} | "
                     f"{r['spec']} | {r['result']} | {r['effort_cost']} | {notes} |")
    lines += ["", f"One run per model. Gaps under {TIE_GAP} points count as a tie."]
    return "\n".join(lines) + "\n"


def expand(patterns: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in patterns:
        hits = glob.glob(p, recursive=True)  # Windows shells do not expand * for us
        files += [Path(h) for h in (hits or [p])]
    return sorted(set(files))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="KurisuBench KB-EA-01 scoring")
    ap.add_argument("results", nargs="+", help='result.json files or patterns, e.g. "runs/2026-W51/*/result.json"')
    ap.add_argument("--out", type=Path, required=True, help="weekly CSV to write")
    ap.add_argument("--markdown", type=Path, help="also write a Markdown leaderboard")
    ap.add_argument("--write-scores", action="store_true", help="put the scores back into each result.json")
    a = ap.parse_args(argv)

    rows, errors = [], []
    for f in expand(a.results):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            s = score(r)
        except (OSError, json.JSONDecodeError, DataError, KeyError, ValueError) as e:
            errors.append(f"{f}: {e}")
            continue
        rows.append(row(r, s))
        if a.write_scores:
            r["scores"] = {k: s[k] for k in ("compile", "spec", "result", "effort_cost", "total")}
            f.write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")

    if errors:
        print("Not scored:", *errors, sep="\n  ", file=sys.stderr)
    rows.sort(key=lambda x: x["total"], reverse=True)

    with a.out.open("w", newline="", encoding="utf-8-sig") as f:  # -sig: opens cleanly in Excel
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {a.out}")
    if a.markdown:
        a.markdown.write_text(markdown(rows), encoding="utf-8")
        print(f"wrote {a.markdown}")
    for r in rows:
        print(f"  {r['total']:>3}  {r['model_display']}")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
