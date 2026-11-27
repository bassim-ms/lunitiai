from agent.checks import run_checks


def one(text, type_, value=None):
    return run_checks(text, [{"type": type_, "value": value}])["passed"]


def test_each_check_type():
    assert one("hi", "not_empty") and not one("  ", "not_empty")
    assert one("It is NEGATIVE", "contains_any", "positive, negative") and not one("meh", "contains_any", "a b, c d")
    assert one("summary and action", "contains_all", "summary, action") and not one("summary", "contains_all", "summary, action")
    assert one("fine", "not_contains", "error") and not one("an error", "not_contains", "error, sorry")
    assert one("abc", "max_length", 3) and not one("abcd", "max_length", 3)
    assert one("abc", "min_length", 3) and not one("ab", "min_length", 3)


def test_all_must_pass_and_details_are_plain():
    r = run_checks("short", [{"type": "not_empty"}, {"type": "min_length", "value": 10}])
    assert r["passed"] is False
    assert r["checks"][1]["detail"] == "5 characters (needs at least 10)"
