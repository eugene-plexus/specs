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

- **Loading and readiness.** `sd-server` loads the whole model before it
  opens its port, so alive-and-refusing is `loading`. `--eager-load`
  reads every weight then, not at the first request. The readiness route
  is `GET /sdcpp/v1/models/status`; the adapter treats its 200 as ready.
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
  under the engine root, never a Library folder; `--autodl` is never
  passed. A diffusers folder with a `unet/` loads with `-m`; one with a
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
