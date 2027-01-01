"""Harness for digest.py.

digest.py is a script, so each test copies it into a temp dir (it writes
Signal.eml next to itself) and runs it with runpy. Feeds are served by
replacing subprocess.check_output (the script shells out to curl) and the
OpenAI call by replacing urllib.request.urlopen. Nothing touches the network,
and deliver.py is never run.
"""
import gzip
import io
import json
import runpy
import shutil
import subprocess
import urllib.request
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import format_datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

FEED_URLS = {
    "TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "The Verge": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google DeepMind": "https://deepmind.google/blog/rss.xml",
}


def hours_ago(h: float) -> datetime:
    return datetime.now().astimezone() - timedelta(hours=h)


def rss(items) -> bytes:
    """items: (title, link, age_hours, description)"""
    body = "".join(
        f"<item><title>{t}</title><link>{link}</link>"
        f"<pubDate>{format_datetime(hours_ago(age))}</pubDate>"
        f"<description><![CDATA[{d}]]></description></item>"
        for t, link, age, d in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'.encode()


def atom(entries) -> bytes:
    """entries: (title, link, age_hours, summary)"""
    body = "".join(
        f"<entry><title>{t}</title><link rel=\"alternate\" href=\"{link}\"/>"
        f"<published>{hours_ago(age).isoformat()}</published>"
        f"<summary type=\"html\">{s}</summary></entry>"
        for t, link, age, s in entries
    )
    return f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">{body}</feed>'.encode()


def gz(data: bytes) -> bytes:
    return gzip.compress(data)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@pytest.fixture()
def run_digest(tmp_path, monkeypatch):
    """Run a fresh copy of digest.py. Returns (exit_code, parsed_message_or_None, calls)."""
    shutil.copy(REPO / "digest.py", tmp_path / "digest.py")

    def _run(feeds: dict[str, bytes | Exception], *, openai=None, key=None):
        calls = {"curl": [], "openai": []}

        def fake_check_output(cmd, *a, **kw):
            assert cmd[0] == "curl", cmd
            url = cmd[-1]
            calls["curl"].append(url)
            name = next(n for n, u in FEED_URLS.items() if u == url)
            result = feeds.get(name, subprocess.CalledProcessError(22, cmd))
            if isinstance(result, Exception):
                raise result
            return result

        def fake_urlopen(req, *a, **kw):
            assert req.full_url == "https://api.openai.com/v1/chat/completions"
            calls["openai"].append(json.loads(req.data))
            if openai is None:
                raise AssertionError("OpenAI must not be called without a key")
            if isinstance(openai, Exception):
                raise openai
            reply = openai(json.loads(req.data)) if callable(openai) else openai
            return FakeResponse(json.dumps(reply).encode())

        monkeypatch.setattr(subprocess, "check_output", fake_check_output)
        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        if key:
            monkeypatch.setenv("OPENAI_API_KEY", key)
        else:
            monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        code = 0
        try:
            runpy.run_path(str(tmp_path / "digest.py"), run_name="__main__")
        except SystemExit as exc:
            code = exc.code
        out = tmp_path / "Signal.eml"
        msg = BytesParser(policy=policy.default).parsebytes(out.read_bytes()) if out.exists() else None
        return code, msg, calls

    return _run


def chat_reply(items) -> dict:
    return {"choices": [{"message": {"content": json.dumps({"items": items})}}]}
