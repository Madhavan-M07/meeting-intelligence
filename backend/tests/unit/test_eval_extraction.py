from evals.run import compare_outcomes


def test_outcomes_are_compared_per_meeting_and_misses_and_extras_are_listed() -> None:
    extracted = {
        "beta": [("Fix the bug", frozenset({21})), ("Invented task", frozenset({2}))],
        "q1": [("Post the role", frozenset({23}))],
    }
    labels = [
        ("beta-a1", "beta", frozenset({21})),
        ("beta-a2", "beta", frozenset({23, 24})),
        ("q1-a5", "q1", frozenset({23})),
    ]

    result = compare_outcomes("action item", extracted, labels)

    # seq 23 in "q1" must not match the label for seq 23 in "beta"
    assert (result.scores.matched, result.scores.extracted, result.scores.gold) == (2, 3, 3)
    assert result.missed == ["beta-a2"]
    assert result.extra == ["beta: Invented task"]
