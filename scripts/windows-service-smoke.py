"""Opt-in Windows CI service smoke test; never run against an installed node.

Creates a uniquely named service and disposable venv/config. Requires an
already elevated process; never requests UAC. Starts one isolated companion
driver in safe mode, without an engine or access to an installed node's state.
"""

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
import winreg

import httpx
import win32api
import win32con
import win32event
import win32service
import win32serviceutil
import win32evtlog

from ci_cleanup import temporary_directory, wait_for_holders


def open_service_process(name):
    """Keep the exact process handle while SCM still reports its PID."""
    # StartService can return in START_PENDING, where the PID is not valid.
    win32serviceutil.WaitForServiceStatus(name, win32service.SERVICE_RUNNING, 45)
    manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
    try:
        service = win32service.OpenService(manager, name, win32service.SERVICE_QUERY_STATUS)
        try:
            pid = win32service.QueryServiceStatusEx(service)["ProcessId"]
            if not pid:
                raise AssertionError("the test service has no running process")
            return win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        finally:
            win32service.CloseServiceHandle(service)
    finally:
        win32service.CloseServiceHandle(manager)


def wait_for_process_exit(handle):
    # SERVICE_STOPPED can precede process exit. Its cwd still holds the temp
    # directory open until the process exits (specs#140). Do not hide a hang.
    try:
        if win32event.WaitForSingleObject(handle, 45_000) != win32event.WAIT_OBJECT_0:
            print("FAIL: the test service process did not exit within 45 seconds", flush=True)
            raise AssertionError("the test service process did not exit within 45 seconds")
    finally:
        handle.Close()


def main():
    if (
        os.environ.get("EP_SERVICE_SMOKE") != "1"
        or not ctypes.windll.shell32.IsUserAnAdmin()
    ):
        raise SystemExit("Set EP_SERVICE_SMOKE=1 on an elevated disposable CI runner")
    name = "EPServiceSmoke" + uuid.uuid4().hex[:12]
    with temporary_directory(prefix="ep-service-smoke-") as temp:
        root = Path(temp)
        venv = root / "venv"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "venv",
                "--system-site-packages",
                "--without-pip",
                str(venv),
            ],
            check=True,
        )
        python = venv / "Scripts/python.exe"
        subprocess.run(
            [
                str(python),
                "-c",
                "from eugene_plexus_agent.winservice import _prepare_service_host; _prepare_service_host()",
            ],
            check=True,
        )
        config = root / "agent.yaml"
        port = 18779
        driver_port = 18781
        driver_config = root / "driver.yaml"
        driver_config.write_text("{}\n", encoding="utf-8")
        config.write_text(json.dumps({"components": [{
            "name": "service-smoke-driver", "kind": "inference-driver",
            "url": f"http://127.0.0.1:{driver_port}", "safeMode": True,
            "spawn": {"configFile": str(driver_config)},
        }]}), encoding="utf-8")
        installed = False
        process_handle = None
        try:
            win32serviceutil.InstallService(
                "eugene_plexus_agent.winservice.EugenePlexusAgentService",
                name,
                name,
                exeName=str(venv / "Scripts/pythonservice.exe"),
            )
            installed = True
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                rf"SYSTEM\CurrentControlSet\Services\{name}",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(
                    key,
                    "Environment",
                    0,
                    winreg.REG_MULTI_SZ,
                    [
                        f"EUGENE_PLEXUS_AGENT_CONFIG_FILE={config}",
                        "EUGENE_PLEXUS_AGENT_DEFAULT_TOPOLOGY=false",
                        f"EUGENE_PLEXUS_AGENT_BIND_PORT={port}",
                        "EUGENE_PLEXUS_AGENT_BIND_HOST=127.0.0.1",
                        f"PATH={os.environ['SYSTEMROOT']}\\System32",
                    ],
                )
            win32serviceutil.StartService(name)
            process_handle = open_service_process(name)
            with httpx.Client(trust_env=False, timeout=2) as client:
                deadline = time.perf_counter() + 45
                while time.perf_counter() < deadline:
                    try:
                        response = client.get(f"http://127.0.0.1:{port}/healthz")
                        if response.status_code == 200:
                            print(
                                "PASS: LocalSystem service starts from an isolated venv without Python on PATH"
                            )
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.3)
                else:
                    raise AssertionError("service did not answer health check")
                deadline = time.perf_counter() + 45
                while time.perf_counter() < deadline:
                    try:
                        response = client.get(f"http://127.0.0.1:{driver_port}/healthz")
                        if response.status_code == 200:
                            assert response.json()["component"] == "inference-driver"
                            print("PASS: LocalSystem service launches a real companion driver")
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.3)
                else:
                    raise AssertionError("service's companion driver did not start")
            win32serviceutil.StopService(name)
            win32serviceutil.WaitForServiceStatus(
                name, win32service.SERVICE_STOPPED, 45
            )
            print("PASS: service stops cleanly through SCM")
        except BaseException:
            print("SCM status:", win32serviceutil.QueryServiceStatus(name), flush=True)
            for channel in ("Application", "System"):
                handle = win32evtlog.OpenEventLog(None, channel)
                try:
                    events = win32evtlog.ReadEventLog(
                        handle,
                        win32evtlog.EVENTLOG_BACKWARDS_READ
                        | win32evtlog.EVENTLOG_SEQUENTIAL_READ,
                        0,
                    )
                    for event in events[:60]:
                        if event.SourceName in (
                            "Python Service",
                            "EugenePlexusAgent",
                            "Service Control Manager",
                        ):
                            print(
                                channel,
                                event.TimeGenerated,
                                event.EventID,
                                event.StringInserts,
                                flush=True,
                            )
                finally:
                    win32evtlog.CloseEventLog(handle)
            for log in root.rglob("*.log"):
                print(
                    log.name,
                    "\n".join(log.read_text(errors="replace").splitlines()[-35:]),
                )
            raise
        finally:
            try:
                if installed:
                    try:
                        if (
                            win32serviceutil.QueryServiceStatus(name)[1]
                            != win32service.SERVICE_STOPPED
                        ):
                            win32serviceutil.StopService(name)
                            win32serviceutil.WaitForServiceStatus(
                                name, win32service.SERVICE_STOPPED, 45
                            )
                    finally:
                        win32serviceutil.RemoveService(name)
            finally:
                if process_handle is not None:
                    wait_for_process_exit(process_handle)
                # The service process is gone, but a companion it started can
                # outlive it and hold the folder. Wait for it by name, and fail
                # naming it if it stays (specs#140).
                wait_for_holders(root)
    print(json.dumps({"service": name, "removed": True}))


if __name__ == "__main__":
    main()
