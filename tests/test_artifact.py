import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HELPER = [sys.executable, str(Path(__file__).resolve().parents[1] / "skill/scripts/artifact.py")]
# Keep the local usage counter out of the checkout and out of these tests.
ENV = {**os.environ, "KIMI_WEBBRIDGE_PRO_NO_NOTICE": "1"}


class ArtifactTests(unittest.TestCase):
    def test_round_trip_and_accidental_direct_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input file"
            target = Path(directory) / "output file"
            for size in (0, 1, 1024 * 1024 + 1):
                source.write_bytes(os.urandom(size))
                result = subprocess.run(HELPER + ["receive", target, "--"] + HELPER +
                                        ["send-base64", source], capture_output=True, check=True,
                                        env=ENV)
                self.assertEqual(target.read_bytes(), source.read_bytes())
                self.assertTrue(target.samefile(os.fsdecode(result.stdout).strip()))
            for mode in ("send", "send-base64"):
                result = subprocess.run(HELPER + [mode, source], input=b"", capture_output=True,
                                        env=ENV)
                self.assertIn(b"receive", result.stdout + result.stderr)
                self.assertLess(len(result.stdout + result.stderr), 512)

    def test_incomplete_and_failed_transfers_preserve_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "keep"
            target.write_bytes(b"keep")
            for body in ("YWJj", "****", "YWJj\\nsha256:incorrect",
                         "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"):
                command = [sys.executable, "-c", f"input();print('{body}');exit(1)"]
                result = subprocess.run(HELPER + ["receive", target, "--"] + command,
                                        capture_output=True, env=ENV)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(target.read_bytes(), b"keep")
                self.assertEqual(list(target.parent.iterdir()), [target])
