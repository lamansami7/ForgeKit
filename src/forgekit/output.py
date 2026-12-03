"""Output helpers — Rich rendering and JSON."""

import json
import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

_console = Console()
_err_console = Console(stderr=True)


def get_console() -> Console:
    return _console


def get_err_console() -> Console:
    return _err_console


def print_error(message: str) -> None:
    _err_console.print(f"[bold red]Error:[/bold red] {message}")


def print_json(data: Any, pretty: bool = True) -> None:
    """Print JSON without Rich formatting."""
    text = json.dumps(data, indent=2 if pretty else None, default=str, ensure_ascii=False)
    # Use plain print to avoid Rich markup interfering
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def should_use_json(json_flag: bool, config_json: bool = False) -> bool:
    return json_flag or config_json


def propagate_group_json(ctx: Any, json_flag: bool) -> None:
    """Make a group-level ``--json`` apply to the leaf command that follows it.

    Without this, ``forge system --json memory`` would silently ignore the flag
    because each group callback drops its ``json`` value as soon as a
    subcommand is invoked. Click chains ``default_map`` into subcommand
    contexts, so recording the flag there makes ``forge <group> --json <leaf>``
    behave exactly like ``forge --json <group> <leaf>``.
    """
    sub = getattr(ctx, "invoked_subcommand", None)
    if not json_flag or not sub:
        return
    ctx.default_map = dict(ctx.default_map or {})
    leaf = dict(ctx.default_map.get(sub) or {})
    leaf["json"] = True
    ctx.default_map[sub] = leaf


def create_table(title: str | None = None, show_header: bool = True) -> Table:
    t = Table(title=title, show_header=show_header, header_style="bold cyan", title_justify="left")
    t.show_lines = False
    return t


def create_panel(content: Any, title: str | None = None, style: str = "cyan") -> Panel:
    return Panel(content, title=title, border_style=style, padding=(0, 1))


def cli_error(message: str, as_json: bool = False, exit_code: int = 1) -> None:
    """Emit a command failure in the selected format and stop execution."""
    import typer

    if as_json:
        print_json({"error": message})
    else:
        print_error(message)
    raise typer.Exit(exit_code)
