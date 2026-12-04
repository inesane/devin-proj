from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import current_user, require_role
from ..connectors.payments import issue_refund
from ..db import get_db
from ..models import Refund, User
from ..templating import templates

router = APIRouter(prefix="/refunds")

TABS = ["pending_review", "pending_approval", "approved", "rejected"]


def _get(db: Session, refund_id: int) -> Refund:
    refund = db.get(Refund, refund_id)
    if refund is None:
        raise HTTPException(404, "Refund not found")
    return refund


@router.get("")
def dashboard(request: Request, tab: str | None = None, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    if tab not in TABS:
        tab = "pending_approval" if user.role == "admin" else "pending_review"
    refunds = db.query(Refund).filter_by(status=tab).order_by(Refund.created_at).all()
    counts = {t: db.query(Refund).filter_by(status=t).count() for t in TABS}
    return templates.TemplateResponse(request, "refunds/list.html",
                                      {"user": user, "refunds": refunds, "tab": tab, "counts": counts})


@router.get("/{refund_id}")
def detail(request: Request, refund_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "refunds/detail.html", {"user": user, "r": _get(db, refund_id)})


@router.post("/{refund_id}/review")
def review(refund_id: int, recommendation: str = Form(...), notes: str = Form(""),
           user: User = Depends(require_role("reviewer")), db: Session = Depends(get_db)):
    refund = _get(db, refund_id)
    if refund.status != "pending_review":
        raise HTTPException(409, "Refund is not awaiting review")
    if recommendation not in ("approve", "reject"):
        raise HTTPException(400, "Unknown recommendation")
    if not notes.strip():
        raise HTTPException(400, "Analysis notes are required")
    refund.status = "pending_approval" if recommendation == "approve" else "rejected"
    refund.reviewed_by, refund.review_notes, refund.reviewed_at = user.name, notes.strip(), datetime.utcnow()
    db.commit()
    return RedirectResponse(f"/refunds/{refund_id}", status_code=303)


@router.post("/{refund_id}/approve")
def approve(refund_id: int, decision: str = Form(...), notes: str = Form(""),
            user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    refund = _get(db, refund_id)
    if refund.status != "pending_approval":
        raise HTTPException(409, "Refund is not awaiting final approval")
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "Unknown decision")
    if decision == "approve":
        refund.processor_refund_id = issue_refund(refund.transaction_id, refund.amount_cents)
        refund.status = "approved"
    else:
        refund.status = "rejected"
    refund.approved_by, refund.approval_notes, refund.approved_at = user.name, notes.strip() or None, datetime.utcnow()
    db.commit()
    return RedirectResponse(f"/refunds/{refund_id}", status_code=303)
