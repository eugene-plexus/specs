"""Row 8 check 9 (Reach's own restart) says what it saw when no new listener came (specs#153)."""

import ast
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SOURCE = Path(__file__).with_name("row8-macos-daemon-acceptance.py")
NAMES = {"restart_trail", "session_token", "restart_diagnosis"}


def load(**extra):
    """The restart helpers alone: the script needs macOS at import (os.getuid)."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    body = [ast.parse("from __future__ import annotations").body[0]]
    body += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    namespace = {
        "re": re,
        "LABEL": "com.eugeneplexus.agent",
        "PORT": 18279,
        "AGENT_LOG": Path("/usr/local/eugene-plexus/logs/agent.log"),
        **extra,
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace


POLL = '2026-12-11T19:02:29.724Z [agent] INFO httpx: HTTP Request: GET http://127.0.0.1:8089/healthz "HTTP/1.1 200 OK"'
SERVED = '2026-12-11T19:02:30.000Z [agent] INFO:     127.0.0.1:50000 - "GET /v1/node HTTP/1.1" 200 OK'
SAID = "2026-12-11T19:02:06.100Z [agent] INFO:     Shutting down"


class RestartTests(unittest.TestCase):
    def test_trail_keeps_what_the_agent_said_and_drops_the_polls(self):
        before = "old line\n"
        log = before + "\n".join([POLL, SAID, SERVED, POLL, "", "restarting this agent through launchd"])
        trail = load()["restart_trail"](log, len(before))
        self.assertEqual(trail, [SAID, "restarting this agent through launchd"])

    def test_trail_leaves_out_what_was_there_before_the_restart(self):
        log = "said before the restart\n" + SAID
        self.assertEqual(load()["restart_trail"](log, len("said before the restart\n")), [SAID])

    def test_trail_is_the_last_lines_only(self):
        log = "\n".join(f"line {n}" for n in range(100))
        trail = load()["restart_trail"](log, 0, limit=5)
        self.assertEqual(trail, [f"line {n}" for n in range(95, 100)])

    def test_a_failed_sign_in_keeps_the_token_already_held(self):
        token = load()["session_token"]
        self.assertEqual(token("could not connect: [Errno 61]", "held"), "held")
        self.assertEqual(token(None, "held"), "held")
        self.assertEqual(token({"error": "locked"}, "held"), "held")
        self.assertEqual(token({"sessionToken": "new"}, "held"), "new")

    def test_diagnosis_names_the_old_process_the_job_and_the_log(self):
        launchd = "\tstate = running\n\tpid = 8687\n\tlast exit code = (never exited)\n\tprogram = /x\n"

        def sudo(*argv, timeout=0):
            if argv[0] == "ps":
                return SimpleNamespace(stdout="8687 1 S 00:31 python -m eugene_plexus_agent\n")
            return SimpleNamespace(stdout=launchd)

        namespace = load(
            sudo=Mock(side_effect=sudo),
            listener_pids=Mock(return_value=[]),
            root_read=Mock(return_value="before\n" + POLL + "\n" + SAID + "\n"),
        )
        got = namespace["restart_diagnosis"](8687, len("before\n"))
        self.assertEqual(got["listeners"], [])
        self.assertIn("8687 1 S", got["old process"])
        self.assertEqual(got["launchd"], ["state = running", "pid = 8687", "last exit code = (never exited)"])
        self.assertEqual(got["agent log since the restart"], [SAID])


if __name__ == "__main__":
    unittest.main()
