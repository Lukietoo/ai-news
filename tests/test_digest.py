"""Behavior of digest.py, offline. See conftest.py for the harness."""
import os
import stat
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from conftest import REPO, atom, chat_reply, gz, rss

TC = rss([
    ("Lab ships model A", "https://techcrunch.com/a", 1, "<p>Model A &amp; friends</p>"),
    ("Old TechCrunch story", "https://techcrunch.com/old", 30, "stale"),
    ("Insecure link", "http://techcrunch.com/http", 2, "x"),
])
VERGE = atom([
    ("Gadget gets AI", "https://www.theverge.com/b", 3, "&lt;b&gt;bold&lt;/b&gt; claim"),
    ("Future dated", "https://www.theverge.com/future", -5, "not yet"),
])
OPENAI = rss([
    ("OpenAI post", "https://openai.com/c", 2, "post body"),
    ("Same link as TC", "https://techcrunch.com/a", 4, "duplicate"),
])
DEEPMIND = gz(rss([("DeepMind paper", "https://deepmind.google/d", 5, "paper")]))
ALL = {"TechCrunch": TC, "The Verge": VERGE, "OpenAI": OPENAI, "Google DeepMind": DEEPMIND}


def links(msg):
    return [line for line in msg.get_body(("plain",)).get_content().splitlines()
            if line.startswith("http")]


def test_headlines_only_edition(run_digest):
    code, msg, calls = run_digest(ALL)
    assert code == 0
    assert calls["openai"] == []
    assert sorted(calls["curl"]) == sorted(
        [u for u in __import__("conftest").FEED_URLS.values()])
    # Newest first; stale (>24h), future-dated, non-https and duplicate URLs dropped.
    assert links(msg) == [
        "https://techcrunch.com/a",
        "https://openai.com/c",
        "https://www.theverge.com/b",
        "https://deepmind.google/d",
    ]
    assert msg["X-Unsent"] == "1"
    assert msg["To"] is None and msg["From"] is None
    plain = msg.get_body(("plain",)).get_content()
    assert "4 stories from the past 24 hours." in plain
    assert "Unavailable feeds" not in plain


def test_caps_at_six_stories_without_a_key(run_digest):
    many = rss([(f"Story {i}", f"https://techcrunch.com/{i}", i * 0.1, "") for i in range(12)])
    code, msg, _ = run_digest({"TechCrunch": many})
    assert code == 0
    assert len(links(msg)) == 6


def test_subject_is_the_top_headline(run_digest):
    _, msg, _ = run_digest({"TechCrunch": TC, "The Verge": VERGE})
    assert msg["Subject"] == "Signal | Lab ships model A"


def test_unavailable_feed_is_named(run_digest):
    code, msg, _ = run_digest({"TechCrunch": TC, "OpenAI": b"<html>not xml"})
    assert code == 0
    plain = msg.get_body(("plain",)).get_content()
    assert "Unavailable feeds — The Verge, OpenAI, Google DeepMind." in plain


def test_no_stories_keeps_previous_edition(run_digest, tmp_path):
    (tmp_path / "Signal.eml").write_bytes(b"previous edition")
    code, _, _ = run_digest({})
    assert code == "No stories available. Previous edition preserved."
    assert (tmp_path / "Signal.eml").read_bytes() == b"previous edition"


def test_titles_are_escaped_in_html(run_digest):
    feed = rss([("&lt;script&gt;alert(1)&lt;/script&gt; Launch", "https://techcrunch.com/x", 1, "")])
    _, msg, _ = run_digest({"TechCrunch": feed})
    html_part = msg.get_body(("html",)).get_content()
    assert "<script>" not in html_part
    assert "&lt;script&gt;alert(1)&lt;/script&gt; Launch" in html_part


def test_editor_selection_and_notes(run_digest):
    reply = chat_reply([
        {"id": 2, "note": "Lead note."},
        {"id": 0, "note": "Second note."},
        {"id": 99, "note": "out of range"},
        {"id": "1", "note": "wrong type"},
    ])
    code, msg, calls = run_digest(ALL, openai=reply, key="test-key-not-real")
    assert code == 0
    sent = calls["openai"][0]
    assert sent["model"] == "gpt-4.1-mini"
    assert "untrusted" in sent["messages"][0]["content"]
    stories = __import__("json").loads(sent["messages"][1]["content"])
    assert "bold claim" in [s[3] for s in stories]  # HTML unescaped and stripped
    plain = msg.get_body(("plain",)).get_content()
    # Order follows the editor: id 2 then id 0; bad ids ignored.
    assert links(msg) == ["https://www.theverge.com/b", "https://techcrunch.com/a"]
    assert "Lead note." in plain and "Second note." in plain
    assert msg["Subject"] == "Signal | Gadget gets AI"


def test_script_runs_end_to_end_with_curl_on_path(tmp_path):
    """Real subprocess and real curl argv, served by a stand-in curl on PATH."""
    feeds = tmp_path / "feeds"
    feeds.mkdir()
    (feeds / "techcrunch.com").write_bytes(TC)
    (feeds / "deepmind.google").write_bytes(DEEPMIND)
    fake = tmp_path / "bin" / "curl"
    fake.parent.mkdir()
    fake.write_text(
        f"#!{sys.executable}\n"
        "import sys, pathlib, urllib.parse\n"
        "assert sys.argv[1:4] == ['-fsSL', '--max-time', '20'], sys.argv\n"
        "p = pathlib.Path(%r) / urllib.parse.urlparse(sys.argv[-1]).hostname\n"
        "if not p.exists(): sys.exit(22)\n"
        "sys.stdout.buffer.write(p.read_bytes())\n" % str(feeds)
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "digest.py").write_bytes((REPO / "digest.py").read_bytes())
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    env["PATH"] = f"{fake.parent}{os.pathsep}{env['PATH']}"
    result = subprocess.run([sys.executable, "digest.py"], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "2 stories; 2 feeds available" in result.stdout
    eml = Path(tmp_path / "Signal.eml").read_text()
    assert "https://techcrunch.com/a" in eml and "https://deepmind.google/d" in eml
    assert not (tmp_path / "Signal.tmp").exists()



@pytest.mark.parametrize("failure", [
    urllib.error.URLError("connection refused"),
    urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 429, "Too Many Requests", {}, None),
    TimeoutError("timed out"),
])
def test_editor_outage_falls_back_to_headlines(run_digest, failure):
    """The editor is optional; its outage must not cost the day's edition."""
    code, msg, calls = run_digest(ALL, openai=failure, key="test-key-not-real")
    assert code == 0
    assert len(calls["openai"]) == 1
    assert len(links(msg)) == 4


@pytest.mark.parametrize("reply", [
    {"choices": [{"message": {"content": "not json"}}]},
    {"choices": [{"message": {"content": "{\"stories\": []}"}}]},
    {"error": {"message": "bad request"}},
    chat_reply([{"id": 0}]),
    chat_reply([{"id": 0, "note": None}]),
    chat_reply("not a list"),
])
def test_malformed_editor_reply_falls_back_or_degrades(run_digest, reply):
    code, msg, _ = run_digest(ALL, openai=reply, key="test-key-not-real")
    assert code == 0
    assert msg is not None and len(links(msg)) >= 1


def test_editor_with_no_usable_picks_still_caps_at_six(run_digest):
    many = rss([(f"Story {i}", f"https://techcrunch.com/{i}", i * 0.1, "") for i in range(12)])
    reply = chat_reply([{"id": 99, "note": "out of range"}])
    code, msg, _ = run_digest({"TechCrunch": many}, openai=reply, key="test-key-not-real")
    assert code == 0
    assert len(links(msg)) == 6
