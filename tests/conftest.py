"""Test set-up: every test gets its own database, never data/work or ops.db."""
import json
import shutil
import sqlite3

import pytest

from agent import config
from server.pack import DATA_DIR, backend
import score  # noqa: E402  (the pack's scorer: its apply_setup builds the scenarios)

SAMPLES = {t["id"]: t for t in json.loads((DATA_DIR / "tasks" / "sample_tasks.json").read_text(encoding="utf-8"))}


@pytest.fixture(autouse=True)
def traces(tmp_path, monkeypatch):
    """Tests write their traces to a temporary folder."""
    monkeypatch.setattr(config, "TRACES_DIR", tmp_path / "traces")
    return tmp_path / "traces"


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    """scenario("S01") loads a sample's setup; changes={...} replaces parts of it. Returns the database path."""
    def load(task_id: str, **changes):
        setup = {**SAMPLES[task_id]["setup"], **changes}
        db = tmp_path / "ops.db"
        shutil.copyfile(DATA_DIR / "ops.db", db)
        con = sqlite3.connect(db)
        score.apply_setup(con, setup)
        con.close()
        monkeypatch.setenv("VELDRA_DB", str(db))
        monkeypatch.setenv("VELDRA_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
        monkeypatch.setenv("VELDRA_NOW", setup["now"])
        return db
    return load


@pytest.fixture
def changes_made(tmp_path):
    """The service changes in the audit log: the same record the scorer reads."""
    def read():
        lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
        return [e["function"] for e in map(json.loads, lines) if e["function"] in score.CHANGE_FUNCTIONS and e["ok"]]
    return read
