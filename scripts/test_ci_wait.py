"""A wait that gives up must say what it saw (specs#152)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import ci_wait


class Client:
    def __init__(self, *answers):
        self.answers = list(answers)

    def get(self, url):
        answer = self.answers[0] if len(self.answers) == 1 else self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Popen:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


def answer(status, text):
    return SimpleNamespace(status_code=status, text=text)


class WaitTests(unittest.TestCase):
    def test_a_health_answer_that_is_not_200_is_named_not_none(self):
        # specs#152: the site host answered 503 for 90 s and the failure said None.
        client = Client(answer(503, '{"ready": false, "reason": "no worker"}'))
        seen = {}
        with self.assertRaises(AssertionError) as caught:
            ci_wait.wait_for(
                lambda: ci_wait.observe_health(client, "http://127.0.0.1:9", seen),
                "site",
                seconds=0.05,
                pause=0.01,
                seen=seen,
            )
        message = str(caught.exception)
        self.assertIn("answered 503", message)
        self.assertIn("no worker", message)
        self.assertNotIn("None", message)

    def test_a_port_that_never_answers_names_the_error(self):
        client = Client(ConnectionError("refused"))
        with self.assertRaises(AssertionError) as caught:
            ci_wait.wait_for(
                lambda: client.get("x"),
                "site",
                seconds=0.05,
                pause=0.01,
                errors=(ConnectionError,),
            )
        self.assertIn("ConnectionError: refused", str(caught.exception))

    def test_a_check_that_never_answers_says_so(self):
        with self.assertRaisesRegex(AssertionError, "the check never answered"):
            ci_wait.wait_for(lambda: False, "x", seconds=0.03, pause=0.01)

    def test_an_exited_process_is_named_with_its_code_and_log_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "process.log"
            log.write_text("starting\nImportError: no module named x\n", encoding="utf-8")
            with self.assertRaises(AssertionError) as caught:
                ci_wait.wait_for(
                    lambda: False,
                    "site",
                    seconds=5,
                    processes={"site": Popen(3), "control": Popen(None)},
                    logs={"site": log},
                )
        message = str(caught.exception)
        self.assertIn("site exited with code 3", message)
        self.assertIn("ImportError: no module named x", message)

    def test_a_timeout_lists_each_process_and_the_subjects_log(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "process.log"
            log.write_text("listening\n", encoding="utf-8")
            with self.assertRaises(AssertionError) as caught:
                ci_wait.wait_for(
                    lambda: False,
                    "site",
                    seconds=0.03,
                    pause=0.01,
                    processes={"site": Popen(None)},
                    logs={"site": log},
                    subject="site",
                )
        message = str(caught.exception)
        self.assertIn("site running", message)
        self.assertIn("site log tail:\nlistening", message)

    def test_a_good_answer_returns_its_value(self):
        values = iter([False, 0, "ready"])
        self.assertEqual(
            ci_wait.wait_for(lambda: next(values), "x", seconds=5, pause=0.01), "ready"
        )


if __name__ == "__main__":
    unittest.main()
