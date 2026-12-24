#!/usr/bin/env python3
"""Generate a self-contained AI industry briefing from the SQLite history."""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

UTC = dt.timezone.utc

OUTLOOK_TEXT = {
    "Models & Research": (
        "Model releases and evaluations keep capability competition in focus; reported benchmarks may not be directly comparable.",
        "Check access terms, independent evaluations, pricing, and real-world performance for newly reported models.",
    ),
    "AI Companies": (
        "Product launches and partnerships can reshape platform choices, distribution, and access.",
        "Watch for availability, integrations, pricing, and follow-up details from the organizations in today's coverage.",
    ),
    "Startups & Funding": (
        "Investment points to continued capital and compute demand, but funding alone does not demonstrate durable business value.",
        "Look for confirmed round terms, investor details, and concrete hiring or compute plans.",
    ),
    "Policy & Geopolitics": (
        "Rules, safety guidance, and cross-border controls may shape where AI is built and how it can be deployed.",
        "Watch for agency guidance, legislative votes, enforcement steps, and reactions across jurisdictions.",
    ),
    "Applications & Industry": (
        "Deployments show experimentation; reliability, cost, and workflow fit will determine practical value.",
        "Look for evidence of adoption, user outcomes, reliability, and costs in reported deployments.",
    ),
}

PRIORITY_SIGNALS = (
    (4, ("unveils", "launches", "releases", "introduces", "debuts", "new model")),
    (3, ("breakthrough", "new benchmark", "state-of-the-art", "funding", "raises", "series a", "series b", "investment", "export control", "regulation")),
    (2, ("acquires", "acquisition", "partnership", "policy", "ai act", "research paper", "study")),
)


def esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def short(value: str, length: int = 320) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def safe_http_url(value: Any) -> str:
    url = str(value or "").strip()
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return url


def db_rows(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    return conn.execute(query, params).fetchall()


def normalized_stories(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    seen: set[str] = set()
    result: list[sqlite3.Row] = []
    for row in rows:
        key = row["dedupe_key"] if "dedupe_key" in row.keys() else ""
        if not key:
            title_key = " ".join(
                "".join(char.lower() if char.isalnum() else " " for char in row["title"]).split()
            )
            key = f"story:{title_key}"
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def priority_score(row: sqlite3.Row) -> int:
    text = f"{row['title']} {row['summary']}".lower()
    return sum(weight for weight, terms in PRIORITY_SIGNALS if any(term in text for term in terms))


def top_stories(rows: list[sqlite3.Row], limit: int = 10) -> list[sqlite3.Row]:
    ranked = sorted(
        rows,
        key=lambda row: (priority_score(row), row["published_at"] or "", row["title"].lower()),
        reverse=True,
    )
    return ranked[:max(0, limit)]


def build_outlook(rows: list[sqlite3.Row]) -> dict[str, list[str]]:
    if not rows:
        return {"implications": [], "watch_tomorrow": []}
    counts = Counter(row["category"] for row in rows)
    categories = [category for category, _ in counts.most_common(3)]
    return {
        "implications": [OUTLOOK_TEXT[category][0] for category in categories if category in OUTLOOK_TEXT],
        "watch_tomorrow": [OUTLOOK_TEXT[category][1] for category in categories if category in OUTLOOK_TEXT],
    }


def category_options(category_counts: Counter[str]) -> str:
    return "".join(
        f'<option value="{esc(category)}">{esc(category)}</option>'
        for category, _ in category_counts.most_common()
    )


def render_report(
    stories: list[sqlite3.Row],
    sources: list[dict[str, Any]],
    window_hours: int,
    failed_sources: int,
) -> str:
    generated = dt.datetime.now(UTC).replace(microsecond=0)
    category_counts = Counter(row["category"] or "AI Industry" for row in stories)
    source_counts = Counter(row["source"] for row in stories)
    total_sources = sum(1 for source in sources if source.get("enabled", False))
    successful_sources = max(total_sources - failed_sources, 0)
    failure_label = f"{failed_sources} feed{'s' if failed_sources != 1 else ''} unavailable"
    outlook = build_outlook(stories)
    priority = top_stories(stories)

    metrics_html = "".join(
        f'<div class="metric-pill"><span>{esc(label)}</span><strong>{esc(value)}</strong></div>'
        for label, value in (
            ("Generated (UTC)", generated.strftime("%Y-%m-%d %H:%M")),
            ("Sources", str(total_sources)),
            ("Stories · last 24h", str(len(stories))),
            ("Source status", "All responding" if not failed_sources else failure_label),
        )
    )
    category_html = "".join(
        f'<span class="category-pill">{esc(category)} <strong>{count}</strong></span>'
        for category, count in category_counts.most_common()
    ) or '<span class="empty">No topics to summarize yet.</span>'

    top_html = "".join(
        f'''<article class="story-card top-story">
          <div class="card-heading"><span class="rank">#{index:02d}</span><span class="category-tag">{esc(row["category"])}</span></div>
          <h3>{esc(row["title"])}</h3>
          <p>{esc(short(row["summary"], 220))}</p>
          <div class="story-meta"><span>{esc(row["source"])}</span><time>{esc((row["published_at"] or "").replace("T", " ").replace("Z", " UTC"))}</time></div>
          <a href="{esc(safe_http_url(row["url"]))}" target="_blank" rel="noopener noreferrer">Read source</a>
        </article>'''
        for index, row in enumerate(priority, start=1)
    ) or '<p class="empty">No AI stories are available in this 24-hour window.</p>'

    implication_html = "".join(f"<li>{esc(text)}</li>" for text in outlook["implications"])
    watch_html = "".join(f"<li>{esc(text)}</li>" for text in outlook["watch_tomorrow"])
    if not stories:
        implication_html = '<li>No editorial outlook is available because no stories were collected in this window.</li>'
        watch_html = '<li>Check source health and return after a successful collection.</li>'

    feed_items: list[dict[str, Any]] = []
    feed_cards: list[str] = []
    for row in stories:
        story = {
            "id": row["id"],
            "title": row["title"],
            "summary": short(row["summary"], 400),
            "source": row["source"],
            "date": row["published_at"] or "",
            "url": safe_http_url(row["url"]),
            "category": row["category"] or "AI Industry",
            "priority": priority_score(row),
        }
        feed_items.append(story)
        source_link = (
            f'<a href="{esc(story["url"])}" target="_blank" rel="noopener noreferrer">Read source</a>'
            if story["url"] else '<span class="empty">Source link unavailable</span>'
        )
        implication = OUTLOOK_TEXT.get(story["category"], ("", ""))[0]
        feed_cards.append(
            f'''<article class="story-card news-card" data-id="{esc(story["id"])}"
              data-category="{esc(story["category"])}" data-priority="{story["priority"]}"
              data-title="{esc(story["title"])}" data-source="{esc(story["source"])}" data-date="{esc(story["date"])}">
              <div class="card-heading"><span class="category-tag">{esc(story["category"])}</span><span class="priority-label">Signal {story["priority"]}</span></div>
              <h3>{esc(story["title"])}</h3>
              <div class="story-meta"><span>{esc(story["source"])}</span><time>{esc(story["date"].replace("T", " ").replace("Z", " UTC"))}</time></div>
              <p>{esc(story["summary"])}</p>
              <div class="card-actions">
                <button type="button" class="details-button" aria-expanded="false">Why it matters</button>
                <button type="button" class="bookmark-button" aria-pressed="false">☆ Bookmark</button>
                <button type="button" class="read-button" aria-pressed="false">Mark read</button>
                {source_link}
              </div>
              <p class="details" hidden>{esc(implication)}</p>
            </article>'''
        )

    source_items: list[str] = []
    for source in sources:
        if not source.get("enabled", False):
            continue
        name = source.get("name", "Unnamed source")
        url = safe_http_url(source.get("url"))
        count = source_counts.get(name, 0)
        link = (
            f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(url)}</a>'
            if url else '<span class="empty">Feed URL unavailable</span>'
        )
        source_items.append(
            f'<li><div><strong>{esc(name)}</strong><span>{count} stories in this window</span></div>{link}</li>'
        )
    sources_html = "".join(source_items) or '<li class="empty">No AI feeds are configured.</li>'
    categories = category_options(category_counts)
    feed_json = json.dumps(feed_items, ensure_ascii=False)
    feed_json = feed_json.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>AI News Brief</title>
<meta name="description" content="A source-linked daily briefing on AI models, companies, funding, applications, and policy.">
<style>
:root {{ color-scheme:light dark; --bg:#f4f7fb; --surface:#fff; --surface-alt:#f8fafc; --text:#122033; --muted:#64748b; --line:#dce4ef; --blue:#3269d6; --blue-dark:#204da8; --green:#087f5b; --shadow:0 12px 32px rgba(17,38,72,.08); --radius:16px; font-family:Inter,ui-sans-serif,system-ui,sans-serif; }}
:root[data-theme="dark"] {{ --bg:#0e1726; --surface:#162235; --surface-alt:#101b2c; --text:#e5edf8; --muted:#a1aec2; --line:#2c3b50; --blue:#83adff; --blue-dark:#a8c5ff; --green:#54d1a0; --shadow:0 12px 32px rgba(0,0,0,.24); }}
* {{ box-sizing:border-box }} body {{ margin:0; color:var(--text); background:linear-gradient(180deg,var(--surface-alt),var(--bg) 260px); line-height:1.55 }}
a {{ color:var(--blue-dark); text-decoration:none }} a:hover {{ text-decoration:underline }} button,input,select {{ font:inherit }} [hidden] {{ display:none!important }}
.topbar {{ position:sticky;top:0;z-index:5;background:rgba(15,27,45,.94);backdrop-filter:blur(12px);color:#fff;border-bottom:1px solid rgba(255,255,255,.1) }}
.topbar-inner {{ max-width:1240px;min-height:66px;margin:auto;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap }}
.brand {{ display:flex;align-items:center;gap:12px }} .brand-mark {{ width:34px;height:34px;border-radius:11px;background:linear-gradient(135deg,#4d7ff0,#50c8cb);display:grid;place-items:center;color:#fff;font-weight:800 }}
.brand-mark::after {{ content:"AI";font-size:.77rem;letter-spacing:-.04em }} .brand-copy strong {{ display:block;font-size:.8rem;letter-spacing:.1em;text-transform:uppercase }} .brand-copy span {{ color:#b5c3d6;font-size:.7rem }}
.nav {{ display:flex;gap:16px;flex-wrap:wrap }} .nav a {{ color:#d5e0ee;font-size:.75rem }}
.theme-toggle,.button {{ color:#fff;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.2);border-radius:999px;padding:7px 12px;cursor:pointer;font-size:.76rem }}
.page {{ max-width:1240px;margin:auto;padding:26px 24px 48px }}
.hero,.panel {{ background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow) }}
.hero {{ padding:26px }} .hero-top {{ display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap }}
.overline {{ color:var(--blue);font-size:.7rem;font-weight:800;letter-spacing:.13em;text-transform:uppercase;margin:0 0 7px }}
.window-tag,.category-tag,.priority-label {{ display:inline-flex;align-items:center;padding:4px 9px;border-radius:999px;background:var(--surface-alt);border:1px solid var(--line);color:var(--muted);font-size:.7rem;font-weight:700 }}
.hero-grid {{ display:grid;grid-template-columns:1.3fr 1fr;gap:28px;align-items:center }}
h1,h2,h3,p {{ margin-top:0 }} h1 {{ font-size:clamp(2rem,4vw,3rem);line-height:1.08;letter-spacing:-.055em;margin-bottom:12px }}
.hero-copy p {{ color:var(--muted);max-width:680px;margin-bottom:0 }} .metrics {{ display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px }}
.metric-pill {{ padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface-alt) }} .metric-pill span {{ display:block;color:var(--muted);font-size:.66rem;text-transform:uppercase;letter-spacing:.08em }} .metric-pill strong {{ display:block;margin-top:3px;font-size:.92rem }}
.panel {{ padding:22px;margin-top:18px }} .panel h2 {{ font-size:1.3rem;letter-spacing:-.03em;margin-bottom:14px }}
.topic-list {{ display:flex;flex-wrap:wrap;gap:8px }} .category-pill {{ display:inline-flex;gap:8px;align-items:center;border:1px solid var(--line);border-radius:999px;background:var(--surface-alt);padding:7px 11px;font-size:.76rem;color:var(--muted) }} .category-pill strong {{ color:var(--text) }}
.story-grid {{ display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px }} .story-card {{ min-width:0;background:var(--surface-alt);border:1px solid var(--line);border-radius:14px;padding:16px }}
.top-story {{ border-left:4px solid var(--blue) }} .card-heading {{ display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap }} .rank {{ color:var(--blue);font-weight:850;font-size:.78rem;letter-spacing:.05em }}
.story-card h3 {{ font-size:1rem;line-height:1.4;margin:12px 0 7px }} .story-card p {{ color:var(--muted);font-size:.85rem;margin-bottom:10px }}
.story-meta {{ display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;color:var(--muted);font-size:.7rem;margin:10px 0 }}
.story-card>a,.card-actions>a {{ font-size:.75rem;font-weight:700 }} .card-actions {{ display:flex;align-items:center;gap:8px;flex-wrap:wrap;border-top:1px solid var(--line);padding-top:10px;margin-top:10px }}
.card-actions button {{ border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:999px;padding:6px 9px;cursor:pointer;font-size:.7rem }}
.bookmark-button.is-active {{ color:#9a5c00;border-color:#dfa836 }} .read-button.is-read {{ color:var(--green);border-color:var(--green) }} .news-card.is-read {{ opacity:.72 }}
.details {{ margin:10px 0 0!important;padding-top:10px;border-top:1px solid var(--line) }} .outlook-grid {{ display:grid;grid-template-columns:1fr 1fr;gap:16px }}
.outlook-card {{ border:1px solid var(--line);border-radius:14px;padding:18px;background:var(--surface-alt) }} .outlook-card h3 {{ font-size:.95rem;margin-bottom:10px }}
.outlook-card ul {{ margin:0;padding-left:20px;color:var(--muted);font-size:.85rem }} .outlook-card li+li {{ margin-top:8px }}
.outlook-note {{ color:var(--muted);font-size:.72rem;margin:14px 0 0 }}
.controls {{ display:flex;align-items:end;gap:12px;flex-wrap:wrap }} .field {{ flex:1;min-width:170px;display:grid;gap:5px }} .field:first-child {{ flex:2 1 300px }}
.field label {{ color:var(--muted);font-size:.68rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase }}
.field input,.field select {{ width:100%;padding:9px 11px;border:1px solid var(--line);border-radius:10px;background:var(--surface);color:var(--text) }}
.feed-heading {{ display:flex;justify-content:space-between;gap:12px;align-items:end;flex-wrap:wrap;margin-bottom:14px }} .feed-heading h2 {{ margin-bottom:0 }} .feed-heading span {{ color:var(--muted);font-size:.76rem }}
.source-list {{ list-style:none;padding:0;margin:0;display:grid;gap:8px }} .source-list li {{ display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:12px;border:1px solid var(--line);border-radius:11px;background:var(--surface-alt) }} .source-list li div {{ display:grid }} .source-list span {{ color:var(--muted);font-size:.72rem }}
.empty {{ color:var(--muted);font-size:.84rem;padding:8px 0 }} .export-actions {{ display:flex;gap:8px;margin-top:14px;flex-wrap:wrap }} .export-actions button {{ border:1px solid var(--line);background:var(--surface-alt);color:var(--text);border-radius:999px;padding:7px 10px;cursor:pointer;font-size:.73rem }}
.footer {{ border-top:1px solid var(--line);padding:18px 24px 26px;color:var(--muted);font-size:.73rem;text-align:center }} .footer strong {{ color:var(--text) }}
@media(max-width:850px) {{ .hero-grid,.outlook-grid {{ grid-template-columns:1fr }} .story-grid {{ grid-template-columns:1fr }} }}
@media(max-width:600px) {{ .page {{ padding:16px 14px 34px }} .hero,.panel {{ padding:17px }} .topbar-inner {{ padding:10px 14px }} .nav {{ gap:10px }} .metrics {{ grid-template-columns:1fr 1fr }} }}
</style>
</head>
<body>
<header class="topbar"><div class="topbar-inner">
  <div class="brand"><div class="brand-mark" aria-hidden="true"></div><div class="brand-copy"><strong>AI Industry Brief</strong><span>Research · business · policy</span></div></div>
  <nav class="nav" aria-label="Primary navigation"><a href="#top-ten">Top 10</a><a href="#outlook">Outlook</a><a href="#feed">All stories</a><a href="#sources">Sources</a></nav>
  <button type="button" class="theme-toggle" data-theme-toggle>Dark mode</button>
</div></header>
<main class="page">
  <section class="hero" id="summary">
    <div class="hero-top"><p class="overline">Daily AI briefing</p><span class="window-tag">Rolling {window_hours}-hour window</span></div>
    <div class="hero-grid">
      <div class="hero-copy"><h1>AI News Brief</h1><p>A source-linked view of new models, research breakthroughs, company moves, startup funding, applications, and policy developments.</p></div>
      <div class="metrics">{metrics_html}</div>
    </div>
  </section>
  <section class="panel" id="coverage"><p class="overline">Coverage</p><h2>Stories by topic</h2><div class="topic-list">{category_html}</div></section>
  <section class="panel" id="top-ten"><p class="overline">Prioritized developments</p><h2>Top 10 AI stories</h2><div class="story-grid">{top_html}</div></section>
  <section class="panel" id="outlook"><p class="overline">Editorial synthesis</p><h2>What these developments may mean</h2>
    <div class="outlook-grid">
      <div class="outlook-card"><h3>Implications to consider</h3><ul>{implication_html}</ul></div>
      <div class="outlook-card"><h3>Editorial outlook: What to watch tomorrow</h3><ul>{watch_html}</ul></div>
    </div>
    <p class="outlook-note">Based on topics in the collected stories. This is a rule-based editorial outlook, not a forecast or an attributed analyst view.</p>
  </section>
  <section class="panel"><div class="controls">
    <div class="field"><label for="searchInput">Search stories</label><input id="searchInput" type="search" placeholder="Search headlines, sources, or topics"></div>
    <div class="field"><label for="categoryFilter">Topic</label><select id="categoryFilter"><option value="">All topics</option>{categories}</select></div>
    <div class="field"><label for="sortSelect">Sort</label><select id="sortSelect"><option value="date">Newest first</option><option value="priority">Topical priority</option></select></div>
  </div></section>
  <section class="panel" id="feed"><div class="feed-heading"><div><p class="overline">Source-linked coverage</p><h2>All AI stories</h2></div><span id="resultCount">{len(stories)} stories shown</span></div>
    <div class="story-grid" id="newsGrid">{''.join(feed_cards) or '<p class="empty">No AI stories are available in this 24-hour window.</p>'}</div>
    <div class="export-actions"><button type="button" id="exportCsv">Export visible CSV</button><button type="button" id="exportJson">Export visible JSON</button></div>
  </section>
  <section class="panel" id="sources"><p class="overline">Source directory</p><h2>Configured feeds</h2><p class="empty">{successful_sources} of {total_sources} configured sources responded in the latest run{f"; {failure_label}" if failed_sources else ""}.</p><ul class="source-list">{sources_html}</ul></section>
</main>
<footer class="footer"><strong>AI Industry Brief</strong><br>Open the linked original source to verify details. Outlook text is a local rule-based synthesis of feed topics.</footer>
<script>
const FEED = {feed_json};
const root = document.documentElement;
const toggle = document.querySelector('[data-theme-toggle]');
let savedTheme = '';
try {{ savedTheme = localStorage.getItem('ai-news-theme') || ''; }} catch {{}}
const applyTheme = theme => {{ root.setAttribute('data-theme', theme); toggle.textContent = theme === 'dark' ? 'Light mode' : 'Dark mode'; }};
applyTheme(savedTheme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
toggle.addEventListener('click', () => {{
  const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  try {{ localStorage.setItem('ai-news-theme', next); }} catch {{}}
}});
const cards = Array.from(document.querySelectorAll('.news-card'));
const search = document.getElementById('searchInput');
const category = document.getElementById('categoryFilter');
const sort = document.getElementById('sortSelect');
const grid = document.getElementById('newsGrid');
const resultCount = document.getElementById('resultCount');
function applyFilters() {{
  const query = search.value.trim().toLowerCase();
  const selectedCategory = category.value;
  const visible = cards.filter(card => {{
    const text = `${{card.dataset.title}} ${{card.dataset.source}} ${{card.dataset.category}} ${{card.textContent}}`.toLowerCase();
    return (!query || text.includes(query)) && (!selectedCategory || card.dataset.category === selectedCategory);
  }});
  visible.sort((a, b) => sort.value === 'priority'
    ? Number(b.dataset.priority) - Number(a.dataset.priority) || Date.parse(b.dataset.date) - Date.parse(a.dataset.date)
    : Date.parse(b.dataset.date) - Date.parse(a.dataset.date));
  cards.forEach(card => {{ card.hidden = !visible.includes(card); }});
  visible.forEach(card => grid.appendChild(card));
  resultCount.textContent = `${{visible.length}} stor${{visible.length === 1 ? 'y' : 'ies'}} shown`;
}}
search.addEventListener('input', applyFilters);
category.addEventListener('change', applyFilters);
sort.addEventListener('change', applyFilters);
function readStorage(key) {{
  try {{ return new Set(JSON.parse(localStorage.getItem(key) || '[]')); }} catch {{ return new Set(); }}
}}
function writeStorage(key, value) {{
  try {{ localStorage.setItem(key, JSON.stringify([...value])); }} catch {{}}
}}
const bookmarks = readStorage('ai-news-bookmarks');
const readStories = readStorage('ai-news-read');
cards.forEach(card => {{
  const id = card.dataset.id;
  const bookmark = card.querySelector('.bookmark-button');
  const read = card.querySelector('.read-button');
  const update = () => {{
    bookmark.classList.toggle('is-active', bookmarks.has(id));
    bookmark.textContent = bookmarks.has(id) ? '★ Bookmarked' : '☆ Bookmark';
    bookmark.setAttribute('aria-pressed', String(bookmarks.has(id)));
    read.classList.toggle('is-read', readStories.has(id));
    card.classList.toggle('is-read', readStories.has(id));
    read.textContent = readStories.has(id) ? 'Read' : 'Mark read';
    read.setAttribute('aria-pressed', String(readStories.has(id)));
  }};
  bookmark.addEventListener('click', () => {{
    bookmarks.has(id) ? bookmarks.delete(id) : bookmarks.add(id);
    writeStorage('ai-news-bookmarks', bookmarks);
    update();
  }});
  read.addEventListener('click', () => {{
    readStories.has(id) ? readStories.delete(id) : readStories.add(id);
    writeStorage('ai-news-read', readStories);
    update();
  }});
  update();
}});
document.querySelectorAll('.details-button').forEach(button => button.addEventListener('click', () => {{
  const details = button.closest('.news-card').querySelector('.details');
  const expanded = button.getAttribute('aria-expanded') === 'true';
  button.setAttribute('aria-expanded', String(!expanded));
  details.hidden = expanded;
  button.textContent = expanded ? 'Why it matters' : 'Hide note';
}}));
const download = (name, content, type) => {{
  const url = URL.createObjectURL(new Blob([content], {{type}}));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}};
const visibleFeed = () => FEED.filter(item => {{
  const card = cards.find(candidate => candidate.dataset.id === item.id);
  return card && !card.hidden;
}});
document.getElementById('exportJson').addEventListener('click', () =>
  download('ai-news-brief.json', JSON.stringify(visibleFeed(), null, 2), 'application/json'));
document.getElementById('exportCsv').addEventListener('click', () => {{
  const rows = visibleFeed(), keys = ['title', 'category', 'source', 'date', 'url'];
  const csv = [keys.join(','), ...rows.map(row =>
    keys.map(key => `"${{String(row[key] ?? '').replaceAll('"', '""')}}"`).join(',')
  )].join('\\n');
  download('ai-news-brief.csv', csv, 'text/csv');
}});
applyFilters();
</script>
</body>
</html>'''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--run-id", default="")
    args = parser.parse_args()
    root = args.root.resolve()
    config_path = root / "config" / "sources.json"
    db_path = root / "data" / "intelligence.db"
    report_path = root / "reports" / "index.html"
    try:
        source_config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        parser.error(f"cannot read source configuration {config_path}: {error}")
    window_hours = int(source_config.get("window_hours", 24))
    if window_hours <= 0:
        parser.error("window_hours must be greater than zero")
    cutoff = (dt.datetime.now(UTC) - dt.timedelta(hours=window_hours)).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        stories = normalized_stories(db_rows(
            conn,
            "SELECT * FROM items WHERE kind = 'news' AND published_at >= ? ORDER BY published_at DESC",
            (cutoff,),
        ))
        latest_run = db_rows(conn, "SELECT source_failures FROM runs ORDER BY completed_at DESC LIMIT 1")
        failed_sources = latest_run[0]["source_failures"] if latest_run else 0
    finally:
        conn.close()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    html_doc = render_report(
        stories,
        source_config.get("rss", []),
        window_hours,
        failed_sources,
    )
    report_path.write_text(html_doc, encoding="utf-8")
    if args.run_id:
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("UPDATE runs SET report_path = ? WHERE run_id = ?", (str(report_path), args.run_id))
            conn.commit()
        finally:
            conn.close()
    print(report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
