from __future__ import annotations

from agents import validate_report
from tools import FetchedPage, Workspace, _registrable_host, validate_public_url


def add_page(workspace: Workspace, url: str, text: str, title: str = "Test source") -> None:
    page = FetchedPage(
        requested_url=url,
        final_url=url,
        title=title,
        publisher=url.split("/")[2],
        content_type="text/html",
        text=text,
        fetched_at="2026-12-06T00:00:00+00:00",
        published_date="",
        page_texts=[text],
    )
    workspace.pages[url] = page


def test_private_and_non_http_urls_are_rejected():
    for url in ["http://127.0.0.1/admin", "http://localhost/", "file:///etc/passwd", "ftp://example.com/file"]:
        try:
            validate_public_url(url, resolve_dns=False)
        except ValueError:
            pass
        else:
            raise AssertionError(f"URL should have been blocked: {url}")


def test_note_requires_fetched_source_and_quote_match():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    assert workspace.save_note("q", "A claim", quote, url).startswith("REJECTED")
    add_page(workspace, url, "The research team published the findings today in its annual report.")
    assert workspace.save_note("q", "A claim", "This quote is not found anywhere.", url).startswith("REJECTED")
    assert workspace.save_note("q", "A claim", quote, url).startswith("OK")


def test_duplicate_notes_are_rejected():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    assert workspace.save_note("q", "A claim", quote, url).startswith("OK")
    assert workspace.save_note("q", "A claim", quote.upper(), url).startswith("DUPLICATE")


def test_unchecked_notes_are_never_writer_eligible():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    workspace.save_note("q", "A claim", quote, url)
    workspace.finalize_assessments()
    assert workspace.notes[0]["status"] == "needs_review"
    assert workspace.eligible_notes() == []
    assert '"status": "needs_review"' in workspace.list_notes(usable_only=False)
    assert workspace.list_notes(usable_only=True) == "[]"


def test_single_source_becomes_eligible_with_explicit_assessment():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    workspace.save_note("q", "A claim", quote, url)
    workspace.set_note_assessment(1, "supports", 4, "The quote directly supports the stated claim.", "claim-a")
    workspace.finalize_assessments()
    assert workspace.notes[0]["status"] == "single_source"
    assert len(workspace.eligible_notes()) == 1


def test_corroboration_requires_two_distinct_publisher_domains():
    workspace = Workspace()
    quote = "The research team published the findings today."
    urls = ["https://www.example.com/a", "https://blog.example.com/b"]
    for url in urls:
        add_page(workspace, url, quote)
        workspace.save_note("q", "Same precise claim", quote, url)
        workspace.set_note_assessment(len(workspace.notes), "supports", 4, "Direct support.", "same-claim")
    workspace.finalize_assessments()
    assert all(n["status"] == "single_source" for n in workspace.notes)

    workspace = Workspace()
    urls = ["https://www.example.com/a", "https://research.example.org/b"]
    for url in urls:
        add_page(workspace, url, quote)
        workspace.save_note("q", "Same precise claim", quote, url)
        workspace.set_note_assessment(len(workspace.notes), "supports", 4, "Direct support.", "same-claim")
    workspace.finalize_assessments()
    assert all(n["status"] == "corroborated" for n in workspace.notes)


def test_contradicted_note_is_not_eligible():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    workspace.save_note("q", "A claim", quote, url)
    workspace.set_note_assessment(1, "contradicts", 4, "The quote says the opposite.", "claim-a")
    workspace.finalize_assessments()
    assert workspace.notes[0]["status"] == "contradicted"
    assert workspace.eligible_notes() == []


def test_citation_audit_rejects_unknown_and_uncleared_note_ids():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    workspace.save_note("q", "A claim", quote, url)
    report = "This factual sentence is linked to the note [1]."
    before_assessment = validate_report(report, workspace)
    assert before_assessment["blocked_citation_ids"] == [1]
    assert not before_assessment["passes_mechanical_audit"]

    workspace.set_note_assessment(1, "supports", 4, "Direct support.", "claim-a")
    workspace.finalize_assessments()
    passed = validate_report(report, workspace)
    assert passed["passes_mechanical_audit"]
    unknown = validate_report("This factual sentence has a bad ID [77].", workspace)
    assert unknown["invalid_citation_ids"] == [77]
    assert not unknown["passes_mechanical_audit"]


def test_www_and_subdomains_do_not_count_as_independent_publishers():
    assert _registrable_host("https://www.example.com/a") == _registrable_host("https://news.example.com/b")
    assert _registrable_host("https://www.example.co.uk/a") == _registrable_host("https://research.example.co.uk/b")


def test_claim_group_alone_cannot_corrobate_textually_different_claims():
    workspace = Workspace()
    quote = "The research team published the findings today."
    rows = [
        ("https://example.com/a", "Solar panels convert sunlight into electricity."),
        ("https://example.org/b", "The ocean absorbs a large fraction of atmospheric heat."),
    ]
    for url, claim in rows:
        add_page(workspace, url, quote)
        workspace.save_note("q", claim, quote, url)
        workspace.set_note_assessment(len(workspace.notes), "supports", 4, "Source assessment.", "same-group-by-mistake")
    workspace.finalize_assessments()
    assert all(note["status"] == "single_source" for note in workspace.notes)


def test_pdf_quote_page_number_is_recorded():
    workspace = Workspace()
    url = "https://example.com/research.pdf"
    page_one = "Background and motivation for the scientific study."
    page_two = "The research team published the findings today."
    page = FetchedPage(
        requested_url=url, final_url=url, title="Research PDF", publisher="example.com",
        content_type="application/pdf", text=f"[PDF page 1] {page_one}\n[PDF page 2] {page_two}",
        fetched_at="2026-12-06T00:00:00+00:00", published_date="", page_texts=[page_one, page_two],
    )
    workspace.pages[url] = page
    quote = "The research team published the findings today."
    assert workspace.save_note("q", "A claim", quote, url).startswith("OK")
    assert workspace.notes[0]["quote_page"] == 2


def test_quote_must_match_complete_phrase_not_inside_a_longer_word():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "team published the findings today"
    add_page(workspace, url, "The researchteam published the findings today in its annual report.")
    assert workspace.save_note("q", "A claim", quote, url).startswith("REJECTED")


def test_local_uploaded_pdf_cache_can_be_fetched_without_public_url_validation():
    workspace = Workspace()
    local_url = "local-pdf://abc123/report.pdf"
    page = FetchedPage(
        requested_url=local_url, final_url=local_url, title="Report", publisher="User-uploaded PDF",
        content_type="application/pdf", text="[PDF page 1] The research team published the findings today.",
        fetched_at="2026-12-06T00:00:00+00:00", published_date="",
        page_texts=["The research team published the findings today."], source_type="user_upload",
    )
    workspace.pages[local_url] = page
    response = workspace.fetch_page(local_url)
    assert '"source_type": "user_upload"' in response
    assert "The research team published" in response


def test_claim_corroboration_refuses_negation_conflicts():
    from tools import _claims_are_textually_compatible
    assert not _claims_are_textually_compatible(
        "The intervention reduces mortality in patients.",
        "The intervention does not reduce mortality in patients.",
    )


def test_claim_corroboration_refuses_numeric_conflicts():
    from tools import _claims_are_textually_compatible
    assert not _claims_are_textually_compatible(
        "The treatment reduced risk by 15 percent.",
        "The treatment reduced risk by 25 percent.",
    )


def test_user_uploaded_pdf_is_added_as_run_local_source(monkeypatch):
    import sys
    from types import SimpleNamespace

    class FakePdfReader:
        def __init__(self, _stream):
            self.is_encrypted = False
            self.metadata = SimpleNamespace(title="Uploaded Research Report")
            self.pages = [SimpleNamespace(extract_text=lambda: "The research team published the findings today.")]

    monkeypatch.setitem(sys.modules, "pypdf", SimpleNamespace(PdfReader=FakePdfReader))
    workspace = Workspace()
    source = workspace.add_uploaded_pdf("my-report.pdf", b"fake-pdf-bytes")
    assert source["filename"] == "my-report.pdf"
    assert source["page_count"] == 1
    assert source["url"].startswith("local-pdf://")
    assert workspace.pages[source["url"]].source_type == "user_upload"
    assert workspace.fetch_page(source["url"]).find("research team published") >= 0


def test_nonstandard_url_ports_are_rejected():
    for url in ["http://example.com:443/article", "https://example.com:80/article", "https://example.com:8080/article"]:
        try:
            validate_public_url(url, resolve_dns=False)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Non-standard port should be blocked: {url}")


def test_sentence_citation_audit_splits_turkish_sentences():
    workspace = Workspace()
    url = "https://example.com/article"
    quote = "The research team published the findings today."
    add_page(workspace, url, quote)
    workspace.save_note("q", "A claim", quote, url)
    workspace.set_note_assessment(1, "supports", 4, "Direct support.", "claim-a")
    workspace.finalize_assessments()
    report = "İlk cümlede kaynak gösterilmedi. İkinci cümle kanıtla desteklenmektedir [1]."
    result = validate_report(report, workspace)
    assert result["uncited_sentence_count"] == 1
    assert not result["passes_mechanical_audit"]
