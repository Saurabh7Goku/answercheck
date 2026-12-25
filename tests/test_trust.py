import random

import pytest

from answercheck.trust import Agreement, MIN_EACH, MIN_MARKS, trusted_score


def marks(right_agree=0, right_miss=0, wrong_agree=0, wrong_miss=0):
    """right_miss: the person said right, the judge said wrong. wrong_miss: the other way round."""
    return Agreement(right_agree, right_miss, wrong_agree, wrong_miss)


def test_agreement_is_counted_from_pairs():
    a = Agreement.from_pairs([(True, True), (True, False), (False, False), (False, True), (False, False)])
    assert a == marks(1, 1, 2, 1)
    assert a.total == 5
    assert a.rate == pytest.approx(3 / 5)


def test_too_few_marks_gives_no_score_and_says_what_is_missing():
    s = trusted_score(judged_right=50, judged=60, agreement=marks(8, 0, 2, 0))
    assert s.value is None and s.raw == pytest.approx(50 / 60)
    assert str(MIN_MARKS - 10) in s.reason


def test_marks_must_include_some_wrong_answers():
    s = trusted_score(judged_right=50, judged=60, agreement=marks(MIN_MARKS, 0, MIN_EACH - 1, 0))
    assert s.value is None and "wrong" in s.reason


def test_a_judge_no_better_than_guessing_gives_no_score():
    s = trusted_score(judged_right=50, judged=60, agreement=marks(20, 20, 20, 20))
    assert s.value is None and "guess" in s.reason


def test_a_good_judge_leaves_the_raw_score_almost_alone():
    s = trusted_score(judged_right=80, judged=100, agreement=marks(200, 1, 200, 1))
    assert s.low < 0.8 < s.high
    assert s.value == pytest.approx(0.8, abs=0.03)


def test_a_generous_judge_is_corrected_downwards():
    # Passes every right answer, but also half of the wrong ones: 80% raw is really about 60%.
    s = trusted_score(judged_right=80, judged=100, agreement=marks(200, 0, 100, 100))
    assert s.value == pytest.approx(0.6, abs=0.04)


def test_more_marks_make_the_range_narrower():
    few = trusted_score(80, 100, marks(18, 2, 8, 2))
    many = trusted_score(80, 100, marks(180, 20, 80, 20))
    assert many.high - many.low < few.high - few.low


def test_answers_a_person_marked_count_directly():
    # Everything was marked, so the judge has no say in the score at all.
    s = trusted_score(judged_right=0, judged=0, agreement=marks(30, 10, 5, 5), person_right=40, person_total=50)
    assert s.raw is None
    assert s.value == pytest.approx(0.8, abs=0.02)


def test_score_stays_between_0_and_1_at_the_edges():
    for right in (0, 40):
        s = trusted_score(right, 40, marks(20, 3, 6, 2))
        assert 0 <= s.low <= s.value <= s.high <= 1


def test_the_range_holds_the_true_score_about_95_percent_of_the_time():
    rng = random.Random(11)
    held = tried = 0
    while tried < 200:
        truth, passes_right, catches_wrong = rng.uniform(0.3, 0.95), rng.uniform(0.8, 0.98), rng.uniform(0.6, 0.95)

        def judge(right):
            return rng.random() < (passes_right if right else 1 - catches_wrong)

        answers = [rng.random() < truth for _ in range(200)]
        marked, rest = answers[:60], answers[60:]
        agreement = Agreement.from_pairs([(a, judge(a)) for a in marked])
        s = trusted_score(sum(judge(a) for a in rest), len(rest), agreement, person_right=sum(marked), person_total=60, draws=150)
        if s.value is None:
            continue
        tried += 1
        held += s.low <= truth <= s.high
    assert 0.91 <= held / tried <= 0.99
