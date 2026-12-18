"""Score a triager against a hand-labeled set of issues.

    python -m triage eval                 # Claude (needs ANTHROPIC_API_KEY)
    python -m triage eval --keywords      # rule-based baseline, no key needed
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .models import Issue, RepoContext

DEFAULT_EVAL = Path(__file__).resolve().parent.parent / "evals" / "ledgerly.json"
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def load_eval(path: Path = DEFAULT_EVAL) -> tuple[RepoContext, list[tuple[Issue, dict]]]:
    spec = json.loads(path.read_text())
    issues = [(Issue(number=i["number"], title=i["title"], body=i["body"]), i["expected"]) for i in spec["issues"]]
    ctx = RepoContext(name=spec["repo"], labels=spec["labels"], owners=spec["owners"],
                      recent_issues=[issue for issue, _ in issues])
    return ctx, issues


def evaluate(triager, path: Path = DEFAULT_EVAL, on_progress=None) -> dict:
    ctx, cases = load_eval(path)
    hits = Counter()
    rows = []
    for issue, expected in cases:
        d = triager.triage(issue, ctx)
        got_priority_off = abs(PRIORITY_RANK[d.priority] - PRIORITY_RANK[expected["priority"]])
        row = {
            "number": issue.number,
            "category": d.category == expected["category"],
            "priority_exact": got_priority_off == 0,
            "priority_within_1": got_priority_off <= 1,
            "area": d.area == expected["area"],
            # A missed P0 is the most expensive mistake a triager can make
            "p0_missed": expected["priority"] == "P0" and d.priority != "P0",
            "duplicate": d.duplicate_of == expected.get("duplicate_of"),
        }
        hits.update(k for k, v in row.items() if v is True)
        rows.append({**row, "predicted": d.model_dump(include={"category", "priority", "area", "duplicate_of"}),
                     "expected": expected})
        if on_progress:
            on_progress(issue, d)

    n = len(cases)
    n_p0 = sum(1 for _, e in cases if e["priority"] == "P0")
    return {
        "triager": triager.name,
        "issues": n,
        "category_accuracy": round(hits["category"] / n, 3),
        "priority_exact": round(hits["priority_exact"] / n, 3),
        "priority_within_1": round(hits["priority_within_1"] / n, 3),
        "area_accuracy": round(hits["area"] / n, 3),
        "duplicate_accuracy": round(hits["duplicate"] / n, 3),
        "p0_recall": round(1 - hits["p0_missed"] / n_p0, 3) if n_p0 else None,
        "rows": rows,
    }
