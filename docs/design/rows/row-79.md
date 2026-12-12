# Row 79: Eugene's own MCP server, and an Antigravity plugin

Lane GW. Cross risk (a new door that takes client keys). Sources: Troy,
2026-12-08 ("prioritize Gemini + Antigravity"), roadmap row 79, the row 77/78
measurements (`docs/acceptance/row77-78-gemini-antigravity-run.md`),
Workbench's own `/mcp` (MR9b, `workbench-mcp.md`), gateway `routing.py`
(`/v1/models`), `admission.py`, `credential_first.py` and
`front_door_checks.py` (gateway#23/#24).

## 1. What it delivers

- **An MCP server at the gateway's `/mcp`** (Streamable HTTP, on the port
  the gateway already has). An agent such as Antigravity, Gemini CLI or
  Claude Code adds it once with a client key and can then:
  - `list_models`: the models this key may use, as `/v1/models` lists
    them, with each model's state (ready, asleep, loading, unavailable),
    its context length, and what it serves (chat, embeddings, image);
  - `model_status`: one model in detail: which machine serves it, whether
    it is loaded, and the last failure in the engine's words;
  - `ask_model`: send a prompt (and optional system text, files as text,
    max tokens, temperature) to a named local model and get its answer.
    This is the delegation tool: a cloud agent hands a subtask to a local
    model.
  - `embed`: embeddings from a named model, for agents that index locally.
- **An Antigravity plugin bundle** from the console's Connect page: a zip
  with the `mcp_config.json` entry (`serverUrl`, the `Authorization`
  header with the key) and a skill (`SKILL.md`) that tells the agent when
  to delegate (long summaries, bulk rewrites, private material that should
  not leave the machine) and how to pick a model from `list_models`.
- **A measurement**, recorded before any promise: does `agy` (or the
  Antigravity SDK) accept a custom model endpoint, so Antigravity could
  use an Eugene model directly as its own model? If it does, the console
  says how; if not, MCP delegation is the way, and the docs say so.

## 2. Design

- **Where:** the gateway, beside the other doors. It is a front door like
  `/v1/chat/completions`: client keys, person tokens and console sessions
  are checked by the same early check (`front_door_checks.py`) before any
  body byte is read, with a body limit of 1 MiB, and in the door audit.
  No new port.
- **Protocol:** the official MCP Python SDK's Streamable HTTP server (the
  series Workbench uses), stateless mode: no server-held sessions, so a
  restart loses nothing and two gateways need no shared state.
- **Admission:** `ask_model` and `embed` go through the same path as
  `/v1/chat/completions` and `/v1/embeddings` (the routing table, the
  key's model policy, rate, concurrency and budget, the gateway's
  parameters), so a key can do nothing through MCP that it could not do
  through the OpenAI door. `list_models` and `model_status` are reads and
  show only models the key may use.
- **What a key sees:** models and their state; the machine's *label* for
  the serving machine; never addresses, paths, other keys, people or
  config. An operator's console session sees the same through MCP; the
  console stays the place to change anything. MCP here is read and ask,
  never configure.
- **Streaming:** `ask_model` returns the whole answer (MCP tool results
  are whole); progress notifications carry tokens as they arrive for
  clients that show them.
- **The bundle:** made in the browser from the key the person picks (the
  console already holds Connect recipes, row 76). The key is written into
  the file the person downloads and nowhere else.

## 3. Repositories

specs (`gateway.yaml`: the `/mcp` path described, the tool schemas as
components), gateway (`mcp_door.py`, admission reuse, the door audit), ui
(Connect: the Antigravity plugin download, the MCP recipe for Gemini CLI
and Claude Code), website docs.

## 4. Tests that fail before

- gateway `test_mcp_door.py::test_list_models_shows_only_what_the_key_may_use`
- gateway `test_mcp_door.py::test_ask_model_is_admitted_like_chat` (a
  key with a model policy, a rate limit and a spent budget is refused
  through MCP exactly as through `/v1/chat/completions`)
- gateway `test_mcp_door.py::test_mcp_refuses_before_reading_the_body`
  (the door audit covers `/mcp`, `%0A` and every method)
- ui `ConnectAntigravity.test.tsx`: the bundle holds `serverUrl` (not
  `url` or `httpUrl`) and the chosen key.

## 5. Acceptance (CI, Linux and Windows)

`scripts/row79-mcp-acceptance.py`: a real agent, gateway and CPU
llama.cpp with the harness's tiny model; the official MCP client (and, on
Linux, `gemini mcp add --transport http` with Gemini CLI from row 78's
pin) lists the models, asks one, and is refused for a model outside its
key's policy. A sabotage run admits every key and must fail.

## 6. Calls

- **R79-C1** (where the server lives): the gateway's `/mcp`, recommended,
  versus a separate component. Default built: the gateway.
- **R79-C2** (what a key may see): models, their state and the serving
  machine's label; no addresses or config. Default built as written.

## 7. Size and risks

M-L, about 2 days. Risks: a second way in that drifts from the OpenAI
door's admission (prevented by calling the same functions, and the test
that compares them); MCP SDK churn (pin it as Workbench does).

## 8. The agy measurement (2026-12-11)

Antigravity CLI 1.5.26 (`%LOCALAPPDATA%\agy\bin\agy.exe`), run in a
temporary home (`USERPROFILE`, `HOME`, `APPDATA` and `LOCALAPPDATA` set to a
scratch folder), so Troy's sign-in and settings files were not read or
changed. Every `EUGENE_PLEXUS_*` variable was cleared. A recording listener
on `127.0.0.1:18791` showed the wire; a gateway built from this row's
branch (dev mode, a stand-in driver on `role:chat`) answered on
`127.0.0.1:18792`.

**Result: agy does accept a custom model endpoint, through the Gemini API.**

- `modelProvider: "gemini"` in agy's settings (the user file
  `~/.gemini/antigravity-cli/settings.json`, or a file for one session with
  `agy --settings <file>`), with `GEMINI_API_KEY` and
  `GOOGLE_GEMINI_BASE_URL=<origin>` in the environment, makes agy send
  `POST /v1beta/models/<name>:streamGenerateContent?alt=sse` to that origin,
  with the key in `x-goog-api-key`. Each turn is about 42 KB: agy's own
  system prompt and its tools.
- agy asks only for Gemini model names. Its default is
  `gemini-3.1-pro-preview`; `--model gemini-4-neon-low` sends
  `gemini-4-neon`. Any other `--model` is refused ("not recognized as a
  known model or custom model"). `customModels` is "an unknown setting" in
  a `--settings` file, and guessed shapes in the user file were not
  recognised.
- End to end, agy reached this row's gateway through the Gemini door and
  printed the stand-in's answer. On an install, the Gemini name reaches
  `role:chat` unless the person maps it under Settings → Gateway → Gemini
  model names, and the model needs a context larger than about 16,000
  tokens for agy's turn.
- The Antigravity SDK was not measured separately: agy is its CLI, and the
  settings above are agy's.

So the console has a recipe for agy ("Antigravity CLI": the two variables
and `{"modelProvider": "gemini"}`), and the plugin stays the way to keep
agy on Google's models and hand work to the person's own.

**One request went to Google during the measurement.** A guessed model
form, `--model gemini-api://127.0.0.1:18791/models/qwen-local`, was misread
by agy: it sent `POST https://generativelanguage.googleapis.com/v1beta/models/127.0.0.1:18791/models/qwen-local:streamGenerateContent`
with the dummy key `eugene-dummy-key` and the prompt "Say hello", and got
404. It carried no data of Troy's (temporary home, dummy key, a fixed
prompt). No further guessed forms were tried. agy's binary holds the
message "URL must not include a port", so `gemini-api://` model URLs
cannot name a gateway on a port.

**The plugin.** `agy plugin validate --strict` passes the zip the console
makes (a note only: no logo). `agy plugin install <folder>` installs it
(its target must be a directory, so the card says to unzip first)
(one skill, one MCP server), and an agy run connected to the gateway's
`/mcp` (initialize, the tool list, notifications) in the temporary home.
agy's plugin loader takes `serverUrl` or `url` for Streamable HTTP and
ignores `httpUrl`.

## 9. What building found

- **Gemini CLI 0.73.0 writes `url` with `type: "http"`**, not `httpUrl`,
  when `gemini mcp add --transport http` adds a server, and calls `httpUrl`
  deprecated when both are present. Both are Streamable HTTP. The console's
  recipe keeps `httpUrl`, which every Gemini CLI version reads that way (an
  older one reads a bare `url` as SSE). The acceptance connects both on the
  pinned CLI.
- **The key stays off the command line** (review). `gemini mcp add --header`
  and `claude mcp add --header` put the key in the shell's history. Both
  CLIs read `${EUGENE_API_KEY}` in a header when they start, measured in
  scratch configs against a local listener that recorded the header: Gemini
  CLI 0.73.0 from `settings.json`, and Claude Code from a user-scope entry
  written by `claude mcp add-json` with the JSON in single quotes (it keeps
  the variable's name as written). The recipes write the variable's name;
  the key goes in the variable, as Codex's recipe already does.
- **A disconnect leaked the key's lease** (review blocker B1). The MCP SDK
  cancels its task group again at every await, so a door awaited directly
  inside a tool was cancelled inside its own cleanup: the admission
  middleware's `release` and the drain's `leave` never ran, and the key's
  next request got 429. The door now runs in its own task, awaited through
  `asyncio.shield`; on cancellation it sees its caller disconnect and ends
  its own way, then the cancellation goes on. Tests cover both protocol
  versions, progress, `embed` and the outer deadline over a real socket;
  the acceptance checks a one-at-a-time key is served again after its MCP
  caller goes away.
- **DNS rebinding and `Origin`.** `/mcp` does not check `Host` or `Origin`.
  A rebinding page cannot use it: the credential is a header a page cannot
  make a browser send cross-origin without a preflight, the preflight
  (`OPTIONS`) answers 405 with no CORS headers, and a strict `Host` check
  would break the LAN names people reach the gateway by. Left as is.
- **Engine failures** (review S1). The cuts cannot read every path or host
  for sure (a folder with a space in it, a host name with no port), so what
  is left after them is passed on only up to the first separator, address,
  `name:port` or host name; a folder's last part is not passed on, secrets
  (`key=...`) are hidden, and a message with nothing left says to read it
  on the machine's page in the console.
- **The ship's lock check.** The gateway's new `mcp>=2.3,<2.4` is already an
  input of the release lock (Workbench's), but its `pyjwt[crypto]>=2.9,<3`
  was not (`>=2.10,<3` is), and a dependency change makes `ship.py` require
  every one. The gateway now names `>=2.10,<3`, which the lock (2.15.1)
  meets; no re-resolve is needed.
- **MCP 2.3 uses `httpx2`**, not `httpx`, for its client; the acceptance's
  client is built on it as Workbench's tests are.
- **The authority checks a key's model list too** (control's
  `client_admission`, at check and acquire). A gateway whose own model check
  is off still refuses `ask_model` for a model outside the key's list, so
  the sabotage turns both off: the gateway's check, and the authority's
  403 for a model.
- **The model's tools reach the routing table in process**: each tool calls
  the gateway's own app (`GET /v1/models`, `POST /v1/chat/completions`,
  `POST /v1/embeddings`) with the caller's credential headers only, so the
  admission, routing and refusals are the doors' own, and the metrics record
  the inner door's path.

## 10. Defaults built

- R79-C1 and R79-C2 as written in §6.
- `/mcp` is not cross-origin: no CORS headers, so a web page cannot call it
  with a person's key from a browser. MCP clients are programs.
- Stateless Streamable HTTP; `GET` and `DELETE` answer 405 with `Allow:
  POST`; a query string is refused (400), so a key cannot ride in an address.
- `model_status`'s last failure is the engine's words with addresses cut to
  "(an address)" and paths to their file name, at most 400 characters, and
  cut short as §9 says.
- `ask_model` and `embed` are marked neither read-only nor idempotent (they
  spend the key's budget and may reach a cloud model), so clients ask the
  person before they call them. `list_models` and `model_status` are
  read-only.
- At DEBUG, sse-starlette's log of every streamed chunk stays off (its
  logger is held at INFO), so a model's words and a prompt are not logged.
- The plugin's key is the key just made on the card, or one the person
  pastes. It is written into the downloaded file only.
- The acceptance uses row 78's Qwen2.5-0.5B (cached on the same CI shards)
  rather than the harness's Stories15M, so `ask_model` gets a real answer.
- Gemini CLI runs in the acceptance on Linux and Windows (the design said
  Linux); it works on both, and row 78 installs it on both.

None of these deletes data or keeps chats somewhere new.
