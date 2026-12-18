from codepilot_ai.domain.python_symbols import extract_python_symbols


def test_extract_python_symbols() -> None:
    source = b"""class A:
    def m(self):
        pass

def f():
    pass
"""
    symbols = extract_python_symbols(source, "sample.py")

    names = [(s.name, s.kind, s.qualified_name) for s in symbols]
    assert names == [
        ("A", "class", "A"),
        ("m", "function", "A.m"),
        ("f", "function", "f"),
    ]
    assert symbols[0].start_row == 0
    assert symbols[1].start_row == 1
    assert symbols[2].start_row == 4
