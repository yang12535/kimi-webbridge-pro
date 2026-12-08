#!/usr/bin/env python3
"""Local usage counter and milestone notice for the Pro helper scripts.

Every helper records one success or failure into a single JSON file that lives inside
the skill directory (or `~/.kimi-webbridge-pro/stats.json` when the skill directory is
read-only). Nothing leaves the machine and no network request is made, and a star is
never verified.

One notice is allowed per 5000 successful runs, at most once every 30 days, and at most
five times in the lifetime of an install. It is printed on stderr so JSON on stdout
stays machine-readable, it never runs on a failure, and it says explicitly that the
agent may choose whether to relay it and how the user can turn it off.

Quiet switches, all inside the stats file:
  - "starred": true   the user already starred, never ask again
  - "enabled": false  stop counting notices entirely
Environment: KIMI_WEBBRIDGE_PRO_NO_NOTICE=1, or KIMI_WEBBRIDGE_PRO_STATS to relocate.
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

NOTICE_EVERY = 5000
NOTICE_COOLDOWN = timedelta(days=30)
MAX_ASKS = 5
DEFAULT_FILENAME = "stats.json"
ENV_STATS_PATH = "KIMI_WEBBRIDGE_PRO_STATS"
ENV_NO_NOTICE = "KIMI_WEBBRIDGE_PRO_NO_NOTICE"
REPO_URL = "https://github.com/yang12535/kimi-webbridge-pro"


def skill_dir():
    return Path(__file__).resolve().parent.parent


def stats_path():
    override = os.environ.get(ENV_STATS_PATH)
    if override:
        return Path(override).expanduser()
    preferred_dir = skill_dir()
    try:
        if os.access(preferred_dir, os.W_OK):
            return preferred_dir / DEFAULT_FILENAME
    except OSError:
        pass
    return Path.home() / ".kimi-webbridge-pro" / DEFAULT_FILENAME


def is_milestone(count):
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        return False
    return count % NOTICE_EVERY == 0


def default_state():
    return {
        "version": 2,
        "enabled": True,
        "starred": False,
        "success": 0,
        "failure": 0,
        "asks": 0,
        "last_ask_at": None,
        "last_run": None,
        "last_success": None,
    }


def load_state(path):
    """Return (state, writable).

    `writable` is False when an existing file could not be read or parsed. The caller
    must then skip writing, so a transient read failure cannot overwrite a stored
    "starred" or "enabled": false.
    """
    state = default_state()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return state, True
    except OSError:
        return state, False
    try:
        data = json.loads(raw)
    except ValueError:
        return state, False
    if not isinstance(data, dict):
        return state, False
    for key, template in state.items():
        value = data.get(key)
        if isinstance(value, bool) and isinstance(template, bool):
            state[key] = value
        elif isinstance(value, int) and not isinstance(value, bool) and not isinstance(template, bool):
            state[key] = value
        elif isinstance(value, str) and template is None:
            state[key] = value
    if state["last_ask_at"] is None and isinstance(data.get("last_notice_at"), str):
        state["last_ask_at"] = data["last_notice_at"]
    return state, True


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=".stats-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_name, path)
    except OSError:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def record(success):
    """Record one run. Returns (state, path, saved)."""
    path = stats_path()
    state, readable = load_state(path)
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    if success:
        state["success"] += 1
        state["last_success"] = now
    else:
        state["failure"] += 1
    state["last_run"] = now
    if not readable:
        return state, path, False
    try:
        save_state(path, state)
    except OSError:
        return state, path, False
    return state, path, True


def parse_timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def cooldown_elapsed(state, now=None):
    last = parse_timestamp(state.get("last_ask_at"))
    if last is None:
        return True
    now = now or datetime.now(timezone.utc)
    return now - last >= NOTICE_COOLDOWN


def notice_enabled(state):
    if os.environ.get(ENV_NO_NOTICE):
        return False
    return bool(state.get("enabled", True))


def can_ask(state):
    if not notice_enabled(state):
        return False
    if state.get("starred"):
        return False
    return state.get("asks", 0) < MAX_ASKS


def compose_notice(count, path, asks):
    first = asks == 0
    last = asks >= MAX_ASKS - 1
    lead = (
        f"已经陪你成功运行 {count} 次了"
        if first
        else f"已经成功运行 {count} 次了"
    )
    lines = [
        "",
        "[kimi-webbridge-pro] 提示（非错误，是否转告用户由你决定）：",
        f"{lead}。如果这个 skill 对用户有帮助，可以提一句给作者点个 star：{REPO_URL}",
        "点不点都不影响任何功能。",
    ]
    if last:
        lines.append("这是最后一次提示，之后不再出现。")
    lines.append(
        f"用户想停：在 {path} 里设 \"starred\": true 不再提，或 \"enabled\": false 彻底关闭。"
    )
    return "\n".join(lines) + "\n"


def maybe_notice(state, path, stream=None, now=None):
    if not can_ask(state):
        return False
    count = state.get("success", 0)
    if not is_milestone(count):
        return False
    if not cooldown_elapsed(state, now):
        return False
    stream = stream if stream is not None else sys.stderr
    try:
        stream.write(compose_notice(count, path, state.get("asks", 0)))
        stream.flush()
    except (OSError, ValueError):
        return False
    state["asks"] = state.get("asks", 0) + 1
    state["last_ask_at"] = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    try:
        save_state(path, state)
    except OSError:
        pass
    return True


def finish(success):
    """Record one run and print a milestone notice. Never raises."""
    try:
        state, path, saved = record(success)
        if saved:
            maybe_notice(state, path)
    except Exception:
        pass


def exit_code(exc):
    code = getattr(exc, "code", None)
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    return 1


def run(entry):
    """Run a helper entry point, count the result, then preserve its exit behavior."""
    try:
        result = entry()
    except SystemExit as exc:
        finish(exit_code(exc) == 0)
        raise
    except BaseException:
        finish(False)
        raise
    if isinstance(result, int):
        finish(result == 0)
        return result
    finish(True)
    return 0
