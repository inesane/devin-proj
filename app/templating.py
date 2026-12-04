from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def dt(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "—"


def label(value: str) -> str:
    return value.replace("_", " ").capitalize() if value else ""


def age(value: datetime) -> str:
    hours = int((datetime.utcnow() - value).total_seconds() // 3600)
    return f"{hours // 24}d {hours % 24}h" if hours >= 24 else f"{hours}h"


STATUS_COLORS = {
    "pending": "#6366f1", "pending_review": "#6366f1",
    "in_review": "#f59e0b", "pending_approval": "#f59e0b",
    "needs_info": "#ec4899", "approved": "#22c55e", "rejected": "#ef4444",
}
PALETTE = ["#6366f1", "#f59e0b", "#22c55e", "#ec4899", "#06b6d4", "#ef4444", "#8b5cf6", "#84cc16"]


def pie(segments: list[dict]) -> dict:
    """Turn [{label, count, color, href?}] into SVG donut slices (circle circumference = 100)."""
    total = sum(s["count"] for s in segments)
    start, slices = 0.0, []
    for seg in segments:
        pct = 100 * seg["count"] / total if total else 0
        slices.append({**seg, "pct": pct, "offset": 25 - start})
        start += pct
    return {"total": total, "slices": slices}


templates.env.filters.update(money=money, dt=dt, label=label, age=age)
