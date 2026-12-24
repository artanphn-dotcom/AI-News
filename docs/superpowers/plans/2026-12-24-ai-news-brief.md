# AI News Brief Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the cybersecurity briefing with a source-linked, RSS-first AI industry briefing.

**Architecture:** Keep the existing Bash/curl collection, Python normalization, SQLite history, and generated standalone HTML. Store new feed stories under a distinct `news` kind, classify and rank them with local rules, and query only those stories in the redesigned report.

**Tech Stack:** Bash, Python 3, SQLite, `defusedxml`, HTML/CSS/JavaScript, standard-library `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-24-ai-news-brief-design.md`

## Global Constraints

- “No hosted AI/LLM API, API credentials, recurring inference cost, or generated content presented as reporting.”
- “Keep pre-existing cyber records in SQLite, but exclude them from the AI briefing and its filters/exports; do not delete historical data.”
- “Continue hourly collection and publishing with a rolling last-24-hours report, matching the current operating model rather than introducing a separate daily snapshot.”
- “Curate sources and filter obvious unrelated or promotional noise locally; include AI-related policy and safety stories, but not general cybersecurity coverage.”
- Keep the dashboard self-contained and preserve existing source-failure isolation, report escaping, search, filters, bookmarks, read state, exports, and publishing safeguards.
- Add no Python runtime dependency.

## Review Focus

- Mixed feeds can include generic cybersecurity or unrelated technology stories — test that only AI-relevant stories are accepted.
- RSS entries can have missing titles/dates or malformed XML — test that they are skipped or isolated without stopping other sources.
- Duplicate headlines across feeds can crowd out the top ten — test stable deduplication before ranking.
- Existing `incident`, `cve`, and `kev` rows must remain stored but never appear in the new report — test with legacy rows in the report fixture.
- A run can have no stories or failed sources — test explicit empty-state and source-health output without fabricated implications or outlook.

---

### Task 1: Configure AI sources and normalize AI stories

**Files:**
- Modify: `config/sources.json`
- Modify: `scripts/collect_sources.sh`
- Modify: `scripts/process_data.py`
- Create: `tests/test_process_data.py`

**Interfaces:**
- Consumes: Existing source config, raw-feed directory, SQLite `items` and `source_state` tables.
- Produces: `classify_news(title: str, summary: str) -> str | None`, where the return is one of `Models & Research`, `AI Companies`, `Startups & Funding`, `Policy & Geopolitics`, `Applications & Industry`, or `None` for unrelated/promotional content. `rss_items(path: Path, source: str, cutoff: dt.datetime) -> list[dict[str, Any]]` stores accepted items as kind `news`.

- [ ] **Step 1: Write focused failing normalization tests**

Add `unittest` cases for each AI category, rejection of an unrelated cyber headline and promotional noise, valid RSS producing `kind == "news"`, missing title/date and malformed XML being skipped without preventing a second valid feed from processing, and duplicate normalized titles sharing a dedupe key.

- [ ] **Step 2: Run the tests and verify the expected failures**

Run: `python3 -m unittest discover -s tests -p test_process_data.py -v`
Expected: FAIL because AI categories and `news` normalization are not implemented.

- [ ] **Step 3: Replace cyber source configuration and normalization**

Configure a balanced set of working public AI-news, primary research/company, startup/funding, and policy/geopolitics RSS/Atom feeds. Verify each endpoint responds and has parseable RSS/Atom before enabling it. Set both collection and dashboard reporting windows to 24 hours. Remove NVD/CISA entries and NVD-specific collection logic. In `process_data.py`, replace the cyber taxonomy and security/status allowlist with the exact categories above, reject unrelated and obvious promotional stories, stop extracting CVE/CVSS signals, and store accepted RSS items as `news`. Preserve the existing schema, deduplication/upsert behavior, source status tracking, and all old rows.

- [ ] **Step 4: Run normalization tests and shell syntax checks**

Run: `python3 -m unittest discover -s tests -p test_process_data.py -v`
Expected: PASS for all category, relevance, malformed-entry, and deduplication cases.

Run: `bash -n scripts/collect_sources.sh`
Expected: exit code 0.

### Task 2: Generate the AI briefing, top ten, and grounded outlook

**Files:**
- Modify: `scripts/generate_report.py`
- Modify: `index.html`
- Modify: `examples/dashboard.html`
- Create: `tests/test_generate_report.py`

**Interfaces:**
- Consumes: SQLite rows where `kind = 'news'`; AI category labels from Task 1.
- Produces: `top_stories(rows: list[sqlite3.Row], limit: int = 10) -> list[sqlite3.Row]`, sorted by transparent topical-importance signals and then publication time; `build_outlook(rows: list[sqlite3.Row]) -> dict[str, list[str]]` with `implications` and `watch_tomorrow` entries derived only from observed categories and story text.

- [ ] **Step 1: Write focused report tests**

Test that the report shows no more than ten ranked stories, an older model-launch story ranks ahead of a newer generic AI roundup, the implications and tomorrow-watch sections use observed categories, legacy cyber rows are excluded, HTML in an untrusted title is escaped, and empty input or failed sources produces an explicit state with no invented outlook.

- [ ] **Step 2: Run report tests and verify the expected failures**

Run: `python3 -m unittest discover -s tests -p test_generate_report.py -v`
Expected: FAIL because the report still queries cyber kinds and renders severity/vulnerability sections.

- [ ] **Step 3: Replace cyber report logic with an AI briefing**

Query only `kind = 'news'` in the configured rolling 24-hour window. Remove CVE/KEV tables, severity metrics/filters, threat explanations, and security checklist/actions. Render an AI news identity, category coverage, a top-ten section, the full searchable feed, source health, “What these developments may mean,” and “What to watch tomorrow.” Keep interpretations as clearly labeled editorial synthesis based only on collected stories; never present them as predictions, analyst quotations, or additional reporting. Preserve existing HTML escaping and dashboard interactions, and sort/filter by date, category, and topical importance rather than cyber severity.

- [ ] **Step 4: Run focused report tests**

Run: `python3 -m unittest discover -s tests -p test_generate_report.py -v`
Expected: PASS, including a fixture containing both old cyber records and current AI stories.

- [ ] **Step 5: Generate and verify the public and example dashboards**

Generate tests from a temporary SQLite fixture containing representative AI categories and a legacy cyber row; never copy fixture headlines into public pages. Update root `index.html` from a real successful collection/report run without invoking the publisher, or use the explicit empty-state report if sources are unavailable. Update `examples/dashboard.html` to use the AI template without fabricated headlines. Confirm neither page contains old cyber headlines or sections and both preserve safe escaping.

### Task 3: Rebrand documentation and collection metadata

**Files:**
- Modify: `README.md`
- Modify: `scripts/fetch.sh`
- Modify: `scripts/publish.sh`
- Modify: `install.sh`

- [ ] **Step 1: Update user-facing project documentation**

Rewrite the README overview, feature list, architecture labels, source configuration, dashboard sections, usage descriptions, troubleshooting, goals, and disclaimer for the AI briefing. Explain the rolling 24-hour report, supported RSS/Atom sources, editorial-outlook limitation, and that reported material should be verified at its linked source. Remove obsolete NVD/CISA setup and cyber-specific operational claims.

- [ ] **Step 2: Update runtime branding without weakening safeguards**

Change the fetch user-agent and published commit/log wording to AI news. Keep the installer idempotent: remove both the legacy cron entry pattern and an existing entry for the current project path before installing the hourly job. Do not change lock, retry, retention, HTML-safety, or publish-only-`index.html` behavior.

- [ ] **Step 3: Run project-level checks**

Run: `bash -n scripts/*.sh install.sh`
Expected: exit code 0.

Run: `python3 -m py_compile scripts/*.py`
Expected: exit code 0.

Run: `python3 -m unittest discover -s tests -v`
Expected: all focused tests pass.

Search user-facing project files for obsolete cyber-only dashboard labels and NVD/CISA setup instructions; verify any remaining security references concern generic safe handling of external feed content only.

---
