import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    """Tests never call a hosted model: drop any key from the environment."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
