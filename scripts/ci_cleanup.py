"""Dispose of owned CI fixtures after short Windows sharing violations."""

import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


def holders(root: Path, processes=None) -> list[dict]:
    """Name the processes whose folder, program or arguments sit inside root.

    A folder that will not delete is held by a process (its working directory
    or a path in its arguments) or by something that is not one (a scanner).
    This finds the first kind, so a failure can name it. psutil is read late:
    only a Windows CI run asks, and the callers that already depend on it.
    """
    if processes is None:
        import psutil

        processes = psutil.process_iter()
    key = os.path.normcase(str(root))
    found = []
    for process in processes:
        if process.pid == os.getpid():
            continue
        why = []
        # Any probe can fail for a process that is ending or not ours.
        for label, probe in (
            ("cwd", lambda: process.cwd()),
            ("exe", lambda: process.exe()),
            ("args", lambda: " ".join(process.cmdline())),
        ):
            try:
                value = probe()
            except Exception:  # noqa: BLE001
                continue
            if key in os.path.normcase(str(value)):
                why.append(f"{label}={value}")
        if why:
            try:
                name = process.name()
            except Exception:  # noqa: BLE001
                name = "?"
            found.append(
                {"process": process, "pid": process.pid, "name": name, "why": why}
            )
    return found


def describe(found: list[dict]) -> str:
    return "; ".join(
        f"pid {item['pid']} {item['name']} ({', '.join(item['why'])})"
        for item in found
    )


def wait_for_holders(root: Path, seconds: float = 30, processes=None) -> None:
    """Wait for every process still holding root, then fail naming any left.

    A process that ends inside the window passes; one that outlives it fails
    the run and is killed so the runner is not left wedged.
    """
    deadline = time.perf_counter() + seconds
    reported = None
    while True:
        found = holders(root, processes() if callable(processes) else processes)
        if not found:
            return
        text = describe(found)
        if text != reported:
            print(f"Waiting for processes to release the test directory: {text}", flush=True)
            reported = text
        if time.perf_counter() >= deadline:
            for item in found:
                try:
                    item["process"].kill()
                except Exception:  # noqa: BLE001
                    pass
            raise AssertionError(
                f"processes still held the test directory {seconds:g} seconds "
                f"after the service stopped: {text}"
            )
        time.sleep(0.5)


#: A folder nothing names is retried this long. A folder a process names (often
#: the console host Windows keeps for a hidden child, which can outlast the child
#: by many seconds) is retried the longer HOLDER_SECONDS, then fails naming it.
UNNAMED_SECONDS = 10
HOLDER_SECONDS = 30


def _named(owned: Path) -> str:
    try:
        return describe(holders(owned))
    except Exception:  # noqa: BLE001  (no psutil: nothing to add)
        return ""


def cleanup(directory: tempfile.TemporaryDirectory, owned: Path) -> None:
    started = time.perf_counter()
    reported = False
    shown = ""
    while True:
        # Recheck the exact owned target before every recursive removal.
        if Path(directory.name).resolve() != owned:
            raise RuntimeError("Temporary directory cleanup target changed")
        try:
            directory.cleanup()
            return
        except PermissionError as error:
            if getattr(error, "winerror", None) != 32:
                raise
            if not reported:
                print(
                    f"Waiting for the test directory to be released: {error}",
                    flush=True,
                )
                reported = True
            named = _named(owned)
            if named and named != shown:
                print(f"Held by: {named}", flush=True)
                shown = named
            allowed = HOLDER_SECONDS if named else UNNAMED_SECONDS
            if time.perf_counter() - started >= allowed:
                if not named:
                    print(
                        "Held by: no process names the folder in its working "
                        "directory, program or arguments",
                        flush=True,
                    )
                raise
            time.sleep(0.25)


@contextmanager
def temporary_directory(*, prefix: str, dir=None):
    # Only the guarded explicit cleanup may remove this directory, including
    # when cleanup refuses a changed target or fails on a persistent lock.
    directory = tempfile.TemporaryDirectory(prefix=prefix, dir=dir, delete=False)
    owned = Path(directory.name).resolve()
    try:
        yield str(owned)
    finally:
        cleanup(directory, owned)
