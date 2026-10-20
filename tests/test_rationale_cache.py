"""Rationale caching: fewer AI calls, same wording, and fresh text when data changes."""
import anthropic

from backend import agent, models


def _counting_client(monkeypatch, fail=False):
    calls = []

    class Block:
        type = "text"
        def __init__(self, text):
            self.text = text

    class Message:
        stop_reason = "end_turn"
        def __init__(self, text):
            self.content = [Block(text)]

    class FakeClient:
        def __init__(self, **kwargs):
            self.messages = self
        def create(self, **kwargs):
            calls.append(kwargs)
            if fail:
                raise anthropic.APIConnectionError(request=None)
            return Message(f"Rationale #{len(calls)}")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-real")
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    return calls


def _requisition(db):
    return db.query(models.Requisition).filter_by(req_code="REQ-4471").one()


def test_second_load_uses_the_cache(db, monkeypatch):
    calls = _counting_client(monkeypatch)
    first = agent.compare_candidates(db, _requisition(db))
    calls_after_first = len(calls)
    assert calls_after_first == len(first)
    assert all(r["rationale_source"] == "ai" for r in first)

    second = agent.compare_candidates(db, _requisition(db))
    assert len(calls) == calls_after_first, "no new AI calls when nothing changed"
    assert [r["rationale"] for r in second] == [r["rationale"] for r in first], "same wording on refresh"
    assert all(r["rationale_source"] == "ai" for r in second)


def test_changed_scorecard_refreshes_only_that_candidate(db, monkeypatch, candidate):
    calls = _counting_client(monkeypatch)
    agent.compare_candidates(db, _requisition(db))
    before = len(calls)

    priya = candidate("Priya Patel")
    scorecard = next(iv.scorecard for iv in priya.interviews if iv.scorecard and iv.scorecard.status == "submitted")
    scorecard.score = "No" if scorecard.score != "No" else "Yes"
    db.commit()

    agent.compare_candidates(db, _requisition(db))
    assert len(calls) == before + 1, "only the changed candidate gets a new rationale"


def test_failures_are_not_cached(db, monkeypatch):
    _counting_client(monkeypatch, fail=True)
    ranking = agent.compare_candidates(db, _requisition(db))
    assert all(r["rationale_source"] == "template" for r in ranking)
    assert db.query(models.RationaleCache).count() == 0

    calls = _counting_client(monkeypatch)  # the API is back
    ranking = agent.compare_candidates(db, _requisition(db))
    assert len(calls) == len(ranking)
    assert all(r["rationale_source"] == "ai" for r in ranking)


def test_changing_the_model_changes_the_cache_key(monkeypatch):
    payload = {"candidate_name": "Priya Patel", "label": "Strong Hire"}
    key = agent.rationale_cache_key(payload)
    monkeypatch.setattr(agent, "RATIONALE_MODEL", "some-other-model")
    assert agent.rationale_cache_key(payload) != key
