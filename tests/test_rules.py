import pytest

from answercheck.rules import check_words


@pytest.mark.parametrize(
    "answer, include, exclude, ok",
    [
        ("It is about 95% accurate.", [["95%"]], [], True),
        ("It is about 95 % accurate.", [["95%"]], [], True),
        ("It is about 195% accurate.", [["95%"]], [], False),
        ("I know that.", [["no"]], [], False),
        ("No, it doesn’t use it.", [["no", "doesn't"]], [], True),
        ("It doesn’t use it.", [["doesn't"]], [], True),
        ("Uses Redis.", [["redis"], ["celery"]], [], False),
        ("Uses Redis and Celery.", [["redis"], ["celery", "rabbitmq"]], [], True),
        ("Uses C++ and Node.js.", [["c++"], ["node.js"]], [], True),
        ("It was built with LangChain.", [], ["langchain"], False),
        ("Anything at all.", [], [], True),
    ],
)
def test_words(answer, include, exclude, ok):
    assert (not check_words(answer, include, exclude)) is ok


def test_problems_say_what_went_wrong():
    assert check_words("Uses LangChain", [["redis", "celery"]], ["LangChain"]) == [
        "Does not mention “redis” or “celery”.",
        "Mentions “LangChain”.",
    ]
