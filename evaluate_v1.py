"""Compare multi-agent system vs single-prompt baseline.

Metrics
- citation_validity : agent = share of [n] that resolve to a quote-verified note;
                      baseline = share of cited URLs that actually load (HTTP < 400)
- accuracy, completeness, source_quality : 1-5 scores from a blind LLM judge
                      (rubric below; add key_facts in questions.json for a stricter check)
Usage: python evaluate.py [n_questions]
"""
import json
import random
import re
import sys
import time

import requests
from google.genai import types

from agents import MODEL, baseline, client, research


def baseline_url_validity(text: str) -> tuple[int, int]:
    urls = list(dict.fromkeys(re.findall(r"https?://[^\s)\]>\"']+", text)))
    ok = 0
    for u in urls:
        try:
            r = requests.get(u.rstrip(".,;"), timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            ok += int(r.status_code < 400)
        except Exception:
            pass
    return ok, len(urls)


RUBRIC = """You are a strict, impartial grader. Two reports (A and B) answer the same question.
Score EACH from 1-5 on:
- accuracy: factual correctness, no unsupported/hallucinated claims
- completeness: covers the key aspects of the question
- source_quality: authority and relevance of the cited sources (1 if no real sources)
Key facts that a good answer should contain (may be empty): {facts}
Reply ONLY with JSON: {{"A": {{"accuracy":n,"completeness":n,"source_quality":n}}, "B": {{...}}, "notes": "..."}}

QUESTION: {q}

=== REPORT A ===
{a}

=== REPORT B ===
{b}"""


def judge(q, facts, agent_report, base_report):
    flip = random.random() < 0.5  # blind + randomized order
    a, b = (base_report, agent_report) if flip else (agent_report, base_report)
    for attempt in range(5):
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=RUBRIC.format(facts=facts or "n/a", q=q, a=a, b=b),
                config=types.GenerateContentConfig(
                    max_output_tokens=800,
                    temperature=0.1,
                    http_options=types.HttpOptions(timeout=45000),
                ),
            )
            text = resp.text or ""
            d = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            agent, base = (d["B"], d["A"]) if flip else (d["A"], d["B"])
            return agent, base, d.get("notes", "")
        except Exception as e:
            err = str(e)
            if "429" in err or "503" in err or "504" in err:
                time.sleep(15 * (attempt + 1))
            else:
                raise
    return {"accuracy": 1, "completeness": 1, "source_quality": 1}, {"accuracy": 1, "completeness": 1, "source_quality": 1}, "judge failed"


def save_summary(rows):
    json.dump(rows, open("results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    def avg(side, k):
        return sum(r[side][k] for r in rows) / max(len(rows), 1)

    keys = ["accuracy", "completeness", "source_quality", "citation_validity"]
    md = ["| Metric | Multi-agent | Baseline |", "|---|---|---|"]
    md += [f"| {k} | {avg('agent', k):.2f} | {avg('baseline', k):.2f} |" for k in keys]
    open("results.md", "w", encoding="utf-8").write("\n".join(md))
    try:
        import shutil
        shutil.copy("results.json", "../results.json")
        shutil.copy("results.md", "../results.md")
    except Exception:
        pass
    print("\n" + "\n".join(md), flush=True)


if __name__ == "__main__":
    qs = json.load(open("questions.json", encoding="utf-8"))
    n = int(sys.argv[1]) if len(sys.argv) > 1 else len(qs)
    qs = qs[:n]
    rows = []
    
    # Load previously completed questions if resuming
    try:
        import os
        if os.path.exists("results.json"):
            existing = json.load(open("results.json", encoding="utf-8"))
            existing_by_q = {r["question"]: r for r in existing}
            for item in qs:
                if item["question"] in existing_by_q:
                    rows.append(existing_by_q[item["question"]])
    except Exception:
        rows = []

    print(f"Starting evaluation of {len(qs)} questions ({len(rows)} already completed)...", flush=True)
    for i, item in enumerate(qs, 1):
        q = item["question"]
        if any(r["question"] == q for r in rows):
            print(f"Skipping [{i}/{len(qs)}] {q} (already completed)", flush=True)
            continue

        print(f"\n##### [{i}/{len(qs)}] {q}", flush=True)
        try:
            res = research(q, log=lambda *args, **kwargs: print(*args, flush=True, **kwargs))
            base = baseline(q)
            ok, tot = baseline_url_validity(base)
            ja, jb, notes = judge(q, item.get("key_facts"), res["report"], base)
            rows.append({"question": q,
                         "agent": {**ja, "citation_validity": res["validation"]["citation_validity"],
                                   "uncited_sentences": res["validation"]["uncited_sentences"]},
                         "baseline": {**jb, "citation_validity": (ok / tot) if tot else 0.0,
                                      "urls_cited": tot},
                         "judge_notes": notes,
                         "agent_report": res["report"], "baseline_report": base})
            print("  agent:", rows[-1]["agent"], "\n  base :", rows[-1]["baseline"], flush=True)
            save_summary(rows)
        except Exception as e:
            print("  FAILED:", e, flush=True)
        if i < len(qs):
            time.sleep(6)  # rate-limit buffer between questions
    
    save_summary(rows)
