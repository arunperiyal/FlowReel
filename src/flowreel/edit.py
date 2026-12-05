"""Changing FlowReel's YAML files from a program (plan Section 19.12).

A :class:`Document` is one shot, panel, layout or film file, opened to be changed. The
file stays the record of what is drawn: a change keeps its comments and layout, is
checked by loading the file as its kind, and only then replaces the file::

    doc = Document.open("shots/wake.yml")
    doc.set("time.steps", [5000, 6000])
    doc.set("layers.slice.colormap", "fire_ice")
    doc.save()                      # ConfigError, file untouched, if a value is wrong

**Keys** are dotted paths. Into a list, a part is an index from 0 (``layers.1``, also
written ``layers[1]``), an item's ``name`` (``scenes.opening``), or its ``type`` when
one item has it (``layers.slice``); ``layers.slice:2`` is the second ``slice``.

**Includes.** A key whose value comes from an ``include`` file is overridden in the
file that includes it; the included file is never written. :attr:`Document.notes` says
when that happens.

Nothing is written until :meth:`Document.save`, so several changes are made at once.
"""
from __future__ import annotations

import copy as _copy
import io
import os
import re
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import SingleQuotedScalarString
from ruamel.yaml.util import load_yaml_guess_indent

from flowreel.scene.errors import ConfigError
from flowreel.yamlfile import INCLUDE, read_yaml, resolve

KINDS = ("shot", "panel", "layout", "film")

_PART = re.compile(r"[^.\[\]]+|\[-?\d+\]")
_MISSING = object()


class EditError(ConfigError):
    """A change that cannot be made: no such key, an item that comes from an include."""


def split(key: str) -> list[str]:
    """The parts of a dotted key: ``layers[1].field`` is ``["layers", "1", "field"]``."""
    parts = [p.strip("[]") for p in _PART.findall(key)]
    if not parts:
        raise EditError("an empty key")
    return parts


def kind_of(data) -> str:
    """Which of :data:`KINDS` a file's contents are, from the keys only that kind has."""
    if isinstance(data, dict):
        if "scenes" in data:
            return "film"
        if "layers" in data:
            return "shot"
        if "boxes" in data:
            return "layout"
        if "type" in data and "times" in data:
            return "panel"
    raise EditError("not a shot, panel, layout or film file (none of 'layers', 'type' with "
                    "'times', 'boxes' or 'scenes')")


def check_file(path: str | Path, kind: str) -> None:
    """Load the file at ``path`` as a ``kind``; raises :class:`ConfigError` if it is not
    a good one. Fields are not read and no frame is drawn."""
    if kind == "shot":
        from flowreel.scene.shot import load
        load(path)
    elif kind == "panel":
        from flowreel.compose.panel_file import load
        from flowreel.compose.panels import make
        make(load(path))
    elif kind == "layout":
        from flowreel.film.model import load_layout
        load_layout(path)
    elif kind == "film":
        from flowreel.film.model import load
        load(path)
    else:
        raise ValueError(f"unknown kind {kind!r} (one of: {', '.join(KINDS)})")


class Document:
    """One YAML file being changed.

    ``path`` is the file, ``kind`` one of :data:`KINDS`, ``data`` its own contents
    (includes left as written), ``notes`` what the changes so far should tell the user.
    """

    def __init__(self, path: Path, kind: str, text: str):
        self.path = path
        self.kind = kind
        self.notes: list[str] = []
        self._text = text
        self._yaml, self.data = _parse(text, path)

    @classmethod
    def open(cls, path: str | Path, kind: str | None = None) -> "Document":
        """Open the file at ``path``; ``kind`` is worked out from its keys when not
        given."""
        path = Path(path).resolve()
        try:
            text = path.read_text()
        except FileNotFoundError:
            raise EditError("no such file", path) from None
        if kind is None:
            try:
                kind = kind_of(read_yaml(path))
            except EditError as exc:
                raise EditError(exc.problem, path) from None
        elif kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r} (one of: {', '.join(KINDS)})")
        return cls(path, kind, text)

    # -- reading ----------------------------------------------------------------------

    def merged(self):
        """The contents with every include resolved and the changes made so far."""
        return resolve(yaml.safe_load(self.text()) or {}, self.path)

    def get(self, key: str, default=_MISSING):
        """The value in force at ``key`` (includes resolved). Raises :class:`EditError`
        without a ``default`` when there is none."""
        node = self.merged()
        try:
            for part in split(key):
                node = node[_position(node, part, key)]
        except (EditError, KeyError, IndexError, TypeError):
            if default is not _MISSING:
                return default
            raise EditError(f"no key {key!r}", self.path) from None
        return node

    def text(self) -> str:
        """The file as :meth:`save` would write it."""
        out = io.StringIO()
        self._yaml.dump(self.data, out)
        return out.getvalue()

    # -- changing ---------------------------------------------------------------------

    def set(self, key: str, value) -> None:
        """Set ``key`` to ``value``, making the mappings on the way. A value that comes
        from an include is overridden in this file."""
        parts = split(key)
        parent = self._descend(parts[:-1], key, create=True)
        at = _position(parent, parts[-1], key, new=True)
        included = self.get(key, None) is not None and not _has(parent, at)
        old = parent[at] if _has(parent, at) else None
        parent[at] = _node(value, old)
        if included:
            self.notes.append(f"{key}: overrides the value from an included file")

    def unset(self, key: str) -> None:
        """Remove ``key`` from this file. A key that only an include gives cannot be
        removed; one that overrides an include goes back to the included value."""
        parts = split(key)
        try:
            parent = self._descend(parts[:-1], key, create=False)
            at = _position(parent, parts[-1], key)
        except EditError:
            parent, at = None, None
        if parent is None or not _has(parent, at):
            if self.get(key, None) is not None:
                raise EditError(f"{key} comes from an included file; it cannot be removed "
                                "here (set it to another value instead)", self.path)
            raise EditError(f"no key {key!r}", self.path)
        if isinstance(parent, list):
            _reorder(parent, [i for i in range(len(parent)) if i != at])
            if not parent:
                self._empty(parts[:-1], key)
        else:
            del parent[at]
        if self.get(key, None) is not None and isinstance(parent, dict):
            self.notes.append(f"{key}: now the value from an included file")

    def add(self, key: str, item, index: int | None = None) -> int:
        """Add ``item`` to the list at ``key`` (made if missing), at ``index`` or the
        end. Returns where it went."""
        seq = self._list(key, create=True)
        n = len(seq)
        index = n if index is None else index
        if not 0 <= index <= n:
            raise EditError(f"{key}: index {index} is not from 0 to {n}", self.path)
        style = seq[n - 1] if n else None
        seq.append(_node(item, style, new_item=True))
        if index != n:
            _reorder(seq, [*range(index), n, *range(index, n)])
        return index

    def remove(self, key: str) -> None:
        """Remove the list item at ``key``, such as ``layers.slice``."""
        self._item(key)
        self.unset(key)

    def move(self, key: str, index: int) -> None:
        """Move the list item at ``key`` to ``index`` (lists are drawn first to last)."""
        seq, at = self._item(key)
        if not 0 <= index < len(seq):
            raise EditError(f"{key}: index {index} is not from 0 to {len(seq) - 1}", self.path)
        order = [i for i in range(len(seq)) if i != at]
        order.insert(index, at)
        _reorder(seq, order)

    def copy(self, key: str, name: str | None = None) -> int:
        """Put a copy of the list item at ``key`` after it, with ``name`` if given.
        Returns where the copy is."""
        seq, at = self._item(key)
        item = _copy.deepcopy(seq[at])
        if name is not None:
            item["name"] = _node(name)
        n = len(seq)
        seq.append(item)
        _reorder(seq, [*range(at + 1), n, *range(at + 1, n)])
        return at + 1

    # -- saving -----------------------------------------------------------------------

    def save(self) -> None:
        """Check the changed file by loading it as its kind, then replace the file.

        Raises :class:`ConfigError` naming the file and the key, leaving the file as it
        was. A file that did not load before for the same reason is still saved, so
        that a broken file can be repaired one change at a time (with a note).
        """
        text = self.text()
        # Beside the file, so that its relative paths and its project are the same.
        tmp = self.path.with_name(f".{self.path.stem}.{os.getpid()}.part{self.path.suffix}")
        try:
            tmp.write_text(text)
            try:
                check_file(tmp, self.kind)
            except (ConfigError, OSError, ValueError, LookupError) as exc:
                problem = self._problem(exc, tmp)
                if problem != self._before(tmp):
                    if isinstance(exc, ConfigError):
                        raise ConfigError(exc.problem, self.path, exc.path) from None
                    raise ConfigError(problem, self.path) from None
                self.notes.append(f"still does not load: {problem}")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self._text = text

    def _before(self, tmp: Path) -> str | None:
        """Why the file as last read does not load, or ``None`` if it does."""
        tmp.write_text(self._text)
        try:
            check_file(tmp, self.kind)
        except (ConfigError, OSError, ValueError, LookupError) as exc:
            return self._problem(exc, tmp)
        finally:
            tmp.write_text(self.text())
        return None

    def _problem(self, exc: Exception, tmp: Path) -> str:
        return str(exc).replace(str(tmp), str(self.path))

    def _empty(self, parts: list[str], key: str) -> None:
        """Write the emptied list at ``parts`` as ``[]`` after its key. ruamel would
        otherwise put ``[]`` below the key's comment, which is not YAML."""
        owner = self._descend(parts[:-1], key, create=False)
        at = _position(owner, parts[-1], key)
        made = CommentedSeq()
        made.fa.set_flow_style()
        owner[at] = made
        if isinstance(owner, CommentedMap):
            owner.ca.items.pop(at, None)

    # -- walking ----------------------------------------------------------------------

    def _descend(self, parts: list[str], key: str, create: bool):
        """The mapping or list of this file that ``parts`` lead to."""
        node = self.data
        for i, part in enumerate(parts):
            at = _position(node, part, key, new=create)
            if not _has(node, at):
                if not create:
                    raise EditError(f"no key {key!r}", self.path)
                if isinstance(node, list):
                    raise EditError(f"{key}: no item {part!r} in this file", self.path)
                made = CommentedMap()
                if self.get(".".join(parts[:i + 1]), None) is None:
                    made.fa.set_flow_style()
                node[at] = made
            elif not isinstance(node[at], (dict, list)):
                if not create:
                    raise EditError(f"no key {key!r}", self.path)
                raise EditError(f"{'.'.join(parts[:i + 1])} is {node[at]!r}, with no keys "
                                "under it; set it as a whole", self.path)
            node = node[at]
        return node

    def _list(self, key: str, create: bool = False) -> CommentedSeq:
        parts = split(key)
        parent = self._descend(parts[:-1], key, create=create)
        at = _position(parent, parts[-1], key, new=create)
        if not _has(parent, at):
            if self.get(key, None) is not None:
                raise EditError(f"{key} comes from an included file; its items are changed "
                                "there", self.path)
            if not create:
                raise EditError(f"no key {key!r}", self.path)
            parent[at] = CommentedSeq()
        if not isinstance(parent[at], list):
            raise EditError(f"{key} is not a list", self.path)
        return parent[at]

    def _item(self, key: str) -> tuple[CommentedSeq, int]:
        parts = split(key)
        if len(parts) < 2:
            raise EditError(f"{key!r} is not an item of a list", self.path)
        seq = self._list(".".join(parts[:-1]))
        at = _position(seq, parts[-1], key)
        if not _has(seq, at):
            raise EditError(f"no item {key!r}", self.path)
        return seq, at


def _parse(text: str, path: Path):
    """A round-trip loader set to the file's own indentation, and its contents."""
    try:
        _, indent, offset = load_yaml_guess_indent(text)
        loader = YAML()
        loader.preserve_quotes = True
        loader.width = 4096
        loader.indent(mapping=2, sequence=indent or 2, offset=offset or 0)
        data = loader.load(text)
    except YAMLError as exc:
        raise EditError(str(exc), path) from None
    return loader, CommentedMap() if data is None else data


def _position(node, part: str, key: str, new: bool = False):
    """The key or index that ``part`` names in ``node``."""
    if isinstance(node, dict):
        return part
    if not isinstance(node, list):
        raise EditError(f"no key {key!r}")
    if any(isinstance(item, dict) and set(item) == {INCLUDE} for item in node):
        raise EditError(f"{key}: this list takes items from an included file, so they "
                        "cannot be addressed here; change them there")
    if re.fullmatch(r"-?\d+", part):
        index = int(part)
        if not -len(node) <= index < len(node):
            raise EditError(f"{key}: no item {index} (the list has {len(node)})")
        return index % len(node)
    items = [item if isinstance(item, dict) else {} for item in node]
    for i, item in enumerate(items):
        if item.get("name") == part:
            return i
    kind, _, nth = part.partition(":")
    found = [i for i, item in enumerate(items) if item.get("type") == kind]
    if found and not nth and len(found) > 1:
        raise EditError(f"{key}: {len(found)} items have type {kind!r}; say which, as "
                        f"{kind}:1 to {kind}:{len(found)}")
    if found and (not nth or nth.isdigit() and 1 <= int(nth) <= len(found)):
        return found[int(nth or 1) - 1]
    names = [str(item.get("name") or item.get("type") or i) for i, item in enumerate(items)]
    raise EditError(f"{key}: no item {part!r} (there are: {', '.join(names) or 'none'})")


def _has(node, at) -> bool:
    if isinstance(node, list):
        return isinstance(at, int) and 0 <= at < len(node)
    return at in node


def _node(value, old=None, new_item: bool = False):
    """``value`` as ruamel nodes. A mapping or list takes the style (one line or block)
    of the node it replaces or follows; a new one is written on one line."""
    flow = True
    if isinstance(old, (CommentedMap, CommentedSeq)):
        flow = old.fa.flow_style() is not False
    if isinstance(value, dict):
        out = CommentedMap((k, _node(v)) for k, v in value.items())
    elif isinstance(value, (list, tuple)):
        out = CommentedSeq(_node(v) for v in value)
    elif isinstance(value, str):
        # PyYAML (YAML 1.1) reads the files: quote a word it would take for another type.
        try:
            plain = yaml.safe_load(value) == value
        except yaml.YAMLError:
            plain = False
        return value if plain else SingleQuotedScalarString(value)
    else:
        return value
    if flow:
        out.fa.set_flow_style()
    else:
        out.fa.set_block_style()
    return out


def _reorder(seq: CommentedSeq, order: list[int]) -> None:
    """Keep the items of ``seq`` at the positions ``order``, in that order, each with
    its comments."""
    items = [seq[i] for i in order]
    comments = {new: seq.ca.items[old] for new, old in enumerate(order) if old in seq.ca.items}
    list.clear(seq)
    list.extend(seq, items)
    seq.ca.items.clear()
    seq.ca.items.update(comments)
