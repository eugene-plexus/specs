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
 3. the launch line names the model with `-m`, loads every weight before the port opens
    (`--eager-load`), and gives `--model-dir` an empty folder of the runtime's own, never the
    model's folder; `--autodl` is never on it;
 4. the runtime is `ready` only once `sd-server` answers its readiness route;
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
    through the gateway.

A per-request LoRA is not run here: it needs a LoRA made for the model and a Library to
name it; the gateway's and driver's unit tests cover its resolution and refusals.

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

import httpx

HERE = Path(__file__).resolve().parent
MODEL_URL = "https://huggingface.co/samoudi/sd-turbo-gguf/resolve/main/sd_turbo_q4_0.gguf"
MODEL_SHA256 = "d069ef2b2d3d5c2465662d706c242a1016db56163c109bd7e3008a94cdd00359"
NEVER = set(range(8079, 8084)) | set(range(8279, 8284))
RUNTIME = "r67a-sd-turbo"
ALIAS = "sd-turbo"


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


class Run:
    def __init__(self, root: Path, build: Any, model: Path, result: dict[str, Any]) -> None:
        from eugene_plexus_agent.runtimes import RuntimeSupervisor

        self.root = root
        self.model = model
        self.result = result
        self.config: dict[str, Any] = {
            "engineBinaryRoots": [str(build.binary.parent)],
            "allowUnrestrictedEngineLaunch": True,
        }
        self.supervisor = RuntimeSupervisor(get_config=self.config.get)
        self.port = free_port()
        self.binary = build.binary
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
        spec = self.spec()
        self.specs[:] = [spec]
        self.supervisor.add_and_start(spec)
        await self.supervisor.start_readiness_loop(lambda: list(self.specs))
        deadline = time.perf_counter() + 600
        seen: list[str] = []
        while time.perf_counter() < deadline:
            runtime = self.supervisor.compose(spec)
            status = runtime.status.value
            if not seen or seen[-1] != status:
                seen.append(status)
            assert status not in ("crashed", "exited"), runtime.lastError
            if status == "ready":
                out = runtime.model_dump(mode="json")
                out["statuses"] = seen
                return out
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
        return self._json({"detail": "not here"}, status=404)


def start_agent(driver_url: str) -> tuple[ThreadingHTTPServer, str]:
    handler = type("Agent", (StandInAgent,), {"driver_url": driver_url})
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
    agent, agent_url = start_agent(driver)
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
    finally:
        stop(process)
        agent.shutdown()


async def checks(run: Run) -> None:
    from eugene_plexus_agent.engines.sd_cpp import SdCppAdapter

    record = run.result["checks"]
    before = sorted(p.name for p in run.model.parent.iterdir())
    runtime = await run.start()
    argv = runtime.get("argv") or []
    run.result["argv"] = argv
    assert "-m" in argv and argv[argv.index("-m") + 1] == str(run.model), argv
    assert "--eager-load" in argv, argv
    assert "--autodl" not in argv, argv
    model_dir = Path(argv[argv.index("--model-dir") + 1])
    assert model_dir.resolve() != run.model.parent.resolve(), "--model-dir is the model's folder"
    assert model_dir.resolve().is_relative_to((run.root / "engines").resolve()), model_dir
    record["3 the launch line"] = "passed"

    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        status = await client.get(run.base + "/sdcpp/v1/models/status")
        assert status.status_code == 200, status.text
    run.result["statuses"] = runtime["statuses"]
    record["4 ready once sd-server answers its readiness route"] = "passed"

    overrides = SdCppAdapter().companion_overrides(run.spec())
    assert overrides.get("imageModel") is True, overrides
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
    after = sorted(p.name for p in run.model.parent.iterdir())
    assert after == before, f"the model's folder changed: {before} -> {after}"
    record["6 nothing written beside the model; a stop stops it"] = "passed"


async def main(args: argparse.Namespace) -> None:
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    clean_environment(root)
    logging.basicConfig(
        level=logging.INFO,
        handlers=[logging.FileHandler(root / "agent.log", encoding="utf-8"), logging.StreamHandler()],
    )
    result: dict[str, Any] = {"modelUrl": MODEL_URL, "checks": {}}
    run: Run | None = None
    models = (args.models or root / "models").resolve()
    # The model alone in its folder, so the scan and the folder check see only it.
    model = models / "sd-turbo" / MODEL_URL.rsplit("/", 1)[1]
    try:
        from eugene_plexus_agent._http import aclose_shared

        build = await acquire(root)
        result["build"] = {"version": build.version, "variant": build.variant}
        result["checks"]["1 the agent installs the CPU build"] = "passed"
        model.parent.mkdir(parents=True, exist_ok=True)
        await download(MODEL_URL, model, MODEL_SHA256)
        result["library"] = library_reads(model)
        result["checks"]["2 the Library reads an image model"] = "passed"
        run = Run(root, build, model, result)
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
        if args.models is None and model.exists():
            model.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=None)
    asyncio.run(main(parser.parse_args()))
