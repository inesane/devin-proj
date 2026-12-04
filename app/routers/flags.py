import re
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import require_role
from ..db import get_db
from ..models import FeatureFlag, FlagAuditLog, User
from ..templating import templates

router = APIRouter(prefix="/flags")
admin_only = require_role("admin")
ENVIRONMENTS = ("staging", "prod")


@router.get("")
def flags(request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    items = db.query(FeatureFlag).order_by(FeatureFlag.key).all()
    return templates.TemplateResponse(request, "flags/list.html",
                                      {"user": user, "flags": items, "environments": ENVIRONMENTS})


@router.get("/audit")
def audit(request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    entries = db.query(FlagAuditLog).order_by(FlagAuditLog.created_at.desc(), FlagAuditLog.id.desc()).all()
    return templates.TemplateResponse(request, "flags/audit.html", {"user": user, "entries": entries})


@router.post("")
def create(key: str = Form(...), description: str = Form(""),
           user: User = Depends(admin_only), db: Session = Depends(get_db)):
    key = key.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,100}", key):
        raise HTTPException(400, "Flag key must be 3-100 chars of a-z, 0-9, _")
    if db.query(FeatureFlag).filter_by(key=key).first():
        raise HTTPException(409, "Flag already exists")
    db.add(FeatureFlag(key=key, description=description.strip(), updated_by=user.name))
    db.add(FlagAuditLog(flag_key=key, action="created", actor=user.name))
    db.commit()
    return RedirectResponse("/flags", status_code=303)


@router.post("/{flag_id}/toggle")
def toggle(flag_id: int, environment: str = Form(...), user: User = Depends(admin_only),
           db: Session = Depends(get_db)):
    if environment not in ENVIRONMENTS:
        raise HTTPException(400, "Unknown environment")
    flag = db.get(FeatureFlag, flag_id)
    if flag is None:
        raise HTTPException(404, "Flag not found")
    attr = f"{environment}_enabled"
    setattr(flag, attr, not getattr(flag, attr))
    flag.updated_by, flag.updated_at = user.name, datetime.utcnow()
    db.add(FlagAuditLog(flag_key=flag.key, environment=environment, actor=user.name,
                        action="enabled" if getattr(flag, attr) else "disabled"))
    db.commit()
    return RedirectResponse("/flags", status_code=303)
