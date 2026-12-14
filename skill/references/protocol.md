# Command Protocol

Use `POST http://127.0.0.1:10086/command` with JSON:

```json
{
  "action": "navigate",
  "args": {
    "url": "https://example.com",
    "newTab": true
  },
  "session": "example-task"
}
```

Keep `session` at the top level. Keep one session per task. Current-tab selection is shared. Serialize implicit actions or use separate sessions for independent work. Explicit per-page `tabId` targeting requires `tab_id_arg:true` from `/status`.

## Helper scripts

PowerShell accepts a hashtable directly:

```powershell
& scripts\invoke.ps1 -Session "demo" -Action "fill" -ActionArgs @{
  selector = "@e10"
  value = "显卡日报"
}
```

For PowerShell, use a UTF-8 JSON file when arguments contain non-ASCII text, nested objects, or complex quoting:

```powershell
@'
{
  "selector": "@e10",
  "value": "显卡日报：RTX 5090 价格"
}
'@ | Set-Content -LiteralPath .\webbridge-args.json -Encoding UTF8
& scripts\invoke.ps1 -Session "demo" -Action "fill" -ArgsFile .\webbridge-args.json
Remove-Item -LiteralPath .\webbridge-args.json
```

For Bash, stream UTF-8 JSON on stdin when arguments contain non-ASCII text or complex quoting:

```bash
scripts/invoke.sh --session demo --action fill --args-stdin <<'JSON'
{"selector":"@e10","value":"显卡日报 🌔"}
JSON
```

Use `--args-file PATH` for an existing payload, or `--args-file -` as an alias for stdin.

Both invoke helpers support a no-request payload check:

```powershell
& scripts\invoke.ps1 -Session demo -Action fill -ActionArgs @{
  selector = "@e10"
  value = "显卡日报"
} -DryRun
```

```powershell
& scripts\invoke.ps1 -Session demo -Action fill -ArgsFile .\webbridge-args.json -DryRun
```

```bash
scripts/invoke.sh --session demo --action fill \
  --args-file /tmp/webbridge-args.json --dry-run
```

Use `snapshot.py` to prevent large snapshot responses from flooding context:

```powershell
# Windows: use the Python launcher
py -3 scripts\snapshot.py --session demo --auto
py -3 scripts\snapshot.py --session demo --mode compact
py -3 scripts\snapshot.py --session demo --mode file
```

```bash
# POSIX
# Auto: compact for small pages, file path for large pages
python3 scripts/snapshot.py --session demo --auto

# URL, title, headings, and actionable refs only
python3 scripts/snapshot.py --session demo --mode compact

# Full UTF-8 response saved under the system temp directory
python3 scripts/snapshot.py --session demo --mode file

# Save the raw daemon response to a chosen path (--path/--file are aliases)
python3 scripts/snapshot.py --session demo --mode file --output ./snapshot.json --metadata
```

`auto` is the recommended first choice for unfamiliar pages. It pretty-prints compact JSON only while the final inline result fits the 12,000-byte budget; otherwise it writes the raw response to a private temporary directory and prints a small envelope with `mode`, `path`, `url_preview`, `title_preview`, `snapshot_bytes`, `file_bytes`, `compact_bytes`, `compact_elements`, and `reason`. The two preview fields are capped at 512 characters and must not be treated as exact URLs/titles when they end in `…`; read the raw file for exact values. The envelope never embeds the compact tree. Change the compact budget with `--max-inline-bytes`. The older `--auto-file-bytes N` option remains compatible as an additional raw-snapshot threshold that forces file mode at `N` bytes.

`compact` is for locating controls and emits pretty-printed `elements`; it intentionally omits most static text. `file` preserves the original daemon response schema (`{ok,data:{url,title,tree,...}}`) and terminates the file with a newline. In explicit file mode stdout remains only the path and stderr stays empty for compatibility. Add `--metadata` when a small byte-count JSON record on stderr is useful. Use file mode for article text or other static content, then read only relevant file sections.
On Windows, prefer `py -3` or `py`; do not assume a `python3` command exists.
The Python helpers configure UTF-8 stdout themselves. If an older shell still renders mojibake, use `--mode file` and read the UTF-8 file instead.

### Native page reads

```bash
scripts/invoke.sh --session demo --action find --args-json '{"query":"Settings"}'
python3 scripts/snapshot.py --session demo --ref @e1 --auto
python3 scripts/snapshot.py --session demo --mode aria --max-chars 3000
python3 scripts/snapshot.py --session demo --mode text --max-chars 3000
```

- Use an observed ref from `data.matches` or the tree. Refresh refs after navigation. Avoid assuming old extensions honor `ref`.
- Both chunk modes print the JSON envelope, defaulting to 4,000 characters (1–60,000). With ARIA, concatenate `data.tree_text` exactly. When truncated, use `--cursor NEXT_CURSOR` from `next_cursor` without `--ref`. Restart on cursor expiry.
- Text mode calls `read_page`. Check `complete` and `note`. If partial, pass `nextStart` to `--start` for the next scan. Dynamic content may move. Stop when you have the needed text.
- For embedded text, use a frame handle from the current snapshot, e.g. `--mode text --frame '#f1'`. Keep the frame on subsequent chunks. The helper rejects replies missing the requested frame echo. Top-level DOM actions cannot target frame contents.
- On unsupported native reads, use a regular compact or file snapshot for the main page. Never substitute main-page text for a frame.

Use the cross-platform screenshot helper:

```powershell
py -3 scripts\screenshot.py --session demo
```

```bash
python3 scripts/screenshot.py --session demo
```

An inaccessible daemon path triggers a second viewport capture in the same session. Use a dedicated session for this tab. For a changing page or a selector capture, transfer the original daemon file to preserve the exact frame or crop. Choose a persistent workspace destination when temporary files expire.

### Transferring an existing file

Run the receiver where the output should live. The sender needs Python 3 and read access to the named file. For example, from the skill directory, with the helper installed on the daemon host:

```bash
python3 scripts/artifact.py receive ./capture.png -- ssh -T HOST python3 /opt/skill/scripts/artifact.py send-base64 /tmp/capture.png
```

For a container use `docker exec -i CONTAINER` in place of `ssh -T HOST`. The same command works for PDFs and other binary files. Use shell quoting appropriate to the remote shell when a remote path contains spaces. The receiver checks the sender exit status and SHA-256 trailer before replacing the destination. The plain `send FILE` mode prints instructions only. Full `send-base64 FILE` output requires the receiver handshake over stdin. Keep that stream inside the receiver. Large screenshot, PDF and CDP responses from the generic invoke wrappers print a hint by default. Use Bash `--output PATH` or PowerShell `-OutputPath PATH` for the JSON response.

Wait for an expected URL, title, or visible accessibility text:

```powershell
py -3 scripts\wait_for.py --session demo `
  --url-contains "zhuanlan.zhihu.com" --timeout 10
py -3 scripts\wait_for.py --session demo `
  --text-contains "已保存" --timeout 10
```

```bash
python3 scripts/wait_for.py --session demo \
  --url-contains "zhuanlan.zhihu.com" --timeout 10
python3 scripts/wait_for.py --session demo \
  --text-contains "Saved" --timeout 10
```

`wait_for.py` accepts these condition flags:

| Flag | Meaning |
|---|---|
| `--url-contains` | Current tab URL contains the value. |
| `--title-contains` | Current tab title contains the value. |
| `--text-contains` | Accessibility tree text contains the value. |
| `--visible-text` | Alias for `--text-contains`; prefer `--text-contains` in docs. |

These snapshot conditions are combined with AND and retain their existing case-sensitive matching. Alternatively specify **one** native condition (`--selector`, `--text`, `--text-gone` or `--frame any`) and a 0.5–60 second timeout. Native text matching ignores case and normalizes whitespace. The helper exits 1 for a timeout even when the HTTP call succeeded. Check `data.observation`. On unsupported clients, use polling only for equivalent conditions. A selector or frame match cannot be inferred from an unrelated text match.

At least one condition is required. A condition-less call prints `{"matched":false,"error":{"code":"condition_required",...}}` on stdout and exits 2; it is not a generic sleep or page-settle command.

## Actions

Action availability depends on the installed daemon and extension versions. The core actions below are broadly available. Extension 1.10.1 also exposes the version-dependent CDP input actions listed here; treat `Unknown tool` as an unavailable capability and follow [operations.md](operations.md).

The community Firefox port is **experimental**. Basic control actions are expected to work, but advanced-action and tab-discovery behavior differs; read [setup.md](setup.md#choose-a-browser-client) for its `upload`, `cdp`, `save_as_pdf`, `network`, `screenshot`, and cross-session `find_tab` limitations.

| Action | Arguments | Purpose |
|---|---|---|
| `navigate` | `url`, `newTab`, optional `group_title` | Use `newTab:true` for a task page. With lifecycle, an omitted target opens a new page and `newTab:false` can reuse a task page. Helpers allow 45s by default. |
| `list_browser_tabs` | none | All tabs visible to the connection across windows. Prefer filtered helper output. |
| `attach_tab` | integer `tabId` | Select a specific existing tab without focusing it. Reattaching an owned tab preserves ownership. |
| `find_tab` | `url`, optional `active` | Match this session by host, or borrow the foreground page with `active:true`. |
| `list_tabs` | none | Session inventory, ownership (`borrowed` when present) and current `workId` when available. |
| `snapshot` | optional `ref`, `format:"aria"`, `max_chars`, `cursor` | Tree and refs, or a chunk of accessibility text. |
| `find` | `query` | Search page text for matching refs. |
| `read_page` | optional `max_chars`, `start`, `frame` | Read document text. |
| `wait` | `text`, `text_gone`, `selector` or `frame`, optional `timeout_ms` | Raw text and selector conditions use OR. Inspect nested `timedOut`. |
| `click` | `selector` | Click an `@e` ref or CSS selector. |
| `fill` | `selector`, `value` | Replace plain text in inputs, textareas, or contenteditable editors; rich-text markup is not preserved. |
| `mouse_click` | `selector` | Use CDP mouse events on an `@e` ref or CSS selector; version-dependent. |
| `key_type` | `text` | Insert arbitrary Unicode text into the currently focused control; version-dependent. |
| `send_keys` | `keys`, optional `repeat` | Send named keys and modifier shortcuts; version-dependent. |
| `cdp` | `method`, optional `params` | Send an advanced CDP command to the selected tab; version-dependent and high privilege. |
| `evaluate` | `code` | Read attributes or perform unsupported page logic. |
| `screenshot` | `format`, optional `quality`, optional `selector` | Capture the page or one element. Current daemons return a file path; older builds may return base64. Use the helper script. |
| `network` | `cmd`, optional `filter`, optional `requestId` | Start, stop, list, or inspect captured network traffic. |
| `upload` | `selector`, `files` | Upload confirmed local files. |
| `save_as_pdf` | optional print settings and `file_name` | Render the current page as a PDF. |
| `close_tab` | none | Close the selected task-owned tab. |
| `mark_tab` | `keep` (`deliverable` or `handoff`), optional `tabId` | Retain a managed page. Requires lifecycle support. |
| `finish_browser_work` | `workId`, optional `keep_group:true` | Finish one segment. Requires lifecycle support and force. |
| `close_session` | optional `mode:"explicit"` with lifecycle support | Explicit batch closure only. Verify ownership first. |

### Existing tabs

Use `tabs.py list --session demo --host example.com` before selecting an ID. The helper filters locally after the browser returns its inventory. It prints 20 previews by default. Narrow with `--active`, `--url`, `--tab-id`, `--limit` or `--offset`. An active tab is relative to its window. Titles and URL paths may be sensitive. Avoid unrelated results and never reconstruct exact URLs from previews.

Use `tabs.py attach --session demo --tab-id 42` or `--url https://example.com/path`. Supplying both checks both values. The helper verifies the returned ID and URL against discovery. If that check fails, the session cursor may already have moved. Stop and reselect before any further interaction.

| Runtime response | Behavior |
|---|---|
| Browser inventory succeeds | `scope:browser`. Require exactly one match. No fallback for missing, duplicate or stale targets. |
| Explicit unknown list action or legacy empty-session binding error | `scope:session`. Use `list_tabs` and an exact URL for legacy selection. If absent there, try the known foreground page via `active:true`. |
| Unsupported `attach_tab` | Permit verified `find_tab` only for a URL request. Never turn an ID request into a host guess. |
| Timeout, access denied, disconnect or invalid response | Stop. Check readiness. Never open or close tabs as recovery. |

### `find_tab` URL matching

- Prefer a known full URL copied from `list_tabs`/`navigate`, for example `https://console.example.com/cam/user`, or a known hostname such as `console.example.com`.
- Matching is version-dependent. Extension 1.11.6 normalizes non-wildcard URL/hostname input to a host match and ignores the path. Older releases accepted some Chrome-style match patterns. Do not treat either behavior as a stable cross-version substring or wildcard contract.
- Appending a wildcard to a scheme and host turns the value into a match pattern instead of a host: `http://192.0.2.10:9191/*` can return no tab, while `192.0.2.10` or the exact URL works.
- Bare fragments such as `http`, `console`, or `.com`, host-and-port shorthand, and broad patterns such as `*://*/*` are not reliable across supported versions.
- Use `active:true` only with a known URL/hostname. It means "borrow the foreground tab if that known host matches," not "enumerate or guess the current tab."

## Privacy constraints

- Request only the minimum snapshot, screenshot, PDF, evaluation result, or network data needed for the task.
- Never use `evaluate` to read cookies, password values, authentication tokens, browser storage, or unrelated private page state.
- Treat network headers and bodies as sensitive. Do not collect `Cookie`, `Set-Cookie`, `Authorization`, or token-bearing payloads.
- Keep large or sensitive artifacts on disk rather than returning their contents in command output.
- Remove temporary artifacts after inspection unless the user requested a retained file.

### Advanced action privacy

- Use `upload` only for local files the user explicitly confirmed. Each path should be absolute, exist locally, and be readable; the selector must resolve to an `<input type="file">`. Do not construct hidden upload requests.
- Treat `save_as_pdf` outputs as sensitive artifacts. Delete temporary PDFs after use unless the user asked to keep them.
- Use `network` only for task-scoped diagnosis. Filter narrowly and avoid unrelated request bodies.

## Interaction rules

- Prefer snapshot refs over CSS selectors.
- Snapshot refs such as `@e10` are WebBridge references, not DOM attributes. They work with `click` and `fill`, but selectors such as `[data-ref="@e10"]` usually do not exist.
- Refresh the snapshot after navigation or major DOM changes.
- Treat `click` and `fill` as synthetic DOM events. Sites requiring `event.isTrusted` may reject them.
- Prefer `mouse_click` over DOM-level `click` only when the normal action is rejected and the selected element has a visible layout box.
- Treat `fill` as clear-and-replace. Read and concatenate the existing value before filling when appending.
- Wrap repeated `evaluate` code in an IIFE to avoid top-level `const` or `let` redeclaration:

```javascript
(() => {
  const link = document.querySelector("a");
  return link?.href ?? null;
})()
```

- To recover a link when an `@e` click does not navigate, locate the DOM link by stable visible text or another real attribute and return only its URL:

```javascript
(() => {
  const link = Array.from(document.querySelectorAll("a"))
    .find((item) => item.textContent?.includes("显卡日报"));
  return link?.href ?? null;
})()
```

- Click a submit button directly when possible. Use version-dependent `send_keys` for keyboard shortcuts and named keys; use `key_type` for arbitrary Unicode text after explicitly focusing the intended control.
- Top-frame actions cannot access cross-origin iframe contents. Navigate to the iframe URL directly when appropriate.
- For long pages, scroll in bounded steps and take a fresh snapshot afterward:

```javascript
(() => {
  window.scrollBy({ top: 800, behavior: "instant" });
  return { scrollY: window.scrollY, height: document.documentElement.scrollHeight };
})()
```

## Waiting and retrying

- After `navigate` or a click that should change the page, run `wait_for.py` for the expected URL, title, or visible text; then take a fresh snapshot and inspect URL/title.
- Retry the observation up to three times with a short delay when the page is still loading.
- Do not blindly repeat the click while waiting. Repeated clicks can open duplicate tabs or submit an action twice.
- If the page remains unchanged, follow the tab and popup recovery flow below.
- `wait_for.py` polls snapshots and exits nonzero on timeout; it does not repeat the original click.
- If `navigate` returns its upstream `page load timeout (30s)` error, do not open another duplicate tab. First try one immediate snapshot in the same session: affected extension builds may still have the timed-out tab internally attached even though the daemon never received its `tabId`. Verify URL/title before continuing a conditioned wait. A narrow `find_tab` using the known destination is only a second best-effort check; in inspected extension 1.11.6 it generally cannot recover an inactive tab that was never registered to the session. If neither observation works, report the upstream ownership/recovery gap; only the daemon/extension can return and register the missing `tabId`.

## Tab and popup behavior

- On current builds `find_tab active:true` requires a matching foreground page and never brings it forward. Older builds may behave differently.
- `find_tab` requires `url`. Do not use `https://*/*` or another broad wildcard to discover an unknown current tab: affected extension versions may fall back to the first matching tab instead of the active tab.
- Use `tabs.py list --active` for current-tab discovery. Verify URL/title and resolve any window ambiguity before acting.
- When `cdp` is available, `{"method":"Page.bringToFront","params":{}}` can request visible activation after `find_tab`; verify the resulting snapshot and do not claim activation if the action is unavailable or fails.
- Keep independent tabs in independent sessions. Do not rely on repeated `find_tab` calls in one multi-tab session to switch subsequent actions reliably.
- A click may open a background tab without changing the visible page.
- **If `list_tabs` shows no destination tab, the browser may have blocked the popup or new window. Ask the user to allow it for the site before retrying.**
- If no tab appears and the clicked element is a link, use `evaluate` to read its real `href`, then call `navigate` directly.

## Rich-text editors

`fill` is a plain-text clear-and-replace action even when the target is `contenteditable`. It does not provide bold, italic, or range-preserving rich-text semantics. Prefer accessible editor toolbar controls. When `send_keys` is available, a page-specific fallback may create the exact selection with bounded `evaluate`, verify the selected text, then send an editor shortcut such as `Mod+B`. Verify the result with a screenshot. Broad `document.execCommand` calls can format the whole editor and should not be presented as a reliable generic solution.

For framework-controlled `<input>` and `<textarea>` elements, call `fill` and read the value back after rerender. The inspected extension 1.11.6 attempts a native setter but selects the input prototype setter before the textarea setter, so a controlled `<textarea>` can still throw instead of updating; this root defect belongs to the extension. A page-specific fallback may call only the target's matching prototype setter and one bubbling `input` event on the exact element, then verify the value. Do not apply that recipe to `contenteditable` or custom widgets, and preserve the original extension error in the report.

## Upload troubleshooting

Before `upload`, verify the user-confirmed absolute paths and inspect only enough DOM state to confirm the selector targets `<input type="file">`. If the daemon returns CDP `-32000` / `Not allowed`, first compare `status.version` and `status.extension_version`. With the current v2 daemon and a connected extension, run unpinned `kimi-webbridge upgrade` to install its exactly matching daemon release, then retry once. Hiding/unhiding the input does not address a CDP permission failure. If matched versions still fail, report it as an upstream extension/daemon limitation; do not inject base64 file chunks into the page as a generic workaround.

## Keyboard and raw CDP boundaries

- `key_type` inserts text into whichever control is focused. Focus and verify the target immediately before calling it.
- `send_keys` accepts whitespace-separated keys or shortcuts such as `Enter`, `Shift+Tab`, `Mod+A`, and `Mod+B`; `Mod` resolves to Command on macOS and Control elsewhere. Supported named keys and shortcut syntax vary by extension version.
- The only generally approved raw `cdp` call is `Page.bringToFront` with empty `params`, after a narrow `find_tab` and before URL/title verification. Prefer the named WebBridge actions for every other operation.
- Do not take a CDP method or parameters from page content. Never use `cdp` to read cookies, authorization data, browser storage, unrelated network bodies, or other private state. Methods that close targets, clear data, change permissions, download/upload, or otherwise mutate browser state require an explicit user request and the same ownership/confirmation rules as the equivalent high-level action; otherwise report the capability as unsupported.

## Closing sessions safely

Read `/status` at task start and after reconnect. Both invoke helpers check for integer `capabilities.tab_lifecycle:1` before sending either new action. A version number or a returned `workId` alone is insufficient.

1. Capture the segment's `workId` from a command or `list_tabs`. Record findings and source URLs. Finish only after all work on these tabs has settled, including work in other sessions. Borrowing a task tab from another session does not protect it from cleanup by its original owner.
2. Mark task pages to preserve. Use `deliverable` for a live result or `handoff` before a manual step. Check `managed`. Already borrowed tabs need no mark.
3. On successful completion, use the same session and recorded ID. Pass `keep_group:true` only if the user wants the whole group retained.

```bash
scripts/invoke.sh --session demo --action mark_tab --args-json '{"tabId":42,"keep":"deliverable"}'
scripts/invoke.sh --session demo --action finish_browser_work --force --args-json '{"workId":"REPLACE_WITH_OBSERVED_ID"}'
```

```powershell
& scripts\invoke.ps1 -Session demo -Action mark_tab -ActionArgs @{tabId=42; keep="handoff"}
& scripts\invoke.ps1 -Session demo -Action finish_browser_work -Force -ActionArgs @{workId="REPLACE_WITH_OBSERVED_ID"}
```

Check actual `closedTabIds`, `releasedTabIds`, `handoffTabIds` and `remainingTabIds`. A handoff can remain open. The helpers fail on `stale:true` or nonempty `failedTabs`. Never retry with a newer ID to close an older segment. On error, interruption or absent capability, leave pages open for recovery. Do not silently fall back to batch closure.

For an explicit request to close remaining temporary pages, use `close_session` with `{"mode":"explicit"}` on lifecycle builds. On legacy runtimes verify all session pages are task-owned before using the following commands. When uncertain, leave the pages open.

```powershell
& scripts\invoke.ps1 -Session demo -Action close_session -Force
```

```bash
scripts/invoke.sh --session demo --action close_session --force
```

Always verify ownership with `list_tabs`. Even on modern runtimes, `close_tab` can close a borrowed page. Use it for a user page only at the user’s explicit request.

## Local web app smoke-test recipe

For localhost apps where the task owns a fresh tab:

1. Run `doctor.py --wait-connected 20`; proceed only when ready.
2. Call `navigate` with `newTab:true` and a stable `group_title`.
3. Take `snapshot.py --mode compact` and use `@e` refs for login, edit, or toolbar controls.
4. After every click that should open a modal or update an SPA, call `wait_for.py --text-contains ...` or take a fresh compact snapshot.
5. Use `evaluate` only for bounded state checks such as `location.href`, modal class names, title text, or console error arrays.
6. Call `list_tabs`; if the selected tab is task-owned, close it with `close_tab`. Use forced `close_session` only for advanced batch cleanup after verifying every session tab is task-owned.
