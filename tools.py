"""Evidence workspace and safe research tools used by FacTrail agents.

A saved note is accepted only when its source was fetched in the current run
and its quotation can be found in the extracted source text (normalization is
limited to case, punctuation and whitespace). This proves quote presence, not
that the quotation logically entails the claim; that is assessed separately.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
from difflib import SequenceMatcher
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import quote as url_quote, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from config import settings

USER_AGENT = "FacTrail/2.0 (evidence research assistant; contact: configure locally)"
PAGE_CHUNK = 9000
MAX_EVIDENCE_NOTES = 60
MAX_QUOTE_CHARS = 1500
MAX_CLAIM_CHARS = 800
REDIRECT_CODES = {301, 302, 303, 307, 308}
ALLOWED_CONTENT_TYPES = {
    "text/html", "application/xhtml+xml", "text/plain", "application/pdf"
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_with_offsets(value: str) -> tuple[str, list[int]]:
    """Normalize text while mapping each normalized character to source offsets."""
    output: list[str] = []
    offsets: list[int] = []
    for source_index, original_char in enumerate(value or ""):
        expanded = unicodedata.normalize("NFKC", original_char).casefold()
        for char in expanded:
            if char.isalnum() or char == "_":
                output.append(char)
                offsets.append(source_index)
            elif output and output[-1] != " ":
                output.append(" ")
                offsets.append(source_index)
    while output and output[-1] == " ":
        output.pop()
        offsets.pop()
    return "".join(output), offsets


def normalize_text(value: str) -> str:
    return _normalize_with_offsets(value)[0]


def _find_quote_context(source_text: str, quote: str, radius: int = 360) -> tuple[bool, str]:
    normalized_source, offsets = _normalize_with_offsets(source_text)
    normalized_quote = normalize_text(quote)
    if not normalized_quote:
        return False, ""
    search_from = 0
    while True:
        match_start = normalized_source.find(normalized_quote, search_from)
        if match_start < 0:
            return False, ""
        match_end = match_start + len(normalized_quote)
        left_ok = match_start == 0 or normalized_source[match_start - 1] == " "
        right_ok = match_end == len(normalized_source) or normalized_source[match_end] == " "
        if left_ok and right_ok:
            source_start = offsets[match_start]
            source_end = offsets[match_end - 1] + 1
            context = source_text[max(0, source_start - radius):min(len(source_text), source_end + radius)]
            return True, re.sub(r"\s+", " ", context).strip()
        search_from = match_start + 1


def _host_is_public(host: str, resolve_dns: bool = True) -> bool:
    """Best-effort SSRF barrier. Reject local/reserved IPs and local hostnames."""
    host = (host or "").strip("[]").rstrip(".").casefold()
    if not host or host in {"localhost", "localhost.localdomain"}:
        return False
    if host.endswith((".localhost", ".local", ".internal", ".test")):
        return False

    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        pass

    if not resolve_dns:
        return True
    try:
        records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not records:
        return False
    for record in records:
        try:
            ip = ipaddress.ip_address(record[4][0])
        except ValueError:
            return False
        if not ip.is_global:
            return False
    return True


def validate_public_url(url: str, resolve_dns: bool | None = None) -> str:
    """Validate and canonicalize an externally fetchable HTTP(S) URL."""
    if resolve_dns is None:
        # Behind an authorised egress proxy the proxy resolves/filters DNS, so a local lookup is
        # meaningless (and fails with VPN "fake-IP" DNS). Literal-IP and local-name checks still apply.
        resolve_dns = not (settings.proxy_url or settings.skip_dns_check)
    raw_url = (url or "").strip()
    if len(raw_url) > 2048:
        raise ValueError("URL exceeds the configured maximum length.")
    parsed = urlparse(raw_url)
    if parsed.scheme.casefold() not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing credentials are not allowed.")
    if parsed.port is not None:
        expected_port = 80 if parsed.scheme.casefold() == "http" else 443
        if parsed.port != expected_port:
            raise ValueError("Only the standard HTTP/HTTPS ports are allowed.")
    if not _host_is_public(parsed.hostname or "", resolve_dns=resolve_dns):
        raise ValueError("Local, private, reserved or unresolved destinations are blocked.")
    # Remove fragments; fragments are not sent to the server.
    return urlunparse(parsed._replace(fragment=""))


def _claims_are_textually_compatible(left: str, right: str) -> bool:
    """Conservative textual check before two AI-grouped claims can corroborate."""
    a, b = normalize_text(left), normalize_text(right)
    if not a or not b:
        return False
    if a == b:
        return True
    a_tokens, b_tokens = set(a.split()), set(b.split())

    # Do not corroborate claims whose polarity, direction or quantitative values differ.
    negations = {"not", "no", "never", "without", "cannot", "neither", "nor", "lack", "lacks",
                 "failed", "fails", "doesn", "isn", "wasn", "weren", "didn", "t"}
    if bool(a_tokens & negations) != bool(b_tokens & negations):
        return False
    contrast_pairs = [
        ("increase", "decrease"), ("increases", "decreases"), ("increased", "decreased"),
        ("higher", "lower"), ("high", "low"), ("more", "less"),
        ("positive", "negative"), ("safe", "unsafe"), ("effective", "ineffective"),
        ("improve", "worsen"), ("improves", "worsens"), ("reduce", "increase"),
        ("reduces", "increases"), ("cause", "prevent"), ("causes", "prevents"),
        ("rise", "fall"), ("rises", "falls"),
    ]
    for left_word, right_word in contrast_pairs:
        if (left_word in a_tokens and right_word in b_tokens) or (right_word in a_tokens and left_word in b_tokens):
            return False
    a_numbers = set(re.findall(r"\b\d+(?:\.\d+)?\b", a))
    b_numbers = set(re.findall(r"\b\d+(?:\.\d+)?\b", b))
    if a_numbers and b_numbers and a_numbers != b_numbers:
        return False

    ratio = SequenceMatcher(None, a, b).ratio()
    union = a_tokens | b_tokens
    overlap = len(a_tokens & b_tokens) / len(union) if union else 0.0
    return ratio >= 0.68 or overlap >= 0.48


def _registrable_host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme == "local-pdf":
        return "local-upload"
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    # A small conservative rule for common multi-label public suffixes.
    # This is intentionally not advertised as a full Public Suffix List parser.
    multi_label_suffixes = {"co.uk", "org.uk", "gov.uk", "ac.uk", "com.au", "net.au",
                            "org.au", "co.nz", "com.tr", "gov.tr", "edu.tr", "com.br",
                            "com.cn", "co.jp", "co.in"}
    last_two = ".".join(parts[-2:])
    if last_two in multi_label_suffixes and len(parts) >= 3:
        return ".".join(parts[-3:])
    return last_two


def _source_tier(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    if parsed.scheme == "local-pdf":
        return "user_uploaded_document", 3
    host = (parsed.hostname or "").casefold()
    publisher_host = _registrable_host(url)
    high_suffixes = (".gov", ".gov.tr", ".edu", ".edu.tr", ".int")
    high_hosts = {
        "who.int", "europa.eu", "eur-lex.europa.eu", "nature.com",
        "science.org", "pubmed.ncbi.nlm.nih.gov", "nejm.org", "thelancet.com",
        "arxiv.org", "nist.gov", "nasa.gov", "fda.gov", "ec.europa.eu",
    }
    if host in high_hosts or publisher_host in high_hosts or host.endswith(high_suffixes):
        return "primary_or_institutional", 4
    if host.endswith(".org"):
        return "organization_or_nonprofit", 3
    return "other_web_source", 2


def _describe_fetch_error(exc: Exception) -> tuple[str, bool]:
    """Return (message, blocked). 'blocked' means retrying this URL is pointless."""
    if isinstance(exc, requests.exceptions.SSLError):
        return ("TLS/certificate error. A network proxy may be inspecting traffic; your network administrator "
                "can supply a CA bundle (REQUESTS_CA_BUNDLE). Use a different source.", True)
    if isinstance(exc, requests.exceptions.ProxyError):
        return ("The configured proxy refused or could not forward this request. Check FACTRAIL_PROXY/HTTPS_PROXY.", True)
    if isinstance(exc, requests.exceptions.ConnectionError):
        return ("Connection failed or was reset (possibly blocked by the site or the network). Use a different source.", True)
    if isinstance(exc, requests.exceptions.HTTPError) and exc.response is not None \
            and exc.response.status_code in {401, 402, 403, 407, 429, 451}:
        return (f"Access denied (HTTP {exc.response.status_code}) by the site or network. Do not retry; use a different source.", True)
    return (f"{type(exc).__name__}: {exc}", isinstance(exc, ValueError))


@dataclass
class FetchedPage:
    requested_url: str
    final_url: str
    title: str
    publisher: str
    content_type: str
    text: str
    fetched_at: str
    published_date: str = ""
    page_texts: list[str] = field(default_factory=list)
    source_type: str = "web"

    def as_metadata(self) -> dict:
        return {
            "requested_url": self.requested_url,
            "final_url": self.final_url,
            "title": self.title,
            "publisher": self.publisher,
            "content_type": self.content_type,
            "fetched_at": self.fetched_at,
            "published_date": self.published_date,
            "source_type": self.source_type,
        }


class Workspace:
    """Per-research-run evidence ledger shared by all agents."""

    def __init__(self):
        self.pages: dict[str, FetchedPage] = {}
        self.notes: list[dict] = []
        self.search_log: list[dict] = []
        self.local_sources: list[dict] = []
        self.failed_urls: dict[str, str] = {}
        self._search_cache: dict[tuple[str, int], str] = {}
        self.session = requests.Session()
        if settings.proxy_url:
            self.session.proxies.update({"http": settings.proxy_url, "https": settings.proxy_url})

    def unassessed_notes(self) -> list[dict]:
        return [n for n in self.notes if n.get("support_verdict", "unchecked") == "unchecked"]

    def checker_view(self, only_unassessed: bool = True) -> str:
        """Compact ledger for the fact-checker (no context excerpts) to save tokens."""
        keys = ("id", "sub_question", "claim", "claim_group", "quote", "source_url", "source_title", "publisher", "source_tier")
        notes = self.unassessed_notes() if only_unassessed else self.notes
        return json.dumps([{k: n.get(k) for k in keys} for n in notes], ensure_ascii=False, separators=(",", ":"))

    def add_uploaded_pdf(self, filename: str, content: bytes) -> dict:
        """Load a user-provided text PDF into this run without exposing a filesystem path."""
        if not content:
            raise ValueError("Uploaded PDF is empty.")
        if len(content) > settings.max_page_bytes:
            raise ValueError(f"Uploaded PDF exceeds {settings.max_page_bytes} bytes.")
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("PDF upload requires pypdf. Install project requirements.") from exc
        reader = PdfReader(BytesIO(content))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ValueError("Encrypted PDF could not be opened with an empty password.") from exc
        if len(reader.pages) > settings.max_pdf_pages:
            raise ValueError(f"PDF exceeds the {settings.max_pdf_pages}-page limit.")
        page_texts = [re.sub(r"\s+", " ", page.extract_text() or "").strip() for page in reader.pages]
        text = "\n".join(f"[PDF page {index + 1}] {value}" for index, value in enumerate(page_texts) if value)
        if not text.strip():
            raise ValueError("No selectable text was found. Scanned/image-only PDFs are not supported yet.")
        safe_name = os.path.basename(filename or "uploaded-document.pdf")[:180]
        digest = hashlib.sha256(content).hexdigest()[:16]
        local_url = f"local-pdf://{digest}/{url_quote(safe_name)}"
        metadata_title = ""
        try:
            metadata_title = str(reader.metadata.title or "").strip() if reader.metadata else ""
        except Exception:
            metadata_title = ""
        page = FetchedPage(
            requested_url=local_url, final_url=local_url,
            title=metadata_title or safe_name, publisher="User-uploaded PDF",
            content_type="application/pdf", text=text[:1_500_000], fetched_at=utc_now(),
            published_date="", page_texts=page_texts, source_type="user_upload",
        )
        self.pages[local_url] = page
        source = {"url": local_url, "title": page.title, "publisher": page.publisher,
                  "page_count": len(page_texts), "filename": safe_name}
        self.local_sources.append(source)
        return source

    def web_search(self, query: str, max_results: int | None = None) -> str:
        query = (query or "").strip()[:500]
        if not query:
            return json.dumps({"error": "Search query is empty."})
        max_results = max(1, min(int(max_results or settings.max_search_results), 10))
        cache_key = (query.casefold(), max_results)
        if cache_key in self._search_cache:
            return self._search_cache[cache_key]
        try:
            if settings.tavily_api_key:
                response = self.session.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
                    json={"query": query, "max_results": max_results, "search_depth": "advanced"},
                    timeout=settings.request_timeout_seconds,
                )
                response.raise_for_status()
                payload = response.json()
                items = [
                    {"title": x.get("title", ""), "url": x.get("url", ""),
                     "snippet": (x.get("content") or "")[:700]}
                    for x in payload.get("results", [])
                ]
                provider = "tavily"
            else:
                try:
                    from ddgs import DDGS
                except ImportError as exc:
                    raise RuntimeError("Install ddgs or configure TAVILY_API_KEY for web search.") from exc
                items = [
                    {"title": x.get("title", ""), "url": x.get("href", ""),
                     "snippet": (x.get("body") or "")[:700]}
                    for x in DDGS().text(query, max_results=max_results)
                ]
                provider = "duckduckgo"
            clean = []
            for item in items:
                try:
                    item["url"] = validate_public_url(item.get("url", ""))
                    clean.append(item)
                except Exception:
                    continue
            for local_source in self.local_sources:
                local_page = self.pages.get(local_source["url"])
                if local_page:
                    clean.append({
                        "title": local_source["title"], "url": local_source["url"],
                        "snippet": f"User-uploaded PDF ({local_source['page_count']} pages). " + local_page.text[:500],
                        "source_type": "user_upload",
                    })
            self.search_log.append({"query": query, "provider": provider,
                                    "result_count": len(clean), "uploaded_documents": len(self.local_sources), "at": utc_now()})
            result = json.dumps(clean, ensure_ascii=False)
            self._search_cache[cache_key] = result
            return result
        except Exception as exc:
            return json.dumps({"error": f"Search failed: {type(exc).__name__}: {exc}"}, ensure_ascii=False)

    def _download(self, url: str) -> tuple[bytes, str, str]:
        current = validate_public_url(url)
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,text/plain,application/pdf;q=0.9,*/*;q=0.1"}
        for hop in range(settings.max_redirects + 1):
            # Re-validate every redirect target, including DNS resolution.
            current = validate_public_url(current)
            response = self.session.get(
                current, headers=headers, timeout=settings.request_timeout_seconds,
                stream=True, allow_redirects=False,
            )
            if response.status_code in REDIRECT_CODES:
                location = response.headers.get("Location")
                response.close()
                if not location or hop >= settings.max_redirects:
                    raise RuntimeError("Redirect limit reached or missing redirect target.")
                current = urljoin(current, location)
                continue
            response.raise_for_status()
            content_type = (response.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip().casefold()
            if content_type not in ALLOWED_CONTENT_TYPES:
                response.close()
                raise ValueError(f"Unsupported content type: {content_type}")
            chunks, total = [], 0
            try:
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > settings.max_page_bytes:
                        raise ValueError("Page exceeds configured download size limit.")
                    chunks.append(chunk)
            finally:
                response.close()
            return b"".join(chunks), current, content_type
        raise RuntimeError("Could not follow URL redirects safely.")

    def fetch_page(self, url: str, start: int = 0) -> str:
        if url in self.failed_urls:
            return json.dumps({"error": self.failed_urls[url], "retry": False, "cached": True}, ensure_ascii=False)
        try:
            if url in self.pages and self.pages[url].source_type == "user_upload":
                safe_url = url
            else:
                safe_url = validate_public_url(url)
            if safe_url not in self.pages:
                raw, final_url, content_type = self._download(safe_url)
                title = ""
                published_date = ""
                page_texts: list[str] = []
                if content_type == "application/pdf":
                    try:
                        from pypdf import PdfReader
                    except ImportError as exc:
                        raise RuntimeError("PDF support requires pypdf. Install project requirements.") from exc
                    reader = PdfReader(BytesIO(raw))
                    if len(reader.pages) > settings.max_pdf_pages:
                        raise ValueError("PDF exceeds configured page-count limit.")
                    for page in reader.pages:
                        page_texts.append(re.sub(r"\s+", " ", page.extract_text() or "").strip())
                    text = "\n".join(f"[PDF page {i + 1}] {content}" for i, content in enumerate(page_texts))
                    title = "PDF document"
                else:
                    soup = BeautifulSoup(raw, "html.parser")
                    title = soup.title.get_text(" ", strip=True) if soup.title else ""
                    for selector in [
                        {"property": "article:published_time"}, {"property": "og:published_time"},
                        {"name": "date"}, {"name": "pubdate"}, {"name": "publish-date"},
                        {"name": "dc.date"}, {"itemprop": "datePublished"},
                    ]:
                        meta = soup.find("meta", attrs=selector)
                        if meta and meta.get("content"):
                            published_date = str(meta.get("content")).strip()
                            break
                    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
                        tag.decompose()
                    main = soup.find("main") or soup.find("article") or soup.body or soup
                    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True)).strip()
                    if content_type == "text/plain":
                        text = raw.decode("utf-8", errors="replace")
                    page_texts = [text]
                if not text.strip():
                    raise ValueError("No extractable text found at this URL.")
                publisher = urlparse(final_url).hostname or ""
                page = FetchedPage(
                    requested_url=safe_url, final_url=final_url, title=title,
                    publisher=publisher, content_type=content_type, text=text[:1_500_000],
                    fetched_at=utc_now(), published_date=published_date, page_texts=page_texts,
                )
                self.pages[safe_url] = page
                self.pages[final_url] = page
            page = self.pages[safe_url]
            start = max(0, int(start))
            chunk = page.text[start:start + PAGE_CHUNK]
            return json.dumps({
                "url": page.final_url, "title": page.title, "publisher": page.publisher,
                "content_type": page.content_type, "fetched_at": page.fetched_at,
                "published_date": page.published_date, "source_type": page.source_type,
                "text_length": len(page.text), "start": start,
                "next_start": (start + len(chunk)) if start + len(chunk) < len(page.text) else None,
                "text": chunk,
            }, ensure_ascii=False)
        except Exception as exc:
            message, blocked = _describe_fetch_error(exc)
            message = f"Fetch failed: {message}"
            if blocked:
                self.failed_urls[url] = message  # never spend another request on this URL
            return json.dumps({"error": message, "retry": not blocked, "blocked": blocked}, ensure_ascii=False)

    def save_note(self, sub_question: str, claim: str, quote: str, url: str, title: str = "") -> str:
        if not claim.strip() or not quote.strip():
            return "REJECTED: claim and quote are required."
        if len(claim) > MAX_CLAIM_CHARS or len(quote) > MAX_QUOTE_CHARS:
            return f"REJECTED: claim must be <= {MAX_CLAIM_CHARS} chars and quote <= {MAX_QUOTE_CHARS} chars."
        if len(self.notes) >= MAX_EVIDENCE_NOTES:
            return f"REJECTED: run evidence limit ({MAX_EVIDENCE_NOTES} notes) reached."
        page = self.pages.get(url)
        if page is None:
            try:
                page = self.pages.get(validate_public_url(url))
            except Exception:
                page = None
        if page is None:
            return "REJECTED: fetch this exact URL with fetch_page before saving evidence."
        if len(quote.split()) < 5:
            return "REJECTED: quote too short; provide at least five words copied from the source."
        quote_norm = normalize_text(quote)
        found, context_excerpt = _find_quote_context(page.text, quote)
        if not quote_norm or not found:
            return "REJECTED: quote not found as a complete normalized phrase in fetched source text."
        for existing in self.notes:
            if existing["source_url"] == page.final_url and normalize_text(existing["quote"]) == quote_norm:
                return f"DUPLICATE: evidence note already exists as [{existing['id']}]."

        quote_page = None
        if page.content_type == "application/pdf":
            for idx, page_text in enumerate(page.page_texts, start=1):
                page_found, _ = _find_quote_context(page_text, quote)
                if page_found:
                    quote_page = idx
                    break
        tier, tier_score = _source_tier(page.final_url)
        note_id = len(self.notes) + 1
        self.notes.append({
            "id": note_id,
            "sub_question": sub_question.strip(),
            "claim": claim.strip(),
            "claim_group": "",
            "quote": quote.strip(),
            "context_excerpt": context_excerpt,
            "quote_page": quote_page,
            "source_url": page.final_url,
            "source_title": title.strip() or page.title or page.final_url,
            "publisher": page.publisher,
            "source_type": page.source_type,
            "source_tier": tier,
            "source_tier_hint_score": tier_score,
            "fetched_at": page.fetched_at,
            "published_date": page.published_date,
            "quote_verified": True,
            "quote_match_method": "normalized_exact_substring",
            "support_verdict": "unchecked",
            "reliability_score": None,
            "assessment_reason": "",
            "status": "unchecked",
            "created_at": utc_now(),
        })
        return f"OK: evidence saved as [{note_id}]. Quote presence verified against fetched source text."

    def list_notes(self, usable_only: bool = False) -> str:
        notes = self.eligible_notes() if usable_only else self.notes
        return json.dumps(notes, ensure_ascii=False, indent=2)

    def set_note_assessment(
        self, note_id: int, support_verdict: str, reliability_score: int,
        reason: str, claim_group: str = "",
    ) -> str:
        allowed = {"supports", "partially_supports", "contradicts", "unclear"}
        if support_verdict not in allowed:
            return f"REJECTED: support_verdict must be one of {sorted(allowed)}"
        if not 1 <= int(reliability_score) <= 5:
            return "REJECTED: reliability_score must be between 1 and 5."
        for note in self.notes:
            if note["id"] == int(note_id):
                note["support_verdict"] = support_verdict
                note["reliability_score"] = int(reliability_score)
                note["assessment_reason"] = reason.strip()
                note["claim_group"] = normalize_text(claim_group)[:200] or normalize_text(note["claim"])
                self.finalize_assessments()
                return "OK: assessment saved; evidence status recomputed by the workspace."
        return "REJECTED: note ID not found."

    def finalize_assessments(self) -> None:
        """Compute conservative status labels; the LLM cannot self-certify corroboration."""
        groups: dict[str, list[dict]] = {}
        for note in self.notes:
            key = note.get("claim_group") or normalize_text(note["claim"])
            groups.setdefault(key, []).append(note)
        for group_notes in groups.values():
            supporting = [n for n in group_notes if n.get("support_verdict") == "supports" and
                          (n.get("reliability_score") or 0) >= 3]
            for note in group_notes:
                verdict = note.get("support_verdict", "unchecked")
                score = note.get("reliability_score")
                if verdict == "contradicts":
                    note["status"] = "contradicted"
                    note["corroborating_domains"] = []
                elif score is not None and score <= 2:
                    note["status"] = "unreliable_source"
                    note["corroborating_domains"] = []
                elif verdict == "unchecked" or score is None:
                    note["status"] = "needs_review"
                    note["corroborating_domains"] = []
                elif verdict in {"supports", "partially_supports"}:
                    own_host = _registrable_host(note["source_url"])
                    corroborators = []
                    for other in supporting:
                        if other["id"] == note["id"]:
                            continue
                        if urlparse(note["source_url"]).scheme not in {"http", "https"}:
                            continue
                        if urlparse(other["source_url"]).scheme not in {"http", "https"}:
                            continue
                        other_host = _registrable_host(other["source_url"])
                        if other_host != own_host and _claims_are_textually_compatible(note["claim"], other["claim"]):
                            corroborators.append(other_host)
                    note["corroborating_domains"] = sorted(set(corroborators))
                    note["status"] = "corroborated" if corroborators and verdict == "supports" else "single_source"
                else:
                    note["status"] = "needs_review"
                    note["corroborating_domains"] = []

    def eligible_notes(self) -> list[dict]:
        """Evidence available to the writer; unchecked/contradicted/unreliable are blocked."""
        return [n for n in self.notes if n.get("quote_verified") is True and
                n.get("status") in {"corroborated", "single_source"} and
                n.get("support_verdict") in {"supports", "partially_supports"}]

    def audit_summary(self) -> dict:
        counts = {key: sum(1 for n in self.notes if n.get("status") == key) for key in
                  ["corroborated", "single_source", "contradicted", "unreliable_source", "needs_review", "unchecked"]}
        return {
            "total_notes": len(self.notes),
            "verified_quotes": sum(bool(n.get("quote_verified")) for n in self.notes),
            "eligible_notes": len(self.eligible_notes()),
            "unique_source_hosts": len({_registrable_host(n["source_url"]) for n in self.notes}),
            "statuses": counts,
        }

    def coverage_by_subquestion(self, sub_questions: list[str]) -> list[dict]:
        rows = []
        for question in sub_questions:
            related = [n for n in self.notes if n.get("sub_question") == question]
            eligible = [n for n in related if n in self.eligible_notes()]
            rows.append({"sub_question": question, "notes": len(related), "eligible_evidence": len(eligible),
                         "covered": bool(eligible)})
        return rows


# Tool schemas consumed by the Gemini function-calling loop.
def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": required}}

STRING = {"type": "string"}
SEARCH = _tool("web_search", "Search the public web. Returns titles, URLs and snippets.",
               {"query": STRING, "max_results": {"type": "integer"}}, ["query"])
FETCH = _tool("fetch_page", "Safely fetch a public HTML/text/PDF URL. Returns extracted text chunks; use start for later chunks.",
              {"url": STRING, "start": {"type": "integer"}}, ["url"])
SAVE = _tool("save_note", "Save evidence only after fetching the source. Quote must appear in fetched source text.",
             {"sub_question": STRING, "claim": STRING, "quote": STRING, "url": STRING, "title": STRING},
             ["sub_question", "claim", "quote", "url"])
LIST = _tool("list_notes", "List all evidence notes. usable_only=true returns only assessed notes eligible for report writing.",
             {"usable_only": {"type": "boolean"}}, [])
ASSESS = _tool("set_note_assessment", "Assess whether the quote supports the claim and rate source reliability. Do not mark corroboration; workspace computes it from independent domains.",
               {"note_id": {"type": "integer"}, "support_verdict": STRING,
                "reliability_score": {"type": "integer"}, "reason": STRING, "claim_group": STRING},
               ["note_id", "support_verdict", "reliability_score", "reason"])
