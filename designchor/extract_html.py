"""Extract design tokens from HTML + CSS sources."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import tinycss2
from bs4 import BeautifulSoup

from .models import (
    ColorToken,
    ComponentToken,
    DesignSystem,
    RadiusToken,
    ShadowToken,
    SpacingToken,
    TypographyToken,
)

# ── Color patterns ──────────────────────────────────────────────────────
HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}){1,2}\b")
RGB_RE = re.compile(r"rgba?\(\s*([\d.]+%?)\s*,\s*([\d.]+%?)\s*,\s*([\d.]+%?)\s*(?:,\s*([\d.]+))?\s*\)")
HSL_RE = re.compile(r"hsla?\(\s*([\d.]+)\s*,\s*([\d.]+)%\s*,\s*([\d.]+)%\s*(?:,\s*([\d.]+))?\s*\)")

# ── Property → role mapping ────────────────────────────────────────────
ROLE_MAP = {
    "color": "text",
    "background-color": "background",
    "background": "background",
    "border-color": "border",
    "border": "border",
    "border-top-color": "border",
    "border-bottom-color": "border",
    "border-left-color": "border",
    "border-right-color": "border",
    "outline-color": "focus",
    "outline": "focus",
    "box-shadow": "shadow",
    "text-decoration-color": "accent",
    "fill": "icon",
    "stroke": "icon",
}

# CSS custom properties that hint at roles
VAR_ROLE_HINTS = {
    "primary": "accent", "accent": "accent", "brand": "accent",
    "bg": "background", "background": "background", "surface": "background",
    "text": "text", "foreground": "text", "heading": "text",
    "border": "border", "divider": "border", "separator": "border",
    "link": "link", "hover": "interactive", "focus": "focus",
    "muted": "secondary", "gray": "secondary", "grey": "secondary",
    "error": "error", "danger": "error", "warning": "warning", "success": "success",
}

# ── Font property names ─────────────────────────────────────────────────
FONT_PROPS = {"font-family", "font-size", "font-weight", "line-height", "letter-spacing"}

# ── Component selectors heuristic ───────────────────────────────────────
COMPONENT_PATTERNS = {
    "button": re.compile(r"(^|\s)(button|btn|\.btn|\.button|a\.cta|\.cta)", re.I),
    "card": re.compile(r"(^|\s)(\.card|\.panel|\.tile|\.box)", re.I),
    "input": re.compile(r"(^|\s)(input|textarea|\.input|\.field|select)", re.I),
    "nav": re.compile(r"(^|\s)(nav|\.nav|\.navbar|header|\.header)", re.I),
    "badge": re.compile(r"(^|\s)(\.badge|\.tag|\.pill|\.chip|\.label)", re.I),
}


def extract_from_html(source: str | Path, base_url: str = "") -> DesignSystem:
    """Extract design tokens from an HTML file or string."""
    if isinstance(source, Path):
        path = source
    elif isinstance(source, str) and not source.lstrip().startswith("<"):
        path = Path(source)
    else:
        path = None
    if path and path.exists():
        html = path.read_text(encoding="utf-8", errors="replace")
        name = path.stem.replace("-", " ").replace("_", " ").title()
        src = str(path)
    else:
        html = source
        name = "Extracted Design"
        src = base_url or "<inline>"

    soup = BeautifulSoup(html, "html.parser")
    css_text = _collect_css(soup)

    ds = DesignSystem(name=name, source=src, source_type="html")

    # Parse CSS
    rules = tinycss2.parse_stylesheet(css_text, skip_whitespace=True, skip_comments=True)
    declarations = _flatten_declarations(rules)

    # Extract tokens
    ds.colors = _extract_colors(declarations)
    ds.font_families, ds.typography = _extract_typography(declarations)
    ds.components = _extract_components(rules)
    ds.shadows = _extract_shadows(declarations)
    ds.radii = _extract_radii(declarations)
    ds.spacing_scale = _extract_spacing(declarations)
    ds.breakpoints = _extract_breakpoints(css_text)
    ds.max_width = _extract_max_width(declarations)

    # Generate qualitative sections
    ds.key_characteristics = _infer_characteristics(ds)
    ds.theme_description = _infer_theme(ds)
    ds.dos, ds.donts = _infer_guidelines(ds)
    ds.quick_colors = _build_quick_colors(ds)
    ds.example_prompts = _build_prompts(ds)
    ds.confidence = "medium"

    return ds


# ── CSS collection ──────────────────────────────────────────────────────

def _collect_css(soup: BeautifulSoup) -> str:
    """Collect all CSS from <style> blocks and inline styles."""
    parts: list[str] = []

    # <style> blocks
    for tag in soup.find_all("style"):
        if tag.string:
            parts.append(tag.string)

    # Inline styles → wrap in dummy selector for parsing
    for i, tag in enumerate(soup.find_all(style=True)):
        selector = f"[data-inline-{i}]"
        tag_name = tag.name or "div"
        # Use tag name + classes for better component detection
        classes = ".".join(tag.get("class", []))
        if classes:
            selector = f"{tag_name}.{classes}"
        else:
            selector = tag_name
        parts.append(f"{selector} {{ {tag['style']} }}")

    return "\n".join(parts)


def _flatten_declarations(rules) -> list[tuple[str, str, str]]:
    """Flatten CSS rules into (selector, property, value) tuples."""
    result = []
    for rule in rules:
        if rule.type == "qualified-rule":
            selector = tinycss2.serialize(rule.prelude).strip()
            decls = tinycss2.parse_declaration_list(rule.content, skip_whitespace=True)
            for decl in decls:
                if hasattr(decl, "name"):
                    val = tinycss2.serialize(decl.value).strip()
                    result.append((selector, decl.name, val))
        elif rule.type == "at-rule" and rule.content:
            # Recurse into @media, etc.
            inner = tinycss2.parse_stylesheet(
                tinycss2.serialize(rule.content), skip_whitespace=True, skip_comments=True
            )
            result.extend(_flatten_declarations(inner))
    return result


# ── Color extraction ────────────────────────────────────────────────────

def _extract_colors(declarations) -> list[ColorToken]:
    """Extract and deduplicate color values."""
    color_counts: Counter[str] = Counter()
    color_roles: dict[str, set[str]] = {}
    color_contexts: dict[str, list[str]] = {}

    for selector, prop, val in declarations:
        colors = _find_colors_in_value(val)
        role = ROLE_MAP.get(prop, "")

        # For CSS custom properties (--foo), infer role from the variable name
        if prop.startswith("--") and not role:
            prop_lower = prop.lower()
            for hint_key, hint_role in VAR_ROLE_HINTS.items():
                if hint_key in prop_lower:
                    role = hint_role
                    break

        for c in colors:
            hex_val = _normalize_to_hex(c)
            if not hex_val:
                continue
            color_counts[hex_val] += 1
            color_roles.setdefault(hex_val, set())
            if role:
                color_roles[hex_val].add(role)
            color_contexts.setdefault(hex_val, [])
            color_contexts[hex_val].append(f"{selector} → {prop}")

    tokens = []
    for hex_val, count in color_counts.most_common(30):
        roles = color_roles.get(hex_val, set())
        primary_role = _pick_primary_role(roles) if roles else _guess_role_from_hex(hex_val)
        tokens.append(
            ColorToken(
                hex=hex_val,
                name=_name_color(hex_val),
                role=primary_role,
                context="; ".join(color_contexts.get(hex_val, [])[:3]),
                frequency=count,
            )
        )
    return tokens


def _find_colors_in_value(val: str) -> list[str]:
    """Find all color strings in a CSS value."""
    colors = []
    colors.extend(HEX_RE.findall(val))
    colors.extend(m.group(0) for m in RGB_RE.finditer(val))
    colors.extend(m.group(0) for m in HSL_RE.finditer(val))
    return colors


def _normalize_to_hex(color: str) -> str:
    """Convert any color to a 6-digit hex string."""
    color = color.strip()
    if color.startswith("#"):
        c = color[1:]
        if len(c) == 3:
            c = c[0] * 2 + c[1] * 2 + c[2] * 2
        elif len(c) == 4:
            c = c[0] * 2 + c[1] * 2 + c[2] * 2  # drop alpha
        elif len(c) == 8:
            c = c[:6]  # drop alpha
        return f"#{c.lower()}"

    m = RGB_RE.match(color)
    if m:
        def _parse_channel(v: str) -> int:
            v = v.strip()
            if v.endswith("%"):
                return int(float(v[:-1]) * 255 / 100)
            return max(0, min(255, int(float(v))))
        r, g, b = _parse_channel(m.group(1)), _parse_channel(m.group(2)), _parse_channel(m.group(3))
        return f"#{r:02x}{g:02x}{b:02x}"

    m = HSL_RE.match(color)
    if m:
        h, s, l = float(m.group(1)), float(m.group(2)) / 100, float(m.group(3)) / 100
        r, g, b = _hsl_to_rgb(h, s, l)
        return f"#{r:02x}{g:02x}{b:02x}"

    return ""


def _hsl_to_rgb(h: float, s: float, l: float) -> tuple[int, int, int]:
    """Convert HSL to RGB integers."""
    if s == 0:
        v = int(l * 255)
        return (v, v, v)
    h /= 360
    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q

    def hue2rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1 / 6: return p + (q - p) * 6 * t
        if t < 1 / 2: return q
        if t < 2 / 3: return p + (q - p) * (2 / 3 - t) * 6
        return p

    r = int(hue2rgb(p, q, h + 1 / 3) * 255)
    g = int(hue2rgb(p, q, h) * 255)
    b = int(hue2rgb(p, q, h - 1 / 3) * 255)
    return (r, g, b)


def _pick_primary_role(roles: set[str]) -> str:
    # Prefer semantic roles from CSS variables over property-based roles
    priority = ["accent", "background", "text", "border", "link", "error", "success",
                "warning", "secondary", "shadow", "focus", "interactive", "icon"]
    for r in priority:
        if r in roles:
            return r
    return next(iter(roles), "")


def _guess_role_from_hex(hex_val: str) -> str:
    """Guess role from luminance."""
    r, g, b = int(hex_val[1:3], 16), int(hex_val[3:5], 16), int(hex_val[5:7], 16)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if lum > 240:
        return "background"
    if lum < 30:
        return "text"
    return "accent"


def _name_color(hex_val: str) -> str:
    """Generate a simple descriptive name for a color."""
    r, g, b = int(hex_val[1:3], 16), int(hex_val[3:5], 16), int(hex_val[5:7], 16)
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    if r == g == b:
        if lum > 240: return "White"
        if lum > 200: return "Light Gray"
        if lum > 140: return "Gray"
        if lum > 60: return "Dark Gray"
        if lum > 10: return "Near Black"
        return "Black"

    # Dominant channel heuristic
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


# ── Typography extraction ───────────────────────────────────────────────

def _extract_typography(declarations) -> tuple[list[str], list[TypographyToken]]:
    """Extract font families and build a typography hierarchy."""
    families_seen: set[str] = set()
    # Group by selector to build complete type specs
    selector_fonts: dict[str, dict[str, str]] = {}

    # Separate named fonts from system fallbacks
    system_fonts = {
        "sans-serif", "serif", "monospace", "cursive", "system-ui",
        "ui-sans-serif", "ui-serif", "ui-monospace",
        "-apple-system", "blinkmacfontsmystem", "blinkmacSystemfont",
        "blinkmacsystemfont",
        "segoe ui", "roboto", "helvetica neue", "arial", "noto sans",
        "liberation sans", "helvetica",
    }

    for selector, prop, val in declarations:
        if prop in FONT_PROPS:
            selector_fonts.setdefault(selector, {})[prop] = val
        if prop == "font-family":
            for fam in val.split(","):
                clean = fam.strip().strip("'\"")
                if clean and clean.lower() not in system_fonts:
                    families_seen.add(clean)

    # Build hierarchy from selectors
    tokens: list[TypographyToken] = []
    role_map = {
        "h1": "Display / Hero",
        "h2": "Section Heading",
        "h3": "Sub-heading",
        "h4": "Card Title",
        "h5": "Label",
        "h6": "Overline",
        "p": "Body",
        "body": "Body Default",
        "small": "Caption",
        "a": "Link",
        "button": "Button",
        "input": "Input",
        "code": "Code / Mono",
        "pre": "Code Block",
    }

    for selector, props in selector_fonts.items():
        role = ""
        sel_lower = selector.lower().strip()
        for tag, r in role_map.items():
            if sel_lower == tag or sel_lower.endswith(f" {tag}") or f".{tag}" in sel_lower:
                role = r
                break
        if not role:
            role = f"Custom ({selector[:40]})"

        tokens.append(
            TypographyToken(
                role=role,
                font_family=props.get("font-family", "").split(",")[0].strip("'\" "),
                size=props.get("font-size", ""),
                weight=props.get("font-weight", ""),
                line_height=props.get("line-height", ""),
                letter_spacing=props.get("letter-spacing", ""),
            )
        )

    return sorted(families_seen), tokens


# ── Component extraction ────────────────────────────────────────────────

def _extract_components(rules) -> list[ComponentToken]:
    """Identify component patterns from CSS selectors."""
    components = []
    for rule in rules:
        if rule.type != "qualified-rule":
            continue
        selector = tinycss2.serialize(rule.prelude).strip()
        for kind, pattern in COMPONENT_PATTERNS.items():
            if pattern.search(selector):
                decls = tinycss2.parse_declaration_list(rule.content, skip_whitespace=True)
                props = {}
                for d in decls:
                    if hasattr(d, "name"):
                        props[d.name] = tinycss2.serialize(d.value).strip()
                if props:
                    components.append(
                        ComponentToken(kind=kind, variant=selector[:60], properties=props)
                    )
                break
    return components


# ── Shadow extraction ───────────────────────────────────────────────────

def _extract_shadows(declarations) -> list[ShadowToken]:
    """Extract box-shadow values."""
    shadows = []
    seen = set()
    for _, prop, val in declarations:
        if prop == "box-shadow" and val not in ("none", "initial", "inherit") and val not in seen:
            seen.add(val)
            level = _classify_shadow(val)
            shadows.append(ShadowToken(value=val, level=level))
    return shadows


def _classify_shadow(val: str) -> str:
    """Classify shadow complexity."""
    parts = _split_shadow_layers(val)
    if len(parts) >= 3:
        return "elevated"
    if "inset" in val:
        return "inset"
    if "0px 0px 0px" in val or "0 0 0" in val:
        return "ring/border"
    nums = re.findall(r"(\d+)px", val)
    if not nums:
        nums = re.findall(r"\b(\d+)\b", val)
    if nums:
        max_blur = max(int(n) for n in nums)
        if max_blur <= 2:
            return "subtle"
        if max_blur <= 8:
            return "card"
        return "elevated"
    return "subtle"


def _split_shadow_layers(val: str) -> list[str]:
    """Split box-shadow into layers, respecting commas inside rgba()/hsla()."""
    layers: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in val:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            layers.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    if current:
        layers.append("".join(current).strip())
    return layers


# ── Border radius extraction ───────────────────────────────────────────

def _extract_radii(declarations) -> list[RadiusToken]:
    """Extract border-radius values."""
    radii_count: Counter[str] = Counter()
    for _, prop, val in declarations:
        if "border-radius" in prop or "border" in prop and "radius" in prop:
            radii_count[val] += 1

    tokens = []
    for val, _ in radii_count.most_common(15):
        px = _parse_px(val.split()[0] if val else "0")
        use = _classify_radius(px, val)
        tokens.append(RadiusToken(value=val, px=px, use=use))
    return tokens


def _classify_radius(px: float, val: str) -> str:
    if "9999" in val or "999" in val:
        return "pill"
    if "50%" in val:
        return "circle"
    if px >= 24:
        return "large"
    if px >= 12:
        return "comfortable"
    if px >= 8:
        return "standard"
    if px >= 4:
        return "subtle"
    return "micro"


# ── Spacing extraction ──────────────────────────────────────────────────

def _extract_spacing(declarations) -> list[SpacingToken]:
    """Extract spacing values from padding, margin, gap."""
    spacing_count: Counter[str] = Counter()
    for _, prop, val in declarations:
        if prop in ("padding", "margin", "gap", "row-gap", "column-gap",
                     "padding-top", "padding-bottom", "padding-left", "padding-right",
                     "margin-top", "margin-bottom", "margin-left", "margin-right"):
            for part in val.split():
                px = _parse_px(part)
                if 0 < px <= 200:
                    spacing_count[part] += 1

    tokens = []
    for val, count in spacing_count.most_common(20):
        tokens.append(SpacingToken(value=val, px=_parse_px(val), context=f"used {count}x"))
    tokens.sort(key=lambda t: t.px)
    return tokens


# ── Breakpoint extraction ───────────────────────────────────────────────

MEDIA_RE = re.compile(r"@media[^{]*\b(min|max)-width\s*:\s*([\d.]+)(px|em|rem)", re.I)


def _extract_breakpoints(css_text: str) -> dict[str, str]:
    """Extract responsive breakpoints from @media queries."""
    bps: dict[str, str] = {}
    for m in MEDIA_RE.finditer(css_text):
        direction, val, unit = m.group(1), m.group(2), m.group(3)
        key = f"{direction}-width: {val}{unit}"
        bps[key] = f"{val}{unit}"
    return dict(sorted(bps.items(), key=lambda x: float(re.findall(r"[\d.]+", x[1])[0])))


def _extract_max_width(declarations) -> str:
    """Find the primary container max-width."""
    for _, prop, val in declarations:
        if prop == "max-width" and "px" in val:
            px = _parse_px(val)
            if 900 <= px <= 1600:
                return val
    return ""


# ── Inference helpers ───────────────────────────────────────────────────

def _infer_characteristics(ds: DesignSystem) -> list[str]:
    chars = []
    if ds.font_families:
        chars.append(f"Primary typeface: {ds.font_families[0]}")
    bg_colors = [c for c in ds.colors if c.role == "background"]
    text_colors = [c for c in ds.colors if c.role == "text"]
    if bg_colors:
        lum = _hex_luminance(bg_colors[0].hex)
        chars.append("Dark-mode primary" if lum < 0.3 else "Light-mode primary")
    accent_colors = [c for c in ds.colors if c.role == "accent"]
    if accent_colors:
        chars.append(f"Accent color: {accent_colors[0].hex}")
    if ds.shadows:
        chars.append(f"{len(ds.shadows)} shadow levels detected")
    if ds.radii:
        max_r = max(r.px for r in ds.radii)
        if max_r > 900:
            chars.append("Pill/full-radius elements present")
    return chars


def _infer_theme(ds: DesignSystem) -> str:
    bg = [c for c in ds.colors if c.role == "background"]
    is_dark = bg and _hex_luminance(bg[0].hex) < 0.3
    accent = [c for c in ds.colors if c.role == "accent"]
    font = ds.font_families[0] if ds.font_families else "system default"

    mood = "dark, immersive" if is_dark else "clean, light"
    accent_desc = f" with {accent[0].name.lower()} accent ({accent[0].hex})" if accent else ""
    return (
        f"A {mood} design system{accent_desc}. "
        f"Typography is anchored on {font}. "
        f"Extracted from {ds.source}."
    )


def _infer_guidelines(ds: DesignSystem) -> tuple[list[str], list[str]]:
    dos, donts = [], []
    if ds.font_families:
        dos.append(f"Use {ds.font_families[0]} as the primary typeface throughout")
    if ds.colors:
        bg = [c for c in ds.colors if c.role == "background"]
        text = [c for c in ds.colors if c.role == "text"]
        if bg:
            dos.append(f"Use {bg[0].hex} as the primary background")
        if text:
            dos.append(f"Use {text[0].hex} for primary text")
    if ds.shadows:
        dos.append("Use the extracted shadow system for consistent depth")
        donts.append("Don't mix arbitrary shadows — stick to the extracted levels")
    if ds.radii:
        dos.append("Follow the extracted border-radius scale for consistency")
    donts.append("Don't introduce colors not in the extracted palette")
    donts.append("Don't use font weights not found in the typography hierarchy")
    return dos, donts


def _build_quick_colors(ds: DesignSystem) -> dict[str, str]:
    qc = {}
    for c in ds.colors:
        if c.role == "background" and "Background" not in qc:
            qc["Background"] = c.hex
        elif c.role == "text" and "Primary Text" not in qc:
            qc["Primary Text"] = c.hex
        elif c.role == "accent" and "Accent" not in qc:
            qc["Accent"] = c.hex
        elif c.role == "border" and "Border" not in qc:
            qc["Border"] = c.hex
        elif c.role == "link" and "Link" not in qc:
            qc["Link"] = c.hex
    return qc


def _build_prompts(ds: DesignSystem) -> list[str]:
    prompts = []
    bg = next((c.hex for c in ds.colors if c.role == "background"), "#ffffff")
    text = next((c.hex for c in ds.colors if c.role == "text"), "#000000")
    accent = next((c.hex for c in ds.colors if c.role == "accent"), "")
    font = ds.font_families[0] if ds.font_families else "system font"

    prompts.append(
        f'"Create a hero section with {bg} background. Headline in {font}, color {text}.'
        + (f' CTA button with {accent} background."' if accent else '"')
    )
    if ds.shadows:
        s = ds.shadows[0]
        prompts.append(f'"Design a card with shadow: {s.value}. Background {bg}, text {text}."')
    return prompts


# ── Utilities ───────────────────────────────────────────────────────────

def _parse_px(val: str) -> float:
    """Parse a CSS length to px (approximate for rem/em)."""
    val = val.strip()
    if val.endswith("px"):
        try:
            return float(val[:-2])
        except ValueError:
            return 0
    if val.endswith("rem"):
        try:
            return float(val[:-3]) * 16
        except ValueError:
            return 0
    if val.endswith("em"):
        try:
            return float(val[:-2]) * 16
        except ValueError:
            return 0
    try:
        return float(val)
    except ValueError:
        return 0


def _hex_luminance(hex_val: str) -> float:
    """Relative luminance of a hex color (0=black, 1=white)."""
    try:
        r, g, b = int(hex_val[1:3], 16), int(hex_val[3:5], 16), int(hex_val[5:7], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255
    except (ValueError, IndexError):
        return 0.5
