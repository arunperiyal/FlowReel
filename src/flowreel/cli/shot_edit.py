"""``flowreel shot new|list|show|set|unset``: make, read and change shot files.

Mixed into :class:`~flowreel.cli.shot.ShotCommand`; the work is in
:mod:`flowreel.scene.describe` and :mod:`flowreel.edit`.
"""
from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

import yaml

from shellkit import CommandError, add_context_arg, paths

from flowreel.scene.errors import ConfigError

EXAMPLES = {
    "new": """examples:
  flowreel shot new wake --source pendulum150
  flowreel shot new wake --source pendulum150 --view top --layers slice,body""",
    "list": """examples:
  flowreel shot list""",
    "show": """examples:
  flowreel shot show wake                 shots/wake.yml of the project
  flowreel shot show shots/wake.yml""",
    "set": """examples:
  flowreel shot set wake background=white time.steps=[5000,6000]
  flowreel shot set wake layers.slice.colormap=fire_ice 'layers.slice.range=[-2, 2]'
In FlowReel's shell, after use shot:FILE, the shot is left out.""",
    "unset": """examples:
  flowreel shot unset wake lights layers.slice.range""",
}

#: The actions here that read a project from the shell, not from a shot file.
ACTIONS = ("new", "list", "show", "set", "unset")


def _parser(actions, name, help, description):
    return actions.add_parser(name, help=help, description=textwrap.fill(description, 78),
                              epilog=EXAMPLES[name],
                              formatter_class=argparse.RawDescriptionHelpFormatter)


def add_parsers(actions) -> None:
    """Add the parsers of :data:`ACTIONS` to ``shot``'s actions."""
    n = _parser(actions, "new", "start a shot file",
                "Write shots/NAME.yml of the project: a shot of a tag through all its steps, "
                "with the layers asked for.")
    n.add_argument("name", help="the shot's name")
    n.add_argument("--source", metavar="TAG", help="the tag (default: the project's one tag)")
    n.add_argument("--view", default="main", help="a view of cameras.yml (default main)")
    n.add_argument("--track", help="a camera track, in place of --view")
    n.add_argument("--layers", default="body", metavar="TYPES",
                   help="comma list of layer types (default body)")
    n.add_argument("--force", action="store_true", help="overwrite the file if it exists")

    _parser(actions, "list", "the project's shots", "One line per shot of shots/.")

    s = _parser(actions, "show", "the values a shot is drawn with",
                "Every key of a shot and every option of its layers, with the value in "
                "force; those the file does not give are marked (default).")
    add_context_arg(s, "shot", help="shot file or name (default: use shot:FILE)").completer = \
        paths((".yml", ".yaml"))


    for name, help, what, items in (
            ("set", "change values of a shot", "Set keys of a shot file to values (YAML), "
             "keeping its comments. Nothing is written unless the shot still loads.",
             "KEY=VALUE"),
            ("unset", "remove keys of a shot", "Remove keys from a shot file, back to their "
             "defaults.", "KEY")):
        c = _parser(actions, name, help, what)
        c.add_argument("items", nargs="+", metavar=items,
                       help=f"an optional shot file or name first, then {items} ...; keys are "
                            "dotted, such as time.steps or layers.slice.range")
        add_context_arg(c, "shot", "--shot", required=False,
                        help="shot file (default: use shot:FILE)").completer = \
            paths((".yml", ".yaml"))


def parse_value(raw: str):
    """A value typed on the command line, read as YAML; a ``#rrggbb`` colour stays a
    string."""
    if raw.startswith("#"):
        return raw
    if not raw.strip():
        raise CommandError("a value is empty (use unset to remove a key)")
    try:
        return yaml.safe_load(raw)
    except yaml.YAMLError:
        raise CommandError(f"cannot read the value {raw!r} as YAML") from None


def pairs(items: list[str]) -> list[tuple[str, object]]:
    """``KEY=VALUE`` words as ``(key, value)``."""
    out = []
    for item in items:
        key, sep, raw = item.partition("=")
        if not sep or not key:
            raise CommandError(f"{item!r} is not KEY=VALUE (quote a value with spaces)")
        out.append((key, parse_value(raw)))
    return out


def resolve_shot(ctx, given: str) -> Path:
    """The shot file ``given`` means: a path, or a name in the project's ``shots/``."""
    path = Path(given)
    if path.is_file():
        return path
    if path.suffix not in (".yml", ".yaml") and len(path.parts) == 1:
        from flowreel.cli.project import project_root
        named = project_root(ctx) / "shots" / f"{given}.yml"
        if named.is_file():
            return named
    raise CommandError(f"no shot {given!r} (a file, or a name in shots/)")


class ShotEditing:
    """The actions of ``shot`` that make and read shot files."""

    def do_new(self, args, ctx):
        """Write a new shot file in the project's ``shots/``."""
        from flowreel.cli.project import project_root
        from flowreel.edit import check_file
        from flowreel.project.domain import find_tag, open_tag
        from flowreel.scene.describe import new_shot
        root = project_root(ctx)
        if Path(args.name).name != args.name or args.name.startswith("."):
            raise CommandError(f"{args.name!r}: a shot's name is a plain file name")
        path = root / "shots" / f"{args.name}.yml"
        if path.exists() and not args.force:
            raise CommandError(f"{path} exists (use --force to overwrite)")
        tags = sorted(p.parent.name for p in (root / "data").glob("*/domain.yml"))
        source = args.source or (tags[0] if len(tags) == 1 else None)
        if source is None:
            raise CommandError(f"give --source TAG (tags: {', '.join(tags) or 'none yet'})")
        try:
            domain = find_tag(path, source)
        except LookupError as exc:
            raise CommandError(str(exc.args[0])) from None
        try:
            steps = open_tag(domain).steps()
        except (OSError, ValueError) as exc:
            ctx.out(f"cannot list the steps of {source} ({exc}); the shot is frozen at 0")
            steps = None
        try:
            text = new_shot(args.name, source,
                            [n.strip() for n in args.layers.split(",") if n.strip()],
                            steps, args.view, args.track)
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        ctx.out(f"wrote {path}")
        try:
            check_file(path, "shot")
        except ConfigError as exc:
            ctx.out(f"it needs more before it loads: {exc}")
        return 0

    def do_list(self, args, ctx):
        """Print one line per shot of the project."""
        from flowreel.cli.project import project_root
        from flowreel.scene.describe import addresses, shot_files
        from flowreel.yamlfile import read_yaml
        files = shot_files(project_root(ctx))
        for path in files:
            try:
                data = read_yaml(path)
                ctx.out(f"{path.stem:<20} {data.get('source')}  "
                        f"[{', '.join(addresses(data.get('layers', [])))}]")
            except (ConfigError, AttributeError) as exc:
                ctx.out(f"{path.stem:<20} does not load: {exc}")
        if not files:
            ctx.out("no shots yet (flowreel shot new NAME)")
        return 0

    def do_show(self, args, ctx):
        """Print a shot's values in force."""
        from flowreel.scene.describe import show
        from flowreel.scene.shot import load
        from flowreel.yamlfile import read_yaml
        path = resolve_shot(ctx, args.shot)
        load(path)                               # the errors of a bad file, first
        ctx.out(show(read_yaml(path)))
        return 0

    def do_set(self, args, ctx):
        """Set keys of a shot file."""
        items, path = _target(args, ctx, lambda word: "=" in word)
        changes = pairs(items)
        return _change(ctx, path, lambda doc: [doc.set(k, v) for k, v in changes])

    def do_unset(self, args, ctx):
        """Remove keys of a shot file."""
        items, path = _target(args, ctx, lambda word: not _is_shot(ctx, word))
        return _change(ctx, path, lambda doc: [doc.unset(k) for k in items])


def _is_shot(ctx, word: str) -> bool:
    try:
        resolve_shot(ctx, word)
    except CommandError:
        return False
    return True


def _target(args, ctx, is_item) -> tuple[list[str], Path]:
    """The words to apply and the shot: the first word, when it is not one of them, else
    ``--shot`` or the shell's shot."""
    items = list(args.items)
    given = items.pop(0) if not is_item(items[0]) else args.shot
    if not given:
        raise CommandError("which shot? give its file or name first, or use shot:FILE")
    if not items:
        raise CommandError("nothing to change")
    return items, resolve_shot(ctx, given)


def _change(ctx, path: Path, apply) -> int:
    """Open the shot at ``path``, ``apply`` the changes and save it."""
    from flowreel.edit import Document
    try:
        doc = Document.open(path, "shot")
        apply(doc)
        doc.save()
    except ConfigError as exc:
        raise CommandError(str(exc)) from None
    for note in doc.notes:
        ctx.out(f"note: {note}")
    ctx.out(f"wrote {path}")
    return 0
