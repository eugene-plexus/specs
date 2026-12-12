# Row 67: local image models and local media

Lane LIB. Cross risk. Sources: Troy, 2026-10-09 (memory
`project_image_models_after_v02`: after v0.2, Stable Diffusion-style
models in the Library with an engine to run them; keep general: Civitai as
a catalogue source, an engine `accepts` field, an image fit model by
resolution and batch, shared-file-safe delete, an image-generation
capability), `library-sources-and-engines.md` (ModelScope, Ollama
registry and Civitai not built), `workbench-media-screens.md` (the four
media screens exist; "local media models need their own admission
design"), `workbench.md` §8 (a GPU app admitted by the agent's ledger),
`images-run.md` (stable-diffusion.cpp, speaches and Kokoro unmeasured).
The audience research found no recorded demand yet; Troy put this at the
back.

## 1. What it delivers

- **Local image generation:** image models (Stable Diffusion 1.5, SDXL,
  Flux, as GGUF or safetensors) in the Library, run by stable-diffusion.cpp
  (wrapped and acquired like llama.cpp), served on the gateway's existing
  `/v1/images/generations`, and so on Workbench's Images screen and the
  `image_generation` tool.
- **Local speech:** text to speech and transcription engines (Kokoro;
  whisper.cpp) the same way, on the existing speech doors.
- **Civitai as a catalogue source** for image models, beside Hugging Face.

## 2. Design

- **Library:** recognises image model files (architecture from headers:
  SD1.5, SDXL, Flux; VAE and text encoders as companions, as projectors
  are), lists them with `capabilities: [image-generation]`; fit by
  resolution and batch (an image fit model: VRAM for the UNet or DiT at the
  chosen resolution, plus encoders and VAE); shared-file-safe delete.
- **Engines:** `stable-diffusion-cpp` (its server mode; managed builds per
  GPU like llama.cpp), `whisper-cpp` (server), `kokoro` (a pinned
  release); each an adapter with its GUI schema.
- **Admission:** an image or speech runtime takes VRAM like a chat runtime
  in the agent's ledger; Workbench's media screens see them as local
  models (`locality: local`).
- **Gateway:** image, speech and transcription doors route to local
  runtimes the way chat does, with model roles `image`,
  `text-to-speech`, `speech-to-text` (row 71).
- **Civitai:** a `CatalogueSourceKind` with search, model versions and
  downloads (API token optional), and its licence shown before download.

## 3. Repositories

library, agent, inference-driver (image and audio calls to the new
engines), gateway (routing), ui, specs (contracts: capability, source
kind, engine kinds).

## 4. Tests that fail before

Recognition of each file family; fit at 512, 1024 and 1536 px; the
adapters' argv; routing of `/v1/images/generations` to a local runtime.

## 5. Acceptance

CI on Linux with the CPU builds of stable-diffusion.cpp and whisper.cpp
and tiny fixture models: one image and one transcription through the
gateway. The GPU measurement is the orchestrator's on the 5090 when the
row is built.

## 6. Size and risks

L, built in parts (67a images, 67b speech, 67c Civitai). Risk: large
downloads and licences (shown before download); admission counting image
memory correctly (the fit model is measured on the 5090 first).

**Calls:** none.

## 7. What building found (67a-1, 2026-12-08)

Read off stable-diffusion.cpp at `master-1206-baf0da0` and its release
assets; measured in CI on CPU builds only (no graphics card here).

- **Loading and readiness.** Corrected by 67a-4 (§10): `sd-server` opens
  its port before the model is on the card. `--eager-load` only reads the
  files early; the weights load at the first picture, and
  `GET /sdcpp/v1/models/status` answers `configured` at once. So a 200
  there is not ready: the agent makes one small picture first.
- **One job at a time.** One mutex guards the context: a second request
  waits. The driver says so (no streaming, one picture at a time).
- **Residency.** The model stays loaded for the life of the process.
  `--max-vram` (sd.cpp's own memory budget) is set from what admission
  reserved for the launch, unless the profile sets one, so a low
  estimate offloads to the processor instead of failing. A runtime that
  autostarts at boot without admission gets sd.cpp's own default.
- **What the OpenAI route reads.** `/v1/images/generations` reads
  `prompt`, `n`, `size` (`WxH`), `output_format` and
  `output_compression`, nothing else. The driver sends only those, and
  the listing says sizes are multiples of 8. Edits are refused in 67a-1
  (`maxReferences` 0); they come with 67a-3.
- **LoRAs.** Per request, in an `<sd_cpp_extra_args>{json}</sd_cpp_extra_args>`
  tag at the end of the prompt, as `{"lora": [{"path", "multiplier"}]}`.
  The tag is parsed with no path resolver, so absolute paths work and any
  file the process can read could be named: the driver refuses a prompt
  that already carries the tag, before sending it, and adds the profile's
  stack itself with the node's own paths. sd.cpp keeps the stack in a
  `std::map`, so order is not preserved inside it; the merges are
  additive, so order does not change the result. The stack rides each
  request, so a profile's new stack needs no restart. Not measured: how
  long a change of stack takes on a real card (the weights are merged
  in); that is the 5090 measurement, with 67a-3. The native route needs
  LoRA files inside `--lora-model-dir`; the OpenAI route with the tag
  does not.
- **Folders.** `--model-dir` gets an empty folder of the runtime's own
  under the engine root; `--autodl` is never passed. (67a-4, §10: each
  Library folder follows it as a further root, read only.) A diffusers folder with a `unet/` loads with `-m`; one with a
  `transformer/` does not, and the Library says "no engine here runs this
  layout".
- **Builds.** Windows `cuda12` is built with CUDA 12.8.1 for compute
  capabilities 6.1 to 12.0, so it runs on an RTX 5090; it needs the
  `cudart-sd-bin-win-cu12-x64.zip` runtime beside it, which the plan
  fetches. Linux has no CUDA build: an NVIDIA card gets the Vulkan build,
  and the engine panel says so beside Install. The Linux builds are made
  on Ubuntu 26.04 and need its glibc; on older systems the exit says
  "GLIBC_x not found" and the agent names it.
- **CI evidence.** `scripts/row67a-sd-cpp-acceptance.py` on Linux and
  Windows: the agent's adapter installs the CPU build, the Library reads
  sd-turbo Q4_0 as an image model, the supervisor launches it, and a
  real driver makes a 512x512 PNG. The gateway's wake on the images doors
  is covered by its unit test, not by this script.

Defaults built (calls in `docs/private/calls.md`, 67a-C1 to C5): LoRAs
ride each request with node-local paths, not a launch folder (C1);
`--max-vram` from admission (C2); parts and LoRAs reach a node by its
folder mappings, a node copy carries the main file only (C3); Linux with
NVIDIA installs the Vulkan build (C4); a diffusers folder with a
`transformer/` is listed, not runnable (C5). Also built: the image fit's
constants (2048 bytes a pixel plus 0.5 GiB) are estimates until measured
on the 5090; recipe links (hub `base_model`) and `supported_models` wait
for 67a-2; a model that lacks a text encoder offers every text-encoder
part the Library lists; every companion restarts once on upgrade (its
managed keys changed).

## 8. What building found (67a-2, 2026-12-08)

Read off the hub's model API and stable-diffusion.cpp at
`master-1206-baf0da0`; no engine or graphics card was run.

- **Search by task.** The hub takes one `pipeline_tag` a query; two in
  one query answer nothing. The image kind asks twice (`text-to-image`,
  `image-to-image`) and merges by the sort field, with one cursor a
  pipeline. LoRAs are the hub's `lora` filter on the same tasks.
  `library_name` is `diffusers` or `diffusion-single-file` for image
  repos that carry no task.
- **A repo's files.** A diffusers folder is one candidate that keeps its
  folders (`keepFolders`); a GGUF repo is a candidate a quant; loose
  safetensors are classified by their own tensors (16 header reads at
  most). The engine's folder names (`text_encoders/`, `vae_approx/`,
  ...) are never part of a diffusers folder: a publisher repo that holds
  both keeps its single files as parts.
- **The parts plan** (`POST /v1/catalogue/companions`). The recipe is
  linked by the repo's `base_model`, which quantized repos set to the
  publisher's repo, the repo the recipe's `model_url` names. With no
  recipe, the publisher's `text_encoder*/config.json` says which
  encoders the model was made with (T5, CLIP-L, CLIP-G by width, else a
  language model). The order is the brief's: Library (same name and
  size), the model's repo, the publisher's repo, then a hub search.
- **The hub search for a part.** The recipe's label less the words that
  name the kind, plus the publisher's encoder size from its bytes and
  dtype ("Qwen 3 Text Encoder" with an 8.04 GB bf16 encoder is
  "Qwen 3 4B"). Results within 0.8 to 1.15 times that parameter count,
  and of the publisher's `model_type` when any are, are kept: a search
  for "Qwen 3 4B" also returns Qwen 3.5 4B. A vision-language encoder's
  GGUF leaves out the vision tower, hence the low bound.
- **Downloads.** Every file of the set goes into the model's folder, so
  67a-1's same-folder pairing finds it. A part the Library holds is named
  on a profile the download saves when the model is in the Library; with
  an operations token it is held to the profile route's rules (no part
  outside the Library's folders, no environment). Two files of one job
  that would be written under one name are refused, naming both.
- **Recipes** come from the agent (`EngineDescriptor.recipes`), read from
  GitHub at the installed build's tag the first time the build is seen
  and kept beside the builds. The running engine's own list
  (`/sdcpp/v1/recipes`) needs a loaded model, so it cannot plan a
  download.
- **Node copies.** A copy keeps each part and LoRA at its own name in its
  Library folder, which is where the launch opens it (each part is
  resolved through its own plan). Before this, a part in another Library
  folder cancelled the whole copy.
- **Not reachable without a licence.** A gated publisher repo (FLUX.1-dev)
  answers no configs or headers until its licence is accepted with a
  token, so the plan names its parts from the recipe alone and warns.

Defaults built (calls in `docs/private/calls.md`, 67a-C6 to C8): a part
found only by search is chosen, smallest of 4 bits a weight that fits
(C6); a part the Library holds is used where it is, through a saved
profile (C7); recipes are read from GitHub at the build's tag (C8).
67a-C3's Choice 2 is built. Nothing is deleted and no chat is kept
anywhere new.

## 9. What building found (67a-3, 2026-12-08)

Read off stable-diffusion.cpp at `master-1206-baf0da0`; run in CI on the
CPU builds only (no graphics card here).

- **Two routes, and only one takes Library LoRAs.** The native route,
  `POST /sdcpp/v1/img_gen`, is a job: it answers 202 with an id, and
  `GET /sdcpp/v1/jobs/{id}` gives its stage, its step out of how many,
  a preview while it samples, and the finished images; a job can be
  cancelled. It takes the negative prompt, steps, guidance, seed,
  sampler, scheduler, strength, an init image, reference images and a
  mask as fields. But it opens a LoRA only by name inside
  `--lora-model-dir`, and a runtime has no such folder (`--model-dir` is
  an empty folder of its own, 67a-1). The OpenAI route takes absolute
  LoRA paths in the prompt's tag, but has no progress and no previews.
  So a request with no LoRA stack takes the native route, and one with a
  stack (the profile's or the request's) takes the OpenAI route (call
  67a-C9). A runtime whose profile has a stack lists no streaming.
- **What the loaded model takes.** `GET /sdcpp/v1/capabilities` gives
  the defaults (steps, guidance, sampler, scheduler, size, strength), the
  sampler and scheduler names, the largest size and batch, and whether
  this model edits from an init image, from reference images, or with a
  mask. The driver reads it (kept 30 s) and the gateway lists it as
  `x_eugene_plexus.image_local`; the gateway refuses a sampler or
  scheduler the engine does not name. While sd-server is loading, the
  driver lists what 67a-1 measured (no edits, no progress).
- **Edits.** sd-turbo and the SD 1.x, 2.x and SDXL families edit from one
  init image, with `strength`; models such as Flux Kontext take reference
  images. The native route sends whichever the model takes. The OpenAI
  edits route turns every picture into a reference image, so an edit with
  LoRAs on an init-image model is refused with words that say why
  (67a-C11).
- **The tag stays ours.** The driver writes the tag's JSON on one line
  with `<` and `>` escaped (`\u003c`, `\u003e`), so no text in it can
  close the tag, and still refuses a prompt or negative prompt that
  carries one. sd.cpp parses the tag with a recursive `std::regex`, whose
  stack use grows with the match, so the tag is capped at 4096
  characters (about 30 LoRAs). Not measured: the stack a Windows thread
  of sd-server allows.
- **A request's LoRAs are Library files.** The gateway asks the Library
  for each one, by item id or by path, live, and refuses one that is not
  an item or is not a LoRA; when the Library cannot be asked it answers
  503 and names the cause. The driver maps the Library path to this
  machine's path through the folder list the agent gives an image
  companion (`imageLibraryFolders`), and refuses `..`, a link that
  leaves the folder, another file type, and a missing file. A request's
  stack adds to the profile's (by file) or replaces it. Every image
  companion restarts once on the upgrade (its managed settings changed).
- **Seed.** OpenAI's image API has no seed, so a top-level `seed` is
  still refused, and the refusal names `x_eugene_plexus.image.seed`; -1
  or none is a new seed each time. Whether the same seed gives the same
  bytes on the CPU build is recorded by the acceptance as
  `sameSeedSameBytes` (see the CI evidence below).
- **Progress.** The gateway sends `x_eugene_plexus.progress` events only
  to a stream that asked (`x_eugene_plexus.image.progress`), so an OpenAI
  client never meets an event type it does not know. Workbench streams a
  local model that reports progress, and shows the stage, the step and up
  to two previews on the running result (67a-C12); the console's
  playground does the same when its stream box is ticked.
- **Settings in the apps.** Workbench's Images screen and the playground
  show a local model's settings behind a closed disclosure, with the
  engine's defaults as placeholders; an empty box sends nothing.
  Per-request LoRAs are API only for now (67a-C10).
- **CI evidence.** `scripts/row67a-sd-cpp-acceptance.py` now goes on
  through a real gateway over the driver: the listing carries the
  engine's settings, a seeded request and a second with the same seed
  each give a 512x512 PNG, a top-level seed is refused, a stream that
  asks hears progress before its PNG, an edit from the first picture
  gives a PNG, and a prompt with the tag is still refused. A per-request
  LoRA is not run there (it needs a LoRA made for sd-turbo); the unit
  tests cover its resolution and refusals. Not measured: how long a
  change of LoRA stack takes on the 5090.

Defaults built (calls in `docs/private/calls.md`, 67a-C9 to C12): the
route by LoRA stack (C9); per-request LoRAs in the API only (C10); an
edit with LoRAs refused on an init-image model (C11); Workbench shows
progress and previews for a local model with no switch (C12). Nothing is
deleted and no chat is kept anywhere new.

## 10. What building found (67a-4, 2026-12-09)

From the first GPU run (specs#149: RTX 5090, stable-diffusion.cpp
`master-1206-baf0da0`, CUDA 12 build) and upstream's source at that tag;
built and run in CI on the CPU builds only.

- **What sd-server may read.** A file a request names (a LoRA in the
  prompt's tag, a DGL input) is read only under a model root: each
  `--model-dir` (repeatable), `--lora-model-dir` (one folder) and
  `--hires-upscalers-dir` (`async_jobs.cpp` `allowed_dgl_path`,
  `configure_server_file_access`), checked after links are followed. The
  files named at launch (`-m`, each part) are allowed by name. 67a gave
  one empty root, so every request LoRA was refused ("file model read
  denied"). Now the runtime's own empty folder stays the first root and
  each Library folder, as this node opens it, follows: the same paths the
  driver gets as `imageLibraryFolders` (call 67a-C13). A profile LoRA this
  node opens from its own copy adds that copy's folder.
- **What a further root exposes.** Read off `model_catalog.cpp` and
  `runtime.cpp`:
  - *Writes:* none. sd-server writes only under its output folder
    (`--output-dir`, else `<working directory>/output`, the binary's
    folder here), and only for DGL scripts; a download goes into a root
    only with `--autodl`, which Eugene never passes. A slot may no longer
    name `--lora-model-dir`, `--hires-upscalers-dir`, `--output-dir` or
    `--dgl-dir` (`declaration_problem`), beside the flags it already could
    not.
  - *Catalogue:* `GET /sdcpp/v1/model-files` lists the files in a root's
    top-level folders named for a part kind (`checkpoints`, `vae`,
    `text_encoders`, ... 12 names), with ids that carry the root's hash;
    a root's `recipes/*.json` (1 MiB each at most) are read as user
    recipes, which only a client that switches the model through
    sd-server's own model route uses. Eugene never does, and sd-server
    listens on loopback.
  - *Cost:* at start, 12 listings of each root's top level (one a part
    kind) and a walk of any folder named for a part kind. For each
    native picture and each `/sdcpp/v1/capabilities` read (the driver
    keeps it 30 s): one listing of each root's top level and a walk of a
    top-level `loras` or `lora` folder. `--lora-model-dir` was refused
    for this: one folder only, and sd-server walks all of it, every file,
    for every picture.
  - A Library folder the agent learns after the start is a root from the
    next start; until then sd-server refuses its LoRAs, and the driver
    says to start the model again.
- **Ready means loaded.** `--eager-load` only moves the file reads ahead
  (`load_all_params_eagerly`); the context reaches the card at the first
  picture, and `GET /sdcpp/v1/models/status` has two states, `empty` and
  `configured`. So after the first answer the agent makes one picture: 1
  step, 64x64 or the smallest the model takes (`limits` and the recipe's
  `size_multiple`), waited to its end with no time limit of its own; the
  startup budget still flags a load that runs on. The runtime is
  `loading` until it answers, and only then `ready` (call 67a-C14).
  `--eager-load` stays: it moves the reads before the port opens.
- **The warm-up keeps nothing.** It goes to sd-server's A1111-style
  `POST /sdapi/v1/txt2img`, which runs the same generation as the native
  job route (`generate_server_images`) and answers with the picture. The
  native route was not used: it keeps a finished job, picture included,
  for `--completed-ttl-seconds` (600 s), under an id made of the time and
  a counter, so a client on the machine could find it. txt2img writes no
  file and clears its preview at the end; the CI run checks that the
  output folder was not made.
- **A failed warm-up is a failed start.** The agent stops the engine
  (`SupervisedProcess.fail_start`) and reports it `crashed` with
  sd-server's own words (`{"error"}`, or `{"message"}`), plus what the
  engine's output says when an exit signature matches (out of memory, a
  missing part). It is never ready, so it is not retried by itself.
- **The fit's constants** (`fit.py`): required = files + 1 GiB a card +
  4 KiB a pixel, replacing 2048 bytes a pixel + 0.5 GiB. Peak less files,
  measured: SD 1.5 1350 / 2387 MiB at 512 / 768 px; SDXL-turbo 751 /
  2998 / 4896 MiB at 512 / 768 / 1024 px. The formula gives 2048 / 3328 /
  5120 MiB, so it covers every point; SDXL at 768 px (330 MiB to spare)
  and 1024 px (224 MiB) bind. SD 1.5 at 1024 px peaked lower (3813 MiB),
  most likely tiled decoding; not modelled, so over-counted. LoRA memory
  was not modelled here: one LoRA of 135 MB added 3.7 GiB to the peak
  (library#28; see section 11).
- **The LoRA in CI** is pbarbarant/sd-sonio
  `pytorch_lora_weights_healthy.safetensors` (MIT, 3.4 MB, made for
  stabilityai/sd-turbo, diffusers `lora_A`/`lora_B` names), pinned by
  revision and sha256.

Defaults built (calls in `docs/private/calls.md`): each Library folder a
model root (67a-C13); ready only after one small picture (67a-C14).
Nothing is deleted and no chat is kept anywhere new.

## 11. What building found (library#28, 2026-12-12)

The image fit left LoRA memory out, and one measurement said +3.7 GiB for a
135 MB LoRA. 43 more runs on the RTX 5090 (sd.cpp `master-1206-baf0da0`, CUDA
12, sd-server's own card memory sampled every 10 ms, 512 px, a cold start
per point) found the cause and a better default. Call LORA-APPLY is answered
(Troy, 2026-12-12): choice 1.

- **sd-server has `--lora-apply-mode auto|immediately|at_runtime`.** `auto`
  merges unquantized weights and applies a quantized model's LoRA at
  runtime. For fp16 weights it is `immediately`.
- **`immediately` (sd.cpp's default) merges the LoRA into a copy of every
  base weight it touches, and keeps the copy until the process exits.** A
  request with no LoRA does not free it. Each distinct stack and each weight
  makes another copy; going back to one already made costs nothing. SD 1.5
  with the LCM LoRA at 10 weights grew +1636 MiB each, to 15.5 GiB. The
  extra is the bytes of the base tensors the LoRA touches, plus the file:
  not its rank, not the picture size. SD 1.5 (diffusion model 1640 MiB):
  whole-network LoRA +1636, attention-only +672 at any rank. SDXL-turbo
  (4900 MiB): LCM-SDXL +4886, attention LoRAs +1452 to +1822. The first 3.7
  GiB was two copies: the first apply and one weight change. `--max-vram`
  caps it softly by evicting copies (re-applying takes 1 to 2 s).
- **`at_runtime` costs about the LoRA files' size** (+130 MiB for a 135 MB
  file, +386 for 404 MB, +376 for LCM-SDXL, +166 to +388 for a stack of
  two), flat across weight changes. A picture with a LoRA takes 0.2 to 0.5 s
  longer at 512 px (0.44 s to 0.6 to 0.85 s on SD 1.5, 8 steps); a picture
  with no LoRA is not slower.
- **Not measured:** a full card with no `--max-vram`; SDXL base; a GGUF base
  (`auto` documents runtime application there); the `at_runtime` cost at
  1024 px or 30 steps.

What was built:

- *Agent:* a curated flag `loraApplyMode` (`--lora-apply-mode`; a select:
  "Apply per picture (less memory)" = `at_runtime`, "Merge into the weights
  (faster, uses up to the model's size again per stack)" = `immediately`, and
  `auto`). Unset, Eugene passes `--lora-apply-mode at_runtime`, and the
  field's `unsetMeans` says so. The flag is reserved: a part may not take
  its name. It is an operations flag, like the other text flags.
- *Renamed upstream (checked in the source at `master-1233-571e42f`):* the
  canonical names are `auto`, `merge` and `forward`. Upstream commit
  `bdf4642` (2026-12-09, "refactor: rename LoRA apply modes to merge and
  forward", #2559) renamed them; `str_to_lora_apply_mode` and the help text
  still read `immediately` (merge) and `at_runtime` (forward) as *deprecated
  aliases that will be removed in a future release* (`docs/models/lora.md`).
  Builds before it know only the old names. The first published build with
  it is `master-1217-e3a0da8` (1214 to 1216 were not published; 1213 lacks
  it; the measured `master-1206-baf0da0` predates it). So the profile keeps
  its stored values (`at_runtime`, `immediately`, `auto`), and the agent
  spells them as the installed build does (`lora_apply_word`, from the build
  tag: the recorded version, else the folder Eugene installed it in, because
  `sd-server --version` of a release build prints `version unknown, commit
  <sha>` and a runtime that names its binary by path has no version): `forward` and `merge` from build 1217, the old names before it and
  for a build whose version is not a release tag (every build to date takes
  them). The field's `unsetMeans` names both spellings. The new docs also
  say `merge` "can reduce memory usage" and processes a few weights at a time
  when the weights fill `--max-vram`; the measurements here are of the old
  `immediately`, and a re-measure on a 1217+ build would show whether the
  fit's merged term is now too high (it is an upper bound, so it errs safe).
- *Fit* (`fit.compute_image`, `fit.image_lora_term`): `at_runtime` and unset
  add the stack's file sizes. `immediately` adds the model's weights
  (the upper bound of one merged copy) and the files, once; the note says
  each other stack or weight a request uses makes another copy, which the
  card limit evicts, slower and not a failure. `auto` counts a GGUF model as
  `at_runtime` and any other as `immediately`. The term is in `overheadBytes`
  and named in `notes`. `GET /v1/models/{id}/fit` takes `loraBytes` and
  `loraApplyMode` (specs `library.yaml`, `ImageLoraApplyMode`).
- *Admission found a gap:* it asked the library for sd.cpp's fit with no
  `fitModel`, so the answer was llama.cpp's arithmetic (file size plus an
  estimated KV cache) and the reservation, and with it `--max-vram`, came
  from that. It now asks `fitModel=image`, with the stack's size and mode;
  without the library it adds the same term to its file-size estimate. The
  reason names the LoRA files and how they are counted.
- *CI:* `row67a-sd-cpp-acceptance.py` asserts the launch line has
  `--lora-apply-mode at_runtime` and that the engine's log says the LoRA was
  applied at runtime (and not merged) after a request with a LoRA. CI
  installs the newest build, and upstream renamed the modes between
  `master-1206-baf0da0` and `master-1233-571e42f`: the log line went from
  `apply lora at runtime` to `LoRA apply mode: forward`, `merge` replaced
  `immediately`, and `forward` replaced `at_runtime` in the help. The first
  CI run on `master-1233` failed on the old wording only; the check accepts
  both wordings.

Call LORA-APPLY, answered (Troy, 2026-12-12): `at_runtime` is the default. A profile that relied on
merge speed keeps it by choosing "Merge into the weights". Nothing is deleted
and no chat is kept anywhere new.
