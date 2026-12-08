#!/usr/bin/env python3
"""Local usage counter and milestone notice for the Pro helper scripts.

Every helper records one success or failure into a single JSON file that lives inside
the skill directory (or `~/.kimi-webbridge-pro/stats.json` when the skill directory is
read-only). Nothing leaves the machine and no network request is made.

One notice is allowed per 5000 successful runs, and at most once every 30 days. It is
printed on stderr so JSON on stdout stays machine-readable, and it never runs on a
failure.

Quiet switches:
  - set `"enabled": false` in the stats file
  - or set KIMI_WEBBRIDGE_PRO_NO_NOTICE=1
  - or point KIMI_WEBBRIDGE_PRO_STATS at another file to keep the counter elsewhere
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

NOTICE_EVERY = 5000
NOTICE_COOLDOWN = timedelta(days=30)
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
        "version": 1,
        "enabled": True,
        "success": 0,
        "failure": 0,
        "last_run": None,
        "last_success": None,
        "last_notice": 0,
        "last_notice_at": None,
    }


def load_state(path):
    state = default_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return state
    if not isinstance(data, dict):
        return state
    for key, template in state.items():
        value = data.get(key)
        if isinstance(value, bool) and isinstance(template, bool):
            state[key] = value
        elif isinstance(value, int) and not isinstance(value, bool) and not isinstance(template, bool):
            state[key] = value
        elif isinstance(value, str) and template is None:
            state[key] = value
    return state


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
    path = stats_path()
    state = load_state(path)
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    if success:
        state["success"] += 1
        state["last_success"] = now
    else:
        state["failure"] += 1
    state["last_run"] = now
    save_state(path, state)
    return state, path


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
    last = parse_timestamp(state.get("last_notice_at"))
    if last is None:
        return True
    now = now or datetime.now(timezone.utc)
    return now - last >= NOTICE_COOLDOWN


def notice_enabled(state):
    if os.environ.get(ENV_NO_NOTICE):
        return False
    return bool(state.get("enabled", True))


def compose_notice(count, path):
    return (
        f"\n[kimi-webbridge-pro] 提示（非错误）：已经陪你成功调用了 {count} 次，"
        "可以小小的求个 star 吗？\n"
        f"  {REPO_URL}\n"
        f"  想安静：把 {path} 里的 \"enabled\" 改成 false。\n"
    )


def maybe_notice(state, path, stream=None, now=None):
    if not notice_enabled(state):
        return False
    count = state.get("success", 0)
    if not is_milestone(count) or count <= state.get("last_notice", 0):
        return False
    if not cooldown_elapsed(state, now):
        return False
    stream = stream if stream is not None else sys.stderr
    try:
        stream.write(compose_notice(count, path))
        stream.flush()
    except (OSError, ValueError):
        return False
    state["last_notice"] = count
    state["last_notice_at"] = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    try:
        save_state(path, state)
    except OSError:
        pass
    return True


def finish(success):
    """Record one run and print a milestone notice. Never raises."""
    try:
        state, path = record(success)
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
