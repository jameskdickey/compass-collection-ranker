"""Compass Collection comment text, built deterministically from the score and
evaluations (no AI wording, so every claim traces to an evaluation)."""
from __future__ import annotations

from .models import GATING, Criterion, Evaluation, ScoringConfig, Status
from .scoring import PropertyScore

MATCHED = {Status.confirmed_match, Status.probable_match, Status.alternative_match}
MISSED = {Status.confirmed_non_match, Status.probable_non_match, Status.partial_match, Status.modification_match}


def pct(x: float) -> str:
    return f"{round(x * 100)}%"


def _short(c: Criterion, ev: Evaluation) -> str:
    qual = {Status.probable_match: " (likely)", Status.alternative_match: " (met another way)",
            Status.partial_match: " (partly)", Status.modification_match: " (possible with work)",
            Status.probable_non_match: " (likely not)"}.get(ev.status, "")
    return c.name + qual


def build_comment(score: PropertyScore, criteria: list[Criterion], evals: dict[str, Evaluation],
                  client_name: str = "", max_items: int = 5) -> str:
    crit = sorted([c for c in criteria if c.confirmed], key=lambda c: (-(c.classification in GATING), -c.weight))
    get = lambda c: evals.get(c.id) or Evaluation(criterion_id=c.id, status=Status.unknown)
    matched = [c for c in crit if get(c).status in MATCHED]
    missed = [c for c in crit if get(c).status in MISSED]
    unknown = [c for c in crit if get(c).status == Status.unknown]
    head = f"{pct(score.ranking)} match"
    if client_name:
        head += f" for {client_name}"
    if score.max_score - score.min_score >= 0.05:
        head += f" (could range {pct(score.min_score)} to {pct(score.max_score)} once unknowns are verified)"
    lines = [head + "."]
    if score.category == "conditional":
        lines.append("Conditional: " + "; ".join(score.conditions) + ".")
    if matched:
        lines.append("Why it fits: " + "; ".join(_short(c, get(c)) for c in matched[:max_items])
                     + (f"; plus {len(matched) - max_items} more" if len(matched) > max_items else "") + ".")
    if missed:
        lines.append("Misses: " + "; ".join(_short(c, get(c)) for c in missed[:max_items]) + ".")
    if unknown:
        lines.append("Unknown, need to verify: " + "; ".join(c.name for c in unknown[:max_items]) + ".")
    lines.append(f"Info completeness {pct(score.completeness)}. Agent-reviewed estimate, not a guarantee.")
    return "\n".join(lines)


def comments_for(scores: list[PropertyScore], criteria, evals_by_listing, cfg: ScoringConfig,
                 client_name: str = "") -> dict[str, str]:
    return {s.listing_id: build_comment(s, criteria, evals_by_listing.get(s.listing_id, {}), client_name)
            for s in scores if s.category != "disqualified" and s.ranking >= cfg.comment_threshold}
