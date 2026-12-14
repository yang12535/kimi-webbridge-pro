"""Protocol compatibility across pre-discovery, mixed and lifecycle runtimes."""

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill" / "scripts"))

import snapshot
import tabs
import wait_for
import webbridge_client

URL = "https://example.test/form?q=secret#private"
TAB = {"url": URL, "tabId": 42, "windowId": 3, "active": False, "title": "申请"}


def reply(**data):
    return {"ok": True, "data": {"success": True, **data}}


class TabTests(unittest.TestCase):
    def run_tabs(self, command, *opts, responses):
        with patch.object(sys, "argv", ["tabs.py", command, "--session", "test", *opts]):
            args = tabs.parse_args()
        with patch.object(tabs, "post_command", side_effect=responses) as self.post:
            return tabs.select(args)

    def calls(self):
        return [(c.args[0], c.args[1]) for c in self.post.call_args_list]

    def test_list_scopes_and_limits_previews(self):
        other = dict(TAB, tabId=44, url="https://example.test.evil/")
        result = self.run_tabs(
            "list",
            "--host",
            "example.test",
            "--limit",
            "1",
            responses=[reply(tabs=[other, TAB, dict(TAB, tabId=77)])],
        )
        self.assertEqual((result["scope"], result["total"]), ("browser", 2))
        self.assertEqual([t["tabId"] for t in result["tabs"]], [42])
        self.assertNotIn("secret", str(result))
        self.assertNotIn("private", str(result))
        self.assertEqual(self.calls(), [("list_browser_tabs", {})])

    def test_exact_attach_keeps_ownership_and_work(self):
        other = dict(TAB, tabId=43, url="https://example.test/other")
        result = self.run_tabs(
            "attach",
            "--url",
            URL,
            responses=[reply(tabs=[other, TAB]), reply(**TAB, borrowed=False, workId="w")],
        )
        self.assertFalse(result["borrowed"])
        self.assertEqual(result["workId"], "w")
        self.assertEqual(self.calls(), [("list_browser_tabs", {}), ("attach_tab", {"tabId": 42})])

    def test_no_implicit_choice_on_duplicates_or_misses(self):
        for options, candidates in [
            (["--url", URL], []),
            (["--url", URL], [TAB, dict(TAB, tabId=43)]),
            (["--tab-id", "43", "--url", URL], [TAB]),
        ]:
            with self.assertRaises(RuntimeError):
                self.run_tabs("attach", *options, responses=[reply(tabs=candidates)])
            self.assertEqual(self.post.call_count, 1)

    def test_tab_changed_after_discovery(self):
        for change in ({"url": "https://example.test/other"}, {"tabId": 88}):
            with self.assertRaisesRegex(RuntimeError, "mismatched"):
                self.run_tabs(
                    "attach", "--tab-id", "42", responses=[reply(tabs=[TAB]), reply(**{**TAB, **change})]
                )

    def test_legacy_scope_and_verified_foreground(self):
        unsupported = tabs.UnsupportedAction("Unknown tool: list_browser_tabs")
        result = self.run_tabs("list", responses=[unsupported, reply(tabs=[])])
        self.assertEqual(result["scope"], "session")
        self.run_tabs(
            "attach", "--url", URL, responses=[tabs.SessionRequired(), reply(tabs=[]), reply(**TAB)]
        )
        self.assertEqual(self.calls()[-1], ("find_tab", {"url": URL, "active": True}))
        self.run_tabs("attach", "--url", URL, responses=[unsupported, reply(tabs=[TAB]), reply(**TAB)])
        self.assertEqual(self.calls()[-1], ("find_tab", {"url": URL}))
        with self.assertRaisesRegex(RuntimeError, "mismatched"):
            self.run_tabs(
                "attach",
                "--url",
                URL,
                responses=[unsupported, reply(tabs=[]), reply(url="https://example.test/", tabId=42)],
            )

    def test_partial_support_checks_the_foreground_identity(self):
        active = dict(TAB, active=True)
        result = self.run_tabs(
            "attach",
            "--url",
            URL,
            responses=[reply(tabs=[active]), tabs.UnsupportedAction(), reply(**active)],
        )
        self.assertEqual(result["via"], "find_tab")
        self.assertEqual(self.calls()[-1], ("find_tab", {"url": URL, "active": True}))

    def test_no_fallback_for_transport_denial_or_stale_tab(self):
        for failure in (RuntimeError("timed out"), RuntimeError("permission denied"), reply(tabs=None)):
            with self.assertRaises(RuntimeError):
                self.run_tabs("attach", "--url", URL, responses=[failure])
            self.assertEqual(self.post.call_count, 1)
        for failure in (RuntimeError("no longer exists"), tabs.UnsupportedAction()):
            with self.assertRaises(RuntimeError):
                self.run_tabs("attach", "--tab-id", "42", responses=[reply(tabs=[TAB]), failure])
            self.assertEqual(self.post.call_count, 2)

    def test_specific_legacy_http_error_only(self):
        error = {"code": "tool_error", "message": 'session "test" has no tab — navigate or find_tab first'}
        for code, session, expected in [
            (502, "test", tabs.SessionRequired),
            (502, "other", RuntimeError),
            (403, "test", RuntimeError),
        ]:
            body = io.BytesIO(json.dumps({"ok": False, "error": error}).encode())
            exc = urllib.error.HTTPError("http://localhost", code, "fail", {}, body)
            with patch("urllib.request.urlopen", side_effect=exc), self.assertRaises(RuntimeError) as caught:
                webbridge_client.post_command("list_browser_tabs", {}, session, "http://localhost", 1)
            self.assertIs(type(caught.exception), expected)

    def test_unsupported_error_is_action_specific(self):
        for message in ["Unknown tool: list_browser_tabs_v2", "denied: Unknown tool: list_browser_tabs"]:
            webbridge_client.check_action_error("list_browser_tabs", "x", message)
        webbridge_client.check_action_error(
            "list_browser_tabs",
            "x",
            {"code": "permission_denied", "message": "Unknown tool: list_browser_tabs"},
        )
        with self.assertRaises(tabs.UnsupportedAction):
            webbridge_client.check_action_error(
                "list_browser_tabs",
                "x",
                {
                    "code": "extension_error",
                    "message": "Unknown tool: list_browser_tabs. Available: find_tab",
                },
            )


class PageTests(unittest.TestCase):
    def capture(self, *options, data):
        with patch.object(sys, "argv", ["snapshot.py", *options]):
            args = snapshot.parse_args()
        with patch.object(snapshot, "post_command", return_value=reply(**data)) as post:
            snapshot.request_snapshot(args)
        return post.call_args.kwargs

    def test_small_snapshot_preserves_handles_without_frame_urls(self):
        compact = snapshot.compact_snapshot(reply(workId="w", frames=[{"frame": "#f1", "url": URL}]), 5, 50)
        self.assertEqual(compact["frames"], [{"frame": "#f1"}])
        self.assertEqual(compact["workId"], "w")

    def test_chunk_requests(self):
        request = self.capture(
            "--mode",
            "aria",
            "--cursor",
            "token",
            "--max-chars",
            "500",
            data={"tree_text": "片段", "continued": True},
        )
        self.assertEqual(request["args"], {"cursor": "token", "format": "aria", "max_chars": 500})
        request = self.capture(
            "--mode",
            "text",
            "--frame",
            "#f2",
            "--start",
            "0",
            data={"text": "content", "frame": "#f2", "complete": False},
        )
        self.assertEqual(request["action"], "read_page")
        self.assertEqual(request["args"], {"frame": "#f2", "max_chars": 4000, "start": 0})
        self.assertEqual(self.capture("--ref", "@e1", data={"tree": []})["args"], {"ref": "@e1"})

    def test_ignored_options_do_not_claim_success(self):
        for opts, data in [
            (["--mode", "aria"], {"tree": []}),
            (["--mode", "aria", "--cursor", "abc"], {"tree_text": "first page"}),
            (["--mode", "text", "--frame", "#f1"], {"text": "main", "complete": True}),
        ]:
            with self.assertRaises(SystemExit):
                self.capture(*opts, data=data)

    def test_native_wait_checks_inner_result(self):
        with patch.object(sys, "argv", ["wait_for.py", "--text-gone", "loading", "--timeout", "2"]):
            args = wait_for.parse_args()
        for data, success in [
            ({"ok": True, "matched": "text_gone"}, True),
            ({"ok": False, "timedOut": True}, False),
        ]:
            with patch.object(wait_for, "post_command", return_value=reply(**data)) as post:
                with patch("sys.stdout", new_callable=io.StringIO) as output:
                    if success:
                        wait_for.native_wait(args)
                    else:
                        with self.assertRaises(SystemExit):
                            wait_for.native_wait(args)
                    self.assertIs(json.loads(output.getvalue())["matched"], success)
                self.assertEqual(
                    post.call_args.args[:2], ("wait", {"text_gone": "loading", "timeout_ms": 2000})
                )

    def test_reject_mixed_conditions_or_continuations(self):
        for module, options in [
            (wait_for, ["--selector", "a", "--title-contains", "title"]),
            (snapshot, ["--mode", "aria", "--ref", "@e1", "--cursor", "abc"]),
            (snapshot, ["--mode", "text", "--max-chars", "60001"]),
        ]:
            argv = patch.object(sys, "argv", ["script", *options])
            with argv, patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                module.parse_args()
