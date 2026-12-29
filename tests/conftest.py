from pathlib import Path

import pytest

from knitsim.dsl.parser import parse, parse_file
from knitsim.interpreter import interpret

HERE = Path(__file__).parent
BEANIE = HERE.parent.parent / "patterns" / "rhinebeck_beanie.knit"


def stub_estimator(row_h=10.0):
    return lambda graph, sec: row_h


def run(text: str, size: str | None = None, row_h: float = 10.0):
    p = parse(text)
    return interpret(p, size or p.sizes[0], stub_estimator(row_h))


@pytest.fixture
def beanie():
    if not BEANIE.exists():
        pytest.skip("beanie pattern not present")
    return parse_file(BEANIE)
