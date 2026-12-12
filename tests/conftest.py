"""Shared paths and helpers for the tests."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"

# The tools are plain scripts, not a package: make them importable.
for sub in ("scripts", "ppa/vcad", "ppa/yosys", "model"):
    sys.path.insert(0, str(ROOT / sub))


def pytest_configure(config):
    config.addinivalue_line("markers", "yosys: runs Yosys synthesis (slow, needs yosys on PATH)")


@pytest.fixture
def root():
    return ROOT


@pytest.fixture
def fixtures():
    return FIXTURES
