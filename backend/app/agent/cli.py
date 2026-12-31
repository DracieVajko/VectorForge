"""``vectorforge-sidecar agent ...``: JSON on stdout, progress on stderr."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.agent.secrets import redact


def _data_dir() -> Path:
    from app.paths import user_data_dir

    return user_data_dir()


def _print(data: Any) -> None:
    sys.stdout.write(json.dumps(redact(data), indent=2, ensure_ascii=False) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vectorforge-sidecar agent",
                                     description="VectorForge agent interface")
    parser.add_argument("--json", action="store_true", help="JSON output (the default)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="system check with fixes")

    setup = sub.add_parser("setup", help="first run: models, settings, then doctor")
    setup.add_argument("--profile", choices=["minimal", "recommended", "full"],
                       default="recommended")
    setup.add_argument("--yes", action="store_true", help="do it (otherwise print the plan)")

    prov = sub.add_parser("providers", help="API providers (keys by reference only)")
    psub = prov.add_subparsers(dest="action", required=True)
    psub.add_parser("list")
    pset = psub.add_parser("set")
    pset.add_argument("name")
    pset.add_argument("--base-url", required=True)
    pset.add_argument("--model", default="")
    key = pset.add_mutually_exclusive_group()
    key.add_argument("--key-env", metavar="VAR", help="name of the env variable holding the key")
    key.add_argument("--key-file", metavar="PATH")
    key.add_argument("--ask", action="store_true", help="type the key into the app's own prompt")
    ptest = psub.add_parser("test")
    ptest.add_argument("name")
    prm = psub.add_parser("remove")
    prm.add_argument("name")

    integ = sub.add_parser("integrate", help="register the MCP server in harnesses")
    integ.add_argument("target", nargs="?", default="all")
    integ.add_argument("--write", action="store_true")
    integ.add_argument("--remove", action="store_true")

    mcp = sub.add_parser("mcp", help="MCP server (stdio, or --http on loopback)")
    mcp.add_argument("--http", action="store_true")
    mcp.add_argument("--port", type=int, default=0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    data_dir = _data_dir()
    try:
        return _run(args, data_dir)
    except Exception as exc:  # noqa: BLE001 - one JSON error line, not a traceback
        _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return 1


def _run(args: argparse.Namespace, data_dir: Path) -> int:
    from app.agent import providers as provider_store
    from app.agent.client import BackendError, connect

    if args.command == "providers":
        if args.action == "list":
            _print({"ok": True, "providers": provider_store.list_providers(data_dir)})
        elif args.action == "set":
            _print({"ok": True, "provider": provider_store.set_provider(
                data_dir, args.name, base_url=args.base_url, model=args.model,
                key_env=args.key_env, key_file=args.key_file, ask=args.ask)})
        elif args.action == "test":
            result = provider_store.test_provider(data_dir, args.name)
            _print({"ok": result["available"], **result})
            return 0 if result["available"] else 1
        else:
            _print({"ok": provider_store.remove_provider(data_dir, args.name)})
        return 0

    if args.command == "integrate":
        from app.agent.integrate import integrate

        _print(integrate(args.target, write=args.write, remove=args.remove))
        return 0

    if args.command == "doctor":
        from app.agent.ops import doctor

        try:
            backend = connect(data_dir)
            report = doctor(data_dir, backend)
        except BackendError as exc:
            report = doctor(data_dir, None, str(exc))
        _print(report)
        return 0 if report["ok"] else 1

    if args.command == "setup":
        backend = connect(data_dir)
        from app.agent.ops import setup

        result = setup(backend, data_dir, args.profile, yes=args.yes)
        _print(result)
        return 0 if result.get("ok", True) else 1

    from app.agent.client import LazyBackend
    from app.agent.mcp_server import run
    from app.agent.tools import AgentTools

    return run(AgentTools(LazyBackend(data_dir), data_dir), http=args.http, port=args.port, data_dir=data_dir)
