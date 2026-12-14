# Development plan

The [shared agent instructions](../../AGENTS.md) govern development across
repositories. See [testing and release](../maintenance/testing-and-release.md)
for checks and publication gates. The [October plan](../history/development-plan-2026-10-21.md)
preserves the original timing estimates, lane assignments and proposals.

## Decisions updated 2026-12-14

- P1–P3 and P10. Use branch CI, focused local checks, concurrent independent
  review for high risk and transparent handling of flaky tests.
- P4–P5. Build the recommended design default pending an answer. Record the
  outcome once on the issue. Keep private decisions private.
- P6–P9. Choose capacity and models for the task. One authorized lead owns
  merges and publication. Batch Edge updates according to readiness and
  actual GitHub availability.
- P11. Publish new checks with any pins they require. Independent specs work
  can still go first. Preserve the previous successful baseline for reduced CI.

## Appendix B. Coordinated row brief

The [issue generator](../../scripts/roadmap-issues.py) fills the brief from
[the queue](roadmap-rows.json). Reserve shared files and migration numbers
only where needed. Keep a maintainer's hand-written validation instructions.

```markdown
**Row:** <n>, <title> (roadmap.md)
**Lane:** <lane>     **Risk:** low | cross | high     **Size:** S | M | L
**Needs (merged first):** rows <n>, <n>
**Design:** docs/design/<doc>.md §<section>
**Open calls and the default to build:** <call>: <recommended option>
**Repositories:** <repos>     **Contract:** <yaml or none>
**Files you will likely change:** <paths>
**Do not change:** <files other lanes own right now>
**Store migration number (Workbench only):** <n>
**Validation:** <failing test for behavior, applicable checks otherwise>
**Done when:**
- <observable behaviour>
- CI green in every repository and integration green for multiple repos
- High risk only: the reviewer's findings answered
```
