"""Local-first Streamlit interface for FacTrail."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from agents import research, research_local_pdf_demo
from config import settings
from storage import list_runs, load_run, save_run

ROOT = Path(__file__).resolve().parent
DEMO_PDF = ROOT / "examples" / "low_quota_demo.pdf"
DEMO_QUESTION_FILE = ROOT / "examples" / "low_quota_demo_question.txt"
DEMO_QUESTION = DEMO_QUESTION_FILE.read_text(encoding="utf-8").strip() if DEMO_QUESTION_FILE.exists() else (
    "Using only the attached PDF, summarize the evidence workflow and cite every factual statement."
)

st.set_page_config(page_title="FacTrail | Evidence Research", page_icon="🔎", layout="wide")
st.title("🔎 FacTrail")
st.caption("Evidence-first research assistant | Introduction to Agent AI | Prepared by Furkan S.")
st.markdown(
    "FacTrail checks whether quotations appear in source text, assesses claim support, "
    "and audits report citations. A successful mechanical audit is not a guarantee of truth."
)

with st.sidebar:
    st.header("Research history")
    history = list_runs(limit=40)
    history_labels = [
        f"{item['generated_at'][:19]} | {item['question'][:48]} | {index + 1}"
        for index, item in enumerate(history)
    ]
    selected = st.selectbox("Open a previous run", options=["New research"] + history_labels, index=0)
    st.divider()
    st.subheader("Configuration")
    st.write(f"**Model:** `{settings.model}`")
    st.write(f"**Default run budget:** {settings.max_model_calls_per_run} model requests")
    st.write(f"**Web search:** {'Tavily' if settings.tavily_api_key else 'DuckDuckGo (full research only)'}")
    st.caption("API keys are read from the local .env file. Run history is stored in ./data/runs.")
    st.divider()
    st.caption(
        "FacTrail verifies quotation presence with code. Claim support and source reliability are "
        "model-assisted and should be reviewed by a person."
    )

if selected != "New research":
    index = history_labels.index(selected)
    result = load_run(history[index]["path"])
else:
    result = None
    mode = st.radio(
        "Research mode",
        options=["Quick PDF Demo (1 Gemini request, no web search)", "Full Web Research (higher quota use)"],
        index=0,
        horizontal=False,
    )
    quick_demo = mode.startswith("Quick PDF Demo")

    with st.form("research_form"):
        question = st.text_area(
            "Research question",
            value=DEMO_QUESTION,
            placeholder="Describe the topic and the evidence you need.",
            height=125,
        )
        uploaded_files = []
        if quick_demo:
            if DEMO_PDF.exists():
                st.info(
                    "The bundled one-page PDF will be attached automatically. "
                    "This mode makes one Gemini request, does not call web search, and uses a single-pass assessment. It is a low-quota smoke test, not an independent second-pass fact-check."
                )
                st.caption(f"Demo source: {DEMO_PDF.relative_to(ROOT)}")
            else:
                st.error("The bundled demo PDF is missing. Restore examples/low_quota_demo.pdf.")
        else:
            uploaded_files = st.file_uploader(
                "Upload text-based PDF sources (optional)",
                type=["pdf"],
                accept_multiple_files=True,
                help="Scanned/image-only PDFs are not supported because OCR is not included.",
            ) or []
            st.caption(
                "Full Web Research uses the Planner, Searcher, Fact-checker and Writer agents. "
                "It is limited by MAX_MODEL_CALLS_PER_RUN in .env."
            )
        st.caption("Do not upload confidential or personal documents unless your API provider and account settings are approved for them.")
        submitted = st.form_submit_button("Start research", type="primary", use_container_width=True)

    if submitted:
        if not question.strip():
            st.warning("Enter a research question first.")
        elif not settings.gemini_api_key:
            st.error("GEMINI_API_KEY is missing. Add your Gemini API key to the local .env file and restart FacTrail.")
        elif quick_demo and not DEMO_PDF.exists():
            st.error("The bundled demo PDF could not be found.")
        else:
            log_area = st.empty()
            log_lines: list[str] = []
            with st.status("FacTrail is analyzing the evidence...", expanded=True) as status:
                def add_log(message: str) -> None:
                    log_lines.append(message)
                    log_area.code("\n".join(log_lines[-25:]), language="text")

                try:
                    if quick_demo:
                        source_documents = [{"name": DEMO_PDF.name, "data": DEMO_PDF.read_bytes()}]
                        result = research_local_pdf_demo(
                            question.strip(), source_documents=source_documents, log=add_log
                        )
                    else:
                        source_documents = [
                            {"name": file.name, "data": file.getvalue()} for file in uploaded_files
                        ]
                        result = research(question.strip(), log=add_log, source_documents=source_documents)
                    path = save_run(result)
                    if result.get("stopped_early"):
                        status.update(label="Run stopped by the API quota or call budget", state="error", expanded=True)
                        st.warning(f"The run stopped early: {result['stopped_early']}")
                    else:
                        status.update(label="Research run completed", state="complete", expanded=False)
                    st.success(f"Run saved locally: {path.name}")
                except Exception as exc:
                    status.update(label="Research failed", state="error", expanded=True)
                    st.exception(exc)
                    result = None

if result:
    st.divider()
    audit = result.get("audit", {})
    validation = result.get("validation", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Evidence notes", audit.get("total_notes", 0))
    c2.metric("Eligible notes", audit.get("eligible_notes", 0))
    c3.metric("Corroborated notes", audit.get("statuses", {}).get("corroborated", 0))
    c4.metric("Citation coverage", f"{validation.get('citation_coverage', 0):.0%}")

    if result.get("run_mode") == "quick_pdf_demo":
        st.info("Quick PDF Demo: one local document, no web search, and at most one Gemini request. This is a pipeline test, not independent external research or a second-pass fact-check.")
        if result.get("extraction_mode") == "local_deterministic_fallback":
            st.warning("Local fallback was used. Quotes are copied from the PDF and mechanically verified, but the model assessment was unavailable or unusable. Treat these as source-statement candidates, not independently fact-checked findings.")
        if result.get("model_error"):
            with st.expander("Gemini/API diagnostic"):
                st.code(result["model_error"][:3000])
    if result.get("stopped_early"):
        st.warning(
            f"The run stopped early: {result['stopped_early']} "
            f"(model requests used: {result.get('model_calls', '?')})."
        )
    if validation.get("passes_mechanical_audit"):
        st.success("Mechanical citation audit passed: cited IDs are known and eligible, and checked factual sentences contain citations.")
    else:
        st.warning("The mechanical citation audit did not pass. Review the warnings and evidence records before using the report.")
    if not audit.get("overall_evidence_gate"):
        st.error("The evidence gate is incomplete. There are not enough eligible notes for a fully evidence-backed report.")

    report_tab, evidence_tab, audit_tab, process_tab = st.tabs(
        ["Research report", "Evidence records", "Quality audit", "Run details"]
    )
    with report_tab:
        st.markdown(result.get("report", "No report was generated."))
        st.download_button(
            "Download report (Markdown)", result.get("report", ""),
            file_name="factrail-research-report.md", mime="text/markdown", use_container_width=True,
        )
        st.download_button(
            "Download full run (JSON)", json.dumps(result, ensure_ascii=False, indent=2),
            file_name="factrail-research-run.json", mime="application/json", use_container_width=True,
        )

    with evidence_tab:
        notes = result.get("notes", [])
        if not notes:
            st.info("No evidence notes were saved for this run.")
        else:
            for note in notes:
                status_label = note.get("status", "unchecked").replace("_", " ").title()
                with st.expander(f"[{note.get('id')}] {note.get('claim', 'Evidence note')} | {status_label}"):
                    st.write("**Research question:**", note.get("sub_question", ""))
                    st.write("**Source:**", note.get("source_title", ""))
                    st.write("**Publisher:**", note.get("publisher", ""))
                    st.write("**Source type:**", note.get("source_type", "web"))
                    st.write("**Publication date:**", note.get("published_date") or "Not available")
                    st.write("**URL:**", note.get("source_url", ""))
                    if note.get("quote_page"):
                        st.write("**PDF page:**", note["quote_page"])
                    st.write("**Claim:**", note.get("claim", ""))
                    st.info(f"\"{note.get('quote', '')}\"")
                    if note.get("context_excerpt"):
                        st.write("**Quote context:**", note["context_excerpt"])
                    st.write("**Quote presence:**", "Verified by code" if note.get("quote_verified") else "Not verified")
                    st.write("**Claim support:**", note.get("support_verdict", "unchecked"))
                    score = note.get("reliability_score")
                    st.write("**Source reliability:**", f"{score}/5" if score else "Not assessed")
                    st.write("**Assessment rationale:**", note.get("assessment_reason", "Not assessed"))
                    st.write("**Final status:**", note.get("status", "unchecked"))

    with audit_tab:
        st.subheader("Citation and evidence integrity")
        audit_rows = [
            ("Citation IDs in report", validation.get("citation_count", 0)),
            ("Known evidence-note references", validation.get("valid_note_citations", 0)),
            ("Eligible evidence-note references", validation.get("eligible_note_citations", 0)),
            ("Citation ID validity", f"{validation.get('citation_id_validity', 0):.1%}"),
            ("Eligible citation rate", f"{validation.get('eligible_citation_rate', 0):.1%}"),
            ("Sentence citation coverage", f"{validation.get('citation_coverage', 0):.1%}"),
            ("Uncited sentences", validation.get("uncited_sentence_count", 0)),
            ("Mechanical audit", "PASS" if validation.get("passes_mechanical_audit") else "REVIEW REQUIRED"),
        ]
        st.table({"Check": [row[0] for row in audit_rows], "Result": [row[1] for row in audit_rows]})
        st.subheader("Evidence status distribution")
        st.json(audit.get("statuses", {}))
        if validation.get("invalid_citation_ids"):
            st.error(f"Unknown citation IDs: {validation['invalid_citation_ids']}")
        if validation.get("blocked_citation_ids"):
            st.error(f"Citations to ineligible evidence: {validation['blocked_citation_ids']}")
        if validation.get("uncited_sentence_samples"):
            st.warning("Examples of uncited sentences:")
            for sentence in validation["uncited_sentence_samples"]:
                st.write(f"- {sentence}")
        st.caption(
            "Passing this audit confirms citation-ID and eligibility checks only. It does not mathematically prove "
            "that every quotation entails its claim; support and source quality are separately assessed by the model."
        )

    with process_tab:
        st.write("**Research question:**", result.get("question", ""))
        st.write("**Run mode:**", result.get("run_mode", "full_web_research"))
        st.write("**Generated at:**", result.get("generated_at", ""))
        st.write("**Model:**", result.get("model", ""))
        st.write("**Model requests used:**", result.get("model_calls", "?"))
        st.write("**Extraction mode:**", result.get("extraction_mode", "not applicable"))
        st.write("**Duration:**", f"{result.get('duration_seconds', 0)} seconds")
        if result.get("model_error"):
            st.subheader("Gemini/API diagnostic")
            st.code(result["model_error"][:3000])
        if result.get("raw_model_response_preview"):
            with st.expander("Raw model response (debug)"):
                st.code(result["raw_model_response_preview"], language="json")
        st.subheader("Research dimensions")
        for item in result.get("sub_questions", []):
            st.write(f"- {item}")
        st.subheader("Coverage review")
        st.dataframe(audit.get("subquestion_coverage", []), use_container_width=True, hide_index=True)
        st.subheader("Uploaded documents")
        st.dataframe(result.get("uploaded_sources", []), use_container_width=True, hide_index=True)
        st.subheader("Search activity")
        st.dataframe(result.get("search_log", []), use_container_width=True, hide_index=True)

st.divider()
st.caption(
    "FacTrail is an evidence-support tool, not a substitute for expert judgment. Verify important legal, medical, "
    "financial and safety decisions against qualified sources and professionals."
)
st.caption("Introduction to Agent AI | Prepared by Furkan S.")
