"""
Test setup: every test run gets its own throwaway SQLite database seeded with the
PRD's Eval Card scenario, and runs with no Anthropic key so nothing is ever billed.
"""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="feedbackloop-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["ANTHROPIC_API_KEY"] = ""  # empty = no AI calls; tests that need one fake the client

from fastapi.testclient import TestClient  # noqa: E402

from backend import models, seed  # noqa: E402
from backend.database import Base, SessionLocal, engine  # noqa: E402


@pytest.fixture()
def db():
    """A freshly seeded database for each test, so tests can't affect each other."""
    Base.metadata.drop_all(bind=engine)
    seed.run()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    from backend.main import app
    return TestClient(app)


@pytest.fixture()
def candidate(db):
    def find(name, req_code="REQ-4471"):
        return (
            db.query(models.Candidate)
            .join(models.Requisition)
            .filter(models.Candidate.name == name, models.Requisition.req_code == req_code)
            .one()
        )
    return find
