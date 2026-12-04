from datetime import datetime

from sqlalchemy.orm import Session

from .models import Activity


def log_activity(db: Session, entity_type: str, entity_id: int, actor: str, action: str,
                 detail: str | None = None, at: datetime | None = None) -> None:
    db.add(Activity(entity_type=entity_type, entity_id=entity_id, actor=actor, action=action,
                    detail=detail or None, created_at=at or datetime.utcnow()))


def timeline(db: Session, entity_type: str, entity_id: int) -> list[Activity]:
    return (db.query(Activity).filter_by(entity_type=entity_type, entity_id=entity_id)
            .order_by(Activity.created_at, Activity.id).all())
