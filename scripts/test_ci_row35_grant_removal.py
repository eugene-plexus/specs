"""Row 35 step 6, a grant removed from the service (specs#154).

The agent's tray channel follows the service's DACL every REFRESH_SECONDS, so
after `sc sdset` a caller is refused either by the agent's own check (the pipe
still admits her) or already at the pipe (it has followed, and the body is
empty). A run that took only the first as a pass failed when the second came.
"""

import ast
import re
import unittest
from pathlib import Path

SOURCE = Path(__file__).with_name("row35-tray-pause-acceptance.py")
NAMES = {"refusal_gate", "sabotaged_tray_source"}

MAY_STOP = (
    "def may_stop(dacl, token):\n"
    '    """Windows\' own `AccessCheck`: may this token stop a service with this DACL?"""\n'
    "    return check(dacl, token)\n"
)
TRAY = "REFRESH_SECONDS = 3.0\n\n" + MAY_STOP


class Failed(AssertionError):
    pass


def load():
    """The pure helpers alone: the script imports Windows modules at its top."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    body = [ast.parse("from __future__ import annotations").body[0]]
    body += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    namespace = {"Failed": Failed, "re": re}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace


class GrantRemovalTests(unittest.TestCase):
    def test_a_refusal_at_the_pipe_is_a_refusal(self):
        answer = {"status": "denied", "why": "This account may not pause models on this machine.", "body": {}}
        self.assertEqual(load()["refusal_gate"](answer), "the pipe, which had already followed the change")

    def test_a_refusal_by_the_agents_own_check_is_a_refusal(self):
        answer = {"status": "denied", "body": {"ok": False, "denied": True}}
        self.assertEqual(load()["refusal_gate"](answer), "the agent's own check")

    def test_an_answer_is_no_refusal(self):
        for status in ("ok", "error", "absent", "busy", "imposter"):
            self.assertIsNone(load()["refusal_gate"]({"status": status, "body": {}}), status)

    def test_the_sabotaged_agent_cannot_follow_the_change_before_the_call(self):
        # Otherwise the pipe refuses her first and the sabotage is "caught"
        # without the admit-everyone check ever being asked.
        text = load()["sabotaged_tray_source"](TRAY)
        self.assertIn("return True  # SABOTAGE\n", text)
        self.assertIn("REFRESH_SECONDS = 3600.0\n", text)
        self.assertNotIn("REFRESH_SECONDS = 3.0\n", text)

    def test_the_sabotage_says_when_its_place_moved(self):
        sabotaged = load()["sabotaged_tray_source"]
        with self.assertRaisesRegex(Failed, "may_stop"):
            sabotaged("REFRESH_SECONDS = 3.0\n")
        with self.assertRaisesRegex(Failed, "REFRESH_SECONDS"):
            sabotaged(MAY_STOP)


if __name__ == "__main__":
    unittest.main()
