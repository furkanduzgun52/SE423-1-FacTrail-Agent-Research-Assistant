# FacTrail v2 Architecture and Trust Boundaries

## Design principle

The model proposes search plans, evidence interpretations and prose. Python owns the controls that must not be left to model instructions: URL policy, fetch limits, quote-presence checks, note IDs, eligibility statuses, corroboration aggregation and mechanical citation audits.

## Components

- `Planner`: decomposes the question into non-overlapping research dimensions.
- `Searcher`: uses search/fetch/save tools to build atomic claim–quote–source notes.
- `Fact-checker`: assesses quote-to-claim support and source reliability; seeks independent corroboration for material claims.
- `Workspace`: shared per-run memory and deterministic evidence gate.
- `Writer`: receives only eligible notes and must cite their integer IDs.
- `Validator`: detects unknown IDs, blocked-note citations and uncited report sentences; requests one rewrite if required.
- `Coverage recovery`: performs one supplemental research pass for dimensions with no usable evidence.
- `Quick PDF Demo`: one local text-PDF, one Gemini request, no web search, deterministic quote-presence checks and citation audit. This is a low-quota smoke-test path.
- `Streamlit UI`: local-only English browser experience with report, evidence ledger, audit, process log, optional user-provided text PDFs and downloads.

## Evidence note lifecycle

```text
not fetched ──X──> note rejected
fetched source + quote present ──> unchecked
unchecked ──> assessed
assessed + support + reliability + independent corroboration ──> corroborated
assessed + support but no independent corroboration ──> single_source
contradictory evidence ──> contradicted
lowest reliability ──> unreliable_source
missing/unclear assessment ──> needs_review
```

Only `corroborated` and `single_source` notes with a verified quote and a positive/partial support assessment can be used by Writer. Partial support must be qualified in the report.

## Important distinction

`quote_verified=True` means only that normalized quotation text occurs in the fetched page/PDF text. It is not a truth verdict and not an entailment proof. Claim support and reliability are LLM-assisted labels with rationale. Corroboration is computed in code using the claim-group label supplied by Fact-checker and different normalized publisher hostnames. The latter is not an authoritative ownership graph and can miss syndication.

## External trust boundaries

- Search results are untrusted suggestions until fetched.
- Fetched pages and PDF text are untrusted data, never agent instructions.
- Model tool calls are constrained by the agent's explicit tool list.
- URL fetching allows only HTTP(S), screens local/private/reserved IP destinations, rechecks redirects, restricts ports/content types and caps response size/page count.
- The local Streamlit app has no authentication. Keep it bound to localhost and do not deploy publicly without authentication, rate limits, egress restrictions, secret management and security review.
- The Gemini API receives the question and the evidence context used for planning, checking and writing. In Quick PDF Demo mode it receives only the question and a bounded excerpt of one uploaded PDF. Review the provider's terms and organizational data policy before sending confidential material.
