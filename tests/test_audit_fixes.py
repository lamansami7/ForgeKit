"""Regression tests for the 2026-12 audit fixes.

Each test locks in a defect that was confirmed during the audit: untrusted
archives that escaped exception handling, group-level ``--json`` being
silently ignored, detached-HEAD branch listing garbage, locale-dependent
subprocess decoding, text/JSON output mismatches, and restore-journal leaks.
"""

import io
import json
import os
import struct
import subprocess
import tarfile
from pathlib import Path

import pytest
from conftest import make_runner

import forgekit.services.backup_service as backup
from forgekit.cli import app
from forgekit.core.permissions import check_ssh_permissions
from forgekit.services.backup_service import restore_archive, verify_archive
from forgekit.services.git_service import get_branches
from forgekit.services.package_service import check_updates_dnf
from forgekit.utils import run_command

runner = make_runner()


def make_tar(path: Path, files: dict[str, bytes]) -> None:
    with tarfile.open(path, "w") as archive:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))


# --- untrusted archives must never escape exception handling ----------------


def _valid_gz_archive(tmp_path: Path) -> tuple[Path, bytes]:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("hello")
    archive = tmp_path / "payload.tar.gz"
    backup.create_backup(src, archive, compression="gz")
    raw = archive.read_bytes()
    return archive, raw


def _append_corrupt_gzip_member(raw: bytes) -> bytes:
    # A syntactically complete gzip header, an invalid deflate body and a
    # structurally valid trailer: tar parses the first member fine, then the
    # compressor raises zlib.error while reading the trailing member.
    header = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03"
    invalid_deflate = b"\xff" * 8
    trailer = struct.pack("<II", 0, 0)
    return raw + header + invalid_deflate + trailer


def test_verify_archive_reports_corrupt_trailing_gzip_member(tmp_path):
    _, raw = _valid_gz_archive(tmp_path)
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(_append_corrupt_gzip_member(raw))

    result = verify_archive(bad)  # must not raise zlib.error

    assert result["valid"] is False
    assert result["errors"]


def test_restore_archive_wraps_corrupt_gzip_as_valueerror(tmp_path):
    _, raw = _valid_gz_archive(tmp_path)
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(_append_corrupt_gzip_member(raw))

    with pytest.raises(ValueError, match="verification failed|Corrupt compressed"):
        restore_archive(bad, tmp_path / "out")


def test_cli_backup_verify_survives_corrupt_gzip(tmp_path):
    _, raw = _valid_gz_archive(tmp_path)
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(_append_corrupt_gzip_member(raw))

    result = runner.invoke(app, ["backup", "verify", str(bad), "--json"])

    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)  # parseable JSON, never a traceback
    assert payload["valid"] is False
    assert payload["errors"]


def test_case_insensitive_duplicate_members_are_rejected(tmp_path):
    archive = tmp_path / "clash.tar"
    make_tar(archive, {"a.txt": b"lower", "A.TXT": b"upper"})
    destination = tmp_path / "restore"

    with pytest.raises(ValueError, match="[Dd]uplicate"):
        restore_archive(archive, destination, overwrite=True)


# --- restore must leave nothing behind when the journal cannot open ---------


def test_restore_transaction_open_failure_leaves_no_destination(tmp_path, monkeypatch):
    archive = tmp_path / "payload.tar"
    make_tar(archive, {"pkg/one.txt": b"one"})
    destination = tmp_path / "restore"

    original_open = os.open

    def failing_open(path, flags, *args, **kwargs):
        # The journal directory open happens after os.mkdir succeeded.
        if isinstance(path, str) and path.startswith(".forgekit-restore-"):
            raise OSError("simulated descriptor exhaustion")
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", failing_open)
    # The platform gate tests membership of the patched function, so keep the
    # capability sets consistent with the wrapper while it is installed.
    monkeypatch.setattr(
        os,
        "supports_dir_fd",
        {failing_open, os.mkdir, os.link, os.stat, os.unlink, os.rename},
    )
    monkeypatch.setattr(os, "supports_follow_symlinks", {os.stat, os.link})

    with pytest.raises(OSError, match="descriptor exhaustion"):
        restore_archive(archive, destination, overwrite=True)

    leftovers = (
        [p.name for p in destination.iterdir() if p.name.startswith(".forgekit-restore-")]
        if destination.exists()
        else []
    )
    assert leftovers == []


# --- git branch listing ------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "T")
    (repo / "f.txt").write_text("x")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "initial")
    return repo


def test_get_branches_detached_head_has_no_garbage_entry(tmp_path):
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-q", "--detach", "HEAD")

    data = get_branches(repo)

    assert data["local"] == ["main"]
    assert data["current"] == ""
    assert not any(name.startswith("(HEAD") for name in data["local"])


def test_get_branches_current_branch_still_marked(tmp_path):
    repo = _init_repo(tmp_path)
    _git(repo, "branch", "other")

    data = get_branches(repo)

    assert data["current"] == "main"
    assert data["local"] == ["main (current)", "other"]


def test_run_command_decodes_utf8_output():
    # \xff is invalid UTF-8; with errors="replace" run_command must never
    # raise UnicodeDecodeError even under a non-UTF-8 locale.
    result = run_command(["python", "-c", "import sys; sys.stdout.buffer.write(b'ab\\xffcd')"])
    assert result.returncode == 0
    assert result.stdout.startswith("ab") and result.stdout.endswith("cd")


# --- group-level --json must apply to the leaf command -----------------------


@pytest.mark.parametrize(
    "args",
    [
        ["system", "--json", "memory"],
        ["system", "--json", "disk"],
        ["git", "--json", "branches", "--path", "."],
        ["security", "--json", "check"],
    ],
)
def test_group_json_flag_reaches_leaf_command(args):
    result = runner.invoke(app, args)
    assert result.exit_code == 0, (args, result.output)
    # JSON mode never emits Rich table borders on stdout.
    assert "\u250f" not in result.output
    json.loads(result.stdout)


# --- security scan: text and JSON modes report the same data -----------------


def test_security_scan_text_mode_shows_general_checks(monkeypatch, tmp_path):
    target = tmp_path / "app.conf"
    target.write_text("nothing special")
    monkeypatch.setattr("forgekit.services.security_service.scan_risky_config", lambda path: [])
    # scan_cmd imports check_security into the command module namespace.
    monkeypatch.setattr(
        "forgekit.commands.security.check_security",
        lambda path: [{"level": "fail", "check": "probe", "message": "boom", "fix": "x"}],
    )
    result = runner.invoke(app, ["security", "scan", str(target)])
    assert result.exit_code == 0
    assert "boom" in result.output
    assert "probe" in result.output
    assert "No risky patterns" in result.output


def test_security_scan_text_and_json_finding_counts_match(monkeypatch, tmp_path):
    target = tmp_path / "app.conf"
    target.write_text("password = hunter2")
    # Keep messages short so Rich cannot wrap them mid-assertion.
    monkeypatch.setattr(
        "forgekit.services.security_service.scan_risky_config",
        lambda path: [{"level": "warn", "check": "config_pattern", "message": "hot", "fix": ""}],
    )
    monkeypatch.setattr(
        "forgekit.commands.security.check_security",
        lambda path: [{"level": "fail", "check": "probe", "message": "boom", "fix": "x"}],
    )
    result_json = runner.invoke(app, ["security", "scan", str(target), "--json"])
    result_text = runner.invoke(app, ["security", "scan", str(target)])
    assert result_json.exit_code == result_text.exit_code == 0
    json_findings = json.loads(result_json.stdout)
    assert len(json_findings) == 2
    for finding in json_findings:
        assert finding["message"] in result_text.output
        assert finding["check"] in result_text.output


# --- packages updates: informational note is not an error --------------------


def test_packages_updates_note_only_exits_zero(monkeypatch):
    monkeypatch.setattr("forgekit.commands.packages.primary_manager", lambda: {"name": "brew"})
    monkeypatch.setattr(
        "forgekit.commands.packages.check_updates_generic",
        lambda manager: {
            "manager": manager,
            "available": False,
            "note": "Update check not implemented for this manager — run manually",
        },
    )
    result = runner.invoke(app, ["packages", "updates"])
    assert result.exit_code == 0, result.output
    assert "not implemented" in result.output


def test_packages_updates_json_note_only_exits_zero(monkeypatch):
    monkeypatch.setattr("forgekit.commands.packages.primary_manager", lambda: {"name": "brew"})
    monkeypatch.setattr(
        "forgekit.commands.packages.check_updates_generic",
        lambda manager: {"manager": manager, "available": False, "note": "not implemented"},
    )
    result = runner.invoke(app, ["packages", "updates", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["note"] == "not implemented"


# --- dnf failure exit codes must carry an error field ------------------------


def test_dnf_unexpected_exit_code_reports_error(monkeypatch):
    from forgekit.services import package_service

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd, returncode=1, stdout="", stderr="Error: cache corruption"
        )

    monkeypatch.setattr(package_service, "run_command", fake_run)
    result = check_updates_dnf()
    assert result["available"] is False
    assert "cache corruption" in result["error"]


# --- ssh ownership audit -----------------------------------------------------


def test_check_ssh_permissions_reports_foreign_ownership(tmp_path, monkeypatch):
    home = tmp_path
    ssh_dir = home / ".ssh"
    ssh_dir.mkdir(mode=0o700)
    key = ssh_dir / "id_ed25519"
    key.write_text("PRIVATE")
    os.chmod(key, 0o600)

    real_uid = key.lstat().st_uid
    # Pretend the process runs as a different (non-root) user.
    monkeypatch.setattr(os, "geteuid", lambda: real_uid + 1 if real_uid + 1 != 0 else 1)

    issues = check_ssh_permissions(home)

    messages = " | ".join(issue["issue"] for issue in issues)
    assert "owned by uid" in messages
    assert any(issue["path"] == str(key) for issue in issues)


def test_check_ssh_permissions_accepts_own_files(tmp_path, monkeypatch):
    home = tmp_path
    ssh_dir = home / ".ssh"
    ssh_dir.mkdir(mode=0o700)
    key = ssh_dir / "id_ed25519"
    key.write_text("PRIVATE")
    os.chmod(key, 0o600)

    monkeypatch.setattr(os, "geteuid", lambda: key.lstat().st_uid, raising=False)

    issues = check_ssh_permissions(home)
    assert issues == []
