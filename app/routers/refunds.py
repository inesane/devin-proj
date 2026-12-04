from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..activity import log_activity, timeline
from ..auth import current_user, require_role
from ..connectors.payments import issue_refund
from ..db import get_db
from ..models import Refund, User
from ..templating import PALETTE, STATUS_COLORS, money, pie, templates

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
    if tab not in ["overview"] + TABS:
        tab = "overview"
    counts = {t: db.query(Refund).filter_by(status=t).count() for t in TABS}
    ctx = {"user": user, "tab": tab, "counts": counts}
    if tab == "overview":
        ctx.update(_overview(db, counts))
    else:
        ctx["refunds"] = db.query(Refund).filter_by(status=tab).order_by(Refund.created_at).all()
    return templates.TemplateResponse(request, "refunds/list.html", ctx)


def _overview(db: Session, counts: dict) -> dict:
    refunds = db.query(Refund).all()
    status_pie = pie([{"label": t.replace("_", " ").capitalize(), "count": counts[t],
                       "color": STATUS_COLORS[t], "href": f"/refunds?tab={t}"} for t in TABS])
    reasons: dict[str, int] = {}
    for r in refunds:
        reasons[r.reason] = reasons.get(r.reason, 0) + 1
    ranked = sorted(reasons.items(), key=lambda kv: -kv[1])
    reason_pie = pie([{"label": reason, "count": n, "color": PALETTE[i % len(PALETTE)]}
                      for i, (reason, n) in enumerate(ranked)])
    in_flight = sum(r.amount_cents for r in refunds if r.status in ("pending_review", "pending_approval"))
    refunded = sum(r.amount_cents for r in refunds if r.status == "approved")
    stats = [
        ("Awaiting review", counts["pending_review"], None),
        ("Awaiting admin approval", counts["pending_approval"], None),
        ("Value in flight", money(in_flight), None),
        ("Refunded", money(refunded), None),
    ]
    return {"status_pie": status_pie, "reason_pie": reason_pie, "stats": stats}


@router.get("/{refund_id}")
def detail(request: Request, refund_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "refunds/detail.html", {
        "user": user, "r": _get(db, refund_id), "activity": timeline(db, "refund", refund_id),
        "comment_url": f"/refunds/{refund_id}/comment",
    })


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
    action = "Recommended approval" if recommendation == "approve" else "Rejected request"
    log_activity(db, "refund", refund_id, user.name, action, notes.strip())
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
        log_activity(db, "refund", refund_id, user.name, "Final approval", notes.strip())
        log_activity(db, "refund", refund_id, "Payments", "Refund issued", refund.processor_refund_id)
    else:
        refund.status = "rejected"
        log_activity(db, "refund", refund_id, user.name, "Final rejection", notes.strip())
    refund.approved_by, refund.approval_notes, refund.approved_at = user.name, notes.strip() or None, datetime.utcnow()
    db.commit()
    return RedirectResponse(f"/refunds/{refund_id}", status_code=303)


@router.post("/{refund_id}/comment")
def comment(refund_id: int, body: str = Form(...), user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    _get(db, refund_id)
    if not body.strip():
        raise HTTPException(400, "Comment cannot be empty")
    log_activity(db, "refund", refund_id, user.name, "Commented", body.strip())
    db.commit()
    return RedirectResponse(f"/refunds/{refund_id}#activity", status_code=303)
