"""Acceptance waits that say what they saw when they give up (specs#152).

A wait that ends with "Timed out waiting for site: None" forces a rerun to find
out why. This one names the last thing it observed (the exception, or the status
and body of the last answer), whether each process still runs or exited with
what code, and the tail of the waited-for process's own log.
"""

import time
from pathlib import Path


def log_tail(path, lines: int = 20, limit: int = 1500) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return f"(no log: {error})"
    tail = "\n".join(text.splitlines()[-lines:])[-limit:]
    return tail or "(the log is empty)"


def observe_health(client, url: str, seen: dict) -> bool:
    """GET url/healthz; keep the answer in seen['last']; true only on 200."""
    response = client.get(url + "/healthz")
    seen["last"] = f"GET {url}/healthz answered {response.status_code}: {response.text[:300]}"
    return response.status_code == 200


def wait_for(
    check,
    label: str,
    *,
    seconds: float = 90,
    processes=None,
    logs=None,
    subject: str | None = None,
    seen: dict | None = None,
    errors: tuple = (),
    pause: float = 0.2,
):
    """Return check()'s first truthy value, or fail saying what was observed.

    processes maps a name to a Popen, logs a name to its log file. subject
    names the process the wait is for; its log tail joins the failure.
    errors are the exceptions that mean "not yet"; the last one is reported.
    """
    processes = processes if processes is not None else {}
    logs = logs if logs is not None else {}
    seen = seen if seen is not None else {}
    deadline = time.perf_counter() + seconds
    last = None
    while time.perf_counter() < deadline:
        for name, process in processes.items():
            code = process.poll()
            if code is not None:
                raise AssertionError(
                    f"{name} exited with code {code} while waiting for {label}; "
                    f"last observation: {last or seen.get('last')}; "
                    f"{name} log tail:\n{log_tail(logs[name]) if name in logs else '(no log)'}"
                )
        try:
            value = check()
            if value:
                return value
        except errors as exc:
            last = f"{type(exc).__name__}: {str(exc)[:400]}"
            seen.pop("last", None)
        time.sleep(pause)
    states = ", ".join(
        f"{name} {'running' if process.poll() is None else f'exited {process.poll()}'}"
        for name, process in processes.items()
    )
    observed = seen.get("last") or last or "nothing: the check never answered"
    tail = ""
    if subject and subject in logs:
        tail = f"\n{subject} log tail:\n{log_tail(logs[subject])}"
    raise AssertionError(
        f"Timed out waiting for {label} after {seconds:g}s. "
        f"Last observation: {observed}. Processes: {states or 'none'}.{tail}"
    )
