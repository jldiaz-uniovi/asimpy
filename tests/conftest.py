import pytest

import asimpy


@pytest.fixture
def log():
    return []


@pytest.fixture
def env():
    return asimpy.Environment()
