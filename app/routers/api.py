import os
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FeatureFlag
from .flags import ENVIRONMENTS

router = APIRouter(prefix="/api")

FLAGS_API_KEY = os.environ.get("FLAGS_API_KEY", "dev-flags-key")


def require_api_key(x_api_key: str = Header("")) -> None:
    if not secrets.compare_digest(x_api_key, FLAGS_API_KEY):
        raise HTTPException(401, "Invalid API key")


@router.get("/flags", dependencies=[Depends(require_api_key)])
def read_flags(env: str = "prod", db: Session = Depends(get_db)):
    """Flag values for services to evaluate at runtime."""
    if env not in ENVIRONMENTS:
        raise HTTPException(400, f"env must be one of {', '.join(ENVIRONMENTS)}")
    flags = db.query(FeatureFlag).order_by(FeatureFlag.key).all()
    return {"environment": env, "flags": {f.key: getattr(f, f"{env}_enabled") for f in flags}}
