"""Only a matching successful component job supplies the individual suite."""

import base64
import json
import unittest
from unittest.mock import Mock

from ci_candidates import covered


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.run_info = {
            "id": 7,
            "event": "push",
            "head_sha": self.sha,
            "conclusion": "success",
            "head_repository": {"full_name": "eugene-plexus/ui"},
            "path": ".github/workflows/ci.yml",
        }
        self.job = {
            "name": "Lint, typecheck, test, build",
            "conclusion": "success",
            "head_sha": self.sha,
            "steps": [
                {"name": n, "conclusion": "success"} for n in ("Install", "Typecheck", "Test")
            ],
        }

        self.workflow = {
            "jobs": {
                "lint-typecheck-build": {
                    "runs-on": "ubuntu-latest",
                    "steps": [
                        {"uses": "actions/checkout@v6"},
                        {"uses": "actions/setup-node@v6", "with": {"node-version": "24"}},
                        {"name": "Install", "run": "npm ci"},
                        {"name": "Typecheck", "run": "npm run typecheck"},
                        {"name": "Test", "run": "npm test"},
                    ],
                }
            }
        }

    def test_incompatible_suite_is_run_here(self):
        steps = self.workflow["jobs"]["lint-typecheck-build"]["steps"]
        steps[1]["with"]["node-version"] = "22"
        self.assertFalse(self.matches())
        steps[1]["with"]["node-version"] = "24"
        steps[-1]["run"] = "echo success"
        self.assertFalse(self.matches())

    def matches(self):
        content = base64.b64encode(json.dumps(self.workflow).encode()).decode()
        api = Mock(
            side_effect=[
                {"workflow_runs": [self.run_info]},
                {"jobs": [self.job]},
                {"content": content},
            ]
        )
        return covered("ui", self.sha, api)

    def test_exact_match(self):
        self.assertTrue(self.matches())

    def test_missing_or_failed_evidence_runs_the_suite(self):
        for k, v in (
            ("event", "pull_request"),
            ("conclusion", "failure"),
            ("head_sha", "b" * 40),
            ("head_repository", {"full_name": "other/ui"}),
            ("path", "other.yml"),
        ):
            original = self.run_info[k]
            self.run_info[k] = v
            self.assertFalse(self.matches())
            self.run_info[k] = original
        self.job["steps"][-1]["conclusion"] = "skipped"
        self.assertFalse(self.matches())
        self.assertFalse(covered("ui", self.sha, Mock(side_effect=OSError("unavailable"))))
