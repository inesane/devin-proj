from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..apps import APPS
from ..auth import current_user
from ..db import get_db
from ..models import KycCase, Refund, User
from ..templating import templates

router = APIRouter()


@router.get("/")
def home(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = {
        "kyc": db.query(KycCase).filter(KycCase.status.in_(["pending", "in_review", "needs_info"])).count(),
        "refunds": db.query(Refund).filter_by(
            status="pending_approval" if user.role == "admin" else "pending_review"
        ).count(),
    }
    apps = [{**a, "allowed": user.role in a["roles"], "count": counts.get(a["slug"])} for a in APPS]
    return templates.TemplateResponse(request, "home.html", {"user": user, "apps": apps})
