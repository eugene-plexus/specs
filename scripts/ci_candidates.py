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

SUITES = {
    "ui": (
        "Lint, typecheck, test, build",
        {
            "Install": "npm ci",
            "Typecheck": "npm run typecheck",
            "Test": "npm test",
        },
    ),
    "workbench": (
        "Server — lint, type-check, test (ubuntu-latest)",
        {
            "Install package + dev deps": 'pip install -e ".[dev]"',
            "Pytest": "pytest -n auto",
        },
    ),
}


def equivalent(repo, content):
    """Check the candidate's actual job definition as well as its displayed results."""
    workflow = yaml.load(base64.b64decode(content), Loader=yaml.BaseLoader)
    if repo == "ui":
        key, runner, tool, version = "lint-typecheck-build", "ubuntu-latest", "node", "24"
    else:
        key, runner, tool, version = "server", "${{ matrix.os }}", "python", "3.12"
    job = workflow["jobs"][key]
    if (
        "defaults" in workflow
        or job.get("defaults", {}) not in ({}, {"run": {"shell": "bash"}})
        or job["runs-on"] != runner
        or "env" in workflow
        or "env" in job
        or "container" in job
        or "continue-on-error" in job
    ):
        return False
    if repo == "workbench" and "ubuntu-latest" not in job["strategy"]["matrix"]["os"]:
        return False
    steps = job["steps"]
    expected = list(SUITES[repo][1].items())
    commands = []
    ready = False
    checked_out = False
    for step in steps:
        action = step.get("uses", "").partition("@")[0]
        inputs = step.get("with", {})
        if action == "actions/checkout":
            if set(inputs) - {"fetch-depth"} or "if" in step or "continue-on-error" in step:
                return False
            checked_out = True
        elif action == f"actions/setup-{tool}":
            ready = (
                inputs.get(f"{tool}-version") == version
                and not {"if", "continue-on-error"} & step.keys()
            )
        elif step.get("name") in SUITES[repo][1]:
            if not checked_out or not ready or set(step) - {"name", "run", "id"}:
                return False
            commands.append((step["name"], step["run"]))
    return commands == expected


def github(path):
    return json.loads(subprocess.check_output(["gh", "api", path], timeout=8))


def covered(repo, sha, api=github):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        return False
    owner = f"eugene-plexus/{repo}"
    base = f"repos/{owner}/actions"
    name, needed = SUITES[repo]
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
            passed = {s["name"] for s in job["steps"] if s["conclusion"] == "success"}
            if needed.keys() <= passed:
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
    ) as exc:
        print(f"Could not confirm {repo} CI ({exc}). Running the suite here.")
    return False


if __name__ == "__main__":
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for repo in SUITES:
            if covered(repo, os.environ.get(repo.upper() + "_REF", "")):
                print(f"{repo}_covered=true", file=output)
