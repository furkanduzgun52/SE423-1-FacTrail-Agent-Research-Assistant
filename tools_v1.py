"""Shared workspace + tools used by all agents.

Key design choice: a note can only be saved if the URL was actually fetched
AND the quoted text really appears in the fetched page. This makes every
citation in the final report verifiable by construction.
"""
import json
import os
import re

import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (research-agent course project)"}
PAGE_CHUNK = 7000


def norm(s: str) -> str:
    """Lowercase, strip punctuation/whitespace so quote matching is robust."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


class Workspace:
    """Shared memory: fetched pages + notes store that all agents read/write."""

    def __init__(self):
        self.pages: dict[str, str] = {}   # url -> full text
        self.notes: list[dict] = []       # {id, sub_question, claim, quote, url, title, status}

    # ---------- tools ----------
    def web_search(self, query: str, max_results: int = 6) -> str:
        try:
            key = os.getenv("TAVILY_API_KEY")
            if key:
                r = requests.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"query": query, "max_results": max_results},
                    timeout=30,
                )
                items = [
                    {"title": x["title"], "url": x["url"], "snippet": x["content"][:300]}
                    for x in r.json().get("results", [])
                ]
            else:
                from ddgs import DDGS
                items = [
                    {"title": x["title"], "url": x["href"], "snippet": x["body"][:300]}
                    for x in DDGS().text(query, max_results=max_results)
                ]
            return json.dumps(items, ensure_ascii=False)
        except Exception as e:
            return f"ERROR: search failed: {e}"

    def fetch_page(self, url: str, start: int = 0) -> str:
        try:
            if url not in self.pages:
                r = requests.get(url, headers=UA, timeout=20)
                r.raise_for_status()
                soup = BeautifulSoup(r.text, "html.parser")
                for t in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
                    t.decompose()
                text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
                self.pages[url] = text[:80000]
            text = self.pages[url]
            chunk = text[start:start + PAGE_CHUNK]
            return f"[chars {start}-{start + len(chunk)} of {len(text)}]\n{chunk}"
        except Exception as e:
            return f"ERROR: could not fetch {url}: {e}"

    def save_note(self, sub_question: str, claim: str, quote: str, url: str, title: str = "") -> str:
        if url not in self.pages:
            return "REJECTED: you must fetch_page this URL before saving a note from it."
        if len(quote.split()) < 4:
            return "REJECTED: quote too short; copy a sentence (>=4 words) verbatim from the page."
        if norm(quote) not in norm(self.pages[url]):
            return "REJECTED: quote not found verbatim in the fetched page. Copy the exact text."
        for n in self.notes:
            if n["url"] == url and norm(n["quote"]) == norm(quote):
                return f"DUPLICATE of note {n['id']}"
        nid = len(self.notes) + 1
        self.notes.append({"id": nid, "sub_question": sub_question, "claim": claim,
                           "quote": quote, "url": url, "title": title, "status": "unchecked"})
        return f"OK: saved as note {nid}"

    def list_notes(self, usable_only: bool = False) -> str:
        notes = self.notes
        if usable_only:
            notes = [n for n in notes if n["status"] not in ("contradicted", "unreliable_source")]
        return json.dumps(notes, ensure_ascii=False, indent=1)

    def set_status(self, note_id: int, status: str, reason: str = "") -> str:
        allowed = {"corroborated", "single_source", "contradicted", "unreliable_source"}
        if status not in allowed:
            return f"REJECTED: status must be one of {sorted(allowed)}"
        for n in self.notes:
            if n["id"] == note_id:
                n["status"] = status
                n["reason"] = reason
                return "OK"
        return "REJECTED: no such note id"


# ---------- tool schemas ----------
def _t(name, desc, props, required):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": required}}

S = {"type": "string"}
SEARCH = _t("web_search", "Search the web. Returns title, url, snippet.", {"query": S}, ["query"])
FETCH = _t("fetch_page", f"Fetch a page's text ({PAGE_CHUNK} chars per call; use start to page).",
           {"url": S, "start": {"type": "integer"}}, ["url"])
SAVE = _t("save_note",
          "Save an evidence note. quote MUST be copied verbatim from a page you fetched.",
          {"sub_question": S, "claim": {"type": "string", "description": "the claim in your own words"},
           "quote": S, "url": S, "title": S},
          ["sub_question", "claim", "quote", "url"])
LIST = _t("list_notes", "List notes in the shared notes store.",
          {"usable_only": {"type": "boolean"}}, [])
STATUS = _t("set_note_status",
            "Set a note's reliability status: corroborated | single_source | contradicted | unreliable_source.",
            {"note_id": {"type": "integer"}, "status": S, "reason": S}, ["note_id", "status"])
