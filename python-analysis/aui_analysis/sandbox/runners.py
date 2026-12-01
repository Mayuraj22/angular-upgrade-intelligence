"""Where a customer's project actually gets installed, built and tested.

DockerSandbox is the real one: one fresh container per verification job,
with capabilities dropped, resource limits, and the network cut after
dependencies are installed, so the repo's own code never runs with network
access. The container and its copy of the code are destroyed on exit.

LocalSandbox runs the same commands in a temp dir on the host with NO
isolation. It exists only so the flow can be developed on a machine without
Docker, and is used only when AUI_SANDBOX=local is set explicitly. Never
point it at code you don't trust.

Both expose the same four operations: run, write_file, disconnect_network,
and cleanup via the context manager.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

COPY_IGNORE = shutil.ignore_patterns("node_modules", ".git", "dist", ".angular")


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
                env={**os.environ, "CI": "true", "NG_CLI_ANALYTICS": "false"},
            )
        except subprocess.TimeoutExpired:
            return 124, f"Timed out after {timeout}s"
        return proc.returncode, _tail(proc.stdout + proc.stderr)

    def write_file(self, rel_path: str, text: str) -> None:
        # bytes, not text: on Windows text mode turns LF into CRLF
        (self.workdir / rel_path).write_bytes(text.encode("utf-8"))

    def disconnect_network(self) -> None:
        pass  # not possible without isolation - one reason this is dev-only


class DockerSandbox:
    APP_DIR = "/app"

    def __init__(self, repo: Path, image: str):
        if not shutil.which("docker"):
            raise SandboxError("Docker is not available on this server.")
        self.name = f"aui-job-{uuid.uuid4().hex[:12]}"
        self._docker(
            "create", "--name", self.name,
            "--memory", "3g", "--cpus", "2", "--pids-limit", "1024",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--workdir", self.APP_DIR,
            "--env", "CI=true", "--env", "NG_CLI_ANALYTICS=false",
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
            raise SandboxError(f"docker {args[0]} failed: {proc.stderr.strip()[:300]}")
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
