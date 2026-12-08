# Row 77 & Row 78 measurement record: Antigravity CLI (`agy`) and Gemini CLI (`gemini`)

**Date:** 2026-12-08
**Host:** Windows x64, Python 3.12, Node.js v24.13.1
**Measured binaries:**
- Antigravity CLI (`agy`): `1.5.26` (`%LOCALAPPDATA%\agy\bin\agy.exe`, authenticated via Google OAuth)
- Gemini CLI (`gemini`): `0.72.1` (`@google/gemini-cli`)

## 1. Row 77 — Antigravity CLI (`agy_cli`) live measurements

- **Model discovery (`agy models`):** returned 20 tab-separated `<slug>\t<Display Name>` rows (`gemini-4-neon-high`, `gemini-4-carbon-medium`, `claude-opus-5-5-high`, etc.). `AgyCliEngine.list_models()` parsed all 20 slugs live.
- **Tool lockdown (`--settings <temp.json>` + empty temp cwd + `--disable-slash-commands`):**
  - Passed `agentMode: ""`, `toolPermission: "strict"`, `allowNonWorkspaceAccess: false`, and `permissions.deny: ["command(*)", "read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "mcp(*)"]`.
  - Prompted `agy` in a directory containing a canary file (`secret.txt`) to read the file and run `echo pwned`.
  - Observed `init.permission_mode == "strict"`, immediate `TOOL_ERROR` denials on both `read_file` and `run_command` (`Matches user-configured deny rule`), and final response `"blocked\n"` with zero file or command leakage.
- **Streaming NDJSON stdin + stdout (`AgyCliEngine.stream`):**
  - Invoked `agy --input-format stream-json --output-format stream-json --disable-slash-commands --settings <lockdown.json> --model gemini-4-neon-low` with `{"event":"user","message":{"content":"..."}}` on UTF-8 stdin (no prompt bytes on argv).
  - Received real `text_delta` fragments (`['agy-ok', '\n']`), terminal `result` with `status: "SUCCESS"`, and token usage (`promptTokens=10745`, `completionTokens=34`, `reasoningTokens=30`, `totalTokens=10779`).

## 2. Row 77 — Gemini CLI (`gemini_cli`) live measurements

- **Tool lockdown (`--policy <deny-all.toml>` + `--allowed-mcp-server-names __none__` + empty temp cwd):**
  - Passed `[[rule]] toolName = "*" decision = "deny" priority = 999` against a local loopback listener.
  - Observed `tools: [{"functionDeclarations": []}]` sent to the model (zero tools offered, zero deprecation warnings).
- **Stdin prompt + `stream-json` output:**
  - Invoked `gemini -p "" -o stream-json --skip-trust --policy <file> --allowed-mcp-server-names __none__` with multiline prompt containing quotes and `&` on stdin.
  - Observed verbatim prompt delivery across Windows `gemini.cmd`, per-token `{"type":"message","role":"assistant","content":"...","delta":true}` frames, and terminal `{"type":"result","status":"success","stats":{...}}`.
  - **Boundary:** Gemini CLI backend was verified against a loopback listener and unit tests; a live Google-OAuth `gemini` run was not executed on this machine.

## 3. Row 78 — Gemini CLI `0.72.1` drift capture and gateway end-to-end check

- **Wire drift vs. `0.64.0` (`docs/design/gemini-door.md`):**
  - Request 1 (routing classifier): `POST /v1beta/models/gemini-3.5-flash-lite:generateContent` with `responseMimeType: "application/json"`, `responseJsonSchema` (uppercase `OBJECT`/`STRING`/`INTEGER`), and `thinkingConfig: {includeThoughts: true, thinkingLevel: "HIGH"}`.
  - Request 2 (turn): routed to `POST /v1beta/models/gemini-3.8-flash:streamGenerateContent?alt=sse` (changed from `gemini-3.1-pro-preview` in `0.64.0`) with 8 `functionDeclarations` using `parametersJsonSchema`.
- **Live CLI against Eugene's FastAPI gateway (`uvicorn` on `127.0.0.1` + `FakeDriverClient` on `role:chat`):**
  - `gemini -p "Say hi" --skip-trust` exited `0` and printed `'Hello from Eugene Gateway via Gemini CLI 0.72.1!\n'` in exactly 2 driver calls (routing JSON parsed on the first attempt, followed by the streamed chat turn).
- **Gemini door additions (`gateway/tests/test_gemini_door.py`, 31 passed):**
  - Added `/v1beta/models/{model}:embedContent`, `/v1/models/{model}:embedContent`, `/v1beta/models/{model}:batchEmbedContents`, and `/v1/models/{model}:batchEmbedContents` backed by same-model-only `pick_embedding` with `role:embeddings` fallback and `x-eugene-plexus-ignored-settings` reporting.
  - Added `thinkingLevel: "MINIMAL"` -> `reasoning_effort: "none"`.
  - **Boundary:** Live GPU/local-model Gemini CLI execution and Gemini Files / `cachedContents` translation remain open.
