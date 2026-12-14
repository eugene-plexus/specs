from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

import ship
import yaml
from ci_plan import CHECKS, OUTPUTS, REF_INPUTS

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"

# Pinned integration as it stood unsplit (main at 049a602): 15 install steps,
# then these acceptance steps, by script (or step name), with the profile
# each runs in ("every" profile, "full" only, or "always-full": even after a
# failure, full only) and its systems. A change here is a gate change.
FULL, EVERY = "full", "every"
PINNED_STEPS = {
    "serving-sweep-acceptance.py": (EVERY, "linux"),
    # Row 11 (2026-10-26): one fair queue, checks 1-10 of its design.
    "ld1-fair-queue-acceptance.py": (EVERY, "linux"),
    # Row 13: checked engine updates and the drains they need.
    "row13-engine-update-acceptance.py": (EVERY, "linux"),
    # Row 15: the prompt cache on disk with the acquired CPU engine, sabotaged.
    "row15-disk-prompt-cache-acceptance.py": (EVERY, "both"),
    "Keep row 15 evidence": ("always", "both"),
    # Row 67a: a local image model on stable-diffusion.cpp's CPU build.
    "Keep the row 67a image model between runs": ("image", "both"),
    "row67a-sd-cpp-acceptance.py": ("image", "both"),
    "Keep row 67a evidence": ("always-image", "both"),
    # Row 61: a language model's LoRA adapter, routed to the runtime holding it.
    "Keep the row 61 base model and adapter between runs": (EVERY, "both"),
    "row61-lora-adapters-acceptance.py": (EVERY, "both"),
    "Keep row 61 evidence": ("always", "both"),
    "di7-same-answer-acceptance.py": (EVERY, "linux"),
    # Row 78: the real Gemini CLI and SDK against the Gemini door, on a real CPU engine.
    "Keep the row 78 model between runs": (EVERY, "both"),
    "Node for the Gemini CLI (row 78)": (EVERY, "both"),
    "row78-gemini-cli-acceptance.py": (EVERY, "both"),
    "Keep row 78 evidence": ("always", "both"),
    # Row 79: Eugene's MCP server at /mcp on row 78's engine and model, sabotaged.
    "row79-mcp-acceptance.py": (EVERY, "both"),
    "Keep row 79 evidence": ("always", "both"),
    # Row 12 (2026-11-15): Prometheus /metrics, a scrape key and an OTLP export.
    "row12-metrics-acceptance.py": (EVERY, "linux"),
    "Keep row 20 CPU evidence": ("always", "linux"),
    "row65-ollama-protocol.py": (EVERY, "both"),
    "run-operations-checks.py": (FULL, "both"),
    # Row 80: cheap (no engine), so on every run.
    "s10-starter-check.py": (EVERY, "both"),
    "r7-signing-checks.py": (EVERY, "both"),
    "test_s8_harness.py": (EVERY, "both"),
    "harness-acceptance.py": (EVERY, "both"),
    "r7-rotation-acceptance.py": (FULL, "both"),
    "row3-per-node-keys-acceptance.py": (EVERY, "both"),
    "row46-frozen-trust-acceptance.py": (EVERY, "both"),
    "row39-operations-acceptance.py": (EVERY, "both"),
    # Row 40 (2026-11-16): usage and money allowances across two gateways, sabotaged.
    "row40-allowances-acceptance.py": (EVERY, "both"),
    # Row 35 (2026-10-27): pause a machine's models from the console.
    "row35-tray-pause-acceptance.py": (EVERY, "linux"),
    # agent#43 (2026-11-06): an agent in the container's shape unlocks from the root's file.
    "a43-container-unlock-acceptance.py": (EVERY, "both"),
    # Row 70 (2026-10-21): group policies at the root and through an agent.
    "row70-group-policy-acceptance.py": (EVERY, "both"),
    # Row 37: routing by role and models per permission group.
    "row37-group-routing-acceptance.py": (EVERY, "both"),
    "row29-tool-pictures-acceptance.py": (EVERY, "both"),
    # Row 4 (2026-10-22): a promoted root's address reaches every machine.
    "root-moved-acceptance.py": (EVERY, "both"),
    "row57-responses-tools-acceptance.py": (EVERY, "linux"),
    # Row 59 (2026-10-26): Tavily, and remote MCP through the tool-driver.
    "row59-remote-mcp-acceptance.py": (EVERY, "both"),
    # Row 53 (2026-10-23): files kept for one owner each, through the store.
    "row53-store-acceptance.py": (EVERY, "both"),
    # Row 54 (2026-10-26): stored responses and conversations, for their owners only.
    "row54-stored-responses-acceptance.py": (EVERY, "both"),
    # Row 24 (2026-10-22): rotating a client key under a running stream.
    "ck-rotate-acceptance.py": (EVERY, "both"),
    "row70c-workbench-groups-acceptance.py": (EVERY, "both"),
    # Row 32 (2026-10-26): skills through the model's tools, hostile archives, removal.
    "row32-skills-acceptance.py": (EVERY, "both"),
    # Row 47 (2026-11-15): team knowledge and shared projects, with its sabotage.
    "row47-team-knowledge-acceptance.py": (EVERY, "both"),
    "r8-profile-acceptance.py": (EVERY, "both"),
    "row48b-library-down-acceptance.py": (EVERY, "both"),
    "ls1-eligibility-acceptance.py": (EVERY, "both"),
    "ls2-discover-acceptance.py": (FULL, "both"),
    "ls3-prepared-acceptance.py": (FULL, "both"),
    "ls4-sources-acceptance.py": (FULL, "both"),
    "ls5-preparation-checks.py": (FULL, "both"),
    "ls5-preparation-acceptance.py": (FULL, "both"),
    "runtime-stop-acceptance.py": (EVERY, "both"),
    "row43-cards-left-acceptance.py": (EVERY, "linux"),
    "row42-vllm-container-acceptance.py": (EVERY, "linux"),
    "vllm-images-agree.py": (EVERY, "linux"),
    # Row 73: vLLM installed by Eugene (Linux), refused elsewhere (Windows).
    "row73-vllm-install-acceptance.py": (EVERY, "both"),
    # Row 36 (2026-10-26): why a machine's announcement was refused.
    "row36-announcement-acceptance.py": (EVERY, "linux"),
    "ls6-fit-acceptance.py": (FULL, "both"),
    "ls7-copy-acceptance.py": (FULL, "both"),
    "ls7b-facts-acceptance.py": (FULL, "both"),
    "ls8-delete-acceptance.py": (FULL, "both"),
    "a3-client-keys-acceptance.py": (FULL, "both"),
    "a5-scoped-keys-acceptance.py": (FULL, "both"),
    "a6-local-only-acceptance.py": (EVERY, "both"),
    "a6b-failover-acceptance.py": (FULL, "both"),
    "p2-media-acceptance.py": (FULL, "both"),
    "p3-audio-checks.py": (FULL, "both"),
    "p3-audio-acceptance.py": (FULL, "both"),
    "p4-images-acceptance.py": (FULL, "both"),
    "p5-videos-acceptance.py": (FULL, "both"),
    "p6-acceptance.py": (FULL, "both"),
    "p8-search-acceptance.py": (FULL, "both"),
    "google-search-acceptance.py": (FULL, "both"),
    "gemini-acceptance.py": (FULL, "both"),
    "row58-gemini-door-acceptance.py": (FULL, "linux"),
    "tools-assumed-acceptance.py": (FULL, "both"),
    "genui-inference-acceptance.py": (FULL, "both"),
    "genui-inference-sabotage.py": (FULL, "both"),
    "Keep UI inference prerequisite evidence": ("always-full", "both"),
    "c2-sign-in-acceptance.py": (EVERY, "both"),
    "c3-workbench-acceptance.py": (EVERY, "both"),
    "row7-person-removal-acceptance.py": (EVERY, "both"),
    "row27a-backfill-acceptance.py": (EVERY, "both"),
    "update-all-acceptance.py": (FULL, "both"),
    "standby-acceptance.py": (FULL, "both"),
    "job-sites-acceptance.py": (FULL, "linux"),
    "a7-recovery-checks.py": (FULL, "both"),
    "r8-profile-checks.py": (FULL, "both"),
}


def workflow(name: str) -> dict:
    return yaml.load((WORKFLOWS / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def can_run_on_windows(job: dict) -> bool:
    """True when a job may run on a Windows runner (a matrix it cannot read counts)."""
    runs_on = job.get("runs-on", "")
    if isinstance(runs_on, str) and "matrix." not in runs_on:
        return "windows" in runs_on
    matrix = (job.get("strategy") or {}).get("matrix")
    if not isinstance(matrix, dict):
        return True
    names = matrix.get("os") or []
    if isinstance(names, str):
        return "windows" in names
    names = [*names, *(entry.get("os", "") for entry in matrix.get("include") or [])]
    return any("windows" in name for name in names)


class WiringTests(unittest.TestCase):
    def test_tls_checks_run_after_failure_but_do_not_hold_cancelled_runs(self) -> None:
        job = workflow("ci.yml")["jobs"]["lt1-machine-tls"]
        check = next(step for step in job["steps"]
                     if step.get("name") == "A machine key changes with no stop in traffic")
        self.assertEqual(check["if"], "${{ !cancelled() }}")
        artifacts = [step for step in job["steps"]
                     if step.get("uses", "").startswith("actions/upload-artifact@")]
        self.assertTrue(all(step["if"] == "always()" for step in artifacts))

    def test_nested_acceptance_jobs_check_out_specs_when_called_by_a_component(self) -> None:
        ci = workflow("ci.yml")
        source = ci["jobs"]["plan"]["steps"][0]["with"]
        for job in ci["jobs"].values():
            uses = job.get("uses", "")
            if not uses.startswith("./.github/workflows/"):
                continue
            for name, nested in workflow(uses.rsplit("/", 1)[1])["jobs"].items():
                checkout = next(step for step in nested["steps"]
                                if step.get("uses", "").startswith("actions/checkout@"))
                with self.subTest(workflow=uses, job=name):
                    self.assertEqual(checkout.get("with", {}).get("repository"), source["repository"])
                    self.assertEqual(checkout["with"]["ref"], source["ref"])

    def test_row23_folder_access_uses_real_operating_systems(self) -> None:
        job = workflow("ci.yml")["jobs"]["folder-access"]
        self.assertEqual(
            set(job["strategy"]["matrix"]["os"]), {"windows-latest", "ubuntu-24.04"}
        )
        self.assertEqual(job["defaults"]["run"]["shell"], "bash")
        self.assertTrue(any(
            "row23-folder-access-acceptance.py" in step.get("run", "")
            for step in job["steps"]
        ))

    def test_row35_tray_pause_runs_on_a_real_windows_service(self) -> None:
        job = workflow("ci.yml")["jobs"]["tray-pause-service"]
        self.assertEqual(job["runs-on"], "windows-latest")
        self.assertEqual(job["needs"], "plan")
        self.assertIn("needs.plan.outputs.launch", job["if"])
        self.assertEqual(job["defaults"]["run"]["shell"], "bash")
        runs = [step.get("run", "") for step in job["steps"]]
        acceptance = [r for r in runs if "row35-tray-pause-acceptance.py" in r]
        self.assertEqual(len(acceptance), 2)
        self.assertTrue(all("--windows-service" in r for r in acceptance))
        self.assertTrue(any("--sabotage" in r for r in acceptance))
        for step in job["steps"]:
            if "row35-tray-pause-acceptance.py" in step.get("run", ""):
                self.assertEqual(step["env"]["EP_ROW35_SERVICE"], "1")
        self.assertTrue(any('-e "./agent[service,tray]"' in r for r in runs))

    def test_app_units_load_private_memory_link_credentials(self) -> None:
        installer = (WORKFLOWS.parents[1] / "scripts/install.sh").read_text(encoding="utf-8")
        for credential in ("memory_server_token",):
            self.assertIn(f"LoadCredential={credential}:$PREFIX/apps/%i/{credential}", installer)
        self.assertNotIn("LoadCredential=memory_server_model.json:", installer)

    def test_hindsight_acceptance_runs_on_linux_with_candidate_repositories(self) -> None:
        job = workflow("ci.yml")["jobs"]["mv5b-hindsight"]
        self.assertEqual(job["runs-on"], "ubuntu-latest")
        self.assertEqual(job["needs"], "plan")
        steps = job["steps"]
        repos = {s.get("with", {}).get("repository"): s["with"] for s in steps
                 if s.get("uses", "").startswith("actions/checkout@")}
        for repo in ("specs", "agent", "workbench"):
            self.assertIn("eugene-plexus/" + repo, repos)
        self.assertIn("needs.plan.outputs.agent_ref", repos["eugene-plexus/agent"]["ref"])
        self.assertEqual(repos["eugene-plexus/workbench"]["ref"],
                         "${{ needs.plan.outputs.workbench_ref || fromJSON(needs.plan.outputs.main_refs).workbench }}")
        self.assertNotIn("git ls-remote", "\n".join(s.get("run", "") for s in steps))
        commands = "\n".join(s.get("run", "") for s in steps)
        self.assertIn("mv5b-hindsight-acceptance.py", commands)
        self.assertIn(".codex-tmp", commands)
        self.assertTrue(any(s.get("if") == "always()" and s.get("uses", "").startswith("actions/upload-artifact@") for s in steps))

    def test_hindsight_contract_runs_in_the_contract_validation_job(self) -> None:
        job = workflow("ci.yml")["jobs"]["validate-openapi"]
        self.assertEqual(job["if"], "needs.plan.outputs.contracts == 'true'")
        steps = job["steps"]
        checks = [
            i
            for i, step in enumerate(steps)
            if step.get("run") == "python scripts/test_hindsight_contract.py"
        ]
        self.assertEqual(len(checks), 1)
        dependencies = next(
            i
            for i, step in enumerate(steps)
            if "pip install 'openapi-spec-validator==" in step.get("run", "")
        )
        self.assertLess(dependencies, checks[0])
        self.assertNotIn("if", steps[checks[0]])

    def test_di7_repeatable_answers_runs_with_real_cpu_engine_and_keeps_evidence(self) -> None:
        steps = workflow("ci.yml")["jobs"]["r7-signing"]["steps"]
        step = next(s for s in steps if "di7-same-answer-acceptance.py" in s.get("run", ""))
        self.assertRegex(step["if"], r"^matrix\.shard == 'L[123]'$")
        self.assertIn("--output .codex-tmp/di7", step["run"])
        artifact = next(s for s in steps if s.get("with", {}).get("name") == "di7-cpu-evidence")
        self.assertIn("always()", artifact["if"])
        self.assertEqual(artifact["with"]["path"], ".codex-tmp/di7")

    def test_no_step_on_windows_runs_under_the_default_shell(self) -> None:
        """The runner's default pwsh fails a step only on the exit code of its last
        native command: a failing command followed by a passing one is green, and
        the agent's Windows pytest step once passed with 2 failed tests (W0.13).
        Every run step of a job that can run on Windows names its shell, as a
        step, job or workflow default."""
        default = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            document = workflow(path.name)
            workflow_shell = ((document.get("defaults") or {}).get("run") or {}).get(
                "shell"
            )
            for job_id, job in (document.get("jobs") or {}).items():
                if not can_run_on_windows(job):
                    continue
                job_shell = ((job.get("defaults") or {}).get("run") or {}).get("shell")
                for number, step in enumerate(job.get("steps") or [], 1):
                    if "run" in step and not (step.get("shell") or job_shell or workflow_shell):
                        default.append(
                            f"{path.name} {job_id} step {number}: {step.get('name', '')}"
                        )
        self.assertEqual(default, [])

    def test_container_checks_install_yaml_in_the_selected_interpreter(self) -> None:
        steps = workflow("container.yml")["jobs"]["build-verify-publish"]["steps"]
        setup = next(i for i, step in enumerate(steps) if "setup-python@" in step.get("uses", ""))
        install = next(
            i
            for i, step in enumerate(steps)
            if "python -m pip install PyYAML==6.0.3" in step.get("run", "")
        )
        acceptance = next(
            i for i, step in enumerate(steps) if "compose-acceptance.sh" in step.get("run", "")
        )
        self.assertLess(setup, install)
        self.assertLess(install, acceptance)

    def test_vendored_copies_are_compared_with_the_source(self) -> None:
        """specs#135: CI at each candidate or main; Release qualification at the pins."""
        steps = workflow("ci.yml")["jobs"]["s10-instruments"]["steps"]
        gate = next(s["run"] for s in steps if "vendored-source-check.py" in s.get("run", ""))
        self.assertIn("--at main", gate)
        self.assertIn('--branch="$CI_BRANCH"', gate)
        for repository in ("agent", "inference-driver", "library", "site-host", "store", "ui"):
            self.assertIn(f'--ref "{repository}=', gate)
        steps = workflow("release-qualification.yml")["jobs"]["candidate"]["steps"]
        release = next(s["run"] for s in steps if "vendored-source-check.py" in s.get("run", ""))
        self.assertNotIn("--at", release)
        self.assertNotIn("--ref", release)

    def test_release_qualification_skips_the_merge_gates_vendored_check(self) -> None:
        """specs#135 review: Release qualification calls ci.yml with no refs, so
        the `--at main` step there would compare a release line with main."""
        qualification = workflow("release-qualification.yml")
        self.assertEqual("./.github/workflows/ci.yml", qualification["jobs"]["integration"]["uses"])
        steps = workflow("ci.yml")["jobs"]["s10-instruments"]["steps"]
        gate = next(s for s in steps if "vendored-source-check.py" in s.get("run", ""))
        # In a called workflow `github.workflow` is the caller's name.
        self.assertIn(f"github.workflow != '{qualification['name']}'", gate["if"])
        self.assertIn("runner.os == 'Linux'", gate["if"])

    def test_release_candidate_inline_imports_resolve(self) -> None:
        steps = workflow("release-qualification.yml")["jobs"]["candidate"]["steps"]
        script = next(step["run"] for step in steps if step.get("id") == "pins")
        imports = script.split("root = Path.cwd()", 1)[0]
        subprocess.run([sys.executable, "-c", imports], cwd=WORKFLOWS.parent.parent, check=True)

    def test_branch_pushes_run_ci_and_main_pushes_are_never_cancelled(self) -> None:
        ci = workflow("ci.yml")
        self.assertEqual(
            ci["on"]["push"]["branches"], ["**", "!edge", "!dependabot/**"]
        )
        self.assertEqual(ci["on"]["pull_request"]["branches"], ["main"])
        self.assertTrue(ci["on"]["schedule"])
        group = ci["concurrency"]["group"]
        cancel = ci["concurrency"]["cancel-in-progress"]
        # Main's pushes each get a group of their own; others keep the old group.
        self.assertTrue(
            group.startswith(
                "ci-${{ github.repository }}-${{ github.event_name }}-${{ github.ref }}"
            )
        )
        self.assertIn(
            "github.event_name == 'push' && github.ref == 'refs/heads/main' && "
            "format('-{0}', github.sha)",
            group,
        )
        # Dispatches, the weekly run and calls (which carry the caller's event
        # and run ID) each get a group of their own: none waits or is replaced.
        self.assertIn(
            "github.event_name != 'push' && github.event_name != 'pull_request' && "
            "format('-run-{0}', github.run_id)",
            group,
        )
        self.assertIn("github.ref != 'refs/heads/main'", cancel)
        self.assertIn("github.event_name == 'pull_request'", cancel)
        self.assertNotIn("schedule", cancel)
        self.assertNotIn("workflow_dispatch", cancel)
        macos = workflow("macos-push.yml")["concurrency"]
        self.assertIn("github.sha", macos["group"])
        self.assertEqual(macos["cancel-in-progress"], "false")

    def test_only_a_specs_branch_push_resolves_component_branches(self) -> None:
        select = next(
            step
            for step in workflow("ci.yml")["jobs"]["plan"]["steps"]
            if step.get("id") == "select"
        )
        self.assertEqual(
            select["env"]["CI_BRANCH"],
            "${{ github.repository == 'eugene-plexus/specs' && github.event_name == 'push' "
            "&& github.ref != 'refs/heads/main' && github.ref_name || '' }}",
        )
        # Main pushes and PRs keep their base; a dispatch may give one.
        self.assertEqual(
            select["env"]["CI_BASE"],
            "${{ github.event.before || github.event.pull_request.base.sha || inputs.base }}",
        )
        for name in REF_INPUTS:
            self.assertEqual(
                select["env"][f"{name.upper()}_REF"], f"${{{{ inputs.{name}_ref }}}}"
            )

    def test_candidate_evidence_matches_the_fallback(self) -> None:
        from ci_candidates import SUITES

        jobs = workflow("ci.yml")["jobs"]
        for repo, (_, _, steps) in SUITES.items():
            fallback = jobs[f"candidate-{repo}"]["steps"]
            self.assertEqual(steps[0]["uses"], fallback[0]["uses"])
            checkout = {k: v for k, v in fallback[0]["with"].items() if k not in ("repository", "ref")}
            self.assertEqual(steps[0].get("with", {}), checkout)
            self.assertEqual(steps[1], fallback[1])
            self.assertEqual([s["run"] for s in steps[2:]], [s["run"] for s in fallback[2:]])

    def test_harness_diagnostic_is_manual_and_uses_pinned_inputs(self) -> None:
        diagnostic = workflow("windows-harness.yml")
        self.assertEqual(set(diagnostic["on"]), {"workflow_dispatch"})
        job = diagnostic["jobs"]["harness"]
        self.assertEqual(job["runs-on"], "windows-latest")
        self.assertTrue(any("scripts/harness-acceptance.py" in s.get("run", "") for s in job["steps"]))
        self.assertNotIn("uses", job)
        self.assertEqual(diagnostic["permissions"], {"contents": "read"})
        steps = job["steps"]
        select = next(s for s in steps if s.get("id") == "inputs")
        self.assertIn("specs/release/manifest.json", select["run"])
        for repo in ("agent", "control"):
            checkout = next(s["with"] for s in steps if s.get("with", {}).get("path") == repo)
            self.assertEqual(checkout["ref"], "${{ steps.inputs.outputs." + repo + " }}")
            self.assertEqual(checkout["persist-credentials"], "false")

    def test_every_job_tests_the_planned_component_refs(self) -> None:
        ci = workflow("ci.yml")
        text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        jobs_text = text.split("\n  s10-instruments:\n", 1)[1]
        for name in REF_INPUTS:
            with self.subTest(ref=name):
                self.assertNotIn(f"inputs.{name}_ref", jobs_text)
        for job in ci["jobs"].values():
            for step in job.get("steps", []):
                repository = step.get("with", {}).get("repository", "")
                component = repository.removeprefix("eugene-plexus/").replace("-", "_")
                if component in REF_INPUTS:
                    self.assertIn(
                        f"needs.plan.outputs.{component}_ref", step["with"]["ref"]
                    )

    def test_durable_run_protocol_uses_the_planned_library_ref(self) -> None:
        step = next(
            step
            for step in workflow("ci.yml")["jobs"]["r7-signing"]["steps"]
            if step.get("name")
            == "Verify durable run protocol when both consumers provide it"
        )
        self.assertEqual(
            step["env"]["LIBRARY_REF"], "${{ needs.plan.outputs.library_ref }}"
        )
        self.assertIn('"specs/scripts/run-operations-checks.py"', step["run"])

    def test_ui_only_skips_image_engine_but_keeps_both_runtime_shards(self) -> None:
        job = workflow("ci.yml")["jobs"]["r7-signing"]
        checks = [s for s in job["steps"] if "row67a" in str(s)]
        self.assertEqual(len(checks), 3)
        for step in checks:
            self.assertIn("needs.plan.outputs.image_engine == 'true'", step["if"])
        self.assertEqual(job["if"], "needs.plan.outputs.runtime == 'true'")

    def test_every_pinned_integration_step_runs_once_per_system(self) -> None:
        job = workflow("ci.yml")["jobs"]["r7-signing"]
        legs = job["strategy"]["matrix"]["include"]
        systems = {"ubuntu-latest": "L", "windows-latest": "W"}
        self.assertEqual(
            sorted((leg["os"], leg["shard"]) for leg in legs),
            sorted(
                (system, f"{letter}{part}") for system, letter in systems.items() for part in "123"
            ),
        )
        clause = re.compile(r"matrix\.shard == '([LW][123])'")
        steps = job["steps"]
        first = next(
            i for i, step in enumerate(steps) if "matrix.shard" in step.get("if", "")
        )
        # Every part installs the same components: no setup step is split.
        setup = steps[:first]
        paths = {s.get("with", {}).get("path") for s in setup}
        self.assertTrue({"specs", *REF_INPUTS.values()} - {"ui", "workbench"} <= paths)
        commands = [s.get("run", "") for s in setup]
        check = next(i for i, cmd in enumerate(commands) if "pip check" in cmd)
        for required in ("requirements.lock", "requirements-acceptance.txt", "--no-deps"):
            self.assertTrue(any(required in cmd for cmd in commands[:check]), required)
        for step in steps[:first]:
            self.assertNotIn("matrix.shard", step.get("if", ""))
        found: dict[str, tuple[str, str]] = {}
        for step in steps[first:]:
            with self.subTest(step=step["name"]):
                condition = step.get("if", "")
                parts = clause.findall(condition)
                linux = [part for part in parts if part.startswith("L")]
                windows = [part for part in parts if part.startswith("W")]
                self.assertEqual(len(linux), 1)
                self.assertLessEqual(len(windows), 1)
                # The part clause is ANDed onto a condition the unsplit job had.
                bare = " || ".join(
                    f"matrix.shard == '{part}'" for part in linux + windows
                )
                part = f"({bare})" if windows else bare
                full = "needs.plan.outputs.full == 'true'"
                gates = {
                    f"always() && {part}": "always",
                    bare: "every",
                    f"{part} && needs.plan.outputs.image_engine == 'true'": "image",
                    f"always() && {part} && needs.plan.outputs.image_engine == 'true'": "always-image",
                    f"{part} && {full}": "full",
                    f"always() && {part} && {full}": "always-full",
                    f"{part} && runner.os == 'Linux' && {full}": "full",
                }
                self.assertIn(condition, gates)
                script = re.search(r"specs/scripts/([\w.-]+\.py)", step.get("run", ""))
                key = script.group(1) if script else step["name"]
                self.assertNotIn(key, found)
                found[key] = (gates[condition], "both" if windows else "linux")
        # The unsplit job's steps, each with its profile and systems: dropping
        # a step, or moving it between profiles or systems, fails here.
        self.assertEqual(found, PINNED_STEPS)

    def test_pinned_integration_aggregates_need_every_part(self) -> None:
        jobs = workflow("ci.yml")["jobs"]
        aggregate = jobs["pinned-integration"]
        self.assertEqual(aggregate["needs"], ["plan", "r7-signing"])
        self.assertEqual(
            aggregate["if"],
            "${{ !cancelled() && needs.plan.outputs.runtime == 'true' }}",
        )
        names = {
            aggregate["name"].replace("${{ matrix.os }}", system)
            for system in aggregate["strategy"]["matrix"]["os"]
        }
        self.assertEqual(
            names,
            {"Pinned integration (ubuntu-latest)", "Pinned integration (windows-latest)"},
        )
        check = aggregate["steps"][0]
        self.assertEqual(check["env"]["PARTS"], "${{ needs.r7-signing.result }}")
        self.assertIn('if [ "$PARTS" != success ]; then', check["run"])
        self.assertIn("exit 1", check["run"])
        # Every part's name falls under the prefix the aggregate's lookup names.
        self.assertTrue(jobs["r7-signing"]["name"].startswith("Pinned integration ("))
        self.assertEqual(jobs["r7-signing"]["strategy"]["fail-fast"], "false")

    def test_a_reduced_run_on_main_needs_the_previous_push_to_have_passed(self) -> None:
        guard = workflow("ci.yml")["jobs"]["previous-push"]
        self.assertEqual(guard["needs"], "plan")
        self.assertEqual(
            guard["if"],
            "github.repository == 'eugene-plexus/specs' && github.event_name == 'push' "
            "&& github.ref == 'refs/heads/main' && needs.plan.outputs.full == 'false'",
        )
        self.assertEqual(guard["name"], ship.GUARD_JOB)
        step = guard["steps"][-1]
        self.assertEqual(step["env"]["PREVIOUS"], "${{ github.event.before }}")
        self.assertEqual(step["run"], 'python3 scripts/previous_push.py "$PREVIOUS"')
        self.assertGreater(int(guard["timeout-minutes"]), 55)
        acceptance = next(step for step in workflow("ci.yml")["jobs"]["plan"]["steps"]
                          if step.get("name", "").startswith("Delivery acceptance"))
        self.assertIn("scripts/delivery-acceptance.py", acceptance["run"])
        self.assertIn('"test_ship"', Path(__file__).with_name("delivery-acceptance.py").read_text())

    def test_no_ci_job_asks_for_more_than_its_callers_grant(self) -> None:
        # A called workflow's job asking for more than its caller grants fails
        # the caller at startup, even when the job is skipped (run 39627576506).
        # Release qualification and the components' Candidate integration grant
        # contents: read (and packages, which no CI job asks for).
        ci = workflow("ci.yml")
        self.assertEqual(ci["permissions"], {"contents": "read"})
        for name, job in ci["jobs"].items():
            with self.subTest(job=name):
                self.assertIn(
                    job.get("permissions", {"contents": "read"}), [{"contents": "read"}]
                )
        granted = workflow("release-qualification.yml")["permissions"]
        self.assertEqual(granted.get("contents"), "read")

    def test_the_branch_reaches_the_planner_as_one_argument(self) -> None:
        select = next(
            step
            for step in workflow("ci.yml")["jobs"]["plan"]["steps"]
            if step.get("id") == "select"
        )
        self.assertIn(
            "command.append(f\"--branch={os.environ['CI_BRANCH']}\")", select["run"]
        )

    def test_planner_outputs_and_scoped_jobs_are_connected(self) -> None:
        jobs = workflow("ci.yml")["jobs"]
        self.assertEqual(set(jobs["plan"]["outputs"]), set(OUTPUTS) | {"ui_covered", "workbench_covered"})
        for repo in ("ui", "workbench"):
            self.assertIn(f"needs.plan.outputs.{repo}_covered != 'true'", jobs[f"candidate-{repo}"]["if"])
        self.assertLessEqual(set(CHECKS), set(OUTPUTS))
        for name, gate in {
            "r7-signing": "runtime",
            "folder-access": "runtime",
            "r7-launch-boundary": "launch",
            "s10-instruments": "instruments",
            "posix-installers": "installers",
            "dev-tasks": "dev",
            "offline-removal": "uninstall",
            "validate-openapi": "contracts",
            "lint-openapi": "contracts",
            "macos": "macos",
        }.items():
            with self.subTest(job=name):
                self.assertEqual(jobs[name]["needs"], "plan")
                self.assertIn(f"needs.plan.outputs.{gate}", jobs[name]["if"])

    def test_tool_picture_contract_runs_in_contract_validation(self) -> None:
        steps = workflow("ci.yml")["jobs"]["validate-openapi"]["steps"]
        self.assertIn(
            "python scripts/test_tool_pictures_contract.py",
            [step.get("run") for step in steps],
        )

    def test_reusable_workflows_accept_declared_inputs(self) -> None:
        for path in WORKFLOWS.glob("*.yml"):
            for name, job in workflow(path.name).get("jobs", {}).items():
                target = job.get("uses", "")
                if target.startswith("./.github/workflows/"):
                    with self.subTest(workflow=path.name, job=name):
                        called = workflow(Path(target).name)["on"]["workflow_call"]
                        self.assertLessEqual(
                            set(job.get("with", {})), set(called.get("inputs", {}))
                        )

    def test_only_publisher_moves_edge_and_publication_is_not_canceled(self) -> None:
        publisher = workflow("edge.yml")
        self.assertEqual(publisher["on"]["workflow_run"]["workflows"], ["CI", "Container image"])
        self.assertEqual(publisher["concurrency"]["cancel-in-progress"], "false")
        checkout = publisher["jobs"]["publish"]["steps"][0]
        self.assertEqual(checkout["with"]["ref"], "main")
        self.assertEqual(checkout["with"]["persist-credentials"], "false")
        build = workflow("container.yml")["jobs"]["build-verify-publish"]
        tagging = next(step["run"] for step in build["steps"] if step.get("id") == "push")
        self.assertNotIn('"$IMAGE:edge"', tagging)
        self.assertNotIn('"$IMAGE:$RELEASE_TAG"', tagging)

    def test_release_cannot_publish_by_rebuilding_or_without_qualification(
        self,
    ) -> None:
        jobs = workflow("container.yml")["jobs"]
        promotion = jobs["promote-release"]
        commands = "\n".join(step.get("run", "") for step in promotion["steps"])
        self.assertIn("python scripts/release_gate.py", commands)
        self.assertIn("--prefer-index=false", commands)
        self.assertNotIn("docker build ", commands)
        self.assertNotIn("compose-acceptance", commands)
        qualification = workflow("release-qualification.yml")["jobs"]
        self.assertEqual(qualification["integration"]["with"]["profile"], "full")
        self.assertEqual(qualification["container"]["with"]["publish"], "false")
        self.assertEqual(
            set(qualification["receipt"]["needs"]),
            {"candidate", "components", "integration", "container"},
        )

    def test_qualification_runs_before_the_tag_and_a_rehearsal_earns_no_receipt(
        self,
    ) -> None:
        qualification = workflow("release-qualification.yml")
        inputs = qualification["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["release_tag"]["required"], "false")
        self.assertTrue(qualification["on"]["schedule"])
        self.assertEqual(qualification["jobs"]["receipt"]["if"], "inputs.release_tag")
        script = next(
            step["run"]
            for step in qualification["jobs"]["candidate"]["steps"]
            if step.get("id") == "pins"
        )
        self.assertIn("if tagged and tagged != commit", script)
        self.assertIn("acceptance_digest(", script.split("else:", 1)[0])
        # The candidate image is built from the qualified commit, not a tag ref.
        container = workflow("container.yml")
        for job in ("coverage", "build-verify-publish"):
            with self.subTest(job=job):
                self.assertEqual(
                    container["jobs"][job]["steps"][0]["with"]["ref"],
                    "${{ github.sha }}",
                )
        self.assertIn(
            "inputs.profile && github.run_id", container["concurrency"]["group"]
        )
        # Publication still needs the tag, checked out, at the qualified inputs.
        promote = container["jobs"]["promote-release"]["steps"][0]
        self.assertEqual(promote["with"]["ref"], "${{ inputs.release_tag }}")

    def test_nested_acceptance_runs_once_and_metadata_can_skip_container_build(
        self,
    ) -> None:
        for name in ("a4-macos.yml", "c1-app-accounts.yml", "c4-open-webui.yml"):
            self.assertNotIn("push", workflow(name)["on"])
        # macOS on a push runs beside CI, not in it, so Edge does not wait for it.
        self.assertIn("github.event_name != 'push'", workflow("ci.yml")["jobs"]["macos"]["if"])
        pushed = workflow("macos-push.yml")
        self.assertIn("push", pushed["on"])
        self.assertEqual(pushed["jobs"]["macos"]["uses"], "./.github/workflows/a4-macos.yml")
        self.assertNotIn(
            "macOS after push", workflow("edge.yml")["on"]["workflow_run"]["workflows"]
        )
        jobs = workflow("container.yml")["jobs"]
        self.assertEqual(jobs["build-verify-publish"]["needs"], "coverage")
        self.assertIn("needs.coverage.outputs.container", jobs["build-verify-publish"]["if"])

    def test_release_browser_checks_use_shipped_not_rebuilt_static_files(self) -> None:
        steps = workflow("release-qualification.yml")["jobs"]["components"]["steps"]
        script = next(
            step["run"] for step in steps if step.get("name", "").startswith("Console regression")
        )
        self.assertNotIn("build:python", script)
        browser_commands = [
            line for line in script.splitlines() if "browser-acceptance.mjs" in line
        ]
        self.assertEqual(len(browser_commands), 5)
        self.assertTrue(all("python/eugene_plexus_ui/static" in line for line in browser_commands))


if __name__ == "__main__":
    unittest.main()
