import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


SCRIPTS_DIR = Path(__file__).parents[1] / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import promo  # noqa: E402


class PromoTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "stats.json"
        env = patch.dict(
            os.environ,
            {promo.ENV_STATS_PATH: str(self.path), promo.ENV_NO_NOTICE: ""},
        )
        env.start()
        self.addCleanup(env.stop)

    def read_state(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def build_state(self, success, **overrides):
        state = promo.default_state()
        state["success"] = success
        state.update(overrides)
        return state


class MilestoneTests(PromoTestCase):
    def test_milestones_are_multiples_of_5000(self):
        for count in (5000, 10000, 15000):
            with self.subTest(count=count):
                self.assertTrue(promo.is_milestone(count))

    def test_non_milestones(self):
        for count in (0, 1, 100, 1000, 4999, 5001, 9999):
            with self.subTest(count=count):
                self.assertFalse(promo.is_milestone(count))

    def test_invalid_values_are_not_milestones(self):
        for value in (-5000, None, "5000", 5000.0, True):
            with self.subTest(value=value):
                self.assertFalse(promo.is_milestone(value))


class RecordTests(PromoTestCase):
    def test_record_counts_success_and_failure(self):
        promo.record(True)
        promo.record(True)
        promo.record(False)

        state = self.read_state()
        self.assertEqual(state["success"], 2)
        self.assertEqual(state["failure"], 1)
        self.assertIsNotNone(state["last_run"])

    def test_record_refuses_to_overwrite_unreadable_state(self):
        self.path.write_text("not json", encoding="utf-8")

        state, _, saved = promo.record(True)

        self.assertFalse(saved)
        self.assertEqual(state["success"], 1)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "not json")

    def test_legacy_last_notice_at_is_reused(self):
        legacy = {"version": 1, "success": 10, "last_notice_at": "2026-11-01T00:00:00+00:00"}
        self.path.write_text(json.dumps(legacy), encoding="utf-8")

        state, writable = promo.load_state(self.path)

        self.assertTrue(writable)
        self.assertEqual(state["last_ask_at"], "2026-11-01T00:00:00+00:00")


class NoticeTests(PromoTestCase):
    def test_notice_prints_on_milestone(self):
        state = self.build_state(5000)
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertTrue(shown)
        output = stream.getvalue()
        self.assertIn("5000", output)
        self.assertIn(promo.REPO_URL, output)
        self.assertIn("starred", output)
        self.assertIn("enabled", output)
        self.assertEqual(state["asks"], 1)

    def test_notice_says_how_the_agent_may_handle_it(self):
        state = self.build_state(5000)
        stream = io.StringIO()

        promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertIn("非错误", stream.getvalue())
        self.assertIn("是否转告", stream.getvalue())

    def test_last_notice_says_it_is_the_last(self):
        state = self.build_state(25000, asks=4)
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertTrue(shown)
        self.assertIn("最后一次", stream.getvalue())
        self.assertEqual(state["asks"], 5)

    def test_notice_stops_after_five_asks(self):
        state = self.build_state(30000, asks=5)
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertFalse(shown)
        self.assertEqual(stream.getvalue(), "")

    def test_starred_user_is_never_asked(self):
        state = self.build_state(5000, starred=True)
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertFalse(shown)
        self.assertEqual(stream.getvalue(), "")

    def test_notice_is_suppressed_within_cooldown(self):
        now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        state = self.build_state(
            5000,
            asks=1,
            last_ask_at=(now - timedelta(days=3)).isoformat(),
        )
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=now)

        self.assertFalse(shown)
        self.assertEqual(stream.getvalue(), "")

    def test_notice_allowed_after_cooldown(self):
        now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        state = self.build_state(
            10000,
            asks=1,
            last_ask_at=(now - timedelta(days=31)).isoformat(),
        )
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=now)

        self.assertTrue(shown)
        self.assertEqual(state["asks"], 2)
        self.assertEqual(state["last_ask_at"], now.isoformat(timespec="seconds"))

    def test_disabled_state_suppresses_notice(self):
        state = self.build_state(5000, enabled=False)
        stream = io.StringIO()

        shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertFalse(shown)
        self.assertEqual(stream.getvalue(), "")

    def test_environment_flag_suppresses_notice(self):
        state = self.build_state(5000)
        stream = io.StringIO()
        with patch.dict(os.environ, {promo.ENV_NO_NOTICE: "1"}):
            shown = promo.maybe_notice(state, self.path, stream=stream, now=datetime.now(timezone.utc))

        self.assertFalse(shown)
        self.assertEqual(stream.getvalue(), "")


class RunWrapperTests(PromoTestCase):
    def test_run_records_success(self):
        promo.run(lambda: None)

        state = self.read_state()
        self.assertEqual(state["success"], 1)
        self.assertEqual(state["failure"], 0)

    def test_run_records_failure_and_preserves_exit_code(self):
        def failing():
            raise SystemExit(2)

        with self.assertRaises(SystemExit) as caught:
            promo.run(failing)

        self.assertEqual(caught.exception.code, 2)
        state = self.read_state()
        self.assertEqual(state["failure"], 1)
        self.assertEqual(state["success"], 0)

    def test_run_records_failure_for_unexpected_errors(self):
        def boom():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            promo.run(boom)

        self.assertEqual(self.read_state()["failure"], 1)

    def test_run_returns_int_exit_codes_from_entry(self):
        code = promo.run(lambda: 0)

        self.assertEqual(code, 0)
        self.assertEqual(self.read_state()["success"], 1)


if __name__ == "__main__":
    unittest.main()
