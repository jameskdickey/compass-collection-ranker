"""Acceptance scenarios from the spec (section 20), using the offline rule evaluator
and synthetic listings in sample_data/."""
from app.comments import build_comment
from app.evaluate import RuleEvaluator
from app.models import ScoringConfig, Status
from app.scoring import rank, score_property, verification_questions

CFG = ScoringConfig()
EV = RuleEvaluator()


def run(criteria, listings):
    evals = {k: EV.evaluate(l, criteria) for k, l in listings.items()}
    scores = {k: score_property(k, criteria, evals[k], CFG) for k in listings}
    return evals, scores, rank(list(scores.values()))


def test_dedupe_by_mls(listings):
    assert len(listings) == 11 and "K020" not in listings


def test_feature_only_in_description_is_found_and_flagged_as_gem(criteria, listings):
    evals, scores, _ = run(criteria, listings)
    e = evals["B200"]["mainprimary"]
    assert e.status == Status.probable_match and "first-floor primary" in e.evidence.lower()
    assert evals["B200"]["workshop"].status == Status.probable_match
    from app.main import hidden_gem
    assert any("Primary bedroom" in g for g in hidden_gem(criteria, evals["B200"]))
    assert not any("garage" in g.lower() for g in hidden_gem(criteria, evals["C300"]))  # red flag, not a gem
    assert not any("garage" in g.lower() for g in hidden_gem(criteria, evals["A100"]))  # fields already show it


def test_description_contradicts_structured_field(criteria, listings):
    evals, _, _ = run(criteria, listings)
    e = evals["C300"]["garage"]
    assert e.status == Status.probable_match and e.contradictions and e.confidence < 0.7


def test_insufficient_info_on_mandatory_is_conditional(criteria, listings):
    _, scores, _ = run(criteria, listings)
    assert scores["D400"].category == "conditional"
    assert any("Primary bedroom" in c for c in scores["D400"].conditions)


def test_fails_mandatory_but_great_otherwise_is_disqualified(criteria, listings):
    _, scores, ranked = run(criteria, listings)
    assert scores["E500"].category == "disqualified" and scores["E500"].disqualifiers == ["Price at or under $750,000"]
    assert ranked[-1].category == "disqualified"


def test_alternative_satisfies_underlying_objective(criteria, listings):
    evals, scores, _ = run(criteria, listings)
    assert evals["F600"]["mainprimary"].status == Status.alternative_match
    assert scores["F600"].category == "qualified"


def test_future_improvement_is_not_an_existing_feature(criteria, listings):
    evals, scores, _ = run(criteria, listings)
    assert evals["G700"]["mainprimary"].status == Status.modification_match
    assert evals["G700"]["garage"].status == Status.confirmed_non_match  # structured 0 spaces
    assert evals["G700"]["stepfree"].status == Status.probable_non_match


def test_misleading_marketing_language(criteria, listings):
    evals, scores, _ = run(criteria, listings)
    assert evals["H800"]["water"].status == Status.unknown            # water views != access
    assert evals["H800"]["mainprimary"].status == Status.probable_non_match  # guest suite != primary
    assert scores["H800"].category == "conditional"


def test_very_limited_info_ranks_below_documented_match(criteria, listings):
    _, scores, ranked = run(criteria, listings)
    order = [s.listing_id for s in ranked]
    assert scores["I900"].completeness < 0.3
    assert order.index("A100") < order.index("I900")


def test_best_match_is_first_and_injection_is_ignored(criteria, listings):
    _, scores, ranked = run(criteria, listings)
    assert ranked[0].listing_id == "A100"
    assert ranked[0].ranking > 0.9
    assert scores["L030"].category != "qualified"


def test_overlapping_criteria_do_not_dominate(criteria, listings):
    from app.scoring import effective_weights
    w = effective_weights([c for c in criteria if c.confirmed], CFG)
    assert w["mainprimary"] + w["stepfree"] <= 15.0001


def test_preference_change_after_tour_recalculates(criteria, listings):
    _, before, _ = run(criteria, listings)
    garage = next(c for c in criteria if c.id == "garage")
    garage.classification, garage.weight = garage.classification.__class__("nice_to_have"), 3
    _, after, ranked = run(criteria, listings)
    assert after["F600"].ranking > before["F600"].ranking


def test_questions_prioritize_gating_unknowns(criteria, listings):
    evals, _, _ = run(criteria, listings)
    qs = verification_questions(criteria, evals["D400"], CFG)
    assert qs[0]["gating"] and qs[0]["impact"] >= qs[-1]["impact"]


def test_comment_text(criteria, listings):
    evals, scores, _ = run(criteria, listings)
    text = build_comment(scores["B200"], criteria, evals["B200"], "the Morgans")
    assert text.startswith(f"{round(scores['B200'].ranking * 100)}% match for the Morgans")
    assert "Why it fits:" in text and "Unknown, need to verify:" in text and "Step-free entry" in text
    assert "—" not in text  # no em dashes


def test_report_style_export_with_title_rows_and_summary(tmp_path):
    """Compass 'Property Analysis' style: titles above the header, Average/Median rows, disclaimer."""
    import openpyxl
    from app.ingest import import_table
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, "Property Analysis"])
    ws.append([])
    ws.append([None, "Active Listings"])
    ws.append([None, "Address", "City", "Price", "Beds", "Total Bath", "Lot Size", "MLS ID", "State", "ZIP", "Monthly HOA Fees"])
    ws.append([None, "1 Test Way", "Annapolis", 500000, 3, 2, "10,887 SF / 0.25 AC", "MDX1", "MD", 21401.0, 176])
    ws.append([None, "2 Test Way", "Annapolis", 450000, 2, 2, "2,040 SF", "MDX2", "MD", 21401.0, None])
    ws.append([None, "Average", None, 475000])
    ws.append([None, "Note: The information contained herein does not purport to be complete."])
    p = tmp_path / "r.xlsx"
    wb.save(p)
    ls, mapping = import_table("r.xlsx", p.read_bytes())
    assert [l.mls_number for l in ls] == ["MDX1", "MDX2"]
    assert ls[0].address == "1 Test Way, Annapolis, MD 21401" and ls[0].lot_acres == 0.25
    assert ls[1].lot_acres == 0.047 and ls[0].bathrooms == 2


def test_mixed_signals_are_flagged_not_resolved_silently():
    from app.models import Criterion, Listing
    c = Criterion(name="Basement", positive_phrases=["basement"], negative_phrases=["slab"])
    l = Listing(address="x", remarks="Fully finished walk out basement.", features="Foundation: CrawlSpace,Slab")
    e = RuleEvaluator().evaluate_one(l, c)
    assert e.status == Status.probable_match and e.contradictions and e.confidence < 0.5
