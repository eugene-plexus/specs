"""Row 67a: a local image model on stable-diffusion.cpp, CPU only, from the engine to the gateway.

The agent's own adapter and installer acquire stable-diffusion.cpp's CPU build for this OS
from upstream's releases; the Library's own scanner reads a small real image model
(sd-turbo, Q4_0, 1.8 GB); the agent's own `RuntimeSupervisor` launches `sd-server` with the
adapter's argv on an OS-assigned loopback port that is never 8079-8083 or 8279-8283; a real
inference-driver, configured with the agent's own companion settings, makes a picture. No
graphics card is probed or used. Every `EUGENE_PLEXUS_*`, `SD_*` and `GGML_*` variable is
cleared first, and all state is in the output folder. Do not run it against a live install.

Checks:
 1. the agent plans and installs the CPU build of stable-diffusion.cpp for this OS, by the
    generic adapter hook, and the installed build has `sd-server`;
 2. the Library reads the model file as an image model (task `image_generation`, a whole
    checkpoint whose VAE and text encoder are bundled), with nothing missing;
 3. the launch line names the model with `-m`, reads every file before the port opens
    (`--eager-load`), gives its first `--model-dir` an empty folder of the runtime's own and then
    the Library folder (67a-4), and never `--autodl`;
 4. (67a-4) the runtime is `ready` only after its warm-up picture: the agent says `loading` while
    sd-server's status route already answers, its log says the warm-up was done before the agent
    says `ready`, and no output file was written;
 5. the driver lists the model with the `image` surface alone, makes a 512x512 PNG through
    `/v1/image`, and refuses a prompt that carries `<sd_cpp_extra_args>` before sending it;
 6. nothing was written in the model's folder, and a stop stops the engine;
 7. (67a-3) a real gateway, over the driver and a stand-in agent that names it, lists the
    model with the engine's own settings (`x_eugene_plexus.image_local`: defaults, samplers,
    schedulers) and as streaming, since no LoRA stack is set;
 8. POST /v1/images/generations with `x_eugene_plexus.image.seed` gives a 512x512 PNG; the
    same seed is asked twice, and whether the bytes match is recorded (`sameSeedSameBytes`),
    not asserted; a top-level `seed` is refused, naming the extension;
 9. a stream that asks for progress hears `x_eugene_plexus.progress` events from sd-server's
    job before its finished PNG;
10. /v1/images/edits with the first picture as its reference gives a 512x512 PNG (sd-turbo
    edits from an init image), and a prompt carrying `<sd_cpp_extra_args>` is still refused
    through the gateway;
11. (67a-4) a per-request LoRA, by its absolute path in the Library folder, gives a 512x512 PNG
    through the gateway: sd-server reads it because the Library folder is one of its roots;
12. (67a-4) a LoRA outside every Library folder, even one the Library lists, is refused by the
    driver before sd-server is asked (the driver's words, not sd-server's "read denied");
13. (library#28) the profile sets no LoRA apply mode, so the launch line carries
    `--lora-apply-mode` as the build names applying at runtime (`at_runtime`, or `forward` from
    master-1217) and the engine's log says it applied the LoRA at runtime
    ("apply lora at runtime" in master-1206, "LoRA apply mode: forward" in master-1233).

The LoRA is pbarbarant/sd-sonio `pytorch_lora_weights_healthy.safetensors` (MIT, 3.4 MB, made
for stabilityai/sd-turbo), pinned by revision and sha256. The stand-in agent answers the
gateway's Library lookups for it.

`--models` keeps the model file between runs (CI caches it); without it the file is deleted
at the end. The evidence is `result.json` in the output folder.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import importlib.util
import json
import logging
import os
import platform
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

HERE = Path(__file__).resolve().parent
MODEL_URL = "https://huggingface.co/samoudi/sd-turbo-gguf/resolve/main/sd_turbo_q4_0.gguf"
MODEL_SHA256 = "d069ef2b2d3d5c2465662d706c242a1016db56163c109bd7e3008a94cdd00359"
NEVER = set(range(8079, 8084)) | set(range(8279, 8284))
RUNTIME = "r67a-sd-turbo"
ALIAS = "sd-turbo"
#: Row 67a-4: a LoRA made for sd-turbo, small, MIT (base_model stabilityai/sd-turbo).
LORA_URL = (
    "https://huggingface.co/pbarbarant/sd-sonio/resolve/"
    "5aa3d8f61d35c542620ad1b607c0ba4076ce723e/pytorch_lora_weights_healthy.safetensors"
)
LORA_SHA256 = "afe7217dc2df11bf97e41e08d05a575df877fbd20da398e50f54797426eabfcc"
LORA_NAME = "sd-sonio-healthy.safetensors"


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def clean_environment(root: Path) -> None:
    """No install's settings reach the agent, the engine or the driver."""
    for key in list(os.environ):
        if key.upper().startswith(("EUGENE_PLEXUS_", "SD_", "GGML_")):
            del os.environ[key]
    # The managed builds and the runtime's own model folder, inside the output.
    os.environ["EUGENE_PLEXUS_AGENT_ENGINE_ROOT"] = str(root / "engines")


def free_port() -> int:
    port = load("s8-ui-acceptance.py").free_port()
    assert port not in NEVER, port
    return port


async def download(url: str, target: Path, sha256: str) -> None:
    if target.exists() and _digest(target) == sha256:
        return
    part = target.with_suffix(".download")
    async with httpx.AsyncClient(follow_redirects=True, timeout=1800) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            with part.open("wb") as out:
                async for chunk in response.aiter_bytes(1 << 20):
                    out.write(chunk)
    got = _digest(part)
    assert got == sha256, f"{url} has sha256 {got}, not {sha256}"
    part.replace(target)


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


async def acquire(root: Path) -> Any:
    """Check 1: the CPU build, chosen and installed by the agent's own code."""
    from eugene_plexus_agent._generated.models import (
        Accelerator,
        Arch,
        EngineKind,
        HostAccelerator,
        Os,
    )
    from eugene_plexus_agent.engines.acquisition import (
        EngineInstaller,
        ManagedStore,
        Unavailable,
    )
    from eugene_plexus_agent.engines.sd_cpp import SdCppAdapter

    # Explicit CPU selection: no graphics card is probed or used.
    host = HostAccelerator(
        os=Os(platform.system().lower()), arch=Arch.x64, accelerator=Accelerator.none
    )
    adapter = SdCppAdapter()
    plan = await asyncio.to_thread(adapter.plan_latest, host)
    assert not isinstance(plan, Unavailable), f"no CPU build of stable-diffusion.cpp: {plan}"
    assert "vulkan" not in plan.variant and "cuda" not in plan.variant, plan.variant
    store = ManagedStore(root / "engines", EngineKind.sd_cpp)
    installer = EngineInstaller(store, EngineKind.sd_cpp)
    try:
        installer.start(plan)
        while installer.running:
            await asyncio.sleep(0.2)
        state = installer.snapshot()
        assert state and state.state.value == "done", f"install failed: {state}"
        build = store.current()
        assert build, "installed without a binary"
        assert build.binary.stem == "sd-server", build.binary
        return build
    finally:
        await installer.aclose()


def library_reads(model: Path) -> dict[str, Any]:
    """Check 2: the Library's own scanner on the model's folder."""
    from eugene_plexus_library.scanner import Scanner

    found = [m for m in Scanner().scan([model.parent]).models if Path(m.path).name == model.name]
    assert len(found) == 1, f"the scan found {[m.path for m in found]}"
    entry = found[0]
    task = entry.task.value if entry.task else None
    assert task == "image_generation", f"task is {task!r}"
    assert entry.image is not None, "no image detail"
    assert entry.image.layout.value == "checkpoint", entry.image.layout
    assert not entry.image.missing, f"missing {entry.image.missing}"
    return entry.model_dump(mode="json", exclude_none=True)


def tree(folder: Path) -> list[tuple[str, int]]:
    """Every file under `folder`, with its size: what "nothing written" compares."""
    return sorted(
        (str(p.relative_to(folder)), p.stat().st_size) for p in folder.rglob("*") if p.is_file()
    )


class Run:
    def __init__(
        self,
        root: Path,
        build: Any,
        model: Path,
        result: dict[str, Any],
        library: Path,
        lora: Path,
        outside: Path,
    ) -> None:
        from eugene_plexus_agent import companions
        from eugene_plexus_agent.runtimes import RuntimeSupervisor

        self.root = root
        self.model = model
        self.result = result
        self.library = library
        self.lora = lora
        self.outside = outside
        # The agent's own wiring (app.py), with the one Library folder this node opens as is.
        companions.set_local_path_resolver(None)
        companions.set_library_folders(lambda: [str(library)])
        self.config: dict[str, Any] = {
            "engineBinaryRoots": [str(build.binary.parent)],
            "allowUnrestrictedEngineLaunch": True,
        }
        self.supervisor = RuntimeSupervisor(get_config=self.config.get)
        self.port = free_port()
        self.binary = build.binary
        self.build_tag = str(build.version)
        self.specs: list[Any] = []
        self.base = f"http://127.0.0.1:{self.port}"

    def spec(self) -> Any:
        from eugene_plexus_agent._generated.models import RuntimeSpec

        return RuntimeSpec(
            name=RUNTIME,
            engine="sd_cpp",
            modelPath=str(self.model),
            modelAlias=ALIAS,
            binary=str(self.binary),
            host="127.0.0.1",
            port=self.port,
            autoDriver=False,
            # sd-turbo makes a picture in one step without guidance.
            flags={"steps": 1, "cfgScale": 1.0, "threads": max(2, (os.cpu_count() or 2))},
        )

    async def start(self) -> dict[str, Any]:
        """Start it and wait for `ready`, watching the agent and sd-server side by side
        (67a-4): `loadingWhilePortAnswered` is the agent saying `loading` while sd-server's
        status route already answers 200; `warmUpLoggedBeforeReady` is the agent's log
        holding the warm-up's end when the agent first says `ready`."""
        spec = self.spec()
        self.specs[:] = [spec]
        self.supervisor.add_and_start(spec)
        await self.supervisor.start_readiness_loop(lambda: list(self.specs))
        deadline = time.perf_counter() + 600
        seen: list[str] = []
        answered_while_loading = False
        async with httpx.AsyncClient(timeout=2, trust_env=False) as probe:
            while time.perf_counter() < deadline:
                runtime = self.supervisor.compose(spec)
                status = runtime.status.value
                if not seen or seen[-1] != status:
                    seen.append(status)
                assert status not in ("crashed", "exited"), runtime.lastError
                if status == "ready":
                    log = (self.root / "agent.log").read_text(encoding="utf-8", errors="replace")
                    out = runtime.model_dump(mode="json")
                    out["statuses"] = seen
                    out["loadingWhilePortAnswered"] = answered_while_loading
                    out["warmUpLoggedBeforeReady"] = "warm-up done in" in log
                    return out
                if status == "loading" and not answered_while_loading:
                    try:
                        answer = await probe.get(self.base + "/sdcpp/v1/models/status")
                        answered_while_loading = answer.status_code == 200
                    except httpx.HTTPError:
                        pass
                await asyncio.sleep(0.1)
        raise AssertionError(f"not ready: {self.supervisor.compose(spec).model_dump(mode='json')}")


def driver_document(adapter_overrides: dict[str, Any], base: str) -> dict[str, Any]:
    return {
        "provider": "openai_compat_custom",
        "baseUrl": base,
        "modelId": ALIAS,
        **{k: v for k, v in adapter_overrides.items() if v is not None},
    }


def start_driver(directory: Path, document: dict[str, Any]) -> tuple[subprocess.Popen[bytes], str]:
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / "driver.yaml"
    config.write_text(json.dumps(document), encoding="utf-8")
    port = free_port()
    code = (
        "import sys, uvicorn\n"
        "from pathlib import Path\n"
        "from eugene_plexus_inference_driver.app import create_app\n"
        "from eugene_plexus_inference_driver.settings import Settings\n"
        "app = create_app(settings=Settings(config_file=Path(sys.argv[1])))\n"
        "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), log_level='warning')\n"
    )
    log = (directory / "driver.log").open("wb")
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(config), str(port)], stdout=log, stderr=subprocess.STDOUT
    )
    return process, f"http://127.0.0.1:{port}"


class StandInAgent(BaseHTTPRequestHandler):
    """Row 67a-3: the gateway's agent, naming the one driver; nothing else of an agent."""

    driver_url = ""
    #: Row 67a-4: the Library items a lookup by path finds, by path.
    library_items: dict[str, dict[str, Any]] = {}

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
            component = {
                "name": "r67a-driver",
                "kind": "inference-driver",
                "url": self.driver_url + "/",
                "status": "running",
            }
            return self._json({"components": [component]})
        if path == "/v1/runtimes":
            return self._json({"runtimes": []})
        if path == "/v1/node":
            return self._json({"name": "r67a-node", "enrolled": False})
        if path == "/api/proxy/library/v1/models":
            # Row 67a-4: the gateway's live lookup of a request's LoRA, by path.
            query = parse_qs(urlsplit(self.path).query)
            wanted = (query.get("path") or [""])[0]
            item = self.library_items.get(wanted)
            return self._json({"models": [item] if item else []})
        return self._json({"detail": "not here"}, status=404)


def start_agent(
    driver_url: str, library_items: dict[str, dict[str, Any]]
) -> tuple[ThreadingHTTPServer, str]:
    handler = type(
        "Agent", (StandInAgent,), {"driver_url": driver_url, "library_items": library_items}
    )
    server = ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def start_gateway(directory: Path, agent_url: str) -> tuple[subprocess.Popen[bytes], str]:
    """A real gateway with no trust bundle (it verifies nothing), over the stand-in agent."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "gateway.yaml").write_text("routingRefreshSeconds: 2\n", encoding="utf-8")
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


def picture(answer: httpx.Response) -> bytes:
    """The one PNG an image door answered, checked as 512x512."""
    assert answer.status_code == 200, answer.text
    data = base64.b64decode(answer.json()["data"][0]["b64_json"])
    size = png_size(data)
    assert size == (512, 512), size
    return data


async def gateway_checks(run: Run, driver: str) -> None:
    """Checks 7 to 10 (row 67a-3): the image doors through a real gateway."""
    record = run.result["checks"]
    found: dict[str, Any] = {}
    run.result["gateway"] = found
    items = {
        str(path): {"id": f"{index:016x}", "kind": "lora", "path": str(path), "name": path.stem}
        for index, path in enumerate((run.lora, run.outside), start=1)
    }
    agent, agent_url = start_agent(driver, items)
    process, gateway = start_gateway(run.root / "gateway", agent_url)
    try:
        async with httpx.AsyncClient(timeout=900, trust_env=False) as client:
            listed: dict[str, Any] | None = None
            deadline = time.perf_counter() + 90
            while time.perf_counter() < deadline and listed is None:
                assert process.poll() is None, "the gateway exited"
                try:
                    models = (await client.get(gateway + "/v1/models")).json().get("data") or []
                    listed = next((m for m in models if m.get("id") == ALIAS), None)
                except (httpx.HTTPError, ValueError):
                    pass
                if listed is None:
                    await asyncio.sleep(0.5)
            assert listed is not None, "the gateway never listed the model"
            info = listed["x_eugene_plexus"]
            local = info.get("image_local")
            found["imageLocal"] = local
            assert info.get("surfaces") == ["image"], info.get("surfaces")
            assert isinstance(local, dict), f"no image_local: {info}"
            assert local.get("samplers") and local.get("schedulers"), local
            assert info.get("image_streaming") is True, "no LoRA stack, so it streams"
            record["7 the gateway lists the engine's own settings"] = "passed"

            door = gateway + "/v1/images/generations"
            ask = {"model": ALIAS, "prompt": "a red apple on a wooden table", "size": "512x512"}
            seeded = {**ask, "x_eugene_plexus": {"image": {"seed": 42, "steps": 1, "cfg": 1.0}}}
            started = time.perf_counter()
            first = picture(await client.post(door, json=seeded))
            found["seededSeconds"] = round(time.perf_counter() - started, 1)
            second = picture(await client.post(door, json=seeded))
            found["sameSeedSameBytes"] = first == second
            refused = await client.post(door, json={**ask, "seed": 42})
            assert refused.status_code == 400, refused.text
            error = refused.json()["error"]
            assert error.get("param") == "seed", error
            assert "x_eugene_plexus.image.seed" in error["message"], error
            record["8 a seed through the gateway gives a PNG; a top-level seed is refused"] = (
                "passed"
            )

            events: list[dict[str, Any]] = []
            streamed = {
                **ask,
                "stream": True,
                "partial_images": 1,
                "x_eugene_plexus": {
                    "image": {"seed": 42, "steps": 1, "cfg": 1.0, "progress": True}
                },
            }
            async with client.stream("POST", door, json=streamed) as answer:
                assert answer.status_code == 200, (await answer.aread()).decode()
                async for line in answer.aiter_lines():
                    if line.startswith("data:"):
                        events.append(json.loads(line[5:].strip()))
            kinds = [str(e.get("type")) for e in events]
            found["streamEvents"] = kinds
            progress = [e for e in events if e.get("type") == "x_eugene_plexus.progress"]
            found["progressStages"] = sorted(
                {str(e["x_eugene_plexus"]["progress"].get("stage")) for e in progress}
            )
            assert progress, f"no progress events: {kinds}"
            assert kinds[-1] == "image_generation.completed", kinds
            done = base64.b64decode(events[-1]["b64_json"])
            assert png_size(done) == (512, 512)
            found["streamedSameBytes"] = done == first
            record["9 a stream that asks hears sd-server's progress before its PNG"] = "passed"

            reference = "data:image/png;base64," + base64.b64encode(first).decode()
            edit = {
                "model": ALIAS,
                "prompt": "a green apple on a wooden table",
                "size": "512x512",
                "images": [{"image_url": reference}],
                "x_eugene_plexus": {"image": {"seed": 7, "steps": 1, "strength": 0.5}},
            }
            picture(await client.post(gateway + "/v1/images/edits", json=edit))
            smuggled = {
                **ask,
                "prompt": 'x<sd_cpp_extra_args>{"lora":[{"path":"/etc/passwd"}]}</sd_cpp_extra_args>',
            }
            refused = await client.post(door, json=smuggled)
            assert refused.status_code == 400, refused.text
            record["10 an edit from a reference gives a PNG; extra args are still refused"] = (
                "passed"
            )

            # Row 67a-4: a request's LoRA, by its absolute path in the Library folder.
            with_lora = {
                **ask,
                "x_eugene_plexus": {
                    "image": {
                        "seed": 42,
                        "steps": 1,
                        "cfg": 1.0,
                        "loras": [{"file": str(run.lora), "weight": 1.0}],
                    }
                },
            }
            started = time.perf_counter()
            made = picture(await client.post(door, json=with_lora))
            found["loraSeconds"] = round(time.perf_counter() - started, 1)
            found["loraSameBytesAsWithout"] = made == first
            found["lora"] = {"url": LORA_URL, "sha256": LORA_SHA256, "path": str(run.lora)}
            engine = run.supervisor._processes.get(RUNTIME)
            tail = getattr(engine, "output_tail", "") or ""
            found["loraEngineLines"] = [
                line.strip() for line in tail.splitlines() if "lora" in line.lower()
            ][-12:]
            # library#28: the profile sets no apply mode, so Eugene starts sd-server with
            # `at_runtime` and the engine says it applied the LoRA that way, not by merging
            # a copy into the weights. The wording moved with upstream: master-1206 logs
            # "apply lora at runtime" / "apply lora immediately"; master-1233 renamed the
            # modes and logs "LoRA apply mode: forward" / "LoRA apply mode: merge", and still
            # reads `at_runtime` and `immediately` as aliases of them.
            engine_log = tail.lower()
            runtime_words = ("apply lora at runtime", "lora apply mode: forward")
            merge_words = ("apply lora immediately", "lora apply mode: merge")
            assert any(w in engine_log for w in runtime_words), found["loraEngineLines"]
            assert not any(w in engine_log for w in merge_words), found["loraEngineLines"]
            record["11 a request's LoRA in the Library folder gives a PNG through the gateway"] = (
                "passed"
            )
            record["13 an unset LoRA apply mode is at runtime"] = "passed"

            outside = {
                **with_lora,
                "x_eugene_plexus": {
                    "image": {
                        "seed": 42,
                        "steps": 1,
                        "loras": [{"file": str(run.outside), "weight": 1.0}],
                    }
                },
            }
            refused = await client.post(door, json=outside)
            found["outsideRefusal"] = refused.text[:400]
            assert refused.status_code == 400, refused.text
            assert "not in a Library folder" in refused.text, refused.text
            assert "read denied" not in refused.text, refused.text
            record["12 a LoRA outside the Library is refused before sd-server is asked"] = "passed"
    finally:
        stop(process)
        agent.shutdown()


async def checks(run: Run) -> None:
    from eugene_plexus_agent import companions

    record = run.result["checks"]
    before = tree(run.library)
    output = run.binary.parent / "output"
    output_before = output.exists()
    runtime = await run.start()
    argv = runtime.get("argv") or []
    run.result["argv"] = argv
    assert "-m" in argv and argv[argv.index("-m") + 1] == str(run.model), argv
    assert "--eager-load" in argv, argv
    assert "--autodl" not in argv, argv
    assert "--lora-model-dir" not in argv, argv
    assert argv.count("--lora-apply-mode") == 1, argv
    # The build's own name for it: `forward` from master-1217 (upstream bdf4642 renamed the
    # modes there), `at_runtime` before. The runtime names the binary by path, so the agent
    # reads the build from the folder Eugene installed it in.
    number = int(run.build_tag.split("-")[1])
    expected = "forward" if number >= 1217 else "at_runtime"
    assert argv[argv.index("--lora-apply-mode") + 1] == expected, (run.build_tag, argv)
    roots = [argv[i + 1] for i, word in enumerate(argv) if word == "--model-dir"]
    own = Path(roots[0])
    assert own.resolve() != run.model.parent.resolve(), "--model-dir is the model's folder"
    assert own.resolve().is_relative_to((run.root / "engines").resolve()), own
    assert not any(own.iterdir()), f"the runtime's own model root is not empty: {own}"
    assert roots[1:] == [str(run.library)], roots
    record["3 the launch line"] = "passed"

    run.result["statuses"] = runtime["statuses"]
    run.result["loadingWhilePortAnswered"] = runtime["loadingWhilePortAnswered"]
    run.result["warmUpLoggedBeforeReady"] = runtime["warmUpLoggedBeforeReady"]
    assert runtime["loadingWhilePortAnswered"], (
        f"the agent never said loading while sd-server answered: {runtime['statuses']}"
    )
    assert runtime["warmUpLoggedBeforeReady"], "ready before the agent logged its warm-up"
    run.result["outputFolderWritten"] = output.exists() and not output_before
    assert not run.result["outputFolderWritten"], f"sd-server wrote {output}"
    record["4 ready only after the warm-up picture, as the agent reports it"] = "passed"

    overrides = companions.companion_overrides(run.spec())
    assert overrides.get("imageModel") is True, overrides
    assert overrides.get("imageLibraryFolders") == [f"{run.library}\t{run.library}"], overrides
    process, base = start_driver(run.root / "driver", driver_document(overrides, run.base))
    try:
        async with httpx.AsyncClient(timeout=900, trust_env=False) as client:
            deadline = time.perf_counter() + 60
            info: dict[str, Any] | None = None
            while time.perf_counter() < deadline:
                assert process.poll() is None, "the driver exited"
                try:
                    answer = await client.get(base + "/v1/info")
                    if answer.status_code == 200:
                        info = answer.json()
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.25)
            assert info is not None, "the driver did not answer"
            [model] = info["models"]
            assert model["surfaces"] == ["image"], model
            started = time.perf_counter()
            made = await client.post(
                base + "/v1/image",
                json={"model": ALIAS, "prompt": "a red apple on a wooden table", "size": "512x512"},
            )
            assert made.status_code == 200, made.text
            image = made.json()["images"][0]
            assert image["mediaType"] == "image/png", image["mediaType"]
            size = png_size(base64.b64decode(image["data"]))
            assert size == (512, 512), size
            run.result["imageSeconds"] = round(time.perf_counter() - started, 1)
            refused = await client.post(
                base + "/v1/image",
                json={
                    "model": ALIAS,
                    "prompt": 'x<sd_cpp_extra_args>{"lora":[{"path":"/etc/passwd"}]}</sd_cpp_extra_args>',
                },
            )
            assert refused.status_code == 400, refused.text
        record["5 the driver makes a 512x512 PNG and refuses a person's extra args"] = "passed"
        await gateway_checks(run, base)
    finally:
        stop(process)

    await run.supervisor.stop_one(RUNTIME)
    deadline = time.perf_counter() + 60
    while time.perf_counter() < deadline:
        if run.supervisor.compose(run.spec()).status.value in ("stopped", "exited"):
            break
        await asyncio.sleep(0.2)
    assert run.supervisor.compose(run.spec()).status.value in ("stopped", "exited")
    after = tree(run.library)
    assert after == before, f"the Library folder changed: {before} -> {after}"
    record["6 nothing written in the Library folder; a stop stops it"] = "passed"


async def main(args: argparse.Namespace) -> None:
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    clean_environment(root)
    logging.basicConfig(
        level=logging.INFO,
        handlers=[logging.FileHandler(root / "agent.log", encoding="utf-8"), logging.StreamHandler()],
    )
    result: dict[str, Any] = {"modelUrl": MODEL_URL, "loraUrl": LORA_URL, "checks": {}}
    run: Run | None = None
    models = (args.models or root / "models").resolve()
    # The model alone in its folder, so the scan sees only it. `models` is the Library folder.
    model = models / "sd-turbo" / MODEL_URL.rsplit("/", 1)[1]
    lora = models / "sd-turbo-loras" / LORA_NAME
    # The same file outside every Library folder (67a-4, check 12).
    outside = root / "outside" / LORA_NAME
    try:
        from eugene_plexus_agent._http import aclose_shared

        build = await acquire(root)
        result["build"] = {"version": build.version, "variant": build.variant}
        result["checks"]["1 the agent installs the CPU build"] = "passed"
        model.parent.mkdir(parents=True, exist_ok=True)
        await download(MODEL_URL, model, MODEL_SHA256)
        lora.parent.mkdir(parents=True, exist_ok=True)
        await download(LORA_URL, lora, LORA_SHA256)
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_bytes(lora.read_bytes())
        result["library"] = library_reads(model)
        result["checks"]["2 the Library reads an image model"] = "passed"
        run = Run(root, build, model, result, models, lora, outside)
        await checks(run)
        result["passed"] = True
    except BaseException as exc:
        result["passed"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if run is not None:
            await run.supervisor.stop_all()
        await aclose_shared()
        (root / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        if args.models is None:
            for kept in (model, lora):
                if kept.exists():
                    kept.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=None)
    asyncio.run(main(parser.parse_args()))
