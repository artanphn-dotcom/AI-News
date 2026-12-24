#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="$ROOT_DIR/config/sources.json"
RAW_DIR="$ROOT_DIR/data/raw"
STATUS_DIR="$ROOT_DIR/data/status"
FETCH="$ROOT_DIR/scripts/fetch.sh"
RUN_ID="${1:-$(date -u +%Y%m%dT%H%M%SZ)}"
RUN_DIR="$RAW_DIR/$RUN_ID"
mkdir -p "$RUN_DIR" "$STATUS_DIR"

printf 'run_id=%s\nstarted_at=%s\n' "$RUN_ID" "$(date -u +%FT%TZ)" > "$STATUS_DIR/collection-$RUN_ID.env"

record_status() {
  local source_id="$1" source_name="$2" status="$3" detail="${4:-}" file="${5:-}"
  python3 - "$STATUS_DIR/status-$RUN_ID.jsonl" "$source_id" "$source_name" "$status" "$detail" "$file" <<'PY'
import json, sys
out, source_id, name, status, detail, path = sys.argv[1:]
with open(out, 'a', encoding='utf-8') as f:
    f.write(json.dumps({
        'source_id': source_id, 'source_name': name, 'status': status,
        'detail': detail, 'path': path,
        'collected_at': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
    }, ensure_ascii=False) + '\n')
PY
}

collect_one() {
  local id="$1" name="$2" type="$3" url="$4" timeout="$5" retries="$6"
  local safe_id file
  safe_id="$(printf '%s' "$id" | tr -c 'A-Za-z0-9._-' '_')"
  file="$RUN_DIR/$safe_id.data"
  if "$FETCH" "$url" "$file" "$timeout" "$retries"; then
    record_status "$id" "$name" "ok" "" "$file"
    printf 'OK   %s\n' "$name"
  else
    record_status "$id" "$name" "failed" "request failed after retries" ""
    printf 'FAIL %s\n' "$name" >&2
  fi
}

emit_source_rows() {
  # Parse config/sources.json to emit rows of [source_id, source_name, type, url, timeout, retries].
  # Prefers jq for speed (available on most Linux systems); falls back to Python if jq is missing.
  # This ensures the collector is portable across systems without jq pre-installed.
  if command -v jq >/dev/null 2>&1; then
    jq -r '(.rss // [])[] | select(.enabled == true) | [(.name | ascii_downcase | gsub("[^a-z0-9]+"; "_")), .name, .type, .url, (.timeout // 30), (.retries // 3)] | @tsv' "$CONFIG"
    jq -r 'to_entries[] | select(.key != "rss" and (.value | objects | .enabled == true)) | [.key, .value.name, .value.type, .value.url, (.value.timeout // 30), (.value.retries // 3)] | @tsv' "$CONFIG"
  else
    python3 - "$CONFIG" <<'PY'
import json, re, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
for entry in data.get("rss", []):
    if not entry.get("enabled", False):
        continue
    print("\t".join([slug(entry["name"]), entry["name"], entry.get("type", "rss"), entry["url"], str(entry.get("timeout", 30)), str(entry.get("retries", 3))]))
for key, value in data.items():
    if key == "rss" or not isinstance(value, dict) or not value.get("enabled", False):
        continue
    print("\t".join([key, value.get("name", key), value.get("type", key), value["url"], str(value.get("timeout", 30)), str(value.get("retries", 3))]))
PY
  fi
}

while IFS=$'\t' read -r id name type url timeout retries; do
  [[ -n "$id" ]] || continue
  collect_one "$id" "$name" "$type" "$url" "$timeout" "$retries" || true
done < <(emit_source_rows)
printf 'finished_at=%s\n' "$(date -u +%FT%TZ)" >> "$STATUS_DIR/collection-$RUN_ID.env"
printf '%s\n' "$RUN_ID"
