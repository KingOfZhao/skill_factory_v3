"""sf3.cli — typer-based command-line interface (L5 presentation).

Plan §8: a single binary (`sf3` short, `skill_factory_v3` long) is the only
user-facing surface. Subcommands follow the `noun verb` style: `skill new`,
`paper harvest`, `caf inspect`, `nas push`, `doctor --go-no-go`, etc.
"""
from sf3.cli.main import app

__all__ = ["app"]
