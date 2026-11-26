"""
Settings an operator declared but left blank.

A copied ``local.settings.json`` template and an empty deployment-slot setting both
look like this. Read as a value, a blank number is unparseable and takes its whole
settings group down: a 503 on every run, and on Azure a host that will not load,
because ``function_app.py`` reads the job settings at import.
"""
from __future__ import annotations

import pytest

from noveintel_complaints.config import (
    ApiSettings,
    JobSettings,
    PricingSettings,
    Settings,
    StorageSettings,
)

BLANKABLE = [
    (Settings, "CORE42_REQUEST_TIMEOUT", "request_timeout"),
    (StorageSettings, "NOVECOMP_STORAGE_SAS_TTL_SEC", "sas_ttl_sec"),
    (JobSettings, "NOVECOMP_JOB_TTL_SEC", "ttl_sec"),
    (JobSettings, "NOVECOMP_JOB_MAX_RUNTIME_SEC", "max_runtime_sec"),
    (JobSettings, "NOVECOMP_JOB_MAX_CONCURRENT", "max_concurrent"),
    (ApiSettings, "NOVECOMP_MAX_RECORDS", "max_records"),
    (JobSettings, "NOVECOMP_JOB_BACKEND", "backend"),
    (JobSettings, "NOVECOMP_JOB_DIR", "dir"),
    (PricingSettings, "CORE42_INPUT_COST_PER_1M", "input_cost_per_1m"),
    (ApiSettings, "NOVECOMP_LOG_LEVEL", "log_level"),
]


@pytest.mark.parametrize(("group", "variable", "field"), BLANKABLE)
@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_variable_means_unset(group, variable, field, blank, monkeypatch):
    monkeypatch.setenv("CORE42_API_KEY", "test-key")
    monkeypatch.delenv(variable, raising=False)
    unset = getattr(group(), field)

    monkeypatch.setenv(variable, blank)
    assert getattr(group(), field) == unset


def test_a_bad_value_is_still_refused(monkeypatch):
    """Blank is "not this one"; a typo is still a typo."""
    monkeypatch.setenv("NOVECOMP_JOB_MAX_CONCURRENT", "two")
    with pytest.raises(ValueError):
        JobSettings()


class TestDeepReviewReasoning:
    """gpt-5.1 does no reasoning unless asked, so the deep review must ask."""

    def test_defaults_to_the_main_model_at_low_effort(self, monkeypatch):
        from noveintel_complaints.core42 import DEEP_MODEL, reload_settings

        monkeypatch.setenv("CORE42_MODEL", "gpt-5.1")
        monkeypatch.delenv("CORE42_MODEL_DEEP", raising=False)
        monkeypatch.delenv("LLM_DEEP_REASONING_EFFORT", raising=False)
        try:
            s = reload_settings()
            assert s.resolve_model(DEEP_MODEL) == "gpt-5.1" and s.deep_reasoning_effort == "low"
            monkeypatch.setenv("CORE42_MODEL_DEEP", "o4-mini")
            monkeypatch.setenv("LLM_DEEP_REASONING_EFFORT", "none")
            s = reload_settings()
            assert s.resolve_model(DEEP_MODEL) == "o4-mini" and s.deep_reasoning_effort == ""
            monkeypatch.setenv("LLM_DEEP_REASONING_EFFORT", "extreme")
            with pytest.raises(ValueError, match="LLM_DEEP_REASONING_EFFORT"):
                reload_settings()
        finally:
            monkeypatch.delenv("CORE42_MODEL_DEEP", raising=False)
            monkeypatch.delenv("LLM_DEEP_REASONING_EFFORT", raising=False)
            reload_settings()

    def test_a_model_rejecting_the_effort_is_asked_again_without_it(self, monkeypatch):
        import httpx
        from openai import BadRequestError

        from noveintel_complaints.core42 import messages as m

        sent = []

        class _Resp:
            choices = [type("C", (), {"message": type("M", (), {"content": "ok", "tool_calls": None})(),
                                      "finish_reason": "stop"})()]
            usage = type("U", (), {"prompt_tokens": 1, "completion_tokens": 1})()
            model = "x"

        def fake_create(**kwargs):
            sent.append(kwargs.get("reasoning_effort"))
            if kwargs.get("reasoning_effort"):
                raise BadRequestError("Unsupported parameter: 'reasoning_effort'",
                                      response=httpx.Response(400, request=httpx.Request("POST", "http://x")), body=None)
            return _Resp()

        monkeypatch.setenv("CORE42_API_KEY", "test-key")
        monkeypatch.setattr(m, "create_chat_completion", fake_create)
        monkeypatch.setattr(m, "_effort_unsupported", set())
        client = m.Core42Client(api_key="k", model="gpt-4.1")
        for _ in range(2):
            client.messages.create(model="gpt-4.1", max_tokens=10, messages=[{"role": "user", "content": "hi"}],
                                   reasoning_effort="medium")
        assert sent == ["medium", None, None]  # rejected once, then never sent to that model again


class TestSingleToolCall:
    """Every request with tools asks for exactly one tool call (parallel_tool_calls=false)."""

    @staticmethod
    def _response():
        from types import SimpleNamespace

        call = SimpleNamespace(id="t1", function=SimpleNamespace(name="label", arguments='{"cases": []}'))
        message = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
                               usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1), model="x")

    def _client(self, monkeypatch, fake):
        from noveintel_complaints.core42 import messages as m

        monkeypatch.setenv("CORE42_API_KEY", "test-key")
        monkeypatch.setattr(m, "create_chat_completion", fake)
        monkeypatch.setattr(m, "_parallel_unsupported", set())
        monkeypatch.setattr(m, "_tools_unsupported", False)
        return m, m.Core42Client(api_key="k", model="gpt-5.1")

    TOOL = {"name": "label", "description": "d", "input_schema": {"type": "object", "properties": {"cases": {"type": "array"}}}}

    def test_tools_ask_for_one_call_and_plain_requests_do_not(self, monkeypatch):
        sent = []

        def fake(**kwargs):
            sent.append(kwargs.get("parallel_tool_calls"))
            return self._response()

        _, client = self._client(monkeypatch, fake)
        client.messages.create(model="gpt-5.1", max_tokens=10, messages=[{"role": "user", "content": "x"}],
                               tools=[self.TOOL], tool_choice={"type": "any"})
        client.messages.create(model="gpt-5.1", max_tokens=10, messages=[{"role": "user", "content": "x"}])
        assert sent == [False, None]

    def test_a_rejection_is_retried_without_it_and_never_means_json_mode(self, monkeypatch):
        import httpx
        from openai import BadRequestError

        sent = []

        def fake(**kwargs):
            sent.append(kwargs.get("parallel_tool_calls"))
            if kwargs.get("parallel_tool_calls") is False:
                raise BadRequestError("Unsupported parameter: 'parallel_tool_calls'",
                                      response=httpx.Response(400, request=httpx.Request("POST", "http://x")), body=None)
            return self._response()

        m, client = self._client(monkeypatch, fake)
        for _ in range(2):
            message = client.messages.create(model="gpt-5.1", max_tokens=10, messages=[{"role": "user", "content": "x"}],
                                             tools=[self.TOOL], tool_choice={"type": "any"})
            assert message.content[0].type == "tool_use"
        assert sent == [False, None, None]  # rejected once, then never sent to that model again
        assert m._tools_unsupported is False  # the JSON-mode fallback was not triggered
