# AI News Brief Design

## Intent

Repurpose the existing local-first cybersecurity intelligence project into a personal AI industry briefing that helps the user stay informed about important developments.

## Goals

- Replace NVD, CISA KEV, and cybersecurity feeds with RSS/Atom sources covering AI models and research, leading AI companies, startups and investment, applications, and regulation/geopolitics.
- Generate a daily, source-linked AI news briefing with a top-ten story list, topic coverage, an explanation of likely implications, and a “what to watch tomorrow” outlook.
- Keep local SQLite history, deduplication, source-health reporting, and the self-contained HTML dashboard with search, filters, bookmarks, read state, and exports.
- Retheme the report, project documentation, and public dashboard identity around AI news.

## Non-goals and anti-goals

- No hosted AI/LLM API, API credentials, recurring inference cost, or generated content presented as reporting.
- No CVE, CVSS, KEV, patch prioritization, incident response, or personal security checklist functionality.
- No unsupported predictions or claims attributed to unnamed analysts.

## Approaches considered

1. **RSS-first briefing (selected):** Use configured public feeds and transparent local rules to categorize, rank, and synthesize the reporting. This fits the existing architecture, avoids credentials and external inference, and keeps every item traceable to its source.
2. **AI-assisted briefing:** Send collected content to a hosted model for summaries and outlook. This could provide more flexible synthesis but requires provider selection, secret handling, cost controls, and network/error behavior not present in the project.
3. **Plain feed reader:** Replace sources and show headlines only. This is simpler, but does not deliver the requested implications and outlook.

## Design and constraints

- Preserve the Bash/curl → Python → SQLite → HTML pipeline, hourly collection/publishing flow, and safe escaping of untrusted feed content.
- Remove cyber-only source types and processing paths. RSS/Atom is the supported input for the AI briefing; source failures remain isolated and visible.
- Use AI-focused categories, such as models/research, company moves, startups/funding, policy/geopolitics, and applications. Rank a top ten with transparent local heuristics rather than implying human editorial review.
- “What this means for the future” and “What to watch tomorrow” must be concise rule-based synthesis grounded in the collected stories and clearly labeled as editorial outlook, not prediction or analyst quotation.
- Keep the dashboard report window at 24 hours and retain historical records as before. Preserve existing publishing safeguards.
- Choose and document a balanced set of reputable, public AI news and primary-source feeds; avoid adding dependencies or a model service.
- Keep pre-existing cyber records in SQLite, but exclude them from the AI briefing and its filters/exports; do not delete historical data.
- Continue hourly collection and publishing with a rolling last-24-hours report, matching the current operating model rather than introducing a separate daily snapshot.
- Curate sources and filter obvious unrelated or promotional noise locally; include AI-related policy and safety stories, but not general cybersecurity coverage.

## Left to the builder

Select and validate the RSS/Atom endpoints; implement transparent topic/ranking rules and grounded outlook text; migrate existing cyber-only data/report assumptions without deleting historical records; update focused tests and documentation; verify report rendering and publishing boundaries.

## Calls made after design review

- Legacy cybersecurity rows remain stored but are not shown in the new AI dashboard. This avoids destructive migration while keeping the new report focused.
- “Daily” is a rolling 24-hour briefing refreshed by the existing hourly job.
- Source selection and a small set of explicit relevance/noise rules are implementation details; cover AI news, primary research, company announcements, investment, policy, and geopolitics without general cyber or promotional feed noise.
