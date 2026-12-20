"""Altare-only, local durable service jobs. No shell, user commands, or provider API.

The API and independent Supervisor worker share one private, atomic state file.
The controller is not a network server. Importing on Windows is safe.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid

ROOT = Path("/root/streamvolt")
DIRECTORY = Path("/root/streamvolt-runtime/service-control")
SUPERVISOR = "/usr/bin/supervisorctl"
PYTHON = str(ROOT / ".venv/bin/python")
NAMES = {
    "backend": "streamvolt-backend",
    "nginx": "streamvolt-nginx",
    "discord": "streamvolt-discord",
    "tunnel": "streamvolt-tunnel",
}
ORDER = ("backend", "nginx", "discord", "tunnel")
STATES = {"RUNNING", "STARTING", "STOPPED", "STOPPING", "BACKOFF", "FATAL", "EXITED", "UNKNOWN"}
RESTARTABLE = {"STOPPED", "EXITED", "FATAL", "BACKOFF"}
ACTIONS = {("restart", key) for key in NAMES} | {
    ("restart", "all"), ("stop", "discord"), ("start", "discord"),
    ("recover", "all"), ("check", "all"),
}
HISTORY_LIMIT = 30
STALE_SECONDS = 90


class ControllerError(RuntimeError):
    pass


def _secure(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ControllerError("Controller storage is not private.")


@contextmanager
def lock(name="state"):
    import fcntl  # Linux only, not imported by the local Windows installer.
    _secure(DIRECTORY, directory=True)
    path = DIRECTORY / (name + ".lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        _secure(path)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def initial_state():
    return {"version": 1, "discord_desired": True, "job": None, "history": [],
            "snapshot": {}, "heartbeat": 0, "recovery": None}


def read_state():
    path = DIRECTORY / "state.json"
    _secure(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise ControllerError("Controller state invalid.") from exc
    if (not isinstance(value, dict) or value.get("version") != 1
            or type(value.get("discord_desired")) is not bool
            or not isinstance(value.get("history"), list)
            or not isinstance(value.get("snapshot"), dict)
            or not isinstance(value.get("heartbeat"), (float, int))):
        raise ControllerError("Controller state invalid.")
    job = value.get("job")
    if job is not None and (not isinstance(job, dict)
            or (job.get("action"), job.get("target")) not in ACTIONS
            or job.get("status") not in ("queued", "running")):
        raise ControllerError("Controller job invalid.")
    return value


def write_state(value):
    fd, name = tempfile.mkstemp(dir=DIRECTORY, prefix=".state-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(value, file, separators=(",", ":"), allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, DIRECTORY / "state.json")
        fd = os.open(DIRECTORY, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(name).unlink(missing_ok=True)


def initialize():
    if os.name != "posix":
        raise ControllerError("Linux controller required.")
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    with lock():
        if not (DIRECTORY / "state.json").exists():
            write_state(initial_state())
        else:
            read_state()  # Never reset a previously persisted Discord hold.


def snapshot():
    with lock():
        state = read_state()
    return {**state, "available": time.time() - state["heartbeat"] <= STALE_SECONDS}


def submit(action, target, actor_id, audit_request):
    if (action, target) not in ACTIONS:
        raise ControllerError("Operation not allowed.")
    with lock():
        state = read_state()
        if time.time() - state["heartbeat"] > STALE_SECONDS:
            raise ControllerError("Controller unavailable or updating.")
        if state["job"] is not None:
            raise ControllerError("Another service operation is pending.")
        if state.get("snapshot", {}).get("recovering"):
            raise ControllerError("Automatic recovery is in progress.")
        if action == "restart" and target == "discord" and not state["discord_desired"]:
            raise ControllerError("Discord is intentionally stopped. Start it instead.")
        job = {"id": uuid.uuid4().hex, "action": action, "target": target,
               "actor_id": int(actor_id), "status": "queued", "created": time.time()}
        # Audit must commit before publishing a command. A failed write can leave an
        # audit of the request, but never an unaudited executable task.
        audit_request(job)
        state["job"] = job
        write_state(state)
        return job.copy()


def run(command, timeout=25):
    """Fixed argument lists only; subprocess output is never stored or returned to API."""
    try:
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                              errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def service_status():
    result = run([SUPERVISOR, "status", *NAMES.values()], 8)
    services = {key: {"state": "UNKNOWN", "pid": None, "uptime": None} for key in NAMES}
    if result is not None:
        for line in result.stdout.splitlines():
            fields = line.split(None, 2)
            if len(fields) < 2:
                continue
            for key, name in NAMES.items():
                if fields[0] != name or fields[1] not in STATES:
                    continue
                services[key]["state"] = fields[1]
                if fields[1] == "RUNNING" and len(fields) == 3:
                    match = re.fullmatch(r"pid (\d+), uptime ([\d:]+(?: day[s]?, [\d:]+)?)", fields[2])
                    if match:
                        services[key]["pid"] = int(match[1])
                        services[key]["uptime"] = match[2]
    return services


def control(action, key):
    if action not in ("start", "stop", "restart") or key not in NAMES:
        raise ControllerError("Operation not allowed.")
    result = run([SUPERVISOR, action, NAMES[key]], 80)
    return result is not None and result.returncode == 0


def readiness(url):
    # URLs come from fixed local paths or the production origin verified on setup.
    result = run(["/usr/bin/curl", "-fsS", "--max-time", "8", "--noproxy", "*", url], 10)
    if result is None or result.returncode:
        return False
    try:
        value = json.loads(result.stdout)
        return value == {"status": "ready", "database": "up", "timer": "running"}
    except (ValueError, TypeError):
        return False


def wait_ready(url, attempts=8):
    for attempt in range(attempts):
        if readiness(url):
            return True
        if attempt + 1 < attempts:
            time.sleep(3)
    return False


BACKEND_READY = "http://127.0.0.1:8000/ready"
PRIVATE_READY = "http://127.0.0.1:8080/api/ready"


def public_ready_url():
    # Separate private file installed explicitly by operator, not arbitrary API input.
    path = DIRECTORY / "public-origin"
    _secure(path)
    origin = path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", origin):
        raise ControllerError("Controller public origin invalid.")
    return origin + "/api/ready"


def preflight():
    result = run([PYTHON, "-m", "deployment.service_preflight"], 45)
    return result is not None and result.returncode == 0


_cpu_sample = None


def metrics():
    """Cgroup measurements only, not host RAM or CPU mistaken for sandbox quota."""
    global _cpu_sample
    data = {"memory_bytes": None, "memory_limit_bytes": None, "cpu_quota": None, "cpu_usage_percent": None,
            "disk_used_bytes": None, "disk_total_bytes": None}
    try:
        base = Path("/sys/fs/cgroup")
        data["memory_bytes"] = int((base / "memory.current").read_text())
        maximum = (base / "memory.max").read_text().strip()
        data["memory_limit_bytes"] = int(maximum) if maximum != "max" else None
        quota, period = (base / "cpu.max").read_text().split()
        data["cpu_quota"] = round(int(quota) / int(period), 2) if quota != "max" else None
        stat_values = dict(line.split() for line in (base / "cpu.stat").read_text().splitlines())
        sample = (time.monotonic(), int(stat_values["usage_usec"]))
        if _cpu_sample is not None and data["cpu_quota"]:
            elapsed = sample[0] - _cpu_sample[0]
            used = sample[1] - _cpu_sample[1]
            if elapsed > 0 and used >= 0:
                data["cpu_usage_percent"] = round(100 * used / (elapsed * 1_000_000 * data["cpu_quota"]), 1)
        _cpu_sample = sample
    except (OSError, KeyError, ValueError, ZeroDivisionError):
        pass
    try:
        disk = shutil.disk_usage(ROOT)
        data["disk_used_bytes"], data["disk_total_bytes"] = disk.used, disk.total
    except OSError:
        pass
    return data


def collect():
    return {"services": service_status(), "resources": metrics(),
            "backend_ready": readiness(BACKEND_READY),
            "private_ready": readiness(PRIVATE_READY),
            "public_ready": readiness(public_ready_url())}


def finish(state, status, message):
    job = state["job"]
    if job:
        result = {**job, "status": status, "message": message, "finished": time.time()}
        state["history"] = ([result] + state["history"])[:HISTORY_LIMIT]
        state["job"] = None


def execute(action, target, desired):
    """Return a sanitized result. Never install dependencies, migrate DB, or edit config."""
    if (action, target) not in ACTIONS:
        return False, "Operation not allowed."
    if action == "stop":
        # Intentional Discord hold is persisted before invoking Supervisor.
        current = service_status()["discord"]["state"]
        ok = current in ("STOPPED", "EXITED", "FATAL") or control("stop", "discord")
        if ok and service_status()["discord"]["state"] in ("STOPPED", "EXITED", "FATAL"):
            return True, "Discord intentionally stopped; recovery will respect the hold."
        return False, "Discord stop not verified; the hold remains active."
    if not preflight():
        return False, "Startup configuration, database, or local deployment check failed. Inspect via SSH."
    if action == "check":
        return (True, "Startup checks passed.") if all(
            readiness(url) for url in (BACKEND_READY, PRIVATE_READY, public_ready_url())
        ) else (False, "Startup checks passed, but readiness is incomplete.")
    keys = ORDER if target == "all" else (target,)
    for key in keys:
        if key == "discord" and not desired:
            continue
        current = service_status()[key]["state"]
        if current == "UNKNOWN" or current in ("STARTING", "STOPPING"):
            return False, "Supervisor status is unavailable or transitioning; retry later."
        if action == "recover" and current == "RUNNING":
            continue
        if action == "start" and current == "RUNNING":
            continue
        operation = "restart" if current == "RUNNING" else "start"
        if not control(operation, key):
            # Best effort bounded recovery of this service only; never stop other services.
            if service_status()[key]["state"] in RESTARTABLE:
                control("start", key)
            return False, "Service command failed; automatic recovery will retry stopped services."
        if service_status()[key]["state"] != "RUNNING":
            return False, "Service did not reach RUNNING; automatic recovery will retry."
        if key == "backend" and not wait_ready(BACKEND_READY):
            return False, "Backend started but readiness failed."
    if not wait_ready(PRIVATE_READY) or not wait_ready(public_ready_url()):
        return False, "Process operation completed, but endpoint readiness was not verified."
    return True, "Service operation and private/public endpoint readiness verified. Discord gateway is not probed."


def process_job():
    with lock():
        state = read_state()
        job = state["job"]
        if not job or job["status"] != "queued" or time.time() - job["created"] < 3:
            return False
        job["status"] = "running"
        job["started"] = time.time()
        if job["action"] in ("start", "stop"):
            state["discord_desired"] = job["action"] == "start"
        desired = state["discord_desired"]
        write_state(state)
    try:
        ok, message = execute(job["action"], job["target"], desired)
    except Exception:
        ok, message = False, "Controller operation failed; inspect using SSH."
    with lock():
        state = read_state()
        finish(state, "completed" if ok else "failed", message)
        write_state(state)
    return True


def reconcile():
    """Only reconcile stopped desired services; never restart RUNNING unhealthy processes."""
    with lock():
        state = read_state()
        if state["job"]:
            return
        desired = state["discord_desired"]
        states = service_status()
        if not desired and states["discord"]["state"] in ("RUNNING", "STARTING", "BACKOFF"):
            work = ("stop", "discord")
        elif any(states[key]["state"] in RESTARTABLE
                 for key in ORDER if key != "discord" or desired):
            work = ("recover", "all")
        else:
            return
        state["snapshot"]["recovering"] = True
        write_state(state)
    try:
        ok, message = execute(*work, desired)
    except Exception:
        ok, message = False, "Automatic recovery failed; inspect using SSH."
    with lock():
        state = read_state()
        state["snapshot"]["recovering"] = False
        state["recovery"] = {"status": "completed" if ok else "failed",
                             "message": message, "finished": time.time()}
        write_state(state)


def worker():
    # One worker at a time, including after Supervisor restart. No job replay.
    with lock("worker"):
        with lock():
            state = read_state()
            if state["job"]:
                finish(state, "interrupted", "Controller restarted; request was not replayed.")
            state["snapshot"]["recovering"] = False
            state["heartbeat"] = 0
            write_state(state)
        next_recovery = 0
        next_observation = 0
        while True:
            try:
                changed = process_job()
                if time.monotonic() >= next_recovery:
                    reconcile()
                    next_recovery = time.monotonic() + 60
                # Bound repeated database readiness checks on small hosts.
                if changed or time.monotonic() >= next_observation:
                    observed = collect()
                    next_observation = time.monotonic() + 30
                    with lock():
                        state = read_state()
                        state["snapshot"] = {**observed, "recovering": False}
                        state["heartbeat"] = time.time()
                        write_state(state)
            except Exception:
                # Avoid writing raw errors or paths/credentials to the service log.
                print("Controller cycle failed; inspect private deployment configuration.", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--initialize"]:
        initialize()
    elif sys.argv[1:] == ["--worker"]:
        worker()
    else:
        raise SystemExit("Use --initialize or --worker.")
