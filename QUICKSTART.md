# FacTrail - Quick Start

**Course:** Introduction to Agent AI  
**Prepared by:** Furkan S.

## 1. Requirements

- Windows 10/11
- Python 3.11 or newer, including the Python Launcher (`py`)
- A Gemini API key from Google AI Studio
- Internet access for first-time dependency installation and Gemini requests

## 2. First launch

1. Extract the project ZIP to a normal folder (not inside the ZIP preview).
2. Double-click `start_factrail.bat`.
3. On first launch, the script creates `.env` and opens it in Notepad.
4. Replace `your_gemini_api_key_here` with your real key, save `.env`, and close Notepad.
5. The script creates a virtual environment, installs dependencies, and opens the local app in your browser.

On later launches, double-click `start_factrail.bat` again. The dependency installation is skipped unless the local environment is rebuilt.

## 3. Get a result with the lowest request usage

The app opens in **Quick PDF Demo** mode by default.

- The one-page source is `examples/low_quota_demo.pdf`.
- The matching prompt is `examples/low_quota_demo_question.txt`.
- The PDF is attached automatically; no manual upload is required.
- Click **Start research**.
- This mode makes one Gemini model request, performs no web search, and does not run the multi-agent planning/search loop.
- Review **Research report**, **Evidence records**, and **Quality audit**.

The included PDF is synthetic teaching material made only to test the workflow. It is not a real research source and must not be cited as independent academic evidence. Extraction and claim assessment happen in one model pass; this is not an independent second-pass fact-check.

The one-request demo still requires an available Gemini API quota. If the Google project has already reached its daily limit, the provider will reject the request; the application cannot bypass that limit.

## 4. Run full web research

Select **Full Web Research** in the app. Enter a focused question and optionally upload text-based PDF sources. This mode uses the Planner, Searcher, Fact-checker, and Writer agents and may consume several model requests. The default hard cap is six Gemini requests per run. Quota-related settings are clamped in `config.py`, so older `.env` values cannot silently restore the previous 70-request limit.

To keep usage low:

- Keep questions narrow and avoid combining unrelated topics.
- Leave `CHECKER_SEEKS_CORROBORATION=0` unless a broader corroboration pass is necessary.
- Do not run `evaluate.py` as a normal user test; evaluations repeat model requests and can use substantial quota.
- The app does not automatically retry transient API failures; this avoids silently spending additional requests.

## 5. Manual commands

Run the browser app:

```powershell
streamlit run app.py
```

Run the automated tests (no Gemini API key required):

```powershell
pytest -q
```

Run the CLI research pipeline (full web research; quota-limited):

```powershell
python main.py "What evidence supports the use of retrieval-augmented generation?"
```

## 6. Evidence and safety notes

- A quote-presence check confirms that normalized quote text occurs in the extracted source text. It does not prove that the quote logically entails the claim.
- Claim-support and source-reliability assessments are model-assisted. Review them manually, especially for high-impact decisions.
- Only text-based PDFs are supported. Scanned/image-only PDFs require OCR, which is not included.
- Research questions and selected evidence text are sent to the configured Gemini API. Do not upload confidential or personal content unless its use is approved.
- The Streamlit application is intended for localhost only. Do not expose it publicly without authentication and a separate security review.
