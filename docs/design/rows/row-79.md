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
