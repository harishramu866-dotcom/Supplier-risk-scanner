"""Colors for the dashboard. The one place the risk palette is defined.

Everything that shows a risk level (badges, metric cards, category cards, the donut chart)
reads from RISK_PALETTE, and .streamlit/config.toml repeats the same four solid colors for
Streamlit's own widgets (a test keeps the two in step).

Unknown is never a flat color: it is always hatched or dashed as well, so it cannot be
mistaken for Low even when the colors are hard to tell apart.
"""

RISK_LEVELS = ("High", "Medium", "Low", "Unknown")

RISK_PALETTE = {
    "High": {"solid": "#dc2626", "soft": "#fee2e2", "text": "#991b1b"},
    "Medium": {"solid": "#f59e0b", "soft": "#fef3c7", "text": "#92400e"},
    "Low": {"solid": "#16a34a", "soft": "#dcfce7", "text": "#166534"},
    "Unknown": {"solid": "#6b7280", "soft": "#e5e7eb", "text": "#374151"},
}

# A category's status borrows the risk colors: Flagged reads as High, Clear as Low.
STATUS_TO_RISK = {"Clear": "Low", "Flagged": "High", "Unknown": "Unknown"}

HATCH = "repeating-linear-gradient(135deg,#d1d5db 0,#d1d5db 3px,#f3f4f6 3px,#f3f4f6 7px)"

# The page accent (also primaryColor in .streamlit/config.toml). Deliberately not red,
# so a button never looks like a High-risk warning.
ACCENT = "#4f46e5"


def risk_level(level: str) -> str:
    """The level if it is one we know, otherwise Unknown."""
    return level if level in RISK_PALETTE else "Unknown"


def risk_fill(level: str) -> str:
    """CSS background for a badge or pill: flat soft color, or the hatch for Unknown."""
    level = risk_level(level)
    return HATCH if level == "Unknown" else RISK_PALETTE[level]["soft"]


def risk_border(level: str, width: int = 1) -> str:
    """CSS border: solid in the level's color, dashed for Unknown."""
    level = risk_level(level)
    line = "dashed" if level == "Unknown" else "solid"
    return f"{width}px {line} {RISK_PALETTE[level]['solid']}"


def risk_text(level: str) -> str:
    return RISK_PALETTE[risk_level(level)]["text"]


def risk_solid(level: str) -> str:
    return RISK_PALETTE[risk_level(level)]["solid"]
