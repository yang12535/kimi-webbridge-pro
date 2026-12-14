#!/usr/bin/env bash

set -euo pipefail

action=""
session=""
args_json="{}"
args_json_set=false
args_file=""
output_path=""
daemon_url="http://127.0.0.1:10086"
timeout=30
timeout_set=false
dry_run=false
force=false

usage() {
  cat <<'EOF'
Usage: invoke.sh --action ACTION [options]

Options:
  -a, --action ACTION      WebBridge action name
  -s, --session SESSION    Stable task session name
  -j, --args-json JSON     Action arguments as JSON
  -f, --args-file PATH     UTF-8 JSON file containing action arguments; use - for stdin
      --args-stdin         Read UTF-8 JSON action arguments from stdin
  -o, --output PATH        Save the raw response instead of printing it
  -d, --daemon-url URL     Daemon URL (default: http://127.0.0.1:10086)
  -t, --timeout SECONDS    Request timeout (default: 30; navigate: 45)
      --dry-run            Print the request body without sending it
      --force              Allow close_session or finish_browser_work
  -h, --help               Show this help

Use --args-file - or --args-stdin for non-ASCII text or complex JSON without a temporary file.

Core action arguments:
  navigate   url, newTab, optional group_title
  list_browser_tabs  no arguments (prefer tabs.py for scoped output)
  attach_tab  tabId
  find_tab  url, optional active
  find      query
  read_page optional max_chars, start, frame
  wait      text, text_gone, selector or frame; optional timeout_ms
  mark_tab  keep, optional tabId
  finish_browser_work  workId, optional keep_group (requires --force)
  click     selector
  fill      selector, value
  evaluate  code
  upload    selector, files

Read references/protocol.md before using advanced or version-dependent actions.
EOF
}

while (($#)); do
  case "$1" in
    -a|--action)
      action="${2:?missing action}"
      shift 2
      ;;
    -s|--session)
      session="${2:?missing session}"
      shift 2
      ;;
    -j|--args-json)
      args_json="${2:?missing JSON}"
      args_json_set=true
      shift 2
      ;;
    -f|--args-file)
      args_file="${2:?missing file path}"
      shift 2
      ;;
    --args-stdin)
      args_file="-"
      shift
      ;;
    -o|--output)
      output_path="${2:?missing output path}"
      shift 2
      ;;
    -d|--daemon-url)
      daemon_url="${2:?missing daemon URL}"
      shift 2
      ;;
    -t|--timeout)
      timeout="${2:?missing timeout}"
      timeout_set=true
      shift 2
      ;;
    --dry-run)
      dry_run=true
      shift
      ;;
    --force)
      force=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

[[ -n "$action" ]] || { echo "--action is required" >&2; exit 2; }
[[ "$action" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "Invalid action name" >&2; exit 2; }
[[ -z "$session" || "$session" =~ ^[A-Za-z0-9_.-]+$ ]] || {
  echo "Session names may contain letters, digits, dot, underscore, and hyphen." >&2
  exit 2
}
[[ "$timeout" =~ ^[1-9][0-9]*$ ]] || { echo "Timeout must be a positive integer." >&2; exit 2; }
[[ "$daemon_url" =~ ^https?:// ]] || { echo "Daemon URL must start with http:// or https://." >&2; exit 2; }
if [[ "$timeout_set" == false && "$action" == "navigate" ]]; then
  timeout=45
fi
lifecycle=false
if [[ "$action" == mark_tab || "$action" == finish_browser_work ]]; then
  lifecycle=true
  [[ -n "$session" ]] || { echo "Lifecycle actions require --session." >&2; exit 2; }
  if [[ "$action" == finish_browser_work && "$force" != true ]]; then
    echo "Refusing finish_browser_work without --force." >&2
    exit 2
  fi
fi
if [[ "$action" == "close_session" && "$force" != true ]]; then
  echo "Refusing close_session without --force; verify every tab is task-owned." >&2
  exit 2
fi
if [[ "$action" == "close_session" && "$force" == true ]]; then
  echo "Warning: forced close_session can close every tab attached to this session. Run list_tabs first and verify they are task-owned." >&2
fi

if [[ -n "$args_file" && "$args_json_set" == true ]]; then
  echo "Use either --args-json or --args-file, not both." >&2
  exit 2
fi

if [[ -n "$output_path" && -d "$output_path" ]]; then
  echo "Output path must be a file, not a directory: $output_path" >&2
  exit 2
fi

json_python=()
if command -v python3 >/dev/null 2>&1; then
  json_python=(python3)
elif command -v py >/dev/null 2>&1; then
  json_python=(py -3)
elif command -v python >/dev/null 2>&1; then
  json_python=(python)
else
  echo "Python 3 is required to validate action arguments." >&2
  exit 2
fi

raw_args_file="$(mktemp)"
normalized_args_file="$(mktemp)"
request_file="$(mktemp)"
response_file="$(mktemp)"
trap 'rm -f "$raw_args_file" "$normalized_args_file" "$request_file" "$response_file"' EXIT

if [[ -n "$args_file" ]]; then
  if [[ "$args_file" == "-" ]]; then
    if [[ -t 0 ]]; then
      echo "Refusing to wait for JSON on an interactive terminal; pipe input or use a heredoc." >&2
      exit 2
    fi
    cat > "$raw_args_file"
  else
    [[ -f "$args_file" ]] || { echo "Arguments file not found: $args_file" >&2; exit 2; }
    cp -- "$args_file" "$raw_args_file"
  fi
else
  printf '%s' "$args_json" > "$raw_args_file"
fi

if ! "${json_python[@]}" -c '
import json
import sys

def reject_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")

try:
    text = sys.stdin.buffer.read().decode("utf-8-sig")
    if not text.strip():
        print("Arguments JSON is empty.", file=sys.stderr)
        raise SystemExit(2)
    value = json.loads(text, parse_constant=reject_constant)
except (UnicodeError, ValueError) as error:
    print(f"Arguments must be valid UTF-8 JSON: {error}", file=sys.stderr)
    raise SystemExit(2)
if not isinstance(value, dict):
    print("Arguments JSON must be an object.", file=sys.stderr)
    raise SystemExit(2)
if sys.argv[1] == "finish_browser_work":
    work = value.get("workId")
    if not isinstance(work, str) or not work.strip():
        raise SystemExit("finish_browser_work requires a nonempty workId.")
encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
sys.stdout.buffer.write(encoded)
' "$action" < "$raw_args_file" > "$normalized_args_file"; then
  exit 2
fi

# Build the envelope from a UTF-8 args file without depending on jq.
{
  printf '{"action":"%s","args":' "$action"
  cat "$normalized_args_file"
  if [[ -n "$session" ]]; then
    printf ',"session":"%s"' "$session"
  fi
  printf '}'
} > "$request_file"

if [[ "$dry_run" == true ]]; then
  cat "$request_file"
  printf '\n'
  exit 0
fi

if [[ "$lifecycle" == true ]]; then
  curl --fail --silent --show-error --globoff --max-time "$timeout" --url "$daemon_url/status" |
    "${json_python[@]}" -c '
import json, sys
status = json.load(sys.stdin)
cap = (status.get("capabilities") or {}).get("tab_lifecycle")
if type(cap) is not int or cap != 1:
    raise SystemExit("Lifecycle unavailable (requires capabilities.tab_lifecycle=1). Leave tabs open.")
'
fi

curl_args=(
  --silent
  --show-error
  --globoff
  --max-time "$timeout"
  --request POST
  --header "Content-Type: application/json; charset=utf-8"
  --data-binary "@$request_file"
  --url "$daemon_url/command"
)

set +e
http_code="$(curl "${curl_args[@]}" --output "$response_file" --write-out '%{http_code}')"
curl_status=$?
set -e

# Keep binary-capable responses (including partial/error bodies) out of chat.
omit_binary=false
case "$action" in
  screenshot|save_as_pdf|cdp)
    if (( $(wc -c < "$response_file") > 4096 )) ||
       LC_ALL=C grep -Eq '"data"[[:space:]]*:[[:space:]]*"[A-Za-z0-9+/=]+"' "$response_file"; then
      omit_binary=true
    fi
    ;;
esac
binary_hint="Response omitted to protect model context. Use screenshot.py for captures or --output PATH for raw JSON. To transfer a file, use artifact.py receive with send-base64."

if ((curl_status != 0)); then
  if [[ "$omit_binary" == true ]]; then
    echo "$binary_hint" >&2
  elif [[ -s "$response_file" ]]; then
    cat "$response_file" >&2
    printf '\n' >&2
  fi
  case "$curl_status" in
    7)
      echo "WebBridge daemon is unreachable; run scripts/doctor.py --start --wait-connected 20." >&2
      ;;
    28)
      echo "WebBridge request timed out after ${timeout}s; run scripts/doctor.py --probe before retrying the action." >&2
      ;;
    *)
      echo "WebBridge request failed in curl (exit ${curl_status}); run scripts/doctor.py for diagnosis." >&2
      ;;
  esac
  exit "$curl_status"
fi

[[ "$http_code" =~ ^[0-9]{3}$ ]] || {
  echo "WebBridge returned an invalid HTTP status: $http_code" >&2
  exit 1
}

if [[ -n "$output_path" ]]; then
  mkdir -p -- "$(dirname -- "$output_path")"
  mv -- "$response_file" "$output_path"
  printf '%s\n' "$output_path"
elif [[ "$omit_binary" == true ]]; then
  echo "$binary_hint"
else
  cat "$response_file"
  printf '\n'
fi

if ((http_code < 200 || http_code >= 300)); then
  if [[ -n "$output_path" ]]; then
    echo "WebBridge returned HTTP ${http_code}; the response body was saved to $output_path." >&2
  else
    echo "WebBridge returned HTTP ${http_code}; see the response above." >&2
  fi
  exit 22
fi

if [[ "$lifecycle" == true ]]; then
  "${json_python[@]}" -c '
import json, sys
reply = json.load(sys.stdin)
data = reply.get("data") or {}
if (reply.get("ok") is not True or data.get("success") is not True
        or data.get("failedTabs") or data.get("stale")):
    raise SystemExit("Lifecycle action failed, stale or incomplete. Inspect the reply before retrying.")
' < "${output_path:-$response_file}"
fi
