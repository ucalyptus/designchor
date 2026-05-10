"""Structured data models for extracted design tokens."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ColorToken:
    hex: str
    name: str = ""
    role: str = ""  # text, background, accent, border, shadow, link, etc.
    context: str = ""  # where it was found (e.g., "body color", "h1 color")
    frequency: int = 1
    rgba: tuple[int, int, int, float] | None = None

    def __post_init__(self):
        self.hex = self.hex.lower().strip()


@dataclass
class TypographyToken:
    role: str  # display, heading, subheading, body, caption, mono, etc.
    font_family: str = ""
    size: str = ""
    weight: str = ""
    line_height: str = ""
    letter_spacing: str = ""
    notes: str = ""


@dataclass
class ShadowToken:
    value: str  # raw CSS box-shadow value
    level: str = ""  # flat, subtle, card, elevated, overlay
    use: str = ""  # what it's used on


@dataclass
class ComponentToken:
    kind: str  # button, card, input, nav, badge, etc.
    variant: str = ""  # primary, secondary, ghost, etc.
    properties: dict = field(default_factory=dict)  # CSS property → value


@dataclass
class SpacingToken:
    value: str  # e.g., "8px", "1rem"
    px: float = 0  # normalized to px
    context: str = ""  # padding, margin, gap


@dataclass
class RadiusToken:
    value: str  # CSS value
    px: float = 0
    use: str = ""  # button, card, pill, etc.


@dataclass
class DesignSystem:
    """Complete extracted design system — the intermediate representation."""

    name: str = "Extracted Design System"
    source: str = ""  # file path or URL
    source_type: str = ""  # html, image, url

    # Section 1: Visual Theme
    theme_description: str = ""
    key_characteristics: list[str] = field(default_factory=list)

    # Section 2: Colors
    colors: list[ColorToken] = field(default_factory=list)

    # Section 3: Typography
    font_families: list[str] = field(default_factory=list)
    typography: list[TypographyToken] = field(default_factory=list)

    # Section 4: Components
    components: list[ComponentToken] = field(default_factory=list)

    # Section 5: Layout
    spacing_scale: list[SpacingToken] = field(default_factory=list)
    max_width: str = ""
    grid_type: str = ""  # flex, grid, etc.

    # Section 6: Depth
    shadows: list[ShadowToken] = field(default_factory=list)
    radii: list[RadiusToken] = field(default_factory=list)

    # Section 7: Do's and Don'ts (generated from analysis)
    dos: list[str] = field(default_factory=list)
    donts: list[str] = field(default_factory=list)

    # Section 8: Responsive
    breakpoints: dict[str, str] = field(default_factory=dict)
    touch_targets: list[str] = field(default_factory=list)

    # Section 9: Agent Prompt Guide (generated)
    quick_colors: dict[str, str] = field(default_factory=dict)
    example_prompts: list[str] = field(default_factory=list)

    # Metadata
    confidence: str = "medium"  # low, medium, high
    extraction_notes: list[str] = field(default_factory=list)
