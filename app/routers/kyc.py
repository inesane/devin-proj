from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..activity import log_activity, timeline
from ..auth import current_user, require_role
from ..db import get_db
from ..models import KycCase, User
from ..templating import templates

router = APIRouter(prefix="/kyc")

SLA_HOURS = 24
OPEN = ["pending", "in_review", "needs_info"]
TABS = {"open": OPEN, "pending": ["pending"], "in_review": ["in_review"], "needs_info": ["needs_info"],
        "approved": ["approved"], "rejected": ["rejected"]}
DECISIONS = {"approve": "approved", "reject": "rejected", "needs_info": "needs_info"}
DECISION_LABELS = {"approve": "Approved", "reject": "Rejected", "needs_info": "Requested more info"}


def _get(db: Session, case_id: int) -> KycCase:
    case = db.get(KycCase, case_id)
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@router.get("")
def queue(request: Request, tab: str = "open", q: str = "", user: User = Depends(current_user),
          db: Session = Depends(get_db)):
    def scoped(t: str):
        query = db.query(KycCase)
        if t == "mine":
            query = query.filter(KycCase.status.in_(OPEN), KycCase.assigned_to == user.name)
        else:
            query = query.filter(KycCase.status.in_(TABS[t]))
        if q.strip():
            like = f"%{q.strip().casefold()}%"
            query = query.filter(or_(func.casefold(KycCase.customer_name).like(like),
                                     func.casefold(KycCase.customer_email).like(like)))
        return query

    tabs = (["mine"] if user.role == "reviewer" else []) + list(TABS)
    if tab not in tabs:
        tab = "open"
    cases = scoped(tab).order_by(KycCase.risk_score.desc(), KycCase.created_at).all()
    counts = {t: scoped(t).count() for t in tabs}
    sla_cutoff = datetime.utcnow() - timedelta(hours=SLA_HOURS)
    return templates.TemplateResponse(request, "kyc/list.html", {
        "user": user, "cases": cases, "tab": tab, "tabs": tabs, "counts": counts, "q": q,
        "sla_cutoff": sla_cutoff, "sla_hours": SLA_HOURS,
    })


@router.get("/{case_id}")
def detail(request: Request, case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "kyc/detail.html", {
        "user": user, "case": _get(db, case_id), "activity": timeline(db, "kyc", case_id),
        "comment_url": f"/kyc/{case_id}/comment",
    })


@router.post("/{case_id}/claim")
def claim(case_id: int, user: User = Depends(require_role("reviewer")), db: Session = Depends(get_db)):
    case = _get(db, case_id)
    if case.status not in ("pending", "needs_info"):
        raise HTTPException(409, f"Cannot start review on a case that is {case.status}")
    action = "Resumed review" if case.status == "needs_info" else "Started review"
    case.status, case.assigned_to = "in_review", user.name
    log_activity(db, "kyc", case_id, user.name, action)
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
    log_activity(db, "kyc", case_id, user.name, DECISION_LABELS[decision], notes.strip())
    db.commit()
    return RedirectResponse(f"/kyc/{case_id}", status_code=303)


@router.post("/{case_id}/comment")
def comment(case_id: int, body: str = Form(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    _get(db, case_id)
    if not body.strip():
        raise HTTPException(400, "Comment cannot be empty")
    log_activity(db, "kyc", case_id, user.name, "Commented", body.strip())
    db.commit()
    return RedirectResponse(f"/kyc/{case_id}#activity", status_code=303)
