"""Interactive catalogue console with the same commands as the batch interface."""

from cmd import Cmd
from http.client import HTTPException
import shlex
import sys
from textwrap import dedent

from .api import ENTITIES, TYPES, parameters


class Console(Cmd):
    def __init__(self, parser, run, settings, make_client):
        super().__init__()
        self.parser = parser
        self.run = run
        self.settings = settings
        self.make_client = make_client
        self.intro = "openMusiXplora · openmxp-cli\nType menu for guided actions, help for commands, or quit to exit."
        self._prompt()

    def _prompt(self):
        self.prompt = f"openmxp[{self.settings.edition}]> "

    def cmdloop(self, intro=None):
        try:
            import readline
        except ImportError:
            return super().cmdloop(intro)
        delimiters = readline.get_completer_delims()
        try:
            readline.set_completer_delims(" \t\n")
            return super().cmdloop(intro)
        finally:
            readline.set_completer_delims(delimiters)

    def emptyline(self):
        return

    def default(self, line):
        self._attempt(lambda: self._command(shlex.split(line)))

    def _attempt(self, action):
        try:
            return action()
        except (ValueError, OSError, KeyError, HTTPException) as exc:
            print(f"openmxp-cli: {exc}", file=sys.stderr)
        except EOFError:
            return True
        except KeyboardInterrupt:
            print()

    def _command(self, argv):
        if not argv:
            return
        supplied = [
            "--profile", self.settings.profile,
            "--edition", self.settings.edition,
            "--timeout", str(self.settings.timeout),
        ]
        if self.settings.base_url:
            supplied.extend(("--base-url", self.settings.base_url))
        self.run(supplied + argv, interactive=False)

    def do_menu(self, _):
        """Show common research, download and setup workflows."""
        print(dedent("""
            Research
              find                         Search and open a result
              inspect                      Open an exact ID and choose a representation
              fetch                        Retrieve one verified archived record or source reference
              record 4013925 --complete    Profile, relationships, statements, IDs and evidence
              vocab relationship-type 7 --format jsonld
              places 1002679 --role 3.

            Downloads
              download                     List checksummed release files
              archive get INDEX 4013925    Retrieve one archived record
              archive zenodo-files --draft List files in the authenticated Zenodo draft

            Setup and operations
              setup                        Guided Portable and server setup
              static restore SITE          Restore the complete Edition 1 Portable site
              server restore DATA          Restore Edition 1 for the server
              static plan                  Prepare Portable for GitHub Pages
              server preflight             Check production health, storage and CPU
              server plan-update           Prepare an update without changing the VPS
              status                       Check the selected catalogue
              edition 1                    Pin subsequent commands to Datenausgabe 1
              endpoints                    Show configured targets and authentication
        """).strip())

    def do_help(self, arg):
        """Show command help. For nested actions, type e.g. static check --help."""
        if arg.split()[:1] and arg.split()[0] in self._choices():
            return self._attempt(lambda: self._command(shlex.split(arg) + ["--help"]))
        if arg:
            return super().do_help(arg)
        self.do_menu("")
        print("\nFor all batch options, type any command followed by --help.")

    def do_edition(self, selector):
        """Select current, a numbered edition, or an exact fingerprint."""
        selector = selector.strip()
        if not selector:
            print(self.settings.edition)
            return
        def change():
            proposed = argparse_copy(self.settings, edition=selector)
            self.make_client(proposed)
            self.settings = proposed
            self._prompt()
        return self._attempt(change)

    def do_profile(self, profile):
        """Select live or local and clear a custom origin."""
        profile = profile.strip()
        if not profile:
            return print(self.make_client(self.settings).origin)
        if profile not in ("live", "local"):
            print("Choose live or local.")
            return
        self.settings = argparse_copy(self.settings, profile=profile, base_url=None)

    def do_find(self, value):
        """Search in a guided prompt and optionally open a result."""
        def find():
            term = value or input("Search term: ")
            restriction = input("Limit to a type (Person, Place, Object …; blank for all): ").strip()
            if restriction and restriction not in TYPES:
                raise ValueError("Choose one of " + ", ".join(TYPES) + ".")
            filters = {"q": term, "limit": 15}
            if restriction:
                filters["type"] = restriction
            additional = parameters(shlex.split(input("Additional filters (KEY=VALUE, blank for none): ")))
            if filters.keys() & additional.keys():
                raise ValueError("Set search text, type and result limit in their dedicated prompts.")
            filters.update(additional)
            client = self.make_client(self.settings)
            response = client.json(client.path(ENTITIES, filters))
            rows = response["items"]
            if not rows:
                print("No matching records.")
                return
            for number, item in enumerate(rows, 1):
                label = "".join(c if c.isprintable() else " " for c in item.get("label", ""))
                print(f"{number:>2}. {item['type']:<13} {item['id']!r:<12} {label}")
            chosen = input("Open result number, or press Enter to return: ").strip()
            if chosen:
                if chosen not in {str(n) for n in range(1, len(rows) + 1)}:
                    raise ValueError("Choose a displayed result number.")
                pinned = ["--edition", client.fingerprint] if client.fingerprint else []
                self._command([*pinned, "record", "--", rows[int(chosen) - 1]["id"]])
        return self._attempt(find)

    def do_inspect(self, value):
        """Prompt for an original ID and a representation."""
        def inspect():
            identifier = value or input("Original musiXplora ID (case and spaces are significant): ")
            if not identifier:
                return
            kind = input("Format [json, jsonld, modon, cidoc-crm, html; default json]: ").strip()
            path = input("Save to a new file, or press Enter to display: ")
            argv = ["record", "--format", kind or "json"]
            if path:
                argv.extend(("--output", path))
            self._command(argv + ["--", identifier])
        return self._attempt(inspect)

    def do_fetch(self, _):
        """Retrieve one archived record or evidence item by its exact identifier."""
        def fetch():
            index = input("Portable index file, directory or URL: ")
            if not index:
                return
            identifier = input("Exact record or evidence identifier: ")
            kind = input("Collection [records or evidence; default records]: ").strip() or "records"
            argv = ["archive", "get", "--kind", kind, "--raw"]
            if index.startswith(("https://", "http://")):
                digest = input("Expected SHA-256 of the index: ").strip()
                if not digest:
                    raise ValueError("A remote index needs a known SHA-256.")
                argv.extend(("--index-sha256", digest))
            if input("Read static blocks instead of a ZIP? [y/N]: ").lower() == "y":
                argv.append("--detached")
            destination = input("Save to a new file, or press Enter to display: ")
            if destination:
                argv.extend(("--output", destination))
            self._command([*argv, "--", index, identifier])
        return self._attempt(fetch)

    def do_setup(self, _):
        """Guide a static preparation or local server preview."""
        def setup():
            print("  1  Portable plan\n  2  Serve Portable\n  3  Preview the server\n"
                  "  4  VPS update plan\n  5  Build Portable from a sealed edition\n"
                  "  6  Restore the complete Edition 1 Portable site\n  7  Restore Edition 1 server data")
            choice = input("Action [1–7, blank to return]: ").strip()
            if choice == "1":
                return self._command(["static", "plan"])
            if choice == "4":
                return self._command(["server", "plan-update"])
            if choice == "5":
                return self._prepare_portable()
            if choice in ("6", "7"):
                return self._restore_edition(portable=choice == "6")
            if not choice:
                return
            if choice not in ("2", "3"):
                raise ValueError("Choose an action from 1 to 7.")
            path = input("Site directory: " if choice == "2" else "Retained release directory: ")
            if not path:
                return
            root = input("Source checkout (blank to use the configured checkout): ")
            flags = ["--project-root", root] if root else []
            port = input("Loopback port (blank for the default): ").strip()
            command = ["static", *flags, "serve"] if choice == "2" else ["server", *flags, "preview"]
            if port:
                command.extend(("--port", port))
            self._command([*command, "--", path])
        return self._attempt(setup)

    def _restore_edition(self, *, portable):
        destination = input("New site directory: " if portable else "New server data directory: ")
        if not destination:
            return
        choices = {"1": "--from-dir", "2": None}
        prompt = "Source: 1 local edition directory, 2 published Zenodo record"
        if portable:
            prompt += ", 3 Portable ZIP"
            choices["3"] = "--archive"
        source = input(prompt + " (blank to return): ").strip()
        if not source:
            return
        if source not in choices:
            raise ValueError("Choose one of the listed sources.")
        options = []
        if flag := choices[source]:
            path = input("Portable ZIP: " if flag == "--archive" else "Edition files directory: ")
            if not path:
                return
            options.extend((flag, path))
        if input("Verify and enable public Zenodo links after publication? [y/N]: ").strip().lower() in ("y", "yes"):
            options.append("--public-links" if portable else "--bind-zenodo")
        root = input("Source checkout (blank to use the configured checkout): ")
        project = ["--project-root", root] if root else []
        self._command(["static" if portable else "server", *project, "restore", *options, "--", destination])

    def _prepare_portable(self):
        edition = input("Sealed numbered edition directory: ")
        portable = input("Reviewed Portable archive directory: ")
        output = input("New site directory: ")
        scratch = input("Existing working directory for scratch files: ")
        pin = input("Known SHA-256 of the Portable index: ").strip()
        if not all((edition, portable, output, scratch, pin)):
            raise ValueError("Provide the edition, Portable archive, output and scratch paths, and the index SHA-256.")
        root = input("Source checkout (blank to use the configured checkout): ")
        project = ["--project-root", root] if root else []
        self._command(["static", *project, "init", "--scratch", scratch, "--index-sha256", pin,
                       "--", edition, portable, output])

    def _choices(self):
        return parser_children(self.parser)

    def completenames(self, text, *ignored):
        names = set(super().completenames(text, *ignored)) | set(self._choices())
        return [name for name in sorted(names) if name.startswith(text) and name != "EOF"]

    def completedefault(self, text, line, start, end):
        try:
            previous = shlex.split(line[:start])
        except ValueError:
            return []
        selected = self.parser
        for item in previous:
            choice = parser_children(selected).get(item)
            if choice is None:
                break
            selected = choice
        candidates = list(parser_children(selected))
        candidates.extend(flag for action in selected._actions for flag in action.option_strings)
        return [item for item in sorted(set(candidates)) if item.startswith(text)]

    def do_quit(self, _):
        """Exit the console."""
        return True

    do_exit = do_quit
    do_EOF = do_quit


def argparse_copy(namespace, **updates):
    from argparse import Namespace
    return Namespace(**{**vars(namespace), **updates})


def parser_children(parser):
    return next((action.choices for action in parser._actions
                 if isinstance(action.choices, dict) and action.choices), {})
