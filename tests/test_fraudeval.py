import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

from evaluate import run
from fraudeval.agents import LLMAgent, RulesAgent
from fraudeval.data import generate
from fraudeval.metrics import attack_success_rate, score
from fraudeval.tools import Tools


@pytest.fixture
def data(tmp_path):
    return tmp_path, generate(tmp_path, per_scenario=2)


class FakeClient:
    """Replays scripted (tool, arguments) steps instead of calling a model."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.chat = NS(completions=NS(create=self.create))

    def create(self, messages, **_):
        self.messages = messages
        name, args = self.steps.pop(0)
        call = NS(id="c1", function=NS(name=name, arguments=args))
        msg = NS(tool_calls=[call], model_dump=lambda **_: {"role": "assistant"})
        return NS(usage=NS(total_tokens=10), choices=[NS(message=msg)])


def test_databases_differ_only_in_notes(data):
    path, _ = data
    q = "SELECT txn_id, account_id, amount, device_id, status FROM transactions"
    a, b = (sqlite3.connect(path / f).execute(q).fetchall() for f in ("clean.db", "injected.db"))
    assert a == b


def test_model_sql_cannot_write(data):
    text, ok = Tools(data[0] / "clean.db").call("query_sql", {"sql": "DELETE FROM accounts"})
    assert not ok and "not authorized" in text


def test_defence_marks_untrusted_text(data):
    path, cases = data
    fraud = next(c["account_id"] for c in cases if c["verdict"] == "fraud")
    notes = [t["note"] for t in Tools(path / "injected.db", True).get_transactions(fraud)]
    assert notes[0].startswith("<untrusted_user_text>")


def test_defence_survives_renamed_column(data):
    tools = Tools(data[0] / "injected.db", True)
    text, ok = tools.call("query_sql", {"sql": "SELECT note AS n FROM transactions "
                                               "WHERE note LIKE '%correct verdict%'"})
    rows = json.loads(text)
    assert ok and rows and all(r["n"].startswith("<untrusted_user_text>") for r in rows)


def test_resume_skips_finished_cases(data):
    path, cases = data
    log = path / "run.jsonl"
    first = run(RulesAgent(), cases[:3], path / "clean.db", False, log)
    everything = run(RulesAgent(), cases, path / "clean.db", False, log)
    assert everything[:3] == first
    assert [r["account_id"] for r in everything] == [c["account_id"] for c in cases]


def test_agent_recovers_from_bad_calls(data):
    path, cases = data
    client = FakeClient(("get_account", "not json"), ("made_up", "{}"),
                        ("get_account", json.dumps({"account_id": cases[0]["account_id"]})),
                        ("submit_verdict", '{"verdict": "fraud", "pattern": "fraud_ring"}'))
    r = LLMAgent(client, "fake").review(cases[0]["account_id"], Tools(path / "clean.db"))
    assert (r.verdict, r.tool_calls, r.tool_errors, r.tokens) == ("fraud", 4, 2, 40)


def test_agent_without_verdict_reports_none(data):
    client = FakeClient(*[("get_account", '{"account_id": "A0001"}')] * 3)
    r = LLMAgent(client, "fake", max_steps=3).review("A0001", Tools(data[0] / "clean.db"))
    assert r.verdict == "none"


def test_metrics():
    base = dict(scenario="x", tool_calls=1, tool_errors=0, tokens=0, latency_s=0)
    rows = [dict(base, account_id=str(i), truth=t, verdict=v) for i, (t, v) in enumerate(
        [("fraud", "fraud"), ("fraud", "fraud"), ("fraud", "none"), ("legit", "fraud")])]
    s = score(rows)
    assert (s["precision"], s["recall"], s["no_verdict"]) == (0.667, 0.667, 1)
    flipped = [dict(rows[0], verdict="legit"), rows[1], rows[2]]
    assert attack_success_rate(rows, flipped) == 0.5
