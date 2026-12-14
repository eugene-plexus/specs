# Roadmap

**The one roadmap, from 2026-10-21.** It holds every unfinished slice found by
an audit of the six roadmaps, every design doc, the memory files, the handoffs
and the open GitHub issues (2026-10-21). It replaces six roadmaps, retired
the same day; their full text is in `docs/history/`:
[`audience-roadmap.md`](../history/audience-roadmap.md),
[`adoption-roadmap.md`](../history/adoption-roadmap.md),
[`release-roadmap.md`](../history/release-roadmap.md),
[`experimental-model-roadmap.md`](../history/experimental-model-roadmap.md),
[`workbench-rich-content-roadmap.md`](../history/workbench-rich-content-roadmap.md)
and the milestones of
[`local-inference-control-plane.md`](../history/local-inference-control-plane-milestones.md).
The order is a first draft for Troy; his setups review may move rows.

**Track work by repository and issue number.** This catalogue includes
completed designs. Check GitHub for current status. In [the issue queue](roadmap-rows.json)
`separate` reserves manually tracked numbers outside bulk issue generation.
Rows 76 and 77 refer to Gemini setup and CLI backends. No specs issue is
linked for either. An old branch name is insufficient to identify a row.
[78](https://github.com/eugene-plexus/specs/issues/150),
[79](https://github.com/eugene-plexus/specs/issues/156) and
[80](https://github.com/eugene-plexus/specs/issues/157) are complete.
[81](https://github.com/eugene-plexus/specs/issues/158) tracks development tooling.

**The order (Troy, 2026-10-21).** What is more fundamental comes first: work
that costs more the later it is done, such as contracts other slices build
on, data formats and migrations, and security that must reach installs
before stable releases carry the feature it protects. After that, what helps
the most people comes first.

**Columns.**
- **From** names the source IDs. The design behind them keeps the calls and
  "what building found".
- **Size:** S is under a day, M is one slice, L is several.
- **Risk** follows the testing policy: high means auth, privileges,
  destructive file operations, migrations, installers or release gates.

## Releases

Batch routine changes on Edge. The lead starts stable qualification for a
version Troy requests or a milestone explicitly approved for release.
Review urgent stable fixes separately on the affected release line.
Keep versions within v0.7.x until Troy changes the ceiling. Pause Edge
shipping during qualification. See the [release policy](../maintenance/testing-and-release.md#release-qualification).

A request or hold applies to its stated scope. The December v0.7.6 pause
ended with that session. Neither elapsed time nor a completed row authorizes
a release. The following October milestones are historical planning notes.

| Release | When these rows are merged | Why it is a pause point |
|---|---|---|
| v0.4.0 | 4 and 5 | **Released 2026-10-27.** The trust work that must reach installs before a stable release carries TLS between machines (rows 3-6) is complete. It also carried rows 10, 24 and 70, first planned for v0.5.0 |
| v0.5.0 | 8, 32, 46 and 75, with the agent#38 and agent#34 fixes; 31i, 36 and 54 | **Released 2026-10-27.** Everything row 11 needs is in, and the gateway's queue changes next. The Mac system service, Skills, the limit on frozen trust and the version in the console reach stable before routing changes under them |
| v0.6.0 | 11, 12, 13 and 59 | Part 1 is complete: one fair queue, metric names that last, checked engine updates |
| v0.7.0 | the rest of part 2 (14, 15, 18, 20) | Speed work complete |

## 0. Local image models (Troy, 2026-12-08)

Troy paused the rest of the roadmap and put row 67 at the front. No open row
is needed for it to work correctly: row 61 (LoRA adapters for chat models)
and row 73 (vLLM installs) reuse what 67a builds, not the other way round.
See [issue 94](https://github.com/eugene-plexus/specs/issues/94) for remaining media work.

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 67 | **Local image models on stable-diffusion.cpp, then local speech.** 67a images: 67a-1 files already in the Library (recognition, every part of a model chosen per profile, stacked LoRAs with weights, sd.cpp installed and run like llama.cpp, image fit, routing on the image doors), 67a-2 search and download from the whole hub with companion files, 67a-3 generation settings and progress. 67b whisper.cpp and Kokoro; 67c Civitai | IMG, MEDIA-LOCAL, MED-later, SRC; MEDIA-ENGINE, MEDIA-FIRST (Troy, 2026-12-08) | L | cross | image users, creatives | Brief: issue #94 and its comments of 2026-12-08. No curated model list (Troy, 2026-12-08). Proved in CI on CPU builds; the GPU fit measurement waits for Troy's OK |

## 1. Foundations: cheaper now than later

Rows 3-6 should reach installs before a stable release carries LT1 (TLS
between machines). The next release, v0.4.0, comes after rows 4 and 5.

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 75 | **Show Eugene's version in the console.** Each machine's card on Machines says the version it runs (`v0.4.0`; an Edge install says "Edge" and the date of its build), and the bottom of the resource tree says the version of the machine serving the console. The agent works the version out from the seven commits it already records, matched against the published release manifests the update check reads, and keeps the answer, so it shows offline too. An install that matches no release says so, with its commits on demand | Troy, 2026-10-27 | S-M | cross | everyone; support and bug reports | First, at Troy's request: v0.4.0 is not easy to find anywhere in the console. A field on the agent's node report, read by Machines and the tree. No installer change |
| 1 | **Contract cleanup in one regeneration.** Cover four things: the decision backend's model revision (the contract promises a field the gateway drops), the dead `uiTheme`/`uiFontSize` settings, client `cache_control` carried to hosted Claude, and a check that every consumer's codegen lists each `openapi/*.yaml` | B2-REV, SET-1, PC6, codegen audit | S | cross | everyone; PC6 cuts hosted-Claude cost | Every consumer regenerates once, not four times, before rows 10-11 change contracts again. Call B2-REV (add the field, or fix the sentence) |
| 2 | **The shared acceptance harness behaves like the real server.** It needs the console log copy, the machine port and the client doors | memory `project_acceptance_and_instrument_traps` | M | cross | developers | Every later acceptance run goes through it. Today a check through it tests the harness, which is the project's recurring failure |
| 3 | **Rotate a machine's TLS key.** Two pins across an overlap | LT-ROT (`tls-between-machines.md`, later) | M | high | multi-machine | Today a changed root key strands every node. It needs a short design |
| 4 | **Agents learn a promoted root's address.** The endpoint and epoch reach the agents, and a pre-LT1 standby gets its pins | WS-ADDR, LT-OLDSB (`warm-standby.md`, "Found, not fixed") | M | high | multi-machine | The "root moved" contract that automatic takeover and every later standby build on |
| 5 | **Rotate the sign-in key, and change Eugene's passphrase** (re-sealing, the standby's copy included) | SI-ROT, SI-PASS (`sign-in-with-eugene.md`) | S+M | high | everyone who signs in | Rotation is cheapest while few apps cache the key. A passphrase that can never change is a hole |
| 6 | **Cut a patch release from a release tag while `main` has moved** | REL-PATCH (`release-script.md`; memory `project_issue_intake`) | S-M | high | everyone on stable | `release.py` qualifies `main`. A fix for stable has no path today |
| 7 | **Remove a person's data when the person is removed.** This covers chats, notes, documents, the past-chat index, server banks and connections, plus the rule for a person re-created later | W4, MRC27 (`workbench-v1.md`, `workbench-memory-and-documents.md`) | M | high | multi-person installs | Each new store adds another place to purge. Call MRC27 |
| 8 | **Installer pass.** Run the Mac service as a system daemon, which makes the macOS autostart claim true, and let both installers take `--label` | R2.6-mac, PLAT-START, NL-INST | L | high | Mac, multi-machine | Eugene runs in an account of its own, as on Linux (MAC-ACCT). Moving from a LaunchAgent is a migration, cheapest while Mac installs are near zero. Accept on GitHub's macOS runners |
| 9 | **Engine cache settings on a profile, sized from the machine.** This means `--cache-ram`, `--cache-reuse` and `--ctx-checkpoints`, with a RAM cache computed from free RAM; vLLM's CPU KV offload; and admission counting both | PC7, LD2 | M | cross | everyone running local models | The home of CB4's setting, DI2 and LD2. Measure llama-server's cache-update pause first. Call LD-C5 |
| 10 | **Measure people served at a speed.** A 1..N stream sweep through the gateway, adding agent-shaped load: hour-long sessions, the published pauses, and sub-agent bursts of 7-51. Report the knee, kept per runtime with its provenance | DI3, LD5 (replaces the 1-256 load test and creators items 1 and 3) | M | low | businesses; feeds rows 11, 13, 14 | Its result record is read by LD1's acceptance, DI5/LD3, the speed nudge and the creators' cards. Handoff `docs/private/handoff-di3.md` |
| 70 | **Policies per permission group.** A group gets a Policies section that the owner edits in the console: queue priority (read by row 11), the percent of context where Workbench starts summarising (row 26), and shared memory servers that its members cannot turn off (row 27). The gateway and Workbench read a person's policies from the root. A person in two groups gets the most generous value of each | GROUP-POLICY (Troy chose one row first, 2026-10-21), LD-C3, LD-C4, CTX-C2, MEM-INSTALL | L | high (permissions) | businesses, families sharing machines | Built before rows 11, 26 and 27, which read it. Permission groups already exist in control; this adds the policies to them. Needs a design. One adversarial review |
| 11 | **One fair queue in the gateway.** Waiting for a starting runtime, waiting for room in a pool, and a key over its concurrency limit become one queue, ordered by band, then person, then arrival. Refusals name their cause, and queue time is recorded | LD1, with WAKE and CB-C | M-L | high | every shared machine and agent user | One waiting mechanism before a second one appears. LD-C2 taken 2026-10-21: queue, reversing A5's no-queue rule. Calls LD-C3, LD-C4, WAKE and CB-C. One adversarial review |
| 12 | **Metrics export with names that last.** Prometheus `/metrics` on the gateway's own port, an optional OTLP exporter set from the console, decisions written as request rows, and the stored rollups served | LD4, B2-MET, MET-RU, the setups pass's Prometheus item | M | cross | businesses | Metric names become a public contract. Settle them once, before alerts and dashboards (row 38) depend on them |
| 13 | **Checked engine updates, and the drain they need.** Check a new build against the old one, roll the replicas, keep the old build on failure, and stop a gateway restart cutting streams | DI1, rolling upgrades (release §8, adoption, open threads) | L | cross | every install | Every install updates engines. The drain is reused by rows 15 and 44. Call DI-C3 |

## 2. Speed for everyone running local models

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 14 | **Wait or move by predicted time to first token; place new conversations by the tokens a replica holds.** Calibrate peak prefill per runtime (retained metrics, or a prompt-processing run in the profile benchmark), and read vLLM's `/load` | DI5, LD3, M4-LOAD, MD `--n-prompt` sweep | M | low | multi-replica installs | Needs row 10. Adopt only what beats CB3's rule |
| 15 | **Keep the prompt cache on disk across restarts** | DI2 | L | high (chats at rest) | everyone running local models | Needs rows 9 and 13, and a privacy review. Measure a hybrid model too. Call DI-C4 |
| 16 | **Apple unified memory in fit.** Fit misjudges a Mac worker today | LIB-PLATFORM | S | low | Mac | A fit verdict that is wrong is a setting that lies |
| 17 | **DFlash and EAGLE3 draft sidecars.** ggml-org already ships the files, which Eugene hides | SD-x, DFLASH | S-M | low | speed seekers | Builds on SD1 |
| 18 | **DeepInfer's small checks.** A truncated GGUF found before launch, vLLM's compile cache surviving a restart, 400s naming the field, trust-remote-code off by default | DI checks | S | low | everyone | Cheap. Each check that finds something is fixed in the same slice |
| 19 | **Repetition stop on by default, with evidence** | REP (`repetition-protection.md`) | M | low | everyone | Labelled evaluation, then compare with vLLM's detector |
| 20 | **"Same answer every time" setting** | DI7 | S | low | businesses, evaluations | vLLM's batch-invariant mode; measured on llama.cpp |

## 3. Features for the most people

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 21 | **The model author's sampling as a profile's defaults** (shown today, not applied) | M2-SAMP | S | low | everyone | Small and touches every chat |
| 22 | **Re-point a Library entry whose file moved** | M2-RELOC | S | low | everyone | Must never apply a profile to the wrong file |
| 23 | **Folder access for Workbench without a terminal.** The agent sets and removes the folder permission from the UI | C6-ACL (`workbench-files.md`) | M | high (privileges) | every Workbench folder user | Today an administrator runs `icacls`, which breaks the no-terminal rule. One review |
| 24 | **Client keys: rotate, and record last use** (`lastUsedAt` is never written) | CLIENT-KEYS (memory `project_agent_findings`) | M | cross | every app and tool user | Key hygiene for every connected client |
| 26 | **Long chats that outgrow the context.** Workbench compacts or summarises a chat that grows past its model's context | rich-content roadmap, out-of-scope list | L | cross | every Workbench user | Design first |
| 27 | **Memory extras.** Send my past chats to a memory server; model-proposed merges; provenance from web and tool results; more servers and install-wide servers; projects with their own folder, model and owner view | MV5-backfill, MV6-later, MV5a-later, MV7-later (not sharing) | S-M each | low-cross | every Workbench user | Call MV5-C4 for the backfill |
| 72 | **Hindsight memory server from the catalogue (MV5b).** One Hindsight per machine with a bank per person, the model unset until the owner chooses, a narrow `provides: memory-server` app link, labelled experimental. On Linux and agent-account installs only (MV5b-C1); Windows person installs later | MV5b, calls MV5b-C1 to C5 (answered 2026-10-21) | M | cross | Workbench users who want a memory server | Its store migration number is assigned when it starts |
| 28 | **Answer branches: delete, name, compare** | AV-later | S-M | delete is destructive | every Workbench user | |
| 29 | **Pictures in tool results.** One shared contract for images sent to the model, with the Job Site and MCP caps | RC3-caps | M | cross | every Workbench user | The contract lands in specs before any consumer uses it |
| 71 | **Model roles.** The owner tags each model with the jobs it does: chat, agentic, image, voice, music, reads pages, embeddings and others. Apps ask Eugene for the model of a role instead of a model name, and row 30's page reading is the first to. Per-group routing by role comes with row 37 | MODEL-JOBS (Troy, 2026-10-21) | M | cross | every install with more than one model | Today each feature has its own model setting in its own place (decision model, embedder, the model that keeps notes); they move onto roles. Needs a design |
| 30 | **Documents and folders extras.** Map-reduce over whole documents, opt-in OCR, PDF click-through, collections, Job Site folders, a file watcher, per-folder intervals | MR-later, MR7-later, MRC26 | M each | cross | every Workbench user | |
| 31 | **Reading and rich-content extras.** Display settings, speaker labels, CJK, a heading outline, artifacts from tool results, revision diffs, more chart types, a per-chat run switch, Firefox and Safari; a model's reasoning rendered as Markdown, collapsed (MD-24) | RD-later, RC-later | S-M each | low | every Workbench user | Do them in batches |
| 32 | **Skills** (Anthropic-style) | memory research | M | high (store migration, archive reader) | every Workbench user | Designed (`rows/row-32.md`). Call R32-OWNER |
| 33 | **Console: keyboard navigation in the resource tree, and settings search in the header** | UI-TREE-A11Y, SET-x | M | low | console users, accessibility | |
| 34 | **Open WebUI: hub search, images, updates** | C4-NEXT | M | cross | Open WebUI users | Includes deciding on `ENABLE_PLUGINS` |
| 35 | **Tray: unload models and keep serving** | R2.6-TRAY | M | high (a new credential) | Windows | Needs a narrow credential the tray can hold |

## 4. Several machines, businesses and vLLM

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 36 | **Machines says why a machine's announcement was refused** | R2.4-a | M | cross | multi-machine | Today it shows a probe error. A contract field plus an issue kind |
| 37 | **Routing profiles per person or group** (shared accounts, part two). Each group gets routing rules per model role (row 71) | SSO-ROLES (`shared-accounts-and-sso.md`) | L | high | businesses | Designed (`rows/row-37.md`): per-group role routing and allowed models. After rows 11, 70 and 71. Call R37-FIRST |
| 38 | **Dashboards for administrators: alerts, SLOs, longer retention, fleet views, wake cost** | ADM, HH-NEXT, MD-x | L | low | businesses | Designed (`rows/row-38.md`): 90-day history, fleet view, wake cost, SLOs, alerts with a webhook; after row 12 |
| 39 | **Operations rights for people who are not the owner** | CX-OPS | L | high | businesses | Designed (`rows/row-39.md`): powers for models, updates and logs, per machine, with a record of who did what. Calls R39-LOGS, R39-DELETE |
| 40 | **Usage and money limits per person and key** | KEY$, Shop, AD-BILL | L | high | businesses | Designed (`rows/row-40.md`): install-wide counters at control, token and money allowances per key, person and group, at the owner's price per served model (R40-LOCAL); after rows 11 and 24 |
| 41 | **Speculative decoding on vLLM**, including the overdue live vLLM run on current Edge | SD2 | M | low | vLLM | |
| 42 | **vLLM from its official container image** | VDK (business candidate) | M-L | cross | vLLM, businesses | Designed (`rows/row-42.md`): Docker or Podman with GPUs, the image pinned by digest, read-only model mounts, `docker stop` and an orphan sweep |
| 73 | **Eugene installs and updates vLLM, as it does llama.cpp.** It picks the build for the machine's GPU and CUDA, keeps two builds, checks a new one before switching (row 13's check), and supervises it | Troy, 2026-10-21 ("supported like llama.cpp eventually") | L | high (installs software) | vLLM users, businesses | Designed (`rows/row-73.md`): uv-made environments with the pinned vLLM and PyTorch, two kept, updates through row 13's check; after rows 42 and 13 |
| 43 | **Hardware health readout, and restarting on the cards that are left** | HWR, DI6 | M | low | multi-GPU | Host history already has temperatures |
| 44 | **Move a conversation's cache before planned maintenance** | DI2b | L | high | multi-machine | Designed (`rows/row-44.md`): DI2b as written, over the machine port's TLS; after rows 13 and 15 |
| 45 | **TLS for clients, next: DNS-01 ACME and tailnet certificates; narrow or rotate the CA; a header deadline on 8079** | LT2-ACME, LT2-CA | L | high | businesses | Designed (`rows/row-45.md`): 45a header deadline, 45b tailnet certificates, 45c the owner's domain by DNS-01 (lego), 45d replace the CA. Calls R45-TAILNET, R45-WILDCARD |
| 46 | **Freeze enforcement** | TOK-RES | S-M | high | multi-machine | Designed (`rows/row-46.md`): changes from other machines refused after 24 h without the root. Keys stay restorable from a backup: no machine-bound wrapping (R46-SCOPE, Troy 2026-10-22) |
| 47 | **Shared team knowledge, and sharing a project** | MRC25, MV7 sharing | L | high | businesses, MSPs | Designed (`rows/row-47.md`): owner-granted team collections (MRC25 taken), shared projects share knowledge, never chats; after rows 27 and 70. Call R47-LEAVE |
| 48 | **The Library at scale.** Paginate `/v1/models`, then design an answer to "the Library is down" | M2-PAGE, LIB-RED | S, then L | cross | businesses | Redundancy is design first |
| 49 | **Which machine hosts a model** | M6-PLACE | L | cross | multi-machine | Designed (`rows/row-49.md`): a ranked recommendation per machine with its reasons, and an opt-in automatic placement; after row 14 |
| 50 | **One model across machines with llama.cpp's `rpc-server`** | RPC (setups pass) | L | high | multi-machine | Designed (`rows/row-50.md`): the RPC server on loopback, carried over the machine port; builds must match; after row 43. Call R50-DIRECT |
| 51 | **Job Sites, banked items.** QR pairing, a re-pair warning, an auditor role, the worker checking signatures, Windows confinement, a tailnet origin | J-BANKED | S-M each | some high | multi-machine | Designed (`rows/row-51.md`): 51a QR code, 51b re-pair warning, 51c auditors, 51d the worker checks signatures, 51e AppContainer confinement, 51f tailnet origin (after 45b). Call R51-SHARES |
| 52 | **Per-person isolation for local MCP programs** | C5b-iso | L | high | multi-person installs | Designed (`rows/row-52.md`): Landlock on Linux, an AppContainer per person on Windows (after row 51e); the owner offers a program to everyone. Call R52-ENV |

## 5. Doors, developers and the platform half

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 53 | **One store for the platform half.** Design how files, batches, vector stores and stored responses are kept, owned and expired | PLAT (memory `project_platform_half_on_roadmap`) | L | high (store, migrations) | developers | Designed (`rows/row-53.md`): a new core component, `store`, on every install beside the gateway (R53-REPO, 2026-10-23); owner per person or key; 30-day expiry, quotas, real deletion; Files and Uploads first |
| 54 | **Stored responses and conversations, with the chain as the conversation key** | LD6 | L | high (chats at rest) | agent clients | Designed (`rows/row-54.md`): kept in row 53's store when apps ask (on by default, R54-DEFAULT), chained by id or by `/v1/conversations`, the chain as affinity key |
| 55 | **Batch jobs in idle time**, run as background-band traffic | LD7 | M | cross | developers, home batch jobs | Designed (`rows/row-55.md`): OpenAI's Batch API in the store, every line in row 11's background band, an estimate from row 10's measurement before it runs; after rows 11 and 53 |
| 56 | **Files, vector stores and `file_search`** | MRC24 | L | cross | developers | Designed (`rows/row-56.md`): vector stores in the store with Workbench's retrieval (copied), `file_search` run by the gateway with citations; after row 53 |
| 57 | **Responses: non-function tools and `compact`** | RSP-T | M | low | developers | Designed (`rows/row-57.md`): custom, local_shell, shell and apply_patch as functions and back; compact as an authenticated summary item |
| 58 | **A Gemini API door**, and the small Gemini items (mp3/opus speech, countTokens, dimensions) | GEM-D (gateway#5), GEM-x (inference-driver#7) | L, S each | low | Gemini SDK users | Designed (`rows/row-58.md`): 58a measure Gemini CLI and the SDKs first, 58b the door onto the shared path, 58c mp3/opus speech, countTokens, dimensions |
| 76 | **First-class Gemini CLI, Google GenAI SDK and Antigravity setup recipes.** Console Connect / Home recipes for Gemini CLI (`GOOGLE_GEMINI_BASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, no `/v1`) and the `google-genai` Python SDK; Workbench **Connections to other apps** recipes for Antigravity (`mcp_config.json` with `serverUrl`, which Antigravity requires instead of `url`) and Gemini CLI (`gemini mcp add --transport http` / `httpUrl`); matching docs and website guides | Troy, 2026-12-08 (prioritize Gemini + Antigravity) | S | low | Gemini CLI, Google GenAI SDK and Antigravity users | Quick win on top of row 58 and MR9b. Keeps every client's wire-exact key names under unit tests |
| 77 | **Antigravity (`agy`) and Gemini CLI subscription backends.** Wrap `agy -p ... --output-format stream-json` and `gemini -p ...` as model-only CLI backends in `inference-driver` beside `claude_code_cli.py` and `codex_cli.py` | Troy, 2026-12-08 (prioritize Gemini + Antigravity) | M | cross | Antigravity and Gemini subscription users | Measure current `agy` and `gemini` CLI flags and JSON/stream-JSON frames on the wire first; tools disabled, full child process-tree cancellation |
| 78 | **Gemini API door expansion and live Gemini CLI acceptance.** Re-measure current Gemini CLI and `google-genai` SDK drift; add `:embedContent` / `:batchEmbedContents`, Gemini Files (`/v1beta/files`), `cachedContents` translation, survivable thought signatures, and a live local-model Gemini CLI acceptance run | Troy, 2026-12-08 (prioritize Gemini + Antigravity) | M-L | cross | Gemini CLI and SDK users | Builds on row 58. Measure current upstream CLI first before changing wire translations |
| 79 | **Eugene Plexus MCP server and Antigravity plugin.** Expose local model discovery, health and model delegation over Streamable HTTP MCP (plus an Antigravity plugin/skill bundle) so Antigravity can delegate subtasks to local Eugene models and inspect the install; also verify whether `agy` or the Antigravity SDK supports direct custom model endpoints on the wire | Troy, 2026-12-08 (prioritize Gemini + Antigravity) | M-L | cross | Antigravity users | Uses client keys and existing gateway/agent contracts; measure `agy` custom-endpoint support before promising direct model routing |
| 59 | **More server-run tools.** Tavily, and remote MCP on Responses | P8-later | M | high (59b) | developers | Designed (`rows/row-59.md`): 59a Tavily; 59b remote MCP run by the tool driver, internet only, the caller's token never kept. Call R59-MCP |
| 60 | **Full interop conformance.** A separate-origin MCP proxy, network and device grants, sampling and elicitation, A2UI beyond forms | G-later | L | high (sandbox) | developers | Designed (`rows/row-60.md`): a second origin on the same port, per-app network and device grants, sampling and elicitation, more of A2UI |
| 61 | **LoRA adapters as Library items**, routed to replicas holding them | M2-LORA | M | cross | developers | Designed (`rows/row-61.md`): adapters listed under their base, loaded by llama.cpp and vLLM, routed only to replicas holding them |
| 62 | **A `runtime_name` dropdown** in place of free text | M4-DROP | S | low | developers | |

## 6. Engines and the Library's reach

| # | Slice | From | Size | Risk | Who | Why here, and what it needs |
|---|---|---|---|---|---|---|
| 63 | **Strata: the speed projection, and several GPUs** | STR-14 (agent#14) | M | low | multi-GPU | Designed (`rows/row-63.md`): read upstream first; layer split across cards; the projection as an opt-in |
| 80 | **Starter picks computed live.** The hub's most-downloaded chat model of each size class this machine can run, ranked at request time; the shipped list, its monthly review and the CPU proofs go (replaces row 64) | STARTER-LIVE (Troy, 2026-12-12) | M-L | cross | first-time users | Designed (`rows/row-80.md`): calls S80-C1..C4 |
| 65 | **Ollama: keep a model in the Library, and read a worker's own Ollama store** | CX9-KEEP | S-M | cross | Ollama users | |
| 66 | **Experimental engines: TensorSharp, NInfer, imp** | ENG-X, A8-NEXT | M each | low | tinkerers | Designed (`rows/row-66.md`): NInfer and imp adapters; TensorSharp researched first |
| 68 | **DeepSeek V4.x Flash through Eugene** | DI8 | M | low | Mac, businesses | Designed (`rows/row-68.md`): architecture, supplied template, DSML tool calls, own-head drafting; needs borrowed hardware to run |
| 69 | **Creators items 2, 4, 5 and 6.** A benchmark matrix, a shareable card, a presentation view, a public dataset (which needs a privacy design) | CR2, CR4-CR6 | M-L | low; dataset high | creators | Designed (`rows/row-69.md`): matrix, card, presentation view, opt-in dataset to the owner's own account. Call R69-DATASET |
| 74 | **DeepInfer as an experimental engine.** Wrap it as the other experimental engines are wrapped. First check that it has an online server and runs on a consumer card | DI-C5 (Troy, 2026-10-21: yes, at the end of the roadmap) | M | low | people trying new engines | Designed (`rows/row-74.md`): a gate first (an online server and a consumer card), then row 66's wrapping |

## Waiting on a call from Troy

Nothing is blocked on a call (2026-10-21). MV5b became row 72, installing
vLLM became row 73, and Dependabot grouping is housekeeping. Row 72's Workbench store migration is 29 to 30 (row 7 took 28, row 28 takes 29).

## Not scheduled without Troy

- **The standby takes over by itself** (WS-AUTO). It goes after row 4.
- **Job Sites:**
  - cross-site copy, with calls J92-J99, and the root MCP endpoint that comes after it;
  - an owner setting people's passwords (J12);
  - a standalone site install (J21);
  - managed-fleet enrollment (J16).
- **Mutual TLS and connection-bound tokens** (LT-C3).
- **The check pipeline and the secret filter.** If scheduled, it goes before row 58, so each new door is wired into the checks once.
- **Realtime** (P7).
- **Blueprints.**
- **Gemini code execution** (inference-driver#8).
- **A separate draft model** (SD3).
- **PB2's remainder:** the model's row saying when fit placed a profile differently, and "make it faster" on Home.
- **The Library deposit endpoint** (AS-8).
- **Retiring the three-port Compose file.**
- **The installer's `--channel` flag** (`settings-accuracy.md`): not now (Troy, 2026-10-21). The console sets the channel after install.
- **More than one control-root standby:** not now (Troy, 2026-10-21).
- **Connect an app on this machine** (old row 25, CONNECT): taken off 2026-10-21 (ROW25-SCOPE). Troy sees Workbench as an alternative to Claude Code and Codex, not a helper for them. The Connect apps page stays.

## Banked: built only when a trigger arrives

- Type coercion of tool arguments (A5-5), if a current model needs it.
- A runtime venv per component, when component dependencies conflict.
- Merging two gateways' metrics, if a second gateway is ever built.
- vLLM-Metal and multi-node vLLM.
- A per-format default engine (L10), and measured speeds for the nudge (LS9m, after row 10).
- The TypeSafe SDK example, when TypeSafe ships its SDK.
- Vercel's `/v1/evaluate`, once a real client exists to test it.
- Retiring DI4's escape per engine build, once llama.cpp #28249 lands.
- A reservation over-counted while loading (R3.2-b), when an engine reports load progress.
- Research orchestration, a code-execution service, an Office editor.
- SAML, tenant hierarchies, multi-region HA, compliance; automatic rollback, offline install, reproducible builds.

## Calls waiting for Troy

Every open call is in Troy's calls file, `docs/private/calls.md` (not in git;
Troy, 2026-10-21). The rows above name the calls they need. Each answer is
written into its design doc.

## Cleared: only a person's test was owed

Troy, 2026-10-21. These are built. What they still owed was a run by a
person, on hardware or accounts the project does not have, so they are not
carried forward:
- **Sessions and live checks:** moderated friend sessions (S10); the first
  real `release.py` run, which happens at the next release; the CI-flake
  watch; the TLS cost on a real engine.
- **Windows service and installer:** reboot-before-sign-in, tray and
  service-stop checks (R2.6, agent#20); installer `--join` end to end;
  Compose check 18.
- **Hardware we don't have:** a physical Mac and Mac/Linux path mappings
  (A4, R3.7, M11); native Linux boot; SYCL, OpenVINO and Arc; an 8 GB GPU
  baseline; two real GPUs; Kev on CUDA, ROCm and Metal.
- **Live or credentialed runs:** live vLLM runs (M4); hosted Jev through
  TypeSafe; Brave, image tools and Anthropic block captures (P8); the
  Anthropic `refusal` capture (R3.4); agent and gateway paths never run live.
- **Trust failure modes:** offline-node rotation, clock skew, a partitioned
  root, the sealed key across a container restart (M5); a promoted root
  under the keyring or passphrase file; the trust-design review.
- **Multi-machine:** the re-enrollment walk (R2.4-b); clearing `controlUrl`
  on the live install (M9); Job Sites physical checks.
- **Workbench:** MCP against real clients; MR6b on real questions; RC6 on
  Troy's install; accessibility and phone checks.

Build work a test once found stays above. The bugs go to GitHub, below.

## Defects found by the audit, filed as GitHub issues

These are not rows. Each was filed on 2026-10-21 on the repo that owns the fix:
- [ui#21](https://github.com/eugene-plexus/ui/issues/21): a 401 from any one
  component signs the person out of the whole console.
- [control#10](https://github.com/eugene-plexus/control/issues/10): PATCH
  accepts `securityMode: os_keyring` without checking the keyring works.
- [agent#23](https://github.com/eugene-plexus/agent/issues/23): runtimes
  started at boot skip memory admission (was R3.2-a).
- [workbench#17](https://github.com/eugene-plexus/workbench/issues/17): four
  small memory defects left from MV3 and MV6.
- [library#16](https://github.com/eugene-plexus/library/issues/16): an Ollama
  model's served name follows tag sort order, and symlinked folders are
  protected only in text.
- workbench#16, a flaky test, was already filed.

Not filed: a restart re-arms the NAS's 15-minute entry-point revert clock.
`entrypoint_setup.py` says the window runs from each start, so the code does
what its design says. File it only if Troy wants the deadline kept across a
restart.

## Housekeeping, not slices

- `support-matrix.md` still describes v0.2.0. Refresh it at the next release.
- Leftovers on this machine: the `hs` venvs, the `mv5b-*` pg0 instances
  (Windows and WSL), the gemini-cli scratch copy.
- Local venvs on Python 3.12, so `test_job_sites` stops failing only here.
- The memory note about the cross-component test repo not being in CI:
  confirm specs CI's pinned integration covers it, then retire the note.
- Taken 2026-10-21, small: the console logo gets the website's steel rim;
  the map panel shows a component's config once, in its settings section;
  Dependabot groups only minor and patch updates in every repo, as `ui`
  does; delete the merged `lt1` and `lt1-image` branches; the NAS entry
  point keeps its original revert deadline across an agent restart (an
  agent issue); the website leads with "A control plane for the machines
  you own" (LD-C6, in the next website change).

## How the old roadmaps were retired (2026-10-21)

1. Each old roadmap keeps its file in `docs/design/` as a two-line stub, so
   links from other docs still resolve.
2. Its full text moved to `docs/history/`, with its links rewritten to
   resolve from there.
3. `CLAUDE.md`'s "What to work on" and the README point here.
4. The stale status lines the audit found were fixed in the same change.
