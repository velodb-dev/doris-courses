"""One active course per dedicated learner host. No volume or container deletion."""

import asyncio
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import uuid

FAMILIES = {"doris-rta": "doris-rta", "doris-dw": "doris-warehousing", "doris-obs": "doris-obs"}
STATE = Path("/var/lib/doris-workshop/environments/state.json")
PROBE = "/version?doris-workshop-guard=check"


def owner(name, project=""):
    """Match generated Compose names (including one-offs) and docker run names."""
    for kernel, prefix in FAMILIES.items():
        for value in (project, name.lstrip("/")):
            if value == prefix or value.startswith(prefix + "-"):
                return kernel
    return None


def docker(*args, timeout=15):
    return subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, check=True).stdout.strip()


def inventory():
    result = {kernel: [] for kernel in FAMILIES}
    rows = docker("ps", "--no-trunc", "--format",
                  '{{.ID}}|{{.Names}}|{{.Label "com.docker.compose.project"}}')
    for line in rows.splitlines():
        identifier, name, project = line.split("|", 2)
        kernel = owner(name, project)
        if kernel:
            result[kernel].append(identifier)
    return result


def require_guard():
    # After a live configuration reload, Docker info may still list the old
    # plugins. Verify an actual read-only request through the engine instead.
    response = subprocess.run(["curl", "--silent", "--show-error", "--unix-socket",
                               "/var/run/docker.sock", "http://localhost" + PROBE],
                              check=True, capture_output=True, text=True, timeout=10)
    if "authorization denied by plugin doris-workshop: course guard active" not in json.loads(response.stdout).get("message", ""):
        raise RuntimeError("Course guard is unavailable")


def boot(kernel):
    """Use the same sandbox checks and setup as the course, never run learner cells."""
    # The OBS setup script updates an IPython DisplayHandle for each step.
    # Outside a Notebook, display() returns None unless a shell is initialized.
    from IPython.core.interactiveshell import InteractiveShell
    InteractiveShell.instance()
    if kernel == "doris-dw":
        from dw_course.docker_runtime import prepare_environment
        prepare_environment(start=True)
    else:
        from doris_course import DorisLab
        lab = DorisLab(lab_dir=Path.cwd())
        connection = lab.prepare_environment()
        if kernel == "doris-rta" and connection is None:
            raise RuntimeError("Doris did not become ready")


async def start_sandbox(kernel, directory):
    process = await asyncio.create_subprocess_exec(
        str(directory / ".venv/bin/python"), "-I", str(Path(__file__).resolve()), kernel,
        cwd=directory, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "VIRTUAL_ENV": str(directory / ".venv"),
             "PATH": str(directory / ".venv/bin") + os.pathsep + os.environ["PATH"]})
    try:
        code = await asyncio.wait_for(process.wait(), 2400)
    finally:
        if process.returncode is None:
            # A timeout must also cancel any in-flight compose/git children.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()
    if code:
        raise RuntimeError("Sandbox startup failed")


class Environments:
    """Owned by the single Jupyter server. All state transitions run on its IOLoop."""

    def __init__(self, plan, source, state=STATE):
        self.roots = {c["kernel"]: Path(source) / c["course_dir"] for c in plan["courses"]}
        if set(self.roots) != set(FAMILIES):
            raise ValueError("Combined workshop requires RTA, DW and OBS")
        self.state = state
        self.kernels = None
        self.lock = asyncio.Lock()
        self.task = None
        self.current = {"kernel": None, "phase": "stopped", "revision": "initial"}
        if state.exists():
            previous = json.loads(state.read_text())
            kernel = previous["kernel"]
            if (set(previous) != {"kernel", "phase", "revision"}
                    or not isinstance(previous["revision"], str)
                    or not ((kernel is None and previous["phase"] == "stopped")
                            or (kernel in self.roots and previous["phase"] in ("starting", "running", "stopping", "failed")))):
                raise ValueError("Invalid saved environment")
            self.current = previous
            # A service restart cannot prove completion of an interrupted transition.
            if previous["phase"] in ("starting", "stopping"):
                self.set_state(kernel, "failed")

    def set_state(self, kernel, phase):
        value = {"kernel": kernel, "phase": phase, "revision": uuid.uuid4().hex}
        temporary = self.state.with_suffix(".tmp")
        temporary.write_text(json.dumps(value))
        temporary.replace(self.state)
        self.current = value

    def ready(self, kernel):
        return self.current["kernel"] == kernel and self.current["phase"] == "running"

    async def recover(self):
        """Reconcile after Jupyter/host restarts, without booting a course on a GET."""
        await asyncio.to_thread(require_guard)
        actual = await asyncio.to_thread(inventory)
        running = {k for k, ids in actual.items() if ids}
        kernel = self.current["kernel"]
        if running - {kernel}:
            # Never open another gate when more than one family is present.
            self.set_state(sorted(running - {kernel})[0], "failed")
        elif kernel and not running:
            self.set_state(None, "stopped")

    def request(self, kernel, action, revision):
        if (kernel not in self.roots or revision != self.current["revision"]
                or self.task is not None):
            return False
        if action == "start" and self.current["kernel"] is None:
            phase = "starting"
        elif action == "stop" and kernel == self.current["kernel"]:
            phase = "stopping"
        else:
            return False
        # Reserve synchronously before yielding, even for two requests from different tabs.
        self.set_state(kernel, phase)
        self.task = asyncio.create_task(self.transition(kernel, action))
        return True

    async def transition(self, kernel, action):
        try:
            async with self.lock:
                if action == "start":
                    await asyncio.to_thread(require_guard)
                    before = await asyncio.to_thread(inventory)
                    if any(ids for k, ids in before.items() if k != kernel):
                        raise RuntimeError("Another course is still running")
                    await start_sandbox(kernel, self.roots[kernel])
                    after = await asyncio.to_thread(inventory)
                    if {k for k, ids in after.items() if ids} != {kernel}:
                        raise RuntimeError("Course services did not start")
                    self.set_state(kernel, "running")
                else:
                    for kid in list(self.kernels.list_kernel_ids()):
                        if self.kernels.get_kernel(kid).kernel_name == kernel:
                            await self.kernels.shutdown_kernel(kid, now=True)
                    active = (await asyncio.to_thread(inventory))[kernel]
                    if active:
                        await asyncio.to_thread(docker, "stop", "--timeout", "45", *active, timeout=180)
                    remaining = await asyncio.to_thread(inventory)
                    leftover = next((k for k, ids in remaining.items() if ids), None)
                    self.set_state(leftover, "failed" if leftover else "stopped")
        except Exception:
            # Keep the reservation until an explicit Stop confirms zero residuals.
            self.set_state(kernel, "failed")
        finally:
            self.task = None


def manager_class(environments):
    from jupyter_server.services.kernels.kernelmanager import AsyncMappingKernelManager
    from tornado.web import HTTPError

    class CourseKernelManager(AsyncMappingKernelManager):
        async def start_kernel(self, *, kernel_id=None, **kwargs):
            if environments.task:
                raise HTTPError(409, "Wait for the course environment to finish changing.")
            async with environments.lock:
                name = (self.get_kernel(kernel_id).kernel_name if kernel_id and kernel_id in self else
                        kwargs.get("kernel_name") or self.default_kernel_name)
                if not environments.ready(name):
                    raise HTTPError(409, "Start this course on the course outline first.")
                return await super().start_kernel(kernel_id=kernel_id, **kwargs)

        async def restart_kernel(self, kernel_id, *args, **kwargs):
            if environments.task:
                raise HTTPError(409, "Wait for the course environment to finish changing.")
            async with environments.lock:
                if not environments.ready(self.get_kernel(kernel_id).kernel_name):
                    raise HTTPError(409, "This course is stopped.")
                return await super().restart_kernel(kernel_id, *args, **kwargs)

    return CourseKernelManager


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        require_guard()
    else:
        sys.path.insert(0, str(Path.cwd()))
        boot(sys.argv[1])
