"""Command line.

    python -m triage run owner/repo                  # triage open issues, print a report (read-only)
    python -m triage run owner/repo --out triage.md  # also save the report
    python -m triage run owner/repo --apply          # add the suggested labels (needs GITHUB_TOKEN)
    python -m triage eval [--keywords]               # score against the hand-labeled eval set
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .evaluate import DEFAULT_EVAL, evaluate
from .github import GitHub, GitHubError, build_context
from .triagers import ClaudeTriager, KeywordTriager, TriageError

PRIORITY_ICON = {"P0": "🔴", "P1": "🟠", "P2": "🟡", "P3": "⚪"}


def pick_triager(force_keywords: bool):
    if force_keywords:
        return KeywordTriager()
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return ClaudeTriager()
    print("No ANTHROPIC_API_KEY set: using the keyword baseline. Set a key for Claude triage.\n", file=sys.stderr)
    return KeywordTriager()


def render_report(repo: str, results: list) -> str:
    lines = [f"# Triage report: {repo}", "", f"{len(results)} open issues, most urgent first.", "",
             "| | Issue | Category | Area | Owner | Labels | Confidence |", "|---|---|---|---|---|---|---|"]
    for issue, d in results:
        dup = f" (dup of #{d.duplicate_of})" if d.duplicate_of else ""
        lines.append(
            f"| {PRIORITY_ICON[d.priority]} {d.priority} | [#{issue.number}]({issue.url}) {issue.title}{dup} | {d.category} "
            f"| {d.area} | {('@' + d.suggested_owner) if d.suggested_owner else '-'} | {', '.join(d.labels) or '-'} "
            f"| {d.confidence:.0%} |"
        )
    lines += ["", "## Reasoning", ""]
    lines += [f"- **#{issue.number}**: {d.summary} {d.reasoning}" for issue, d in results]
    return "\n".join(lines) + "\n"


def cmd_run(args) -> int:
    gh = GitHub()
    if args.apply and not gh.token:
        print("--apply needs GITHUB_TOKEN with write access to the repo.", file=sys.stderr)
        return 2
    try:
        ctx = build_context(gh, args.repo)
        issues = gh.issues(args.repo, limit=args.limit)
    except GitHubError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    triager = pick_triager(args.keywords)
    results = []
    for issue in issues:
        try:
            results.append((issue, triager.triage(issue, ctx)))
        except TriageError as e:
            print(f"skipped #{issue.number}: {e}", file=sys.stderr)
    results.sort(key=lambda r: (r[1].priority, -r[1].confidence))

    report = render_report(args.repo, results)
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")

    if args.apply:
        # Human-in-the-loop by default: only labels are written, and only when you pass --apply.
        for issue, d in results:
            new = [l for l in d.labels if l not in issue.labels]
            if new and d.confidence >= args.min_confidence:
                gh.add_labels(args.repo, issue.number, new)
                print(f"labeled #{issue.number}: {', '.join(new)}")
    return 0


def cmd_eval(args) -> int:
    triager = pick_triager(args.keywords)
    result = evaluate(triager, args.file, on_progress=lambda i, d: print(f"  #{i.number} -> {d.category}/{d.priority}/{d.area}", file=sys.stderr))
    summary = {k: v for k, v in result.items() if k != "rows"}
    print(json.dumps(summary, indent=2))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="triage", description="Triage GitHub issues with Claude")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="triage a repository's open issues")
    r.add_argument("repo", help="owner/name")
    r.add_argument("--limit", type=int, default=15)
    r.add_argument("--out", type=Path)
    r.add_argument("--keywords", action="store_true", help="use the rule-based baseline instead of Claude")
    r.add_argument("--apply", action="store_true", help="add suggested labels on GitHub")
    r.add_argument("--min-confidence", type=float, default=0.7, help="only apply labels at or above this confidence")

    e = sub.add_parser("eval", help="score against the hand-labeled eval set")
    e.add_argument("--file", type=Path, default=DEFAULT_EVAL)
    e.add_argument("--keywords", action="store_true")
    e.add_argument("--out", type=Path)

    args = parser.parse_args(argv)
    return cmd_run(args) if args.command == "run" else cmd_eval(args)


if __name__ == "__main__":
    sys.exit(main())
