"""Theme values a renderer may put into markup: only a strict hex colour or font stack gets through."""

import re

from gtm_studio.render.model import Theme

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_FONT = re.compile(r"^[A-Za-z0-9 ,'\-]+$")
_DEFAULT_COLORS = {
    "primary": "#333333",
    "accent": "#666666",
    "secondary": "#999999",
    "dark": "#222222",
    "text": "#000000",
    "text_muted": "#555555",
    "background": "#FFFFFF",
    "surface": "#EEEEEE",
    "border": "#CCCCCC",
    "warning": "#AA5500",
    "danger": "#880044",
}
_DEFAULT_FONTS = {"heading": "Arial, sans-serif", "body": "Arial, sans-serif", "mono": "Consolas, monospace"}


def color(theme: Theme, role: str) -> str:
    value = theme.colors.get(role, "")
    return value if _HEX.match(value) else _DEFAULT_COLORS.get(role, "#000000")


def font(theme: Theme, role: str) -> str:
    value = theme.fonts.get(role, "")
    return value if _FONT.match(value) else _DEFAULT_FONTS[role]
