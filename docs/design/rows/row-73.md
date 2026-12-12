# Row 73: Eugene installs and updates vLLM, as it does llama.cpp

Lane ENG, after rows 42 (vLLM's container) and 13 (checked engine
updates). **High risk** (it installs software). Sources: Troy, 2026-10-21
("supported like llama.cpp eventually"), M4's decision to drive vLLM and
not manage its environment (`m4-second-engine-vllm.md`), agent
`engines/vllm.py` (`install_policy = manual`, the `uv pip install` recipes
pinned at `RECIPE_VERSION`), `engines/acquisition.py` (two builds, checked
downloads).

## 1. What it delivers

- **One click installs vLLM on a Linux machine with a GPU.** Engines >
  vLLM > Install: Eugene makes a private Python environment, installs the
  vLLM version this release pins with the right PyTorch for the machine's
  GPU, and keeps it beside the previous one, as it keeps two llama.cpp
  builds.
- **Updates are checked before they are used** (row 13): a new vLLM is
  installed beside the old, started on a short check, and switched to only
  if it passes; otherwise the old stays and the page says why.
- **Each machine says how vLLM runs there:** "Installed by Eugene" (Linux),
  "Official container" (row 42; the only way on Windows), or "My own vLLM"
  (an expert's path, as today).

## 2. Design

### How it installs

- **uv, wrapped:** the agent fetches a pinned `uv` release (checksummed,
  like an engine build) and runs, in `engines/vllm/<version>/`:
  `uv venv --python 3.12` (uv's own standalone Python, with its headers),
  then `uv pip install vllm==<pinned>`. As built, NVIDIA takes PyPI's vLLM
  and the PyTorch it requires, and AMD takes AMD's build from
  wheels.vllm.ai (see "What building found": `--torch-backend=auto` is not
  used). The pinned versions live in `release/manifest.json`
  (`vllmVersion`, `uvVersion`) and in the agent's
  `engines/vllm_managed.json`, and CI checks that they are equal.
- **Recorded like a build:** `install.json` with the version, the torch
  build, the accelerator, the size and `installedAt`. The runtime's
  `binary` is the venv's `vllm`; everything after that is today's adapter.
- **Two kept:** current and previous (`acquisition.py`); "Keep the previous
  version" is on by default and says its size (vLLM with PyTorch and CUDA
  libraries is about 10 to 15 GB).
- **Progress and failures** come from uv's output: a missing wheel for the
  platform names it ("vLLM 0.12 has no wheel for aarch64 with CUDA 12.2;
  update the NVIDIA driver to 550 or newer, or use the container").

### What vLLM needs that Python cannot bring

- **A C compiler** (Triton and FlashInfer compile at first use). The
  compiler is a system prerequisite that the person installs and points
  Eugene at (Troy, 2026-12-11, call 73-C1). The vLLM install has a "C
  compiler" path field (`vllmCCompiler`). Eugene fills it from PATH when
  `cc`, `gcc` or `clang` is there, and the person can change it. When none
  is found and the field is empty, the page says "vLLM needs a C compiler.
  Point Eugene at yours, or cancel the install until you have one." The
  install does not start until the path names an executable that exists.
  The chosen path is recorded, so the setting reads back as the value in
  effect, and every vLLM start gets it as `CC`. Eugene installs no
  compiler, and the root helper gains no package step. Eugene names no
  per-distribution package, because that data goes stale.
- **The driver** is checked before install: an NVIDIA driver older than
  CUDA 13 gets no managed install, and the reason names the fix.

### Updates (row 13)

A new pinned version arrives with an Eugene release. The agent installs it
beside the current one, runs row 13's check (start a runtime of the
owner's chosen vLLM model on the new build, a short prompt set, compare
with the old), and switches runtimes at their next restart only when it
passes. A failed check keeps the old version and shows the failure in the
engine's words.

### Which way runs where

| Machine | Default | Also offered |
|---|---|---|
| Linux, NVIDIA or AMD | Installed by Eugene | Official container (row 42), My own vLLM |
| Windows | Official container (Docker Desktop) | My own vLLM inside WSL (as today) |
| macOS | not offered (vLLM-Metal is not driven) | none |
| Eugene in a container | not offered (no compiler, no socket) | My own vLLM on another machine |

### Contract (`agent.yaml`)

The vLLM adapter's install policy becomes `managed` on Linux (it is
`manual` today); its `source` setting from row 42 gains `managed`;
`ManagedEngine` reports `version`, `previousVersion`, size and (new)
`python` (a `PythonEngine`: Python, vLLM and PyTorch versions) for vLLM.
New: `EngineAcquisition.cCompiler` (the compiler in effect, or absent) and
`EngineInstallRequest.cCompiler` (owner only; recorded as
`vllmCCompiler`).

## 3. Repositories and files

specs (`agent.yaml`, `release/manifest.json`, `scripts/release-inputs.py`),
agent (`engines/vllm.py`, a new `engines/vllm_managed.py` and
`vllm_managed.json` beside it, `runtimes.py`, `routes/runtimes.py`,
`engine_rollout.py`, `state.py`), ui (the Engines page). Regenerate agent
and ui and diff. `engines/acquisition.py` is unchanged.

## 4. Tests that fail before

- agent `test_vllm_install.py::test_install_runs_uv_with_the_pinned_versions`
  (a fake `uv` that records its arguments and writes a stub venv).
- agent `test_vllm_install.py::test_two_versions_are_kept_and_the_previous_is_removed_third`.
- agent `test_vllm_install.py::test_a_missing_wheel_names_the_platform_and_the_fix`.
- agent `test_engine_update.py::test_a_failed_check_keeps_the_old_vllm` (on
  row 13's check).
- specs `test_release_inputs.py::test_vllm_and_uv_are_pinned`.
- agent `test_vllm_install.py::test_a_missing_compiler_stops_the_install`
  and `test_the_chosen_compiler_becomes_cc` (call 73-C1).

## 5. Acceptance (CI, Linux, about 6 minutes)

`specs/scripts/row73-vllm-install-acceptance.py`: a real agent, a real `uv`,
and a local package index serving a small stand-in `vllm` package (a
console script that starts the fixture OpenAI server), so the run installs
for real without 10 GB of downloads:
1. Install: the venv exists, `install.json` records the versions, and a
   runtime starts on it with the chosen compiler as `CC` and answers. (As
   built, the engine is reached on its own port. Routing to a runtime does
   not depend on how the runtime was installed.)
2. A second version installs beside it; row 13's check passes; runtimes
   move at restart; a third install removes the oldest.
3. A version whose check fails: the old stays, the reason is shown.

As built, the same script runs on Windows CI too. There, the engine list
offers only the container and "My own vLLM", an install is refused, and a
runtime set to Eugene's vLLM is refused at start, naming the Engines page.

**Real vLLM on a GPU:** the orchestrator runs the managed install inside
WSL 2 on this machine's RTX 5090 (where the M4 run was made); it is not a
roadmap item otherwise.

**The reviewer should attack:** what the install can be made to run (the
compiler path, the package index, the version string), the uv download's
checksum, a half-finished install picked as current, and disk filling
during install.

## 6. Do not change

- llama.cpp's acquisition (share the store, do not change its rules).
- Row 42's container path and row 13's check (call them).

## 7. Size and risks

L, about 3 days. One adversarial review. Risks:
- **Large and slow installs:** progress, size up front, and the previous
  version kept by choice.
- **The compiler is the person's:** Eugene runs the path the owner names
  (an operations token cannot name it) and installs nothing as root.
- **Driver and wheel mismatches** are vLLM's commonest failure; the check
  before install and the wheel message name the fix.

## 8. What building found (2026-12-11)

- **Pins:** vLLM 0.35.0 (2026-12-08) and uv 0.13.14. The uv SHA-256s in
  the agent equal GitHub's asset digests and uv's own `.sha256` files
  (x86_64 `7102a7a8...`, aarch64 `491d65a7...`).
- **`--torch-backend=auto` is not used.** vLLM 0.35.0 on PyPI requires
  torch 2.14.0, and PyPI's torch 2.14.0 carries the CUDA 13.0 runtime, so
  the driver needs CUDA 13.0 (R580 or newer). With `uv pip compile`,
  `--torch-backend=cu132` resolves, but `cu130` fails (no
  torchaudio 2.11.1 there) and `cu129`/`cu128` fail (no torch 2.14.0). So
  `auto` breaks on a CUDA 13.0 or 13.1 driver. Plain PyPI torch is used.
- **CUDA 12 drivers get no managed install.** vLLM publishes no `+cu129`
  wheels since 0.33 (`wheels.vllm.ai/0.35.0/cu129` is a 404; the last is
  0.32.0, which row 42's `cuda12` image carries). The reason names a
  driver update or the container.
- **AMD:** `vllm==0.35.0+rocm101` from
  `https://wheels.vllm.ai/rocm/0.35.0/rocm101` resolves with a plain extra
  index. It is built for Python 3.14 only and needs glibc 2.35. Do not use
  `--index-strategy unsafe-best-match`: it picks PyPI's CUDA vLLM. Labelled
  untested (no AMD card here).
- **CPU and Intel XPU** get no managed install (the container or "My own
  vLLM"). An expert's `vllmPackageIndex` installs from their own index on
  any card, as given.
- **The environment cannot move** once built, so it is built in place.
  `install.json`, written last, is what makes a folder a build; a folder
  without it is never current, and the next install removes it.
- **uv is isolated** from the person's settings: every `UV_*` variable is
  dropped, `--no-config` is passed, and uv's Python and cache live in the
  version's folder (the cache is removed after).
- **PyTorch's build reads `unknown`.** PyPI's torch 2.14.0 has no local
  version tag (`+cu130`), so `ManagedEngine.python.accelerator` is
  `unknown` for the NVIDIA install. Left as is: the tag is the only
  evidence read without importing torch, and `unknown` claims nothing
  false.
- **An unset `source` now prefers Eugene's vLLM.** A vLLM runtime with no
  `source` runs the managed build when one is installed and no
  `vllmBinary` is set; before row 73 it ran the vLLM on PATH. Left as is:
  an owner who wants their own vLLM sets `vllmBinary` or `source:
  binary`, and the update moves only runtimes that run Eugene's vLLM.
- **The review (2026-12-11) found, and the branch fixed:** an Update
  with no version planned without the compiler and index settings; a
  version a runtime still ran could be removed (prune now keeps every
  version the supervisor reports running); Eugene inside a container was
  offered the install; the compiler skipped the `vllmBinary` trust check
  and searched the inherited PATH; a compiler typo could be stored (PATCH
  now refuses it); an install an update started did not record its
  compiler; `vllmKeepPrevious` turned off changed nothing until the next
  update (it now removes the previous version at once); a uv left running
  by an agent stopped mid-install was not ended; the disk-full message
  measured space before the half-made environment was removed; `\d`
  matched non-ASCII digits.
- **One-click run (`run_worker.py`):** a run whose best engine is vLLM on
  Linux asks "Install vLLM?" and, on Install, starts the managed install
  with the compiler from `vllmCCompiler` or PATH (with none, it fails
  with the compiler sentence). The question said "a few hundred
  megabytes" for every engine; for vLLM it now says about 15 GB, 25 GB
  free while it installs, and that a C compiler is needed. Nothing
  installs before the person answers.
- **The real GPU run (2026-12-12, WSL 2 Ubuntu on the RTX 5090, driver
  610.57 / CUDA 13.3, agent c6c7620):** passed. The agent's own install
  (`cCompiler` `/usr/bin/gcc`, GCC 15.2.0) took 50 s and left 8.9 GB:
  vLLM 0.35.0, torch 2.14.0, Triton 3.8.0. A runtime with `source:
  managed` on Qwen3-0.6B was ready in 99 s and answered a chat. Triton
  compiled 48 kernels into an empty cache. Its `cuda_utils` module, which
  Triton builds from `driver.c` with the C compiler, reads `GCC: (Ubuntu
  15.2.0-16ubuntu1) 15.2.0`. The engine's `CC` variable itself was not
  read; `/usr/bin/gcc` was the only compiler named. The install's
  `bytesDownloaded` did not move while uv fetched (agent#64).

## 9. Calls and defaults built

- **73-C1 (Troy, 2026-12-11):** the compiler is a path the person points
  Eugene at, as above. No ziglang, no package names.
- **Default built: keep the previous version on** (`vllmKeepPrevious`).
  With it off, only the version in use is kept after an update. A new
  install always removes the previous version first, so a machine holds at
  most two (about 30 GB).
- **Default built: free space.** 25 GB free is needed to start a GPU
  install (2 GB for an expert's index).
- **Default built: vLLM's update check is a start and a 4-token answer**
  on the new version; vLLM runtimes are not measured against the old one.
- **Default built: "My own vLLM" and the container are never moved** by an
  update, and a runtime with no `source` counts as Eugene's only when no
  `vllmBinary` is set.
