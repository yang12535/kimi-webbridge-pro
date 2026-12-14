---
name: kimi-webbridge-pro
description: "Control the user's real logged-in browser through the local Kimi WebBridge daemon with safe cross-platform helpers, bounded snapshots, conditioned waits, and recovery diagnostics. When both kimi-webbridge and kimi-webbridge-pro are installed, prefer this Pro skill for helper-driven browser workflows. Use when the task requires a real browser session, login state, existing tabs, screenshots, form filling, confirmed file uploads, PDF saving, or network diagnosis. Prefer a dedicated API, MCP tool, or site-specific skill when one is explicitly available and sufficient. Do not use for pure web search, factual lookup, or tasks that do not need browser state."
---

# Kimi WebBridge Pro

Control the user's live browser through the daemon at `http://127.0.0.1:10086`.
Project source and issue tracker: https://github.com/yang12535/kimi-webbridge-pro

## Before every task

1. Check readiness without sending browser actions:

   ```powershell
   py -3 scripts\doctor.py --wait-connected 20
   ```

   ```bash
   python3 scripts/doctor.py --wait-connected 20
   ```

   Proceed only when the report has `"ready": true`. For installation or a missing browser client, read [setup.md](references/setup.md); for runtime failures, read [operations.md](references/operations.md).
2. Use one stable session per task. Keep independently controlled tabs in separate sessions when actions depend on a shared current tab.
3. For existing pages, start with [tabs.py](scripts/tabs.py). For a new task page, explicitly use `navigate` with `newTab:true`.

## Quick decision tree

- Existing page? Run `python3 scripts/tabs.py list --session demo --host example.com` and select the matching tab with `python3 scripts/tabs.py attach --session demo --tab-id 42`. Replace all examples with observed IDs. Verify URL/title with a fresh snapshot before acting.
- User means their current page? Filter with `--active`. Each window can have an active tab. If several match, ask which one. Avoid broad URL wildcards.
- `scope:session`? Browser-wide discovery is unavailable. Try `tabs.py attach --session demo --url https://example.com/path` with a known exact URL. A background tab may be unreachable. Never open a substitute for unsaved state.
- Need a side tab for a lookup or analysis? Give it a different session so it cannot displace the original tab's session selection.
- Need an isolated tab you can close later? Use `navigate` with `newTab:true`.
- **Experimental, without long-running stability testing or a stability guarantee.** Using a ttyd/xterm.js terminal or an EVE HTML5 console? Bind its own session and use [terminal.py](scripts/terminal.py). Start with `read --session SESSION --url EXACT_URL`. See [terminal controls](references/terminal.md) for echo-checked input, output matching, and the canvas workflow.
- For screenshots, use `screenshot.py --output PATH`. To move an existing screenshot, PDF or other file between filesystems, use [the base64 receiver](references/protocol.md#transferring-an-existing-file). Only the output path belongs in the transcript.
- Page size is unknown? Start with `snapshot.py --auto`.
- Need controls only? Use `snapshot.py --mode compact`.
- Need text? Use `snapshot.py --mode text` for document text or `--mode aria` for the accessibility tree. For large pages, use `find` with `query`, then `snapshot.py --ref @e1` with a returned ref. On older builds use `--mode file` and read relevant sections only.
- Need a native condition? Use `wait_for.py --session demo --selector '#results'`, `--text`, `--text-gone` or `--frame any`. For older builds or combined conditions use the existing snapshot polling flags below.
- Sending Chinese, nested JSON, or quote-heavy arguments from Bash? Use `--args-stdin`; keep `--args-file` for an existing or reusable payload.
- After `navigate` or a click that should change state? Run a conditioned wait such as `python3 scripts/wait_for.py --session research --url-contains example.com --timeout 15`, then take a fresh snapshot and inspect URL/title.
- Click appears unchanged? Check `list_tabs`, popup blocking, then recover the real link with bounded `evaluate`.

## Quick action map

Use this as the minimum dashboard. Read [protocol.md](references/protocol.md) for full action arguments, advanced actions, and response details.

| Action | Use when |
|---|---|
| `navigate` | Create a task page with `newTab:true`. Omitted target behavior depends on lifecycle support. |
| `list_browser_tabs` / `attach_tab` | Discover across windows and select by ID without focusing. Prefer filtered `tabs.py` output. |
| `find_tab` | Re-select by host in this session. With `active:true` borrow a known foreground page. Verify the full URL. |
| `list_tabs` | Inspect tabs associated with the session before cleanup or popup diagnosis. |
| `snapshot` | Read URL, title, accessible text, and `@e` refs for the selected tab. |
| `find` / `read_page` | Search for refs or read text in chunks. |
| `wait` | Observe a page condition. Check nested `data.timedOut`. |
| `mark_tab` / `finish_browser_work` | Preserve results and finish a task segment only with `capabilities.tab_lifecycle:1`. |
| `click` | Click a snapshot ref or selector after taking a fresh snapshot. |
| `fill` | Replace plain text in an input, textarea, or contenteditable field; it does not preserve rich-text formatting. |
| `mouse_click` | Send a CDP mouse click to an element when DOM-level `click` is rejected. |
| `key_type` | Insert arbitrary Unicode text into the focused control. |
| `send_keys` | Send named keys or shortcuts such as `Enter`, `Tab`, or `Mod+B`. |
| `evaluate (code)` | Read bounded page state or recover a real link when normal actions are insufficient; the argument key is `code`, not `expression`. |
| `screenshot` | Capture the page or an element; use the helper to handle path/base64 variants. |
| `close_tab` | Close the selected task-owned tab after verification. |

Treat `close_session`, `upload`, `save_as_pdf`, `network`, and `cdp` as advanced actions; load [protocol.md](references/protocol.md) before using them. `mouse_click`, `key_type`, `send_keys`, and `cdp` are version-dependent; if the daemon returns `Unknown tool`, follow [operations.md](references/operations.md) instead of emulating success.
For worked examples, read only the relevant file under [examples](examples/): form filling, long-page extraction, popup recovery, or network debugging.

## Use helpers

Read [protocol.md](references/protocol.md) before the first browser command in a task or whenever an action's arguments are uncertain.

Use the bundled helper for the current shell instead of hand-escaping JSON.

Match the helper to the shell that is actually running: use `invoke.ps1` only in PowerShell and `invoke.sh` only in Bash, including Git Bash on Windows. Do not paste PowerShell syntax such as `$env:USERPROFILE` or `& ...` into Bash.

PowerShell:

```powershell
& scripts\invoke.ps1 -Session "research" -Action "navigate" -ActionArgs @{
  url = "https://example.com"
  newTab = $true
  group_title = "Research"
}
```

For non-ASCII or complex PowerShell arguments, prefer a UTF-8 JSON file:

```powershell
@'
{"selector":"@e10","value":"显卡日报：RTX 5090 价格"}
'@ | Set-Content -LiteralPath .\args.json -Encoding UTF8
& scripts\invoke.ps1 -Session "research" -Action "fill" -ArgsFile .\args.json
```

Bash:

```bash
scripts/invoke.sh --session research --action navigate \
  --args-json '{"url":"https://example.com","newTab":true,"group_title":"Research"}'
```

For non-ASCII or complex Bash arguments, stream UTF-8 JSON directly instead of creating a temporary file:

```bash
scripts/invoke.sh --session research --action fill --args-stdin <<'JSON'
{"selector":"@e10","value":"月相 🌔，鸡蛋 🥚，举重 🏋️‍♂️"}
JSON
```

`--args-file PATH` remains available for reusable or generated payloads. See [protocol.md](references/protocol.md).

Use [screenshot.py](scripts/screenshot.py) for cross-platform screenshots. PowerShell-only workflows may continue using [screenshot.ps1](scripts/screenshot.ps1). Both accept current path-based responses and older base64 responses without flooding context.
For large or unknown pages, use [snapshot.py](scripts/snapshot.py) with `--auto` first. It keeps pretty-printed compact output within a 12,000-byte inline budget and otherwise returns a small file envelope. Use `--mode file --output PATH` (aliases: `--path`, `--file`) when you need the raw daemon schema at a chosen path.
Use [doctor.py](scripts/doctor.py) for no-action readiness checks: binary presence, daemon status, port reachability, PID staleness, and extension connection.
Run Python helpers with `py -3` (or `py`) on Windows and `python3` on POSIX. Do not assume `python3` is the Windows launcher.

## Minimal workflows

Readiness smoke test, with no page changes:

```powershell
py -3 scripts\doctor.py --wait-connected 20
& scripts\invoke.ps1 -Session "kimi-webbridge-pro-smoke" -Action "list_tabs"
```

```bash
python3 scripts/doctor.py --wait-connected 20
scripts/invoke.sh --session kimi-webbridge-pro-smoke --action list_tabs
```

Task-owned tab workflow:

```powershell
& scripts\invoke.ps1 -Session "demo" -Action "navigate" -ActionArgs @{
  url = "https://example.com"
  newTab = $true
  group_title = "Demo"
}
py -3 scripts\screenshot.py --session demo
& scripts\invoke.ps1 -Session "demo" -Action "list_tabs"
& scripts\invoke.ps1 -Session "demo" -Action "close_tab"
```

```bash
scripts/invoke.sh --session demo --action navigate \
  --args-json '{"url":"https://example.com","newTab":true,"group_title":"Demo"}'
python3 scripts/screenshot.py --session demo
scripts/invoke.sh --session demo --action list_tabs
scripts/invoke.sh --session demo --action close_tab
```

### Borrow an existing tab

Use the narrowest filter available. Output previews omit query strings and fragments. Check the full snapshot URL privately before acting. Neither listing nor attaching brings a tab to the front.

```powershell
py -3 scripts\tabs.py list --session form-task --host example.com
py -3 scripts\tabs.py attach --session form-task --tab-id 42
py -3 scripts\snapshot.py --session form-task --auto
```

```bash
python3 scripts/tabs.py list --session form-task --host example.com
python3 scripts/tabs.py attach --session form-task --tab-id 42
python3 scripts/snapshot.py --session form-task --auto
```

With an exact URL, use `attach --url URL` directly. Stop on duplicates, a changed target, or an error. Consult [protocol.md](references/protocol.md#existing-tabs) for older runtimes and visible focus.

## Follow one task workflow

1. Keep the same session for the task. Use a separate one for an independent side lookup if relying on implicit selection.
2. Attach the requested page with `tabs.py` or create a task tab with `navigate newTab:true`.
3. Take `snapshot.py --auto` for unknown pages, or `snapshot.py --mode compact` when you only need controls.
4. Use snapshot `@e` refs with `click` and `fill`.
5. After navigation or a click that should change the page, use [wait_for.py](scripts/wait_for.py) with an explicit expected condition, for example `--url-contains example.com` or `--text-contains Saved`.
6. Take a new snapshot after a substantial DOM change; old refs may be stale.
7. Record findings and source URLs. Check `list_tabs` for ownership. Follow [cleanup rules](references/protocol.md#closing-sessions-safely) after all work on the session has finished.

Treat `@e` values as WebBridge snapshot references, not DOM attributes. Do not query them with selectors such as `[data-ref="@e1"]`.
When using `wait_for.py`, the text condition flag is `--text-contains`; `--visible-text` is accepted as an alias.
Calling `wait_for.py` without a condition is an error, not a generic sleep; it prints JSON with code `condition_required` and exits 2.

## Recover when the page looks unchanged

**Check browser popup and new-window blocking before repeating the click.**

1. Compare the returned URL and take a fresh `snapshot`; SPA navigation may update in place.
2. Call `list_tabs`; the destination may be in a background tab.
3. Use `attach_tab` with the destination ID, or a narrow `find_tab` on legacy clients. Verify the destination.
4. If no tab appeared, tell the user the browser may have blocked a popup or new tab. Ask them to allow popups/new windows for that site, then retry once.
5. If a result card has nested click targets, inspect its primary `href` with `evaluate` and navigate directly.

## Handle rich-text editors honestly

- Treat `fill` on `contenteditable` as plain-text replacement. It may remove or flatten existing markup and cannot express "bold these characters."
- Prefer the editor's accessible toolbar buttons. When `send_keys` is available, a page-specific workflow may use bounded `evaluate` to select the exact DOM range and then `send_keys` with `Mod+B` or another editor shortcut.
- Preserve the smallest possible DOM range and verify the selected text before sending a shortcut. Take a screenshot afterward; do not use broad `document.execCommand` calls that can format the entire editor.
- If neither native controls nor a safely bounded page-specific edit is available, report the formatting step as unsupported instead of claiming success.

For framework-controlled `<input>` or `<textarea>` fields, call `fill` first and read the value back. If the installed extension still rejects the field, use only a page-specific fallback: select the exact element, call the matching native prototype value setter, dispatch one bubbling `input` event, and verify the value after the framework rerenders. Do not generalize this fallback to `contenteditable` or custom widgets, and do not hide an extension error.

## Combine browser state with factual lookup

Do not trigger WebBridge for a standalone fact lookup. A factual lookup is appropriate alongside WebBridge when its result is required to complete a stateful browser task, such as obtaining today's Wordle answer or moon phase for a game already open in the user's tab. Use a dedicated search/API for the fact, keep WebBridge for the page interaction, and verify the value before entering it.

## Preserve user state

- Preserve all pre-existing, borrowed and uncertain tabs. `close_tab` can close a borrowed tab.
- Only if `/status` reports `capabilities.tab_lifecycle:1`, mark useful task pages with `mark_tab` (`deliverable` for results, `handoff` for manual steps). Finish successful work with `finish_browser_work` using the current segment's `workId` and `--force` or `-Force`. Check the actual closure report. Preserve pages on interruption or failure.
- Without lifecycle support, leave tabs open by default. Never substitute `close_session` for automatic cleanup. The invoke helpers require force for batch closure.
- Collect only the page content needed for the task. Treat snapshots, screenshots, PDFs, network captures, and page text as potentially sensitive.
- Do not inspect or return cookies, authorization headers, session tokens, password fields, browser storage, or unrelated private page content.
- Use `network` only when the task specifically requires request-level diagnosis, and avoid collecting authentication headers or unrelated bodies.
- Delete temporary screenshots and PDFs after use unless the user asked to keep them.
- Confirm before sending messages, publishing content, purchasing, deleting, changing permissions, uploading files, or submitting sensitive data.
- Do not bypass CAPTCHAs, paywalls, age gates, browser warnings, or site security controls.
- Report trusted-input and cross-origin iframe limits instead of attempting a workaround.

## Human-only background

Do not read [how-it-works.md](references/how-it-works.md) during normal task execution. It is a high-context design explanation for human maintainers, not an operational dependency.
