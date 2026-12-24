#!/usr/bin/env python3
"""Normalize AI RSS stories and persist them alongside retained historical records."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
try:
    from defusedxml import ElementTree as ET
except ImportError:  # Fail closed rather than parsing untrusted XML unsafely.
    ET = None  # type: ignore[assignment]
from pathlib import Path
from typing import Any

UTC = dt.timezone.utc

# --- News classification ----------------------------------------------------
AI_RELEVANCE_TERMS = (
    "artificial intelligence", "machine learning", "deep learning", "generative ai",
    "large language model", "language model", "foundation model", "open-weight",
    "openai", "anthropic", "deepmind", "gemini", "claude", "mistral", "meta ai",
    "hugging face", "xai", "nvidia", "llm",
)

PROMOTIONAL_TERMS = ("sponsored", "advertorial", "paid content", "partner content")

# Order matters when a story fits more than one topic.
NEWS_CATEGORIES = (
    ("Startups & Funding", ("startup", "funding", "fundraise", "raises $", "raises €", "series a", "series b", "seed round", "venture capital", "investment round", "valuation")),
    ("Policy & Geopolitics", ("regulation", "regulatory", "legislation", "lawmakers", "ai act", "government", "export control", "sanction", "geopolit", "policy", "treaty", "antitrust", "lawsuit", "court", "ai safety", "alignment")),
    ("Models & Research", ("model", "research", "benchmark", "reasoning", "open-weight", "open-source", "paper", "breakthrough", "training", "inference")),
    ("AI Companies", ("openai", "anthropic", "deepmind", "gemini", "claude", "mistral", "meta ai", "xai", "nvidia", "company", "acquisition", "acquires", "partnership")),
    ("Applications & Industry", ("application", "deploy", "workflow", "healthcare", "finance", "education", "enterprise", "adoption", "automation", "robot", "agent", "industry")),
)


def classify_news(title: str, summary: str) -> str | None:
    """Return an AI news category, or None for unrelated/promotional stories."""
    text = f" {title} {summary} ".lower()
    if any(term in text for term in PROMOTIONAL_TERMS):
        return None
    if not any(term in text for term in AI_RELEVANCE_TERMS) and not re.search(r"\bai\b", text):
        return None
    for cat, needles in NEWS_CATEGORIES:
        if any(n in text for n in needles):
            return cat
    return "Applications & Industry"



def now_utc() -> dt.datetime:
    return dt.datetime.now(UTC)


def iso(value: dt.datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_date(value: Any) -> dt.datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
        return (parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed).astimezone(UTC)
    except ValueError:
        pass
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S GMT", "%Y-%m-%d"):
        try:
            parsed = dt.datetime.strptime(str(value), fmt)
            return (parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed).astimezone(UTC)
        except ValueError:
            continue
    return None


def text_content(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def child_text(element: ET.Element, names: tuple[str, ...]) -> str:
    for child in list(element):
        local = child.tag.rsplit("}", 1)[-1].lower()
        if local in names:
            value = text_content(child)
            if value:
                return value
    return ""


def parse_rss(payload: bytes) -> list[dict[str, Any]]:
    if ET is None:
        raise RuntimeError("defusedxml is required to parse RSS safely")
    text = payload.lstrip()
    if not text.startswith(b"<?xml") and not text.startswith(b"<"):
        return []
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, RecursionError):
        return []
    entries = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}]
    result: list[dict[str, Any]] = []
    for item in entries:
        title = child_text(item, ("title",))
        summary = child_text(item, ("description", "summary", "content", "encoded"))
        link = child_text(item, ("link",))
        if not link:
            for node in list(item):
                if node.tag.rsplit("}", 1)[-1].lower() == "link" and node.attrib.get("href"):
                    link = node.attrib["href"]
                    break
        published = child_text(item, ("pubdate", "published", "updated", "date"))
        result.append({"title": title, "description": summary, "url": link, "published": published})
    return result


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_text(value: Any, limit: int = 4000) -> str:
    raw = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(raw.split())[:limit]


def source_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def read_status(status_file: Path) -> list[dict[str, Any]]:
    rows = []
    if not status_file.exists():
        return rows
    for line in status_file.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def db_connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS items (
      id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      dedupe_key TEXT NOT NULL DEFAULT '',
      title TEXT NOT NULL,
      summary TEXT NOT NULL DEFAULT '',
      url TEXT NOT NULL DEFAULT '',
      source TEXT NOT NULL,
      published_at TEXT,
      updated_at TEXT,
      cvss REAL,
      severity TEXT NOT NULL DEFAULT 'INFORMATIONAL',
      cve_id TEXT,
      affected TEXT NOT NULL DEFAULT '',
      cwe TEXT NOT NULL DEFAULT '',
      exploited INTEGER NOT NULL DEFAULT 0,
      kev_due_date TEXT NOT NULL DEFAULT '',
      impact TEXT NOT NULL DEFAULT 'MONITOR',
      category TEXT NOT NULL DEFAULT 'General IT',
      tags TEXT NOT NULL DEFAULT '[]',
      first_seen TEXT NOT NULL,
      last_seen TEXT NOT NULL,
      raw_json TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX IF NOT EXISTS idx_items_kind_published ON items(kind, published_at);
    CREATE INDEX IF NOT EXISTS idx_items_cve ON items(cve_id);
    CREATE TABLE IF NOT EXISTS runs (
      run_id TEXT PRIMARY KEY, started_at TEXT, completed_at TEXT, item_count INTEGER,
      cve_count INTEGER, incident_count INTEGER, source_failures INTEGER, report_path TEXT
    );
    CREATE TABLE IF NOT EXISTS source_state (
      source_id TEXT PRIMARY KEY,
      source_name TEXT NOT NULL DEFAULT '',
      last_success TEXT,
      last_failure TEXT,
      consecutive_failures INTEGER NOT NULL DEFAULT 0,
      note TEXT
    );
    """)
    return conn


def get_source_state_row(conn: sqlite3.Connection, source_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM source_state WHERE source_id = ?", (source_id,)).fetchone()


def get_source_state(conn: sqlite3.Connection, source_id: str) -> str:
    row = get_source_state_row(conn, source_id)
    return row["last_success"] if row and row["last_success"] else ""


def record_source_state(conn: sqlite3.Connection, source_id: str, source_name: str, ok: bool, now: str) -> None:
    """Update source health: reset on success, increment on failure."""
    row = get_source_state_row(conn, source_id)
    if ok:
        last_success, last_failure, consecutive = now, "", 0
    else:
        last_success = row["last_success"] if row else ""
        last_failure, consecutive = now, (row["consecutive_failures"] if row else 0) + 1
    note = "ok" if ok else (f"down since {last_failure}" if consecutive == 1 else f"failed {consecutive} consecutive run(s)")
    conn.execute(
        "INSERT INTO source_state (source_id, source_name, last_success, last_failure, consecutive_failures, note) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(source_id) DO UPDATE SET source_name=excluded.source_name, last_success=excluded.last_success, "
        "last_failure=excluded.last_failure, consecutive_failures=excluded.consecutive_failures, note=excluded.note",
        (source_id, source_name, last_success, last_failure, consecutive, note),
    )


def _column_exists(conn: sqlite3.Connection, table: str, name: str) -> bool:
    return conn.execute("SELECT 1 FROM pragma_table_info(?) WHERE name = ?", (table, name)).fetchone() is not None


def upsert(conn: sqlite3.Connection, item: dict[str, Any]) -> None:
    existing = conn.execute("SELECT first_seen FROM items WHERE id = ?", (item["id"],)).fetchone()
    first_seen = existing["first_seen"] if existing else item["first_seen"]
    item["first_seen"] = first_seen
    columns = [c for c in item if _column_exists(conn, "items", c)]
    if not columns:
        return # Should not happen, but skip if no valid columns to insert/update.
    placeholders = ",".join("?" for _ in columns)
    updates = ",".join(f"{col}=excluded.{col}" for col in columns if col not in {"id", "first_seen"})
    conn.execute(f"INSERT INTO items ({','.join(columns)}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}", [item[col] for col in columns])


def make_id(kind: str, title: str, url: str) -> str:
    return hashlib.sha256(f"{kind}|{title.lower().strip()}|{url}".encode()).hexdigest()


def dedupe_key_for(kind: str, cve_id: str, title: str) -> str:
    """Stable key used to collapse the same story across feeds.

    Historical CVE/KEV records keep their stable identifier; news dedupes on
    normalized title so the same story reported by two publishers appears once.
    """
    if kind == "cve":
        return f"cve:{cve_id}"
    if kind == "kev":
        return f"kev:{cve_id}"
    normalized_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return f"story:{normalized_title}"


def rss_items(path: Path, source: str, cutoff: dt.datetime) -> list[dict[str, Any]]:
    try:
        entries = parse_rss(path.read_bytes())
    except (OSError, RuntimeError, ValueError):
        return []
    result = []
    for entry in entries:
        published = parse_date(entry.get("published"))
        if not published or published < cutoff or not entry.get("title"):
            continue
        title = clean_text(entry["title"], 500)
        summary = clean_text(entry.get("description", ""))
        url = entry.get("url", "")
        category = classify_news(title, summary)
        if category is None:
            continue
        result.append({
            "id": make_id("news", title, url), "kind": "news", "title": title,
            "summary": summary, "url": url, "source": source, "published_at": iso(published), "updated_at": iso(published),
            "category": category, "tags": json.dumps(["news"]),
            "first_seen": iso(now_utc()), "last_seen": iso(now_utc()),
            "dedupe_key": dedupe_key_for("news", "", title),
            "raw_json": json.dumps(entry, ensure_ascii=False)
        })
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    root: Path = args.root.resolve()
    run_dir = root / "data" / "raw" / args.run_id
    conn = db_connect(root / "data" / "intelligence.db")
    # Backfill the category column on databases created before it was added.
    conn.execute("ALTER TABLE items ADD COLUMN category TEXT NOT NULL DEFAULT 'General IT'") if not _column_exists(conn, "items", "category") else None
    conn.execute("ALTER TABLE items ADD COLUMN dedupe_key TEXT NOT NULL DEFAULT ''") if not _column_exists(conn, "items", "dedupe_key") else None
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_dedupe_key ON items(dedupe_key)")
    # Backfill source_state table with new columns on databases created before it was expanded.
    conn.execute("ALTER TABLE source_state ADD COLUMN source_name TEXT NOT NULL DEFAULT ''") if not _column_exists(conn, "source_state", "source_name") else None
    conn.execute("ALTER TABLE source_state ADD COLUMN last_failure TEXT") if not _column_exists(conn, "source_state", "last_failure") else None
    conn.execute("ALTER TABLE source_state ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0") if not _column_exists(conn, "source_state", "consecutive_failures") else None
    # Backfill dedupe_key on rows created before the column existed so the
    # report generator can trust the DB as the single source of truth.
    stale = conn.execute("SELECT id, kind, cve_id, title FROM items WHERE dedupe_key = ''").fetchall()
    for row in stale:
        key = dedupe_key_for(row["kind"], row["cve_id"] or "", row["title"] or "")
        conn.execute("UPDATE items SET dedupe_key = ? WHERE id = ?", (key, row["id"]))
    conn.commit()
    cutoff_hours = 24
    source_names: dict[str, str] = {}
    try:
        source_config = load_json(root / "config" / "sources.json")
        cutoff_hours = int(source_config.get("window_hours", 24))
        for entry in source_config.get("rss", []):
            source_names[re.sub(r"[^a-z0-9]+", "_", entry["name"].lower()).strip("_")] = entry["name"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        pass
    cutoff = now_utc() - dt.timedelta(hours=cutoff_hours)
    collected: list[dict[str, Any]] = []
    for path in run_dir.glob("*.data"):
        key = path.stem
        collected.extend(rss_items(path, source_names.get(key, key.replace("_", " ").title()), cutoff))
    # One source of truth: collapse repeated feed entries by a stable key so the
    # DB itself enforces the invariant and the report generator can trust it.
    # News dedupes on normalized title so stories shared across feeds appear once.
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in collected:
        key = item.get("dedupe_key", "")
        if not key:
            key = dedupe_key_for(item["kind"], item.get("cve_id", ""), item.get("title", ""))
            item["dedupe_key"] = key
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    collected = deduped
    for item in collected:
        upsert(conn, item)
    # Track per-source health in source_state so the report can surface which
    # feeds have been dead for how long, not just "N failed in the last run".
    status_rows = read_status(root / "data" / "status" / f"status-{args.run_id}.jsonl")
    now = iso(now_utc())
    for row in status_rows:
        sid = row.get("source_id", "")
        if not sid:
            continue
        record_source_state(conn, sid, row.get("source_name", sid), row.get("status") == "ok", now)
    failures = sum(1 for row in status_rows if row.get("status") != "ok")
    conn.execute("INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (args.run_id, iso(now_utc()), iso(now_utc()), len(collected), 0, 0, failures, ""))
    # Prune run metadata older than 14 days; item history is kept indefinitely.
    conn.execute("DELETE FROM runs WHERE started_at < ?", (iso(now_utc() - dt.timedelta(days=14)),))
    conn.commit()
    print(json.dumps({"run_id": args.run_id, "items": len(collected), "failures": failures}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
