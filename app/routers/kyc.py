from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..activity import log_activity, timeline
from ..auth import current_user, require_role
from ..db import get_db
from ..models import KycCase, User
from ..templating import STATUS_COLORS, pie, templates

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
def queue(request: Request, tab: str = "overview", q: str = "", user: User = Depends(current_user),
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

    tabs = ["overview"] + (["mine"] if user.role == "reviewer" else []) + list(TABS)
    if tab not in tabs:
        tab = "overview"
    if tab == "overview" and q.strip():
        tab = "open"
    counts = {t: scoped(t).count() for t in tabs if t != "overview"}
    sla_cutoff = datetime.utcnow() - timedelta(hours=SLA_HOURS)
    ctx = {"user": user, "tab": tab, "tabs": tabs, "counts": counts, "q": q,
           "sla_cutoff": sla_cutoff, "sla_hours": SLA_HOURS}
    if tab == "overview":
        ctx.update(_overview(db, user, counts, sla_cutoff))
    else:
        ctx["cases"] = scoped(tab).order_by(KycCase.risk_score.desc(), KycCase.created_at).all()
    return templates.TemplateResponse(request, "kyc/list.html", ctx)


def _overview(db: Session, user: User, counts: dict, sla_cutoff: datetime) -> dict:
    statuses = ["pending", "in_review", "needs_info", "approved", "rejected"]
    status_pie = pie([{"label": s.replace("_", " ").capitalize(), "count": counts[s],
                       "color": STATUS_COLORS[s], "href": f"/kyc?tab={s}"} for s in statuses])
    open_cases = db.query(KycCase).filter(KycCase.status.in_(OPEN)).all()
    bands = [("High (70+)", "#ef4444", lambda r: r >= 70), ("Medium (50-69)", "#f59e0b", lambda r: 50 <= r < 70),
             ("Low (<50)", "#22c55e", lambda r: r < 50)]
    risk_pie = pie([{"label": name, "color": color, "count": sum(1 for c in open_cases if test(c.risk_score))}
                    for name, color, test in bands])
    stats = [
        ("Open cases", counts["open"], None),
        ("Past SLA", sum(1 for c in open_cases if c.status != "needs_info" and c.created_at < sla_cutoff), "bad"),
        ("High risk open", risk_pie["slices"][0]["count"], None),
    ]
    if user.role == "reviewer":
        stats.append(("Assigned to me", counts["mine"], None))
    return {"status_pie": status_pie, "risk_pie": risk_pie, "stats": stats}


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
