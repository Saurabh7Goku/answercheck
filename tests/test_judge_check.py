import json

from answercheck.cli import main


def test_reports_what_the_judge_missed(serve, suite_file, capsys):
    def judge(body, headers):
        ok = "blue" not in body["messages"][-1]["content"]
        return 200, {"choices": [{"message": {"content": json.dumps({"claims": [], "reason": "r", "meets_expectation": ok})}}]}

    item = '[[item]]\nid = "{}"\nask = "Colour?"\nexpect = "Says red."\npassage = "It is red."\nanswer = "{}"\nright = {}\nmistake = "{}"\n'
    path = suite_file(
        f'[judge]\nurl = "{serve(judge)}/v1"\nmodel = "m"\n'
        + item.format("a", "Red.", "true", "")
        + item.format("b", "It is blue.", "false", "wrong colour")
        + item.format("c", "It is green.", "false", "wrong colour")
    )
    assert main(["test-judge", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Passed 1 of 1 right answers" in out and "Caught 1 of 2 wrong answers" in out
    assert "c" in out.split("Missed")[1] and "wrong colour" in out
