"""The contract (DESIGN §7.4) stays consistent with the models."""

from app.config import REPO_DIR
from scripts.export_contract import SCHEMA_PATH, schema_text


def test_schema_is_up_to_date():
    assert SCHEMA_PATH.read_text() == schema_text(), (
        "contract/schema.json is stale: run `uv run python scripts/export_contract.py`"
    )


def test_generated_ts_exists():
    ts = REPO_DIR / "frontend" / "src" / "contract.ts"
    assert "export type Event =" in ts.read_text()
