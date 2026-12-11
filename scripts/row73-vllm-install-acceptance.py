"""Row 73: Eugene installs and updates vLLM, as it does llama.cpp.

`docs/design/rows/row-73.md`. A real, isolated agent (OS-picked quiet ports, its
own data and engine folders, no EUGENE_PLEXUS_* from the environment) and the
real uv the agent pins, fetched from GitHub and checked against its pinned
SHA-256. The runner has no GPU, so vLLM itself is a stand-in: a small `vllm`
package served from a package index on loopback (`vllmPackageIndex`, the
expert's own index), in three versions. Its `vllm` program answers what Eugene
reads, and dies at start the way vLLM does when CC names no compiler; 0.0.3
cannot load any model.

Linux:
 1. vLLM is offered as Installed by Eugene; an install with a compiler path
    that is not there is refused, and nothing is fetched.
 2. 0.0.1 installs with real uv into its own Python environment: uv is the
    pinned one, its cache is gone after, and the chosen compiler is the
    setting in effect.
 3. A runtime on Eugene's vLLM starts from that environment, with the
    compiler as CC, and answers.
 4. The checked update to 0.0.2 moves the runtime and keeps 0.0.1 for the
    way back.
 5. An agent stopped mid-install leaves a folder with no record: it is never
    a build, and the next install removes it.
 6. The update to 0.0.3, which cannot load the model: the runtime goes back
    to 0.0.2 and answers, 0.0.2 stays in use, and installing 0.0.3 removed
    0.0.1 (two versions at most).

Windows (and macOS): Eugene does not install vLLM there. The engine list
offers only the container and the person's own vLLM, an install is refused
with what to do instead, and a runtime set to Eugene's vLLM is refused at
start: the install is Linux only, and the container is named instead.

Not run here: a real vLLM on a GPU, and Triton compiling with the chosen
compiler (the orchestrator's run on an RTX 5090).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_logs import quiet_ports  # noqa: E402

GOOD = ("0.0.1", "0.0.2")
BAD = "0.0.3"
ENDED = {"done", "kept", "failed", "cancelled"}

STAND_IN = r'''"""A stand-in for vLLM: answers what Eugene reads, on CPU, in seconds."""
import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

__version__ = "@VERSION@"


def main():
    args = sys.argv[1:]
    if args[:1] != ["serve"]:
        sys.exit("stand-in: only `serve` is known")
    if "--help=all" in args:
        print("--host --port --served-model-name --max-model-len --enable-prompt-tokens-details")
        return
    cc = os.environ.get("CC", "")
    if not (cc and os.path.isfile(cc) and os.access(cc, os.X_OK)):
        # What Triton raises on its first compile when it finds no compiler.
        print("RuntimeError: Failed to find C compiler. Please specify via CC environment variable.", flush=True)
        sys.exit(1)
    if __version__ == "@BAD@":
        print("RuntimeError: CUDA error: no kernel image is available for execution on the device", flush=True)
        sys.exit(1)
    model = args[1]

    def opt(name, default):
        return args[args.index(name) + 1] if name in args else default

    host, port = opt("--host", "127.0.0.1"), int(opt("--port", "8000"))
    served = opt("--served-model-name", model)

    class Handler(BaseHTTPRequestHandler):
        def _json(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path == "/version":
                self._json(200, {"version": __version__})
            elif self.path == "/load":
                self._json(200, {"server_load": 0})
            elif self.path == "/v1/models":
                self._json(200, {"data": [{"id": served, "max_model_len": 2048}]})
            elif self.path == "/stand-in":
                self._json(200, {"version": __version__, "cc": cc, "python": sys.executable})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            text = f"hello from vLLM {__version__}"
            if self.path == "/v1/completions":
                self._json(200, {"id": "c", "object": "text_completion", "model": served,
                                 "choices": [{"index": 0, "text": text, "finish_reason": "stop"}],
                                 "usage": {"prompt_tokens": 1, "completion_tokens": 4, "total_tokens": 5}})
            elif self.path == "/v1/chat/completions":
                self._json(200, {"id": "x", "object": "chat.completion", "model": served,
                                 "choices": [{"index": 0, "finish_reason": "stop",
                                              "message": {"role": "assistant", "content": text}}],
                                 "usage": {"prompt_tokens": 1, "completion_tokens": 4, "total_tokens": 5}})
            else:
                self._json(404, {"error": "not found"})

        def log_message(self, *a):
            pass

    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"stand-in vLLM {__version__}: serving {served} on {host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
'''

PASSED: list[str] = []


def ok(text: str) -> None:
    PASSED.append(text)
    print(f"PASS {text}", flush=True)


def wait(predicate: Any, label: str, seconds: float = 60.0, step: float = 0.5) -> Any:
    deadline = time.perf_counter() + seconds
    last: object = None
    while time.perf_counter() < deadline:
        try:
            result = predicate()
            if result:
                return result
            last = result
        except (httpx.HTTPError, KeyError, ValueError, OSError) as exc:
            last = exc
        time.sleep(step)
    raise AssertionError(f"timed out after {seconds:g} s: {label} (last: {last!r})")


# --- the package index ------------------------------------------------------------


def _record_hash(data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
    return "sha256=" + digest.decode()


def stand_in_wheel(version: str) -> tuple[str, bytes]:
    """A pure-Python wheel named `vllm` whose console script is `vllm`."""
    info = f"vllm-{version}.dist-info"
    files = {
        "vllm/__init__.py": STAND_IN.replace("@VERSION@", version).replace(
            "@BAD@", BAD
        ),
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: vllm\nVersion: {version}\n",
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: row73-acceptance\nRoot-Is-Purelib: true\n"
            "Tag: py3-none-any\n"
        ),
        f"{info}/entry_points.txt": "[console_scripts]\nvllm = vllm:main\n",
    }
    record = [
        f"{name},{_record_hash(body.encode())},{len(body.encode())}"
        for name, body in files.items()
    ]
    record.append(f"{info}/RECORD,,")
    files[f"{info}/RECORD"] = "\n".join(record) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as wheel:
        for name, body in files.items():
            wheel.writestr(name, body)
    return f"vllm-{version}-py3-none-any.whl", buffer.getvalue()


def build_index(root: Path) -> None:
    """A PEP 503 simple index: /simple/vllm/ lists the three wheels."""
    files = root / "files"
    files.mkdir(parents=True)
    links = []
    for version in (*GOOD, BAD):
        name, data = stand_in_wheel(version)
        (files / name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        links.append(f'<a href="../../files/{name}#sha256={digest}">{name}</a><br>')
    project = root / "simple" / "vllm"
    project.mkdir(parents=True)
    (project / "index.html").write_text(
        "<!DOCTYPE html><html><body>\n" + "\n".join(links) + "\n</body></html>\n",
        encoding="utf-8",
        newline="\n",
    )
    (root / "simple" / "index.html").write_text(
        '<!DOCTYPE html><html><body><a href="vllm/">vllm</a></body></html>\n',
        encoding="utf-8",
        newline="\n",
    )


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


# --- the agent --------------------------------------------------------------------


class Agent:
    def __init__(self, directory: Path, port: int, machine_port: int) -> None:
        self.directory = directory
        self.port = port
        self.machine_port = machine_port
        self.process: subprocess.Popen[bytes] | None = None
        self.log = directory / "agent.log"
        self.client = httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60
        )

    def start(self) -> None:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith("EUGENE_PLEXUS_")
        }
        # The agent passes the chosen compiler as CC; none comes from here.
        env.pop("CC", None)
        env.update(
            EUGENE_PLEXUS_AGENT_CONFIG_FILE=str(self.directory / "agent.yaml"),
            EUGENE_PLEXUS_AGENT_BIND_HOST="127.0.0.1",
            EUGENE_PLEXUS_AGENT_BIND_PORT=str(self.port),
            EUGENE_PLEXUS_AGENT_MACHINE_PORT=str(self.machine_port),
            EUGENE_PLEXUS_AGENT_ENGINE_ROOT=str(self.directory / "engines"),
            PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
            PYTHONUNBUFFERED="1",
        )
        extra: dict[str, Any] = {}
        if os.name != "nt":
            extra["start_new_session"] = True
        else:
            extra["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        with self.log.open("ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "eugene_plexus_agent", "--unattended"],
                cwd=self.directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                **extra,
            )
        wait(lambda: self.client.get("/healthz").status_code == 200, "agent up", 90)
        token = self.client.post(
            "/v1/auth/initialize", json={"passphrase": secrets.token_urlsafe(24)}
        ).json()["sessionToken"]
        self.client.headers["Authorization"] = f"Bearer {token}"

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=30)

    def vllm(self) -> dict[str, Any]:
        engines = self.client.get("/v1/engines").json()["engines"]
        return next(e for e in engines if e["engine"] == "vllm")

    def install_ended(self) -> dict[str, Any]:
        return wait(
            lambda: (
                s
                if (s := self.client.get("/v1/engines/vllm/install").json())["state"]
                in ("done", "failed")
                else None
            ),
            "the vLLM install ends",
            600,
            1.0,
        )

    def rollout(self, version: str) -> dict[str, Any]:
        started = self.client.post(
            "/v1/engines/vllm/rollout", json={"version": version}
        )
        assert started.is_success, started.text
        return wait(
            lambda: (
                r
                if (r := self.client.get("/v1/engines/vllm/rollout").json())["state"]
                in ENDED
                else None
            ),
            f"the update to {version} ends",
            600,
            1.0,
        )

    def runtime(self, name: str) -> dict[str, Any]:
        return self.client.get(f"/v1/runtimes/{name}").json()

    def ready(self, name: str, seconds: float = 120) -> dict[str, Any]:
        found = wait(
            lambda: (
                r
                if (r := self.runtime(name))["status"] in ("ready", "crashed")
                else None
            ),
            f"runtime {name} ready",
            seconds,
        )
        assert found["status"] == "ready", found
        return found


def write_config(directory: Path, **values: Any) -> None:
    (directory / "agent.yaml").write_text(
        yaml.safe_dump(
            {
                "firstRunComplete": True,
                "updateChecks": False,
                "securityMode": "prompt_on_startup",
                "components": [],
                "runtimes": [],
                **values,
            }
        ),
        encoding="utf-8",
    )


def fixture_model(directory: Path) -> Path:
    model = directory / "library" / "Fixture-1B"
    model.mkdir(parents=True)
    (model / "config.json").write_text(
        json.dumps({"architectures": ["LlamaForCausalLM"], "num_attention_heads": 8}),
        encoding="utf-8",
    )
    (model / "model.safetensors").write_bytes(b"\0" * 1024)
    return model


def builds_on_disk(engines: Path) -> dict[str, bool]:
    """Each vLLM version folder, and whether it holds a finished install."""
    store = engines / "vllm"
    if not store.is_dir():
        return {}
    return {
        entry.name: (entry / "install.json").is_file()
        for entry in sorted(store.iterdir())
        if entry.is_dir()
    }


# --- Linux ------------------------------------------------------------------------


def linux(directory: Path) -> None:
    index_root = directory / "index"
    build_index(index_root)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(index_root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    index = f"http://127.0.0.1:{server.server_address[1]}/simple"
    print(f"package index: {index}", flush=True)

    # The compiler the person points Eugene at; the stand-in checks only that
    # CC names a program that exists.
    compiler = directory / "toolchain" / "cc"
    compiler.parent.mkdir()
    compiler.write_text('#!/bin/sh\nexec gcc "$@"\n', encoding="utf-8", newline="\n")
    compiler.chmod(0o755)

    model = fixture_model(directory)
    engines = directory / "engines"
    agent_port, machine_port, runtime_port = quiet_ports(3)
    write_config(directory, vllmPackageIndex=index, allowUnrestrictedEngineLaunch=False)
    agent = Agent(directory, agent_port, machine_port)
    try:
        agent.start()

        # 1. Offered, and a compiler that is not there stops it.
        vllm = agent.vllm()
        acquisition = vllm["acquisition"]
        assert (
            acquisition["policy"] == "managed" and acquisition["installable"] is True
        ), vllm
        found = acquisition.get("cCompiler")
        assert found is None or Path(found).is_absolute(), found
        gone = str(directory / "toolchain" / "no-such-cc")
        refused = agent.client.post(
            "/v1/engines/vllm/install", json={"version": GOOD[0], "cCompiler": gone}
        )
        assert refused.status_code == 422, refused.text
        assert "no-such-cc" in refused.text, refused.text
        assert builds_on_disk(engines) == {} and not (engines / "uv").exists()
        ok(
            "vLLM is offered as Installed by Eugene (compiler on PATH: "
            f"{found or 'none'}); a compiler path that is not there is refused and "
            "nothing is fetched"
        )

        # 2. Install 0.0.1 with real uv.
        began = time.perf_counter()
        started = agent.client.post(
            "/v1/engines/vllm/install",
            json={"version": GOOD[0], "cCompiler": str(compiler)},
        )
        assert started.status_code == 202, started.text
        done = agent.install_ended()
        assert done["state"] == "done", done
        record = json.loads((engines / "vllm" / GOOD[0] / "install.json").read_text())
        assert record["version"] == GOOD[0] and record["binary"] == "venv/bin/vllm", (
            record
        )
        assert record["index"] == index and record["cCompiler"] == str(compiler), record
        uv_dirs = sorted(p.name for p in (engines / "uv").iterdir())
        assert len(uv_dirs) == 1, uv_dirs
        assert not (engines / "vllm" / GOOD[0] / ".uv-cache").exists()
        assert agent.client.get("/v1/config").json()["vllmCCompiler"] == str(compiler)
        vllm = agent.vllm()
        assert vllm["available"] is True and vllm["managed"]["version"] == GOOD[0], vllm
        python = vllm["managed"].get("python") or {}
        assert python.get("packageVersion") == GOOD[0], python
        ok(
            f"vLLM {GOOD[0]} installed with uv {uv_dirs[0]} in "
            f"{time.perf_counter() - began:.0f} s (Python {python.get('pythonVersion')}); "
            "uv's cache is gone, and the compiler is the setting in effect"
        )

        # 3. A runtime on Eugene's vLLM, with the compiler as CC.
        created = agent.client.post(
            "/v1/runtimes",
            json={
                "name": "fixture",
                "engine": "vllm",
                "modelPath": str(model),
                "port": runtime_port,
                "autoStart": False,
                "autoDriver": False,
                "flags": {"source": "managed", "reuseRepeatedText": False},
            },
        )
        assert created.status_code in (200, 201), created.text
        assert agent.client.post("/v1/runtimes/fixture/start").is_success
        ready = agent.ready("fixture")
        venv = engines / "vllm" / GOOD[0] / "venv"
        assert (ready.get("argv") or [""])[0] == str(venv / "bin" / "vllm"), ready.get(
            "argv"
        )
        engine = httpx.Client(
            base_url=f"http://127.0.0.1:{runtime_port}", trust_env=False, timeout=30
        )
        seen = engine.get("/stand-in").json()
        assert seen["version"] == GOOD[0] and seen["cc"] == str(compiler), seen
        assert Path(seen["python"]).is_relative_to(venv), seen
        ok(f"the runtime runs vLLM {GOOD[0]} from its environment, with CC={compiler}")

        # 4. The checked update to 0.0.2.
        moved = agent.rollout(GOOD[1])
        assert moved["state"] == "done", moved
        ready = agent.ready("fixture")
        seen = engine.get("/stand-in").json()
        assert seen["version"] == GOOD[1] and seen["cc"] == str(compiler), seen
        on_disk = builds_on_disk(engines)
        assert on_disk == {GOOD[0]: True, GOOD[1]: True}, on_disk
        vllm = agent.vllm()
        assert vllm["managed"]["version"] == GOOD[1], vllm["managed"]
        assert vllm["managed"].get("previousVersion") == GOOD[0], vllm["managed"]
        ok(
            f"the update moved the runtime to {GOOD[1]} and kept {GOOD[0]} for the way back"
        )

        # 5. What an agent stopped mid-install leaves.
        leftover = engines / "vllm" / "0.0.9" / "venv" / "bin"
        leftover.mkdir(parents=True)
        (leftover / "vllm").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        vllm = agent.vllm()
        assert vllm["managed"]["version"] == GOOD[1], vllm["managed"]
        assert vllm["managed"].get("stagedVersion") != "0.0.9", vllm["managed"]
        ok("a version folder with no install record is never a build")

        # 6. The update to 0.0.3, which cannot load the model.
        kept = agent.rollout(BAD)
        assert kept["state"] == "kept", kept
        assert GOOD[1] in kept["message"], kept
        ready = agent.ready("fixture")
        seen = engine.get("/stand-in").json()
        assert seen["version"] == GOOD[1], seen
        answer = engine.post(
            "/v1/completions",
            json={"model": "Fixture-1B", "prompt": "hi", "max_tokens": 4},
        ).json()
        assert answer["choices"][0]["text"] == f"hello from vLLM {GOOD[1]}", answer
        vllm = agent.vllm()
        assert vllm["managed"]["version"] == GOOD[1], vllm["managed"]
        on_disk = builds_on_disk(engines)
        assert on_disk == {GOOD[1]: True, BAD: True}, on_disk
        ok(
            f"{BAD} could not load the model: the runtime is back on {GOOD[1]} and answers, "
            f"{GOOD[1]} stays in use, and installing {BAD} removed {GOOD[0]} and the "
            "unfinished folder"
        )
        assert agent.client.post("/v1/runtimes/fixture/stop").is_success
    except BaseException:
        print("---- agent log (tail) ----", flush=True)
        if agent.log.exists():
            print(
                agent.log.read_text(encoding="utf-8", errors="replace")[-12000:],
                flush=True,
            )
        raise
    finally:
        agent.stop()
        server.shutdown()


# --- Windows and macOS ----------------------------------------------------------------


def elsewhere(directory: Path) -> None:
    model = fixture_model(directory)
    agent_port, machine_port, runtime_port = quiet_ports(3)
    write_config(directory)
    agent = Agent(directory, agent_port, machine_port)
    try:
        agent.start()
        vllm = agent.vllm()
        acquisition = vllm["acquisition"]
        assert (
            acquisition["policy"] == "manual" and acquisition["installable"] is False
        ), vllm
        assert acquisition.get("cCompiler") is None, acquisition
        assert vllm.get("container") is not None, vllm
        ok(
            "the engine list offers the container and the person's own vLLM, "
            "and no install by Eugene"
        )

        for body in ({}, {"variant": "managed"}):
            refused = agent.client.post("/v1/engines/vllm/install", json=body)
            assert refused.status_code == 422, refused.text
        detail = refused.json()
        assert "container" in json.dumps(detail), detail
        assert not (directory / "engines" / "vllm").exists()
        assert not (directory / "engines" / "uv").exists()
        ok(
            "an install of vLLM is refused with what to do instead, and nothing is fetched"
        )

        created = agent.client.post(
            "/v1/runtimes",
            json={
                "name": "fixture",
                "engine": "vllm",
                "modelPath": str(model),
                "port": runtime_port,
                "autoStart": False,
                "autoDriver": False,
                "flags": {"source": "managed"},
            },
        )
        assert created.status_code in (200, 201), created.text
        started = agent.client.post("/v1/runtimes/fixture/start")
        text = started.text
        if started.is_success:
            text = wait(
                lambda: agent.runtime("fixture").get("lastError"),
                "the start is refused",
                60,
            )
        assert "Linux only" in text and "container" in text, text
        assert "Install vLLM on this machine's Engines page" not in text, text
        ok(
            "a runtime set to Eugene's vLLM is refused at start: the install is Linux only, "
            "and the container is named instead"
        )
    except BaseException:
        print("---- agent log (tail) ----", flush=True)
        if agent.log.exists():
            print(
                agent.log.read_text(encoding="utf-8", errors="replace")[-12000:],
                flush=True,
            )
        raise
    finally:
        agent.stop()


def main() -> int:
    directory = Path(tempfile.mkdtemp(prefix="ep-row73-"))
    print(f"isolated tree: {directory}", flush=True)
    if sys.platform.startswith("linux"):
        if shutil.which("gcc") is None:
            print(
                "FAIL: the stand-in compiler wraps gcc, and this runner has none",
                flush=True,
            )
            return 1
        linux(directory)
    else:
        elsewhere(directory)
    print(
        f"ALL PASS: {len(PASSED)} checks; tree retained for logs at {directory}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
