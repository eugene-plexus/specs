"""Row 67a-1: a local image model on stable-diffusion.cpp, CPU only, end to end below the gateway.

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
 6. nothing was written in the model's folder, and a stop stops the engine.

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
import time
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
    finally:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()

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
