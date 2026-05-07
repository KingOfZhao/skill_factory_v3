"""sf3.cli.ui — Apple-HIG-inspired theme + three-band error formatter.

Plan §0.2 (detail aesthetics): every CLI message is designed. Three bands of
information per error so users instantly see *what / why / how*:

    [✗] error            <-- the verdict (cause band, red)
    Reason: ...          <-- diagnosis (yellow)
    Hint:   ...          <-- next action (cyan)
"""

from __future__ import annotations

from rich.console import Console
from rich.theme import Theme

# ---------------------------------------------------------------------------
# Theme — Apple HIG-ish: confident blue, warm yellow, sparing red.
# ---------------------------------------------------------------------------

SF3_THEME = Theme(
    {
        # status verbs
        "ok": "bold green",
        "warn": "bold yellow",
        "err": "bold red",
        "info": "bold cyan",
        "muted": "dim white",
        # data accents
        "id": "bold magenta",
        "field": "bold cyan",
        "value": "white",
        # bands of an error message
        "band.cause": "bold red",
        "band.reason": "yellow",
        "band.hint": "cyan",
    }
)


def make_console() -> Console:
    """Build a Console pre-loaded with the sf3 theme."""
    return Console(theme=SF3_THEME, soft_wrap=False, highlight=False)


# Module-level shared console; reach into it with `from sf3.cli.ui import console`.
console: Console = make_console()


# ---------------------------------------------------------------------------
# Status helpers
# ---------------------------------------------------------------------------


def ok(msg: str) -> None:
    """Green check-mark line."""
    console.print(f"[ok][\u2713][/ok] {msg}")


def warn(msg: str) -> None:
    """Yellow warning line."""
    console.print(f"[warn][!][/warn] {msg}")


def info(msg: str) -> None:
    """Blue informational line."""
    console.print(f"[info][i][/info] {msg}")


def fail(cause: str, reason: str = "", hint: str = "") -> None:
    """Three-band error line.

    Plan §0.2 (`细节美学`): a failure is *what / why / how*, in that order.

    >>> fail("schema mismatch", reason="`neural_repr` is empty", hint="provide >=384 floats")
    [\u2717] schema mismatch
        Reason: `neural_repr` is empty
        Hint:   provide >=384 floats
    """
    console.print(f"[band.cause][\u2717][/band.cause] {cause}")
    if reason:
        console.print(f"    [band.reason]Reason:[/band.reason] {reason}")
    if hint:
        console.print(f"    [band.hint]Hint:[/band.hint]   {hint}")


# ---------------------------------------------------------------------------
# Header for top-level commands
# ---------------------------------------------------------------------------


def banner(title: str, subtitle: str = "") -> None:
    """Render a one-line section banner (used by `sf3 status` / `sf3 doctor`)."""
    console.rule(f"[info]{title}[/info]")
    if subtitle:
        console.print(f"[muted]{subtitle}[/muted]")
