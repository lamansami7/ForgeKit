"""Utility helpers."""

import re
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def format_bytes(num_bytes: int | float) -> str:
    """Format bytes to human readable."""
    if num_bytes < 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(num_bytes) < 1024.0:
            if unit == "B":
                return f"{int(num_bytes)} {unit}"
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} EB"


def format_duration(seconds: float) -> str:
    """Format seconds to human duration."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    d, h = divmod(h, 24)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s:
        parts.append(f"{s}s")
    return " ".join(parts) if parts else "0s"


def run_command(
    cmd: list[str],
    cwd: Path | str | None = None,
    timeout: int = 15,
    check: bool = False,
    env: dict[str, str] | None = None,
    pass_fds: tuple[int, ...] = (),
) -> subprocess.CompletedProcess:
    """Run a subprocess command safely."""
    if cmd and Path(cmd[0]).name in ("git", "git.exe"):
        # Git status can otherwise run a repository-configured fsmonitor hook.
        cmd = [cmd[0], "--no-optional-locks", "-c", "core.fsmonitor=false", *cmd[1:]]
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        # Git and most CLI tools emit UTF-8 regardless of the process locale;
        # decoding with the preferred locale can raise UnicodeDecodeError for
        # non-ASCII output (commit messages, authors, filenames).
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=check,
        env=env,
        pass_fds=pass_fds,
    )


def which(cmd: str) -> str | None:
    """Find executable in PATH."""
    import shutil

    return shutil.which(cmd)


def is_valid_hostname(hostname: str) -> bool:
    if len(hostname) > 253:
        return False
    # allow IP or hostname
    try:
        socket.inet_aton(hostname)
        return True
    except OSError:
        pass
    # ipv6 check
    try:
        socket.inet_pton(socket.AF_INET6, hostname)
        return True
    except OSError:
        pass
    pattern = re.compile(
        r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$"
    )
    return bool(pattern.match(hostname))


def redact_url(url: str) -> str:
    """Hide URL userinfo, query values and fragments in displayed output."""
    try:
        parsed = urlsplit(url)
        if parsed.netloc:
            netloc = parsed.netloc.rsplit("@", 1)[-1]
            if "@" in parsed.netloc:
                netloc = "***@" + netloc
            return urlunsplit(
                (parsed.scheme, netloc, parsed.path, "***" if parsed.query else "", "")
            )
        if parsed.query or parsed.fragment:
            path = re.sub(r"^[^/@\s]+@(?=[^/\s]+:)", "***@", parsed.path)
            return urlunsplit(
                (parsed.scheme, parsed.netloc, path, "***" if parsed.query else "", "")
            )
    except ValueError:
        return "[invalid URL]"
    # Git also accepts scp-like remotes: user@host:path.
    return re.sub(r"^[^/@\s]+@(?=[^/\s]+:)", "***@", url)


def safe_read_text(path: Path, max_bytes: int = 1024 * 1024) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(errors="ignore")
    except Exception:
        return None
