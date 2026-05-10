"""Extract a color palette from images using Pillow quantization."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from PIL import Image

from .models import ColorToken, DesignSystem


def extract_from_image(source: str | Path, num_colors: int = 12) -> DesignSystem:
    """Extract dominant colors from an image and build a scaffold DESIGN.md."""
    path = Path(source)
    img = Image.open(path).convert("RGB")

    # Resize for speed
    img.thumbnail((400, 400), Image.LANCZOS)

    # Quantize to extract dominant colors
    quantized = img.quantize(colors=num_colors, method=Image.Quantize.MEDIANCUT)
    palette_data = quantized.getpalette()
    if not palette_data:
        return _empty_scaffold(path)

    # Count pixel frequency per palette index
    pixel_counts = Counter(quantized.getdata())

    colors: list[ColorToken] = []
    total_pixels = sum(pixel_counts.values())

    for idx, count in pixel_counts.most_common(num_colors):
        if idx * 3 + 2 >= len(palette_data):
            continue
        r = palette_data[idx * 3]
        g = palette_data[idx * 3 + 1]
        b = palette_data[idx * 3 + 2]
        hex_val = f"#{r:02x}{g:02x}{b:02x}"
        pct = count / total_pixels * 100

        role = _guess_role(r, g, b, pct, len(colors))
        name = _name_color_rgb(r, g, b)

        colors.append(
            ColorToken(
                hex=hex_val,
                name=name,
                role=role,
                context=f"{pct:.1f}% of pixels",
                frequency=count,
                rgba=(r, g, b, 1.0),
            )
        )

    ds = DesignSystem(
        name=path.stem.replace("-", " ").replace("_", " ").title(),
        source=str(path),
        source_type="image",
        colors=colors,
        confidence="low",
        extraction_notes=[
            f"Extracted {len(colors)} dominant colors from image via quantization",
            "Typography, components, layout, and depth sections are scaffolded — fill them in manually or with an AI agent",
            f"Source image: {path.name} ({img.size[0]}×{img.size[1]})",
        ],
    )

    # Infer basic theme from dominant colors
    ds.theme_description = _infer_theme_from_colors(colors)
    ds.key_characteristics = _infer_chars_from_colors(colors)
    ds.quick_colors = {c.role.title(): c.hex for c in colors[:5] if c.role}
    ds.dos = [
        "Use the extracted palette as the color foundation",
        "Validate colors against the source image for accuracy",
    ]
    ds.donts = [
        "Don't treat image-extracted colors as definitive — verify against actual brand guidelines",
        "Don't assume typography or spacing from image analysis alone",
    ]

    return ds


def _guess_role(r: int, g: int, b: int, pct: float, idx: int) -> str:
    """Guess semantic role from color and position."""
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if pct > 30 and lum > 200:
        return "background"
    if pct > 30 and lum < 50:
        return "background"  # dark background
    if idx == 0:
        return "background" if lum > 128 else "background"
    if lum < 40:
        return "text"
    if lum > 220:
        return "surface"
    # Check saturation
    mx, mn = max(r, g, b), min(r, g, b)
    sat = (mx - mn) / mx if mx > 0 else 0
    if sat > 0.5:
        return "accent"
    if lum > 180:
        return "border"
    return "secondary"


def _name_color_rgb(r: int, g: int, b: int) -> str:
    """Human-readable color name from RGB."""
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if r == g == b or (max(r, g, b) - min(r, g, b)) < 15:
        if lum > 240: return "White"
        if lum > 200: return "Light Gray"
        if lum > 140: return "Gray"
        if lum > 60: return "Dark Gray"
        if lum > 10: return "Near Black"
        return "Black"

    mx = max(r, g, b)
    if r == mx and r > g + 30 and r > b + 30: return "Red"
    if g == mx and g > r + 30 and g > b + 30: return "Green"
    if b == mx and b > r + 30 and b > g + 30: return "Blue"
    if r > 200 and g > 150 and b < 100: return "Orange"
    if r > 200 and g > 200 and b < 100: return "Yellow"
    if r > 150 and b > 150 and g < 100: return "Purple"
    if r < 100 and g > 150 and b > 150: return "Teal"
    if r > 200 and g < 100 and b > 150: return "Pink"
    return "Accent"


def _infer_theme_from_colors(colors: list[ColorToken]) -> str:
    if not colors:
        return "Unable to determine theme from image."
    bg = colors[0]
    lum = bg.rgba[0] * 0.299 + bg.rgba[1] * 0.587 + bg.rgba[2] * 0.114 if bg.rgba else 128
    mood = "dark, immersive" if lum < 128 else "light, clean"
    accents = [c for c in colors if c.role == "accent"]
    accent_desc = f" with {accents[0].name.lower()} accent ({accents[0].hex})" if accents else ""
    return f"A {mood} design{accent_desc}. Palette extracted from image — verify against source."


def _infer_chars_from_colors(colors: list[ColorToken]) -> list[str]:
    chars = []
    bg = colors[0] if colors else None
    if bg:
        lum = bg.rgba[0] * 0.299 + bg.rgba[1] * 0.587 + bg.rgba[2] * 0.114 if bg.rgba else 128
        chars.append("Dark-mode primary" if lum < 128 else "Light-mode primary")
    accents = [c for c in colors if c.role == "accent"]
    if accents:
        chars.append(f"Dominant accent: {accents[0].name} ({accents[0].hex})")
    chars.append(f"{len(colors)} colors extracted from image")
    return chars


def _empty_scaffold(path: Path) -> DesignSystem:
    return DesignSystem(
        name=path.stem,
        source=str(path),
        source_type="image",
        confidence="low",
        extraction_notes=["Could not extract palette from image"],
    )
