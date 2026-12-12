# Install paths and distribution

**Status (2026-09-17): §9 steps 1-8 are ALL BUILT AND LIVE-VERIFIED; §12 is the
implementation record. Step 9 is the release, and it is now a GATE rather than
a next action** — the pre-release adversarial review
(`docs/private/adversarial-review-2026-09-17.md`) returns *not releasable this
week*, with eleven High findings of which **six are this document's own
subject** (the elevated re-install, the Windows GPU probe, the installers'
swallowed errors, the autostart promise, the deployment docs, uninstall
residue). **The order of work is [`release-roadmap.md`](release-roadmap.md);
step 8 is its last item, and step 9 — *the release* — was deleted on
2026-09-18 (roadmap decision #3).** Written before any implementation so a later session
could pick it up cold. Every claim marked *verified* was checked against
a repo, a registry or upstream on the day of writing; everything else is
reasoning and is marked as such. **Every decision in the table below is taken,
except that #2 was never built and is moot (see §7) and #8 is new and open.**

Precedes a release, deliberately. Publishing an installable thing whose
only install is a Windows developer script would bake the gap in.

## Decisions needed before building

Each has a recommendation in the section named, with the
counter-argument that would overturn it. **This block is the decision
log** — answers are recorded here as they are made.

| #      | The call                                                                              | §    | Decision                                    | Status                     |
| ------ | ------------------------------------------------------------------------------------- | ---- | ------------------------------------------- | -------------------------- |
| **1a** | Move the UI proxy into the agent?                                                       | §3   | **Yes — moved; the agent serves the UI too** | **DONE 2026-09-11, §12** |
| **1b** | Ship the UI as a static export, or as a Next server?                                    | §3.1 | **Export** — decided at the end of 1a, on evidence | **DONE 2026-09-11, §12** |
| **2**  | Linux + NVIDIA: ship Vulkan with a permanent visible degradation, or keep the refusal?  | §7   | **Ship Vulkan, badge it permanently** — **SUPERSEDED 2026-09-16, never built: upstream now publishes `ubuntu-cuda-*`, so the asset the workaround existed for is there. Linux+NVIDIA installs CUDA (agent `b4c0679`)** | **DECIDED 2026-09-11, MOOT 2026-09-16** |
| **3**  | macOS: first-class now, or wait for MLX?                                                | §8   | **First-class now, decoupled from MLX**     | **DECIDED 2026-09-11**     |
| **4**  | Windows: a supported end-user target, or a dev surface only?                            | §11.1 | **Fully first-class** — parity, not a middle tier | **DECIDED 2026-09-11** |
| **5**  | Where `install.sh` is hosted: `eugeneplexus.com`, or a raw GitHub URL first?             | §4   | **Raw GitHub URL, in `specs/scripts/`**     | **DONE 2026-09-11, §12**   |
| **6**  | What does `install.sh` install FROM, given nothing is published and the release is last?  | §6.1 | **GitHub archives at pinned commits — and the UI from a `dist` branch** | **DONE 2026-09-11, §12** |
| **7**  | Windows service: `pywin32` or NSSM?                                                      | §11.1 | **`pywin32`, as a Windows-only `[service]` extra** | **DONE 2026-09-11, §12** |
| **8**  | Windows non-NVIDIA GPUs: probe and serve them, or keep handing them a CPU build?          | §7.1 | **Probe (`Win32_VideoController`, via the WMI path `agent/firewall/windows.py` already uses — 112 ms, measured) and serve `win-vulkan`/`win-rocm`; add `vulkan` to `Accelerator`** — today a 7900 XTX owner silently gets `win-cpu-x64`, is scored as having no GPU, and is offered the SMALLEST starter model | **Built as R2.3** (was OPEN 2026-09-17; review §6 #11) |
| **9**  | Windows autostart: fix the wizard's copy, or change the mechanism?                        | §11.1 | **Fix the copy and render the mechanism the agent already reports.** A boot-time S4U task costs the interactive session — the mapped drive letter AND the UNC Library mount the live install depends on — and whether it keeps a console, i.e. the graceful stop, is unmeasured; the service path cannot land before the elevated-reinstall fix | **Built as R2.2** (was OPEN 2026-09-17; review §6 #26) |

**#1 was one call and is now two**, which is the substantive change
from the first draft. Troy's question — *"I intend for the UI to get
much more complicated and feature rich; do static pages still make
sense?"* — is answered in §3.1, and the answer is that **the two halves
are separable and only 1a is a commitment.** After 1a the UI is a pure
client application either way, so 1b collapses to one line in
`next.config.ts`: a build target, reversible after release. Do 1a; pick
1b late.

#2-#4 are independent of #1 and of each other. #5 is near-automatic and
is listed only so it is not forgotten at the last moment.

Deliberately **not** decided here: version policy, release workflows and
who tags what (§6). Those belong to the release, which follows this
work.

## 0. The reframe — two audiences, not two install systems

The project has two audiences and they look like they need different
installers:

1. **Home enthusiast.** One machine, wants to play with dozens of models.
2. **SMB.** Serving inference to dozens or hundreds of employees.

They do not need different installers. They need **the same two pieces,
co-located or not** — and the seam between those pieces already exists,
because M5 and M7 built it and proved it on two real hosts.

|                   | Home                        | SMB                                          |
| ----------------- | --------------------------- | -------------------------------------------- |
| **Control plane** | on the host, same install   | a container on an ordinary VM                |
| **Agent(s)**      | the same box                | host install per GPU box, then `join`        |
| **Commands**      | one                         | two, each one line                           |

The SMB topology is `scripts/m7-acceptance.sh` in `EP_MODE=two-host` —
the run that passed 41 checks on its first attempt with NAT and a host
firewall in between. **Audience 2's architecture is built and
live-verified. Only its packaging is missing.**

## 1. The constraint that decides everything

**The agent must run on the host; the control plane need not.**

The agent supervises GPU processes, downloads engine binaries into its
own directory, reads the user's model directories from the user's own
disk, and — per M4 — drives a vLLM whose unit of operation is "a Python
environment plus a C toolchain plus the interpreter's dev headers."
Containerising that buys `nvidia-container-toolkit`, a bind mount for
every model directory the user owns, and a container that JIT-compiles
at first use.

Home Assistant met this exact wall. It is the entire reason the awkward
"HA Supervised" tier exists beside their container image. Don't repeat
it.

`control`, `gateway`, `library` have none of those properties. No GPU,
no host processes, no user filesystem. They are ordinary networked
software and they containerise without argument.

## 2. What is true today (verified 2026-09-11)

- **`scripts/bootstrap.ps1` is the only bootstrap in the org** — 116
  lines, Windows-only. No shell equivalent, so Linux and macOS have no
  automated path at all.
- It is **a developer script**, not an installer: it clones seven repos
  with `gh repo clone` (so it needs an authenticated GitHub CLI, which
  no end user has), builds a venv per repo, editable-installs each with
  `[dev]`, installs pre-commit hooks, runs `npm install` + codegen for
  `ui`, then installs all four components into the agent's venv and
  asserts they import.
- **There is no end-user install path in any form.** Nothing on PyPI or
  npm; zero GitHub releases; **no repo has a release or publish
  workflow — every one has only `ci.yml`**. `control` and `library` have
  never been tagged at all; the newest tags elsewhere are
  consciousness-era `v0.2.0`.
- **Packaging itself is fine.** Five well-formed `0.1.0` packages,
  `requires-python = ">=3.12"`, one console script each
  (`eugene-plexus-<component>`).
- **The one-venv thesis holds.** `supervisor.py:418` spawns
  `[sys.executable, "-m", spec.module]`, and
  `default_topology.py:78-82` declares exactly `control` (8083),
  `gateway` (8080) and `library` (8082), each only if
  `importlib.util.find_spec` finds it **in the agent's own
  interpreter**. So one venv holding five packages, plus
  `eugene-plexus-agent`, *is* the whole Python install.

### 2.1 The gap nobody had written down: no install produces a UI

**CLOSED 2026-09-11 by §9 step 1 — see §12.** Everything below
describes what was true before that and is kept because the reasoning
is what chose the fix. The agent now serves the UI at root from the
`eugene-plexus-ui` wheel.

**The agent serves no UI.** The agent repo has no `ui/`, no static or
assets directory, and `app.py` includes six routers and mounts nothing
at root. CLAUDE.md's repo table has carried *"`ui` — 3000 dev, served at
8079 root"*; **the second half is false** and appears to be inherited
from the v0.2 watchdog, which did serve UI assets.

The UI is a standalone Next.js 16 server needing Node ≥20. Nothing
supervises it, nothing installs it, there is no Dockerfile for it, and
`docs/deployment/tailnet.md` says *"On A, open the UI"* without
anywhere saying how it got there.

So the one-venv install described above delivers an OpenAI-compatible
endpoint and **no browser at all** — which removes differentiator #5,
the thing that makes this a product rather than a shell script.

One correction to the same family of assumption, since it was nearly
asserted the other way: **the UI has been run in production mode.**
`m3-acceptance.sh:185` runs `npm run start` and line 89 asserts `.next`
exists. It is only the later multi-host scripts that use `next dev`, and
`npm run build` runs in the `ui` repo's CI, so the production build
works. The gap is distribution, not buildability.

## 3. The UI can stop needing Node, and should

Checked before recommending, because the answer changes the shape of
every install below:

- **The entire proxy is one file, 147 lines** —
  `ui/src/app/api/proxy/[target]/[...path]/route.ts`. It is not an
  architecture.
- **It is the only dynamic route in the whole application.**
- Every page is already `"use client"`. Only `layout.tsx` is a server
  component, which static-exports fine.
- No middleware, no server actions, no `cookies()`, no `next/headers`.
  One `next/image` call in `page.tsx`, needing `images: { unoptimized:
  true }`.

So `output: "export"` is reachable by deleting one route handler and
changing two config lines.

Move that proxy into the agent and it gets **simpler, not harder**: its
hardest job is asking the agent's bearer-protected `/v1/components`
where a target lives, which becomes an in-process function call instead
of an authenticated HTTP round-trip. The `x-eugene-plexus-upstream-authorization`
two-credential hack M9 was forced into may dissolve entirely, since the
agent is no longer asking itself over the wire.

The payoff is the whole install story:

> **The UI becomes static files inside a Python wheel, served by the
> agent at root. Node disappears from the runtime on every platform and
> for both audiences, and `pip install eugene-plexus` becomes the entire
> product — API and browser.**

Precedent: Open WebUI ships its built frontend inside its Python wheel,
so `pip install open-webui` yields a web UI. This is a known-good
pattern, not an invention.

If the `eugene_plexus_ui` package is absent the agent should serve the
API and say so, rather than fail — `degraded-mode-required` applies
unchanged.

### 3.1 "The UI is going to get much richer — does static still make sense?"

Troy's question, 2026-09-11, and the reason call #1 split in two.

**Static export does not mean a static website.** `output: "export"`
emits a full client-side React SPA. What survives is everything the UI
is made of: hooks and state, client-side routing, code splitting and
lazy loading, WebSockets and SSE, charts, editors, virtualized tables,
drag-and-drop, any npm component library. What is dropped is only the
*server* half of Next — Server Components, Server Actions, middleware,
SSR, ISR, runtime route handlers. **This UI already uses none of them**
(§3), and the one route handler it has is the proxy 1a removes.

**Feature richness is not what static export constrains.** The dominant
pattern for self-hosted admin UIs is a static bundle served by the
backend binary: Grafana, Home Assistant, Portainer, Immich, the Traefik
dashboard. Home Assistant's frontend carries live WebSocket state for
thousands of entities, a drag-and-drop dashboard editor and a card
configuration system — as a static bundle served by Python. Nothing in
this project's roadmap is richer than that.

**The one thing that would genuinely break it** is a secret the browser
must never hold — realistically OIDC's client secret and its
authorization-code exchange, which §10 already names as an SMB gap. But
by this project's own architecture that belongs in `control` or the
agent, which own their config and secrets, not in a Node process
sitting beside them. It argues *for* 1a rather than against it.

**Hence the split.** 1a is architecture and is correct regardless of
what the UI becomes. 1b is a build target: after 1a the UI is a pure
client application either way, `export` and `standalone` differ by one
config line, and the choice is reversible after release. **Do not let
1b block 1a**, and do not treat 1b as a bet on the UI's future.

**One honest caveat, not a recommendation.** Next.js is a framework
built *around* its server; using it with `export` means carrying its
build complexity for the client half alone. If the UI grows as large as
intended, Vite + React Router would be leaner. That is a rewrite and is
not proposed here — recorded only so that if Next starts fighting the
UI later, this is the known alternative and not a fresh discovery.

## 4. Three paths, one artifact

**Path A — developer.** `bootstrap.sh` + `bootstrap.ps1`. **Built at
step 4** — eight repos (the `website` joined the org on 2026-09-11), a
venv each, editable installs, pre-commit, and the UI export. Uses `git
clone` rather than `gh repo clone` so it needs no authentication — which
§12 records was true of the design and false of the script for four
milestones. Audience: contributors.

**Path B — end user, host.** One command:

```
curl -fsSL https://eugeneplexus.com/install.sh | sh
```

which fetches `uv`, creates a venv, installs one meta-package, writes a
service unit, and starts it. Windows gets `install.ps1` doing the same.
Audience: home enthusiasts, **and every GPU box in an SMB deployment**.

Note the prerequisite: Path B needs somewhere stable to host the
script. **Answered at step 3 — raw GitHub, and deliberately not the
domain even though the domain is now live.** See §12, call #5:
`eugeneplexus.com` went up on 2026-09-11 (the `website` repo, Astro on
GitHub Pages), but the installers carry pins that move on every bump
and the site deploys by hand, so a copy there would be a second source
of truth serving a stale installer.

**Path C — control plane, container.** A Compose file and one image.
Audience: SMB.

**The three paths ship one artifact shape.** Path C's image is Path B's
install with no GPU and no engines — because the control-plane container
runs an agent too. That is not an accommodation; it is what the
architecture already assumes. `control` is supervised by the local agent
like any other component, components are handed `<KIND>_AGENT_URL`, and
M7's `Runtime.node` / `advertiseUrl` work presumes an agent per host.
A Compose file that ran the four components directly, with no agent,
would be fighting the design.

So the Dockerfile is roughly ten lines over the same `pip install`, and
there is one install to keep working rather than three.

## 5. `uv`, and why not a single binary

**Use `uv`** (Astral). It is a standalone binary that downloads and
manages its own Python interpreter and builds a venv in about a second.
That deletes the worst line in `bootstrap.ps1` — *"Python 3.12 reachable
via the `py` launcher"* — because the installer no longer needs Python
to exist first. It is the 2026 standard for shipping Python
applications and it is the single largest ease win available here.

**Do not ship a frozen single binary** (PyInstaller, Nuitka), however
much Ollama's one-file install is worth envying. The architecture
forbids it: `watchdog-venv-is-runtime` makes the agent's venv the
component runtime, and `default_topology.is_installed()` decides what to
declare by calling `find_spec` against its own interpreter. A frozen
binary has no venv to install into. Ollama can be one file because it is
Go and monolithic; this is a supervisor with a plugin surface.

## 6. Packaging shape

- `eugene-plexus` — a meta-package depending on the five components plus
  `eugene-plexus-ui`. Installing it installs the product. It also
  finally publishes the PyPI stub that has been pending for months.
- `eugene-plexus-ui` — a wheel containing the static export. Built by
  the `ui` repo's own CI (`npm run build` into a wheel), so a UI change
  does not require rebuilding the agent, and located at runtime through
  `importlib.resources`.
- Each component keeps publishing independently, so an operator can
  still compose their own install. That is the expert override.

Version policy, release workflows and who tags what are **not decided
here** and should be settled before the release, not before the install
work.

### 6.1 The gap between §6 and §9, found 2026-09-11 — call #6

**ANSWERED 2026-09-11 and built: GitHub archives at pinned commits, and
the UI from a `dist` branch because a source archive of it installs
successfully with no UI inside.** See §12, step 3. Everything below is
the reasoning that led there and is kept because the counter-argument
still holds.

**§6 and §9 are in tension and step 3 walks straight into it.** §9 step
3 says `install.sh` "installs the meta-package"; §6 says publishing
that meta-package "finally publishes the PyPI stub"; and §9 puts **the
release last**, behind tool calling. Publishing six packages to PyPI in
order to write an installer *is* the release, in everything but the
announcement — so taking §6 literally would quietly undo the sequencing
decision Troy made deliberately.

**Verified 2026-09-11, so nobody re-checks it:** `eugene-plexus`,
`eugene-plexus-agent`, `eugene-plexus-ui` and `eugene-plexus-gateway`
all 404 on PyPI; `@eugene-plexus/ui` 404s on npm; `agent` has **zero**
GitHub releases. Nothing is published anywhere.

**Recommendation: install from GitHub archives at a pinned ref**, which
needs no registry and no release. `uv pip install
"eugene-plexus-agent @ https://github.com/eugene-plexus/agent/archive/<ref>.tar.gz"`
works today against public repos with no authentication — it is exactly
the mechanism `SPECS_REF` already uses in every consumer, so the
project has run it daily for four milestones. The meta-package then
becomes a small `pyproject.toml` in a repo of its own (or in `specs`)
whose dependencies are those URLs, and **publishing it to PyPI becomes
a one-line change at release time** rather than a prerequisite.

The counter-argument, and it is real: a URL-pinned install is not what
an end user's `pip install eugene-plexus` will look like, so the
installer gets rewritten once at release. That is a small, known,
deferred cost against making the release stop being last.

**Do not resolve this by publishing early.** If it turns out the
installer genuinely cannot work without a registry, that is new
information and it belongs back with Troy, because it moves the
release.

*It did not come to that. The one package archives could not carry
needed a branch, not a registry — and a branch is not a release.*

## 7. Linux + NVIDIA — SUPERSEDED 2026-09-16: upstream ships CUDA now

**This section's premise expired before its plan was built, and the
section is kept because that is the lesson.** It says, correctly, that
the refusal "was re-verified against upstream on 2026-09-11, not taken
from the code comment" — and on **2026-09-16** the same check against
b11010 found `ubuntu-cuda-12.8-x64`, `ubuntu-cuda-13.3-x64` and
`ubuntu-cuda-13.3-arm64`, each with a cudart companion. The `Degraded`
plan below was a workaround for a missing asset. The asset exists, so
Linux+NVIDIA installs a real CUDA build and there is nothing to degrade
or badge (agent `b4c0679`; `docs/acceptance/hobbyist-run.md` §4b).

**Nobody noticed for five days because nothing had ever walked the
install path on Linux with an NVIDIA card.** S10's WSL2 run was the
first, and it stopped exactly here. A design section is not re-verified
by being read.

**What survives, as its own test:** when a release publishes no Linux
CUDA build but does publish `ubuntu-vulkan-x64`, we still refuse rather
than substitute. The reasoning below for *why* is untouched and is why
the fallback is not silent.

The original section follows.

### Original: DECIDED 2026-09-11: ship Vulkan, badge it

**Troy's call, taking the recommendation.** Build the `Degraded` plan
described below. The counter-argument is preserved at the end of the
section because it names the failure mode to watch for: if operators
start reporting "it's slow" without mentioning the badge, the badge is
not doing its job and the wall was right.

**The premise was re-verified against upstream on 2026-09-11**, not
taken from the code comment. Today's `b10909` publishes 27 assets:
`win-cuda-12.4-x64`, `win-cuda-13.3-x64` and `win-cuda-13.4-arm64`
exist, and **there is no `ubuntu-cuda` asset of any kind.** The refusal
in `test_linux_with_nvidia_is_refused_not_given_vulkan` rests on a fact
that still holds.

It is narrower than "Linux is unserved", though: `ubuntu-rocm-10.0-x64`
and `ubuntu-sycl-fp16-x64` both exist and `llama_cpp.py:554-557` already
maps them, so **Linux+AMD and Linux+Intel work today.** This is
specifically Linux+NVIDIA — which is the most common serious setup, and
the one where differentiator #1 is currently false.

**Recommendation: install Vulkan, and make the degradation permanent and
visible rather than refusing.** This is `easy-default-expert-override`'s
corollary applied directly — an eager refusal can be wrong, an
explanation of a real failure cannot. Today's behaviour is a dead end
for a non-technical operator, and it predicts an *outcome* ("they will
conclude we are slow") that is better answered by saying so continuously
than by blocking. Concretely: a `Degraded` plan rather than
`Unavailable`; the existing refusal prose becomes a `degradedReason`
carried on the runtime; the UI badges it wherever that runtime appears,
not as a dismissible toast. The source build stays documented as the
expert path.

**The counter-argument, which is defensible and is Troy's to take:**
prompt-processing on Vulkan versus CUDA is not a small delta, and a
badge in a UI the operator may never open is weaker than a wall. If the
refusal stays, it should become *actionable* instead — a verified
source-build script rather than a paragraph.

## 7.1 Windows non-NVIDIA — built as R2.3 (was OPEN 2026-09-17: nothing probes for the card)

**§7 expired because an asset appeared. This one is open because a probe was
never written** — the same shape on the other platform, and the more expensive
one, because it fails silently instead of refusing.

`agent/engines/host.py` decides the accelerator by looking for `rocm-smi` or
`/opt/rocm` and for `sycl-ls` or Linux sysfs. **None of those exist on
Windows**, there is no Vulkan probe, and there is no `Win32_VideoController`
query — so `_variant_for` falls to `win-cpu-{arch}` although upstream publishes
`win-vulkan-x64.zip` and `win-rocm-10.0-x64.zip` (both present in this repo's
own recorded release fixture; `win-sycl-x64` is an unverified external claim,
nothing in-tree carries it). The `win-rocm` branch is reachable in principle and
dead in practice, since `_has_rocm` can never be true there — which reads as AMD
support the product does not have.

**What the owner of that card experiences:** one-click Run installs a CPU build;
the library reports *"no accelerator was detected"* and blames a vendor tool's
PATH; the fit budget is scored against RAM; **the starter set inverts and offers
the SMALLEST model**, because on a machine with no accelerator the question
changes from memory to speed; and `issues.ts` records in its own comments that a
CPU build on a GPU machine is unobservable, so nothing ever says why it is slow.
Meanwhile Lemonade is AMD-backed with 5,737 stars for exactly this user.

**Cost of the probe: no new dependency.** `pywin32` is installed on every
Windows install regardless of elevation, and `agent/firewall/windows.py`
already dispatches a WMI query in a measured 112 ms with an `ImportError`
guard. The contract change is a `vulkan` member on `Accelerator`, which reaches
`agent`, `control` and `ui` through codegen — the M11 enum rule. Decision #8;
roadmap R2.3, which also carries the `nvidia-smi`-ran-and-failed half, because
that is one `_run` helper away.

---

## 8. macOS — DECIDED 2026-09-11: first-class now, decoupled from MLX

**Recommendation: first-class now, decoupled from MLX.** `macos-arm64`
and `macos-x64` prebuilts ship in that same upstream release, so macOS
is the one platform where engine acquisition works out of the box with
Metal. MLX is blocked on the `upstreamModelId` collision — see
`mlx-engine-unverified.md` — which no amount of Mac hardware fixes.
Tying a working path to a blocked one buys nothing.

macOS first-class means the shell installer runs there, a launchd plist
is written, and llama.cpp acquisition is verified on arm64. **That last
part cannot be verified from the current hardware**, and any claim about
it should say so.

## 9. Build order

**CANONICAL ORDER FOR THE WHOLE ARC.** Revised twice on 2026-09-11:
first after calls #2-#4, then again when **Troy moved the release to
last**, behind tool calling. His reasoning, recorded because it should
survive: *if the project exists to relieve the pain in that thread, the
project as it stands today would fail* — a control plane no agent
harness can use does not answer it. Add to that: **a release is a
positioning event**, and releasing before tool calling announces into
the commoditising space `llama.app` and NVIDIA/Hugging Face just moved
into, rather than the unclaimed one. See
[`agent-clients-and-tool-calling.md`](agent-clients-and-tool-calling.md).

1. ~~**Move the proxy into the agent (1a); ship `eugene-plexus-ui`.**~~
   **DONE 2026-09-11 — see §12.** Both traps §11 named were real: the
   proxy does stream (measured, not asserted), and the browser arc was
   repointed at the agent rather than kept on `next dev`. 1b came out
   **export**, decided at the end as planned.
2. ~~**Windows supervision hardening.**~~ **DONE 2026-09-11, except
   the service integration — see §12.** Graceful stop and port
   diagnosis are built and live-verified; the measurements reshaped
   what the work was. Original note:

   **Windows supervision hardening.** Promoted into the build order by
   call #4: graceful shutdown, port-not-pid process reclaim, a service
   integration. Parity was chosen with this cost visible; it is a work
   item, not an assumption. Sequenced here because step 3 writes the
   service unit that depends on it.
3. ~~**`install.sh` / `install.ps1`**~~ **DONE 2026-09-11 — see §12.**
   Calls #5, #6 and #7 are all taken there. macOS is written and
   **unverified**; the Windows *service* is written and **unverified**
   (no elevation); everything else ran live on Linux and Windows.

   Original note: fetch `uv`, venv, install the meta-package, write a
   systemd unit / launchd plist / Windows service, start it. Path B,
   and also every SMB GPU box. **macOS is in scope from the first
   version** (call #3), including a launchd plist; llama.cpp
   acquisition on arm64 stays unverifiable on current hardware and any
   claim about it must say so.
4. ~~**`bootstrap.sh`** — port the developer script.~~ **DONE
   2026-09-11 — see §12.** It did share the prerequisite checks, as
   predicted. What was not predicted is that the script it ports had
   never been run against anything but an already-working tree, so both
   halves gained a `--root` and an acceptance run; and that porting it
   literally would have died on PEP 668.
5. ~~**Compose file and image** for the control plane. Path C.~~
   **BUILT 2026-09-11, runtime half UNRUN — see §12.** It needed no
   agent change at all: five `BIND_HOST` variables in the image reach
   every component through the supervisor's `os.environ.copy()`. There
   is no container runtime on the development machine, so the image has
   never been built; `scripts/compose-acceptance.sh` runs nine
   structural checks and skips eight runtime ones, loudly.
6. ~~**Tool calling, end to end**~~ **DONE 2026-09-11 (late)** —
   [`agent-clients-and-tool-calling.md`](agent-clients-and-tool-calling.md)
   §5 items 1-2, and §9 there is the implementation record. Contracts
   `95dfa8f`; inference-driver `b2aab87`, gateway `bf2c930`, `ui`
   `be94751`, the other three re-pinned because `common.yaml` changed.
   Record: [`../acceptance/tool-calling-run.md`](../acceptance/tool-calling-run.md),
   **16 checks**. A real 30B model, given real tool definitions through
   the whole path, made a real call and the loop closed. The gap was
   wider than §0 said — the driver could not carry a call either, in
   three ways, one of which meant the well-formed response was the one
   that 502'd.
7. ~~**Context-window honesty**~~ **DONE 2026-09-12** —
   [`agent-clients-and-tool-calling.md`](agent-clients-and-tool-calling.md)
   §6.1 is the decision and the measurements, §5 item 4 the scope.
   Contracts `37a1d96`; inference-driver `70de63f`, gateway `eae5d70`,
   `ui` for the playground badge; `agent`, `control` and `library` not
   re-pinned, because regenerating them produced byte-identical models.
   Record: [`../acceptance/context-honesty-run.md`](../acceptance/context-honesty-run.md),
   **18 checks against two real engines**.

   **Open call #3 went to "let the engine refuse"** and §6's premise
   turned out to be wrong twice — tool definitions do *not* fall out of
   the window, and Ollama no longer truncates to a tiny default
   (*corrected 2026-10-03:* it does on a card under 23 GiB, where its
   default context is 4,096 tokens; the default is tiered by total GPU
   memory, not the trained length, as `agent-clients-and-tool-calling.md`
   §6.1 now says). What is actually broken is that input silently does not arrive: 66,389
   characters came back as `prompt_tokens: 86` with a 200 and no flag.
   Meanwhile `llama-server` refuses the same prompt with both numbers
   and **we were flattening that into a cascading 502**, producing the
   looping symptom ourselves.

   The footnote that outlived the milestone: the first run of the new
   acceptance script **repointed the live install at a dead port**,
   because `install.ps1` sets `EUGENE_PLEXUS_AGENT_CONFIG_FILE` in the
   user environment on purpose and every shell on the account inherits
   it. "Safe beside a live install" had been verified for ports and
   assumed for state.
8. ~~**The playground as a diagnostic**~~ **DONE 2026-09-13 (late)** —
   [`playground-diagnostic.md`](playground-diagnostic.md), §11 there is
   the record. Contracts `0749c54` (prose only); gateway `f48b7c2`,
   `ui` `f3dcce1`. Record:
   [`../acceptance/playground-diagnostic-run.md`](../acceptance/playground-diagnostic-run.md),
   **15 checks, 28 `PASS` lines, third attempt**, the system Chrome
   driving the playground's direct mode against a real model.

   **§0 there found the gap was in the gateway, not only the
   playground: the gateway did not speak CORS at all** — a browser's
   preflight got `405`, measured live — so no browser-based client could
   use the front door, and nothing had noticed because the UI reaches
   the gateway through the agent's same-origin proxy. The front door
   answers CORS now, on its three OpenAI paths only, any origin by
   default (bearer-only auth, no cookies), narrowed by two live config
   fields. The playground gained a **direct** mode beside the proxy (the
   same request, two paths, compared), tools with the operator as the
   tool runtime, text attachments inlined, and a per-turn report ending
   in a `curl` line — which the run replayed from a shell, after that
   line had failed twice for reasons that were real (a single-quoted
   `$TOKEN`, and non-ASCII through the Windows command line).

   Original note: tools, attachments, and the `x_eugene_plexus`
   envelope surfaced, reached over **the same public surface a harness
   uses** (§7.1's trap).
**▶ THAT IS THE WHOLE BUILD ORDER. THERE IS NO STEP 9, AND THERE IS NO
RELEASE DUE (decision #3, taken 2026-09-18 by Troy).**

This list used to end with *"9. **Then** the release"*, and from 2026-09-17
with a 9a/9b split inside it. Both are deleted. The open question was whether
the pre-release work should be a gate inside step 9 or a numbered step 10; the
answer taken was **neither** — *“we should remove and delete any notion that a
release is due”*. **The eight steps above are done and this document's build
order is complete.**

**Step 9 held no work of its own.** 9a was a pointer to
[`release-roadmap.md`](release-roadmap.md), which owns that work and is the
order from here. 9b's two failing checks — the `dist` branch rebuilt from the
`main` commit being pinned, and a starter review under thirty days old with no
unresolved `REPLACE` or `REVIEW` (retired by row 80, 2026-12-12: the starter
set is ranked live) — are **restated in the roadmap's release-gate
paragraph (§9)**, which is where they now live; `hobbyist-ux.md` §6.5 remains
their reasoning. Keeping a second copy here was how *"step 9 is the release"*
came to be cited in three documents as though it were a schedule.

**And the roadmap does not schedule a release either** (its decision #7): it
says what the work is and what order it goes in, and the release is decided
after that work is done, on a fresh read of where the project and the
competition are.

**The two items this paragraph used to call independent are both gone.** §7's
Vulkan decision was **never built and is moot** since 2026-09-16, because
upstream publishes `ubuntu-cuda-*` and the refusal's premise expired; and the
~2 s post-unload routing window was **diagnosed in 2026-09-11 and fixed on
2026-09-18** as roadmap R2.1, where its widest trigger turned out to be a
failed agent read rather than the window itself.

## 10. What this does not solve

Install is not the only thing standing between the project and audience
2. Said here so it is not discovered after the packaging work:

- **Auth is one passphrase plus service tokens.** No SSO/OIDC, no
  per-user identity. M8's metrics are per-request and per-attempt but
  not per-user, so "which department is consuming the GPUs" is not
  answerable.
- **No backup or restore story** for the control root's replicated log.
- **Rolling engine upgrades are unbuilt** (already an open item), which
  matters when inference cannot be taken down during business hours.

None of these block a release. **▶ BUT SOMETHING ELSE DOES, AS OF 2026-09-17:**
this was the document's only sentence about what blocks a release, and the
adversarial review's eleven High findings are each reachable by a hobbyist on
day one or a reviewer in an hour — eight of them before any public link (§9a).
The second half was dented too: *audience 2's topology already proven* held for
M7's two-host run and not for the replica case, which cross-wired whenever one
model was launched on two nodes (review §6 #8) — **fixed 2026-09-18 as R1.6**,
and the replica case now has a live run of its own with two agents in front of
one gateway. What survives is
the framing: the honest first release is *"audience 1, with audience 2's
topology already proven"* — a good story, not a weak one, once §9a is done.

## 11. Traps known in advance

- **The proxy streams.** It passes `upstream.body` straight through. The
  Python port needs `httpx.stream` plus `StreamingResponse`, or M10's
  token streaming silently reverts to buffering — which would pass every
  existing check while being broken, exactly the failure family the M10
  acceptance run recorded three times.
- **Deleting the route handler breaks `next dev`.** `m9-acceptance.sh`
  drives a Next dev server, so the browser arc needs either a dev-only
  `rewrites` entry forwarding `/api/proxy/...` to the agent, or to be
  repointed at the agent's own port. Repointing is more faithful to
  production; the rewrite is still wanted for the hot-reload loop.
- **Static export and trailing slashes.** Next emits one HTML file per
  route; serving them from FastAPI needs the trailing-slash convention
  chosen deliberately, or deep links like `/nodes` 404 while the SPA
  navigation to the same page works. A route that works when clicked and
  fails when pasted is the recognisable symptom.
- **`curl | sh` needs to stay auditable.** Publish the script at a
  stable URL, keep it short enough to read, and never have it do
  anything the documentation does not describe.
- **Windows `TerminateProcess`.** `supervisor.py` notes that graceful
  shutdown is a hard kill on Windows, and says plainly that *"Windows is
  primarily a dev surface, real installs are Linux/Mac/Docker."* That
  assumption is load-bearing for a service unit — see the open call
  below, which it is the main evidence for.

### 11.1 Windows — DECIDED 2026-09-11: fully first-class

**Troy's call, and it overrides the recommendation** (a middle tier:
ship `install.ps1`, support single-machine, claim nothing about
multi-host or unattended service). Windows gets parity.

**What that commits, stated plainly so it is not rediscovered as a
surprise:** the installer is the cheap part. Parity means **Windows
process supervision becomes a supported surface**, which is real work
nobody has scoped, and it should be treated as a work item of this
milestone rather than an assumption:

- **`terminate()` is `TerminateProcess` — a hard kill with no graceful
  window.** A supervised engine can leave a GPU context to be
  reclaimed. Needs either a real graceful path or an explicit,
  documented, tested reclaim.
- **Stale processes stack on one loopback port with the oldest still
  serving** — recorded live during M10, where a run read a two-runs-old
  reply. Already survives in the standing rule *kill by port, never by
  pid or command pattern*; as a supported surface it needs to be the
  supervisor's behaviour, not the test harness's.
- **A Windows service integration** alongside systemd and launchd —
  a third one to write and keep working.
- **`supervisor.py`'s own comment now contradicts the product**: it
  says *"Windows is primarily a dev surface, real installs are
  Linux/Mac/Docker."* Fix the comment when the work lands, not before,
  so it does not claim support that does not exist yet.

**The evidence that carried it**, recorded because it is good and will
come up again: audience 1 is substantially Windows — the home
enthusiast with one gaming GPU is the archetype; ~~**Windows+NVIDIA is
the best-served acquisition path in the entire project** (§7 — it is
the only platform upstream publishes CUDA builds for, and it would be
perverse to serve it least well)~~ **— FALSE IN BOTH DIRECTIONS NOW: upstream
publishes `ubuntu-cuda-*` since about 2026-09-16 (§7), so Windows is not the
only CUDA platform; and on Windows only NVIDIA is served AT ALL, because there
is no Windows GPU probe (review §6 #11, §7.1, decision #8) — so the platform
this argument called best-served is the one platform where a whole GPU vendor
gets a CPU build.** What survives is the audience claim, and every milestone
through M10 was driven from a Windows box.

The original both-ways analysis follows, kept because the middle option
remains the fallback if supervision hardening proves larger than it
looks.

**For dev-surface-only:** `supervisor.py` already asserts it in a
comment that has been load-bearing since M0. Graceful shutdown is a
hard kill, so a supervised engine can leave a GPU context to be
reclaimed. Windows services are a genuinely different integration from
systemd and launchd — a third one to write and keep working. And the
M10 acceptance run recorded Windows stacking three stale stubs on one
loopback port with the oldest still serving, which is the kind of thing
that makes support painful.

**For first-class:** audience 1 is *substantially* Windows — the home
enthusiast with one gaming GPU is the archetype, and telling them to
install WSL2 first is the sort of friction this whole document exists
to remove. Windows is also where llama.cpp's CUDA prebuilts actually
are (§7): Windows+NVIDIA is the **best**-served acquisition path in the
project, and it would be odd to serve it least well. Troy's own box is
Windows 11 and every milestone through M10 was driven from it.

The cost is not the installer — `install.ps1` is cheap next to
`install.sh`. The cost is committing to Windows process supervision as
a supported surface, including the hard-kill behaviour, which is real
work that nobody has scoped.

**The fallback, not taken:** ship `install.ps1`, document Windows as
supported for a single-machine install, and do not claim it for
multi-host or unattended-service use until supervision is hardened.
Retreat to this only with a stated reason — the decision above was made
with the supervision cost in front of it, so "it turned out to be work"
is not a reason.

## 12. Implementation record

Record what was built, what departed from this design, and why, as each
step of §9 lands. **Steps 1-8 are built, which is all of them, and
since 2026-09-17 it is a GATE rather than the next action — its 9a hardening is
[`release-roadmap.md`](release-roadmap.md) §2-§3, which is the order of work.** Steps 6 and 7 are recorded in
[`agent-clients-and-tool-calling.md`](agent-clients-and-tool-calling.md)
§9 and §6.1; step 8 in [`playground-diagnostic.md`](playground-diagnostic.md)
§11, with a summary at the end of this section.

### Step 1 — the proxy moved, and the UI ships as a wheel. DONE 2026-09-11.

specs `a83df4b`, agent `7cb9c0b` + `4062457`, ui `949e70e` + the e2e
repoint. Verified live by `scripts/ui-hosting-acceptance.sh` — **36
checks, zero failures** — and by `scripts/m9-acceptance.sh`, whose
browser arc now drives the agent instead of `next dev`: **39 checks,
zero failures**.

**What was built.** `eugene_plexus_agent/routes/proxy.py` (the
pass-through) and `ui_assets.py` (finding and mounting the bundle); a
new `eugene-plexus-ui` distribution in the `ui` repo — a hatchling
wheel wrapping the static export, located at runtime through
`importlib.resources`; `output: "export"` with `trailingSlash: true`;
and the deletion of `src/app/api/proxy/[target]/[...path]/route.ts`,
the only dynamic route the application had.

**§3's prediction held: the port is smaller than the original.** The
Next handler's hardest step was resolving a target, which meant calling
the agent's bearer-protected `GET /v1/components` over HTTP — so the
proxy needed a credential of its own in order to look something up. It
is a list scan now.

**M9's two-credential hack dissolved, as §3 guessed it might — and it
was checked rather than assumed.** `x-eugene-plexus-upstream-authorization`
is gone from both sides: the wizard sends the control root's token in
`Authorization` like any other caller. The acceptance run logs in at
the trust root *through the proxy* with one header and reads
`/v1/nodes` with it — the exact call M9 needed two credentials for —
and separately asserts that a request carrying **only** the old header
is refused, so the header is inert rather than deprecated.

**The streaming trap (§11) was real and is cleared, measured rather
than asserted.** 79 content frames through the proxy with the first
token at 20-26% of the request, against 22-25% straight at the gateway.
The comparison is the point: a buffering proxy still delivers every
frame, so a frame count cannot tell the two apart and only a clock can.
The unit test *deadlocks* rather than fails when the implementation
buffers — verified by sabotaging the implementation and watching it
time out — and it calls the route function directly, because
`httpx.ASGITransport` buffers the whole body and would have reported a
correct proxy as broken. That is M10's harness lie in a new costume,
met before it could cost anything.

### Decisions taken during the build

**1b is EXPORT** — decided at the end of step 1, as §3.1 said to, and
on evidence: every route prerendered with no change to any page, the
wheel is 1.7 MB / 129 files, and the whole browser arc passes against
it. One honest correction to §3.1's reversibility claim: `standalone`
is still one config line, but taking it would mean the agent no longer
serves the UI, so it also means a Node process in the runtime and a new
answer to where the proxy lives. The build target is reversible; the
shipping decision it belongs to is not as cheap as "one line" suggests.

**`gateway` resolves by kind, not from `GATEWAY_URL`.** The Next proxy
had an env var with a loopback default. An env var is a second place a
component's URL is written down and a second place it can disagree with
what the agent actually spawned — the OpenClaw trap the driver path had
already avoided. The expert override moved rather than vanished: edit
the topology entry, which was always the authoritative copy.

**Trailing slashes: `true`.** §11's third trap. The export emits one
HTML file per route, and only `out/nodes/index.html` is servable by an
ordinary static file server; `/nodes` then redirects to `/nodes/`.

**The contract gained two path items without operations.** `/` and
`/api/proxy/{target}/{path}` in `agent.yaml`. An operation object must
name a request body, a response schema and a status code, and for a
verbatim pass-through all three are "whatever the component said" — a
generated client would be a fiction. Note that `agent.yaml` had
*claimed* UI hosting in prose since v0.2 while no code did it, and no
path item existed to contradict it; that is how the fossil survived
four milestones.

### Three things that passed while broken, all found here

**A catch-all mount answers for every path, including the API's.**
Starlette takes the first full match and `Mount("/")` matches
everything, so a typo under `/v1/` came back as the UI's HTML 404 page.
Guarded: API-shaped paths always get a Problem document. The one
consequence that cannot be avoided is that a **wrong method** on a real
endpoint is now 404 rather than 405.

**`trailingSlash: true` silently defanged three browser assertions.**
`toHaveURL(/\/$|\/#/)` meant "it navigated away from the form" — and
once every path ends in a slash, `/setup/` and `/login/` satisfy it
too. The arc went green in 2.1 s with a wizard that had not finished
its transaction and a login that had not happened. Only `signIn`'s
token check, which names its own subject, noticed. Fixed with a regex
anchored to the whole URL. **A negative assertion evaluated before its
subject has arrived is the same defect in different clothes**: the
first-run test asserted "not on /setup" immediately after `goto`, which
is true of a page that has not yet decided.

**A test read its own subject off the ambient venv.** The agent's
degraded-mode test made "no UI distribution installed" true by not
installing one — so installing the wheel this step ships turned it red.
It refuses the import explicitly now.

### Left undone, deliberately

`next dev` keeps working through a dev-only `rewrites` entry, because
hot reload is worth keeping; `output: "export"` and `rewrites` cannot
coexist, so both are conditional on `NODE_ENV`. **A dev build therefore
produces no `out/`**, which the staging script checks for and names.
Nothing is published to PyPI — publishing belongs to the release, which
is now last (§9).

---

### Step 2 — children are asked to stop, not killed. DONE 2026-09-11.

agent `b142c76`. Verified live by
`scripts/windows-supervision-acceptance.sh` — **23 checks, zero
failures** — plus 22 unit tests. **The service integration is NOT
built; see "the one open decision" below.**

**Everything in §11.1 was inherited rather than measured, and measuring
it changed the work.** Three hazards went in; one survived, one was
reshaped, one was replaced, and a fourth turned up that nobody had
written down.

**KEPT — `TerminateProcess` is the only stop that skips a child's ASGI
lifespan shutdown.** That is where the gateway closes its metrics
database and the control root closes its log. Measured with a marker
written from inside the lifespan itself, because "it exited 0" is not
the claim:

| how it was stopped                       | rc | lifespan shutdown |
| ---------------------------------------- | -- | ----------------- |
| `TerminateProcess` (today's behaviour)    | 1  | **no**            |
| `CTRL_BREAK_EVENT`, no handler installed  | 3  | yes               |
| `CTRL_BREAK_EVENT`, handler → `SIGINT`    | 0  | yes               |

**The middle row is why this became an agent-only change.** CPython
gives `SIGBREAK` the same default handler as `SIGINT`, so a console
event becomes a `KeyboardInterrupt` and uvicorn unwinds on its own.
**No component needed a line of code.** The estimate going in was a
five-repo edit, and it was wrong by five repos.

**RESHAPED — nothing the agent supervises can stack on a port.** §11.1
carried "stale processes stack on one loopback port with the oldest
still serving" as a supervision problem, from a real M10 observation.
Measured: two uvicorn servers cannot share a port (the second dies with
WinError 10048); `http.server.HTTPServer` can, because it sets
`allow_reuse_address = True`. **Every stacking process in that M10 run
was a test stub.** So the supervisor's job here is diagnosis, not
reclamation: it names the port and the process holding it, and says
plainly that it will not kill it — at boot it cannot tell its own
leftover from a server the operator meant to be running, and killing
the wrong one is unrecoverable where explaining the right one costs
nothing. (The observation was sound, and confirmed by being bitten: an
M10 stub was *still* holding 8195 two days later and silently answered
a probe written to measure something else.)

**REPLACED — a graceful request can be ignored, and a hard kill never
could.** A child that returns TRUE from a console handler outlived the
event by six seconds. The fix therefore *introduces* a hang class, so
every stop now carries an escalation deadline. This hazard exists only
because the other one was fixed.

**THE FOURTH, live on every Windows install and never written down: an
operator restart counted as a crash.** A console-stopped CPython child
exits 3; the supervision loop counted any non-zero exit as a crash. So
every restart bought a back-off sleep, and enough in a row would trip
the crash threshold and drop the component into **safe mode** for doing
exactly what it was asked. POSIX never showed it — SIGTERM gets uvicorn
to exit 0.

**And one more, found by an acceptance check reading the log for
something the API already had:** `_explain_exit` has existed since M0
and its answer only ever reached `Component.lastError`. Every
engine-adapter diagnosis — M4's work included — has been invisible to
an operator watching the console, which is exactly where they are at
boot.

#### Engines honour it too — measured, not assumed

Components are Python and were measured; **engines are third-party C++
binaries and go through the same stop path**, so if `llama-server`
ignored the console event every idle unload would pay the full
escalation timeout before the GPU came back. It does not: a real
`llama-server` holding a 1.8 GB GGUF on the 5090 **exited 0.21 s after
`CTRL_BREAK_EVENT`** with `STATUS_CONTROL_C_EXIT`. No escalation, no
regression to M6's unload timings. vLLM is unverified on this box and
would pay at most the 5 s deadline if it differs.

#### The service decision, and the measurement that constrains it

**A Windows service has no console, and `GenerateConsoleCtrlEvent`
fails there with `WinError 6`** — verified directly by calling
`FreeConsole()` and watching the same call that had just worked stop
working. So **whichever autostart mechanism ships decides whether
graceful shutdown survives into a real install**:

| mechanism                     | console? | graceful stop | cost                                             |
| ----------------------------- | -------- | ------------- | ------------------------------------------------ |
| Scheduled Task at boot         | yes      | **works**     | not a service: no `sc stop`, no recovery policy   |
| Real service via `pywin32`     | no       | lost          | a heavyweight dependency in the one venv          |
| Real service via NSSM          | no       | lost          | a third-party binary in the install path          |
| Real service + `AllocConsole()` | yes     | works         | ~~can reassign the agent's std handles — logs vanish~~ **NOTHING. MEASURED 2026-09-18 AND THE COST IS NOT REAL — see below** |

~~We do not conjure a console: an agent whose logs disappear is a worse
outcome than a hard kill.~~

**▶ THAT LAST ROW'S COST WAS ASSERTED AND NEVER MEASURED, AND IT IS
FALSE (R2.6, 2026-09-18).** It decided a shipped product limitation for
seven days. Three arms, each in its own process, child spawned with
`CREATE_NEW_PROCESS_GROUP` and a SIGBREAK handler:

    ARM A  inherited console            signalled, child out in 0.034 s
    ARM B  after FreeConsole()          WinError 6, never signalled
    ARM C  after FreeConsole()+Alloc    signalled, child out in 0.036 s

Arm B is the negative control and reproduces the documented `WinError 6`
exactly. **Arm C works at arm A's latency**, and the logs do not vanish:
the `RotatingFileHandler` keeps writing and neither `print` nor
`sys.stderr.write` raises. It was never going to — the agent's durable
sink is a file handler, children are `stdout=PIPE, stderr=STDOUT`, and
under pywin32's service host `sys.__stdout__` is already `None`, a case
`console_logging` already handles. A session-0 console is invisible and
valid, which is all `GenerateConsoleCtrlEvent` needs.

`process_signals.ensure_console()` is the call, made in `SvcDoRun`
**before the first child is spawned** — a child inherits the console its
parent held at spawn time, so a console allocated later is one that
child is not attached to.

**Still open, and it is the one thing session 1 cannot answer:**
`AllocConsole()` in **session 0**, from inside a registered service.
`install.ps1 -Verify` check 2.

**DECIDED 2026-09-11 (Troy): a real service, and the hard kill is
accepted.** Row 2 or 3 of that table — call #4 committed to a service
integration as a supported surface, and a Scheduled Task is not a
service. **The decision stands and its cost is refunded (R2.6):** the
service is now what an ordinary Windows install *gets* rather than what
an elevated one gets, and children are asked to stop rather than killed.
What was a known limitation is no longer one, subject to the session-0
check above.

**So it is badged, the way §7's Vulkan degradation is.** The agent
announces at boot how it stops children, as a warning when it cannot do
it gracefully, naming the reason. Discovering it at the first stop
would mean discovering it while something else is already going wrong.
`console_attached()` uses `GetConsoleProcessList` and not
`GetConsoleWindow`, which returns a null HWND under any ConPTY and so
reports "no console" for a process that has one — it was wrong in both
directions on this box and sent one probe run to a wrong conclusion.

**Still open for step 3:** whether the service is `pywin32` or NSSM —
a dependency in the one venv against a third-party binary in the
install path.

#### Two more assertions that matched the wrong subject

Both in the acceptance script, both found by running it:

**A 503 from the proxy and a 503 from an uninitialized trust root are
the same status.** (That one was step 1's; noted here because step 2's
sibling is worse.) **The agent pipes every child's stdout into its own
log with a `[name]` prefix** — so a check for "the agent shut down
gracefully" that grepped the whole log for `Application shutdown
complete` passed against `[gateway] INFO: Application shutdown
complete.` written by an earlier step. The parent's property, asserted
from the child's log. It greps unprefixed now, and the gateway's own
check requires the prefix.

### Step 3 — one command, from a machine with nothing on it. DONE 2026-09-11.

specs `scripts/install.sh` + `scripts/install.ps1`; agent `6489aae`.
Verified live by `scripts/install-acceptance.sh` — **27 checks, zero
failures**, on two real machines: WSL2 Ubuntu 26.04 for the POSIX half
and this Windows 11 box for the other. **13.9 s cold** from a guest with
no `uv`, no Python 3.12 and no packages to a running four-process
control plane serving a web UI; 1.3 s on a re-run.

**macOS is written and unrun, and the Windows *service* is written and
unrun.** There is no Mac here, and registering a service needs
Administrator this session did not have. Said here rather than left to
be inferred from a green run; `install.ps1 -Verify` prints the two
commands that close the second one.

#### Call #6, answered by measurement: archives work for five of six

§6.1's recommendation was right and incomplete. `uv pip install
"eugene-plexus-agent @ https://github.com/eugene-plexus/agent/archive/<sha>.tar.gz"`
works exactly as predicted — no registry, no release, no
authentication — and `uv` downloads its own CPython, so the target
machine needs no Python at all.

**It cannot work for `eugene-plexus-ui`, and the failure is silent where
it matters.** That wheel's payload is the Next static export, which is
`next build` output and gitignored on `main`, so a `main` archive
contains `__init__.py` and nothing else. Verified rather than reasoned:

```
+ eugene-plexus-ui==0.1.0 (from .../ui/archive/ed1182b.tar.gz)
static_dir: .../site-packages/eugene_plexus_ui/static
is_dir: False
```

The install *succeeds*. Step 1's `_validate` catches it at the agent
("the UI build produced nothing"), but the **installer** would have
reported success on a machine with no browser half — reopening the gap
§2.1 named and step 1 closed.

**Resolution: a `dist` branch in `ui` carrying the built export**
(`a594e0f`; orphan, regenerated by `npm run build:python`, never merged
to `main`). All six packages then install by one mechanism — a GitHub
archive at a commit — which is what keeps the `curl | sh` short enough
to read (§11). No PyPI, no npm, and **no GitHub Release object**: a
release asset was the other candidate and was rejected because it reads
as publishing, which is exactly what Troy's sequencing put last. At
release time the PINS block becomes `eugene-plexus` and nothing else in
either script changes.

**Departed from §6 on the meta-package**: there isn't one yet. The
installer passes six URLs to one `uv pip install`. Creating a
URL-dependency meta-package now would be a thing to delete at release,
and PyPI rejects direct-URL dependencies anyway.

#### Call #5: `specs/scripts/`, over raw.githubusercontent.com

```
curl -fsSL https://raw.githubusercontent.com/eugene-plexus/specs/main/scripts/install.sh | sh
irm  https://raw.githubusercontent.com/eugene-plexus/specs/main/scripts/install.ps1 | iex
```

`bootstrap.ps1` already lives there and `main` always serves current
pins.

**The premise this was decided on went stale the same day, and the
decision survives on a different reason.** §4 said "`eugeneplexus.com`
currently serves nothing", true when written and verified. It is now
live — the `eugene-plexus/website` repo (Astro, GitHub Pages, custom
domain, HTTPS enforced) was built on another machine on 2026-09-11 and
`https://eugeneplexus.com/` returns the site. So the option is real.

**Do not move the installers there yet**, for a reason that has nothing
to do with the domain: the scripts carry six pinned commits that change
on every version bump, and the website deploys only on
`workflow_dispatch`. A copy under `public/` would be a second source of
truth for the pins, updated by hand, silently serving a stale installer
to anyone who ran the advertised command — the exact failure this
project keeps finding, with the worst possible blast radius. One copy,
at the URL that always reflects `main`.

**At release this flips**, because pins stop moving weekly: the site
can serve `eugeneplexus.com/install.sh`, generated at build time from
`specs` rather than copied, and the one-liner gets the short URL it
deserves.

#### Call #7: `pywin32`, and two defects that only running it found

NSSM would have meant a `curl | iex` script downloading, checksumming
and vouching for a third-party binary. `pywin32` is a normal wheel in
the venv that already *is* the component runtime — and a Windows-only
`[service]` extra, so a Windows *developer* checkout (which runs from a
terminal and keeps the graceful stop) carries none of it.

**Neither defect below is reachable without Administrator, and both
would have shipped.** They were found by installing pywin32 into the dev
venv and running the command rather than reading the API.

**The service class cannot live inside a factory.** The first draft
built it in one so pywin32 could be imported lazily and the module stay
importable on Linux. Registration died:

```
_pickle.PicklingError: Can't pickle
<class '...build_service_class.<locals>.EugenePlexusAgentService'>
```

`InstallService` records *where to find the class again* — it writes
`module.ClassName` into the registry, and `PythonService.exe` later
imports that module and getattrs that name. A factory-built class has no
importable location, and importing its module would not define it. It is
at module scope behind an ImportError guard now, and a test asserts the
property registration needs (`pickle.whichmodule` resolves, and not to
`__main__`) rather than the registration nobody here can run.

**`HandleCommandLine` reports failure by printing and exiting 0.** An
unelevated `install` prints `Error installing service: Access is denied.
(5)`, registers nothing, and returns success — and `install.ps1` tests
`$LASTEXITCODE`. It now refuses up front when unelevated (which also
avoids pywin32's pre-SCM side effects: it moves `pythonservice.exe` and
copies a DLL beside the base interpreter *before* asking the SCM) and
asks the SCM afterwards, because elevation is not the only way
registration can fail.

#### The defect with the longest reach: a scheduled task has a TTY

**The non-elevated Windows autostart — which is the common Windows
install — hung the agent at first boot, every time.** Nothing listening,
no log file written at all, and Task Scheduler reporting `Running`.

It was blocked on `input()`. `has_tty()` is a proxy for *someone is
watching*, and a scheduled task breaks the proxy. Measured with a task
of its own:

```
stdin.isatty=True stdout.isatty=True
```

M9 reasoned that "a service unit or container has neither a terminal nor
anyone watching one" — true of both, and the right reading at the time.
**A scheduled task has the terminal without the audience**, so the
first-boot question was printed into a console nobody can see.

The fix is not a better terminal test. **The unattended path is declared
rather than inferred:** `eugene-plexus-agent --unattended` skips the
question, every unit file these installers write passes it — systemd,
launchd and the Windows task alike — the service passes it too, and
**the installer owns the question instead**, which is the one moment a
human is reliably present. `install.sh --join URL --token JWT` /
`install.ps1 -Join URL -Token JWT` is the scripted answer, so an SMB GPU
box stays one command. A bare terminal start keeps the prompt.

*(The join path is unverified end to end here: it shells out to the
`join` subcommand M7 and M9 already proved, but no run this session
minted a token and enrolled through the installer.)*

#### A Windows-only encoding trap, found by running the parser

**A BOM-less UTF-8 `.ps1` cannot contain non-ASCII.** Windows PowerShell
5.1 decodes such a file as CP-1252, and U+2014 (em dash) becomes three
characters whose last is U+201D — a curly quote **PowerShell honours as
a string delimiter**. One em dash in a comment made the file unparseable
from disk:

```
The string is missing the terminator: ".
```

And `irm | iex` works fine, because that path decodes by the HTTP
charset. So the script would have installed perfectly from the
documented one-liner and failed for anyone who downloaded it first —
which is the behaviour §11 explicitly wants people to have. The other
five `.ps1` in `scripts/` are already pure ASCII; `install.ps1` is now
too, and the acceptance script asserts it (check 18) beside the parse
(check 17).

#### Shape decisions taken while building

- **The prefix owns everything.** `uv` goes in it
  (`UV_UNMANAGED_INSTALL`), so does uv's downloaded interpreter
  (`UV_PYTHON_INSTALL_DIR`), the venv, `agent.yaml`, `logs/` and every
  component's config. Nothing on PATH is touched and no shell profile is
  edited. Default `~/.local/share/eugene-plexus`, or
  `%LOCALAPPDATA%\EugenePlexus`.
- **`--python-preference only-managed`.** uv's default prefers a
  matching interpreter already on the machine — as this box has, which
  made the installer's own "none is required on this machine" line false
  the first time it ran. It would also tie the install to a Python the
  user can upgrade out from under it.
- **User services, not system ones.** The agent reads the user's model
  directories and writes to the user's keyring; a daemon under another
  account is on the wrong side of both. The cost is stated where it
  bites: a systemd *user* unit starts at login, not at boot, and the
  installer says so and prints the `loginctl enable-linger` line rather
  than pretending otherwise.
- **Elevation decides the shape of a Windows install.** Windows has no
  per-user service, so: unelevated → `%LOCALAPPDATA%` + a logon task, no
  Administrator, and supervised children keep the graceful stop (a task
  has a console); elevated → `%ProgramData%` + a real service, boot
  without login, `sc stop`, a recovery policy, and step 2's hard kill.
  Both supported, chosen by how you run the installer.
- **Uninstall moves the prefix aside rather than deleting it.**
  `agent.yaml` and `node.yaml` are the install's identity; an uninstall
  must not be the thing that loses an enrollment. It also takes back the
  environment variables it set — found by checking after a run, where
  the User-scope one outlived the uninstall.
- **And it takes back two OS keyring entries and names the model copy
  directory** (2026-09-18, roadmap R2.2 / review §6.3 #31). The agent
  stores its master key under `eugene-plexus-agent` and the control root
  stores the install's signing key under `eugene-plexus-control`, each
  scoped by a fingerprint of that install's master salt — and the salt
  goes into the `.removed-` directory with everything else, so after the
  uninstall nothing can work out what to delete. It has to happen there
  or not at all, and it is done by the install's own interpreter, since
  that is what holds `keyring`. The node-local model copy directory is
  *named with its size* rather than deleted: it is ours, but tens of
  gigabytes is not a thing to remove on somebody's behalf. The engine
  store (`~/.eugene-plexus/engines`) is named the same way, for the same
  reason. `--purge-downloads` / `-PurgeDownloads` is the explicit answer
  for both.
- **A second install on one machine is refused rather than built**
  (2026-09-18, review §6.1 #10). `install.ps1` used to tell an
  unelevated user to re-run elevated — and doing exactly that switched
  the prefix, unregistered the first install's task by name without a
  word, repointed the config-file variable and raised a second trust
  root. The discriminator is the one `reach.py` already uses for the
  same question: the autostart's own program path against this run's
  virtualenv. `-Detect` prints the verdict without changing anything;
  `-Migrate` is the explicit override. An elevated install also pins
  `EUGENE_PLEXUS_AGENT_ENGINE_ROOT` and
  `EUGENE_PLEXUS_LIBRARY_DEFAULT_MODEL_ROOTS` under the prefix, so a
  LocalSystem service does not propose
  `C:\Windows\System32\config\systemprofile\Eugene Models`.

#### Four checks that were wrong, and one that passed while wrong

All in the acceptance script, all found by running it. Recorded because
four of the five are the shape this project keeps hitting.

1. **The check executed its own subject.** `powershell.exe -Command
   '<script>' <path>` appends the path to the command *text*, so the
   "does it parse" check ran `install.ps1` for real, installed the
   product, and then tripped the next check on the agent it had just
   started.
2. **Git Bash rewrote a path argument**, turning `/mnt/d/...` into
   `C:/Program Files/Git/mnt/d/...`. The script is piped into the guest
   on stdin now, which has no opinion about paths.
3. **A key that was never there.** `grep -c '^  kind: '` against
   `agent.yaml`, whose components are a YAML *list* (`- kind:`) — so a
   fully declared control plane was reported as empty. Compounded by
   `grep -c` printing `0` *and* exiting 1, so the `|| echo 0` fired as
   well and the comparison was against `"0\n0"`.
4. **`pgrep -f` matched the shell asking the question**, whose command
   line contains the pattern it is searching for. It counted five where
   four were expected. It reads `/proc/PID/exe` now — the executable,
   which a bash asking about it cannot be.
5. **And the one that matters: the same bug made one check fail and
   another pass.** Scoping by `$prefix` produced a pattern that matched
   nothing, because that variable holds the literal string `$HOME/...`
   and single quotes on the far side never expand it. Check 10 ("four
   processes are running") failed honestly. **Check 14 ("no orphans
   survived") passed** — because *nothing matches a pattern that matches
   nothing* is exactly what it asked for. **A negative check cannot tell
   a clean result from a broken instrument**, and this one was one line
   away from being the only evidence for its claim.

### Step 4 — the developer script, ported and tested for the first time. DONE 2026-09-11.

specs: `scripts/bootstrap.sh` (new), `scripts/bootstrap.ps1` (rewritten),
`scripts/bootstrap-acceptance.sh` (new). **19 checks, zero failures** on
WSL2 Ubuntu 26.04 and this Windows box. **44.6 s on Linux and 47 s on
Windows**, from an empty directory to eight repos cloned, five
virtualenvs built, hooks installed, the UI exported, and an agent that
starts a four-process control plane. macOS is unverified, as ever.

#### "Small once step 3 exists" was right about the mechanism and wrong about the work

§9 predicted this step would be small because it shares the installers'
prerequisite checks. It does — `uv`, the same fetch-into-a-directory
idiom, the same "assert what landed can actually serve" step. What was
not small is that **the script it ports had never run against anything
but a machine that was already set up.**

`bootstrap.ps1` has existed since M0 and takes its polyrepo root from
its own location, so every developer who ran it ran it against their own
tree, where every idempotent skip fires and nothing is exercised. Both
scripts now take `--root` / `-Root`, and that single parameter is what
made an acceptance run possible at all. It is the same shape as the
`.dev-install` decision: **an instrument that can only be pointed at the
working case is not an instrument.**

#### Three prerequisites deleted, one of them contradicting the design

- **Python is no longer required.** `uv venv --python 3.12` downloads an
  interpreter if the machine has none. The old instruction was
  `winget install Python.Python.3.12` first.
- **An authenticated `gh` is no longer required.** §4 has said since the
  design was written that Path A clones over HTTPS *"so it needs no
  authentication"*; `bootstrap.ps1` used `gh repo clone` anyway, for
  four milestones, because nothing asserted it. That is the difference
  between "a contributor can run this" and "a contributor needs a GitHub
  CLI login first". Checks 3 and 13 assert it now.
- **`pip install pre-commit` into the system Python is gone.** On most
  current Linux distributions that interpreter is marked
  externally-managed (PEP 668) and refuses outright — the first thing a
  literal port of the Windows script would have died on. pre-commit
  lives in its own environment under `.bootstrap/`.

Everything the scripts install outside the repos is under
`<root>/.bootstrap/`, so removing that directory undoes it.

#### The assertion grew, because step 1 changed what "set up" means

`bootstrap.ps1` asserted that the agent's virtualenv could import all
five components, which was the whole story when it was written. It is
not now: since step 1 the UI is a Python package, so an environment that
imports every component and serves **no browser** is a half-installed
dev setup that looks complete — the same gap §2.1 named, moved into the
developer path.

So `ui` is installed into the agent's virtualenv **editable**, which is
better than the wheel for this purpose: `static_dir()` resolves into the
checkout, and `npm run build:python` is immediately visible to a running
agent with no reinstall. `EUGENE_PLEXUS_AGENT_UI_DIR` remains the
override; this makes the default path work without one.

`website` joins the clone list. It is not part of the control plane, but
a repo nobody clones is a repo nobody discovers — and it is the one repo
in the list with no `.pre-commit-config.yaml`, which check 7 asserts
explicitly so that "no hooks anywhere" cannot read as a pass.

#### `command -v npm` is not a test for a Node toolchain

**Measured in WSL: `npm` resolves to `/mnt/c/Program Files/nodejs/npm`
over Windows interop and answers `npm --version` with 11.8.0, while
`node` is absent entirely.** An `npm install` run that way writes
Windows-native binaries and `.bin` shims into a Linux tree. The guard
requires both commands and refuses a toolchain reached through `/mnt/`,
naming what it found.

The acceptance script fetches a real Node into the throwaway root when
the host has none that works, so the browser half is exercised rather
than skipped — and it deletes with the root rather than leaving a
toolchain on somebody's machine.

#### Windows: `$ErrorActionPreference = "Stop"` and native commands

**`npm` printing an ordinary `DeprecationWarning` killed `bootstrap.ps1`
twice.** In Windows PowerShell 5.1, a native command writing to stderr
while its output is piped raises a terminating `NativeCommandError` —
and dropping the `2>&1` does not help, because the stderr still reaches
the error stream. Every native call in both `bootstrap.ps1` and
`install.ps1` now goes through one `Invoke-Native` helper that runs with
`$ErrorActionPreference = "Continue"` and judges by the exit code, which
is the only thing a native command actually asserts.

**This was latent in `install.ps1`, which had already passed 27 checks.**
`uv -q` happens not to print to stderr on a good day; a network retry
warning would have killed the install with a `NativeCommandError` naming
nothing useful. Fixed there too.

#### Four checks that were wrong, and one PowerShell footgun

1. **`/healthz` answers before the children exist.** Check 10 read the
   process list the instant the agent's socket came up and found zero
   children — true, and not what was being asked. Supervision starts
   after the socket. It polls for the subject now.
2. **A grep that could not tell code from prose.** Check 13 failed
   against `bootstrap.ps1`'s own docstring, which contains the words
   `gh repo clone` while explaining that the script no longer does it.
   The natural "fix" is to delete the explanation. Instead: the shell
   side strips comments, and the PowerShell side **tokenises** and looks
   for a `gh` command token. Both were then sabotage-tested — a `gh repo
   clone` spliced into a copy is detected, the real files stay clean.
3. **The run directory was created as a sibling of the throwaway root**
   and survived the cleanup. It lives inside the root now, so one `rm
   -rf` takes everything.
4. **`$R` and `$r` are the same variable.** PowerShell identifiers are
   case-insensitive, so a `foreach ($r in ...)` loop silently overwrote
   the `$R` holding the root, and a verification probe reported every
   pre-commit hook missing when all six were installed. The subject was
   fine; the instrument had been overwritten mid-loop. Not in the
   shipped scripts — in the ad-hoc check written to verify them, which
   is exactly where this family keeps appearing.

#### The one that is worth remembering about `/proc`

Step 3's acceptance counts processes by reading `/proc/PID/exe`, chosen
because a command-line match caught the shell asking the question.
Running `bootstrap.sh` showed that `exe` **resolves symlinks**, so it
only lands inside the prefix because `install.sh` sets
`UV_PYTHON_INSTALL_DIR` there; under `bootstrap.sh`, where uv's
interpreter is shared and outside the tree, the same check reads zero —
and the *negative* check ("no orphans survived") would have passed
again. `install-acceptance.sh` now counts by **argv[0]**, which needs
neither coincidence.

### Step 5 — the control plane in a container. BUILT 2026-09-11; the runtime half is UNRUN.

specs: `docker/Dockerfile`, `docker/compose.yaml`,
`docs/deployment/container.md`, `scripts/compose-acceptance.sh`.
**9 structural checks pass; 8 runtime checks have not been run**, because
there is no container runtime on this machine — no docker or podman on
Windows or in WSL, and `sudo` in WSL needs a password no non-interactive
session can supply. Troy has an UnRAID server with Docker and will close
them there; `docs/deployment/container.md` is the instruction set.

Said plainly rather than left to be inferred from a green run: **the
image has never been built and the container has never started.**

#### What the container needs turned out to be nothing at all

The expectation going in was an agent change. A component binds `0.0.0.0`
only when its node advertises a non-loopback address, and inside a
container there is no address to advertise at build time and no config
file to write one into — so the obvious move was a new
`EUGENE_PLEXUS_AGENT_ADVERTISE_URL` bootstrap setting, threaded through
the eight places that resolve an advertise URL.

**It was unnecessary.** Every component already takes
`EUGENE_PLEXUS_<KIND>_BIND_HOST`, and the supervisor spawns children with
`os.environ.copy()` — so five variables in the image reach every
component without the agent knowing containers exist. Verified as a plain
process before the Dockerfile was written:

```
0.0.0.0:8079  eugene-plexus-agent
0.0.0.0:8080  python -m eugene_plexus_gateway
0.0.0.0:8082  python -m eugene_plexus_library
0.0.0.0:8083  python -m eugene_plexus_control
```

**And it is better than the config route, not merely cheaper.**
`tailnet.md` calls setting the advertise address before the first start
*"the single most important instruction in this document"*, because
enrollment deliberately does not restart the control root — so an
address discovered late leaves the trust root on loopback in an install
that otherwise looks healthy. The container cannot make that mistake:
its environment is fixed before the first process starts.

**The generalisation worth keeping:** the same five variables are the
answer for any headless install, not just a containerised one. They are
not in `tailnet.md`, which teaches the config-file route and its
ordering trap instead. Worth adding there; not done here.

#### The image is `install.sh`, not a reimplementation of it

§4 says Path C's image is "Path B's install with no GPU and no engines",
and the Dockerfile executes that sentence rather than restating it:
`RUN sh /tmp/install.sh --prefix /opt/eugene-plexus --no-service
--no-start`. The six pinned commits stay in exactly one file, a version
bump is one edit, and **install.sh's own verification step runs at build
time** — so a broken pin fails the build rather than somebody's first
boot. The base is `debian:trixie-slim` with only `curl` and
`ca-certificates` added: uv brings its own Python, so the image needs no
system interpreter, no toolchain and no pip.

#### One service, and the two flags that are easy to drop

`init: true` and `stop_grace_period: 60s` are both load-bearing and both
look like boilerplate. The agent is a supervisor, so PID 1 has children
and something must reap them; and on SIGTERM it runs the lifespan
shutdown where the gateway closes its metrics database and the control
root closes its replicated log. The runtime's 10-second default would
turn `docker compose down` into exactly the hard kill step 2 went to some
trouble to avoid.

`8082` is deliberately unpublished — the browser reaches the library
through the agent's proxy on 8079 — and the Compose file carries a
visible warning that publishing an un-set-up control plane means the
first person to reach `:8079` sets the passphrase and owns the install.
That is a real consequence of the audience (worker nodes must reach it)
rather than an oversight, so it is badged the way §7's Vulkan
degradation is.

#### An UnRAID-specific hazard, tested before it could waste anyone's time

Engine binaries live under `$HOME/.eugene-plexus/engines`, not under the
config directory — and UnRAID's idiomatic `--user 99:100` is a uid with
no passwd entry in this image, so `$HOME` may not be writable. Measured:
the agent comes up healthy and supervises all three components with
`$HOME` pointed at a directory it cannot write, with no permission error
anywhere in its log. So both uid strategies work; what `--user 99:100`
loses is engine acquisition, and this container has no GPU to run an
engine on. Both are documented, with the `chown` to 10001 recommended.

#### The acceptance is split, and the structural half earns its keep

Nine checks need no runtime, and two of them derive what they expect
from the agent's own source rather than restating it:

- **Check 5** reads the `env_prefix` values out of `supervisor.py`'s
  `_COMPONENT_SPECS` and requires a `BIND_HOST` in the Dockerfile for
  each. A component kind added later fails here rather than coming up on
  loopback inside somebody's container.
- **Check 3** cross-checks two files: the directory of the config path
  the Dockerfile sets against the mount point the Compose file declares.
  Moving one without the other produces a container that starts, works,
  and loses everything on recreate.

Both were sabotage-tested — one `BIND_HOST` removed and the config path
moved — and each failed naming exactly what was wrong.

#### Three of my own checks were wrong again

1. **Windows Python cannot open `/d/py/...`.** The script computes paths
   in Git Bash and handed them to the Windows `python` on PATH, so all
   four Compose checks failed with a `FileNotFoundError` wearing a
   check's clothes. Converted once through `cygpath -m`.
2. **A malformed glob.** `*[!:]` in a `case` produced `grep: Unmatched [`
   and a check that fell through both branches.
3. **`printf '...\$USER...'`** prints a literal backslash, so the
   remediation command the skip message hands the operator was not
   copy-pasteable.

### Step 8 — the playground as a diagnostic. DONE 2026-09-13 (late).

Design and record: [`playground-diagnostic.md`](playground-diagnostic.md)
§11; run [`../acceptance/playground-diagnostic-run.md`](../acceptance/playground-diagnostic-run.md),
**15 checks, 28 `PASS` lines, third attempt.** Contracts `0749c54`
(prose only); gateway `f48b7c2`; `ui` `f3dcce1` (dist `552afff`).

**The gap was in the gateway before it was in the playground.** §7.1
of the agent-clients design said a reference client that shares its
path with the thing it tests proves nothing, and the playground did:
every call went through the agent's proxy to the gateway's loopback
topology URL. Measuring the alternative found there was none — the
gateway answered a browser's CORS preflight `405 Method Not Allowed`
with no `access-control-*` header, so no browser-based client at all
could use the front door. `agent.yaml` had recorded *"no CORS
configuration on any component"* as a design property, correct for the
UI's own calls and fatal for the instrument. The front door speaks CORS
now, on its three OpenAI paths only, any origin by default because it
authenticates by an explicit bearer and never by a cookie, narrowed by
two config fields read per request. A pure ASGI middleware, with the
sabotage test M10's lesson demands: a buffering one deadlocks.

**What the playground gained:** a **direct** mode beside the proxy —
the browser dials a base URL with a bearer, the request body shared
with the proxy path so the two differ only in transport; the base URL
guessed from the topology's gateway port and the page's host, and
labelled a guess; the key prefilled with the operator's session token
and its 14-day lifetime stated (there is no long-lived client key yet,
deliberately); tool definitions, `tool_choice`, `response_format`, tool
calls as cards filling in from streamed fragments, results typed by the
operator as the tool runtime; text attachments inlined; and a
per-turn **Request report** — path, URL, status or the browser's error,
first-frame clock, frame counts, envelope, body as sent, and a `curl`
line. §0.3's defect is fixed on the way: `streamChatCompletion` had read
`delta.content` and nothing else, so a streamed tool-call-only turn was
an empty bubble indistinguishable from the model declining — the very
ambiguity step 6 refused to let the driver produce.

**The run's two real findings were in the `curl` line, and only
replaying it found them:** the key placeholder was single-quoted and
did not expand; and a model answering `-3°C` put a character outside
ASCII into the body, which Git Bash on Windows handed to curl as one
byte, so the gateway could not parse the request that was meant to
reproduce another. The body is ASCII-escaped now — the same JSON value.
Plus the recurring harness defect: a selector that did not name its
subject waited a minute on the wrong textarea.

**Left for the live install:** both ends were loopback here; CORS
between two real hosts and Chrome's local-network permission are
untested there, and the container needs a gateway at or past `f48b7c2`
first.
