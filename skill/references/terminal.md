# Web terminals

Experimental feature. Long-running stability has not been tested or guaranteed. Real EVE/Guacamole coverage is still pending.
After attaching the console to its own WebBridge session, use its exact URL from `list_tabs`, including path and fragment. Treat console URLs as private. Start by reading the selected terminal.

```bash
python3 scripts/terminal.py read --session router --url "$console_url" --lines 12
python3 scripts/terminal.py send --session router --url "$console_url" \
  --text 'show interface g0/0' --enter --expect 'line protocol'
```

On Windows, use the Python 3 interpreter available on the machine, for example `py -3 scripts\terminal.py` or `python scripts\terminal.py`.

- **ttyd / xterm.js.** An exposed `window.term` with a matching xterm element enables buffer reads, including canvas-rendered text. Input appends at the cursor. Inspect the current command line first. Use one printable line per call. The helper pastes Unicode and verifies the echoed line before optionally sending Enter. `--expect` looks for a literal substring in changed rows after submission. Choose a distinctive output or prompt for this device. Read the returned lines before deciding how to proceed. A match only establishes that the text appeared.
- **Paging and prompts.** Use `read` to inspect the visible viewport. Send an explicit key when appropriate, for example `key --session router --url "$console_url" --key Space`. Other available keys include Enter, Tab, Escape, the up/down arrows and Ctrl+C. A key receipt records local dispatch.
- **Guacamole canvas.** Recognized EVE/Guacamole client routes support printable US-keyboard ASCII, including `/ . - : |`. Focus the terminal display first. Use `send --text 'interface g0/0'`, inspect the echo with `screenshot.py --session router`, then use a separate `key --key Enter`. Canvas reads return `readout=screenshot`. Unrecognized frontends also return that hint and reject writes.
- **Timeout or transport error.** Read the screen before retrying. An echo timeout leaves Enter unsent. An output timeout can occur after Enter was dispatched. A connection failure can leave partial input on screen. The default wait is five seconds; choose `--timeout` for slow endpoints. Reads and matches are bounded to 40 recent rows and 1,000 characters per row.
- **Scope.** Use this helper for visible, echoed commands. Leave passwords and hidden input to the user. CDP focus emulation is enabled for a native key sequence and disabled on exit. Keep one controller per tab during input.

To reproduce locally on a host with ttyd and Python 3, start a loopback terminal backed by a harmless line reader.

```bash
ttyd -i 127.0.0.1 -p 7681 -W python3 -u -c 'while True: print("received", repr(input("fixture> ")), flush=True)'
```

Open `http://127.0.0.1:7681/` in a task-owned tab. Send `interface g0/0.10-中文` with `--enter --expect "received 'interface g0/0.10-中文'"`. The backend prints the received line. Close the test tab and stop ttyd after the check.
