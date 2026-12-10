"""Where a customer's project actually gets installed, built and tested.

DockerSandbox is the real one: one fresh container per verification job,
with capabilities dropped, resource limits, and the network cut after
dependencies are installed, so the repo's own code never runs with network
access. The container and its copy of the code are destroyed on exit.

LocalSandbox runs the same commands in a temp dir on the host with NO
isolation. It exists only so the flow can be developed on a machine without
Docker, and is used only when AUI_SANDBOX=local is set explicitly. Never
point it at code you don't trust.

Both expose the same operations: run, write_file, disconnect_network,
connect_network, export_to, and cleanup via the context manager. npm install
scripts are switched off for every command run in either one.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

IGNORED_DIRS = ("node_modules", ".git", "dist", ".angular")
COPY_IGNORE = shutil.ignore_patterns(*IGNORED_DIRS)
SANDBOX_ENV = {"CI": "true", "NG_CLI_ANALYTICS": "false", "npm_config_ignore_scripts": "true"}


class SandboxError(Exception):
    pass


def _tail(text: str, lines: int = 60) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


class LocalSandbox:
    def __init__(self, repo: Path):
        self._tmp = tempfile.TemporaryDirectory(prefix="aui-local-sandbox-")
        self.workdir = Path(self._tmp.name) / "app"
        shutil.copytree(repo, self.workdir, ignore=COPY_IGNORE)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._tmp.cleanup()

    def run(self, command: str, timeout: int) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                command, shell=True, cwd=self.workdir, timeout=timeout,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env={**os.environ, **SANDBOX_ENV},
            )
        except subprocess.TimeoutExpired:
            return 124, f"Timed out after {timeout}s"
        return proc.returncode, _tail(proc.stdout + proc.stderr)

    def write_file(self, rel_path: str, text: str) -> None:
        # bytes, not text: on Windows text mode turns LF into CRLF
        (self.workdir / rel_path).write_bytes(text.encode("utf-8"))

    def disconnect_network(self) -> None:
        pass  # not possible without isolation - one reason this is dev-only

    def connect_network(self) -> None:
        pass

    def export_to(self, dest: Path) -> None:
        shutil.copytree(self.workdir, dest, ignore=COPY_IGNORE, dirs_exist_ok=True)


class DockerSandbox:
    APP_DIR = "/app"

    def __init__(self, repo: Path, image: str):
        if not shutil.which("docker"):
            raise SandboxError("Docker is not available on this server.")
        self.name = f"aui-job-{uuid.uuid4().hex[:12]}"
        self._docker(
            "create", "--name", self.name,
            "--memory", "3g", "--cpus", "2", "--pids-limit", "1024",
            # Everything dropped except the two that let root edit files that
            # `docker cp` left owned by the host user (ng update rewrites package.json).
            "--cap-drop", "ALL", "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER",
            "--security-opt", "no-new-privileges",
            "--workdir", self.APP_DIR,
            *[arg for k, v in SANDBOX_ENV.items() for arg in ("--env", f"{k}={v}")],
            image, "sleep", "infinity",
        )
        try:
            with tempfile.TemporaryDirectory(prefix="aui-docker-src-") as tmp:
                src = Path(tmp) / "app"
                shutil.copytree(repo, src, ignore=COPY_IGNORE)
                self._docker("cp", f"{src}{os.sep}.", f"{self.name}:{self.APP_DIR}")
            self._docker("start", self.name)
        except Exception:
            self._remove()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._remove()

    def _docker(self, *args: str, timeout: int = 120) -> str:
        proc = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            error = proc.stderr.strip()
            if "docker API" in error or "Docker daemon" in error:
                raise SandboxError("Docker isn't running on this server. Start Docker Desktop and try again.")
            raise SandboxError(f"docker {args[0]} failed: {error[:300]}")
        return proc.stdout

    def _remove(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def run(self, command: str, timeout: int) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                ["docker", "exec", self.name, "sh", "-c", command],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return 124, f"Timed out after {timeout}s"
        return proc.returncode, _tail(proc.stdout + proc.stderr)

    def write_file(self, rel_path: str, text: str) -> None:
        with tempfile.TemporaryDirectory(prefix="aui-docker-file-") as tmp:
            local = Path(tmp) / "file"
            local.write_bytes(text.encode("utf-8"))
            self._docker("cp", str(local), f"{self.name}:{self.APP_DIR}/{rel_path}")

    def disconnect_network(self) -> None:
        self._docker("network", "disconnect", "bridge", self.name)

    def connect_network(self) -> None:
        self._docker("network", "connect", "bridge", self.name)

    def export_to(self, dest: Path) -> None:
        """Copy the project's files out, without node_modules and build output."""
        skip = " ".join(f"--exclude={name}" for name in IGNORED_DIRS)
        code, output = self.run(
            f"rm -rf /tmp/export && mkdir /tmp/export && "
            f"tar -C {self.APP_DIR} {skip} -cf - . | tar -C /tmp/export --no-same-owner -xf -", 300)
        if code != 0:
            raise SandboxError(f"Could not export files from the sandbox: {output[-200:]}")
        dest.mkdir(parents=True, exist_ok=True)
        self._docker("cp", f"{self.name}:/tmp/export/.", str(dest), timeout=300)


def sandbox_image(angular_major: int) -> str:
    """Pick a Node version the project's Angular release actually supports."""
    if angular_major <= 14:
        node = 16
    elif angular_major <= 16:
        node = 18
    elif angular_major <= 18:
        node = 20
    else:
        node = 22
    return f"aui-sandbox:node{node}"


def open_sandbox(repo: Path, angular_major: int):
    """Docker unless AUI_SANDBOX=local is set explicitly for development."""
    if os.environ.get("AUI_SANDBOX") == "local":
        return LocalSandbox(repo)
    return DockerSandbox(repo, sandbox_image(angular_major))
