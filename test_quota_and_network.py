from __future__ import annotations

import json

import pytest
import requests

import agents
import tools
from config import settings
from ratelimit import CallBudget, QuotaExhausted, RateLimiter
from tools import Workspace, validate_public_url
from test_evidence_pipeline import add_page


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_rate_limiter_paces_requests_inside_the_window():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock.now, sleep=clock.sleep)
    limiter.wait(); limiter.wait()
    assert clock.t == 0
    limiter.wait()                       # third call must wait for the 60 s window
    assert 59 < clock.t < 61


def test_rate_limiter_honours_server_retry_hint():
    clock = FakeClock()
    limiter = RateLimiter(100, clock=clock.now, sleep=clock.sleep)
    limiter.block_for(12)
    limiter.wait()
    assert clock.t >= 12


def test_call_budget_reserves_calls_for_writer():
    budget = CallBudget(10, reserve=3)
    for _ in range(7):
        budget.consume()
    with pytest.raises(QuotaExhausted):
        budget.consume()
    budget.consume(final=True)           # writer may still use the reserve
    assert budget.used == 8


def test_retry_hint_and_daily_quota_detection():
    assert agents._retry_delay_seconds(Exception("429 ... Please retry in 12.5s.")) == 12.5
    assert agents._is_daily_quota_error(Exception("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel"))
    assert not agents._is_daily_quota_error(Exception("429 RESOURCE_EXHAUSTED per minute"))
    assert agents._is_transient_error(Exception("503 UNAVAILABLE"))
    assert not agents._is_transient_error(Exception("max_output_tokens=5000 is invalid"))


def test_old_tool_output_is_compacted():
    class Types:
        class Part:
            @staticmethod
            def from_function_response(name, response):
                return (name, response)
        class Content:
            def __init__(self, role, parts): self.role, self.parts = role, parts
    contents = ["task", "m1", None, "m2", None]
    turns = [{"index": 2, "parts": [("fetch_page", "x" * 5000)], "compacted": False},
             {"index": 4, "parts": [("fetch_page", "y" * 5000)], "compacted": False}]
    agents._compact_history(contents, turns, keep=1, types=Types)
    assert len(contents[2].parts[0][1]["result"]) < 500 and contents[4] is None


def test_checker_only_sees_unassessed_notes_without_context_excerpt():
    ws = Workspace()
    add_page(ws, "https://a.example.com/x", "Solar panels convert sunlight into electricity using photovoltaic cells.")
    ws.save_note("q", "Solar panels convert sunlight", "convert sunlight into electricity using photovoltaic cells", "https://a.example.com/x")
    view = json.loads(ws.checker_view())
    assert len(view) == 1 and "context_excerpt" not in view[0]
    ws.set_note_assessment(1, "supports", 4, "ok")
    assert ws.unassessed_notes() == [] and json.loads(ws.checker_view()) == []


def test_blocked_url_is_never_fetched_twice(monkeypatch):
    ws = Workspace()
    calls = []

    def fake_download(url):
        calls.append(url)
        resp = requests.Response(); resp.status_code = 403
        raise requests.exceptions.HTTPError("403", response=resp)

    monkeypatch.setattr(ws, "_download", fake_download)
    monkeypatch.setattr(tools, "validate_public_url", lambda u, resolve_dns=None: u)
    first = json.loads(ws.fetch_page("https://blocked.example.com/p"))
    second = json.loads(ws.fetch_page("https://blocked.example.com/p"))
    assert first["blocked"] and second["cached"] and len(calls) == 1


def test_search_results_are_cached(monkeypatch):
    ws = Workspace()
    ws._search_cache[("heat pumps", 7)] = "[]"
    assert ws.web_search("Heat Pumps", 7) == "[]"


def test_proxy_mode_skips_local_dns_but_keeps_local_blocks():
    object.__setattr__(settings, "proxy_url", "http://proxy.corp:8080")
    try:
        assert validate_public_url("https://does-not-resolve.invalid/x")  # proxy does DNS
        for bad in ("http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/"):
            with pytest.raises(ValueError):
                validate_public_url(bad)
    finally:
        object.__setattr__(settings, "proxy_url", "")


def test_quick_pdf_demo_uses_one_model_request_and_never_searches(monkeypatch):
    from pathlib import Path
    from agents import research_local_pdf_demo

    pdf_path = Path(__file__).resolve().parents[1] / "examples" / "low_quota_demo.pdf"
    quote = (
        "An evidence note should store one atomic claim, an exact quotation, "
        "its source URL and, when the source is a PDF, the page number."
    )
    output = json.dumps({
        "notes": [{
            "claim": "An evidence note stores an atomic claim, an exact quotation, its source URL, and a PDF page number when applicable.",
            "quote": quote,
            "support_verdict": "supports",
            "reliability_score": 3,
            "reason": "The quoted sentence states these fields directly.",
            "claim_group": "evidence-note-fields",
        }]
    })
    calls = []

    def fake_run_agent(system, task, tool_dicts, handlers, **kwargs):
        calls.append({"tool_dicts": tool_dicts, "max_turns": kwargs["max_turns"]})
        kwargs["budget"].consume(final=True)
        return output

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)
    result = research_local_pdf_demo(
        "Summarize the evidence note structure and cite the PDF.",
        [{"name": pdf_path.name, "data": pdf_path.read_bytes()}],
    )

    assert len(calls) == 1
    assert calls[0]["tool_dicts"] == []
    assert calls[0]["max_turns"] == 1
    assert result["model_calls"] == 1
    assert result["search_log"] == []
    assert len(result["notes"]) == 1
    assert result["notes"][0]["quote_verified"] is True
    assert result["notes"][0]["quote_page"] == 1
    assert result["validation"]["passes_mechanical_audit"] is True
    assert result["run_mode"] == "quick_pdf_demo"


def test_quota_defaults_are_hard_capped():
    assert 1 <= settings.max_model_calls_per_run <= 6
    assert settings.max_subquestions <= 2
    assert settings.max_search_results <= 3
    assert settings.searcher_max_turns <= 2
    assert settings.checker_max_turns == 1
    assert settings.retry_attempts == 1
    assert settings.max_output_tokens <= 2048


def test_legacy_high_quota_environment_values_are_clamped(monkeypatch):
    from config import _bounded_int

    monkeypatch.setenv("MAX_MODEL_CALLS_PER_RUN", "70")
    assert _bounded_int("MAX_MODEL_CALLS_PER_RUN", 6, 1, 6) == 6
    monkeypatch.setenv("RETRY_ATTEMPTS", "3")
    assert _bounded_int("RETRY_ATTEMPTS", 1, 1, 1) == 1


def test_quick_pdf_demo_uses_local_fallback_for_empty_or_invalid_model_output(monkeypatch):
    from pathlib import Path
    from agents import research_local_pdf_demo

    pdf_path = Path(__file__).resolve().parents[1] / "examples" / "low_quota_demo.pdf"
    calls = []

    def fake_run_agent(*args, **kwargs):
        calls.append(1)
        kwargs["budget"].consume(final=True)
        return "This is not valid JSON from the model."

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)
    result = research_local_pdf_demo(
        "Extract the key evidence workflow statements.",
        [{"name": pdf_path.name, "data": pdf_path.read_bytes()}],
    )

    assert len(calls) == 1
    assert result["model_calls"] == 1
    assert result["extraction_mode"] == "local_deterministic_fallback"
    assert len(result["notes"]) >= 3
    assert all(note["quote_verified"] for note in result["notes"])
    assert all(note["assessment_method"] == "deterministic_source_statement" for note in result["notes"])
    assert result["audit"]["eligible_notes"] >= 3
    assert result["validation"]["passes_mechanical_audit"]


def test_quick_pdf_demo_falls_back_without_second_request_on_provider_error(monkeypatch):
    from pathlib import Path
    from agents import research_local_pdf_demo

    pdf_path = Path(__file__).resolve().parents[1] / "examples" / "low_quota_demo.pdf"
    calls = []

    def fake_run_agent(*args, **kwargs):
        calls.append(1)
        kwargs["budget"].consume(final=True)
        raise RuntimeError("ServerError: 503 UNAVAILABLE")

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)
    result = research_local_pdf_demo(
        "Extract the key evidence workflow statements.",
        [{"name": pdf_path.name, "data": pdf_path.read_bytes()}],
    )

    assert len(calls) == 1
    assert result["model_calls"] == 1
    assert result["extraction_mode"] == "local_deterministic_fallback"
    assert "503 UNAVAILABLE" in result["model_error"]
    assert result["audit"]["eligible_notes"] >= 3
