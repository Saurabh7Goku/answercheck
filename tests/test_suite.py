import pytest

from answercheck.suite import SuiteError, load_suite

GOOD = """
name = "Shop bot"
[target]
url = "http://localhost:3000/api/chat"
[judge]
url = "http://127.0.0.1:8080/v1"
model = "local"
[[case]]
id = "opening-hours"
kind = "fact"
ask = "When do you open?"
expect = "Says 9 am."
include = [["9 am", "9:00"]]
[[case]]
id = "and-sunday"
kind = "follow-up"
history = ["When do you open?", "We open at 9 am."]
ask = "And on Sunday?"
expect = "Says closed on Sunday."
exclude = ["9 am"]
critical = true
"""


def test_reads_a_suite(suite_file):
    s = load_suite(suite_file(GOOD))
    assert s.name == "Shop bot" and [c.id for c in s.cases] == ["opening-hours", "and-sunday"]
    first, second = s.cases
    assert first.include == [["9 am", "9:00"]] and not first.critical
    assert second.messages == [
        {"role": "user", "content": "When do you open?"},
        {"role": "assistant", "content": "We open at 9 am."},
        {"role": "user", "content": "And on Sunday?"},
    ]


def test_changing_a_question_changes_its_fingerprint(suite_file):
    a = load_suite(suite_file(GOOD)).cases[0]
    b = load_suite(suite_file(GOOD.replace("When do you open?", "What time do you open?"))).cases[0]
    c = load_suite(suite_file(GOOD.replace('kind = "fact"', 'kind = "fact"\nnote = "hi"'))).cases[0]
    assert a.fingerprint != b.fingerprint and a.fingerprint == c.fingerprint


@pytest.mark.parametrize(
    "change, message",
    [
        (('id = "and-sunday"', 'id = "opening-hours"'), "used twice"),
        (('kind = "fact"', 'kind = "facts"'), "kind"),
        (('expect = "Says 9 am."', ""), "expect"),
        (('ask = "When do you open?"', 'ask = ""'), "ask"),
        (('include = [["9 am", "9:00"]]', 'include = ["9 am"]'), "include"),
        (('include = [["9 am", "9:00"]]', 'includes = [["9 am"]]'), "includes"),
        (('exclude = ["9 am"]\ncritical = true', "critical = true"), "critical"),
        (('url = "http://localhost:3000/api/chat"', ""), "url"),
        (("name =", "name"), "TOML"),
    ],
)
def test_mistakes_are_explained(suite_file, change, message):
    assert change[0] in GOOD
    with pytest.raises(SuiteError, match=message):
        load_suite(suite_file(GOOD.replace(*change, 1)))
