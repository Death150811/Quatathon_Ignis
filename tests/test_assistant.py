"""Ассистент «Объясни этот счёт»: локальные ответы и запрос к внешней модели."""

import json
import re
import sys
from types import SimpleNamespace

import pytest

from conftest import DATA
from trace_lite import analyze, llm, load_csv
from trace_lite.assistant import QUESTIONS, answer


def flagged(real) -> list[str]:
    return list(real.accounts.loc[real.accounts["risk_score"] >= 40, "account"])


def test_every_question_is_answered_for_every_account(real):
    known = set(real.transactions["transaction_id"])
    for account in list(real.accounts["account"])[::9]:
        for question in QUESTIONS:
            lines = answer(real, account, question)
            assert lines and all(lines)
            cited = re.findall(r"\[([^\]]+)\]", "\n".join(lines))
            assert set(cited) <= known, (account, question)


def test_answer_about_risk_cites_operations(real):
    account = flagged(real)[0]
    text = "\n".join(answer(real, account, "why"))
    assert re.search(r"\[T\d+\]", text) and "О вине она не говорит" in text


def test_request_has_no_account_numbers_and_no_cities(real):
    cities = [c for c in real.transactions["city"].unique() if c]
    for account in flagged(real):
        payload = llm.build_payload(real, account)
        sent = llm.request_text(payload, f"Что не так со счётом {account}?")
        assert not re.search(r"ACC\d", sent), account
        assert not [c for c in cities if c in sent], account
        assert "₸" not in sent, account  # суммы наружу тоже не уходят
        assert payload.data["операции"]


def test_aliases_are_turned_back_and_references_are_checked(real):
    account = flagged(real)[0]
    payload = llm.build_payload(real, account)
    first = payload.data["операции"][0]["id"]
    assert llm.reveal(payload, "SUBJ платил") == f"{account} платил"
    cited, unknown = llm.check_answer(payload, f"Да [{first}], а ещё [T999999] и [CP1].")
    assert cited == [first] and unknown == ["T999999"]


def test_without_the_library_the_user_gets_a_plain_message(real, monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(llm.LLMUnavailable, match="requirements-ai"):
        llm.ask(llm.build_payload(real, flagged(real)[0]), "", "key")


class FakeClient:
    """Подменяет anthropic.Anthropic: запоминает запрос и отдаёт заданный ответ."""

    requests: list[dict] = []
    stop_reason = "end_turn"
    text = ""

    def __init__(self, **options):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        return SimpleNamespace(stop_reason=self.stop_reason, content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=self.text),
        ])


def test_model_answer_is_revealed_and_checked(real, monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    account = flagged(real)[0]
    payload = llm.build_payload(real, account)
    first = payload.data["операции"][0]["id"]
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(FakeClient, "requests", [])
    monkeypatch.setattr(FakeClient, "text", f"SUBJ: быстрая пересылка [{first}].")

    result = llm.ask(payload, "", "test-key")

    assert result.text == f"{account}: быстрая пересылка [{first}]."
    assert result.cited == [first] and not result.unknown and not result.truncated
    request = FakeClient.requests[0]
    assert request["model"] == llm.MODEL and request["fallbacks"] == "default"
    body = request["messages"][0]["content"]
    assert json.dumps(payload.data, ensure_ascii=False) in body and account not in body


def test_refusal_is_reported_not_shown_as_an_answer(real, monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(FakeClient, "stop_reason", "refusal")
    with pytest.raises(llm.LLMUnavailable, match="отказалась"):
        llm.ask(llm.build_payload(real, flagged(real)[0]), "", "test-key")


def test_numeric_account_numbers_are_not_sent():
    """Номера счетов из одних цифр тоже остаются на компьютере, даже вписанные в вопрос."""
    text = DATA.read_text(encoding="utf-8-sig")
    analysis = analyze(load_csv(re.sub(r"ACC(\d{4})", r"4400\1", text).encode()).df)
    known = set(analysis.accounts["account"])
    for account in list(analysis.accounts["account"])[:60]:
        sent = llm.request_text(llm.build_payload(analysis, account), f"что с {account}?")
        assert not known & set(re.findall(r"\d{8}", sent)), account
