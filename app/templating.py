from pathlib import Path

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def dt(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "—"


def label(value: str) -> str:
    return value.replace("_", " ").capitalize() if value else ""


templates.env.filters.update(money=money, dt=dt, label=label)
