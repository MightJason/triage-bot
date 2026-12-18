"""Data shapes shared across the bot."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["bug", "feature", "question", "docs", "chore"]
Priority = Literal["P0", "P1", "P2", "P3"]


@dataclass
class Issue:
    number: int
    title: str
    body: str = ""
    author: str = ""
    labels: list[str] = field(default_factory=list)
    url: str = ""

    @property
    def text(self) -> str:
        return f"{self.title}\n\n{self.body or ''}"


@dataclass
class RepoContext:
    """Everything the triager knows about the repository, gathered before any issue is read."""
    name: str
    labels: dict[str, str]  # label -> description
    owners: dict[str, list[str]]  # area (path or directory) -> GitHub logins
    recent_issues: list[Issue] = field(default_factory=list)  # for spotting duplicates


class TriageDecision(BaseModel):
    """What the triager decides for one issue. Claude must return exactly this shape."""

    category: Category = Field(description="What kind of issue this is.")
    priority: Priority = Field(
        description="P0 = outage/data loss/security, P1 = major feature broken with no workaround, "
        "P2 = normal bug or wanted feature, P3 = minor/cosmetic/nice to have."
    )
    area: str = Field(description="The part of the codebase most likely involved; must be one of the known areas, or 'unknown'.")
    labels: list[str] = Field(description="Labels to add. Only labels that already exist in the repository.")
    suggested_owner: str | None = Field(description="GitHub login of the best owner for the area, or null if unclear.")
    duplicate_of: int | None = Field(description="Issue number this duplicates, only if clearly the same problem.")
    summary: str = Field(description="One sentence a maintainer can scan.")
    reasoning: str = Field(description="Two or three sentences explaining the decision.")
    confidence: float = Field(ge=0, le=1, description="How sure you are, from 0 to 1.")
