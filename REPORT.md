# FacTrail v2 — Technical Design and Implementation Report

**Project:** FacTrail — Evidence-first Multi-Agent Research Assistant  
**Version:** 2.1  
**Course:** Introduction to Agent AI  
**Prepared by:** Furkan S.  
**Implementation date:** 9 December 2026

> This document describes the v2 implementation and evaluation design. The numeric results in `legacy/results_v1.md` and `legacy/results_v1.json` are from the original v1 experiment; they have not been regenerated for v2 and must not be presented as v2 performance results.

## 1. Objective

FacTrail is designed to help everyday users produce research reports whose citations are traceable to source material. The system distinguishes three separate questions:

1. **Source retrieval:** Was the referenced page or PDF actually fetched?
2. **Quotation presence:** Does the quoted passage occur in the extracted source text?
3. **Claim support:** Does the passage support the claim for which it is cited, and is the source suitable for the topic?

The first two checks are implemented as deterministic application rules. Claim support and source reliability are assessed by the Fact-checker model and stored with an explanation. They are not mathematical proofs and require human review for consequential decisions.

## 2. v2 Architecture

The full web-research mode uses four agents over a shared `Workspace` evidence ledger:

- **Planner:** decomposes the user's question into focused research dimensions and attempts to preserve all requested aspects.
- **Searcher:** searches the public web, safely fetches HTML/text/PDF sources and saves atomic claim–quote–source notes.
- **Fact-checker:** assesses whether each quotation supports its claim, assesses source reliability, searches for corroborating sources and records its rationale.
- **Writer:** receives only eligible evidence notes and writes a report with inline note-ID citations.

The Workspace owns the deterministic rules for quote presence, note IDs, status aggregation, evidence eligibility and source bibliography construction. The report validator checks unknown IDs, references to blocked evidence and uncited sentences. One constrained rewriting pass is attempted when the mechanical audit fails.

A coverage-recovery pass is performed for planned research dimensions that have no eligible evidence after the first verification pass. A separate Quick PDF Demo mode is provided for low-quota smoke testing: it accepts one local PDF, skips web search and planning, and uses one Gemini request to extract and assess evidence notes before deterministic quote-presence and citation checks.

## 3. Evidence Model

Each evidence note stores:

- Stable run-local note ID
- Research sub-question
- Atomic claim and claim-group label
- Quotation copied from the fetched source and its surrounding context excerpt
- Source title, publisher/host and URL
- Publication date when detectable, retrieval timestamp and content type
- PDF page number when available
- Quote-presence flag and matching method
- Claim-support verdict and reliability score
- Assessment rationale and final status

### 3.1 Status rules

| Status | Rule | Writer eligibility |
|---|---|---|
| `corroborated` | At least two supporting notes in the same narrow claim group from different normalized publisher domains | Eligible |
| `single_source` | At least one assessed supporting/partially supporting note, without independent corroboration | Eligible with qualification |
| `contradicted` | Fact-checker assesses that the quote contradicts the claim | Blocked |
| `unreliable_source` | Source reliability score of 1–2 | Blocked |
| `needs_review` | Missing or unclear assessment | Blocked |
| `unchecked` | No assessment has been recorded | Blocked |

The independent-domain rule is intentionally conservative but heuristic. It does not detect all common ownership, syndicated articles or copied press releases. A production system should integrate a fuller publisher identity and public-suffix dataset.

### 3.2 Quote-presence rule

`save_note` rejects a note when the URL was not fetched in the current run, the quote is too short, or the normalized quote does not appear as a complete phrase in extracted source text. The Workspace stores the surrounding text excerpt for human/agent context review. Normalization handles case, punctuation and whitespace. Consequently, this is normalized exact-substring matching rather than byte-for-byte equality.

A successful quote-presence check demonstrates that text occurs in a fetched source. It does not demonstrate that the source is true, authoritative or logically sufficient to prove the claim.

## 4. Security and Reliability

The v2 fetcher:

- Accepts HTTP and HTTPS only.
- Rejects credential-bearing URLs and non-standard ports.
- Screens localhost, private, loopback, link-local and reserved addresses through DNS/IP checks.
- Revalidates redirect destinations.
- Restricts content types and caps response size, redirects and PDF page count.
- Treats webpage and PDF contents as untrusted data, never as agent instructions.

These controls are a best-effort SSRF barrier, not a substitute for network egress policy, DNS pinning or a hardened fetch service. The Streamlit app is local-first and has no authentication. It must not be exposed publicly without authentication, rate limits, secure secret management and a deployment security review.

## 5. Everyday User Interface

The local Streamlit interface provides:

- A single research-question input
- Optional user-provided text-PDF sources with extracted page references
- Research progress logs
- Report view
- Evidence ledger with claims, quotations, page locations, source status and rationale
- Citation/evidence quality audit
- Research-dimension coverage and search activity
- Markdown and JSON exports
- Local run history

Research runs are saved in `data/runs/`. The application sends the question and evidence context to the configured Gemini API. Users should not submit confidential information unless the provider and account configuration are approved for it.

## 5.1 Low-Quota Quick PDF Demo

The default UI mode loads `examples/low_quota_demo.pdf` and the suggested question from `examples/low_quota_demo_question.txt`. It sends a compact extract of the PDF text to Gemini in one model request, with web search and additional agent turns disabled. Python then checks each returned quotation against the extracted PDF text, assigns note IDs, computes evidence status, and validates report citations. The sample PDF is explicitly labelled synthetic teaching material and is not an independent academic source. Extraction and claim assessment occur in the same model pass, so this path is a smoke test rather than a separate second-pass fact-check. The one-request limit reduces usage but cannot overcome an already-exhausted provider-side daily quota.

## 6. Evaluation Design

The original v1 dataset of 12 questions and their `key_facts` is preserved. The v2 evaluation runner supports repeated runs, resume behavior, and an optional direct LLM baseline plus blind LLM judging.

### Deterministic application metrics

- Quote-presence rate
- Eligible evidence-note rate
- Corroborated evidence-note rate
- Citation-ID validity
- Eligible-citation rate
- Sentence citation coverage
- Research-dimension coverage
- Mechanical audit pass rate
- Source-host diversity

### Subjective quality metrics

An optional blind LLM judge scores factual accuracy, completeness, source quality and key-fact coverage. These scores are subjective and should be supplemented by independent human annotators and, where possible, multiple judges.

The direct baseline's number of cited URLs is descriptive only. It is not compared numerically with FacTrail's evidence-note checks because URL count/reachability and quote-to-claim evidence checks measure different things.

### Recommended formal protocol

For a paper-quality evaluation:

1. Use at least 30–50 diverse research questions with a documented sampling strategy.
2. Run each system multiple times under the same model family, prompt constraints and time window.
3. The v2 evaluator implements a single-agent web-search ablation using the same Workspace and tool safeguards, so the specialist-agent handoffs can be compared with one generalist agent under a similar evidence policy.
4. Have human annotators label claim support, source authority, source independence and answer completeness.
5. Report means, standard deviations, confidence intervals and inter-annotator agreement.
6. Measure cost, token use, latency, retrieval failures and rate-limit failures.
7. Publish the dataset, prompts, evaluation code and anonymized outputs where licensing and privacy permit.

No v2 benchmark result is claimed in this report until `python evaluate.py` has been run on the v2 implementation.

## 7. Installation and Reproducibility

See `README.md` for Windows and cross-platform setup, local UI startup, CLI usage, test commands and evaluation commands. Unit tests in `tests/` validate the deterministic evidence gate without requiring an API key or live web access.

## 8. Known Limitations and Next Decisions

- Claim support and reliability labels are model-assisted.
- Domain-based independence is heuristic.
- Dynamic, paywalled and bot-protected sources may not be retrievable.
- Scanned PDF OCR is not yet included. User-provided text PDFs can be attached for an individual run, but there is no persistent document library.
- There is no user account, multi-user database, cloud deployment or authentication.
- The local app is the chosen first product surface because it delivers a usable browser experience while keeping API keys and run history on the user's computer. Public hosting should be a separate milestone after a stronger fetch boundary, authentication, quotas and privacy controls are implemented.

## 9. Summary

FacTrail v2 shifts from prompt-only citation discipline to an evidence-led architecture. The central engineering principle is that an LLM may propose claims and assessments, but Python decides whether quotes were fetched, whether IDs exist, which notes are eligible, how source corroboration is counted, and whether the report passes mechanical citation checks. This improves traceability while keeping the remaining semantic uncertainty explicit.
