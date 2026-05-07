"""sf3.cli.nas — NAS push / pull / status / test (Sprint 2 live).

Plan §7.1.1: NASRouter with 3-tier degradation fnos → smb → local buffer.
"""

from __future__ import annotations

import typer

from sf3.cli.ui import banner, fail, info, ok, warn

app = typer.Typer(name="nas", help="NAS sync (Sprint 2 / 7).", no_args_is_help=True)


def _build_router():
    """Build a default NASRouter from env (fnos primary, smb fallback)."""
    from sf3.storage.nas_fnos import FnosBackend
    from sf3.storage.nas_smb import SMBBackend
    from sf3.storage.router import NASRouter

    return NASRouter(primary=FnosBackend(), fallback=SMBBackend())


@app.command("push")
def nas_push(
    replay_buffer: bool = typer.Option(
        False, "--replay-buffer", help="Replay every file from the offline buffer."
    ),
) -> None:
    """Push local SkillNodes (or replay offline buffer) to NAS."""
    router = _build_router()
    banner("sf3 nas push", "primary=fnos  fallback=smb")
    if replay_buffer:
        replayed = router.replay_buffer()
        ok(f"replayed {replayed} buffered files to {router.primary.name}")
        return
    # Sprint 2 simple sync: push every shard file to NAS via the router.
    from sf3.storage.shard_manager import ShardManager

    sm = ShardManager()
    pushed = 0
    for shard_path in sm.shards_dir.glob("shard-*.json"):
        rel = f"shards/{shard_path.name}"
        router.write(rel, shard_path.read_bytes())
        pushed += 1
    ok(f"pushed {pushed} shards via {router.primary.name} (with smb / buffer fallback ready)")


@app.command("pull")
def nas_pull(
    prefix: str = typer.Option("shards/", "--prefix", help="Path prefix to pull."),
) -> None:
    """Pull files matching ``prefix`` from NAS to the local cache."""
    router = _build_router()
    banner("sf3 nas pull", f"prefix={prefix}")
    pulled = 0
    for path in router.list(prefix):
        try:
            blob = router.read(path)
            from pathlib import Path

            local = Path("~/.skill_factory/_pulled").expanduser() / path
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(blob)
            pulled += 1
        except Exception as exc:  # noqa: BLE001
            warn(f"pull failed for {path}: {exc}")
    ok(f"pulled {pulled} files into ~/.skill_factory/_pulled/")


@app.command("status")
def nas_status() -> None:
    """Show NASRouter health for primary + fallback + buffer."""
    router = _build_router()
    banner("sf3 nas status", "3-tier health (plan §7.1.1)")
    reports = router.report()
    for name, rep in reports.items():
        line = (
            f"  {name:7s}  healthy={rep.healthy!s:5s}  "
            f"latency={rep.latency_ms:6.1f}ms  free={rep.free_bytes // 1024 // 1024} MiB"
        )
        if rep.healthy:
            ok(line)
        else:
            warn(f"{line}  err={rep.error}")


@app.command("test")
def nas_test() -> None:
    """Round-trip a tiny payload through the router (write/read/delete)."""
    router = _build_router()
    banner("sf3 nas test", "round-trip a 16-byte probe")
    rel = "_probe/test.bin"
    payload = b"sf3-probe-2026"
    try:
        tier = router.write(rel, payload)
        echoed = router.read(rel)
        if echoed != payload:
            fail("round-trip mismatch", reason=f"got {echoed!r}", hint="check NAS perms")
            raise typer.Exit(code=1)
        ok(f"probe ok via tier={tier}")
    except Exception as exc:  # noqa: BLE001
        fail("nas test failed", reason=str(exc), hint="run `sf3 nas status`")
        raise typer.Exit(code=1) from exc
    finally:
        try:
            router.primary.delete(rel)
            router.fallback.delete(rel)
            router.buffer.delete(rel)
        except Exception:
            pass
    info("clean-up done.")
