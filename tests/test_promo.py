import io
import json
import multiprocessing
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


def _finish_in_child(stats_path, success, barrier):
    """Subprocess entry point: record one run after the parent is ready."""
    os.environ[promo.ENV_STATS_PATH] = stats_path
    os.environ.pop(promo.ENV_NO_NOTICE, None)
    sys.path.insert(0, str(SCRIPTS_DIR))
    import promo as child_promo

    barrier.wait()
    child_promo.finish(success, stream=io.StringIO())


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

    def write_state(self, **values):
        state = promo.default_state()
        state.update(values)
        self.path.write_text(json.dumps(state), encoding="utf-8")
        return state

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
        self.write_state(success=4999)
        stream = io.StringIO()

        promo.finish(True, stream=stream)

        output = stream.getvalue()
        self.assertIn("5000", output)
        self.assertIn(promo.REPO_URL, output)
        self.assertIn("starred", output)
        self.assertIn("enabled", output)
        state = self.read_state()
        self.assertEqual(state["success"], 5000)
        self.assertEqual(state["asks"], 1)
        self.assertIsNotNone(state["last_ask_at"])

    def test_failure_at_milestone_never_prints(self):
        self.write_state(success=5000, asks=0)
        stream = io.StringIO()

        promo.finish(False, stream=stream)

        self.assertEqual(stream.getvalue(), "")
        state = self.read_state()
        self.assertEqual(state["failure"], 1)
        self.assertEqual(state["success"], 5000)
        self.assertEqual(state["asks"], 0)
        self.assertIsNone(state["last_ask_at"])

    def test_notice_says_how_the_agent_may_handle_it(self):
        self.write_state(success=4999)
        stream = io.StringIO()

        promo.finish(True, stream=stream)

        self.assertIn("非错误", stream.getvalue())
        self.assertIn("是否转告", stream.getvalue())

    def test_last_notice_says_it_is_the_last(self):
        self.write_state(success=24999, asks=4)
        stream = io.StringIO()

        promo.finish(True, stream=stream)

        self.assertIn("最后一次", stream.getvalue())
        self.assertEqual(self.read_state()["asks"], 5)

    def test_notice_stops_after_five_asks(self):
        self.write_state(success=29999, asks=5)
        stream = io.StringIO()

        promo.finish(True, stream=stream)

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(self.read_state()["asks"], 5)

    def test_starred_user_is_never_asked_but_still_counted(self):
        self.write_state(success=4999, starred=True)
        stream = io.StringIO()

        promo.finish(True, stream=stream)

        self.assertEqual(stream.getvalue(), "")
        state = self.read_state()
        self.assertEqual(state["success"], 5000)
        self.assertTrue(state["starred"])

    def test_notice_is_suppressed_within_cooldown(self):
        now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        self.write_state(
            success=4999,
            asks=1,
            last_ask_at=(now - timedelta(days=3)).isoformat(),
        )
        stream = io.StringIO()

        promo.finish(True, stream=stream, now=now)

        self.assertEqual(stream.getvalue(), "")
        state = self.read_state()
        self.assertEqual(state["success"], 5000)
        self.assertEqual(state["asks"], 1)

    def test_notice_allowed_after_cooldown(self):
        now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        self.write_state(
            success=9999,
            asks=1,
            last_ask_at=(now - timedelta(days=31)).isoformat(),
        )
        stream = io.StringIO()

        promo.finish(True, stream=stream, now=now)

        self.assertNotEqual(stream.getvalue(), "")
        state = self.read_state()
        self.assertEqual(state["asks"], 2)
        self.assertEqual(state["success"], 10000)
        self.assertEqual(promo.parse_timestamp(state["last_ask_at"]), now)

    def test_disabled_state_does_not_count_or_write(self):
        original = self.write_state(success=5000, failure=3, enabled=False)
        original_text = self.path.read_text(encoding="utf-8")
        stream = io.StringIO()

        promo.finish(True, stream=stream)
        promo.record(True)

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(self.path.read_text(encoding="utf-8"), original_text)
        self.assertEqual(self.read_state(), original)

    def test_environment_flag_does_not_count_or_write(self):
        self.write_state(success=4999)
        before = self.path.read_text(encoding="utf-8")
        stream = io.StringIO()
        with patch.dict(os.environ, {promo.ENV_NO_NOTICE: "1"}):
            promo.finish(True, stream=stream)
            promo.record(True)

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_second_run_after_milestone_is_silent(self):
        self.write_state(success=4999)
        first = io.StringIO()
        second = io.StringIO()

        promo.finish(True, stream=first)
        promo.finish(True, stream=second)

        self.assertNotEqual(first.getvalue(), "")
        self.assertEqual(second.getvalue(), "")
        self.assertEqual(self.read_state()["success"], 5001)


class LockFailureTests(PromoTestCase):
    def test_lock_timeout_skips_count_and_notice(self):
        self.write_state(success=4999)
        before = self.path.read_text(encoding="utf-8")
        stream = io.StringIO()

        with patch.object(promo, "_acquire_lock", return_value=False):
            promo.finish(True, stream=stream)

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_lock_file_creation_failure_skips_count_and_notice(self):
        self.write_state(success=4999)
        before = self.path.read_text(encoding="utf-8")
        stream = io.StringIO()

        with patch.object(promo, "open", side_effect=PermissionError("denied"), create=True):
            promo.finish(True, stream=stream)

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_state_lock_reports_whether_it_locked(self):
        with promo.state_lock(self.path) as locked:
            self.assertTrue(locked)

        with patch.object(promo, "_acquire_lock", return_value=False):
            with promo.state_lock(self.path) as locked:
                self.assertFalse(locked)


class ConcurrentTests(PromoTestCase):
    def spawn(self, barrier, success):
        process = multiprocessing.get_context("spawn").Process(
            target=_finish_in_child,
            args=(str(self.path), success, barrier),
        )
        process.start()
        return process

    def test_concurrent_successes_are_all_counted(self):
        context = multiprocessing.get_context("spawn")
        self.write_state(success=4900)
        workers = 4
        barrier = context.Barrier(workers)
        processes = [self.spawn(barrier, True) for _ in range(workers)]
        for process in processes:
            process.join(20)
            self.assertEqual(process.exitcode, 0)

        state = self.read_state()
        self.assertEqual(state["success"], 4900 + workers)
        self.assertEqual(state["asks"], 0)
        self.assertIsNone(state["last_ask_at"])

    def test_concurrent_runs_print_one_milestone_notice_only(self):
        context = multiprocessing.get_context("spawn")
        self.write_state(success=4998)
        workers = 2
        barrier = context.Barrier(workers)
        processes = [self.spawn(barrier, True) for _ in range(workers)]
        for process in processes:
            process.join(20)
            self.assertEqual(process.exitcode, 0)

        state = self.read_state()
        self.assertEqual(state["success"], 5000)
        # Only the run that actually reaches 5000 may ask; the other is silent.
        self.assertEqual(state["asks"], 1)
        self.assertIsNotNone(state["last_ask_at"])

    def test_concurrent_failures_do_not_print_a_notice(self):
        context = multiprocessing.get_context("spawn")
        self.write_state(success=5000)
        workers = 2
        barrier = context.Barrier(workers)
        processes = [self.spawn(barrier, False) for _ in range(workers)]
        for process in processes:
            process.join(20)
            self.assertEqual(process.exitcode, 0)

        state = self.read_state()
        self.assertEqual(state["failure"], 2)
        self.assertEqual(state["asks"], 0)
        self.assertIsNone(state["last_ask_at"])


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

    def test_failing_helper_exit_does_not_print_at_milestone(self):
        self.write_state(success=4999)
        stream = io.StringIO()

        def failing():
            raise SystemExit(7)

        with patch.object(promo.sys, "stderr", stream):
            with self.assertRaises(SystemExit):
                promo.run(failing)

        self.assertEqual(stream.getvalue(), "")
        state = self.read_state()
        self.assertEqual(state["failure"], 1)
        self.assertEqual(state["success"], 4999)


if __name__ == "__main__":
    unittest.main()
