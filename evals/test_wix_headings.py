from ingest_corpus import MAX_CHUNK_LEXICAL_TOKENS, make_synthetic_chunks
from wix_headings import heading_chunks


def test_heading_boundaries():
    chunks = heading_chunks(
        "Title", "body", "<p>Intro</p><h2>Setup</h2><p>First</p><h2>Save</h2>Done"
    )
    assert [(c["heading"], c["content"]) for c in chunks] == [
        ("Title", "Intro"),
        ("Setup", "First"),
        ("Save", "Done"),
    ]


def test_no_headings_uses_published_text():
    body = "One\n\nTwo"
    assert heading_chunks("Title", body, "<p>Other</p>") == make_synthetic_chunks(
        "Title", body
    )


def test_nested_path_and_reset():
    html = "<h2>Account</h2><h3>Billing</h3>Pay<h4>Tax</h4>Rate<h2>Help</h2>Call"
    chunks = heading_chunks("Title", "body", html)
    assert [c["heading"] for c in chunks] == [
        "Account / Billing",
        "Account / Billing / Tax",
        "Help",
    ]


def test_token_cap():
    html = "<h2>Steps</h2>" + "word " * (MAX_CHUNK_LEXICAL_TOKENS + 1)
    chunks = heading_chunks("Title", "body", html)
    assert len(chunks) > 1
    assert all(c["token_count"] <= MAX_CHUNK_LEXICAL_TOKENS for c in chunks)
