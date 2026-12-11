"""A transient Windows directory lock is not a reason to rerun acceptance."""

import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import ci_cleanup


def locked():
    error = PermissionError("fixture directory is still in use")
    error.winerror = 32
    return error


class FakeProcess:
    """The part of a psutil process that ci_cleanup reads."""

    def __init__(self, pid, name, cwd="/elsewhere", exe="/elsewhere/p.exe", args=()):
        self.pid, self._name, self._cwd, self._exe = pid, name, cwd, exe
        self._args = list(args)
        self.killed = False

    def name(self):
        return self._name

    def cwd(self):
        if self._cwd is None:
            raise PermissionError("access denied")
        return self._cwd

    def exe(self):
        return self._exe

    def cmdline(self):
        return self._args

    def kill(self):
        self.killed = True


class HolderTests(unittest.TestCase):
    root = Path(tempfile.gettempdir()).resolve() / "ep-holder-fixture"

    def test_a_process_with_the_folder_as_its_directory_or_program_is_named(self):
        by_cwd = FakeProcess(11, "driver.exe", cwd=str(self.root))
        by_exe = FakeProcess(12, "py.exe", exe=str(self.root / "venv" / "py.exe"))
        by_args = FakeProcess(13, "python.exe", args=["-m", str(self.root / "x.yaml")])
        unrelated = FakeProcess(14, "other.exe")
        unreadable = FakeProcess(15, "system.exe", cwd=None)
        found = ci_cleanup.holders(
            self.root, [by_cwd, by_exe, by_args, unrelated, unreadable]
        )
        self.assertEqual([item["pid"] for item in found], [11, 12, 13])
        text = ci_cleanup.describe(found)
        self.assertIn("pid 11 driver.exe", text)
        self.assertIn(f"cwd={self.root}", text)

    def test_this_process_is_never_a_holder(self):
        mine = FakeProcess(os.getpid(), "python.exe", cwd=str(self.root))
        self.assertEqual(ci_cleanup.holders(self.root, [mine]), [])

    def test_a_holder_that_exits_inside_the_window_passes_and_is_named(self):
        holder = FakeProcess(21, "driver.exe", cwd=str(self.root))
        rounds = [[holder], [holder], []]
        output = io.StringIO()
        with patch.object(ci_cleanup.time, "sleep"), redirect_stdout(output):
            ci_cleanup.wait_for_holders(self.root, 30, lambda: rounds.pop(0))
        self.assertIn("pid 21 driver.exe", output.getvalue())
        self.assertFalse(holder.killed)

    def test_a_holder_that_stays_fails_names_it_and_is_killed(self):
        holder = FakeProcess(22, "driver.exe", cwd=str(self.root))
        with (
            patch.object(ci_cleanup.time, "sleep"),
            patch.object(ci_cleanup.time, "perf_counter", side_effect=[0, 31]),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(AssertionError, r"pid 22 driver\.exe"):
                ci_cleanup.wait_for_holders(self.root, 30, [holder])
        self.assertTrue(holder.killed)

    def test_no_holder_returns_at_once(self):
        with patch.object(ci_cleanup.time, "sleep") as sleep:
            ci_cleanup.wait_for_holders(self.root, 30, [])
        sleep.assert_not_called()

    def test_a_folder_that_stays_locked_names_its_holder_and_fails_after_30_s(self):
        directory = Mock()
        directory.name = tempfile.gettempdir()
        directory.cleanup.side_effect = locked()
        owned = Path(directory.name).resolve()
        holder = FakeProcess(23, "driver.exe", cwd=str(owned))
        output = io.StringIO()
        with (
            patch.object(ci_cleanup.time, "sleep"),
            patch.object(ci_cleanup.time, "perf_counter", side_effect=[0, 11, 31]),
            patch.object(
                ci_cleanup, "holders", return_value=ci_cleanup.holders(owned, [holder])
            ),
            redirect_stdout(output),
        ):
            with self.assertRaises(PermissionError):
                ci_cleanup.cleanup(directory, owned)
        self.assertIn("Held by: pid 23 driver.exe", output.getvalue())

    def test_a_named_holder_gets_longer_than_an_unnamed_lock(self):
        # specs#140: a hidden child's console host outlasts it by many seconds
        # and holds the child's folder; 10 s was too short for it.
        directory = Mock()
        directory.name = tempfile.gettempdir()
        directory.cleanup.side_effect = [locked(), locked(), None]
        owned = Path(directory.name).resolve()
        holder = FakeProcess(24, "conhost.exe", cwd=str(owned))
        with (
            patch.object(ci_cleanup.time, "sleep"),
            patch.object(ci_cleanup.time, "perf_counter", side_effect=[0, 12, 20]),
            patch.object(
                ci_cleanup, "holders", side_effect=[ci_cleanup.holders(owned, [holder])] * 2
            ),
            redirect_stdout(io.StringIO()),
        ):
            ci_cleanup.cleanup(directory, owned)
        self.assertEqual(directory.cleanup.call_count, 3)


class CleanupTests(unittest.TestCase):
    def test_transient_sharing_violation_is_named_then_cleanup_finishes(self):
        directory = Mock(name="temporary directory")
        directory.name = tempfile.gettempdir()
        directory.cleanup.side_effect = [locked(), None]
        output = io.StringIO()
        with (
            patch.object(ci_cleanup.time, "sleep"),
            patch.object(ci_cleanup, "holders", return_value=[]),
            redirect_stdout(output),
        ):
            ci_cleanup.cleanup(directory, Path(directory.name).resolve())
        self.assertEqual(directory.cleanup.call_count, 2)
        self.assertIn("fixture directory is still in use", output.getvalue())

    def test_persistent_lock_still_fails(self):
        directory = Mock()
        directory.name = tempfile.gettempdir()
        directory.cleanup.side_effect = locked()
        with (
            patch.object(ci_cleanup.time, "perf_counter", side_effect=[0, 11]),
            patch.object(ci_cleanup, "holders", return_value=[]),
            redirect_stdout(io.StringIO()) as output,
        ):
            with self.assertRaises(PermissionError):
                ci_cleanup.cleanup(directory, Path(directory.name).resolve())
        self.assertIn("no process names the folder", output.getvalue())

    def test_other_errors_are_not_retried(self):
        directory = Mock()
        directory.name = tempfile.gettempdir()
        directory.cleanup.side_effect = PermissionError("access denied")
        with self.assertRaisesRegex(PermissionError, "access denied"):
            ci_cleanup.cleanup(directory, Path(directory.name).resolve())
        self.assertEqual(directory.cleanup.call_count, 1)

    def test_changed_directory_target_is_never_cleaned(self):
        directory = Mock()
        directory.name = tempfile.gettempdir()
        with self.assertRaisesRegex(RuntimeError, "target changed"):
            ci_cleanup.cleanup(directory, Path(directory.name).resolve() / "different")
        directory.cleanup.assert_not_called()

    def test_finalizer_cannot_bypass_a_refused_cleanup(self):
        factory = tempfile.TemporaryDirectory
        created = []

        def capture(**kwargs):
            directory = factory(**kwargs)
            created.append(directory)
            return directory

        try:
            with (
                patch.object(
                    ci_cleanup.tempfile, "TemporaryDirectory", side_effect=capture
                ),
                patch.object(
                    ci_cleanup, "cleanup", side_effect=RuntimeError("target changed")
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "target changed"):
                    with ci_cleanup.temporary_directory(prefix="ep-cleanup-guard-"):
                        pass
            created[0]._finalizer()  # simulate collection after the guard refused
            self.assertTrue(Path(created[0].name).exists())
        finally:
            for directory in created:
                directory.cleanup()

    @unittest.skipUnless(os.name == "nt", "Windows cwd locking")
    def test_real_child_releases_directory_before_cleanup_completes(self):
        process = None
        timer = None
        try:
            with ci_cleanup.temporary_directory(prefix="ep-cleanup-test-") as folder:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        "import sys; print('ready', flush=True); sys.stdin.readline()",
                    ],
                    cwd=folder,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                self.assertEqual(process.stdout.readline().strip(), "ready")
                timer = threading.Timer(0.5, lambda: process.communicate("exit\n"))
                timer.start()
            self.assertFalse(Path(folder).exists())
        finally:
            if timer is not None:
                timer.join(timeout=5)
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
