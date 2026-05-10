"""CLI entry point for designchor."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from . import __version__


@click.group()
@click.version_option(__version__)
def main():
    """designchor — extract DESIGN.md from HTML, images, or URLs.

    Generate the design system document that AI agents read to build
    pixel-perfect UI. Follows the Google Stitch / awesome-design-md format.
    """


@main.command()
@click.argument("source", type=click.Path(exists=True))
@click.option("-o", "--output", default="DESIGN.md", help="Output file path")
@click.option("--colors", default=12, type=click.IntRange(min=1, max=256),
              help="Number of colors to extract from images (1-256)")
@click.option("--json", "as_json", is_flag=True, help="Output intermediate JSON instead of markdown")
def extract(source: str, output: str, colors: int, as_json: bool):
    """Extract DESIGN.md from a local HTML file or image.

    Accepts .html, .htm, .jpg, .jpeg, .png, .webp, .svg files.
    """
    path = Path(source)
    ext = path.suffix.lower()

    try:
        if ext in (".html", ".htm", ".svg"):
            click.echo(f"🔍 Parsing HTML: {path.name}")
            from .extract_html import extract_from_html
            ds = extract_from_html(source)
        elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"):
            click.echo(f"🎨 Extracting palette from image: {path.name}")
            from .extract_image import extract_from_image
            ds = extract_from_image(source, num_colors=colors)
        else:
            raise click.ClickException(
                f"Unsupported file type: {ext}\n"
                "Supported: .html, .htm, .jpg, .jpeg, .png, .webp, .svg"
            )
    except click.ClickException:
        raise
    except Exception as exc:
        raise click.ClickException(f"Extraction failed: {exc}") from exc

    _output_result(ds, output, as_json)


@main.command("from-url")
@click.argument("url")
@click.option("-o", "--output", default="DESIGN.md", help="Output file path")
@click.option("--timeout", default=30000, type=click.IntRange(min=1000, max=120000),
              help="Page load timeout in ms (1000-120000)")
@click.option("--json", "as_json", is_flag=True, help="Output intermediate JSON instead of markdown")
def from_url(url: str, output: str, timeout: int, as_json: bool):
    """Extract DESIGN.md from a live URL.

    Uses Playwright (if installed) for accurate computed-style extraction.
    Falls back to static HTML parsing if Playwright is not available.

    Install browser support: pip install 'designchor[browser]' && playwright install chromium
    """
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    click.echo(f"🌐 Fetching: {url}")
    try:
        from .extract_url import extract_from_url
        ds = extract_from_url(url, timeout=timeout)
    except Exception as exc:
        raise click.ClickException(f"Failed to fetch URL: {exc}") from exc

    _output_result(ds, output, as_json)


@main.command()
@click.argument("source", type=click.Path(exists=True))
@click.option("-o", "--output", default="palette.json", help="Output JSON file path")
@click.option("--colors", default=12, type=click.IntRange(min=1, max=256),
              help="Number of colors to extract (1-256)")
def palette(source: str, output: str, colors: int):
    """Extract just the color palette from an image as JSON."""
    import json

    try:
        from .extract_image import extract_from_image
        ds = extract_from_image(source, num_colors=colors)
    except Exception as exc:
        raise click.ClickException(f"Palette extraction failed: {exc}") from exc

    palette_data = [
        {"hex": c.hex, "name": c.name, "role": c.role,
         "percentage": round(c.frequency / max(sum(x.frequency for x in ds.colors), 1) * 100, 1)}
        for c in ds.colors
    ]

    out_path = Path(output)
    out_path.write_text(json.dumps(palette_data, indent=2))
    click.echo(f"🎨 Palette saved to {out_path} ({len(palette_data)} colors)")


def _output_result(ds, output: str, as_json: bool):
    """Write the design system to file."""
    import json
    from dataclasses import asdict

    try:
        if as_json:
            out_path = Path(output).with_suffix(".json") if not output.endswith(".json") else Path(output)
            data = asdict(ds)
            out_path.write_text(json.dumps(data, indent=2, default=str))
            click.echo(f"📋 JSON saved to {out_path}")
        else:
            from .generator import render
            md = render(ds)
            out_path = Path(output)
            out_path.write_text(md)
            click.echo(f"✅ DESIGN.md saved to {out_path}")
            click.echo(f"   Confidence: {ds.confidence}")
            click.echo(f"   Colors: {len(ds.colors)} | Fonts: {len(ds.font_families)} | Components: {len(ds.components)}")
    except Exception as exc:
        raise click.ClickException(f"Failed to write output: {exc}") from exc


if __name__ == "__main__":
    main()
