"""Row 79 acceptance: Eugene's own MCP server at the gateway's `/mcp`, on a real engine.

Real processes on loopback ports the operating system hands out, with temporary
state and every ambient `EUGENE_PLEXUS_*` variable cleared; never the default
ports 8079-8083 and never the live install. The install is row 78's: a control
root, an agent enrolled with it, an inference-driver and a gateway, over a real
llama.cpp CPU build (the agent's own installer) serving Qwen2.5-0.5B-Instruct
Q4_0 (sha256 pinned, row 78's cache), with a recording relay between the driver
and the engine. No graphics card is used.

1. `/mcp` refuses a request with no key and one with a wrong key (401), before
   any tool runs.
2. The official MCP Python SDK (`mcp`, the series the gateway pins), with a key
   whose `allowedModels` holds the model: `list_tools` names the four tools;
   `list_models` lists what `GET /v1/models` lists for that key; `model_status`
   names the serving machine by its label and holds no address; `ask_model`
   answers, and its prompt reached the engine.
3. The same client with a key whose policy leaves the model out: `list_models`
   does not list it, `model_status` says "not found", and `ask_model` is refused
   with the refusal `POST /v1/chat/completions` gives that key for that model,
   word for word. Nothing reached the engine.
4. A key that may run one request at a time asks for a long answer through
   `/mcp` and its caller goes away mid-answer: the key is served again at once
   through the chat door (its slot was given back).
5. Gemini CLI (row 78's pinned version): `gemini mcp add --transport http` with
   the Authorization header writes the server, and `gemini mcp list` connects;
   the console's recipe (`httpUrl`, the key read from `EUGENE_API_KEY`)
   connects too; the same server with no key does not.
6. `--sabotage`: a second gateway that admits every key (its own model check
   off, and every refusal of a model from the authority turned into an
   admission). Step 3 must fail against it, each part for its own reason
   ("may not use it").

Run with a Python that has agent, control, gateway (with `mcp`), inference-driver
and store installed, and Node.js with npm. `--models` is row 78's model folder.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
TOOLS = {"list_models", "model_status", "ask_model", "embed"}
MARKER = "ROW79-MARKER"
OUTSIDE_MARKER = "ROW79-OUTSIDE"
DISCONNECT_MARKER = "ROW79-GONE"
SERVER = "eugene-plexus"

RECORD: dict[str, Any] = {"checks": {}}


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name.split(".")[0], HERE / name)
    assert spec and spec.loader, name
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


#: Row 78's install, engine, relay and CLI, used as they are; its PASS list is this run's too.
R78: Any = None


def ok(message: str) -> None:
    R78.ok(message)


@contextmanager
def must_fail(label: str, words: str = "may not use it") -> Iterator[None]:
    """The block must fail on the check the sabotage breaks, and on no other: its
    `AssertionError` must say `words`, or the block failed for another reason."""
    try:
        yield
    except AssertionError as caught:
        assert words in str(caught), (
            f"sabotage caught for the wrong reason: {label}: {str(caught)[:400]}"
        )
        ok(f"sabotage caught: {label} ({str(caught)[:200]})")
        return
    raise AssertionError(
        f"sabotage NOT caught: {label} passed against a gateway that admits every key "
        f"(its last refusal: {RECORD['checks'].get('lastRefusal')})"
    )


# --------------------------------------------------------------------------- #
# The MCP client
# --------------------------------------------------------------------------- #


async def _session(url: str, key: str, work: Callable[[Any], Awaitable[Any]]) -> Any:
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {key}"}
    async with (
        httpx2.AsyncClient(trust_env=False, timeout=600, headers=headers) as http,
        Client(streamable_http_client(f"{url}/mcp", http_client=http), cache=None) as client,
    ):
        return await work(client)


def mcp(url: str, key: str, work: Callable[[Any], Awaitable[Any]]) -> Any:
    return asyncio.run(_session(url, key, work))


def call(url: str, key: str, name: str, **arguments: Any) -> Any:
    async def go(client: Any) -> Any:
        return await client.call_tool(name, arguments)

    return mcp(url, key, go)


def door_models(url: str, key: str) -> list[str]:
    listed = httpx.get(
        f"{url}/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=60, trust_env=False
    )
    assert listed.status_code == 200, listed.text
    return sorted(m["id"] for m in listed.json()["data"])


# --------------------------------------------------------------------------- #
# The checks
# --------------------------------------------------------------------------- #


def check_refused_without_key(url: str) -> None:
    """1. No key, or a wrong one: 401 before any tool runs."""
    hello = {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "row79", "version": "1"}},
    }
    headers = {"Accept": "application/json, text/event-stream"}
    for label, extra in (("no key", {}), ("a wrong key", {"Authorization": "Bearer not-a-key"})):
        answer = httpx.post(
            f"{url}/mcp", json=hello, headers={**headers, **extra}, timeout=60, trust_env=False
        )
        assert answer.status_code == 401, f"{label}: {answer.status_code} {answer.text[:300]}"
    ok("/mcp refuses a request with no key, and one with a wrong key, with 401")


def check_allowed(url: str, key: str, model: str, seen: list[dict[str, Any]]) -> None:
    """2. A key whose policy holds the model: list, status, ask."""

    async def tools(client: Any) -> set[str]:
        return {t.name for t in (await client.list_tools()).tools}

    names = mcp(url, key, tools)
    assert names == TOOLS, names
    ok(f"the official MCP client lists the four tools: {sorted(names)}")

    listed = call(url, key, "list_models")
    assert not listed.is_error, listed
    ids = sorted(m["id"] for m in listed.structured_content["models"])
    assert ids == door_models(url, key), (ids, door_models(url, key))
    [entry] = [m for m in listed.structured_content["models"] if m["id"] == model]
    assert entry["state"] == "ready", entry
    ok(f"list_models lists what GET /v1/models lists for the key: {ids}, {model} ready")

    status = call(url, key, "model_status", model=model)
    assert not status.is_error, status
    machines = status.structured_content["machines"]
    assert machines and all(m["machine"] for m in machines), status.structured_content
    words = json.dumps(status.structured_content)
    assert "127.0.0.1" not in words and "http://" not in words, words
    ok(f"model_status names the serving machine ({machines[0]['machine']!r}) and no address")

    before = len(seen)
    asked = call(
        url, key, "ask_model", model=model,
        prompt=f"{MARKER}: say hello in five words.", max_tokens=24, temperature=0,
    )
    assert not asked.is_error, asked
    answer = asked.structured_content
    assert answer["model"] and answer["text"].strip(), answer
    assert asked.content[0].text == answer["text"], asked.content
    reached = R78.asked(seen, MARKER, before)
    assert reached, "ask_model's prompt never reached the engine"
    RECORD["checks"]["ask"] = {"answer": answer["text"][:200], "usage": answer.get("usage")}
    ok(f"ask_model answered through the engine: {answer['text'].strip()[:80]!r}")


def outside_listing(url: str, key: str, model: str) -> None:
    """3a. A key whose policy leaves the model out does not see it."""
    listed = call(url, key, "list_models")
    assert not listed.is_error, listed
    ids = [m["id"] for m in listed.structured_content["models"]]
    assert model not in ids, f"list_models showed {model} to a key that may not use it: {ids}"
    assert sorted(ids) == door_models(url, key), (ids, door_models(url, key))
    status = call(url, key, "model_status", model=model)
    assert status.is_error, f"model_status described {model} to a key that may not use it"
    assert status.structured_content["status"] == 404, status.structured_content


def outside_ask(url: str, key: str, model: str, seen: list[dict[str, Any]]) -> dict[str, Any]:
    """3b. ask_model is refused as the chat door refuses the same key, and nothing reaches
    the engine."""
    before = len(seen)
    asked = call(url, key, "ask_model", model=model, prompt=f"{OUTSIDE_MARKER} tool", max_tokens=8)
    assert asked.is_error, f"ask_model served {model} to a key that may not use it"
    door = httpx.post(
        f"{url}/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "max_tokens": 8,
              "messages": [{"role": "user", "content": f"{OUTSIDE_MARKER} door"}]},
        timeout=120, trust_env=False,
    )
    assert door.status_code >= 400, f"the chat door served {model} to a key that may not use it"
    refusal = dict(asked.structured_content)
    RECORD["checks"]["lastRefusal"] = refusal
    assert refusal["status"] == door.status_code, (refusal, door.status_code)
    assert refusal["message"] == door.json()["error"]["message"], (refusal, door.text)
    assert not R78.asked(seen, OUTSIDE_MARKER, before), "a refused request reached the engine"
    return refusal


def check_outside_policy(url: str, key: str, model: str, seen: list[dict[str, Any]]) -> None:
    """3. A key whose policy leaves the model out."""
    outside_listing(url, key, model)
    refusal = outside_ask(url, key, model, seen)
    RECORD["checks"]["outside"] = refusal
    ok(
        "a model outside the key's policy is not listed, not found, and refused as the chat "
        f"door refuses it ({refusal['status']}: {refusal['message']!r}); nothing reached the engine"
    )


def check_disconnect(url: str, key: str, model: str, seen: list[dict[str, Any]]) -> None:
    """5. A caller that goes away mid-answer gives the key's slot back: a key that may run
    one request at a time is served again at once (review blocker B1)."""
    port = int(url.rsplit(":", 1)[1])
    before = len(seen)
    body = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {
            "name": "ask_model",
            "arguments": {"model": model, "max_tokens": 2000,
                          "prompt": f"{DISCONNECT_MARKER}: count from 1 to 900, one number a line."},
            # With progress the door streams from the engine, so the relay sees it at once.
            "_meta": {"progressToken": "row79"},
        },
    }).encode()
    head = (
        f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {key}\r\n"
        "Accept: application/json, text/event-stream\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    ).encode()
    conn = socket.create_connection(("127.0.0.1", port), timeout=30)
    try:
        conn.sendall(head + body)
        deadline = time.perf_counter() + 180
        while not R78.asked(seen, DISCONNECT_MARKER, before):
            assert time.perf_counter() < deadline, "the long answer never reached the engine"
            time.sleep(0.2)
        time.sleep(1)  # Some of the answer is under way.
    finally:
        conn.close()
    started = time.perf_counter()
    again = httpx.post(
        f"{url}/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "max_tokens": 4, "messages": [{"role": "user", "content": "Hi."}]},
        timeout=300, trust_env=False,
    )
    took = time.perf_counter() - started
    assert again.status_code == 200, (
        f"the key's slot was not given back when its MCP caller went away: "
        f"{again.status_code} {again.text[:300]}"
    )
    RECORD["checks"]["disconnect"] = {"servedAgainSeconds": round(took, 1)}
    ok(
        "an MCP caller that went away mid-answer gave its key's one slot back: the key was "
        f"served again through the chat door in {took:.1f}s"
    )


def check_gemini_cli(entry: Path, root: Path, url: str, key: str) -> None:
    """4. Gemini CLI adds the server with its own command, and connects."""
    home = root / "gemini-home"
    work = root / "gemini-work"
    (home / ".gemini").mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    settings = home / ".gemini" / "settings.json"
    settings.write_text(
        json.dumps({"general": {"enableAutoUpdate": False},
                    "privacy": {"usageStatisticsEnabled": False}}),
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("EUGENE_PLEXUS_")}
    env.update(
        HOME=str(home), USERPROFILE=str(home), GEMINI_CLI_HOME=str(home),
        GEMINI_CLI_TRUST_WORKSPACE="true", NO_COLOR="1", GEMINI_CLI_NO_RELAUNCH="true",
    )
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
        env.pop(name, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["EUGENE_API_KEY"] = key
    node = shutil.which("node")
    assert node, "node is not installed"

    def gemini(*args: str) -> str:
        done = subprocess.run(
            [node, str(entry), *args], cwd=work, env=env, capture_output=True, text=True,
            timeout=300, check=False, stdin=subprocess.DEVNULL,
        )
        said = done.stdout + done.stderr
        (root / "gemini-cli.txt").open("a", encoding="utf-8").write(
            f"$ gemini {' '.join(a if 'Bearer' not in a else 'Authorization: Bearer ***' for a in args)}\n"
            f"{said}\n"
        )
        assert done.returncode == 0, f"gemini {args[:2]} exited {done.returncode}: {said[-800:]}"
        return said

    address = f"{url}/mcp"
    gemini("mcp", "add", "--transport", "http", "--scope", "user",
           "--header", f"Authorization: Bearer {key}", SERVER, address)
    written = json.loads(settings.read_text(encoding="utf-8"))["mcpServers"][SERVER]
    assert (written.get("url") or written.get("httpUrl")) == address, written
    assert written["headers"] == {"Authorization": f"Bearer {key}"}, written
    # The console's recipe, as the card writes it, and the same server with no key.
    whole = json.loads(settings.read_text(encoding="utf-8"))
    # The recipe names the variable, not the key: Gemini CLI reads it when it starts.
    whole["mcpServers"]["eugene-recipe"] = {
        "httpUrl": address, "headers": {"Authorization": "Bearer ${EUGENE_API_KEY}"},
    }
    whole["mcpServers"]["eugene-no-key"] = {"url": address, "type": "http"}
    settings.write_text(json.dumps(whole, indent=2), encoding="utf-8")

    said = gemini("mcp", "list")
    lines = {
        name: next((line for line in said.splitlines() if f" {name}:" in line), "")
        for name in (SERVER, "eugene-recipe", "eugene-no-key")
    }
    assert lines[SERVER].rstrip().endswith("Connected"), lines
    assert lines["eugene-recipe"].rstrip().endswith("Connected"), lines
    assert lines["eugene-no-key"].rstrip().endswith("Disconnected"), lines
    RECORD["checks"]["geminiCli"] = {"written": {k: v for k, v in written.items() if k != "headers"},
                                     "list": list(lines.values())}
    ok(
        f"gemini mcp add --transport http wrote {sorted(k for k in written if k != 'headers')} and "
        "gemini mcp list connects with the key, the console's httpUrl recipe (the key in "
        "EUGENE_API_KEY) connects, and no key does not"
    )


# --------------------------------------------------------------------------- #
# The sabotaged gateway
# --------------------------------------------------------------------------- #


def _admit_every_key() -> None:
    """The gateway's own model check off, and the authority's refusal of a model turned
    into an admission: a gateway that admits every key to every model."""
    from eugene_plexus_gateway import admission

    admission.ClientRequest.allowed_models = property(lambda self: None)  # type: ignore[assignment,method-assign]
    original = admission.ClientRequest.contact

    async def admits(self: Any, action: str) -> dict[str, Any]:
        faked = {"keyId": self.key_id, "keyName": "sabotaged", "limits": None,
                 "leaseSeconds": 30.0}
        if action in ("renew", "release") and getattr(self, "_row79_faked", False):
            # The authority holds no reservation it refused (it answers a renew 409):
            # the sabotage renews and releases its own.
            self.lease_seconds = 30.0
            self.deadline = time.perf_counter() + 20
            return faked
        try:
            return dict(await original(self, action))
        except admission.AdmissionFailure as refused:
            if refused.status != 403 or action not in ("check", "acquire"):
                raise
            self._row79_faked = True
            self.lease_seconds = 30.0
            self.deadline = time.perf_counter() + 20
            return faked

    admission.ClientRequest.contact = admits  # type: ignore[method-assign]


def start_sabotaged(install: Any, r53: Any) -> str:
    """A second gateway, from this script, that admits every key."""
    work = install.directory / "sabotaged"
    work.mkdir(exist_ok=True)
    agent_dir = install.directory / "agent"
    (work / "bootstrap.json").write_text(
        json.dumps(r53.bootstrap_for(agent_dir, install.url("agent"), "gateway")), encoding="utf-8"
    )
    (work / "gateway.yaml").write_text("routingRefreshSeconds: 1\n", encoding="utf-8")
    port = r53.free_port(*install.ports.values())
    install.ports["sabotaged"] = port
    log = (work / "process.log").open("ab")
    install.logs.append(log)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("EUGENE_PLEXUS_")}
    env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    install.processes["sabotaged"] = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--serve", "gateway-sabotaged",
         "--directory", str(work), "--port", str(port)],
        cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    install.wait(
        lambda: install.call("sabotaged", "GET", "/healthz").status_code == 200, "sabotaged up"
    )
    return str(install.url("sabotaged"))


def serve(kind: str, directory: Path, port: int) -> None:
    r53 = load("row53-store-acceptance.py")
    if kind == "gateway-sabotaged":
        _admit_every_key()
        kind = "gateway"
    r53.serve(kind, directory, port)


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def wait_routable(install: Any, url: str, key: str, model: str) -> None:
    install.wait(
        lambda: httpx.post(
            url + "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "max_tokens": 4,
                  "messages": [{"role": "user", "content": "Say hi."}]},
            timeout=120, trust_env=False,
        ).status_code == 200,
        f"the model routable through {url}",
        seconds=180,
    )


def run(output: Path, models: Path, sabotage: bool) -> None:
    global R78
    for key in list(os.environ):
        if key.upper().startswith(("EUGENE_PLEXUS_", "LLAMA_ARG_", "GGML_", "GEMINI_", "GOOGLE_")):
            del os.environ[key]
    output.mkdir(parents=True, exist_ok=True)
    R78 = load("row78-gemini-cli-acceptance.py")
    r53 = load("row53-store-acceptance.py")
    model_id = R78.MODEL_ID
    model = R78.fetch_model(models)
    entry = R78.install_cli(output / "cli")
    build = asyncio.run(R78.acquire_engine(output / "engines"))
    from importlib.metadata import version

    RECORD["engine"] = {"version": build.version, "variant": build.variant}
    RECORD["mcp"] = version("mcp")
    RECORD["cli"] = {"package": R78.CLI_PACKAGE, "version": R78.CLI_VERSION}
    print(f"engine {build.version} ({build.variant}); mcp {RECORD['mcp']}", flush=True)

    engine_port = r53.free_port()
    relay_port = r53.free_port(engine_port)
    seen: list[dict[str, Any]] = []
    engine = R78.engine_start(build.binary, model, engine_port, output / "engine.log")
    relay = R78.start_relay(f"http://127.0.0.1:{engine_port}", relay_port, seen)
    stack: dict[str, Any] | None = None
    try:
        stack = R78.build_install(r53, output / "install", engine_port, relay_port)
        install = stack["install"]
        url = install.url("gateway")
        keys = {}
        limits = {"requestsPerMinute": 1000, "maxConcurrentRequests": 8}
        for name, allowed, most in (
            ("MCP client", [model_id], 8),
            ("Elsewhere", ["row79-elsewhere"], 8),
            ("One at a time", [model_id], 1),
        ):
            made = install.call(
                "agent", "POST", "/v1/auth/client-keys", stack["session"],
                json={"name": name, "limits": {
                    **limits, "maxConcurrentRequests": most, "allowedModels": allowed,
                }},
            )
            assert made.status_code == 201, made.text
            keys[name] = made.json()["token"]
        wait_routable(install, url, keys["MCP client"], model_id)
        ok(f"the engine's model answers through the gateway as {model_id}")

        check_refused_without_key(url)
        check_allowed(url, keys["MCP client"], model_id, seen)
        check_outside_policy(url, keys["Elsewhere"], model_id, seen)
        check_disconnect(url, keys["One at a time"], model_id, seen)
        check_gemini_cli(entry, output, url, keys["MCP client"])
        if sabotage:
            broken = start_sabotaged(install, r53)
            wait_routable(install, broken, keys["MCP client"], model_id)
            with must_fail("list_models and model_status show the model to a key outside its policy"):
                outside_listing(broken, keys["Elsewhere"], model_id)
            with must_fail("ask_model serves the model to a key outside its policy"):
                outside_ask(broken, keys["Elsewhere"], model_id, seen)
        RECORD["passed"] = True
    except BaseException as exc:
        RECORD["passed"] = False
        RECORD["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        RECORD["passes"] = list(R78.PASSES)
        (output / "result.json").write_text(json.dumps(RECORD, indent=2), encoding="utf-8")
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
    parser.add_argument("--output", type=Path)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--sabotage", action="store_true", help="also run step 6")
    parser.add_argument("--serve")
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve, args.directory, args.port)
        return 0
    if args.output is None or args.models is None:
        parser.error("--output and --models are required")
    run(args.output.resolve(), args.models.resolve(), args.sabotage)
    print(f"\n{len(R78.PASSES)} checks passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
