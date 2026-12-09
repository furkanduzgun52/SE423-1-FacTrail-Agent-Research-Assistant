"""Central configuration for FacTrail.

Quota-related environment settings are deliberately bounded so an old .env
file cannot silently restore the previous high-consumption defaults.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is a declared dependency
    pass

ROOT_DIR = Path(__file__).resolve().parent


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    """Read an integer environment value and clamp it to a safe range."""
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "").strip()
    model: str = os.getenv("RESEARCH_MODEL", "gemini-4-hydrogen").strip()
    # Quota-related hard ceilings: old .env files are clamped to these values.
    max_search_results: int = _bounded_int("MAX_SEARCH_RESULTS", 3, 1, 3)
    max_notes_per_subquestion: int = _bounded_int("MAX_NOTES_PER_SUBQUESTION", 2, 1, 2)
    max_subquestions: int = _bounded_int("MAX_SUBQUESTIONS", 2, 1, 2)
    max_page_bytes: int = _bounded_int("MAX_PAGE_BYTES", 4 * 1024 * 1024, 256 * 1024, 4 * 1024 * 1024)
    max_pdf_pages: int = _bounded_int("MAX_PDF_PAGES", 30, 1, 30)
    request_timeout_seconds: int = _bounded_int("REQUEST_TIMEOUT_SECONDS", 25, 5, 60)
    max_redirects: int = _bounded_int("MAX_REDIRECTS", 3, 0, 3)
    retry_attempts: int = _bounded_int("RETRY_ATTEMPTS", 1, 1, 1)
    # Full web research is hard-capped at six Gemini requests per run.
    max_requests_per_minute: int = _bounded_int("MAX_REQUESTS_PER_MINUTE", 3, 1, 10)
    max_model_calls_per_run: int = _bounded_int("MAX_MODEL_CALLS_PER_RUN", 6, 1, 6)
    searcher_max_turns: int = _bounded_int("SEARCHER_MAX_TURNS", 2, 1, 2)
    checker_max_turns: int = _bounded_int("CHECKER_MAX_TURNS", 1, 1, 1)
    history_keep_turns: int = _bounded_int("HISTORY_KEEP_TURNS", 1, 0, 2)
    max_output_tokens: int = _bounded_int("MAX_OUTPUT_TOKENS", 2048, 512, 2048)
    demo_max_input_chars: int = _bounded_int("DEMO_MAX_INPUT_CHARS", 9000, 1000, 9000)
    checker_seeks_corroboration: bool = os.getenv("CHECKER_SEEKS_CORROBORATION", "0") == "1"
    # --- network (authorised proxy / corporate egress) ---
    proxy_url: str = (os.getenv("FACTRAIL_PROXY") or os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY") or "").strip()
    skip_dns_check: bool = os.getenv("FACTRAIL_SKIP_DNS_CHECK", "0") == "1"
    run_dir: Path = ROOT_DIR / "data" / "runs"


settings = Settings()
