"""Dedup across feeds. Fixtures come from test_digest."""
from test_digest import ALL, links


def test_duplicate_url_keeps_the_newest_copy(run_digest):
    """TechCrunch (1h) and OpenAI (4h) share a URL: the 1h copy should win, so
    the lead story, its source and the subject all come from it."""
    _, msg, _ = run_digest(ALL)
    plain = msg.get_body(("plain",)).get_content()
    assert msg["Subject"] == "Signal | Lab ships model A"
    assert "Same link as TC" not in plain
    assert "01   TechCrunch" in plain
    assert links(msg) == [
        "https://techcrunch.com/a",
        "https://openai.com/c",
        "https://www.theverge.com/b",
        "https://deepmind.google/d",
    ]
