import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_payload():
    """A small, synthetic OpenAlex /works response (no network needed)."""
    return json.loads((FIXTURES / "openalex_works_sample.json").read_text(encoding="utf-8"))
