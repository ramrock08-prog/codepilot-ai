from codepilot_ai.domain.calc import Calculator


def test_add():
    assert Calculator().add(2, 3) == 5


def test_divide():
    assert Calculator().divide(10, 2) == 5.0