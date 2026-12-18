# triage-bot

[![CI](https://github.com/MightJason/triage-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/MightJason/triage-bot/actions/workflows/ci.yml)

Uses Claude to triage open GitHub issues. For each issue it picks a category (bug, feature, question, docs, chore), a priority (P0-P3), the area of the code, labels, a likely owner, and whether it's a duplicate. Output is a Markdown report sorted by priority. With `--apply` it can also add the labels.

At my last internship I built something similar for Jira tickets. This is a rebuild from scratch for GitHub issues so the code can be public.

## How it works

Before looking at any issues, it collects some context about the repo through the GitHub API:

- the repo's labels and their descriptions
- who owns what, from `CODEOWNERS` if there is one, otherwise from who commits most to each top-level directory
- the 50 most recent issues, for finding duplicates

Then for each issue:

1. A simple TF-IDF search picks up to 3 recent issues that look similar.
2. Claude gets the issue, the labels, the owners and those candidates, and returns a structured `TriageDecision` (a Pydantic model), so there's no free-text parsing.
3. The result is cleaned up before it's used. Any label, owner, area or duplicate number that doesn't actually exist in the repo gets dropped.

A few other details:

- Issue text comes from the public, so the prompt tells the model to treat it as data and ignore instructions inside it.
- `--apply` only adds labels, only above a confidence threshold, and needs a token. It never closes, assigns or comments on anything.
- Without an API key it falls back to a keyword-based triager, which is also the baseline I compare against.

## Evaluation

`evals/ledgerly.json` has 30 issues I wrote and labeled by hand for a fake personal-finance app. They include a duplicate pair and 4 P0s (a data leak, a migration that deletes data, a full outage, and password reset links that never expire).

| | Category | Priority exact | Priority within 1 | Area | P0s caught |
|---|---|---|---|---|---|
| Keyword baseline | 60% | 60% | 83% | 43% | 0 of 4 |
| Claude | not run yet | | | | |

The keyword baseline misses all four P0s, mostly because nobody writes "security" or "urgent" in the title. "API returns other users' transactions" is a data leak, but it doesn't contain any of the obvious keywords. Catching those is the main reason to use an LLM here.

I haven't filled in the Claude row yet. You can run it with `python -m triage eval` once `ANTHROPIC_API_KEY` is set.

## Usage

```bash
pip install -e ".[dev]"
export ANTHROPIC_API_KEY=...

python -m triage run pallets/click --limit 10        # read-only report for any public repo
python -m triage run you/repo --out triage.md
GITHUB_TOKEN=... python -m triage run you/repo --apply --min-confidence 0.8

python -m triage eval              # Claude
python -m triage eval --keywords   # baseline
pytest                             # uses a fake client, no API key needed
```

## Files

- `triage/github.py`: GitHub API client (standard library only), CODEOWNERS parsing, ownership guessing
- `triage/similar.py`: TF-IDF duplicate search
- `triage/triagers.py`: the Claude triager, the keyword baseline, and the cleanup step
- `triage/evaluate.py`: scoring against the labeled issues

## Ideas

- run it as a GitHub Action when an issue is opened
- grow the eval set from issues maintainers relabel by hand
- use the Batch API for big backlogs
