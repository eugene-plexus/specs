"""Row 61: a language model's LoRA adapter, from the Library to the gateway, CPU only.

The agent's own adapter and installer acquire llama.cpp's CPU build (as DI7's acceptance
does); the Library's own scanner reads a tiny real base model and a real LoRA adapter made for
it; the agent's own `RuntimeSupervisor` runs two runtimes of that base under one alias, one
holding the adapter, on OS-assigned loopback ports that are never 8079-8083 or 8279-8283; a
real inference-driver fronts each, configured by the agent's own `render_config`; a real
gateway routes over both through a stand-in agent that names the two drivers and reports the
two runtimes as the agent composes them. No graphics card is probed or used. Every
`EUGENE_PLEXUS_*`, `LLAMA_ARG_*` and `GGML_*` variable is cleared first, and all state is in
the output folder. Do not run it against a live install.

Checks:
 1. the agent installs the CPU build of llama.cpp;
 2. the Library reads the base as a language model and the adapter as a `lora` item whose task is
    `text`, rank 64, whose `baseModelIds` names the base; a llama.cpp profile of the base may
    hold it, and a vLLM one may not (a GGUF adapter is not a vLLM adapter folder);
 3. the holder's launch line loads the adapter with `--lora` and `--lora-init-without-apply`;
    the other runtime's has neither;
 4. the agent reports the holder's adapter as loaded, with the engine's own id;
 5. the managed build's per-request `lora` field: llama-server lists the adapter, a request
    that names it at scale 0 answers as the base does on the other runtime, and a request
    that names it at scale 1 answers otherwise. What a request without the field or with
    `lora: []` gets, and the scale the engine lists, are recorded: on the build this was
    written against, both get the adapter, which is why the driver names every adapter;
 6. the holder's driver lists `tiny` and `tiny:shakespeare`, the other driver `tiny` alone;
    the holder's driver answers `tiny` as the other driver does, and `tiny:shakespeare`
    otherwise;
 7. the gateway lists `tiny:shakespeare` with its adapter and base, served by the holder's
    driver alone, and `tiny` by both drivers;
 8. every request for `tiny:shakespeare` through the gateway reaches the holder (the other
    engine's own prompt-token counter does not move) and gives the adapter's answer; every
    request for `tiny` gives the base's answer, whichever runtime serves it;
 9. a request for an adapter no runtime holds is a 404 that names the runtimes of the base.

The fixture is llama.cpp's own LoRA test pair, ggml-org/stories15M_MOE on Hugging Face at
revision b6dd737497465570b5f5e962dbc9d9454ed1e0eb (MIT licence): the base
`stories15M_MOE-F16.gguf` (73,466,432 bytes) and the adapter `moe_shakespeare15M.gguf`
(16,364,896 bytes, rank 64), both pinned by sha256 below. llama.cpp's
tools/server/tests/unit/test_lora.py uses the same pair: at scale 0 the model tells a bedtime
story, at scale 1 it writes like Shakespeare.

`--models` keeps the two files between runs (CI caches them); without it they are deleted at
the end. The evidence is `result.json` in the output folder.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import logging
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

HERE = Path(__file__).resolve().parent
REVISION = "b6dd737497465570b5f5e962dbc9d9454ed1e0eb"
SOURCE = f"https://huggingface.co/ggml-org/stories15M_MOE/resolve/{REVISION}"
BASE_FILE = "stories15M_MOE-F16.gguf"
BASE_SHA256 = "1240dfc1957df9f3550dd6c1d9e64b466fc2f452d8bc34bd4e45e1a1e2ca6055"
LORA_FILE = "moe_shakespeare15M.gguf"
LORA_SHA256 = "d1e0617d7e10de960639d18a4620ec8c6bb56343f45692830d3634a1a3e1fe1a"
LICENCE = "MIT"
NEVER = set(range(8079, 8084)) | set(range(8279, 8284))
ALIAS = "tiny"
ADAPTER = "shakespeare"
HOLDER = "r61-holder"
PLAIN = "r61-plain"
PROMPT = "Look in thy glass"
#: The same generation settings on every request, so answers compare.
ASK = {"temperature": 0, "seed": 42}
TOKENS = 24


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def clean_environment() -> None:
    """No install's settings reach the agent, the engines, the drivers or the gateway."""
    for key in list(os.environ):
        if key.upper().startswith(("EUGENE_PLEXUS_", "LLAMA_ARG_", "GGML_")):
            del os.environ[key]


def free_port() -> int:
    port = load("s8-ui-acceptance.py").free_port()
    assert port not in NEVER, port
    return port


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


async def download(url: str, target: Path, sha256: str) -> None:
    if target.exists() and _digest(target) == sha256:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".download")
    async with httpx.AsyncClient(follow_redirects=True, timeout=600) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            with part.open("wb") as out:
                async for chunk in response.aiter_bytes(1 << 20):
                    out.write(chunk)
    got = _digest(part)
    assert got == sha256, f"{url} has sha256 {got}, not {sha256}"
    part.replace(target)


def library_reads(models: Path, base: Path, lora: Path) -> tuple[Any, Any]:
    """Check 2: the Library's own scanner and its own profile rule."""
    from eugene_plexus_library import adapters
    from eugene_plexus_library._generated.models import AdapterEntry, EngineKind
    from eugene_plexus_library.scanner import Scanner

    found = {Path(m.path).name: m for m in Scanner().scan([models]).models}
    assert BASE_FILE in found and LORA_FILE in found, sorted(found)
    model, item = found[BASE_FILE], found[LORA_FILE]
    assert model.kind is None or model.kind.value == "model", model.kind
    # A GGUF without a chat template or a stated task is read as a language model.
    assert model.task is None or model.task.value == "text", model.task
    assert model.image is None, model.image
    assert item.kind is not None and item.kind.value == "lora", item.kind
    assert item.lora is not None, "the adapter has no LoRA facts"
    assert item.lora.task is not None and item.lora.task.value == "text", item.lora.task
    assert item.lora.rank == 64, item.lora.rank
    assert item.lora.baseModelIds == [model.id], (item.lora.baseModelIds, model.id)
    entry = AdapterEntry(name=ADAPTER, path=item.path, rank=item.lora.rank)

    def find(path: str) -> Any:
        return next((m for m in found.values() if m.path == path), None)

    assert adapters.profile_problem(model, EngineKind.llama_cpp, [entry], find) is None
    refused = adapters.profile_problem(model, EngineKind.vllm, [entry], find)
    assert refused, "a vLLM profile was allowed a GGUF adapter"
    return model, item


class Engines:
    """The agent's supervisor over two runtimes of one base, one holding the adapter."""

    def __init__(self, root: Path, build: Any, base: Path, lora: Path) -> None:
        from eugene_plexus_agent import companions
        from eugene_plexus_agent.runtimes import RuntimeSupervisor

        companions.set_local_path_resolver(None)
        self.root = root
        self.base = base
        self.lora = lora
        self.binary = build.binary
        self.config: dict[str, Any] = {
            "engineBinaryRoots": [str(build.binary.parent)],
            "allowUnrestrictedEngineLaunch": True,
        }
        self.supervisor = RuntimeSupervisor(get_config=self.config.get)
        self.ports = {HOLDER: free_port(), PLAIN: free_port()}
        self.specs = [self.spec(HOLDER), self.spec(PLAIN)]

    def spec(self, name: str) -> Any:
        from eugene_plexus_agent._generated.models import RuntimeSpec

        extra: dict[str, Any] = {}
        if name == HOLDER:
            extra["adapters"] = [{"name": ADAPTER, "path": str(self.lora), "rank": 64}]
        return RuntimeSpec(
            name=name,
            engine="llama_cpp",
            modelPath=str(self.base),
            modelAlias=ALIAS,
            binary=str(self.binary),
            host="127.0.0.1",
            port=self.ports[name],
            autoDriver=False,
            flags={"parallelSlots": 1, "gpuLayers": 0, "contextSize": 512},
            extraArgs=["--metrics", "--threads", "2", "--threads-batch", "2"],
            **extra,
        )

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.ports[name]}"

    async def start(self) -> dict[str, dict[str, Any]]:
        for spec in self.specs:
            self.supervisor.add_and_start(spec)
        await self.supervisor.start_readiness_loop(lambda: list(self.specs))
        deadline = time.perf_counter() + 240
        while time.perf_counter() < deadline:
            views = {s.name: self.supervisor.compose(s) for s in self.specs}
            for view in views.values():
                assert view.status.value not in ("crashed", "exited"), view.lastError
            holder = views[HOLDER]
            # Check 4 reads the adapter after `ready`: wait for the agent's own read.
            read = bool(holder.adapters) and holder.adapters[0].loaded is not None
            if all(v.status.value == "ready" for v in views.values()) and read:
                return {name: v.model_dump(mode="json") for name, v in views.items()}
            await asyncio.sleep(0.1)
        raise AssertionError(
            "not ready: "
            + json.dumps(
                {
                    s.name: self.supervisor.compose(s).model_dump(mode="json")
                    for s in self.specs
                }
            )
        )


async def prompt_tokens(client: httpx.AsyncClient, url: str) -> float:
    """The engine's own count of prompt tokens it has read, from `--metrics`."""
    answer = await client.get(url + "/metrics")
    answer.raise_for_status()
    for line in answer.text.splitlines():
        if line.startswith("llamacpp:prompt_tokens_total "):
            return float(line.split()[1])
    raise AssertionError(f"no prompt token counter in {url}/metrics")


async def completion(client: httpx.AsyncClient, url: str, **extra: Any) -> str:
    answer = await client.post(
        url + "/completion",
        json={
            "prompt": PROMPT,
            "n_predict": TOKENS,
            "cache_prompt": False,
            **ASK,
            **extra,
        },
    )
    assert answer.status_code == 200, answer.text
    return str(answer.json()["content"])


def driver_document(runtime: str, spec: Any) -> dict[str, Any]:
    """The companion's managed document, as the agent writes it."""
    from eugene_plexus_agent import companions

    return companions.render_config(
        runtime_name=runtime,
        alias=companions.resolved_alias(spec),
        upstream=companions.upstream_model_id(spec),
        overrides=companions.companion_overrides(spec),
    )


def start_driver(
    directory: Path, document: dict[str, Any], agent_url: str
) -> tuple[subprocess.Popen[bytes], str]:
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / "driver.yaml"
    config.write_text(json.dumps(document), encoding="utf-8")
    port = free_port()
    code = (
        "import sys, uvicorn\n"
        "from pathlib import Path\n"
        "from eugene_plexus_inference_driver.app import create_app\n"
        "from eugene_plexus_inference_driver.settings import Settings\n"
        "app = create_app(settings=Settings(config_file=Path(sys.argv[1]), agent_url=sys.argv[3]))\n"
        "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), log_level='warning')\n"
    )
    log = (directory / "driver.log").open("wb")
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(config), str(port), agent_url],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return process, f"http://127.0.0.1:{port}"


class StandInAgent(BaseHTTPRequestHandler):
    """The two drivers' and the gateway's agent: the components and runtimes, nothing else."""

    components: list[dict[str, Any]] = []
    runtimes: dict[str, dict[str, Any]] = {}

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _json(self, body: Any, status: int = 200) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/v1/components":
            return self._json({"components": self.components})
        if path == "/v1/runtimes":
            return self._json({"runtimes": list(self.runtimes.values())})
        if path.startswith("/v1/runtimes/"):
            runtime = self.runtimes.get(unquote(path.rsplit("/", 1)[1]))
            if runtime is None:
                return self._json({"detail": "no such runtime"}, status=404)
            return self._json(runtime)
        if path == "/v1/node":
            return self._json({"name": "r61-node", "enrolled": False})
        return self._json({"detail": "not here"}, status=404)


def start_agent(runtimes: dict[str, dict[str, Any]]) -> tuple[ThreadingHTTPServer, str]:
    handler = type("Agent", (StandInAgent,), {"components": [], "runtimes": runtimes})
    server = ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def start_gateway(
    directory: Path, agent_url: str
) -> tuple[subprocess.Popen[bytes], str]:
    """A real gateway with no trust bundle (it verifies nothing), over the stand-in agent."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "gateway.yaml").write_text(
        "routingRefreshSeconds: 2\n", encoding="utf-8"
    )
    port = free_port()
    code = (
        "import sys, uvicorn\n"
        "from pathlib import Path\n"
        "from eugene_plexus_gateway.app import create_app\n"
        "from eugene_plexus_gateway.settings import Settings\n"
        "folder = Path(sys.argv[1])\n"
        "app = create_app(settings=Settings(config_file=folder / 'gateway.yaml',\n"
        "    metrics_file=folder / 'metrics.sqlite3', agent_url=sys.argv[2]))\n"
        "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[3]), log_level='warning')\n"
    )
    log = (directory / "gateway.log").open("wb")
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(directory), agent_url, str(port)],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return process, f"http://127.0.0.1:{port}"


def stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()


async def wait_info(
    client: httpx.AsyncClient, process: Any, url: str
) -> dict[str, Any]:
    deadline = time.perf_counter() + 90
    while time.perf_counter() < deadline:
        assert process.poll() is None, f"the driver at {url} exited"
        try:
            answer = await client.get(url + "/v1/info")
            if answer.status_code == 200:
                info = answer.json()
                if info.get("models"):
                    return info
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.25)
    raise AssertionError(f"the driver at {url} did not list its models")


async def generate(client: httpx.AsyncClient, driver: str, model: str) -> str:
    answer = await client.post(
        driver + "/v1/generate",
        json={
            "model": model,
            "messages": [{"role": "user", "content": PROMPT}],
            "maxTokens": TOKENS,
            **ASK,
        },
    )
    assert answer.status_code == 200, f"{model} at {driver}: {answer.text}"
    return str(answer.json().get("content") or "")


async def chat(client: httpx.AsyncClient, gateway: str, model: str) -> httpx.Response:
    return await client.post(
        gateway + "/v1/chat/completions",
        json={
            "model": model,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": TOKENS,
            **ASK,
        },
    )


def content(answer: httpx.Response) -> str:
    assert answer.status_code == 200, answer.text
    return str(answer.json()["choices"][0]["message"]["content"] or "")


async def checks(engines: Engines, result: dict[str, Any]) -> None:
    record = result["checks"]
    views = await engines.start()
    holder, plain = views[HOLDER], views[PLAIN]
    result["argv"] = {HOLDER: holder["argv"], PLAIN: plain["argv"]}

    argv = holder["argv"]
    assert "--lora" in argv and argv[argv.index("--lora") + 1] == str(engines.lora), (
        argv
    )
    assert "--lora-init-without-apply" in argv, argv
    assert "--lora" not in plain["argv"], plain["argv"]
    assert "--lora-init-without-apply" not in plain["argv"], plain["argv"]
    record["3 the holder's launch line loads the adapter, unapplied"] = "passed"

    result["runtimeAdapters"] = holder["adapters"]
    [reported] = holder["adapters"]
    assert reported["name"] == ADAPTER and reported["loaded"] is True, reported
    assert reported["engineId"] == 0, reported
    assert not plain.get("adapters"), plain.get("adapters")
    record["4 the agent reports the adapter loaded, with the engine's id"] = "passed"

    found: dict[str, Any] = {}
    result["answers"] = found
    async with httpx.AsyncClient(timeout=300, trust_env=False) as client:
        listed = (await client.get(engines.url(HOLDER) + "/lora-adapters")).json()
        found["loraAdapters"] = listed
        # The scale it lists is recorded, not asserted: the driver sends `lora` on every
        # request, so what a request without it gets is the engine's default, not ours.
        assert [a["id"] for a in listed] == [0], listed
        plain_base = await completion(client, engines.url(PLAIN))
        holder_unset = await completion(client, engines.url(HOLDER))
        holder_empty = await completion(client, engines.url(HOLDER), lora=[])
        holder_off = await completion(
            client, engines.url(HOLDER), lora=[{"id": 0, "scale": 0.0}]
        )
        holder_on = await completion(
            client, engines.url(HOLDER), lora=[{"id": 0, "scale": 1.0}]
        )
        found["engine"] = {
            "plainBase": plain_base,
            "holderNoLoraField": holder_unset,
            "holderLoraEmpty": holder_empty,
            "holderLoraScale0": holder_off,
            "holderLoraScale1": holder_on,
        }
        found["engine"]["noLoraFieldIsBase"] = holder_unset == plain_base
        found["engine"]["emptyLoraIsBase"] = holder_empty == plain_base
        assert holder_off == plain_base, found["engine"]
        assert holder_on != plain_base, (
            f"the adapter changed nothing: {found['engine']}"
        )
        record["5 the managed build applies the adapter per request, and only then"] = (
            "passed"
        )

        agent, agent_url = start_agent({})
        drivers: dict[str, tuple[subprocess.Popen[bytes], str]] = {}
        gateway_process: subprocess.Popen[bytes] | None = None
        try:
            # The runtimes as the agent composes them, with the URL each driver resolves.
            for name, view in views.items():
                agent.RequestHandlerClass.runtimes[name] = {  # type: ignore[attr-defined]
                    **view,
                    "url": engines.url(name),
                }
            for spec in engines.specs:
                document = driver_document(spec.name, spec)
                result.setdefault("driverConfig", {})[spec.name] = document
                drivers[spec.name] = start_driver(
                    engines.root / "drivers" / spec.name, document, agent_url
                )
            agent.RequestHandlerClass.components = [  # type: ignore[attr-defined]
                {
                    "name": f"{name}-driver",
                    "kind": "inference-driver",
                    "url": url + "/",
                    "status": "running",
                }
                for name, (_, url) in drivers.items()
            ]
            holder_info = await wait_info(client, *drivers[HOLDER])
            plain_info = await wait_info(client, *drivers[PLAIN])
            holder_ids = sorted(m["id"] for m in holder_info["models"])
            plain_ids = sorted(m["id"] for m in plain_info["models"])
            found["driverModels"] = {HOLDER: holder_ids, PLAIN: plain_ids}
            assert holder_ids == [ALIAS, f"{ALIAS}:{ADAPTER}"], holder_ids
            assert plain_ids == [ALIAS], plain_ids
            holder_url, plain_url = drivers[HOLDER][1], drivers[PLAIN][1]
            via_holder = await generate(client, holder_url, ALIAS)
            via_plain = await generate(client, plain_url, ALIAS)
            via_adapter = await generate(client, holder_url, f"{ALIAS}:{ADAPTER}")
            refused = await client.post(
                plain_url + "/v1/generate",
                json={
                    "model": f"{ALIAS}:{ADAPTER}",
                    "messages": [{"role": "user", "content": PROMPT}],
                    "maxTokens": TOKENS,
                },
            )
            found["driver"] = {
                "holderBase": via_holder,
                "plainBase": via_plain,
                "holderAdapter": via_adapter,
                "plainAskedForAdapter": refused.status_code,
            }
            assert via_holder == via_plain, found["driver"]
            assert via_adapter != via_holder, (
                f"the adapter changed nothing: {found['driver']}"
            )
            assert refused.status_code == 404, refused.text
            record[
                "6 each driver lists what its engine holds and applies only that"
            ] = "passed"

            gateway_process, gateway = start_gateway(
                engines.root / "gateway", agent_url
            )
            wanted = f"{ALIAS}:{ADAPTER}"
            listing: dict[str, Any] = {}
            deadline = time.perf_counter() + 90
            while time.perf_counter() < deadline:
                assert gateway_process.poll() is None, "the gateway exited"
                try:
                    models = (await client.get(gateway + "/v1/models")).json().get(
                        "data"
                    ) or []
                    listing = {
                        m["id"]: m for m in models if m.get("id") in (ALIAS, wanted)
                    }
                    base_drivers = (listing.get(ALIAS) or {}).get("x_eugene_plexus", {})
                    if (
                        wanted in listing
                        and len(base_drivers.get("drivers") or []) == 2
                    ):
                        break
                except (httpx.HTTPError, ValueError):
                    pass
                await asyncio.sleep(0.5)
            found["gatewayListing"] = listing
            assert wanted in listing, (
                f"the gateway never listed {wanted}: {sorted(listing)}"
            )
            info = listing[wanted]["x_eugene_plexus"]
            assert info.get("adapter") == ADAPTER and info.get("base_model") == ALIAS, (
                info
            )
            assert info.get("drivers") == [f"{HOLDER}-driver"], info.get("drivers")
            base_info = listing[ALIAS]["x_eugene_plexus"]
            assert sorted(base_info.get("drivers") or []) == [
                f"{HOLDER}-driver",
                f"{PLAIN}-driver",
            ], base_info
            record["7 the gateway lists the adapter, served by its holder alone"] = (
                "passed"
            )

            plain_before = await prompt_tokens(client, engines.url(PLAIN))
            holder_before = await prompt_tokens(client, engines.url(HOLDER))
            adapter_answers = [
                content(await chat(client, gateway, wanted)) for _ in range(6)
            ]
            plain_after = await prompt_tokens(client, engines.url(PLAIN))
            holder_after = await prompt_tokens(client, engines.url(HOLDER))
            base_answers = [
                content(await chat(client, gateway, ALIAS)) for _ in range(6)
            ]
            found["gateway"] = {
                "adapterAnswers": adapter_answers,
                "baseAnswers": base_answers,
                "plainPromptTokensDuringAdapterRequests": plain_after - plain_before,
                "holderPromptTokensDuringAdapterRequests": holder_after - holder_before,
                "basePromptTokens": {
                    HOLDER: await prompt_tokens(client, engines.url(HOLDER))
                    - holder_after,
                    PLAIN: await prompt_tokens(client, engines.url(PLAIN))
                    - plain_after,
                },
            }
            assert plain_after == plain_before, (
                f"an adapter request reached the runtime without it: {found['gateway']}"
            )
            assert holder_after > holder_before, found["gateway"]
            assert len(set(adapter_answers)) == 1, adapter_answers
            assert len(set(base_answers)) == 1, base_answers
            assert adapter_answers[0] != base_answers[0], found["gateway"]
            # The same answers the drivers gave, whichever runtime the gateway chose.
            assert base_answers[0] == via_plain, (base_answers[0], via_plain)
            assert adapter_answers[0] == via_adapter, (adapter_answers[0], via_adapter)
            record[
                "8 adapter requests reach the holder; base requests get the base"
            ] = "passed"

            missing = await chat(client, gateway, f"{ALIAS}:nope")
            found["unheldAdapter"] = {
                "status": missing.status_code,
                "body": missing.text[:600],
            }
            assert missing.status_code == 404, missing.text
            assert "No runtime of tiny holds the adapter nope" in missing.text, (
                missing.text
            )
            assert HOLDER in missing.text and PLAIN in missing.text, missing.text
            record["9 an adapter nothing holds is a 404 naming the base's runtimes"] = (
                "passed"
            )
        finally:
            if gateway_process is not None:
                stop(gateway_process)
            for process, _ in drivers.values():
                stop(process)
            agent.shutdown()


async def main(args: argparse.Namespace) -> None:
    clean_environment()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            logging.FileHandler(root / "agent.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    result: dict[str, Any] = {
        "fixture": {
            "source": SOURCE,
            "revision": REVISION,
            "licence": LICENCE,
            "base": {"file": BASE_FILE, "sha256": BASE_SHA256},
            "adapter": {"file": LORA_FILE, "sha256": LORA_SHA256},
        },
        "checks": {},
    }
    models = (args.models or root / "models").resolve()
    base = models / "stories" / BASE_FILE
    lora = models / "loras" / LORA_FILE
    engines: Engines | None = None
    try:
        from eugene_plexus_agent._http import aclose_shared

        build = await load("di7-same-answer-acceptance.py").acquire(
            root.parent / (root.name + "-engine")
        )
        result["build"] = {"version": build.version, "variant": build.variant}
        result["checks"]["1 the agent installs the CPU build"] = "passed"
        await download(f"{SOURCE}/{BASE_FILE}", base, BASE_SHA256)
        await download(f"{SOURCE}/{LORA_FILE}", lora, LORA_SHA256)
        model, item = library_reads(models, base, lora)
        result["library"] = {
            "base": model.model_dump(mode="json", exclude_none=True),
            "adapter": item.model_dump(mode="json", exclude_none=True),
        }
        result["checks"]["2 the Library pairs the adapter with its base"] = "passed"
        engines = Engines(root, build, base, lora)
        await checks(engines, result)
        result["passed"] = True
    except BaseException as exc:
        result["passed"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if engines is not None:
            await engines.supervisor.stop_all()
        await aclose_shared()
        (root / "result.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        if args.models is None:
            for kept in (base, lora):
                if kept.exists():
                    kept.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=None)
    asyncio.run(main(parser.parse_args()))
