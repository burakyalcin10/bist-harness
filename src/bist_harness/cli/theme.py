"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The terminal palette. Colours are the web UI's own (``ui/static/app.css``): navy and gold for
the brand, the header LED green and red for status, the slate grey for secondary text and
the model warning's yellow. One accent (gold); everything else stays the terminal's own
foreground. ``theme_for(False)`` maps every style to plain text for ``--no-color``.
"""

from __future__ import annotations

from rich.theme import Theme

# exact values from app.css (:root custom properties and the header LEDs)
NAVY = "#14213D"  # --navy
GOLD = "#C89B3C"  # --gold
IVORY = "#F7F5F2"  # --ivory
GREEN = "#5FBF8A"  # .led (model reachable)
RED = "#E07A7A"  # .led.bad
SLATE = "#8D98AA"  # .led.unknown
WARN = "#F2C14E"  # .modelwarn

STYLES: dict[str, str] = {
    "brand": f"bold {GOLD}",
    "accent": GOLD,
    "heading": "bold",
    "ok": GREEN,
    "bad": RED,
    "warn": f"bold {NAVY} on {WARN}",  # the web page's model warning: navy on yellow
    "muted": SLATE,
    "muted.bold": f"bold {SLATE}",
    "border": SLATE,
    "evidence": f"bold {GOLD} on {NAVY}",  # gold badge on the navy band
    "evidence.observed": f"{SLATE} on {NAVY}",  # observed (not committed) evidence
    "evidence.unknown": f"{RED} on {NAVY}",  # a label that is not in the evidence list
    "logo": GOLD,
    "key": SLATE,
    "table.header": f"bold {SLATE}",
}

THEME = Theme(STYLES)
PLAIN_THEME = Theme({name: "none" for name in STYLES})


def theme_for(color: bool) -> Theme:
    """The colour theme, or the plain one for ``--no-color``."""
    return THEME if color else PLAIN_THEME
