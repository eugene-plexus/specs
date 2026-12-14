# Coding agents in Eugene Plexus

Use this policy across repositories and harnesses. The [development plan](docs/design/development-plan.md)
records decisions. A prior session's brief, permission or pause expires with its scope.
If a worktree has old instructions, check the current policy in the primary specs checkout.

## Choose the work

- Read-only investigations need no issue lifecycle. For a small fix use the
  existing issue and one outcome comment. Track unrelated defects in the
  repository that owns the fix. Leave ideas as ideas until requested.
- For coordinated [roadmap](docs/design/roadmap.md) work the lead writes a
  brief on a specs issue with the `row` label. Identify it by repository and
  issue number. Assign it, set `status:building` and respect its scope, reserved
  files and migration numbers. Size parallel work to conflicts and CI capacity.
- Builders edit branches only. One authorized lead checks every diff, merges
  and runs `scripts/ship.py`. Builders never commit or push `main` or run that
  script. High-risk work gets independent review by a second model.
- Continue within the current request through compaction. Tell Troy what was
  verified and what remains, in short, direct lists.

## Build and test

- Use `python scripts/worktree.py add r<row>-<slug> <repo> [<repo> ...]`
  or a descriptive fix branch. Use `--no-venv` for prose alone. Use each
  worktree's own environment for its code. A shared editable install can
  silently test the wrong checkout.
- Push OpenAPI changes on the specs branch first. Update `SPECS_REF` and
  regenerate in affected consumers. Check every plausible consumer of a
  shared or uncertain change. Keep pins UTF-8 without BOM. Skip repinning
  for prose. See [Contributing](CONTRIBUTING.md).
- For behavior changes and repairs, first demonstrate the failure with a new
  or existing test. For refactoring use existing behavior tests, for generated
  files verify reproducibility and consumers, and for prose check links and
  integrity. Run focused checks locally. Full suites and acceptance run in CI.
- Never touch a live install. Clear all `EUGENE_PLEXUS_*` variables before
  starting a test agent. Use isolated ports outside 8079–8083. Preserve user
  work and persistent test accounts. Restore mutations from a copy. Ask Troy
  before elevation, including Windows service or UAC validation.
- Stage by path. Never use `git add -A` in `agent` because runtime configs may
  contain secrets. Sign off with `git commit -s`. Run configured pre-commit
  checks once, via the commit hook if installed, otherwise on staged files.
- Push each branch. For two or more repositories use the automatic specs
  run with matching inputs. Use `python scripts/branch-ci.py <branch>` if
  inputs moved or a specs branch is absent. One observer tracks each run by
  URL and revision. A shell timeout leaves the result pending.
- For auth, privileges, destructive operations, migrations, installers or
  publication gates, cover the risk with real CI acceptance. At push set
  `status:review` and start independent review while CI runs. Fix blockers.
  Never silently rerun a flake. Fix it or open an issue and skip with
  `reason="<repo>#<issue>: ..."`. See [testing policy](docs/maintenance/testing-and-release.md).

## Decisions and completion

- Build the recommended option for open design calls. Send the decision ID
  and recommendation to the lead. Keep one editable answer in the private
  calls file. Disclose defaults that delete data or store chats somewhere new
  directly to Troy, even when enabling them is the better product choice.
  A design default grants no permission to operate on live data.
- Record the result, tested commits, CI links, review and defaults on the
  issue. Keep private details out. Update design when a decision changed.
  Set `status:green` only after required CI and review pass.

## Merge and publication

- A green branch may catch up without new CI when the merge is clean, no
  files overlap and candidate inputs are unchanged (MERGE-REBASE). If only
  `.github/workflows/ci.yml` overlaps, a clean merge and passing local
  `scripts/test_ci_workflows.py` suffice (MERGE-CIYML). Otherwise rerun CI.
  Merge `main` into pinned specs branches to preserve reachable commits.
  Fix or revert a merge that breaks `main` first.
- Keep checks that need pending component pins in the lead's local merge
  until `ship.py` can publish them together. Use `--one-push` for coupled
  helpers outside automatic detection. Re-resolve changed dependencies with
  `python scripts/release-inputs.py --resolve --uv <uv>`.
- Batch related Edge changes when useful. Ship when ready and authorized.
  Respect GitHub's actual retry and reset signals for the affected requests.
  See [GitHub access](docs/maintenance/testing-and-release.md#github-access).
  Edge advances on a verified matching image. Fix red CI before stable release.
- Publish a stable release only for Troy's explicit request or an explicitly
  approved release milestone, within the [version policy](docs/design/roadmap.md#releases).
  Routine patches accumulate on Edge. Keep all release qualification gates.

## Product rules

- A setting never shows a value other than the one in effect.
- A failure names its observed cause.
- Provide an easy default for beginners and an override for experts.
- Support the hardware people own. Detect each GPU and use its real memory
  for fit decisions.
- Expose operator settings in the GUI. Developer-only test switches are exempt.
- No terminal steps for end users.
- A bad config never stops a component from starting; its config endpoints
  stay reachable.
- Once a machine is connected, the person never opens another machine's UI to
  manage it.
- UI text leads with the state or the action, in one line. No internals.
- Write in the spirit of ASD-STE100: direct sentences, one action per step,
  one word for one meaning.
- Keep product promises. Test our integration with third-party tools. Do not
  weaken the promised behavior or rewrite copy to make a check pass.

## Architecture (immutable)

- Polyrepo with this shared specs repository. Components share schemas.
  Shared code is limited to the reviewed modules in `platform/manifest.json`
  and their verified vendored copies.
- OpenAPI 3.1 for everything. Codegen: `datamodel-code-generator` and
  `openapi-python-client` for Python, `openapi-typescript` for TypeScript.
  Never the Java `openapi-generator`.
- A routing gateway above per-backend inference drivers. Never collapse the
  two layers.
- Every component serves `GET /v1/config`, `GET /v1/config/schema` and
  `PATCH /v1/config`.
- One HTTP client per instance, built through the repository's `_http.py`.
- `time.perf_counter()` for durations, never `time.monotonic()`.
