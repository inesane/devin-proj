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


templates.env.filters.update(money=money, dt=dt, label=label, age=age)
