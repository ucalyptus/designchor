"""Render a DesignSystem into a DESIGN.md file."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from .models import DesignSystem

TEMPLATE_DIR = Path(__file__).parent / "templates"


def render(ds: DesignSystem) -> str:
    """Render a DesignSystem into DESIGN.md markdown."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=False,
        keep_trailing_newline=True,
    )
    template = env.get_template("design.md.j2")
    return template.render(ds=ds)
