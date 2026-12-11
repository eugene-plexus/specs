# Row 78: Gemini Files, cachedContents and a live Gemini CLI acceptance

Lane GW. Cross risk. Size M. Issue: eugene-plexus/specs#150. Follows the first part of row 78
(`:embedContent`, `:batchEmbedContents`, `thinkingLevel: MINIMAL`; gateway e3042b6). The door is
`gemini.py` in the gateway, designed in [`../gemini-door.md`](../gemini-door.md).

## 1. What was built

- **Gemini Files.** `/v1beta/files` (list, get, delete) and the resumable upload at
  `/upload/v1beta/files` and `/upload/v1/files`, in the protocol the google-genai SDK speaks: a
  `start` request that names the file, then one or more `upload` requests that end in `finalize`.
  A File carries `name` (`files/<id>`), `uri`, `mimeType`, `sizeBytes`, `state: ACTIVE`,
  `createTime` and `expirationTime` (48 hours on). It is the same store file the OpenAI and
  Anthropic Files doors keep (row 53): the same owner rules (`owner_for`), the same 16 MiB per
  body and 30 day ceiling, the same "another owner's id reads as missing".
- **`fileData` on a generate call** is resolved from the caller's own files and carried inline
  (text decoded into the prompt, as `inlineData` is). A foreign or unknown file is "not found" and
  the engine is never asked. Only this gateway's own file addresses are accepted; any other
  address is refused naming the field.
- **cachedContents.** create, get, list, patch (`ttl` or `expireTime`) and delete, on `/v1beta`
  and `/v1`. A cache is a store file owned by the caller, of the media type
  `application/vnd.eugene-plexus.gemini-cached-content+json` (reserved: no door takes it from a
  client), whose expiry is the cache's expiry: there is
  no new gateway storage. `cachedContent` on a generate call prepends the cached `contents`,
  `systemInstruction`, `tools` and `toolConfig` to the request. A request that sets its own
  `systemInstruction`, `tools` or `toolConfig` beside a cache that holds the same one is refused,
  naming the field. A cache made for a model that does not resolve to the one the request names is refused too.
  `cachedContentTokenCount` is reported only if the engine reports it; it is never computed.
- **Thought signatures** need no code. The door already carries a part's `thoughtSignature` out
  of a stream and back in on the next turn. A test now pins both client shapes (section 3).
- **inlineData** accepts `mimeType` and the snake_case `mime_type` the current SDK sends (section 2).
- **Contracts.** `openapi/gateway.yaml` (the Gemini paths and schemas; the OpenAI `/v1/files`
  list, retrieve and delete answer in the Gemini shape for a Gemini key) and `openapi/store.yaml`
  (below). Consumers regenerated from their own `.venv`: gateway and store.
- **Store.** Two small additions the door needed, both in the store's own contract: `PATCH
  /v1/files/{fileId}` sets a file's end (`expiresAfterSeconds`, 1 to 30 days), which is how a
  cache's ttl is renewed; and an upload completed with no `partIds` joins every part in the order
  added, which is what a Gemini upload (no part ids on its wire) needs.
- **Acceptance.** `scripts/row78-gemini-cli-acceptance.py` (section 4), wired into CI.

## 2. What the wire showed

Measured on 2026-12-11, Windows, Python 3.12. The listener recorded each request and answered
with fixture bodies; nothing was sent to Google.

- **google-genai 3.9.0 defaults to `/v1`, not `/v1beta`.** Its files and caches calls go to
  `/v1/files`, `/upload/v1/files`, `/v1/cachedContents`. `/v1/files` is also the OpenAI and
  Anthropic Files door. The door tells them apart the way `/v1/models` already does: a Gemini key
  (`x-goog-api-key` or `?key=`) selects the Gemini shape and its errors. A bearer key keeps the
  OpenAI or Anthropic shape. Both versions' paths exist for every Gemini route.
- **Upload.** `files.upload` sends `POST /upload/v1/files` with `x-goog-upload-protocol:
  resumable`, `x-goog-upload-command: start`, `x-goog-upload-header-content-length` and
  `-content-type`, and a JSON body `{"file": {"display_name": ...}}`. The reply is a header,
  `x-goog-upload-url`, with an empty body. The SDK then `POST`s the bytes to that address with
  `x-goog-upload-command: upload, finalize` and `x-goog-upload-offset: 0` (more chunks: `upload`,
  the last one `upload, finalize`). It reads `x-goog-upload-status: final` and the File from the
  body `{"file": {...}}`.
- **The chunk requests carry no key.** The SDK does not repeat `x-goog-api-key` on them. Whether
  it follows the address's host depends on where `base_url` is set (measured against a listener
  whose `start` answered `https://example.invalid/...`): with `base_url` on the client, as nearly
  everyone sets it, the chunks went to `example.invalid` and failed to resolve; with `base_url`
  in the upload's own `config.http_options`, `_upload_fd` rewrote the scheme and host and the
  chunks reached the listener. So the gateway returns an absolute URL built from the request's
  own origin, which is right in both cases. The address is the capability, and so it is signed:
  `<store upload id>.<owner>.<mac>`, HMAC-SHA256 under a secret the gateway makes once and keeps
  private beside its config (as the video handles are). A forged or altered address is "not
  found" before the store is asked and before a byte of the chunk is read (the body limit checks
  it first). `upload_id` is cut from logged URLs, as `key` is, and `?key=` is stripped as before.
- **A finalize may be sent twice.** If the answer to the last chunk is lost, the SDK sends it
  again. The store now answers a second completion that names no part with the finished file (the
  same owner and upload) while the file lives, and the door passes that on instead of a 400. A
  retry after the file was deleted or ended is a 404 ("the uploaded file is gone").
- **A drift in the SDK.** google-genai 3.x sends snake_case on the wire for some fields:
  `inlineData` has `mime_type` and `fileData` has `file_uri` and `mime_type`. Both spellings are
  read; a part with the two spellings in conflict is refused naming the field.
- **Gemini CLI 0.73.0** (npm `@google/gemini-cli`, `latest`; `0.74.0-preview.0` is the preview).
  One prompt sends a routing classifier (`generateContent`, structured JSON, 3.8 KB) and a
  streamed turn (`streamGenerateContent?alt=sse`, about 40 KB: 31 KB of system prompt, 7.6 KB of
  eight tools, 0.9 KB of contents). The engine therefore needs a context of about 10,000 tokens;
  the 256 of the Stories15M test model cannot hold it. The acceptance uses Qwen2.5-0.5B-Instruct.
- **Thought signatures.** The CLI returns each `thoughtSignature` unchanged on the next turn, on
  the thought part and on the `functionCall` part. When a model gave none, it sends
  `skip_thought_signature_validator` on the call part. The SDK (3.9.0) returns the parts it was
  given unchanged. The door accepts all three and never refuses on a signature.

## 3. Defaults built for the open calls

- **R78-FILES-SHARED, default built.** The Gemini door shows the same store files as the other
  doors for one owner: a file made with the SDK is listed by `/v1/files` with a bearer key, and
  the other way round. The alternative, a separate Gemini namespace, would have kept two copies of
  one person's files.
- **R78-FILE-LIFE, default built.** A Gemini File lives 48 hours, as Google's does, and then the
  store's sweep removes it. A file made by the OpenAI door keeps its own life (until deleted)
  whichever door lists it; the Gemini door shows `expirationTime` only when it has one.
- **R78-CACHE-LIFE, default built.** A cache with no ttl lives one hour (Google's default). The
  longest is 30 days (the store's). `ttl` and `expireTime` are both accepted.
- **R78-CACHE-HIDDEN, default built.** A cache is a store file, but the OpenAI and Anthropic doors
  neither list nor read it as a file (a cache id is "no such file" there).
- **No data is deleted by these defaults.** Nothing is migrated; the store schema is unchanged.

## 4. Live acceptance

`scripts/row78-gemini-cli-acceptance.py`, in CI on Linux (part L1) and on Windows (part W1).

- **Stack.** The control root, the agent enrolled with it (which starts the store by itself), the
  inference-driver and the gateway, as row 53 runs them; the backend is a real llama.cpp CPU build
  (the agent's own installer, as DI7 does) serving Qwen2.5-0.5B-Instruct Q4_0 at a 16,384 context
  (pinned by revision and sha256, cached between runs). A recording relay sits between the driver
  and the engine. No graphics card is used.
- **Pinned.** `@google/gemini-cli` 0.73.0, from npm at run time; `google-genai` 3.9.0 (the
  acceptance requirements move from 2.33.0, measured for row 58, to 3.9.0, measured here; the
  row 58 acceptance runs again on 3.9.0 and must stay green).
- **Checks.** (1) `gemini -p` is answered through the door, its classifier's JSON parsing on the
  first try (one classifier call, not five) and its turn reaching the engine with the CLI's own
  prompt and tools. (2) A file made with the SDK's `files.upload` is ACTIVE for 48 hours, listed,
  shared with the OpenAI door, read by a generate call that names it (its words reach the engine),
  and "not found" for another key. (3) A cache made with `caches.create` is read, listed, renewed,
  used by a generate call (its contents and system instruction reach the engine), hidden from the
  OpenAI door, "not found" for another key and after its delete.

## 5. What building found

- **Run on this machine first** (Windows, CPU, llama.cpp b13171, Python 3.12, the CI's checks
  and nothing else): 14 checks passed. `gemini -p` answered in 7 to 8 seconds; its classifier
  asked once and the JSON parsed (`complexity_score` 80 and 85 on two runs); the turn carried
  eight tools and about 40 KB.
- **The CLI needs `role:chat` set.** A Gemini name Eugene does not know goes to the chat role
  (R58-NAMES), and with no model in that role the CLI fails with the gateway's own sentence:
  "No model has the role Chat. Give one that role under Routing > Model roles." The acceptance
  sets the role as the console does. Nothing changed in the door.
- **`cachedContentTokenCount` is the engine's count.** llama.cpp reported 3 cached prompt tokens
  on the cache-using call (the tokens it reused from the previous prompt), and the door passed
  that number on as it does for any call. It is the engine's reuse count, not the size of the
  cache. A call with no engine count has no field.
- **A check that could pass for the wrong reason was made to fail once.** With the Gemini door's
  owner replaced by one fixed owner (a copy of the file, restored after), the acceptance failed
  at the check that the SDK's file is the one the OpenAI door lists for the same key.
- **Not built:** what the brief did not name (Gemini batches, tuned models, the Live API). A
  file larger than one chunk goes in several: the SDK sends chunks of the size `start` names
  (8 MiB), each under the door's 16 MiB body limit, and the store joins them.

## 6. After the review

Found by the second model, fixed on the branch, each with a test that failed first.

- **The path matcher read `{name:path}` more strictly than the router.** A trailing or a doubled
  slash (`/v1/cachedContents/<id>/`, `/v1beta/cachedContents//<id>`) matched no template, so the
  body limit never ran and the whole body was read. `door_paths.matches` now matches what
  Starlette matches, and `test_door_audit`'s neighbour compares the two on probe paths. The same
  matcher kept `GET /v1/models/<id>/` out of client admission (older than this row); it no
  longer does. The 1 MiB JSON limit now says "1 MiB", not the file limit's words.
- **A cache is "no such file" on the OpenAI and Anthropic doors** for retrieve, delete and
  content, as it already was in their lists. Their lists step over caches until the page is full.
- **The cache's media type is reserved.** `/v1/files`, `/v1/uploads` and the Gemini `start`
  refuse it (any case, any parameters). A cache read for a generate call must parse as a cache
  and its `contents` must be a list, or the answer is a 400, not a 500; a bad request `contents[n]`
  is named at the request's own index.
- **The chunk address is signed** (section 2).
- **Older stores.** A store from before this row answers a cache's ttl change with 405 and a
  completion with no part ids with 400 "Bad parts". The door now says "Eugene's store is older
  than this gateway and cannot do this; update the store" (503) instead of an unrelated error.

### The second review

- **The signing key is checked.** A key file that is not 64 hex digits (32 bytes) is replaced
  by a new key, and one line names the file. An address signed under the old key is then "not
  found; start it again", never a 500.
- **Every refusal of a request's `contents` names the request's own index**, in the door's
  words (`contents[n]`) and the schema's (`contents.n`).
- **A finalize sent again after the file is gone** is a 404, not a 502. The store returns the
  file only while it lives (an ended file, before the sweep, is gone too).
