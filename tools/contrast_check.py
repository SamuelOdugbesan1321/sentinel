"""Measure WCAG 2.x contrast ratios for the colour tokens in frontend/src/App.css.

Method: relative luminance per WCAG 2.1 (sRGB), ratio = (L1 + 0.05) / (L2 + 0.05).
Limits: reads hex colours from the CSS source (not rendered pixels), ignores alpha,
gradients and images, and only checks the pairs listed in PAIRS or given with --pair.
"""
import argparse
import datetime
import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "App.css"

# (label, foreground, background, minimum ratio). A spec is a token (--name), a hex
# colour, or rule:<selector>:<property> to read a value from a CSS rule.
PAIRS = [
    ("Body text on page background", "--text", "--bg", 4.5),
    ("Body text on panel", "--text", "--panel", 4.5),
    ("Muted text on page background", "--muted", "--bg", 4.5),
    ("Muted text on panel", "--muted", "--panel", 4.5),
    ("Link/accent text on panel", "--accent", "--panel", 4.5),
    ("Link/accent text on page background", "--accent", "--bg", 4.5),
    ("Stable badge (ok on okbg)", "--ok", "--okbg", 4.5),
    ("Moderate/Warning badge (warn on warnbg)", "--warn", "--warnbg", 4.5),
    ("Significant/Critical badge (bad on badbg)", "--bad", "--badbg", 4.5),
    ("Info badge (info on infobg)", "--info", "--infobg", 4.5),
    ("Header title text on header", "rule:.topbar:color", "rule:.topbar:background", 4.5),
    ("Accent/focus colour on panel (non-text)", "--accent", "--panel", 3.0),
    ("Accent/focus colour on page background (non-text)", "--accent", "--bg", 3.0),
    ("Header focus ring on header", "--hdr-focus", "rule:.topbar:background", 3.0),
    ("Header focus ring on header field", "--hdr-focus", "--hdr-field", 3.0),
    ("Control border (input, select, textarea) on panel", "--control-line", "--panel", 3.0),
    ("Control border on page background", "--control-line", "--bg", 3.0),
    ("Primary button text on button background", "#ffffff", "rule:button[type=submit]:background", 4.5),
    ("Card/table border (--line) on panel - decorative, informational only", "--line", "--panel", 0.0),
]


def hex_rgb(v):
    """Convert #rgb or #rrggbb text to an (r, g, b) tuple, or None if it is not a hex colour."""
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v.strip())
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum(rgb):
    """Relative luminance of an RGB colour (WCAG formula)."""
    def ch(c):
        """Linearise one 0-255 colour channel."""
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def ratio(a, b):
    """WCAG contrast ratio of two RGB colours."""
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def parse_css(text):
    """Read the CSS colour tokens, keeping the dark-mode media query separate."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    spans = []
    for m in re.finditer(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{", text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        spans.append((m.end(), i))
    light, dark = {}, {}
    for m in re.finditer(r"(--[a-z0-9-]+)\s*:\s*([^;}]+)", text):
        target = dark if any(a <= m.start() < b for a, b in spans) else light
        target[m.group(1)] = m.group(2).strip()
    return text, light, dark


def rule_prop(text, selector, prop):
    """Value of a property inside the CSS rule of a selector, or None."""
    found = None
    for m in re.finditer(re.escape(selector) + r"\s*\{([^}]*)\}", text):
        for p in re.finditer(r"(?<![a-z-])" + re.escape(prop) + r"\s*:\s*([^;]+)", m.group(1)):
            found = p.group(1).strip()
    return found


def value_rgb(tokens, v, depth=0):
    """Resolve a colour value (hex or var(...) reference) to RGB, following references up to a depth limit."""
    if v is None or depth > 6:
        return None
    v = v.strip()
    m = re.fullmatch(r"var\((--[a-z0-9-]+)(?:\s*,[^)]*)?\)", v)
    if m:
        return value_rgb(tokens, tokens.get(m.group(1)), depth + 1)
    if v.startswith("--"):
        return value_rgb(tokens, tokens.get(v), depth + 1)
    return hex_rgb(v)


def resolve(tokens, text, spec):
    """Resolve a colour spec (a token name or 'rule:selector:property') to RGB."""
    if spec.startswith("rule:"):
        _, sel, prop = spec.split(":", 2)
        v = rule_prop(text, sel, prop)
        if v is None and prop == "background":
            v = rule_prop(text, sel, "background-color")
        return value_rgb(tokens, v)
    return value_rgb(tokens, spec)


def main():
    """Command-line entry point: check each colour pair against its minimum contrast and print the results."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--css", default=str(CSS))
    ap.add_argument("--md", help="also write the results as a Markdown table")
    ap.add_argument("--pair", action="append", default=[],
                    help='extra pair "label|fg|bg|min" (fg/bg: hex, --token or rule:sel:prop)')
    args = ap.parse_args()

    text, light, dark = parse_css(Path(args.css).read_text(encoding="utf-8"))
    pairs = list(PAIRS)
    for p in args.pair:
        label, fg, bg, mn = p.split("|")
        pairs.append((label, fg, bg, float(mn)))

    rows, failed, missing = [], 0, 0
    for theme_name, tokens in (("light", light), ("dark", {**light, **dark})):
        for label, fg, bg, mn in pairs:
            a, b = resolve(tokens, text, fg), resolve(tokens, text, bg)
            if a is None or b is None:
                rows.append((theme_name, label, fg, bg, mn, None, "NOT FOUND"))
                missing += 1
                continue
            r = ratio(a, b)
            ok = r >= mn
            failed += 0 if ok else 1
            rows.append((theme_name, label, fg, bg, mn, r, "INFO" if mn == 0 else ("PASS" if ok else "FAIL")))

    for t in ("light", "dark"):
        print(f"\n== {t} theme ==")
        for theme_name, label, fg, bg, mn, r, res in rows:
            if theme_name != t:
                continue
            val = "  n/a" if r is None else f"{r:5.2f}"
            print(f"{res:9} {val}:1 (need {mn:.1f})  {label}")
    print(f"\n{len(rows)} checks, {failed} failed, {missing} not found")

    if args.md:
        out = [
            "# Contrast results (measured)",
            "",
            f"Generated by tools/contrast_check.py on {datetime.date.today().isoformat()} from frontend/src/App.css.",
            "WCAG 2.1 relative luminance on the CSS colour tokens; text needs 4.5:1, non-text needs 3:1.",
            "Not measured: rendered pixels, alpha, gradients, images, browser default colours.",
            "",
            "| Theme | Pair | Ratio | Needed | Result |",
            "|---|---|---|---|---|",
        ]
        for theme_name, label, fg, bg, mn, r, res in rows:
            val = "n/a" if r is None else f"{r:.2f}:1"
            out.append(f"| {theme_name} | {label} | {val} | {mn:.1f}:1 | {res} |")
        out += ["", f"{len(rows)} checks, {failed} failed, {missing} not found.", ""]
        Path(args.md).write_text("\n".join(out), encoding="utf-8")
        print(f"wrote {args.md}")


if __name__ == "__main__":
    main()