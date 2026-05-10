"""Extract design tokens from a live URL using Playwright computed styles."""

from __future__ import annotations

import json

from .extract_html import extract_from_html
from .models import (
    ColorToken,
    ComponentToken,
    DesignSystem,
    RadiusToken,
    ShadowToken,
    SpacingToken,
    TypographyToken,
)

# JS script injected into the page to extract computed styles from real DOM
EXTRACTION_SCRIPT = """
() => {
    const result = {
        colors: {},
        typography: [],
        shadows: [],
        radii: [],
        spacing: [],
        components: [],
        meta: { title: document.title, url: location.href },
    };

    const colorProps = ['color', 'background-color', 'border-color', 'border-top-color',
                        'border-bottom-color', 'border-left-color', 'border-right-color',
                        'outline-color', 'text-decoration-color'];
    const roleMap = {
        'color': 'text', 'background-color': 'background',
        'border-color': 'border', 'border-top-color': 'border',
        'border-bottom-color': 'border', 'outline-color': 'focus',
        'text-decoration-color': 'accent',
    };

    const seen = new Set();

    // Walk visible elements (limit to prevent timeout)
    const allElements = document.querySelectorAll('*');
    const limit = Math.min(allElements.length, 2000);

    for (let i = 0; i < limit; i++) {
        const el = allElements[i];
        const style = getComputedStyle(el);
        const tag = el.tagName.toLowerCase();
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) continue;

        // Colors
        for (const prop of colorProps) {
            const val = style.getPropertyValue(prop);
            if (val && val !== 'rgba(0, 0, 0, 0)' && val !== 'transparent') {
                const key = val;
                if (!result.colors[key]) {
                    result.colors[key] = { value: val, role: roleMap[prop] || '', count: 0, contexts: [] };
                }
                result.colors[key].count++;
                if (result.colors[key].contexts.length < 3) {
                    result.colors[key].contexts.push(tag);
                }
            }
        }

        // Typography (from text-bearing elements)
        const textTags = ['h1','h2','h3','h4','h5','h6','p','span','a','button','label','li','td','th','small','strong','em','code','pre'];
        if (textTags.includes(tag) || el.childNodes.length === 1 && el.childNodes[0].nodeType === 3) {
            const key = `${style.fontFamily}|${style.fontSize}|${style.fontWeight}|${style.lineHeight}|${style.letterSpacing}`;
            if (!seen.has(key)) {
                seen.add(key);
                result.typography.push({
                    tag: tag,
                    classes: el.className ? el.className.toString().substring(0, 60) : '',
                    fontFamily: style.fontFamily,
                    fontSize: style.fontSize,
                    fontWeight: style.fontWeight,
                    lineHeight: style.lineHeight,
                    letterSpacing: style.letterSpacing,
                    color: style.color,
                });
            }
        }

        // Shadows
        const shadow = style.boxShadow;
        if (shadow && shadow !== 'none') {
            const sKey = shadow.substring(0, 200);
            if (!seen.has('s:' + sKey)) {
                seen.add('s:' + sKey);
                result.shadows.push({ value: shadow, tag: tag });
            }
        }

        // Border radius
        const radius = style.borderRadius;
        if (radius && radius !== '0px') {
            if (!seen.has('r:' + radius)) {
                seen.add('r:' + radius);
                result.radii.push({ value: radius, tag: tag });
            }
        }

        // Spacing (padding/margin on containers)
        const containerTags = ['div','section','main','article','aside','header','footer','nav','form'];
        if (containerTags.includes(tag)) {
            for (const sp of ['padding', 'margin', 'gap']) {
                const val = style.getPropertyValue(sp);
                if (val && val !== '0px' && !seen.has('sp:' + val)) {
                    seen.add('sp:' + val);
                    result.spacing.push({ value: val, prop: sp, tag: tag });
                }
            }
        }

        // Components (buttons, links, inputs)
        if (tag === 'button' || (tag === 'a' && el.getAttribute('role') === 'button') ||
            el.classList.contains('btn') || el.classList.contains('button')) {
            result.components.push({
                kind: 'button',
                variant: el.textContent.trim().substring(0, 30),
                bg: style.backgroundColor,
                color: style.color,
                padding: style.padding,
                radius: style.borderRadius,
                shadow: style.boxShadow !== 'none' ? style.boxShadow : '',
                fontSize: style.fontSize,
                fontWeight: style.fontWeight,
            });
        }

        if (tag === 'input' || tag === 'textarea' || tag === 'select') {
            result.components.push({
                kind: 'input',
                variant: el.getAttribute('type') || tag,
                bg: style.backgroundColor,
                color: style.color,
                padding: style.padding,
                radius: style.borderRadius,
                border: style.border,
            });
        }
    }

    // Max-width from body/main containers
    for (const sel of ['main', '[role="main"]', '.container', '.wrapper', '#app', '#root']) {
        const el = document.querySelector(sel);
        if (el) {
            const mw = getComputedStyle(el).maxWidth;
            if (mw && mw !== 'none') {
                result.meta.maxWidth = mw;
                break;
            }
        }
    }

    return result;
}
"""


def extract_from_url(url: str, timeout: int = 30000) -> DesignSystem:
    """Extract design tokens from a live URL using Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        # Fallback: fetch raw HTML and parse statically
        import requests
        resp = requests.get(url, timeout=15, headers={"User-Agent": "designchor/0.1"})
        resp.raise_for_status()
        ds = extract_from_html(resp.text, base_url=url)
        ds.source = url
        ds.source_type = "url (static fallback)"
        ds.confidence = "low"
        ds.extraction_notes.append(
            "Playwright not installed — used static HTML parsing. "
            "Install with: pip install 'designchor[browser]' && playwright install chromium"
        )
        return ds

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url, wait_until="networkidle", timeout=timeout)
        page.wait_for_timeout(2000)  # let animations settle

        raw = page.evaluate(EXTRACTION_SCRIPT)
        html = page.content()
        browser.close()

    return _build_from_browser_data(raw, url, html)


def _build_from_browser_data(raw: dict, url: str, html: str) -> DesignSystem:
    """Convert browser-extracted data to a DesignSystem."""
    ds = DesignSystem(
        name=raw.get("meta", {}).get("title", "Extracted Design"),
        source=url,
        source_type="url (browser-rendered)",
        confidence="high",
    )

    # Colors
    for val_str, info in raw.get("colors", {}).items():
        hex_val = _rgba_str_to_hex(val_str)
        if hex_val:
            ds.colors.append(ColorToken(
                hex=hex_val,
                role=info.get("role", ""),
                context=", ".join(info.get("contexts", [])),
                frequency=info.get("count", 1),
            ))
    # Sort by frequency, deduplicate
    ds.colors.sort(key=lambda c: c.frequency, reverse=True)
    ds.colors = _dedup_colors(ds.colors)[:25]
    # Assign names
    for c in ds.colors:
        c.name = _name_from_hex(c.hex)

    # Typography
    tag_role = {
        "h1": "Display / Hero", "h2": "Section Heading", "h3": "Sub-heading",
        "h4": "Card Title", "h5": "Label", "h6": "Overline",
        "p": "Body", "a": "Link", "button": "Button", "label": "Label",
        "small": "Caption", "code": "Code", "pre": "Code Block",
        "span": "Inline", "li": "List Item", "td": "Table Cell",
        "strong": "Strong", "em": "Emphasis",
    }
    families_seen = set()
    for t in raw.get("typography", []):
        fam = t.get("fontFamily", "").split(",")[0].strip().strip("'\"")
        if fam:
            families_seen.add(fam)
        role = tag_role.get(t.get("tag", ""), f"Custom ({t.get('classes', '')[:30]})")
        ds.typography.append(TypographyToken(
            role=role,
            font_family=fam,
            size=t.get("fontSize", ""),
            weight=t.get("fontWeight", ""),
            line_height=t.get("lineHeight", ""),
            letter_spacing=t.get("letterSpacing", ""),
        ))
    ds.font_families = sorted(families_seen)

    # Shadows
    for s in raw.get("shadows", []):
        level = _classify_shadow_level(s.get("value", ""))
        ds.shadows.append(ShadowToken(value=s["value"], level=level, use=s.get("tag", "")))

    # Radii
    for r in raw.get("radii", []):
        val = r.get("value", "")
        px = _parse_first_px(val)
        use = "pill" if px > 900 else "circle" if "50%" in val else "standard"
        ds.radii.append(RadiusToken(value=val, px=px, use=use))

    # Spacing
    for sp in raw.get("spacing", []):
        val = sp.get("value", "")
        ds.spacing_scale.append(SpacingToken(value=val, px=_parse_first_px(val), context=sp.get("prop", "")))
    ds.spacing_scale.sort(key=lambda s: s.px)

    # Components
    for comp in raw.get("components", []):
        ds.components.append(ComponentToken(
            kind=comp.get("kind", ""),
            variant=comp.get("variant", ""),
            properties={k: v for k, v in comp.items() if k not in ("kind", "variant") and v},
        ))

    ds.max_width = raw.get("meta", {}).get("maxWidth", "")

    # Generate qualitative sections
    from .extract_html import (
        _infer_characteristics, _infer_theme, _infer_guidelines,
        _build_quick_colors, _build_prompts,
    )
    ds.key_characteristics = _infer_characteristics(ds)
    ds.theme_description = _infer_theme(ds)
    ds.dos, ds.donts = _infer_guidelines(ds)
    ds.quick_colors = _build_quick_colors(ds)
    ds.example_prompts = _build_prompts(ds)

    return ds


def _rgba_str_to_hex(val: str) -> str:
    """Convert 'rgb(r, g, b)' or 'rgba(r, g, b, a)' to hex."""
    import re
    m = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", val)
    if m:
        r, g, b = int(float(m.group(1))), int(float(m.group(2))), int(float(m.group(3)))
        return f"#{r:02x}{g:02x}{b:02x}"
    if val.startswith("#"):
        return val.lower()
    return ""


def _dedup_colors(colors: list[ColorToken]) -> list[ColorToken]:
    """Remove near-duplicate colors."""
    result = []
    seen_hexes = set()
    for c in colors:
        if c.hex not in seen_hexes:
            seen_hexes.add(c.hex)
            result.append(c)
    return result


def _name_from_hex(hex_val: str) -> str:
    try:
        r, g, b = int(hex_val[1:3], 16), int(hex_val[3:5], 16), int(hex_val[5:7], 16)
    except (ValueError, IndexError):
        return "Unknown"
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if max(r, g, b) - min(r, g, b) < 15:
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
    return "Accent"


def _classify_shadow_level(val: str) -> str:
    parts = val.split(",")
    if len(parts) >= 3: return "elevated"
    if "inset" in val: return "inset"
    if "0px 0px 0px" in val: return "ring/border"
    import re
    nums = re.findall(r"(\d+)px", val)
    if nums:
        mx = max(int(n) for n in nums)
        if mx <= 2: return "subtle"
        if mx <= 8: return "card"
        return "elevated"
    return "unknown"


def _parse_first_px(val: str) -> float:
    import re
    m = re.search(r"([\d.]+)px", val)
    return float(m.group(1)) if m else 0
