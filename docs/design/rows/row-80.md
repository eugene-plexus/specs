# Row 80: starter picks computed live

Lane LIB. Cross risk (library, specs contract, ui; the setup wizard's
first model). Sources: call STARTER-LIVE (Troy, 2026-12-12: Choice 1),
Troy's standing rule of 2026-12-08 (no model kind or provider uses a
curated list), `library/starter_review.py` (the monthly review, whose
ranking this row moves to request time), `starter.py`,
`GET /v1/catalogue/starter`, and the ui's `StarterSetPanel`, Home and
Discover. Supersedes row 64 (proof of CPU speed for the shipped set).

## 1. What it delivers

- **`GET /v1/catalogue/starter` ranks the hub at request time.** The
  picks are the hub's most-downloaded general chat models of each size
  class that this machine's llama.cpp build can load, scored against this
  machine as today. A model released this week shows the day the hub
  ranks it. No file to accept, no monthly review, no release gate.
- **The shipped `starter_models.yaml` goes,** and with it the monthly
  review workflow (`library/.github/workflows/starter-review.yml`), the
  review's CLI, the release checklist's 30-day gate, and the CPU proofs
  (`cpu_proof.py`). Row 64 is retired.
- **An expert's own list stays.** `starterModelsFile` still points at an
  operator's file (`source: configured`): an MSP that standardises on
  models keeps that. The answer says the list is theirs.

## 2. Design

- **The ranking is the review's steps 1-3, unchanged in substance:**
  - one ranked listing of GGUF repos by 30-day downloads, `expand[]`
    with `gguf` and `cardData`;
  - aggregated by `base_model` (case-folded; a multi-valued `base_model`
    is its own candidate, never merged);
  - a chat template in the repo's own `gguf` block is what marks a chat
    model (not `pipeline_tag`);
  - the parameter count of a class is the mode of its contributors;
  - the `SPECIALISED` and `DE_ALIGNED` name filters stay. They are rules
    about what a first model is, not a list of models;
  - the architecture must be in the installed llama.cpp build's own
    architecture list (the build the agent reports, not a pinned tag);
  - MoE classes as today (expert tensors in the file's tensor table).
- **Which repo and file (S80-C1):** among the repos whose card names the
  base model as their `base_model`, the most downloaded one that has the
  quant the fit picks (Q4_K_M first, as today's entries). There is no
  publisher list. A repo that names a different base model, or none,
  never stands in for this one. So a keyword-stuffed finetune is its own
  candidate and must win on its own downloads.
- **The licence (S80-C3):** no licence filter. The pick shows its
  licence, and a licence that is not a known open one (the review's
  `LICENCE_ALLOWLIST` becomes the "open" test, used only for wording) is
  marked "read the licence before commercial use" on the card.
- **Hysteresis:** none. A 30-day count already smooths a launch-week
  spike, and the rule is "the day it is released".
- **When it runs, and offline (S80-C2):** the first request computes,
  and the answer is cached on disk with its time, for 24 hours. A refresh
  after that happens in the background; the cached answer is served
  meanwhile. When the hub is unreachable, the cached answer is served
  with "as of <date>; the hub cannot be reached now". With no cache and
  no hub, the answer is empty with that reason; the client offers search
  (which needs the hub too). `reviewed` becomes `rankedAt` (a time).
  `downloads30d` stays, now as of `rankedAt`.
- **Machines with no graphics card (S80-C4):** with no CPU proofs, the
  recommendation is the largest dense entry whose file is at most 5 GiB
  and fits in memory. A MoE entry whose active parameters are 3B or fewer
  may win over a dense entry of a smaller class when it fits in memory.
  The reason says this is a size rule, not a measured speed, and names the
  file size. No speed is predicted. `starterCpuFloorTokensPerSecond` is
  removed; an expert setting `starterCpuMaxFileGiB` (1-64, default 5)
  replaces it.
- **Cost:** one listing call (one page of 100, as the review uses) plus
  one tree call per candidate's chosen repo (at most one per class: about
  seven). Done in the background, never on the wizard's click path when a
  cache exists.
- **Contract:** `StarterSet.reviewed`/`reviewedDaysAgo` give way to
  `rankedAt` and a `StarterSetSource` value `hub` (`shipped` is removed);
  `StarterModel.cpuProof` and the `CpuProof` schema are removed; `why`
  says "most downloaded <class> chat model on the hub in the last 30
  days: N downloads". Regenerate every consumer of `library.yaml`
  (library, ui, workbench, agent if it names it) and diff.
- **UI:** the panel shows "Most downloaded on Hugging Face, as of
  <date>" in place of "Reviewed <date>", the licence mark, and the offline
  sentence. Home and the setup wizard keep their one-click path.

## 3. Calls (defaults built)

- **S80-C1:** the quant repo is the most downloaded repo that names the
  base model as its `base_model`; no publisher list.
- **S80-C2:** computed on first request, cached 24 hours on disk,
  refreshed in the background, served stale with its date when the hub is
  down.
- **S80-C3:** no licence filter; a licence outside the open set is marked
  on the card.
- **S80-C4:** no graphics card: largest dense entry with a file of at
  most 5 GiB that fits (expert setting), or a MoE with at most 3B active
  parameters; a size rule, said as one.

## 4. Proof

- Unit tests on recorded hub answers (fixtures, no network): ranking,
  aggregation, the repo choice (a finetune with more downloads that names
  a different base does not stand in), the licence mark, the CPU rule,
  cache freshness, stale serving and the offline empty answer.
- `specs/scripts/s10-starter-check.py` (CI) is rewritten: it serves a
  recorded hub answer to the Library (a fake hub on a local port) and
  checks the 8 GB GPU and 16 GB RAM picks, then the hub going away (stale
  answer with its date).
- The ui tests for the panel's new wording and the offline sentence.

## 5. Do not change

- Discover's search, the catalogue's other endpoints, the fit arithmetic.
- The one-click run path (`run_worker.py`) except for reading the new
  fields.

## 6. Size and risks

M-L. Not high-risk (no auth, no files deleted), so no second-model
review. Risks: the hub's listing changing shape (fixtures from a live
call recorded by the builder, dated); a slow hub on the wizard's path (the
cache, and a short timeout on the click path with the stale answer).

## 7. What building found

Built 2026-12-12 on branch `r80-design` in specs, library and ui.

**The hub calls and their cost.** A ranking is one listing call:
`GET /api/models?filter=gguf&sort=downloads&direction=-1&limit=100` with
`expand[]` for `gguf`, `cardData`, `downloads`, `gated`, `tags` and five more
(`downloads` is the hub's 30-day count). Then, per class pick, one `tree`
call and HTTP Range reads of the picked file's GGUF header. Measured live on
a cold cache, 2026-12-12: 1 listing call (1,655,887 bytes, 0.21 s), 5 tree
calls, 11 Range reads (75,497,472 bytes: a Qwen header carries its whole
tokenizer), 2.29 s in all. A later refresh reuses an entry's shape when the
repo, file and size are unchanged, so it reads no headers. That listing,
the five trees and the picked headers' KV are the dated fixture
`library/tests/fixtures/hub-starter-2026-12-12.json`; every unit test and
`s10-starter-check.py` run on it.

**The click-path wait is 15 s** (`CLICK_PATH_SECONDS`). Past it the request
answers "still ranking" and the ranking finishes for the next request.
A failed attempt is not repeated for 60 s, so Home's poll does not hammer
a hub that is down.

**The cache** is `library-state.starter.json` beside the Library's state
file, in its data folder. It is written with `write_private_text`: a temp
file, fsync, `os.replace`, so a crash leaves the old file. It is keyed by
the hub's address, so one hub's ranking is never served as another's. It
is new data; nothing is deleted, and no chats move.

**`why`** reads "Most downloaded {class} chat model on {hub} in the last
30 days: N downloads." The panel's source line reads "Most downloaded on
{hub}, as of {date}." or, for `starterModelsFile`, "Your own list".

Decisions beyond the calls:

- **Which architectures the caller loads** is a query parameter,
  `architectures` (comma separated): the Library does not know the
  machine's llama.cpp build. Home and the panel send the llama.cpp
  engine's `gguf` `accepts` list. The cache keeps five candidates per class
  and builds an entry (tree and header) only for a candidate a caller
  needed, so another build's answer costs no new listing.
- **A repo with a de-aligned or specialised name is never handed out**,
  but its downloads count toward its base model. On 2026-12-12 the most
  downloaded repo naming `Qwen/Qwen3.5-9B` was an abliterated finetune.
- **A repo with no `base_model`** is its own candidate and can rank. A
  repo whose `base_model` names several models (a bundle) is excluded.
- **The single-repo "thin evidence" rule is dropped**: with downloads
  aggregated by base model, one repo can carry a class.
- **Split quants are never picked** (one download, one file).
- **Active parameters of a MoE** come from the header's KV (`expert_count`,
  `expert_used_count`, the feed-forward widths), not from a byte ratio,
  which said 4.9B for a 2.67B-active model.
- **The 70B class is empty** in the top 100 GGUF repos of 2026-12-12. The
  listing is not paged further; a class with no candidate is left out.
- **The wire drops `reviewed`, `reviewedDaysAgo`, `engine` and
  `cpuProof`** and gains `rankedAt`, `hub`, `hubReachable` and
  `openLicense`; `source` is `hub` or `configured`.
  `starterCpuFloorTokensPerSecond` became `starterCpuMaxFileGiB`
  (default 5, 1 to 64).
- **The release acceptance's 8B workload** (`s10-acceptance.py`) and LS2's
  D6 now read the last shipped 8B entry from
  `specs/scripts/fixtures/starter-gemma-4-e4b.yaml` as a configured list,
  so neither depends on what the live hub ranks that day.
  `starter-set-acceptance.sh` is archived; the CPU proof contract test is
  deleted.
- **The 8 GB GPU / 16 GB RAM pick** on the recording is the 30B MoE
  (`Qwen/Qwen3.6-35B-A3B`) with its experts in RAM, as with the shipped
  list (A3c); with no GPU and 16 GB it is the 4B by the size rule.
  `s10-starter-check.py` now runs on every CI run (it takes under a
  second).
