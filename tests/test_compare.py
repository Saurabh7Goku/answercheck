import pytest

from answercheck.compare import compare_scores


def scores(pattern):
    return {f"q{i}": float(c) for i, c in enumerate(pattern)}


def test_same_answers_are_too_close_to_call():
    c = compare_scores(scores("1101"), scores("1101"))
    assert c.verdict == "too close to call" and c.chance == 1


def test_five_changes_one_way_could_still_be_luck():
    c = compare_scores(scores("1" * 20), scores("0" * 5 + "1" * 15))
    assert c.chance == pytest.approx(2 / 2**5)
    assert c.verdict == "too close to call"


def test_six_changes_one_way_are_enough():
    old, new = scores("1" * 20), scores("0" * 6 + "1" * 14)
    c = compare_scores(old, new)
    assert c.chance == pytest.approx(2 / 2**6)
    assert c.verdict == "worse"
    assert c.fell == [f"q{i}" for i in range(6)] and c.rose == []
    assert compare_scores(new, old).verdict == "better"


def test_matches_the_exact_mcnemar_test():
    # 9 questions got worse and 2 got better: two-sided binomial = 2 * (1 + 11 + 55) / 2**11
    old = scores("1" * 9 + "0" * 2 + "1" * 30)
    new = scores("0" * 9 + "1" * 2 + "1" * 30)
    assert compare_scores(old, new).chance == pytest.approx(2 * 67 / 2**11)


def test_many_changes_are_estimated_rather_than_counted():
    c = compare_scores(scores("1" * 60), scores("0" * 30 + "1" * 30))
    assert c.verdict == "worse" and 0 < c.chance < 0.001


def test_repeats_use_partial_scores():
    c = compare_scores({"a": 1.0, "b": 2 / 3}, {"a": 1 / 3, "b": 2 / 3})
    assert c.change == pytest.approx(-1 / 3) and c.fell == ["a"]


def test_only_shared_questions_are_compared():
    c = compare_scores({"a": 1.0, "gone": 1.0}, {"a": 1.0, "added": 0.0})
    assert c.compared == 1 and c.skipped == 2


def test_nothing_in_common_is_an_error():
    with pytest.raises(ValueError, match="no questions in common"):
        compare_scores({"a": 1.0}, {"b": 1.0})
