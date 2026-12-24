import datetime as dt
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate_report
import process_data


class AiReportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "config").mkdir()
        (self.root / "data").mkdir()
        (self.root / "config" / "sources.json").write_text(json.dumps({
            "window_hours": 24,
            "dashboard_window_hours": 24,
            "rss": [{
                "enabled": True,
                "name": "AI News",
                "type": "rss",
                "url": "https://example.test/ai.xml",
            }],
        }), encoding="utf-8")
        self.conn = process_data.db_connect(self.root / "data" / "intelligence.db")
        self.addCleanup(self.conn.close)
        self.now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)

    def add_item(self, item_id, kind, title, category, published_at, summary="AI industry reporting.",
                 url="https://example.test/story"):
        stamp = published_at.isoformat().replace("+00:00", "Z")
        self.conn.execute(
            """INSERT INTO items
               (id, kind, title, summary, url, source, published_at, updated_at,
                category, tags, first_seen, last_seen, dedupe_key)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?)""",
            (
                item_id, kind, title, summary, url,
                "AI News", stamp, stamp, category, stamp, stamp, f"story:{item_id}",
            ),
        )
        self.conn.commit()

    def generate_report(self):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "generate_report.py"),
                "--root",
                str(self.root),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.root / "reports" / "index.html").read_text(encoding="utf-8")

    def test_top_stories_caps_at_ten_and_prioritizes_model_launch(self):
        self.add_item(
            "model-launch",
            "news",
            "OpenAI unveils a new reasoning model",
            "Models & Research",
            self.now - dt.timedelta(hours=3),
            "The lab released a foundation model with new evaluations.",
        )
        for index in range(11):
            self.add_item(
                f"roundup-{index}",
                "news",
                f"AI weekly roundup {index}",
                "Applications & Industry",
                self.now - dt.timedelta(minutes=index),
            )
        rows = self.conn.execute(
            "SELECT * FROM items WHERE kind = 'news'"
        ).fetchall()

        top = generate_report.top_stories(rows)

        self.assertEqual(len(top), 10)
        self.assertEqual(top[0]["id"], "model-launch")

    def test_outlook_only_covers_topics_present_in_stories(self):
        self.add_item(
            "model-launch",
            "news",
            "OpenAI unveils a new reasoning model",
            "Models & Research",
            self.now,
        )
        rows = self.conn.execute("SELECT * FROM items WHERE kind = 'news'").fetchall()

        outlook = generate_report.build_outlook(rows)

        self.assertTrue(outlook["implications"])
        self.assertTrue(outlook["watch_tomorrow"])
        self.assertIn("model", " ".join(outlook["implications"]).lower())
        self.assertIn("model", " ".join(outlook["watch_tomorrow"]).lower())
        self.assertNotIn("funding", " ".join(outlook["implications"]).lower())

    def test_report_contains_ai_story_and_excludes_legacy_cyber_records(self):
        self.add_item(
            "ai-story",
            "news",
            "AI company releases a new model",
            "Models & Research",
            self.now,
        )
        self.add_item(
            "old-cve",
            "cve",
            "CVE-2026-99999 legacy cyber record",
            "Cybersecurity",
            self.now,
        )

        report = self.generate_report()

        self.assertIn("AI News Brief", report)
        self.assertIn("AI company releases a new model", report)
        self.assertNotIn("CVE-2026-99999", report)
        self.assertIn("What these developments may mean", report)
        self.assertIn("What to watch tomorrow", report)

    def test_report_escapes_untrusted_story_html(self):
        self.add_item(
            "unsafe-title",
            "news",
            "AI model <script>alert('x')</script>",
            "Models & Research",
            self.now,
        )

        report = self.generate_report()

        self.assertIn("&lt;script&gt;", report)
        self.assertNotIn("<script>alert('x')</script>", report)
        self.assertNotIn("</script>alert", report)

    def test_report_rejects_non_http_story_links(self):
        self.add_item(
            "unsafe-link",
            "news",
            "AI model launch",
            "Models & Research",
            self.now,
            url="javascript:alert(1)",
        )

        report = self.generate_report()

        self.assertNotIn("javascript:", report)

    def test_empty_report_reports_source_failure_without_inventing_outlook(self):
        stamp = self.now.isoformat().replace("+00:00", "Z")
        self.conn.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("failed-run", stamp, stamp, 0, 0, 0, 1, ""),
        )
        self.conn.commit()

        report = self.generate_report()

        self.assertIn("No AI stories", report)
        self.assertIn("1 feed", report)
        self.assertIn("no editorial outlook is available", report.lower())
        self.assertNotIn("funding signals show", report.lower())


if __name__ == "__main__":
    unittest.main()
