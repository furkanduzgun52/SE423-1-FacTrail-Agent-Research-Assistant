# FacTrail — Evidence-first Multi-Agent Research Assistant

**Course:** Introduction to Agent AI  
**Prepared by:** Furkan S.

FacTrail is a local-first research assistant designed to make **source traceability and evidence-based citation** more reliable. It coordinates four specialized agents — Planner, Searcher, Fact-checker and Writer — around a shared evidence ledger.

> FacTrail does not claim that an LLM citation is automatically true. It checks quotation presence in fetched source text with deterministic code, separately assesses whether the quotation supports the stated claim, and blocks unchecked or contradicted evidence from report writing.

## Low-quota quick demo (recommended first run)

The app opens in **Quick PDF Demo** mode. It automatically loads `examples/low_quota_demo.pdf` and the suggested prompt in `examples/low_quota_demo_question.txt`. The demo makes at most one Gemini model request, does not use web search, and skips the planner/searcher multi-agent loop. If Gemini returns empty/invalid JSON or is temporarily unavailable, a clearly labelled local fallback extracts source sentences and validates their exact presence without another API request. Fallback records are source-statement candidates, not independent fact-checks.

The one-request demo performs extraction and claim assessment in a single model pass; it is a smoke test, not a separate second-pass fact-check. The included PDF is synthetic teaching material, not an independent academic source. The one-request demo still requires that the Gemini API project has remaining quota; no application can bypass a provider-side daily quota limit.

## What is new in v2.2

- **Quick demo resilience:** local quote-extraction fallback, transparent API diagnostics, raw response preview, and regression tests for malformed model output and 503 errors. The fallback never makes an additional model request.

## What is new in v2

- **Strict evidence gate:** unchecked, contradicted and unreliable notes are excluded from Writer's evidence set.
- **Quote-presence check:** a note is rejected unless its URL was fetched during the current run and its quotation is present as a complete normalized phrase in the extracted page text; the surrounding context is also stored for review.
- **Independent-source check:** corroboration is computed by the Workspace only when two supporting notes share a narrow claim group and originate from different publisher domains. `www` and common subdomains do not count as separate publishers.
- **Claim–evidence assessment:** the Fact-checker records `supports`, `partially_supports`, `contradicts` or `unclear`, a 1–5 source reliability assessment and a rationale. Scores of 1–2 are blocked from report writing.
- **Report audit:** checks known citation IDs, writer eligibility, sentence citation coverage, and missing/blocked references. A failed audit triggers one constrained rewrite attempt.
- **Research coverage recovery:** the system performs one additional evidence search for planned dimensions with no usable evidence.
- **Safer source retrieval:** HTTP/HTTPS-only URLs, DNS/IP screening, redirect re-validation, download limits and a supported content-type allowlist. Text PDFs can be parsed with page references.
- **Everyday interface:** local Streamlit app, run history, evidence ledger, quality audit and Markdown/JSON exports. Users can also add their own text-based PDFs; quotations retain page numbers.
- **Repeatable evaluation:** resumable multi-run evaluation with deterministic metrics separated from subjective LLM-judge scores.

## Quick start (Windows)

For step-by-step setup, see [`QUICKSTART.md`](QUICKSTART.md). On Windows, double-click `start_factrail.bat`; on first launch it creates `.env`, opens Notepad for the Gemini key, creates the virtual environment, installs dependencies, and starts the local app.

### Manual setup (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and set:

```dotenv
GEMINI_API_KEY=your_real_key
TAVILY_API_KEY=
RESEARCH_MODEL=gemini-4-hydrogen
```

`TAVILY_API_KEY` is optional. When it is empty, FacTrail uses DuckDuckGo via `ddgs`.

### Start the browser interface

The default **Quick PDF Demo** uses one Gemini request and no web search. Select **Full Web Research** when you need the four-agent online research workflow; it is capped at six Gemini requests per run by default.


```powershell
streamlit run app.py
```

Streamlit opens a local browser page. Enter a question, run the research pipeline, inspect the report and evidence ledger, then download Markdown or JSON.

### Use the command line

```powershell
python main.py "How does retrieval-augmented generation work and what are its limitations?"
```

Each run is saved under `data/runs/` as JSON.

### Run the evaluation

```powershell
python evaluate.py --limit 12 --repeats 3
```

The default evaluation compares three setups: (1) the specialist multi-agent pipeline, (2) one web-enabled agent using the same evidence tools, and (3) a direct no-tool LLM baseline. The optional blind LLM judge compares report quality. This can consume substantial API quota. For a quicker evidence-metrics run without the direct baseline or judge:

```powershell
python evaluate.py --limit 3 --repeats 1 --skip-baseline
```

To skip both baselines and measure only FacTrail's deterministic checks:

```powershell
python evaluate.py --limit 3 --repeats 1 --skip-baseline --skip-single-agent
```

Evaluation outputs are written to `evaluation/results_v2.json` and `evaluation/summary_v2.md`. The script resumes completed question/repeat pairs. Evaluations can make many model requests; do not run them when your primary goal is a minimal-quota functionality test.

### Run the tests

```powershell
pytest -q
```

## How the evidence gate works

1. **Fetch before save.** The source URL must have been fetched in the current research run.
2. **Quote presence.** The quotation must occur in extracted source text after normalization of case, punctuation and whitespace. This is not byte-for-byte matching; the normalization rule is recorded.
3. **Claim support.** The Fact-checker assesses whether the quote supports, partially supports, contradicts or does not establish the claim.
4. **Reliability.** The Fact-checker records a source reliability score and rationale. A simple domain hint is stored separately; it is not treated as proof of authority.
5. **Corroboration.** The Workspace, not the LLM, computes a `corroborated` status when at least two supporting notes in the same narrowly defined claim group come from different publisher domains. This is a conservative heuristic, not a perfect publisher-ownership database.
6. **Writer eligibility.** Only notes with a verified quote, an assessment, and a final status of `corroborated` or `single_source` can be used by Writer. Contradicted, unreliable, unchecked and needs-review notes are blocked.
7. **Mechanical audit.** The report is checked for unknown IDs, references to blocked notes and uncited sentences. A pass means these mechanical rules passed — it does **not** prove logical entailment for every sentence.

## Evidence statuses

| Status | Meaning | Writer may use it? |
|---|---|---|
| `corroborated` | Two or more distinct publisher domains support the same claim group | Yes |
| `single_source` | At least one assessed source supports or partially supports the claim, but corroboration is not established | Yes, with qualification |
| `contradicted` | The evidence contradicts the stated claim | No |
| `unreliable_source` | The reliability assessment is weak (score 1–2) | No |
| `needs_review` | Assessment is missing or the evidence is unclear | No |
| `unchecked` | Not yet assessed | No |

## Quota controls

- Quick PDF Demo: at most one Gemini request, no web-search call and at most 9,000 document characters sent to the model. If Gemini is unavailable or returns unusable JSON, a clearly labelled local sentence-extraction fallback verifies exact PDF quotes without another API request. Fallback records are source-statement candidates, not independent fact-checks.
- Full Web Research: at most six Gemini requests per run by default; no automatic retry is made.
- Search results, sub-questions, searcher turns, checker turns and output tokens have conservative caps.
- Quota-related values are clamped in `config.py`, so stale values in an older `.env` file cannot restore the previous 70-request default.
- A provider-side daily quota that is already exhausted will still reject the one-request demo. FacTrail cannot reset or bypass Google quota.

## Current technical boundaries

- A quotation appearing on a page proves **presence**, not that the quotation entails the claim.
- Claim-support and source-reliability assessments are LLM-assisted. They can be wrong and must be reviewed for high-impact use.
- Publisher independence uses normalized hostnames and a small public-suffix heuristic, not a full publisher ownership or Public Suffix List database. Syndicated/copied articles can still look independent.
- Some JavaScript-heavy, paywalled or bot-protected pages cannot be fetched. Scanned/image-only PDFs do not yet have OCR support; text-based PDFs are supported.
- The URL safety checks are a best-effort SSRF barrier. Do not expose this app publicly without a separately secured fetch service, authentication, network egress restrictions and deployment review.
- Run history is stored locally in `data/runs/`. The research question and fetched evidence are sent to the configured Gemini provider for model reasoning. Do not submit confidential or personal information unless the provider and your configuration are approved for it.
- For legal, medical, financial or safety decisions, use qualified primary sources and expert review.

## Architecture

```text
Quick PDF Demo (default)
   │
   └──► one local PDF ──► one Gemini request ──► quote check + citation audit

Full Web Research (optional)
   │
   ▼
Planner ──► research dimensions
   │
   ▼
Searcher(s) ──► web search ──► safe fetch ──► quote-checked evidence notes
   │                                                │
   ▼                                                ▼
Fact-checker ──► claim support + reliability ──► Workspace status gate
   │                                                │
   ├──► coverage recovery pass (where needed)       │
   │                                                ▼
   └────────────────────────────────────────────► Writer
                                                    │
                                                    ▼
                                   report + evidence ledger + audit
```

## Project structure

```text
FacTrail_v2/
├── agents.py          # agent prompts, Gemini tool loop and orchestration
├── tools.py           # safe fetching, search, Workspace, evidence gate
├── config.py          # environment-based settings
├── storage.py         # local research-run history
├── main.py            # CLI entry point
├── app.py             # English Streamlit local browser app
├── start_factrail.bat # Windows one-click local launcher
├── QUICKSTART.md      # English setup and usage guide
├── examples/          # Bundled one-page PDF and low-quota sample prompt
├── evaluate.py        # repeatable evaluation runner
├── questions.json     # original 12-question dataset
├── tests/             # deterministic unit tests
├── evaluation/        # v2 evaluation outputs
├── legacy/            # original project results/report for comparison
└── data/runs/         # local run history (not committed)
```

## Model configuration

The default is `gemini-4-hydrogen`, and it can be changed with `RESEARCH_MODEL`. Check Google's live [Gemini model catalogue](https://ai.google.dev/gemini-api/docs/models) before a long evaluation or deployment because model availability and lifecycle can change.

## License

No license has been added. Choose a license deliberately before accepting external contributions or distributing the project as open source.
