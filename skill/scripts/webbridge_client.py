import http.client
import json
import re
import sys
import urllib.error
import urllib.request


class UnsupportedAction(RuntimeError):
    """The connected runtime explicitly rejected the requested action name."""


class SessionRequired(RuntimeError):
    """Legacy daemon requires a bound tab even for browser discovery."""


def check_action_error(action, session, error):
    message = error.get("message") if isinstance(error, dict) else error
    if not isinstance(message, str):
        return
    if isinstance(error, dict) and error.get("code") not in (
        None, "extension_error", "tool_error", "unknown_tool", "unknown_action"
    ):
        return
    if re.match(rf"^unknown (?:tool|action):\s*{re.escape(action)}(?:[.\s]|$)", message, re.IGNORECASE):
        raise UnsupportedAction(message)
    # v1.11.6 rejects this before forwarding it to the extension on a fresh session.
    if (action == "list_browser_tabs" and isinstance(error, dict)
            and error.get("code") == "tool_error"
            and message == f'session "{session}" has no tab — navigate or find_tab first'):
        raise SessionRequired(message)


def configure_utf8_output():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", newline="\n")


def post_command(action, args, session, daemon_url, timeout):
    body = {"action": action, "args": args}
    if session:
        body["session"] = session

    request = urllib.request.Request(
        f"{daemon_url}/command",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                result = json.load(response)
            except (ValueError, UnicodeError, http.client.IncompleteRead) as error:
                raise RuntimeError(f"WebBridge returned a malformed response: {error}") from error
    except urllib.error.HTTPError as error:
        try:
            try:
                payload = error.read()
                detail = ""
            except http.client.IncompleteRead as read_error:
                payload = read_error.partial or b""
                detail = " (response body was truncated)"
            except (TimeoutError, OSError) as read_error:
                payload = b""
                detail = f" (unable to read response body: {read_error})"
        finally:
            error.close()
        message = payload.decode("utf-8", errors="replace")
        if error.code == 502 and not detail:
            try:
                envelope = json.loads(message)
            except ValueError:
                envelope = None
            if isinstance(envelope, dict) and envelope.get("ok") is False:
                check_action_error(action, session, envelope.get("error"))
        raise RuntimeError(f"WebBridge HTTP {error.code}: {message}{detail}") from error
    except TimeoutError as error:
        raise RuntimeError(f"WebBridge request timed out: {error}") from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise RuntimeError(f"WebBridge request timed out: {error.reason}") from error
        raise RuntimeError(f"WebBridge request failed: {error.reason}") from error
    except OSError as error:
        raise RuntimeError(f"WebBridge request failed: {error}") from error

    if not isinstance(result, dict):
        raise RuntimeError("WebBridge returned a malformed response: expected a JSON object.")
    if result.get("ok") is False:
        error = result.get("error") or "Kimi WebBridge command failed."
        check_action_error(action, session, error)
        raise RuntimeError(error)
    return result
