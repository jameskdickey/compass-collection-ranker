from app.models import Classification, Criterion, Evaluation, ScoringConfig, Status
from app.scoring import effective_weights, rank, score_property

CFG = ScoringConfig()


def C(id, w=5, cls=Classification.moderate, group=None, confirmed=True):
    return Criterion(id=id, name=id, weight=w, classification=cls, overlap_group=group, confirmed=confirmed)


def E(cid, st, conf=0.9):
    return Evaluation(criterion_id=cid, status=st, confidence=conf)


def test_unknown_is_unscored_and_bounds():
    crit = [C("a", 5), C("b", 5)]
    s = score_property("x", crit, {"a": E("a", Status.confirmed_match)}, CFG)
    assert s.estimated == 1.0          # only evaluable criteria
    assert s.min_score == 0.5 and s.max_score == 1.0
    assert s.ranking == 0.75           # unknown shrinks toward the 0.5 prior
    assert s.completeness == 0.5 and s.unresolved == 1


def test_thin_listing_cannot_outrank_documented_strong_match():
    crit = [C(x, 5) for x in "abcde"]
    thin = score_property("thin", crit, {"a": E("a", Status.confirmed_match)}, CFG)
    full = score_property("full", crit, {x: E(x, Status.probable_match) for x in "abcd"} |
                          {"e": E("e", Status.partial_match)}, CFG)
    assert thin.estimated > full.estimated  # naive average would favor the thin listing
    assert [s.listing_id for s in rank([thin, full])] == ["full", "thin"]


def test_missing_info_not_treated_as_failure():
    crit = [C("a", 5, Classification.mandatory)]
    s = score_property("x", crit, {}, CFG)
    assert s.category == "conditional" and not s.disqualifiers


def test_confirmed_mandatory_fail_disqualifies_regardless_of_score():
    crit = [C("m", 10, Classification.mandatory)] + [C(x, 10) for x in "abcdefgh"]
    evs = {x: E(x, Status.confirmed_match) for x in "abcdefgh"} | {"m": E("m", Status.confirmed_non_match)}
    bad = score_property("bad", crit, evs, CFG)
    meh = score_property("meh", crit, {x: E(x, Status.partial_match) for x in "abcdefghm"}, CFG)
    assert bad.category == "disqualified" and bad.ranking > meh.ranking
    assert rank([bad, meh])[-1].listing_id == "bad"


def test_deal_breaker_probable_hit_is_conditional():
    crit = [C("q", 8, Classification.deal_breaker)]
    s = score_property("x", crit, {"q": E("q", Status.probable_non_match)}, CFG)
    assert s.category == "conditional" and "likely fails" in s.conditions[0]


def test_overlap_group_caps_weight():
    crit = [C("a", 10, group="one"), C("b", 8, group="one"), C("c", 6, group="one"), C("d", 6)]
    w = effective_weights(crit, CFG)
    assert abs((w["a"] + w["b"] + w["c"]) - 15) < 1e-9  # capped at 1.5 x 10
    assert w["d"] == 6


def test_unconfirmed_inferred_criteria_not_scored():
    crit = [C("a", 5), C("inf", 9, Classification.inferred, confirmed=False)]
    s = score_property("x", crit, {"a": E("a", Status.confirmed_match), "inf": E("inf", Status.confirmed_non_match)}, CFG)
    assert s.ranking == 1.0


def test_alternative_match_value_clamped():
    crit = [C("a")]
    e = E("a", Status.alternative_match)
    e.match_value = 0.5
    assert score_property("x", crit, {"a": e}, CFG).ranking == 0.8


def test_deterministic():
    crit = [C(x, i + 1) for i, x in enumerate("abc")]
    evs = {"a": E("a", Status.probable_match), "b": E("b", Status.partial_match)}
    assert score_property("x", crit, evs, CFG) == score_property("x", crit, evs, CFG)
