# Row 61: LoRA adapters as Library items, routed to replicas holding them

Lane LIB. Cross risk. Sources: M2-LORA (`m2-model-library.md`: "Detected
and skipped with a reason, not modelled"), `llm-d-lessons.md` (llm-d routes
to replicas holding the adapter; llama-server's
`--lora-init-without-apply` and `/lora-adapters` switch adapters per
request: "Revisit when the Library learns adapters"), library
`formats/safetensors.py` `is_adapter_dir` and `scanner.py` (`SkipReason.adapter`),
agent `engines/mlx.py` `adapterPath`, gateway `routing.py`.

## 1. What it delivers

- **Adapters are Library items.** A GGUF LoRA (`general.type = adapter`)
  or a safetensors adapter folder (`adapter_config.json`) is listed under
  its base model ("2 adapters"), with its name, rank and base, instead of
  being skipped (safetensors) or mistaken for a model (GGUF, today).
- **A runtime can hold adapters.** On a llama.cpp or vLLM profile: "Also
  load these adapters". Each becomes a model clients can name:
  `<base alias>:<adapter>` in `/v1/models`.
- **Requests go to a replica that holds the adapter,** and the engine
  applies it to that request only.

## 2. Design

- **Library:** `LibraryModel` gains `kind` (`model` default, `adapter`) and,
  for adapters, `baseModel` (from `general.base_model.*` in GGUF or
  `base_model_name_or_path` in `adapter_config.json`, matched to a Library
  model by name or file hash; unmatched: "base not in your Library") and
  `rank`. Fit counts an adapter's file size.
- **Agent:** the profile field `adapters` [{model id, name}] on llama.cpp
  and vLLM.
  - llama.cpp: each as `--lora <path>` with `--lora-init-without-apply`
    (loaded, applied at scale 0 until a request asks).
  - vLLM: `--enable-lora --lora-modules <name>=<path>` and `--max-loras`
    from the count.
  - MLX keeps its one `adapterPath`; that runtime's model id names the
    adapter.
  - The runtime reports the adapters it loaded (`Runtime.adapters`), read
    back from `/lora-adapters` (llama-server) or `/v1/models` (vLLM).
- **Driver:** `GenerateRequest.adapter` (a name). llama.cpp: the request's
  `lora: [{id, scale: 1}]` by the id `/lora-adapters` gave it; vLLM:
  `model: <adapter name>`.
- **Gateway:** `/v1/models` lists `<alias>:<adapter>` for each adapter some
  replica holds; routing for that id considers only replicas whose runtime
  reports the adapter, then the usual balancing and failover among them.
  A request for an adapter no replica holds: 404 naming the runtimes that
  could load it.

## 3. Repositories

specs (`library.yaml`, `agent.yaml`, `inference-driver.yaml`,
`gateway.yaml`), library, agent, inference-driver, gateway, ui (adapters
under a model; the profile picker).

## 4. Tests that fail before

- library `test_scanner.py::test_a_gguf_lora_is_an_adapter_of_its_base`
  (today: listed as a model) and `test_a_safetensors_adapter_is_listed`
  (today: skipped).
- agent `test_llama_cpp.py::test_adapters_load_without_apply`,
  `test_vllm.py::test_adapters_become_lora_modules`.
- inference-driver `test_lora.py::test_the_request_names_its_adapter`.
- gateway `test_routing.py::test_an_adapter_routes_only_to_replicas_holding_it`.

## 5. Acceptance (CI, Linux, about 4 minutes)

The real llama.cpp CPU build with the harness's tiny model and a tiny LoRA
made for it (a fixture GGUF adapter): two runtimes, one holding the
adapter; requests for `<alias>:<adapter>` all reach that one and differ
from the base's answer with a fixed seed; a request for the base reaches
either.

## 6. Size and risks

L (the roadmap said M), about 3 days. Risks: an adapter applied to the
wrong base (the base match is checked at profile save and at load, and a
mismatch refuses naming both); llama-server's per-request `lora` field
depends on the build (checked against the managed build's `/props`).

**Calls:** none.

## 7. What building found

- **The managed build applies an adapter to a request that does not turn
  it off.** On llama.cpp b13171 (the CPU build the agent installs),
  `--lora-init-without-apply` does not hold an adapter at 0 for requests:
  `/lora-adapters` lists it at scale 1.0, and a request without a `lora`
  field, or with `lora: []`, gets the adapter. The engine keeps its own
  scale for any adapter a request leaves out. Only a request that names
  the adapter at 0 gets the base. The driver therefore names every id
  `/lora-adapters` lists on every request of a runtime with adapters:
  1 for the adapter asked for, 0 for each other one, declared or not. The
  acceptance records what the engine gives with no field and with
  `lora: []`, and asserts the explicit list. The design's "applied at
  scale 0 until a request asks" and `lora: [{id, scale: 1}]` were wrong.
  Checking the build's `/props` (§6) would not have found this: the field
  is accepted; its default is what differs.
- **No `adapter` kind.** Row 67a's `LibraryItemKind.lora` and `LoraDetail`
  serve both. A language model's adapter is a `lora` whose `lora.task` is
  `text`; `LoraDetail.baseModelIds` names the Library models it fits. An
  image model's LoRA stack never offers one, and an adapter list never
  offers an image LoRA.
- **No `GenerateRequest.adapter`.** The model id `<alias>:<adapter>`
  already carries the adapter to the companion driver, which lists one
  `DriverModel` (with `adapter`) per adapter its engine holds. The
  gateway routes by that id as it routes any model, so only replicas
  holding the adapter are candidates without new routing logic. The
  gateway adds the listing's `adapter` and `base_model`, the 404 naming
  the base's runtimes, and the declared-runtime match for the tier label.
- **Base match by shape, not by name.** The fixture adapter's metadata
  names its base `content/stories15M_MOE`, which matches no Library name.
  A GGUF adapter fits a GGUF model with the same `general.architecture`,
  `<arch>.block_count` and `<arch>.embedding_length` (what llama.cpp checks
  when it loads one), so every quant of one base matches. A safetensors
  adapter folder matches by `base_model_name_or_path` against the model's
  name, display name or repo id. Matching by file hash (§2) is not
  possible: an adapter's metadata does not carry its base's hash.
- **The profile entry is `{name, path, rank}`** (`AdapterEntry`), not
  `{model id, name}`: a runtime and its node need the path, as for every
  other part of a launch, and vLLM needs the rank (`--max-lora-rank`,
  rounded up to a rank vLLM accepts).
- **Not built here:** the agent does not yet read vLLM's `/v1/models`
  back into `Runtime.adapters` (its `loaded` stays unknown); a vLLM
  runtime in a container may need the adapter folders mounted.
- **Fit counts adapters now (follow-up `r61-fit`).** The Library has no
  profile-level fit: `GET /v1/models/{id}/fit` measures a model, and the
  agent's admission is the one place that reads a profile's launch (as
  for speculative decoding, whose companion the model's fit excludes and
  admission adds). So `admission.py` adds each adapter's file size,
  sized where the node opens it, to what the launch requires; for
  llama.cpp it also comes off the budget the Library is asked about, so
  `maxContextLength` agrees. The reason names each adapter with its size
  and the total ("Adapters add 1.5 GiB: shakespeare (1.0 GiB), pirate
  (0.5 GiB)"), and an adapter that cannot be sized is a warning, counted
  as 0. Test: `test_admission.py::test_a_profiles_adapters_add_their_file_size`.
  - **vLLM uses the file size too, not its slot arithmetic.** In v0.35.0
    (`vllm/lora/layers/base_linear.py`) each LoRA-able linear layer
    holds `max_loras` x `max_lora_rank` slots allocated up front in
    `lora_dtype`, inside the `gpu_memory_utilization` share. That is
    `count x largest rank` over every such layer of the model, which
    needs the model's layer sizes (and its architecture's LoRA-able
    modules). For adapters of one rank over all linear layers it equals
    the adapters' own size, so the file size stands in; adapters of
    mixed ranks, or fewer target modules, make it an under- or
    over-count. The share is fixed, so adapters change the verdict only
    when the model, its cache and the adapters together pass the share
    (`no`, as the weights alone would).
  - Image-model LoRAs are not counted (library#28 waits for GPU
    measurements).

### Fixture

llama.cpp's own LoRA test pair: Hugging Face `ggml-org/stories15M_MOE`,
revision `b6dd737497465570b5f5e962dbc9d9454ed1e0eb`, MIT licence.

- Base `stories15M_MOE-F16.gguf`, 73,466,432 bytes, sha256
  `1240dfc1957df9f3550dd6c1d9e64b466fc2f452d8bc34bd4e45e1a1e2ca6055`.
- Adapter `moe_shakespeare15M.gguf`, 16,364,896 bytes, rank 64, sha256
  `d1e0617d7e10de960639d18a4620ec8c6bb56343f45692830d3634a1a3e1fe1a`.

The acceptance is `scripts/row61-lora-adapters-acceptance.py`, on CI shards
L1 and W1.
