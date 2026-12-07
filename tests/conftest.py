import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "sample_data"


@pytest.fixture
def criteria():
    from app.models import Criterion
    return [Criterion(**c) for c in json.loads((SAMPLE / "morgan_criteria.json").read_text())]


@pytest.fixture
def listings():
    from app.ingest import dedupe, import_table
    ls, _ = import_table("collection_listings.csv", (SAMPLE / "collection_listings.csv").read_bytes())
    return {l.mls_number: l for l in dedupe(ls)}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("RANKER_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    import importlib
    import app.main as m
    importlib.reload(m)
    from fastapi.testclient import TestClient
    return TestClient(m.app)
