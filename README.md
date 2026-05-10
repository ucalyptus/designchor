# designchor

Extract **DESIGN.md** from HTML files, images, or live URLs — the design system document that AI agents read to generate pixel-perfect UI.

Follows the [Google Stitch / awesome-design-md](https://github.com/VoltAgent/awesome-design-md) format with 9 sections: Visual Theme, Color Palette, Typography, Components, Layout, Depth, Do's/Don'ts, Responsive, and Agent Prompt Guide.

## Install

```bash
pip install -e .
```

For browser-rendered URL extraction (recommended for JS-heavy sites):

```bash
pip install -e ".[browser]"
playwright install chromium
```

## Usage

### Extract from HTML

```bash
designchor extract page.html
designchor extract page.html -o my-design.md
designchor extract page.html --json  # intermediate JSON
```

### Extract from Image

Extracts dominant color palette + scaffolded DESIGN.md template:

```bash
designchor extract screenshot.png
designchor extract logo.jpg --colors 16
```

### Extract from URL

Uses Playwright (computed styles from real DOM) when available, falls back to static HTML parsing:

```bash
designchor from-url https://example.com
designchor from-url vercel.com -o vercel-design.md
designchor from-url https://stripe.com --timeout 60000
```

### Palette Only

Extract just the color palette from an image:

```bash
designchor palette screenshot.png -o colors.json
```

## Output Format

Every generated DESIGN.md follows the 9-section format:

| # | Section | What it captures |
|---|---------|-----------------|
| 1 | Visual Theme & Atmosphere | Mood, density, design philosophy |
| 2 | Color Palette & Roles | Semantic name + hex + role |
| 3 | Typography Rules | Font families, hierarchy table |
| 4 | Component Stylings | Buttons, cards, inputs, nav |
| 5 | Layout Principles | Spacing scale, grid, max-width |
| 6 | Depth & Elevation | Shadow system, border-radius scale |
| 7 | Do's and Don'ts | Design guardrails |
| 8 | Responsive Behavior | Breakpoints, touch targets |
| 9 | Agent Prompt Guide | Quick colors, example prompts |

## How it Works

- **HTML mode** (`extract`): Parses `<style>` blocks and inline styles with `tinycss2`. Extracts colors, typography, components, shadows, spacing, and breakpoints from CSS declarations. Infers roles from CSS property context and variable names.

- **Image mode** (`extract` with image): Uses Pillow median-cut quantization to extract dominant colors. Generates a scaffolded DESIGN.md with palette filled in and other sections templated for manual or AI completion.

- **URL mode** (`from-url`): Injects JavaScript into a Playwright browser to extract **computed styles** from the real rendered DOM. This captures the actual applied styles including CSS variables, cascade resolution, and JS-injected styles. Falls back to static HTML fetch if Playwright isn't installed.

## Confidence Levels

| Level | Meaning |
|-------|---------|
| `high` | Browser-rendered extraction with computed styles |
| `medium` | Static HTML/CSS parsing |
| `low` | Image palette extraction (scaffold) |

## License

MIT
