from collections import Counter

from overlay.ci.alesp_sample import sample


def test_each_tier_covers_rare_strata_and_is_invariant_to_input_order():
    rows = [(str(i), "A", 1980 if i < 7 else 1990, "lei") for i in range(8)]
    rows += [("8", "A", 1980, "constituicao"), ("9", "B", 1990, "decreto")]
    result = sample(rows, 4, "test")
    assert result == sample(reversed(rows), 4, "test")
    assert Counter(row[1] for row in result) == {"A": 4, "B": 1}
    assert {"7", "8", "9"} <= {row[0] for row in result}
