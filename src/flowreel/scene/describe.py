"""Making a new shot file and saying what a shot holds, for ``shot new|list|show``.

Both work from the same declarations the loader checks a shot against, so they cannot
drift from it.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from flowreel.scene import axes, centreline, flow_layers, marker_layers, supports  # noqa: F401  (registers layers)
from flowreel.scene.layers import available, layer_type
from flowreel.scene.shot import DEFAULT_SIZE, KEYS, REQUIRED

#: Top-level keys with a value when they are left out.
DEFAULTS = {"size": list(DEFAULT_SIZE), "background": "black", "antialias": "ssaa"}


def flow_value(value) -> str:
    """``value`` as YAML on one line."""
    if isinstance(value, tuple):
        value = list(value)
    text = yaml.safe_dump(value, default_flow_style=True, width=10_000, sort_keys=False)
    return text.strip().removesuffix("...").strip()


def new_shot(name: str, source: str, layers=("body",), steps=None, view: str = "main",
             track: str | None = None) -> str:
    """The text of a new shot ``name`` of the tag ``source``.

    ``layers`` are layer types, each written with its required options only. ``steps``
    are the source's steps: the shot runs through all of them (without them it is
    frozen at step 0). ``track`` replaces ``view`` as the camera. Raises ``ValueError``
    for an unknown layer type.
    """
    unknown = [n for n in layers if n not in available()]
    if unknown:
        raise ValueError(f"unknown layer type {unknown[0]!r} (one of: {', '.join(available())})")
    steps = list(steps or [])
    time = {"steps": [steps[0], steps[-1]]} if len(steps) > 1 else \
        {"frozen": steps[0] if steps else 0, "frames": 48}
    camera = {"track": track} if track else {"view": view}
    lines = [f"name: {flow_value(name)}", f"source: {flow_value(source)}",
             f"time: {flow_value(time)}", f"camera: {flow_value(camera)}",
             f"size: {flow_value(list(DEFAULT_SIZE))}", "background: black",
             "layers:                    # drawn bottom first"]
    for kind in layers:
        spec = {"type": kind}
        spec.update({o.name: o.example for o in layer_type(kind).options if o.required})
        lines.append(f"  - {flow_value(spec)}")
    return "\n".join(lines) + "\n"


def addresses(layers: list) -> list[str]:
    """How each layer of ``layers`` is named in a command: its type, or ``type:N`` when
    several have it."""
    kinds = [str(spec.get("type")) for spec in layers]
    return [k if kinds.count(k) == 1 else f"{k}:{kinds[:i].count(k) + 1}"
            for i, k in enumerate(kinds)]


def layer_rows(layers: list) -> list[str]:
    """One line per layer: its position, its name in a command and the options written."""
    rows = []
    for i, (spec, name) in enumerate(zip(layers, addresses(layers))):
        rest = ", ".join(f"{k}={flow_value(v)}" for k, v in spec.items() if k != "type")
        rows.append(f"{i}  {name:<12} {rest}".rstrip())
    return rows


def show(data: dict) -> str:
    """Every key of the shot ``data`` (includes resolved) with the value in force;
    ``(default)`` marks those the file does not give."""
    lines = []
    for key in KEYS:
        if key == "layers":
            continue
        if key in data:
            lines.append(f"{key}: {flow_value(data[key])}")
        elif key in DEFAULTS and key not in REQUIRED:
            lines.append(f"{key}: {flow_value(DEFAULTS[key])}  (default)")
    layers = data.get("layers", [])
    lines.append("layers:")
    for i, (spec, name) in enumerate(zip(layers, addresses(layers))):
        lines.append(f"  {i}  {name}")
        for option in layer_type(spec["type"]).options:
            if option.name in spec:
                lines.append(f"       {option.name}: {flow_value(spec[option.name])}")
            elif option.default is not None:
                lines.append(f"       {option.name}: {flow_value(option.default)}  (default)")
    return "\n".join(lines)


def shot_files(root: str | Path) -> list[Path]:
    """The shot files of the project at ``root``: ``shots/*.yml``."""
    return sorted(p for p in (Path(root) / "shots").glob("*.yml") if not p.name.startswith("."))
