# AI News Brief

A local-first, source-linked briefing that tracks important developments across
the AI industry. It collects public RSS and Atom feeds, stores normalized
stories in SQLite, and generates a standalone HTML dashboard. It does not use a
hosted language model or require API credentials.

## What it covers

- The ten highest-priority stories from the reporting window.
- Models, research, and technical breakthroughs.
- Major AI company launches and partnerships.
- Startups, fundraising, and investment.
- Regulation, safety policy, and geopolitics.
- Evidence-based implications and topics to watch next.
- Source collection health, search, filters, bookmarks, read state, and exports.

The outlook is rule-based editorial context, not a forecast or an attributed
analyst opinion. Stories link to their original publishers.

## How it works

```text
Public RSS/Atom feeds -> Bash and curl -> Python normalization -> SQLite
                                                           -> standalone HTML
```

Enabled feeds and collection settings are in `config/sources.json`. Sources
are processed independently, so one unavailable feed does not prevent the
others from being stored. The default report window is 24 hours; older database
records are retained. Historical cybersecurity records, if present, remain in
SQLite but are excluded from the AI news report.

## Requirements

- Linux, Bash, `curl`, `flock`, and Python 3.10 or newer.
- `defusedxml` (listed in `requirements.txt`) for safe RSS/Atom parsing.
- Optional: `jq` for reading configuration; Python is used as a fallback.

## Install

From the project directory:

```bash
./install.sh
```

The installer checks dependencies and feed connectivity, installs an hourly
cron entry, then performs an initial collection and report generation. The
cron job is user-level; review it with `crontab -l` and remove it with
`crontab -e` if you no longer want scheduled runs.

Open the generated dashboard:

```bash
xdg-open reports/index.html
```

## Run manually

```bash
./scripts/main.sh
```

This collects feeds, processes stories, updates the local database, generates
`reports/index.html`, and invokes `scripts/publish.sh`. The publisher copies
the report to the repository-root `index.html`, commits only that file, and
pushes to `origin/main` when configured. Do not run `main.sh` if you do not
intend to publish; use the local steps below instead.

To collect and generate a local report without invoking the publisher:

```bash
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
./scripts/collect_sources.sh "$RUN_ID"
python3 scripts/process_data.py --root . --run-id "$RUN_ID"
python3 scripts/generate_report.py --root . --run-id "$RUN_ID"
```

To generate a report from already-collected database contents:

```bash
python3 scripts/generate_report.py --root .
```

The generated report is `reports/index.html`. Collection outcomes are written
under `data/status/`; execution logs are written under `logs/`.

## Sources and configuration

Edit `config/sources.json` to enable or disable feeds and configure endpoints,
timeouts, and the reporting window. The project makes requests only to the
configured public feed URLs. No API credentials are required.

Each feed has an independent status record. Review
`data/status/status-<run-id>.jsonl` when investigating collection failures.

## Validation

```bash
bash -n scripts/*.sh install.sh
python3 -m py_compile scripts/*.py
python3 -m unittest discover -s tests -v
```

## Data and publishing

The SQLite database and raw feed responses are local operational data. Keep
them out of public commits. The publisher is deliberately limited to
`index.html`; it does not stage the database, raw responses, status records,
logs, or configuration.

The dashboard is informational. Confirm claims with the linked original
sources, particularly for funding, policy, and model capability reports.
# AI-News
