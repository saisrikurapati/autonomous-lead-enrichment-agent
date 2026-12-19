import unittest
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from pydantic import ValidationError

from browser import parse, crawl, search_profile, read
from extract import Lead, messages, extract
from main import enrich, leaders


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.pages = [dict(url="https://example.org", text="Build faster. Ship faster.", people="")]
        self.data = dict(pages=self.pages, warnings=[], emails=[], profiles={})

    def test_clean(self):
        soup = BeautifulSoup("""
        <nav><a href="/team">Team</a></nav><script>secret()</script>
        <a href="https://other.org/about">Elsewhere</a>
        <a href="mailto:hi@example.org">Email</a>""", "html.parser")
        links, _, emails, body, _ = parse(soup, self.pages[0]["url"], "example.org")
        self.assertEqual(list(links), ["https://example.org/team"])
        self.assertIn("hi@example.org", emails)
        self.assertNotIn("secret", body)
        self.assertNotIn("Team", body)

    def test_explicit_title(self):
        self.pages[0]["people"] = "Jane Doe, Example's CEO and co-founder"
        self.assertEqual(leaders(self.pages, [])[0].name, "Jane Doe")

    def test_schema(self):
        with self.assertRaises(ValidationError):
            Lead.model_validate_json('{"team": "unknown"}')

    def test_rate_limit(self):
        page = Mock()
        page.goto.return_value.status = 429
        with self.assertRaisesRegex(ValueError, "429"):
            read(page, "https://example.org/")
        page.goto.assert_called_once()

    @patch("browser.read")
    def test_duplicate_links(self, read):
        page = Mock(url="https://example.org/")
        read.return_value = BeautifulSoup(
            '<a href="/about/">About</a><a href="/about">Company</a>' + "text " * 20,
            "html.parser")
        crawl(page, "example.org")
        self.assertEqual(read.call_count, 2)

    def test_server_retry(self):
        page = Mock()
        page.goto.side_effect = [Mock(status=503), Mock(status=200)]
        page.title.return_value = "Company"
        page.content.return_value = "<p>Success</p>"
        self.assertEqual(read(page, "https://example.org/").text, "Success")
        self.assertEqual(page.goto.call_count, 2)

    @patch("extract.urlopen")
    @patch.dict(os.environ, LOCAL_MODEL="", GROQ_API_KEY="fixture",
                INPUT_USD_PER_M="1", OUTPUT_USD_PER_M="2")
    def test_groq_accounting(self, request):
        payload = {"usage": {"prompt_tokens": 50, "completion_tokens": 20},
                   "choices": [{"message": {"content": "{}"}}]}
        request.return_value.__enter__.return_value.read.return_value = json.dumps(payload)
        _, stats = extract("example.org", self.pages)
        self.assertEqual(stats["estimated_api_usd"], 0.00009)

    def test_missing_key(self):
        env = dict(os.environ, LOCAL_MODEL="", GROQ_API_KEY="")
        result = subprocess.run([sys.executable, "main.py"], env=env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("GROQ_API_KEY", result.stderr)

    def test_batch_continues_without_server(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / ".cache"
            cache.mkdir()
            (cache / "example.org.json").write_text(json.dumps(self.data))
            env = dict(os.environ, LOCAL_MODEL="test", LOCAL_PORT="1")
            result = subprocess.run([sys.executable, str(Path("main.py").resolve()),
                                     "--cached", "--no-search", "bad/domain", "example.org"],
                                    cwd=tmp, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            rows = json.loads((Path(tmp) / "output.json").read_text())
            self.assertEqual([r["status"] for r in rows], ["failed", "partial"])
            self.assertEqual(rows[1]["sources"], ["https://example.org"])

    def test_budget(self):
        self.pages[0]["text"] = "a" * 50000
        self.assertLess(len(messages("example.org", self.pages)[1]["content"]), 4900)

    def test_http_failure(self):
        page = Mock()
        page.goto.return_value.status = 404
        data = crawl(page, "example.org")
        self.assertIn("404", data["warnings"][0])
        self.assertEqual(enrich(page, "example.org", data, False)["status"], "failed")

    @patch("main.extract", return_value=("invalid", {}))
    def test_bad_json(self, _):
        self.assertEqual(enrich(None, "example.org", self.data, False)["status"], "partial")

    @patch("main.extract")
    def test_unsupported_leader(self, model):
        model.return_value = ('{"product":"Build faster.", "benefit":"Ship faster.", "audience":"teams",'
                              '"team":[{"name":"Fake Name","role":"CEO"}]}', {})
        self.assertEqual(enrich(None, "example.org", self.data, False)["team"], [])

    @patch("browser.read")
    def test_search(self, read):
        read.return_value = BeautifulSoup(
            '<a class="result__a" href="https://linkedin.com/in/test">Test Person | Example</a>',
            "html.parser")
        self.assertTrue(search_profile(None, "Test Person", "example.org"))
        self.assertIsNone(search_profile(None, "Test Person", "another.org"))
