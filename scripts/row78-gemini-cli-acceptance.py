"""Row 78 acceptance: the real Gemini CLI and the real Gemini SDK against the door, on a real engine.

Real processes on loopback ports the operating system hands out, with temporary
state and every ambient `EUGENE_PLEXUS_*` variable cleared; never the default
ports 8079-8083 and never the live install. A control root, an agent enrolled
with it (which starts the store by itself), an inference-driver and a gateway,
as `row53-store-acceptance.py` runs them, but the backend is a real llama.cpp
CPU build (acquired by the agent's own installer) serving a real model
(Qwen2.5-0.5B-Instruct Q4_0, sha256 pinned). A recording relay sits between
the driver and the engine, so a check can say what reached the engine; it
changes nothing. No graphics card is used.

1. `gemini -p`, the real `@google/gemini-cli` from npm at a pinned version,
   answers through the door: its routing classifier asks for JSON and the
   answer parses on the first try (one classifier call, not five), and the
   turn that follows (its 30 KB prompt and eight tools) reaches the engine and
   comes back as the CLI's printed answer.
2. A file uploaded with the Google SDK (`files.upload`: start, then `upload,
   finalize`) is ACTIVE with a 48 hour expiry, is listed and read back, is the
   same store file the OpenAI door lists, and is read by a generate call that
   names it with `Part.from_uri`: its words reach the engine. Another key's
   file id is "not found", for the file and for a generate call.
3. A cachedContent made with the SDK (`caches.create`) is used by a generate
   call (`cached_content`): its contents and system instruction reach the
   engine, it is renewed with a new ttl, and the OpenAI door does not list it
   as a file. No `cachedContentTokenCount` is reported unless the engine did.
   A deleted cache is "not found" on a generate call.

Run with a Python that has agent, control, gateway, inference-driver, store and
google-genai installed, and Node.js with npm (CI's Pinned integration job has
them). `--models` is a folder kept between runs; the model is checked by its
sha256.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

HERE = Path(__file__).resolve().parent

#: The CLI measured for this row (npm `latest` on 2026-12-11), recorded in the row's doc.
CLI_VERSION = "0.73.0"
CLI_PACKAGE = "@google/gemini-cli"
MODEL_ID = "row78-qwen"
MODEL_URL = (
    "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/"
    "9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_0.gguf"
)
MODEL_SHA256 = "7671c0c304e6ce5a7fc577bcb12aba01e2c155cc2efd29b2213c95b18edaf6ed"
#: Room for the CLI's turn: about 40 KB of prompt and tools, some 10,000 tokens.
CONTEXT = 16384
MARKER = "ROW78-MARKER: the copper heron keeps the lighthouse ledger."
CACHE_MARKER = "ROW78-CACHE: the amber fox guards the harbour bell."
RULES = "ROW78-RULES: answer in one short sentence."

PASSES: list[str] = []
RECORD: dict[str, Any] = {"checks": {}}


def ok(message: str) -> None:
    PASSES.append(message)
    print(f"PASS {message}", flush=True)


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name.split(".")[0], HERE / name)
    assert spec and spec.loader, name
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- #
# What the install needs from the outside: a model, an engine, the CLI
# --------------------------------------------------------------------------- #


def fetch_model(models: Path) -> Path:
    models.mkdir(parents=True, exist_ok=True)
    target = models / MODEL_URL.rsplit("/", 1)[1]
    if target.is_file() and sha256_of(target) == MODEL_SHA256:
        return target
    part = target.with_suffix(".download")
    with httpx.Client(follow_redirects=True, timeout=1800, trust_env=False) as client:
        with client.stream("GET", MODEL_URL) as response:
            response.raise_for_status()
            with part.open("wb") as out:
                for chunk in response.iter_bytes(1 << 20):
                    out.write(chunk)
    got = sha256_of(part)
    assert got == MODEL_SHA256, f"{MODEL_URL} has sha256 {got}, not {MODEL_SHA256}"
    part.replace(target)
    return target


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def install_cli(prefix: Path) -> Path:
    """The Gemini CLI from npm at the pinned version; its entry file."""
    npm = shutil.which("npm")
    assert npm, "npm is not installed"
    prefix.mkdir(parents=True, exist_ok=True)
    (prefix / "package.json").write_text('{"name": "row78-cli", "private": true}', encoding="utf-8")
    done = subprocess.run(
        [npm, "install", f"{CLI_PACKAGE}@{CLI_VERSION}", "--no-audit", "--no-fund",
         "--loglevel", "error"],
        cwd=prefix, capture_output=True, text=True, timeout=900, check=False,
    )
    assert done.returncode == 0, f"npm install failed: {done.stdout[-800:]} {done.stderr[-800:]}"
    package = prefix / "node_modules" / "@google" / "gemini-cli"
    version = json.loads((package / "package.json").read_text(encoding="utf-8"))["version"]
    assert version == CLI_VERSION, f"installed {version}, not {CLI_VERSION}"
    entry = package / "bundle" / "gemini.js"
    assert entry.is_file(), f"no {entry}"
    return entry


async def acquire_engine(root: Path) -> Any:
    """The llama.cpp CPU build, by the agent's own installer (no probing of any card)."""
    return await load("di7-same-answer-acceptance.py").acquire(root)


# --------------------------------------------------------------------------- #
# A recording relay between the driver and the engine
# --------------------------------------------------------------------------- #


def relay_app(target: str, seen: list[dict[str, Any]]) -> Any:
    app = FastAPI()
    client = httpx.AsyncClient(timeout=1800, trust_env=False)
    skip = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding"}

    @app.api_route("/{path:path}", methods=["GET", "POST", "DELETE", "PUT", "PATCH"])
    async def forward(path: str, request: Request) -> StreamingResponse:
        body = await request.body()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in skip}
        upstream = await client.send(
            client.build_request(
                request.method, f"{target}/{path}", params=request.query_params,
                headers=headers, content=body,
            ),
            stream=True,
        )
        record: dict[str, Any] | None = None
        if request.method == "POST" and path.endswith("chat/completions"):
            record = {"body": json.loads(body), "chunks": [], "status": upstream.status_code}
            seen.append(record)

        async def stream() -> Any:
            try:
                async for chunk in upstream.aiter_raw():
                    if record is not None:
                        record["chunks"].append(chunk)
                    yield chunk
            finally:
                await upstream.aclose()

        reply = {k: v for k, v in upstream.headers.items() if k.lower() not in skip}
        return StreamingResponse(stream(), status_code=upstream.status_code, headers=reply)

    return app


def start_relay(target: str, port: int, seen: list[dict[str, Any]]) -> Any:
    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(relay_app(target, seen), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.perf_counter() + 30
    while not server.started:
        assert time.perf_counter() < deadline and thread.is_alive(), "the relay did not start"
        time.sleep(0.05)
    return server


def reply_text(record: dict[str, Any]) -> str:
    """What the engine said for one recorded request: a plain answer or its stream."""
    raw = b"".join(record["chunks"]).decode("utf-8", "replace")
    if record["body"].get("stream"):
        words = []
        for line in raw.splitlines():
            if line.startswith("data:") and "[DONE]" not in line:
                try:
                    delta = json.loads(line[5:])["choices"][0].get("delta") or {}
                except (ValueError, KeyError, IndexError):
                    continue
                words.append(delta.get("content") or "")
        return "".join(words)
    try:
        return str(json.loads(raw)["choices"][0]["message"].get("content") or "")
    except (ValueError, KeyError, IndexError):
        return raw


def asked(seen: list[dict[str, Any]], word: str, since: int = 0) -> list[dict[str, Any]]:
    """The requests that reached the engine after the first `since`, naming `word` in their messages."""
    return [r for r in seen[since:] if word in json.dumps(r["body"].get("messages"))]


# --------------------------------------------------------------------------- #
# The install
# --------------------------------------------------------------------------- #


def build_install(r53: Any, directory: Path, engine_port: int, relay_port: int) -> dict[str, Any]:
    """The root, its agent (and the store it starts), the driver and the gateway. Returns
    what the checks need: the install, the keys and the operator's session."""
    directory.mkdir(parents=True, exist_ok=True)
    install = r53.Install(directory)
    store_dir = directory / "agent" / "store"
    install.start("control")
    assert install.call(
        "control", "POST", "/v1/auth/initialize", json={"passphrase": install.passphrase}
    ).status_code == 204
    login = install.call(
        "control", "POST", "/v1/auth/login", json={"passphrase": install.passphrase}
    )
    assert login.status_code == 200, login.text
    root = str(login.json()["sessionToken"])
    limits = {"requestsPerMinute": 1000, "maxConcurrentRequests": 8}
    keys = {}
    for name in ("Gemini CLI", "Other client"):
        made = install.call(
            "control", "POST", "/v1/auth/client-keys", root, json={"name": name, "limits": limits}
        )
        assert made.status_code == 201, made.text
        keys[name] = made.json()["token"]

    agent_dir = directory / "agent"
    agent_dir.mkdir(exist_ok=True)
    (agent_dir / "machine-port").write_text(str(install.ports["machine"]), encoding="utf-8")
    (agent_dir / "agent.yaml").write_text(
        yaml.safe_dump(
            {
                "firstRunComplete": True,
                "updateChecks": False,
                "advertiseUrl": install.url("agent"),
                "securityMode": "prompt_on_startup",
                "components": [
                    {
                        "name": "control",
                        "kind": "control",
                        "url": install.url("control"),
                        "safeMode": False,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    install.start("agent")
    initialized = install.call(
        "agent", "POST", "/v1/auth/initialize", json={"passphrase": install.passphrase}
    )
    assert initialized.status_code == 200, initialized.text
    join = install.call(
        "control", "POST", "/v1/nodes/join-token", root, json={"grants": ["gateway"]}
    )
    assert join.status_code in (200, 201), join.text
    enrolled = install.call(
        "agent",
        "POST",
        "/v1/node/enroll",
        initialized.json()["sessionToken"],
        json={"controlUrl": install.url("control"), "token": join.json()["token"], "name": "root"},
    )
    assert enrolled.status_code == 200, enrolled.text
    install.wait(lambda: (agent_dir / "trust_bundle.json").is_file(), "the agent's bundle")
    operator = install.call(
        "agent", "POST", "/v1/auth/login", json={"passphrase": install.passphrase}
    )
    assert operator.status_code == 200, operator.text
    session = str(operator.json()["sessionToken"])
    install.wait(
        lambda: install.call("agent", "GET", "/api/proxy/store/healthz").status_code == 200,
        "the store answering through the agent",
        seconds=90,
    )
    ok("the root's agent started the store by itself, on loopback")

    model_dir = directory / "model"
    model_dir.mkdir(exist_ok=True)
    (model_dir / "bootstrap.json").write_text(
        json.dumps(r53.bootstrap_for(agent_dir, install.url("agent"), "inference-driver")),
        encoding="utf-8",
    )
    (model_dir / "driver.yaml").write_text(
        yaml.safe_dump(
            {
                "provider": "openai_compat_custom",
                "baseUrl": f"http://127.0.0.1:{relay_port}",
                "modelId": MODEL_ID,
                "backendLocality": "local",
            }
        ),
        encoding="utf-8",
    )
    install.start("model")
    declared = install.call(
        "agent",
        "POST",
        "/v1/components",
        session,
        json={"name": "row78-model", "kind": "inference-driver", "url": install.url("model")},
    )
    assert declared.status_code == 201, declared.text
    gateway_dir = directory / "gateway"
    gateway_dir.mkdir(exist_ok=True)
    (gateway_dir / "bootstrap.json").write_text(
        json.dumps(r53.bootstrap_for(agent_dir, install.url("agent"), "gateway")),
        encoding="utf-8",
    )
    (gateway_dir / "gateway.yaml").write_text(
        yaml.safe_dump({"routingRefreshSeconds": 1}), encoding="utf-8"
    )
    install.start("gateway")
    return {"install": install, "keys": keys, "session": session, "store_dir": store_dir}


# --------------------------------------------------------------------------- #
# The checks
# --------------------------------------------------------------------------- #


def sdk_client(url: str, key: str, version: str | None = None) -> Any:
    from google import genai
    from google.genai import types

    options = {"base_url": url, "timeout": 600000, "client_args": {"trust_env": False}}
    if version:
        options["api_version"] = version
    return genai.Client(api_key=key, http_options=types.HttpOptions(**options))


def check_cli(entry: Path, root: Path, url: str, key: str, seen: list[dict[str, Any]]) -> None:
    """1. `gemini -p`: the classifier's JSON on the first try, then the turn."""
    home = root / "home"
    work = root / "work"
    (home / ".gemini").mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    (home / ".gemini" / "settings.json").write_text(
        json.dumps(
            {
                "security": {"auth": {"selectedType": "gemini-api-key"}},
                "general": {"enableAutoUpdate": False},
                "privacy": {"usageStatisticsEnabled": False},
            }
        ),
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("EUGENE_PLEXUS_")}
    env.update(
        HOME=str(home), USERPROFILE=str(home), GEMINI_CLI_HOME=str(home),
        GOOGLE_GEMINI_BASE_URL=url, GEMINI_API_KEY=key, GEMINI_CLI_TRUST_WORKSPACE="true",
        NO_COLOR="1", GEMINI_CLI_NO_RELAUNCH="true",
    )
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
        env.pop(name, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    node = shutil.which("node")
    assert node, "node is not installed"
    before = len(seen)
    started = time.perf_counter()
    done = subprocess.run(
        [node, str(entry), "-p", "Say hello in one short sentence.", "--skip-trust"],
        cwd=work, env=env, capture_output=True, text=True, timeout=900, check=False,
        stdin=subprocess.DEVNULL,
    )
    took = time.perf_counter() - started
    (root / "cli-stdout.txt").write_text(done.stdout, encoding="utf-8")
    (root / "cli-stderr.txt").write_text(done.stderr, encoding="utf-8")
    assert done.returncode == 0, f"gemini exited {done.returncode}: {done.stderr[-1500:]}"
    printed = done.stdout.strip()
    assert printed, f"gemini printed nothing; stderr: {done.stderr[-800:]}"

    made = seen[before:]
    classifiers = [r for r in made if "complexity_score" in json.dumps(r["body"].get("response_format"))]
    assert len(classifiers) == 1, (
        f"the routing classifier was called {len(classifiers)} times, not once "
        f"(five means its JSON did not parse): {[reply_text(r)[:120] for r in classifiers]}"
    )
    verdict = json.loads(reply_text(classifiers[0]))
    assert isinstance(verdict.get("complexity_score"), int | float), verdict
    ok(f"the CLI's routing classifier got JSON that parses on the first try ({verdict})")

    turns = [r for r in made if r["body"].get("tools") and r not in classifiers]
    assert turns, "the CLI's turn (with its tools) never reached the engine"
    turn = turns[0]
    assert len(turn["body"]["tools"]) >= 4, [t["function"]["name"] for t in turn["body"]["tools"]]
    assert turn["status"] == 200, turn["status"]
    # The CLI retries a turn the engine left empty (a 0.5B model does, now and then), so what
    # the engine said is read across the CLI's turns; the CLI's own printed answer is the proof.
    said = any(reply_text(t).strip() for t in turns)
    assert said or any("tool_calls" in b"".join(t["chunks"]).decode("utf-8", "replace") for t in turns), (
        f"the engine said nothing in any of the CLI's {len(turns)} turns"
    )
    RECORD["checks"]["cli"] = {
        "version": CLI_VERSION, "seconds": round(took, 1), "printed": printed[:300],
        "classifierCalls": len(classifiers), "verdict": verdict,
        "turnTools": len(turn["body"]["tools"]), "engineRequests": len(made),
        "promptBytes": len(json.dumps(turn["body"])),
    }
    ok(
        f"gemini -p answered through the door in {took:.0f}s with the CLI's own prompt "
        f"({len(turn['body']['tools'])} tools): {printed[:80]!r}"
    )


def check_file(url: str, keys: dict[str, str], seen: list[dict[str, Any]], root: Path) -> None:
    """2. A file made with the SDK's upload, read by a generate call."""
    from google.genai import errors, types

    sdk = sdk_client(url, keys["Gemini CLI"])
    other = sdk_client(url, keys["Other client"])
    path = root / "ledger.txt"
    path.write_text(MARKER, encoding="utf-8")
    uploaded = sdk.files.upload(file=str(path), config={"mime_type": "text/plain"})
    assert uploaded.name and uploaded.name.startswith("files/"), uploaded
    assert uploaded.state == types.FileState.ACTIVE, uploaded.state
    assert uploaded.size_bytes == len(MARKER.encode()), uploaded.size_bytes
    assert uploaded.mime_type == "text/plain", uploaded.mime_type
    assert uploaded.uri and uploaded.name in uploaded.uri, uploaded.uri
    left = uploaded.expiration_time - uploaded.create_time
    assert abs(left.total_seconds() - 48 * 3600) < 60, left
    ok(f"files.upload made {uploaded.name}: ACTIVE, {uploaded.size_bytes} bytes, expires in 48 h")

    assert sdk.files.get(name=uploaded.name).name == uploaded.name
    assert uploaded.name in [f.name for f in sdk.files.list()]
    ident = uploaded.name.removeprefix("files/")
    # The same store file is what the OpenAI door lists for this key.
    openai = httpx.get(
        url + "/v1/files", headers={"Authorization": f"Bearer {keys['Gemini CLI']}"},
        timeout=60, trust_env=False,
    )
    assert openai.status_code == 200, openai.text
    assert ident in [f["id"] for f in openai.json()["data"]], openai.json()
    ok("the SDK's file is listed and read back, and is the same store file the OpenAI door lists")

    before = len(seen)
    reply = sdk.models.generate_content(
        model=MODEL_ID,
        contents=[
            types.Part.from_uri(file_uri=uploaded.uri, mime_type=uploaded.mime_type),
            "What does the document say about the heron? Answer in one sentence.",
        ],
        config=types.GenerateContentConfig(temperature=0, max_output_tokens=60),
    )
    seen_by_engine = asked(seen, MARKER, before)
    assert seen_by_engine, "the file's words never reached the engine"
    assert reply.text and reply.text.strip(), reply
    ok(
        "a generate call naming the uploaded file carried its words to the engine: "
        f"{reply.text.strip()[:80]!r}"
    )

    other_files = [f.name for f in other.files.list()]
    assert uploaded.name not in other_files, other_files
    try:
        other.files.get(name=uploaded.name)
    except errors.ClientError as refused:
        assert refused.code == 404, refused
    else:
        raise AssertionError("another key read the file")
    before = len(seen)
    try:
        other.models.generate_content(
            model=MODEL_ID,
            contents=[types.Part.from_uri(file_uri=uploaded.uri, mime_type="text/plain"), "Read it."],
        )
    except errors.ClientError as refused:
        assert refused.code == 404, refused
    else:
        raise AssertionError("another key's generate call read the file")
    assert not asked(seen, MARKER, before), "another key's file reached the engine"
    ok("another key's file id is 'not found', for the file and for a generate call")

    sdk.files.delete(name=uploaded.name)
    try:
        sdk.files.get(name=uploaded.name)
    except errors.ClientError as gone:
        assert gone.code == 404, gone
    else:
        raise AssertionError("a deleted file was still readable")
    RECORD["checks"]["file"] = {"name": uploaded.name, "answer": (reply.text or "")[:200]}
    ok("a deleted file is not found")


def check_cache(url: str, keys: dict[str, str], seen: list[dict[str, Any]]) -> None:
    """3. A cachedContent made with the SDK, used by a generate call."""
    from google.genai import errors, types

    sdk = sdk_client(url, keys["Gemini CLI"])
    other = sdk_client(url, keys["Other client"])
    cache = sdk.caches.create(
        model=MODEL_ID,
        config=types.CreateCachedContentConfig(
            display_name="row78",
            system_instruction=RULES,
            contents=[types.Content(role="user", parts=[types.Part.from_text(text=CACHE_MARKER)])],
            ttl="600s",
        ),
    )
    assert cache.name and cache.name.startswith("cachedContents/"), cache
    assert cache.expire_time is not None, cache
    ok(f"caches.create made {cache.name} with its ttl")

    assert sdk.caches.get(name=cache.name).name == cache.name
    assert cache.name in [c.name for c in sdk.caches.list()]
    renewed = sdk.caches.update(name=cache.name, config=types.UpdateCachedContentConfig(ttl="1800s"))
    assert renewed.expire_time > cache.expire_time, (renewed.expire_time, cache.expire_time)
    ok("the cache is read, listed and renewed with a new ttl")

    openai = httpx.get(
        url + "/v1/files", headers={"Authorization": f"Bearer {keys['Gemini CLI']}"},
        timeout=60, trust_env=False,
    )
    assert openai.status_code == 200, openai.text
    assert cache.name.removeprefix("cachedContents/") not in [f["id"] for f in openai.json()["data"]]

    before = len(seen)
    reply = sdk.models.generate_content(
        model=MODEL_ID,
        contents="What does the amber fox guard?",
        config=types.GenerateContentConfig(
            cached_content=cache.name, temperature=0, max_output_tokens=60
        ),
    )
    used = asked(seen, CACHE_MARKER, before)
    assert used, "the cached contents never reached the engine"
    body = json.dumps(used[0]["body"]["messages"])
    assert RULES in body, "the cache's system instruction never reached the engine"
    assert reply.text and reply.text.strip(), reply
    counted = reply.usage_metadata.cached_content_token_count if reply.usage_metadata else None
    prompt = reply.usage_metadata.prompt_token_count if reply.usage_metadata else None
    assert counted is None or 0 <= counted <= (prompt or 0), (counted, prompt)
    ok(
        "a generate call with cached_content carried the cache's contents and system instruction "
        f"to the engine (cachedContentTokenCount {counted}): {reply.text.strip()[:80]!r}"
    )

    before = len(seen)
    try:
        other.models.generate_content(
            model=MODEL_ID, contents="Anything?",
            config=types.GenerateContentConfig(cached_content=cache.name),
        )
    except errors.ClientError as refused:
        assert refused.code == 404, refused
    else:
        raise AssertionError("another key used the cache")
    assert not asked(seen, CACHE_MARKER, before), "another key's cache reached the engine"
    ok("another key's cache is 'not found'")

    sdk.caches.delete(name=cache.name)
    try:
        sdk.models.generate_content(
            model=MODEL_ID, contents="Anything?",
            config=types.GenerateContentConfig(cached_content=cache.name),
        )
    except errors.ClientError as gone:
        assert gone.code == 404, gone
    else:
        raise AssertionError("a deleted cache was still used")
    RECORD["checks"]["cache"] = {
        "name": cache.name, "cachedContentTokenCount": counted, "answer": (reply.text or "")[:200],
    }
    ok("a deleted cache is 'not found' on a generate call")


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def engine_start(binary: Path, model: Path, port: int, log: Path) -> subprocess.Popen[bytes]:
    out = log.open("ab")
    process = subprocess.Popen(
        [
            str(binary), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
            "-c", str(CONTEXT), "--parallel", "1", "--alias", MODEL_ID,
        ],
        stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
        cwd=binary.parent,
    )
    deadline = time.perf_counter() + 180
    while time.perf_counter() < deadline:
        assert process.poll() is None, f"llama-server exited {process.returncode}: see {log}"
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=3, trust_env=False).status_code == 200:
                return process
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    process.kill()
    raise AssertionError(f"llama-server never became ready: see {log}")


def run(output: Path, models: Path) -> None:
    for key in list(os.environ):
        if key.upper().startswith(("EUGENE_PLEXUS_", "LLAMA_ARG_", "GGML_", "GEMINI_", "GOOGLE_")):
            del os.environ[key]
    output.mkdir(parents=True, exist_ok=True)
    r53 = load("row53-store-acceptance.py")
    model = fetch_model(models)
    RECORD["model"] = {"url": MODEL_URL, "sha256": MODEL_SHA256}
    entry = install_cli(output / "cli")
    build = asyncio.run(acquire_engine(output / "engines"))
    RECORD["engine"] = {"version": build.version, "variant": build.variant}
    import google.genai as genai_package

    RECORD["sdk"] = {"google-genai": getattr(genai_package, "__version__", "?")}
    RECORD["cli"] = {"package": CLI_PACKAGE, "version": CLI_VERSION}
    print(f"engine {build.version} ({build.variant}); SDK {RECORD['sdk']}; CLI {CLI_VERSION}", flush=True)

    engine_port = r53.free_port()
    relay_port = r53.free_port(engine_port)
    seen: list[dict[str, Any]] = []
    engine = engine_start(build.binary, model, engine_port, output / "engine.log")
    relay = start_relay(f"http://127.0.0.1:{engine_port}", relay_port, seen)
    stack: dict[str, Any] | None = None
    try:
        stack = build_install(r53, output / "install", engine_port, relay_port)
        install = stack["install"]
        url = install.url("gateway")
        keys = stack["keys"]
        # The gateway learns the model from the driver; wait until a chat routes.
        install.wait(
            lambda: httpx.post(
                url + "/v1/chat/completions",
                headers={"Authorization": f"Bearer {keys['Gemini CLI']}"},
                json={"model": MODEL_ID, "max_tokens": 4,
                      "messages": [{"role": "user", "content": "Say hi."}]},
                timeout=120, trust_env=False,
            ).status_code == 200,
            "the model routable through the gateway",
            seconds=180,
        )
        ok(f"the engine's model answers through the gateway as {MODEL_ID}")
        # The CLI names models of its own (and a Gemini name Eugene does not know is
        # `role:chat`): the person gives that role to the local model, as the console does.
        slots = install.call(
            "gateway", "PATCH", "/v1/config", stack["session"],
            json={"modelSlots": [{"model": "role:chat", "targets": [MODEL_ID]}]},
        )
        assert slots.status_code == 200 and not slots.json()["rejected"], slots.text
        check_file(url, keys, seen, output)
        check_cache(url, keys, seen)
        check_cli(entry, output, url, keys["Gemini CLI"], seen)
        RECORD["passed"] = True
    except BaseException as exc:
        RECORD["passed"] = False
        RECORD["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        RECORD["passes"] = PASSES
        (output / "result.json").write_text(json.dumps(RECORD, indent=2), encoding="utf-8")
        (output / "engine-requests.json").write_text(
            json.dumps(
                [
                    {"body": r["body"], "reply": reply_text(r)[:2000], "status": r["status"]}
                    for r in seen
                ],
                indent=1,
            )[:4_000_000],
            encoding="utf-8",
        )
        if stack is not None:
            stack["install"].close()
        relay.should_exit = True
        engine.terminate()
        try:
            engine.wait(timeout=15)
        except subprocess.TimeoutExpired:
            engine.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    args = parser.parse_args()
    run(args.output.resolve(), args.models.resolve())
    print(f"\n{len(PASSES)} checks passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
