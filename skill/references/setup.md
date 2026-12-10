# Setup

Read this file for first-time installation, browser-client downloads, Pro skill installation, post-install verification, or optional Linux login autostart. For runtime failures after setup, use [operations.md](operations.md).

## Install the daemon

Kimi WebBridge requires both the local daemon and one browser extension client. See the [official WebBridge documentation](https://www.kimi.com/zh-cn/features/webbridge) before installation.

Windows official installer:

```powershell
iex "& { $(irm https://cdn.kimi.com/webbridge/install.ps1) } -NoSkill"
```

POSIX official installer:

```bash
curl -fsSL https://cdn.kimi.com/webbridge/install.sh | bash -s -- --no-skill
```

Run an installer only when the user asked to install or update WebBridge. Before executing a remote script, confirm its domain and source meet the user's security requirements.

The official installers also install the legacy `kimi-webbridge` skill by default. Use Windows `-NoSkill` or POSIX `--no-skill` when installing this Pro skill separately so two skills in the same skills root do not compete for selection. These options do not remove an existing official skill; the user decides whether to keep it.

## Choose a browser client

### Official channels

- [Chrome Web Store: Kimi WebBridge extension](https://chromewebstore.google.com/detail/kimi/fldmhceldgbpfpkbgopacenieobmligc?pli=1)
- [Official extension offline ZIP](https://kimi-web-img.kimi.ai/webbridge/latest/extension/kimi-webbridge-extension.zip)

### Community and third-party channels

- [Community Firefox port](https://addons.mozilla.org/zh-CN/firefox/addon/15640142a71c47e7a6a6): **Experimental.** This independent community rewrite is not an official Moonshot AI release. Basic browser-control actions are expected to work, but this project does not yet guarantee full action compatibility or reconnect timing. Its 1.x protocol behind a 2.x daemon produces an expected version mismatch; do not downgrade the daemon only to silence that warning.
  - `upload` and `cdp` are unavailable. `network` cannot return response bodies.
  - In the tested Firefox-port 1.11.8 / daemon 2.0.39 pair, `save_as_pdf` fails because the daemon passes unsupported `pageSettings` properties (`printBGColors`, `printBGImages`, and `showHeaderFooter`). Do not assume a PDF was created unless the action succeeds and the file is verified.
  - A different session may be unable to discover a background tab with `find_tab`, even by exact URL or hostname. Keep task-owned tabs in their original session.
  - The port documents that `screenshot` briefly brings the target tab to the foreground and crops element captures from viewport screenshots.
- [crxsoso third-party Chrome extension mirror](https://www.crxsoso.com/webstore/detail/fldmhceldgbpfpkbgopacenieobmligc): a third-party download source, not an official or project-endorsed channel.

Prefer official sources. Community ports and third-party mirrors are listed as available options, not security endorsements; check their provenance, requested permissions, and version before installation.

The daemon accepts one browser extension connection at a time. If Chrome and Firefox clients are both enabled, keep only the intended browser client connected to avoid competition for the slot.

## Install the Pro skill

Copy this repository's `skill/` directory into the skills directory used by the agent, keeping the directory name `kimi-webbridge-pro`. Consult the agent's own documentation for its skills path and reload procedure.

Expected structure:

```text
<agent-skills-directory>/
└── kimi-webbridge-pro/
    ├── SKILL.md
    ├── agents/
    ├── references/
    └── scripts/
```

Codex example on Windows:

```powershell
git clone https://github.com/yang12535/kimi-webbridge-pro.git
$target = "$env:USERPROFILE\.codex\skills\kimi-webbridge-pro"
New-Item -ItemType Directory -Path $target -Force | Out-Null
Copy-Item ".\kimi-webbridge-pro\skill\*" -Destination $target -Recurse -Force
```

Codex example on Linux / macOS:

```bash
git clone https://github.com/yang12535/kimi-webbridge-pro.git
mkdir -p ~/.codex/skills/kimi-webbridge-pro
cp -R kimi-webbridge-pro/skill/. ~/.codex/skills/kimi-webbridge-pro/
```

Restart the agent or open a new session so its skill list reloads.

## Verify the installation

Run these commands from the installed `kimi-webbridge-pro` skill directory. They check readiness and list session-associated tabs without opening, closing, or changing pages.

PowerShell:

```powershell
py -3 scripts\doctor.py --wait-connected 20
& scripts\invoke.ps1 -Session "kimi-webbridge-pro-smoke" -Action "list_tabs"
```

POSIX:

```bash
python3 scripts/doctor.py --wait-connected 20
scripts/invoke.sh --session kimi-webbridge-pro-smoke --action list_tabs
```

Proceed only when doctor reports `"ready": true`. If the extension has just started or the daemon has just restarted, retry with `--wait-connected 60`; the experimental community Firefox port can take about 40 seconds to reconnect. For other failures, follow [operations.md](operations.md).

`doctor.py` does not start the daemon or send browser actions unless explicitly asked. `--start` permits daemon startup, and `--probe` sends a real `list_tabs` command.

## Optional Linux login autostart

Current v2 daemon builds expose `start --foreground`, so Linux users can opt into a supervised systemd user service without root:

```bash
# Inspect the exact unit first; this makes no changes.
scripts/install_linux_autostart.sh --print-unit

# Install, enable, and start ~/.config/systemd/user/kimi-webbridge.service.
scripts/install_linux_autostart.sh
```

The helper requires `systemctl`, `flock`, and Python 3, and refuses older binaries that do not advertise `start --foreground`. It serializes changes and probes the existing service/direct-daemon state before stopping anything. It refuses to replace a running direct daemon or shadow a same-named unit loaded from another systemd search path. Uninstall rejects active drop-ins before stopping the service. A failed transition attempts to restore the prior unit, enablement, and runtime state. Remove the service with `scripts/install_linux_autostart.sh --uninstall`.
