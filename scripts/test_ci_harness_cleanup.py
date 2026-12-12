"""The agent's children get a bounded wait of their own after the agent exits."""

import ast
import contextlib
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock


class HarnessCleanupTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).with_name("harness-acceptance.py")
        tree = ast.parse(source.read_text(encoding="utf-8"))
        cls = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "Run"
        )
        methods = [
            node
            for node in cls.body
            if isinstance(node, ast.FunctionDef)
            and node.name in {"stops_by_the_file", "kill_family", "_clients_now"}
        ]
        for node in methods:
            node.decorator_list = []  # the staticmethod wrapper is not under test
        self.child = Mock(pid=123)
        self.child.children.return_value = []
        self.child.ppid.return_value = 42
        self.child.create_time.return_value = 2.0
        self.psutil = Mock(Error=RuntimeError, STATUS_ZOMBIE="zombie")
        self.psutil.NoSuchProcess = ProcessLookupError
        self.psutil.process_iter.return_value = []
        parent = self.psutil.Process.return_value
        parent.pid = 42
        parent.ppid.return_value = 1
        parent.create_time.return_value = 1.0
        parent.children.return_value = [self.child]
        self.clock = Mock()
        self.clock.perf_counter.side_effect = [0, 2, 4]
        namespace = {
            "psutil": self.psutil,
            "time": self.clock,
            "subprocess": subprocess,
            "contextlib": contextlib,
            "os": os,
            "sys": sys,
            "Failed": RuntimeError,
            "STOP_WITHIN_SECONDS": 15,
            "FAMILY_EXIT_SECONDS": 15,
        }
        exec(
            compile(
                ast.Module(
                    body=[
                        ast.parse("from __future__ import annotations").body[0],
                        *[
                            node for node in tree.body
                            if (
                                isinstance(node, ast.FunctionDef)
                                and node.name
                                in {"descendants", "processes_since", "console_clients"}
                            )
                            or (
                                isinstance(node, ast.Assign)
                                and getattr(node.targets[0], "id", "") == "CONSOLE_PROBE"
                            )
                        ],
                        *methods,
                    ],
                    type_ignores=[],
                ),
                str(source),
                "exec",
            ),
            namespace,
        )
        self.namespace = namespace
        self.stop = namespace["stops_by_the_file"]
        self.kill_family = namespace["kill_family"]
        self.run = SimpleNamespace(
            proc=Mock(pid=42, returncode=0),
            root=MagicMock(),
            kill_family=Mock(),
            _name=lambda process: "conhost.exe",
            _clients_now=namespace["_clients_now"],
        )
        namespace["console_clients"] = Mock(return_value="probe 900 clients 123 42")

    def test_child_exiting_after_one_second_but_within_budget_is_not_a_leak(self):
        self.psutil.wait_procs.return_value = ([self.child], [])
        self.assertIn("none left", self.stop(self.run))
        self.psutil.wait_procs.assert_called_once_with([self.child], timeout=15)
        self.child.kill.assert_not_called()

    def test_slow_agent_exit_does_not_take_the_childrens_wait(self):
        # specs#144: on a slow Windows runner the agent's own exit used the
        # stop budget, and the agent's console host had no time left to go.
        self.clock.perf_counter.side_effect = [0, 14.9, 29.9]
        self.psutil.wait_procs.return_value = ([self.child], [])
        self.assertIn("none left", self.stop(self.run))
        self.psutil.wait_procs.assert_called_once_with([self.child], timeout=15)

    def test_leak_after_a_slow_agent_exit_still_fails_and_says_when(self):
        self.clock.perf_counter.side_effect = [0, 14.9, 29.9]
        self.psutil.wait_procs.return_value = ([], [self.child])
        with self.assertRaisesRegex(
            RuntimeError,
            r"123 conhost\.exe \(the agent exited 14\.9 s after the stop file; "
            r"the family then had 15 s\)",
        ):
            self.stop(self.run)
        self.child.kill.assert_called_once_with()

    def test_child_alive_at_deadline_still_fails_and_is_cleaned(self):
        self.psutil.wait_procs.return_value = ([], [self.child])
        with self.assertRaisesRegex(
            RuntimeError, "left running after the stop: 123 conhost.exe"
        ):
            self.stop(self.run)
        self.psutil.wait_procs.assert_called_once_with([self.child], timeout=15)
        self.child.kill.assert_called_once_with()

    def test_reused_intermediate_pid_does_not_claim_an_unrelated_process(self):
        alien = Mock(pid=456)
        # psutil's recursive walk checks every age against the root. A stale
        # PPID can therefore admit a process newer than the root but older
        # than its alleged immediate parent. Direct children() rejects it.
        self.psutil.Process.return_value.children.side_effect = (
            lambda recursive=False: [self.child, alien] if recursive else [self.child]
        )
        self.psutil.wait_procs.side_effect = (
            lambda family, timeout: ([self.child], [alien] if alien in family else [])
        )
        self.assertIn("none left", self.stop(self.run))
        self.psutil.wait_procs.assert_called_once_with([self.child], timeout=15)
        alien.kill.assert_not_called()

    def test_real_grandchild_is_still_checked(self):
        grandchild = Mock(pid=456)
        grandchild.children.return_value = []
        grandchild.ppid.return_value = 123
        grandchild.create_time.return_value = 3.0
        self.psutil.Process.return_value.children.side_effect = (
            lambda recursive=False: [self.child, grandchild] if recursive else [self.child]
        )
        self.child.children.return_value = [grandchild]
        self.psutil.wait_procs.return_value = ([self.child], [grandchild])
        with self.assertRaisesRegex(RuntimeError, "456 conhost.exe"):
            self.stop(self.run)
        grandchild.kill.assert_called_once_with()

    def test_emergency_cleanup_also_avoids_the_unrelated_process(self):
        alien = Mock(pid=456)
        self.psutil.Process.return_value.children.side_effect = (
            lambda recursive=False: [self.child, alien] if recursive else [self.child]
        )
        self.kill_family(self.run)
        self.child.kill.assert_called_once_with()
        self.run.proc.kill.assert_called_once_with()
        alien.kill.assert_not_called()

    def test_child_disappearing_during_capture_does_not_abort_shutdown(self):
        self.child.children.side_effect = ProcessLookupError
        self.psutil.wait_procs.return_value = ([self.child], [])
        self.assertIn("none left", self.stop(self.run))

    def test_parent_reused_during_capture_does_not_claim_new_children(self):
        self.psutil.Process.return_value.is_running.return_value = False
        self.kill_family(self.run)
        self.child.kill.assert_not_called()

    def test_child_exiting_during_final_status_check_is_gone(self):
        self.child.status.side_effect = ProcessLookupError
        self.psutil.wait_procs.return_value = ([], [self.child])
        self.assertIn("none left", self.stop(self.run))
        self.child.kill.assert_not_called()

    def test_a_leak_names_what_else_started_since_the_agent_and_its_console(self):
        # specs#144: conhost 1192 outlived an agent that exited in 0.9 s by
        # more than 15 s. Say what kept the console, not only what is left.
        orphan = Mock(pid=777)
        orphan.create_time.return_value = 3.5
        orphan.ppid.return_value = 555
        orphan.name.return_value = "powershell.exe"
        orphan.cmdline.return_value = ["powershell.exe", "-NoProfile", "-Command", "sleep"]
        self.child.cmdline.return_value = ["conhost.exe", "0x4"]
        older = Mock(pid=9)
        older.create_time.return_value = 0.5
        older.ppid.return_value = 1
        self.psutil.process_iter.return_value = [older, self.child, orphan]
        self.psutil.Error = RuntimeError
        self.psutil.Process.side_effect = lambda pid: (
            self.psutil.Process.return_value
            if pid in (42, 123)
            else (_ for _ in ()).throw(RuntimeError("no such process"))
        )
        self.psutil.wait_procs.return_value = ([], [self.child])
        with self.assertRaises(RuntimeError) as caught:
            self.stop(self.run)
        message = str(caught.exception)
        self.assertIn("Console clients before the stop: probe 900 clients 123 42", message)
        self.assertIn("Console clients now: through pid 123", message)
        self.assertIn("pid 777", message)
        self.assertIn("powershell.exe (parent 555 gone)", message)
        self.assertIn("-NoProfile", message)
        self.assertNotIn("pid 9 ", message)  # older than the agent

    def test_every_stop_prints_what_is_running_beside_the_agent(self):
        # A passing run must show an extra console client by name too.
        extra = Mock(pid=888)
        extra.create_time.return_value = 2.5
        extra.ppid.return_value = 42
        extra.name.return_value = "netsh.exe"
        extra.cmdline.return_value = ["netsh.exe", "advfirewall"]
        self.psutil.process_iter.return_value = [extra]
        self.psutil.Error = RuntimeError
        self.psutil.Process.side_effect = None
        self.psutil.wait_procs.return_value = ([self.child], [])
        import io
        from contextlib import redirect_stdout

        out = io.StringIO()
        with redirect_stdout(out):
            self.stop(self.run)
        self.assertIn("shutdown processes since the agent started: pid 888", out.getvalue())
        self.assertIn("netsh.exe (parent 42", out.getvalue())

    def test_the_console_is_asked_through_a_client_that_is_still_alive(self):
        self.psutil.pid_exists.side_effect = lambda pid: pid == 42
        said = self.run._clients_now("probe 900 clients 123 42")
        self.assertEqual(said, "through pid 42: probe 900 clients 123 42")
        self.psutil.pid_exists.side_effect = lambda pid: False
        self.assertIn(
            "none of the earlier clients is alive",
            self.run._clients_now("probe 900 clients 123 42"),
        )


if __name__ == "__main__":
    unittest.main()
