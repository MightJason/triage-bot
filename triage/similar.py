"""Find possibly-duplicate issues with TF-IDF cosine similarity (no extra dependencies).

This narrows 50 recent issues down to a few candidates. Claude then decides
whether any of them is actually the same problem, which keyword overlap alone
can't tell.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .models import Issue

_WORD = re.compile(r"[a-z][a-z0-9_]{2,}")
_STOP = set("""the and for with this that from are was were not but have has had you your our can could would should
when what which there their they them then than into out about after before over under just also only some any all
been being does did doing its it's i'm get got using use used how why where who issue bug error please thanks""".split())


def tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]


def similar_issues(issue: Issue, others: list[Issue], top_k: int = 3, min_score: float = 0.2) -> list[tuple[Issue, float]]:
    pool = [o for o in others if o.number != issue.number]
    if not pool:
        return []
    docs = [Counter(tokens(o.text)) for o in pool]
    query = Counter(tokens(issue.text))
    n = len(docs) + 1
    df = Counter(w for d in docs + [query] for w in d)
    idf = {w: math.log(n / c) + 1 for w, c in df.items()}

    def vec(counts: Counter) -> dict[str, float]:
        return {w: c * idf[w] for w, c in counts.items()}

    def cosine(a: dict[str, float], b: dict[str, float]) -> float:
        dot = sum(v * b.get(w, 0.0) for w, v in a.items())
        na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na and nb else 0.0

    q = vec(query)
    scored = [(o, cosine(q, vec(d))) for o, d in zip(pool, docs)]
    scored = [(o, s) for o, s in scored if s >= min_score]
    return sorted(scored, key=lambda x: -x[1])[:top_k]
