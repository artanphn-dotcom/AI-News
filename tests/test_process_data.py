import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import process_data


class NewsClassificationTests(unittest.TestCase):
    def test_classifies_requested_ai_topics(self):
        examples = (
            ("OpenAI releases a new reasoning model", "The model sets new benchmark results.", "Models & Research"),
            ("AI companies announce new products", "A leading AI company launches a new assistant.", "AI Companies"),
            ("AI startup raises $100 million", "The company announced a funding round.", "Startups & Funding"),
            ("EU lawmakers debate AI rules", "New export controls affect AI chips.", "Policy & Geopolitics"),
            ("Hospitals deploy generative AI", "The tool summarizes clinical documentation.", "Applications & Industry"),
        )

        for title, summary, expected in examples:
            with self.subTest(category=expected):
                self.assertEqual(process_data.classify_news(title, summary), expected)

    def test_rejects_unrelated_cyber_and_promotional_stories(self):
        self.assertIsNone(process_data.classify_news(
            "Ransomware attack exposes customer records",
            "Investigators reported a breach at the company.",
        ))
        self.assertIsNone(process_data.classify_news(
            "Sponsored: the best AI tools to buy today",
            "This paid promotion compares several AI products.",
        ))


class RssNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
        self.published = dt.datetime.now(dt.timezone.utc).isoformat()

    def write_feed(self, name, entries):
        items = "".join(
            f"<item><title>{title}</title><description>{summary}</description>"
            f"<link>{url}</link><pubDate>{published}</pubDate></item>"
            for title, summary, url, published in entries
        )
        path = self.root / name
        path.write_text(f"<rss><channel>{items}</channel></rss>", encoding="utf-8")
        return path

    def test_accepts_ai_story_as_news(self):
        path = self.write_feed("ai.xml", [(
            "New open-weight AI model released",
            "The research team published a new model.",
            "https://example.test/model",
            self.published,
        )])

        items = process_data.rss_items(path, "AI Research", self.cutoff)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "news")
        self.assertEqual(items[0]["category"], "Models & Research")
        self.assertEqual(items[0]["url"], "https://example.test/model")

    def test_skips_items_without_title_or_date(self):
        path = self.write_feed("incomplete.xml", [
            ("", "AI research update", "https://example.test/no-title", self.published),
            ("AI model launch", "New model released", "https://example.test/no-date", ""),
        ])

        self.assertEqual(process_data.rss_items(path, "AI Research", self.cutoff), [])

    def test_malformed_xml_does_not_prevent_a_valid_feed_from_processing(self):
        malformed = self.root / "malformed.xml"
        malformed.write_text("<rss><item>", encoding="utf-8")
        valid = self.write_feed("valid.xml", [(
            "AI startup raises funding",
            "The startup announced a funding round.",
            "https://example.test/funding",
            self.published,
        )])

        self.assertEqual(process_data.rss_items(malformed, "Bad Feed", self.cutoff), [])
        self.assertEqual(len(process_data.rss_items(valid, "AI Funding", self.cutoff)), 1)

    def test_normalizes_story_dedupe_key_across_punctuation_and_case(self):
        first = process_data.dedupe_key_for("news", "", "New AI Model: Launch!")
        second = process_data.dedupe_key_for("news", "", "new ai model launch")

        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
