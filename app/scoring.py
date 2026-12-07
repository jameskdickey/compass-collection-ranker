"""Deterministic, auditable scoring. No AI in this module.

Score definitions (all 0..1, weights after overlap adjustment):
  estimated  = sum(w*v) / sum(w) over evaluable (non-unknown) criteria
  min_score  = sum(w*v) / sum(all w)            (every unknown turns out to be a miss)
  max_score  = (sum(w*v) + sum(w_unknown)) / sum(all w)   (every unknown is a match)
  ranking    = (sum(w*v) + prior*sum(w_unknown)) / sum(all w)
The ranking score shrinks thin listings toward a neutral prior, so a listing with
three favorable facts cannot outrank a fully documented strong match, and a listing
is not zeroed out because the listing agent left fields blank.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Optional

from pydantic import BaseModel

from .models import GATING, Classification, Criterion, Evaluation, ScoringConfig, Status


class PropertyScore(BaseModel):
    listing_id: str
    category: str  # qualified | conditional | disqualified
    ranking: float
    estimated: Optional[float]
    min_score: float
    max_score: float
    completeness: float
    confidence: float
    mandatory_total: int
    mandatory_met: int
    mandatory_unverified: int
    strong_satisfaction: Optional[float]
    unresolved: int
    improvement_potential: float
    disqualifiers: list[str] = []
    conditions: list[str] = []
    rank: int = 0


def scored_criteria(criteria: list[Criterion]) -> list[Criterion]:
    """Unconfirmed inferred criteria are shown to the agent but never scored."""
    return [c for c in criteria if c.confirmed]


def effective_weights(criteria: list[Criterion], cfg: ScoringConfig) -> dict[str, float]:
    weights = {c.id: float(c.weight) for c in criteria}
    groups: dict[str, list[Criterion]] = defaultdict(list)
    for c in criteria:
        if c.overlap_group:
            groups[c.overlap_group.strip().lower()].append(c)
    for members in groups.values():
        if len(members) < 2:
            continue
        total = sum(m.weight for m in members)
        cap = max(m.weight for m in members) * cfg.overlap_cap
        if total > cap:
            factor = cap / total
            for m in members:
                weights[m.id] = m.weight * factor
    return weights


def value_of(ev: Evaluation, cfg: ScoringConfig) -> Optional[float]:
    if ev.status == Status.unknown:
        return None
    if ev.status == Status.alternative_match and ev.match_value is not None:
        return min(1.0, max(0.8, ev.match_value))
    return cfg.status_values[ev.status.value]


def score_property(listing_id: str, criteria: list[Criterion], evals: dict[str, Evaluation],
                   cfg: ScoringConfig) -> PropertyScore:
    crit = scored_criteria(criteria)
    weights = effective_weights(crit, cfg)
    total_w = sum(weights.values()) or 1.0
    earned = evaluable_w = unknown_w = 0.0
    conf_acc = 0.0
    strong_w = strong_e = 0.0
    improvement = 0.0
    m_total = m_met = m_unver = 0
    disq: list[str] = []
    cond: list[str] = []
    for c in crit:
        w = weights[c.id]
        ev = evals.get(c.id) or Evaluation(criterion_id=c.id, status=Status.unknown, confidence=0)
        v = value_of(ev, cfg)
        if v is None:
            unknown_w += w
        else:
            earned += w * v
            evaluable_w += w
            conf_acc += w * ev.confidence
            if ev.status == Status.modification_match:
                improvement += w * (1 - v)
        if c.classification == Classification.strong:
            strong_w += w
            strong_e += w * (v if v is not None else 0)
        if c.classification in GATING:
            m_total += 1
            if ev.status == Status.confirmed_non_match:
                disq.append(c.name)
            elif ev.status in (Status.confirmed_match, Status.probable_match, Status.alternative_match):
                m_met += 1
            else:
                m_unver += 1
                label = {Status.unknown: "unverified", Status.probable_non_match: "likely fails",
                         Status.partial_match: "only partly met",
                         Status.modification_match: "needs modification"}.get(ev.status, "unverified")
                cond.append(f"{c.name} ({label})")
    category = "disqualified" if disq else ("conditional" if cond else "qualified")
    return PropertyScore(
        listing_id=listing_id,
        category=category,
        ranking=(earned + cfg.unknown_prior * unknown_w) / total_w,
        estimated=(earned / evaluable_w) if evaluable_w else None,
        min_score=earned / total_w,
        max_score=(earned + unknown_w) / total_w,
        completeness=evaluable_w / total_w,
        confidence=(conf_acc / evaluable_w) if evaluable_w else 0.0,
        mandatory_total=m_total, mandatory_met=m_met, mandatory_unverified=m_unver,
        strong_satisfaction=(strong_e / strong_w) if strong_w else None,
        unresolved=sum(1 for c in crit if (evals.get(c.id) is None or evals[c.id].status == Status.unknown)),
        improvement_potential=improvement / total_w,
        disqualifiers=disq, conditions=cond,
    )


CATEGORY_ORDER = {"qualified": 0, "conditional": 1, "disqualified": 2}


def rank(scores: list[PropertyScore]) -> list[PropertyScore]:
    ordered = sorted(scores, key=lambda s: (CATEGORY_ORDER[s.category], -round(s.ranking, 6),
                                            -s.completeness, s.listing_id))
    for i, s in enumerate(ordered, 1):
        s.rank = i
    return ordered


def verification_questions(criteria: list[Criterion], evals: dict[str, Evaluation],
                           cfg: ScoringConfig) -> list[dict]:
    """Questions ordered by how much the answer could move the score."""
    crit = scored_criteria(criteria)
    weights = effective_weights(crit, cfg)
    total_w = sum(weights.values()) or 1.0
    out = []
    for c in crit:
        ev = evals.get(c.id)
        uncertain = ev is None or ev.status in (Status.unknown, Status.probable_match,
                                                Status.probable_non_match, Status.partial_match)
        if not uncertain:
            continue
        v = value_of(ev, cfg) if ev else None
        swing = weights[c.id] / total_w * (1.0 if v is None else max(v, 1 - v))
        if c.classification in GATING:
            swing *= 2  # resolving a gate can change the category, not just the score
        qs = (ev.questions if ev and ev.questions else []) or [f"Can you confirm whether the home has this: {c.name.lower()}?"]
        for q in qs:
            out.append({"criterion": c.name, "question": q, "impact": round(swing, 4),
                        "gating": c.classification in GATING})
    out.sort(key=lambda d: -d["impact"])
    return out
