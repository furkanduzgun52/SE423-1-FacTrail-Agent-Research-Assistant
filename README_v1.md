Demo: <YouTube linki eklenecek>  
**Ad Soyad:** Furkan S. Düzgün  
**Ders:** Introduction to Agent AI

# Multi-Agent Research Assistant (cited reports from web sources)

Planner → Searcher → Fact-checker → Writer, all on the Gemini API (`google-genai` SDK, manual tool-use loop)
and a shared notes store (`Workspace`).

## Setup
```bash
pip install -r requirements.txt
```
Copy `.env.example` to `.env` and add your Gemini API key:
```bash
cp .env.example .env
# Edit .env and set:
# GEMINI_API_KEY=your_key_here
```
Optional overrides:
- `RESEARCH_MODEL` (default: `gemini-3.1-flash-lite`; `gemini-3.5-flash-lite` was also used during evaluation)
- `TAVILY_API_KEY` (optional; falls back to free DuckDuckGo search via `ddgs`)

## Run
```bash
python main.py "How does the Model Context Protocol work?"   # single report -> last_run.json
python evaluate.py 3                                          # quick eval on 3 questions
python evaluate.py                                            # all 12 questions -> results.json / results.md
```

## How citations are guaranteed
`save_note` rejects a note unless (1) the URL was fetched this run and (2) the quote appears verbatim
in that page. The writer can only cite note ids; the Sources list is generated from the store, and
`validate_report` flags unknown ids and uncited sentences.

## Known limitations
- Verbatim quote ≠ the claim is *true*; the fact-checker is an LLM and can be wrong.
- JS-heavy / paywalled pages fail to fetch; PDFs are not parsed.
- LLM judge is noisy: use `key_facts` in `questions.json` and spot-check manually.
- Baseline citation validity only checks that URLs load (`HTTP < 400`), not that they support the claim.
