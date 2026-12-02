"""Run openmxp-cli with guided and scriptable commands."""

import argparse
from http.client import HTTPException
import os
import sys
from urllib.error import HTTPError
from zipfile import BadZipFile
import zlib

from . import __version__, api, archives, operations
from .client import Client, LIVE, LOCAL
from .console import Console


def parser():
    root = argparse.ArgumentParser(
        prog="openmxp-cli",
        description="Browse, download and set up openMusiXplora.",
        epilog="Run without arguments in a terminal for the interactive console.",
    )
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument("--profile", choices=("live", "local"), default="live", help="choose a built-in origin")
    root.add_argument("--base-url", metavar="ORIGIN", help="override the catalogue origin")
    root.add_argument("--edition", default="current", metavar="EDITION", help="current, a number, or an edition fingerprint")
    root.add_argument("--timeout", default=20, type=api.bounded_integer(1, 180), help="catalogue HTTP timeout in seconds")
    subparsers = root.add_subparsers(dest="command", metavar="COMMAND")
    api.add_parser(subparsers)
    operations.add_parser(subparsers)
    archives.add_parser(subparsers)
    subparsers.add_parser("shell", help="start the interactive console")
    return root


def make_client(args):
    origin = args.base_url or (LOCAL if args.profile == "local" else os.environ.get("OPENMXP_BASE_URL", LIVE))
    return Client(origin, args.edition, args.timeout)


def main(argv=None, *, interactive=None):
    root = parser()
    if interactive is None:
        interactive = sys.stdin.isatty()
    try:
        args = root.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    if args.command is None or args.command == "shell":
        if not interactive:
            root.print_help()
            return 0 if args.command is None else 2
        try:
            Console(root, main, args, make_client).cmdloop()
        except KeyboardInterrupt:
            print()
        return 0
    try:
        client = None if args.command in ("static", "server", "archive") else make_client(args)
        result = args.handler(args, client)
        return 0 if result is None else result
    except HTTPError as exc:
        retry = exc.headers.get("Retry-After")
        note = f" Retry after {retry} seconds." if retry and retry.isdigit() else ""
        print(f"openmxp-cli: the service returned HTTP {exc.code}.{note}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, BadZipFile, HTTPException, zlib.error) as exc:
        print(f"openmxp-cli: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("openmxp-cli: cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
