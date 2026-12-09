# Changelog

## FacTrail v2 — 2026-12-06

- Blocked unchecked, contradicted and unreliable evidence from Writer.
- Added separate claim-support and reliability assessments.
- Moved corroboration status calculation into deterministic Workspace logic.
- Added URL/redirect safety checks, size limits, supported content types and text-PDF extraction with page references.
- Added coverage recovery and post-generation citation audit with one correction attempt.
- Added local Streamlit interface and local run history.
- Reworked evaluation to separate deterministic citation/evidence metrics from subjective LLM-judge scores, and added a single-agent web ablation.
- Added unit tests for evidence gates, source independence heuristics and report citation checks.
- Preserved original project report and experiment outputs under `legacy/`.


## FacTrail v2.1 — 2026-12-09

- Converted the Streamlit interface and setup documentation to English.
- Added a bundled one-page synthetic PDF and sample question for a one-request, no-web-search demo.
- Added a local-PDF evidence extraction path that uses one Gemini request and deterministic quote/citation checks.
- Reduced full-research defaults and imposed hard quota-related configuration ceilings to protect against stale `.env` values.
- Disabled automatic retries by default to avoid unplanned extra model requests.
- Added course and author metadata: Introduction to Agent AI; Furkan S.


## v2.2 — Quick PDF Demo reliability revision

- Added transparent local sentence-extraction fallback when Gemini returns empty/invalid JSON or a transient API error.
- Fallback quotations are checked against extracted PDF text by the existing deterministic evidence gate; no second API call is made.
- Fallback evidence is explicitly labelled as source-statement candidates and is not represented as independent fact-checking.
- Added raw model response preview and API diagnostics to Run details.
- Improved JSON parsing so malformed responses are diagnosable instead of silently appearing as a successful empty extraction.
