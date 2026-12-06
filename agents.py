"""Planner -> Searcher -> Fact-checker -> Writer pipeline on the Gemini API (google-genai SDK).

Mimarinin özeti:
  - run_agent(): manuel tool-use döngüsü (automatic_function_calling kapalı)
  - tools.py'deki Anthropic-schema dict'leri types.FunctionDeclaration'a dönüştürülür
  - Part.from_function_response ile sonuçlar modele beslenir (role="user")
"""
import json
import os
import re
import sys
import time

from dotenv import load_dotenv
load_dotenv()  # .env dosyasından GEMINI_API_KEY'i yükle

from google import genai
from google.genai import types

from tools import (FETCH, LIST, SAVE, SEARCH, STATUS, Workspace)

# ------------------------------------------------------------------ model
# gemini-3.1-flash-lite aktif kota havuzu ile hızlı ve etkilidir.
# Ortam değişkeni RESEARCH_MODEL ile ezilebilir.
MODEL = os.getenv("RESEARCH_MODEL", "gemini-3.1-flash-lite")

client = genai.Client()   # GEMINI_API_KEY ortam değişkeninden okur


# ------------------------------------------------------------------ schema helpers
def _schema_to_fd(tool_dict: dict) -> types.FunctionDeclaration:
    """Mevcut Anthropic-schema dict'ini types.FunctionDeclaration'a çevirir."""
    schema = tool_dict["input_schema"]
    return types.FunctionDeclaration(
        name=tool_dict["name"],
        description=tool_dict["description"],
        parameters_json_schema=schema,
    )


def _make_tool(tool_dicts: list) -> list[types.Tool]:
    if not tool_dicts:
        return []
    fds = [_schema_to_fd(t) for t in tool_dicts]
    return [types.Tool(function_declarations=fds)]


# ------------------------------------------------------------------ agent loop
def run_agent(system: str, task: str, tools: list, handlers: dict,
              max_turns: int = 12, log=None, name: str = "agent") -> str:
    """
    Manuel tool-use döngüsü.
    - automatic_function_calling devre dışı
    - Her turda: generate_content → function_calls varsa çalıştır + besle
    - stop_reason STOP veya text gelince metni döndür
    """
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)

    gemini_tools = _make_tool(tools)

    # Konuşma geçmişi: google-genai types.Content listesi
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=task)])
    ]

    for turn in range(max_turns):
        resp = None
        for attempt in range(6):
            try:
                resp = client.models.generate_content(
                    model=MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        tools=gemini_tools if gemini_tools else None,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(
                            disable=True
                        ),
                        max_output_tokens=4096,
                        temperature=0.2,
                        http_options=types.HttpOptions(timeout=60000),
                    ),
                )
                break
            except Exception as e:
                err = str(e)
                if "429" in err or "RESOURCE_EXHAUSTED" in err:
                    wait_s = 25 * (attempt + 1)
                    log(f"  [{name}] Rate limit (429), attempt {attempt+1}/6, {wait_s}s bekleniyor...")
                    time.sleep(wait_s)
                elif "503" in err or "UNAVAILABLE" in err or "504" in err or "DEADLINE" in err:
                    wait_s = 10 * (attempt + 1)
                    log(f"  [{name}] Sunucu geçici yanıt vermedi, attempt {attempt+1}/6, {wait_s}s bekleniyor...")
                    time.sleep(wait_s)
                else:
                    log(f"  [{name}] Beklenmeyen hata: {err}")
                    raise

        if resp is None:
            log(f"  [{name}] Yanıt alınamadı (maksimum deneme aşıldı).")
            return "(stopped: API retry limit exceeded)"

        # Model cevabını geçmişe ekle
        if not resp.candidates or not resp.candidates[0].content:
            return resp.text or ""

        model_content = resp.candidates[0].content
        contents.append(model_content)

        # Araç çağrısı var mı?
        fc_parts = resp.function_calls  # List[FunctionCall] | None
        if not fc_parts:
            # Metin yanıt – döngüyü bitir
            return resp.text or ""

        # --- araçları çalıştır ---
        tool_response_parts: list[types.Part] = []
        for fc in fc_parts:
            fn_name = fc.name
            fn_args = dict(fc.args) if fc.args else {}
            log(f"  [{name}] {fn_name}({json.dumps(fn_args, ensure_ascii=False)[:120]})")
            try:
                out = handlers[fn_name](**fn_args)
            except Exception as e:
                out = f"ERROR: {e}"
            tool_response_parts.append(
                types.Part.from_function_response(
                    name=fn_name,
                    response={"result": str(out)},
                )
            )

        # Araç sonuçlarını "user" rolüyle geçmişe ekle (generate-content için gereklilik)
        contents.append(
            types.Content(role="user", parts=tool_response_parts)
        )

    return "(stopped: max turns reached)"


# ------------------------------------------------------------------ helpers
def _json(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


# ------------------------------------------------------------------ agents
def planner(question, log=None):
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)
    sys = (
        "You are the PLANNER of a research team. Break the research question into 3-4 "
        "specific, searchable sub-questions that together comprehensively cover it. "
        'Reply ONLY with JSON: {"sub_questions": ["...", "..."]}'
    )
    out = run_agent(sys, question, [], {}, log=log, name="planner")
    return _json(out).get("sub_questions", [question])


def searcher(sub_question, ws: Workspace, log=None):
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)
    sys = (
        "You are a SEARCHER. Answer ONE sub-question using the tools. Run web_search, "
        "fetch_page the most promising 2-4 sources (prefer primary/official/academic/reputable "
        "sources over blogs/forums), then save_note for each key fact with a VERBATIM quote. "
        "Save 2-4 solid notes, then reply 'done'. Never invent quotes; rejected notes must be fixed."
    )
    handlers = {
        "web_search": ws.web_search,
        "fetch_page": ws.fetch_page,
        "save_note": ws.save_note,
    }
    return run_agent(
        sys, f"Sub-question: {sub_question}",
        [SEARCH, FETCH, SAVE], handlers,
        max_turns=14, log=log, name="searcher",
    )


def fact_checker(question, ws: Workspace, log=None):
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)
    sys = (
        "You are the FACT-CHECKER. Review every note in the notes store (list_notes). For each: "
        "judge source reliability and whether the claim matches its quote. For important claims, "
        "look for an independent second source (web_search + fetch_page + save_note). Then call "
        "set_note_status for EVERY note: corroborated (2+ independent sources agree), "
        "single_source, contradicted (sources disagree/claim not supported), or "
        "unreliable_source (SEO spam, forum, no authority). Reply 'done' when finished."
    )
    handlers = {
        "web_search": ws.web_search,
        "fetch_page": ws.fetch_page,
        "save_note": ws.save_note,
        "list_notes": ws.list_notes,
        "set_note_status": ws.set_status,
    }
    return run_agent(
        sys, f"Research question: {question}",
        [SEARCH, FETCH, SAVE, LIST, STATUS], handlers,
        max_turns=20, log=log, name="fact-checker",
    )


def writer(question, ws: Workspace, log=None):
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)
    sys = (
        "You are the WRITER of a research team. "
        "First call list_notes(usable_only=true) to retrieve all verified notes. "
        "Then write a comprehensive and concise research report (250-450 words) in Markdown answering the question.\n"
        "STRICT CITATION RULES:\n"
        "1. Every single factual statement, bullet point, or sentence MUST end with citation(s) in brackets like [1] or [1][3] using the exact note IDs from list_notes.\n"
        "2. Do not write any sentence without a [n] citation, including introductory or concluding statements.\n"
        "3. Use ONLY facts that exist in the notes. Do not include ungrounded statements.\n"
        "4. Never invent citation numbers; only use IDs that appear in list_notes.\n"
        "5. Explicitly note when a point rests on a single source or if there are gaps.\n"
        "6. Do NOT write a '## Sources' or references section at the end (it is appended automatically)."
    )
    return run_agent(
        sys, f"Question: {question}",
        [LIST], {"list_notes": ws.list_notes},
        max_turns=5, log=log, name="writer",
    )


# ------------------------------------------------------------------ validation
def validate_report(report: str, ws: Workspace) -> dict:
    ids = {n["id"] for n in ws.notes}
    cited = [int(x) for x in re.findall(r"\[(\d+)\]", report)]
    valid = [c for c in cited if c in ids]
    sentences = [
        s for s in re.split(r"(?<=[.!?])\s+", re.sub(r"^#+.*$", "", report, flags=re.M))
        if len(s.split()) > 6
    ]
    uncited = [s for s in sentences if not re.search(r"\[\d+\]", s)]
    return {
        "citations": len(cited),
        "valid_citations": len(valid),
        "citation_validity": (len(valid) / len(cited)) if cited else 0.0,
        "uncited_sentences": len(uncited),
        "sentences": len(sentences),
    }


def sources_section(report: str, ws: Workspace) -> str:
    used = sorted({int(x) for x in re.findall(r"\[(\d+)\]", report)})
    lines = [
        f"[{n['id']}] {n['title'] or n['url']} — {n['url']} ({n['status']})"
        for n in ws.notes if n["id"] in used
    ]
    return "\n\n## Sources\n" + "\n".join(lines)


# ------------------------------------------------------------------ pipeline
def research(question: str, log=None):
    if log is None:
        def log(*args, **kwargs):
            print(*args, flush=True, **kwargs)
    ws = Workspace()
    log("1/4 Planning...")
    subs = planner(question, log)
    log(f"   sub-questions: {subs}")
    log("2/4 Searching...")
    for sq in subs:
        searcher(sq, ws, log)
    log("3/4 Fact-checking...")
    fact_checker(question, ws, log)
    log("4/4 Writing...")
    report = writer(question, ws, log)
    full = report + sources_section(report, ws)
    return {
        "question": question,
        "sub_questions": subs,
        "report": full,
        "notes": ws.notes,
        "validation": validate_report(report, ws),
    }


# ------------------------------------------------------------------ baseline
def baseline(question: str) -> str:
    """Araçsız tek-prompt LLM baseline."""
    for attempt in range(5):
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=(
                    f"Write a concise research report (250-450 words) answering: {question}\n"
                    "Cite your sources with full URLs."
                ),
                config=types.GenerateContentConfig(
                    max_output_tokens=2000,
                    temperature=0.2,
                    http_options=types.HttpOptions(timeout=60000),
                ),
            )
            return resp.text or ""
        except Exception as e:
            err = str(e)
            if "429" in err or "503" in err or "504" in err:
                time.sleep(15 * (attempt + 1))
            else:
                raise
    return ""
