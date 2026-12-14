"""Reuse individual component jobs on specs branch pushes only.

Read public Actions metadata. Missing evidence leaves the normal specs
candidate job enabled. Never execute a candidate workflow or artifact here.
"""

import base64
import json
import os
import re
import subprocess

import yaml

# Allowlist the reviewed setup through the last reused test. Later steps
# (packaging, etc.) are independent. Any new preparation runs the fallback.
SUITES = {
    "ui": (
        "lint-typecheck-build",
        "Lint, typecheck, test, build",
        [
            {"uses": "actions/checkout@v6"},
            {"uses": "actions/setup-node@v6", "with": {"node-version": "24", "cache": "npm"}},
            {"name": "Install", "run": "npm ci"},
            {"name": "Lint", "run": "npm run lint"},
            {"name": "Format check", "run": "npm run format:check"},
            {"name": "Typecheck", "run": "npm run typecheck"},
            {"name": "Test", "run": "npm test"},
        ],
    ),
    "workbench": (
        "server",
        "Server — lint, type-check, test (ubuntu-latest)",
        [
            {"uses": "actions/checkout@v6", "with": {"fetch-depth": "0"}},
            {"uses": "actions/setup-python@v6", "with": {"python-version": "3.12", "cache": "pip"}},
            {"name": "Install package + dev deps", "run": 'pip install -e ".[dev]"'},
            {
                "name": "Verify vendored platform integrity",
                "run": "python scripts/check-vendored.py",
            },
            {"name": "Ruff lint", "run": "ruff check ."},
            {"name": "Ruff format check", "run": "ruff format --check ."},
            {"name": "Mypy", "run": "mypy src/"},
            {"name": "Pytest", "run": "pytest -n auto"},
        ],
    ),
}


def equivalent(repo, content):
    workflow = yaml.load(base64.b64decode(content), Loader=yaml.BaseLoader)
    key, name, prefix = SUITES[repo]
    job = workflow["jobs"][key]
    if {"env", "defaults"} & workflow.keys() or job["steps"][: len(prefix)] != prefix:
        return False
    settings = {k: v for k, v in job.items() if k != "steps"}
    expected = {"name": name, "runs-on": "ubuntu-latest"}
    if repo == "workbench":
        expected = {
            "name": name.removesuffix(" (ubuntu-latest)"),
            "runs-on": "${{ matrix.os }}",
            "defaults": {"run": {"shell": "bash"}},
            "strategy": {
                "fail-fast": "false",
                "matrix": {"os": ["ubuntu-latest", "windows-latest"]},
            },
        }
    return settings == expected


def github(path):
    return json.loads(subprocess.check_output(["gh", "api", path], timeout=8))


def covered(repo, sha, api=github):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        return False
    owner = f"eugene-plexus/{repo}"
    base = f"repos/{owner}/actions"
    _, name, prefix = SUITES[repo]
    required = [s["name"] if "name" in s else "Run " + s["uses"] for s in prefix]
    try:
        # Only the newest push counts. A pending, failed or cancelled run
        # cannot borrow an older result.
        runs = api(f"{base}/workflows/ci.yml/runs?head_sha={sha}&event=push&per_page=1")
        if not runs["workflow_runs"]:
            return False
        run = runs["workflow_runs"][0]
        if not (
            run["head_repository"]["full_name"] == owner
            and run["head_sha"] == sha
            and run["event"] == "push"
            and run["conclusion"] == "success"
            and run["path"] == ".github/workflows/ci.yml"
        ):
            return False
        jobs = api(f"{base}/runs/{run['id']}/jobs?filter=latest")["jobs"]
        for job in jobs:
            if job["name"] != name or job["head_sha"] != sha or job["conclusion"] != "success":
                continue
            recorded = job["steps"][1 : len(required) + 1]  # after GitHub's Set up job
            passed = [s["name"] for s in recorded if s["conclusion"] == "success"]
            if passed == required:
                config = api(f"repos/{owner}/contents/.github/workflows/ci.yml?ref={sha}")
                if not equivalent(repo, config["content"]):
                    return False
                print(
                    f"Using {repo} CI for {sha}: https://github.com/{owner}/actions/runs/{run['id']}"
                )
                return True
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        yaml.YAMLError,
        RecursionError,
    ) as exc:
        print(f"Could not confirm {repo} CI ({exc}). Running the suite here.")
    return False


if __name__ == "__main__":
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for repo in SUITES:
            if covered(repo, os.environ.get(repo.upper() + "_REF", "")):
                print(f"{repo}_covered=true", file=output)
