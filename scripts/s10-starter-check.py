"""The starter set the Library ranks from a hub, for an 8 GB GPU and 16 GB RAM.

Row 80 (specs#157): the Library no longer ships a reviewed list; it ranks
the hub's own 30-day downloads at request time and keeps the answer a day.
This serves the hub answer recorded on 2026-12-12 (the library's
`tests/fixtures/hub-starter-2026-12-12.json`: one listing call, the file
lists of the repos the ranking opened, and the KV block and tensor sums of
each picked file) from a fake hub on a free loopback port, points the
Library's own hub client and ranking at it over a real socket, and checks:

  1. the ranking: one listing call, the five picks the recording names, and
     the answer kept on disk;
  2. the 8 GB GPU / 16 GB RAM pick, in decimal and binary units: it fits on
     the card, or is a mixture-of-experts entry whose experts sit in system
     memory while the rest fits (moe-aware-fit call B, 2026-09-30); a dense
     model split across card and RAM is never a first model. With the
     recording, that is the 30B MoE (Qwen/Qwen3.6-35B-A3B) with its experts in
     RAM, as the shipped list's was (A3c);
  3. no graphics card and 16 GB RAM: the S80-C4 size rule picks the 4B;
  4. the hub going away: a day later the kept ranking is still served, with
     its own date and `hubReachable: false` and the cause in its notes; a
     Library with nothing kept answers empty with the cause.

This is a capacity fixture, not evidence from a physical 8 GB card. No GPU,
no network beyond loopback, never ports 8079-8083 or 8279-8283.

Run with the library installed (editable is fine) and its checkout beside
specs, as CI lays them out: python specs/scripts/s10-starter-check.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parents[1] / "library" / "tests" / "fixtures" / "hub-starter-2026-12-12.json"
FORBIDDEN_PORTS = set(range(8079, 8084)) | set(range(8279, 8284))
GB, GIB = 10**9, 1024**3

EXPECTED_PICKS = {
    "4B": "Qwen/Qwen3.5-4B",
    "8B": "Qwen/Qwen3.5-9B",
    "14B": "google/gemma-4-12B-it",
    "30B": "Qwen/Qwen3.8-27B",
    "30B MoE": "Qwen/Qwen3.6-35B-A3B",
}

FAILURES: list[str] = []


def check(label: str, ok: bool, detail: object = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + ("" if ok else f"  -- {detail}"), flush=True)
    if not ok:
        FAILURES.append(label)


# -- a GGUF header from the recorded KV --------------------------------------

T_UINT32, T_INT32, T_FLOAT32, T_BOOL, T_STRING, T_ARRAY, T_UINT64 = 4, 5, 6, 7, 8, 9, 10
I8 = 24


def _string(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def _scalar(value: Any) -> tuple[int, bytes]:
    if isinstance(value, bool):
        return T_BOOL, struct.pack("<?", value)
    if isinstance(value, int):
        if 0 <= value < 2**32:
            return T_UINT32, struct.pack("<I", value)
        return T_UINT64, struct.pack("<Q", value)
    if isinstance(value, float):
        return T_FLOAT32, struct.pack("<f", value)
    if isinstance(value, str):
        return T_STRING, _string(value)
    raise TypeError(f"no GGUF encoding for {value!r}")


def _value(value: Any) -> bytes:
    if isinstance(value, list):
        if not value:
            return struct.pack("<IIQ", T_ARRAY, T_INT32, 0)
        if isinstance(value[0], bool):
            kind, body = T_BOOL, b"".join(struct.pack("<?", v) for v in value)
        elif isinstance(value[0], int):
            kind, body = T_INT32, b"".join(struct.pack("<i", v) for v in value)
        elif isinstance(value[0], float):
            kind, body = T_FLOAT32, b"".join(struct.pack("<f", v) for v in value)
        else:
            kind, body = T_STRING, b"".join(_string(str(v)) for v in value)
        return struct.pack("<IIQ", T_ARRAY, kind, len(value)) + body
    kind, body = _scalar(value)
    return struct.pack("<I", kind) + body


def gguf_header(kv: dict[str, Any], *, tensor_bytes: int, expert_bytes: int) -> bytes:
    """A GGUF's KV block and tensor table (one I8 tensor for the experts'
    bytes, one for the rest), with no tensor data."""
    tensors = [("blk.0.attn_q.weight", tensor_bytes - expert_bytes)]
    if expert_bytes:
        tensors.append(("blk.0.ffn_up_exps.weight", expert_bytes))
    body = bytearray(b"GGUF")
    body += struct.pack("<IQQ", 3, len(tensors), len(kv))
    for key, value in kv.items():
        body += _string(key) + _value(value)
    offset = 0
    for name, size in tensors:
        body += _string(name) + struct.pack("<I", 1) + struct.pack("<Q", size)
        body += struct.pack("<IQ", I8, offset)
        offset += size
    return bytes(body)


# -- the recorded hub ----------------------------------------------------------


class RecordedHub(BaseHTTPRequestHandler):
    """The hub endpoints the ranking calls, answering from the recording."""

    data: dict[str, Any] = {}
    calls: list[str] = []

    def log_message(self, *_: object) -> None:
        pass

    def _send(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json" if status != 206 else "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        if path == "/api/models":
            self.calls.append("listing")
            limit = int((parse_qs(parts.query).get("limit") or ["100"])[0])
            self._send(200, json.dumps(self.data["listing"][:limit]).encode())
            return
        tree = re.fullmatch(r"/api/models/(.+)/tree/main", path)
        if tree:
            repo = tree.group(1)
            self.calls.append(f"tree {repo}")
            files = self.data["trees"].get(repo)
            if files is None:
                self._send(401, b'{"error": "Invalid username or password."}')
                return
            rows = [
                {
                    "type": "file",
                    "path": f["path"],
                    "size": f["size"],
                    "lfs": {"oid": f.get("sha256") or "0" * 64, "size": f["size"]},
                }
                for f in files
            ]
            self._send(200, json.dumps(rows).encode())
            return
        resolve = re.fullmatch(r"/(.+?/.+?)/resolve/main/(.+)", path)
        if resolve:
            key = f"{resolve.group(1)}/{resolve.group(2)}"
            self.calls.append(f"range {key}")
            header = self.data["headers"].get(key)
            if header is None:
                self._send(404, b'{"error": "Entry not found"}')
                return
            raw = gguf_header(
                header["kv"],
                tensor_bytes=header["tensorBytes"],
                expert_bytes=header["expertBytes"] or 0,
            )
            wanted = self.headers.get("Range", "")
            first, last = map(int, wanted.removeprefix("bytes=").split("-"))
            chunk = raw[first : last + 1]
            size = next(
                (f["size"] for f in self.data["trees"].get(resolve.group(1), [])
                 if f["path"] == resolve.group(2)),
                len(raw),
            )
            self._send(206, chunk, {"Content-Range": f"bytes {first}-{first + len(chunk) - 1}/{size}"})
            return
        # How the hub answers for a repo it will not show: 401, not 404.
        self._send(401, b'{"error": "Invalid username or password."}')


def free_port() -> int:
    for _ in range(20):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in FORBIDDEN_PORTS:
            return port
    raise SystemExit("no quiet loopback port found")


# -- the checks ----------------------------------------------------------------


def budget(vram: int, ram: int) -> Any:
    from eugene_plexus_library._generated.models import MemoryBudget

    gpus = 1 if vram else 0
    return MemoryBudget(
        vramFreeBytes=vram,
        vramTotalBytes=vram,
        largestGpuFreeBytes=vram,
        ramAvailableBytes=ram,
        ramTotalBytes=ram,
        gpuCount=gpus,
        unifiedMemory=False,
        source="override",
    )


def score(listed: Any, vram: int, ram: int) -> Any:
    from eugene_plexus_library import starter
    from eugene_plexus_library._generated.models import KvCacheType

    return starter.build(
        listed, budget=budget(vram, ram), context_length=8192, kv_cache_type=KvCacheType.f16
    )


async def run(fixture: Path) -> dict[str, Any]:
    from eugene_plexus_library import starter_live
    from eugene_plexus_library._generated.models import CatalogueSource
    from eugene_plexus_library.catalogue_sources import HubClients, address_of, label_of

    RecordedHub.data = json.loads(fixture.read_text(encoding="utf-8"))
    RecordedHub.calls = []
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), RecordedHub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    source = CatalogueSource.model_validate(
        {"id": "huggingface", "kind": "hf_hub", "label": "Hugging Face", "address": f"http://127.0.0.1:{port}"}
    )
    hubs = HubClients(lambda: [source], lambda: True)
    _, client = hubs.resolve(None)
    hub = starter_live.Hub(address=address_of(source), label=label_of(source), client=client)
    now = [time.time()]
    record: dict[str, Any] = {"recordedAt": RecordedHub.data.get("recordedAt"), "hubPort": port}

    with tempfile.TemporaryDirectory(prefix="ep-s10-starter-", ignore_cleanup_errors=True) as raw:
        cache = Path(raw) / "library-state.starter.json"
        live = starter_live.StarterLive(cache, clock=lambda: now[0])
        try:
            # 1. The ranking, from a cold cache, on the click path.
            started = time.perf_counter()
            listed = await live.answer(hub, architectures=None)
            record["coldSeconds"] = round(time.perf_counter() - started, 3)
            picks = {e.size_class: e.base_model for e in listed.entries}
            record["picks"] = picks
            record["hubCalls"] = {
                "listing": RecordedHub.calls.count("listing"),
                "tree": sum(c.startswith("tree ") for c in RecordedHub.calls),
                "range": sum(c.startswith("range ") for c in RecordedHub.calls),
            }
            check("1 one listing call ranks every class", record["hubCalls"]["listing"] == 1, record["hubCalls"])
            check("1 the picks are the recording's, one per class", picks == EXPECTED_PICKS, picks)
            check("1 the hub is named and reachable", listed.hub == "Hugging Face" and listed.hub_reachable is True,
                  (listed.hub, listed.hub_reachable))
            check("1 the ranking is kept on disk", cache.is_file() and json.loads(cache.read_text(encoding="utf-8"))
                  .get("hub", {}).get("address") == hub.address)
            ranked_at = listed.ranked_at

            # 2. An 8 GB GPU with 16 GB of RAM.
            record["gpu8"] = []
            for label, unit in (("GB (decimal)", GB), ("GiB (binary)", GIB)):
                scored = score(listed, 8 * unit, 16 * unit)
                chosen = scored.recommended.sizeClass if scored.recommended else None
                selected = next((m for m in scored.models if m.sizeClass == chosen), None)
                ok = selected is not None and selected.fit is not None
                on_card = selected.fit.requiredBytes if ok else None
                if ok and selected.fit.verdict.value != "fits":
                    ok = (selected.fit.verdict.value in ("tight", "split")
                          and selected.fit.offload is not None
                          and selected.fit.offload.value == "experts"
                          and bool(selected.fit.expertBytes)
                          and selected.fit.requiredBytes <= 24 * unit)
                    on_card = selected.fit.requiredBytes - (selected.fit.expertBytes or 0)
                check(f"2 {label}: the pick runs on the card or with only its experts in RAM",
                      ok and on_card is not None and on_card <= 8 * unit,
                      (chosen, selected.fit if selected else None))
                check(f"2 {label}: the pick is the 30B MoE, Qwen/Qwen3.6-35B-A3B, experts in RAM",
                      chosen == "30B MoE" and selected is not None
                      and selected.baseModel == "Qwen/Qwen3.6-35B-A3B"
                      and selected.fit.offload is not None and selected.fit.offload.value == "experts",
                      (chosen, selected.baseModel if selected else None))
                record["gpu8"].append({
                    "capacityUnits": label, "contextTokens": 8192, "recommendedClass": chosen,
                    "model": selected.baseModel if selected else None,
                    "verdict": selected.fit.verdict.value if ok else None, "onCardBytes": on_card,
                    "candidates": [{"class": m.sizeClass, "verdict": m.fit.verdict.value if m.fit else None,
                                    "requiredBytes": m.fit.requiredBytes if m.fit else None}
                                   for m in scored.models],
                })

            # 3. No graphics card, 16 GB of RAM: the size rule (S80-C4).
            cpu = score(listed, 0, 16 * GIB)
            cpu_class = cpu.recommended.sizeClass if cpu.recommended else None
            record["cpu16"] = {"recommendedClass": cpu_class,
                               "reason": cpu.recommended.reason if cpu.recommended else None}
            check("3 no GPU, 16 GiB RAM: the 4B, by the file-size rule",
                  cpu_class == "4B" and "size rule" in (cpu.recommended.reason or ""), record["cpu16"])

            # 4. The hub goes away. A day later the kept ranking is served,
            # dated, marked unreachable, with the cause.
            server.shutdown()
            server.server_close()
            now[0] += starter_live.FRESH_SECONDS + 60
            calls_before = len(RecordedHub.calls)
            offline = await live.answer(hub, architectures=None)
            deadline = time.perf_counter() + 20
            while offline.hub_reachable is not False and time.perf_counter() < deadline:
                await asyncio.sleep(0.1)
                offline = await live.answer(hub, architectures=None)
            record["offline"] = {"hubReachable": offline.hub_reachable, "notes": offline.notes,
                                 "picks": [e.size_class for e in offline.entries]}
            check("4 the kept ranking is served when the hub is gone",
                  {e.size_class: e.base_model for e in offline.entries} == EXPECTED_PICKS, record["offline"])
            check("4 it keeps its own date and says the hub cannot be reached",
                  offline.ranked_at == ranked_at and offline.hub_reachable is False, record["offline"])
            check("4 the notes name the cause", bool(offline.notes), offline.notes)
            check("4 the gone hub received nothing", len(RecordedHub.calls) == calls_before)
            gpu_offline = score(offline, 8 * GIB, 16 * GIB)
            check("4 the offline answer still recommends the same pick for 8 GB",
                  gpu_offline.recommended is not None
                  and gpu_offline.recommended.sizeClass == record["gpu8"][1]["recommendedClass"],
                  gpu_offline.recommended)
            check("4 on the wire: hubReachable false and the ranking's date",
                  gpu_offline.hubReachable is False and gpu_offline.rankedAt == ranked_at,
                  (gpu_offline.hubReachable, gpu_offline.rankedAt))

            # A Library with nothing kept, and the hub gone.
            empty_live = starter_live.StarterLive(Path(raw) / "fresh" / "library-state.starter.json")
            try:
                empty = await empty_live.answer(hub, architectures=None)
            finally:
                await empty_live.aclose()
            record["offlineEmpty"] = {"models": len(empty.entries), "hubReachable": empty.hub_reachable,
                                      "notes": empty.notes}
            check("4 nothing kept and no hub: an empty answer with the cause",
                  not empty.entries and empty.hub_reachable is False and bool(empty.notes),
                  record["offlineEmpty"])
        finally:
            await live.aclose()
            await hubs.aclose()
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fixture", type=Path, default=FIXTURE, help="the recorded hub answer")
    parser.add_argument("--output", type=Path, help="write the run's record as JSON")
    args = parser.parse_args()
    # Loopback only, whatever proxy the environment names; and no ambient
    # Eugene settings, though nothing here starts an agent.
    for key in [k for k in os.environ if k.upper().startswith("EUGENE_PLEXUS_")]:
        del os.environ[key]
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    if not args.fixture.is_file():
        print(f"FAIL  the recorded hub answer is not at {args.fixture}", flush=True)
        return 1
    record = asyncio.run(run(args.fixture))
    text = json.dumps(record, indent=2, default=str)
    print(text)
    if args.output:
        args.output.write_text(text, encoding="utf-8", newline="\n")
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed: {', '.join(FAILURES)}", flush=True)
        return 1
    print("every check passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
