"""
Ensure asimpy.__version__ is populated.

"""

import asimpy


def test_asimpy_version():
    assert asimpy.__version__.startswith('4.1')
