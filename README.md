# Cyber Threat Intelligence Dashboard

A defensive, local-first threat intelligence collector that runs hourly, keeps historical records in SQLite, correlates NIST NVD CVEs with the CISA Known Exploited Vulnerabilities catalog, ingests trusted publisher RSS feeds, and produces a self-contained SOC-style HTML brief.

## What it does

- Collects NVD CVEs, CISA KEV, and configured cybersecurity RSS feeds.
- Keeps only the last 24 hours in the report while retaining historical records.
- Normalizes CVE, KEV, incident, and emerging-threat items into SQLite.
- Escapes external content before writing HTML to reduce XSS risk.
- Uses UTC internally and displays collection timestamps in UTC.
- Handles failed sources independently and exposes collection failures in the logs/report.
- Uses curl timeouts, exponential retries, a non-overlapping `flock`, and a lock file.
- Does not execute, download, or store exploit code.

## Requirements

Linux, Bash, Python 3.10+, `curl`, `flock`, and the Python package pinned by `requirements.txt` (`defusedxml`). `jq` is optional; the collector falls back to `python3` to read `config/sources.json` when it is absent, and the installer still prefers to install it on Debian/Ubuntu when it can.

## Install

```bash
cd /path/to/cyber-threat-intelligence
./install.sh
```

The installer creates the directory layout, checks the configuration, performs a non-fatal connectivity test, installs an hourly cron entry at minute 0, and runs an initial collection. The current report is written to `reports/latest.html`.

If you do not want the installer to modify your user crontab, skip the final cron section and add this line yourself:

```cron
0 * * * * cd /path/to/cyber-threat-intelligence && /path/to/cyber-threat-intelligence/scripts/main.sh >> /path/to/cyber-threat-intelligence/logs/cron.log 2>&1
```

## Run manually

```bash
./scripts/main.sh
xdg-open reports/latest.html
```

For a collection without report generation:

```bash
./scripts/collect_sources.sh
```

## Configuration

Edit `config/sources.json` to enable or disable feeds, change timeouts, or add an RSS/Atom endpoint. Source URLs are public endpoints only. No API credentials are stored in the repository. The NVD endpoint may be supplemented with an API key through a future deployment-specific wrapper if rate limits require it; do not commit keys.

Each source is isolated. A failed endpoint is recorded in `data/status/status-<run-id>.jsonl`, and the rest of the report still renders.

## Data layout

- `data/intelligence.db`: normalized historical SQLite database.
- `data/raw/<run-id>/`: raw source responses for audit/debugging. Treat these files as untrusted input.
- `data/status/`: source-level collection status.
- `reports/latest.html`: current detailed intelligence brief with search, filters, expandable stories, and source directory.
- `logs/execution.log`: hourly execution log.

Raw data can grow over time. Apply your retention policy outside the collector, after reviewing the operational need to retain raw evidence. The SQLite history is not deleted by the reporting window.

## Troubleshooting

### A source is unavailable

Check `logs/execution.log` and the matching status JSONL file. The report displays the number of failed sources. Try the endpoint with a normal browser or `curl` using the same public URL, then disable or replace the feed if it has permanently moved.

### NVD rate limiting

The collector already has timeouts and exponential retries. If NVD returns rate-limit errors, increase the interval between runs, reduce other NVD callers, or configure an authorized NVD API key through a deployment-specific secret mechanism. Never put the key in `sources.json` or shell history.

### Cron does not run

Run `crontab -l`, check `logs/cron.log`, and confirm the paths in the cron entry are absolute. Run `./scripts/main.sh` interactively first to verify dependencies and network access.

### Python XML parsing error

RSS parsing intentionally requires `defusedxml`, which protects against XML entity expansion and external entity attacks. Install it with `python3 -m pip install --user defusedxml` or your distribution package manager.

## Security notes

This project is intended for defensive monitoring. It only retrieves public data, never runs downloaded content, and never attempts exploitation. External URLs are treated as data and HTML-escaped. The report links to source pages with `noopener`; it does not embed remote scripts or assets. Keep the report behind the access controls appropriate for your environment because the collected intelligence may be operationally sensitive.

## Testing

Basic checks:

```bash
bash -n scripts/*.sh install.sh
python3 -m py_compile scripts/*.py
python3 scripts/process_data.py --help
python3 scripts/generate_report.py --help
```

The first installation run is an integration test of network collection, normalization, SQLite persistence, and report generation. Use `./scripts/main.sh` for subsequent end-to-end runs.
# Cybersecurity-Intelligence-Operations-dashboard
