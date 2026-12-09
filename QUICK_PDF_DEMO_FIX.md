# Quick PDF Demo — v2.2 reliability notes

## What changed

- The demo still makes **at most one Gemini request** and never calls web search.
- Empty, malformed, or unusable JSON no longer silently looks like a successful empty extraction.
- If Gemini is unavailable (including a temporary 503) or returns no usable `notes`, FacTrail switches to a local sentence-extraction fallback.
- The fallback does not call Gemini again. It copies source sentences from the PDF and sends them through the existing deterministic quote-presence check.
- Fallback notes are labelled `deterministic_source_statement`. They are source-statement candidates, not independent fact-checks and not corroborated by external sources.
- The UI shows the extraction mode, API diagnostic, and a raw response preview for debugging.

## Expected behavior

1. With a valid Gemini JSON response, the demo uses the model's extracted notes.
2. With invalid/empty model output, the demo uses local fallback extraction.
3. With a 503 or another model exception, the demo uses local fallback extraction and displays the provider error.
4. The run uses no more than one model request. Local extraction and quote verification use Python only.

## Verification

Run from the project directory:

```powershell
.venv\Scripts\activate
python -m pytest -q
```

The bundled test suite includes tests for normal model output, invalid JSON fallback, provider-error fallback, and the one-request ceiling.
