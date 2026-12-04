from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import current_user, require_role
from ..db import get_db
from ..models import KycCase, User
from ..templating import templates

router = APIRouter(prefix="/kyc")

OPEN = ["pending", "in_review", "needs_info"]
TABS = {"open": OPEN, "pending": ["pending"], "in_review": ["in_review"], "needs_info": ["needs_info"],
        "approved": ["approved"], "rejected": ["rejected"]}
DECISIONS = {"approve": "approved", "reject": "rejected", "needs_info": "needs_info"}


def _get(db: Session, case_id: int) -> KycCase:
    case = db.get(KycCase, case_id)
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@router.get("")
def queue(request: Request, tab: str = "open", user: User = Depends(current_user), db: Session = Depends(get_db)):
    statuses = TABS.get(tab, OPEN)
    cases = (db.query(KycCase).filter(KycCase.status.in_(statuses))
             .order_by(KycCase.risk_score.desc(), KycCase.created_at).all())
    counts = {t: db.query(KycCase).filter(KycCase.status.in_(s)).count() for t, s in TABS.items()}
    return templates.TemplateResponse(request, "kyc/list.html",
                                      {"user": user, "cases": cases, "tab": tab, "counts": counts})


@router.get("/{case_id}")
def detail(request: Request, case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "kyc/detail.html", {"user": user, "case": _get(db, case_id)})


@router.post("/{case_id}/claim")
def claim(case_id: int, user: User = Depends(require_role("reviewer")), db: Session = Depends(get_db)):
    case = _get(db, case_id)
    if case.status not in ("pending", "needs_info"):
        raise HTTPException(409, f"Cannot start review on a case that is {case.status}")
    case.status, case.assigned_to = "in_review", user.name
    db.commit()
    return RedirectResponse(f"/kyc/{case_id}", status_code=303)


@router.post("/{case_id}/decide")
def decide(case_id: int, decision: str = Form(...), notes: str = Form(""),
           user: User = Depends(require_role("reviewer")), db: Session = Depends(get_db)):
    case = _get(db, case_id)
    if decision not in DECISIONS:
        raise HTTPException(400, "Unknown decision")
    if case.status != "in_review" or case.assigned_to != user.name:
        raise HTTPException(409, "Only the assigned reviewer can decide a case that is in review")
    if decision != "approve" and not notes.strip():
        raise HTTPException(400, "Notes are required to reject or request info")
    case.status = case.last_decision = DECISIONS[decision]
    case.decision_notes, case.decided_by, case.decided_at = notes.strip() or None, user.name, datetime.utcnow()
    db.commit()
    return RedirectResponse(f"/kyc/{case_id}", status_code=303)
