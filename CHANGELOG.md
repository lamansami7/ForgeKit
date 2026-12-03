# Changelog

All notable changes to ForgeKit will be documented here.

The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

Fixed and hardened during the 2026-12 audit.

### Fixed
- Group-level `--json` was silently ignored (`forge system --json memory`
  printed a Rich table). It now reaches the leaf command, matching
  `forge --json system memory`.
- A corrupt trailing gzip member in an archive raised a raw `zlib.error` that
  escaped all exception handling: `backup verify` and `backup restore`
  crashed with a traceback instead of reporting an invalid archive.
- `git branches` on a detached HEAD showed the decorated pseudo-entry
  `(HEAD detached at …)` as a truncated branch name and lost the current
  branch. The pseudo-entry is skipped and the format uses a tab delimiter so
  branch names with spaces cannot be mis-split.
- Subprocess output was decoded with the process locale, so non-ASCII git
  output (commit messages, authors, filenames) could raise
  `UnicodeDecodeError` under a non-UTF-8 locale. All subprocess decoding now
  uses UTF-8 with replacement.
- `security scan` text mode showed only the risky-pattern findings while JSON
  mode reported the general checks too; both modes now render the same data.
- `packages updates` exited 1 for managers whose update check is not
  implemented, indistinguishable from a real error. A note-only result is now
  informational (exit 0); errors still exit 1.
- `dnf check-update` failures (exit codes other than 0/100) returned no
  `error` field, so the failure reason was invisible.
- `doctor` contained an unreachable "forgekit not installed" branch; the
  tautological check was removed.
- `check_ssh_permissions` ignored file ownership, so private keys owned by
  another user passed the audit despite sshd `StrictModes` refusing them.
- A failed `_RestoreTransaction` construction could leave an orphaned
  `.forgekit-restore-*` journal directory and the destination root behind; a
  failed restore still leaves nothing.
- A successful restore whose journal entries could not be unlinked still
  reported plain success; the result now carries
  `journal_cleanup_incomplete` when originals had to remain in the journal.
- Archives containing members that differ only in case were accepted and
  silently clobbered each other on case-insensitive filesystems; they are now
  rejected.
- Restored file content and directory entries are now `fsync`ed before
  publication, closing a power-loss window where a replaced file could lose
  both the new and the original bytes.

### Changed
- The dev extra pins `click>=8.2`: the test suite relies on separate stderr
  capture, which only Click 8.2+ guarantees.
- The CLI runner used by the stderr-sensitive tests adapts to the installed
  Click release.

## [0.2.0] - 2026-11-21

Post-PR2 audit release: hardening from PR #2 plus the gaps found by the
2026-11 audit. See [docs/audit-2026-11-post-pr2.md](docs/audit-2026-11-post-pr2.md).

### Added
- Journaled backup restore: files replaced under `--force` are renamed into a
  private `.forgekit-restore-*` directory inside the destination and moved back if
  any member fails; newly created files and directories are removed on failure.
  Failures report `rolled_back`/`rollback_errors` (JSON) or a clear message and
  never claim an undo that did not happen. Successful restores report an
  `overwritten` count.
- Bounded DNS resolution for `net ping`, `net dns` and `net check`, a `--timeout`
  option on `net dns`, and an explicit timeout error instead of a resolver hang.
- Verbose mode (`--verbose`/`-v`) now configures logging (stderr only).
- Safer opt-in cache/history helpers with private files and no automatic command
  recording; the CLI still never uses them implicitly.
- JSON-formatted argument errors when `--json` is explicit; restore snapshots and
  archive resource limits.
- Regression tests for malicious archives, overwrite/symlink safety, invalid
  configuration, diagnostics and templates, plus new behaviour-focused suites for
  text output, command error paths and restore rollback (234 → 396 tests, 79% → 91%
  coverage).
- `docs/backup-safety.md`, `docs/platform-support.md`, `docs/testing.md`,
  `docs/release-procedure.md`, the post-PR2 audit report, an experimental
  non-blocking macOS workflow and Dependabot configuration.
- CI: sdist smoke test, backup create/verify/restore round trip, and a coverage
  gate (`fail_under = 90`).

### Changed
- Reject unsafe archive paths, links and special files; refuse symlinked source
  entries; protect existing files during restore and workspace creation.
- Stream backup contents, publish archives atomically, verify compressed streams
  and optionally compare a trusted SHA-256 checksum.
- Restore no longer overwrites existing files without preserving them first.
- Preserve and validate TOML configuration, refuse symlink configuration files and
  write changes atomically.
- `config init` on an existing file reports "Configuration already exists … pass
  `--force`" instead of leaking a raw hard-link `OSError`.
- Redact URL userinfo/query values and common sensitive headers, restrict HTTP
  redirects, avoid reading response bodies, cap displayed headers and derive the
  user agent from the package version.
- Make global JSON and configuration options effective, report more failures with
  nonzero exit codes, and avoid indefinite dashboards when output is redirected.
- Correct process CPU sampling, memory accounting, disk fallback, filesystem size
  breakdowns, Git pathname handling and UDP socket reporting.
- Use cached metadata for package update checks, probe package managers once per
  process, and clarify platform, network, backup and diagnostic limitations.
- Derive package metadata and CLI version from one version source; use an SPDX
  license expression and ship the LICENSE file in the wheel.
- Test built wheels and sdists separately in CI.

### Removed
- Dead re-export command stubs (`commands/cpu.py`, `disk.py`, `dns.py`,
  `memory.py`, `ports.py`, `processes.py`), unused `core/checks.py`,
  `core/environment.py`, `core/runner.py`, `models/diagnostic.py`, unused output
  helpers and dead dashboard code.

## [0.1.0] - 2026-11-21

### Added
- Initial release of ForgeKit
- CLI `forge` with modular subcommands:
  - `forge system` — cpu, memory, disk, processes
  - `forge net` — ping, dns, check, ports, interfaces, http
  - `forge git` — status, history, branches, inspect
  - `forge files` — large, search, size, empty, duplicates
  - `forge packages` — manager detection, updates, list
  - `forge dev` — tool detection, PATH diagnostics
  - `forge security` — non-invasive checks, config scan
  - `forge backup` — create, list, verify, restore with safety
  - `forge workspace` — python/node/generic scaffolding
  - `forge doctor` — self-diagnostics
  - `forge dashboard` — live Rich dashboard
  - `forge config` — TOML config management
  - `forge info` — about
- Rich terminal output and JSON for many commands
- Configuration at `~/.config/forgekit/config.toml`
- CI workflow (ruff + pytest + packaging)
- Initial pytest suite
- Documentation in `docs/`
