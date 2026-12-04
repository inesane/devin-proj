from app.db import SessionLocal
from app.models import FlagAuditLog, KycCase, Refund


def first(model, **filters):
    with SessionLocal() as db:
        return db.query(model).filter_by(**filters).order_by(model.id).first()


def test_unauthenticated_redirects_to_login(login):
    from fastapi.testclient import TestClient
    from app.main import app

    r = TestClient(app).get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_dashboard_shows_apps_by_role(login):
    reviewer = login("priya").get("/").text
    assert 'href="/kyc"' in reviewer and 'href="/refunds"' in reviewer and 'href="/flags"' not in reviewer
    admin = login("dana").get("/").text
    assert 'href="/kyc"' in admin and 'href="/refunds"' in admin and 'href="/flags"' in admin


def test_reviewer_cannot_access_flags(login):
    c = login("priya")
    assert c.get("/flags").status_code == 403
    assert c.get("/flags/audit").status_code == 403
    assert c.post("/flags/1/toggle").status_code == 403


def test_kyc_end_to_end_by_reviewer(login):
    case = first(KycCase, status="pending")
    c = login("priya")
    assert c.post(f"/kyc/{case.id}/claim").status_code == 200
    assert c.post(f"/kyc/{case.id}/decide", data={"decision": "reject"}).status_code == 400  # notes required
    assert c.post(f"/kyc/{case.id}/decide", data={"decision": "approve"}).status_code == 200
    updated = first(KycCase, id=case.id)
    assert updated.status == "approved" and updated.decided_by == "Priya Shah"


def test_kyc_only_assignee_can_decide(login):
    case = first(KycCase, status="pending")
    login("priya").post(f"/kyc/{case.id}/claim")
    r = login("marcus").post(f"/kyc/{case.id}/decide", data={"decision": "approve"})
    assert r.status_code == 409


def test_admin_can_view_but_not_act_on_kyc(login):
    case = first(KycCase, status="pending")
    c = login("dana")
    assert c.get(f"/kyc/{case.id}").status_code == 200
    assert c.post(f"/kyc/{case.id}/claim").status_code == 403


def test_refund_requires_reviewer_then_admin(login):
    refund = first(Refund, status="pending_review")
    reviewer, admin = login("marcus"), login("dana")

    assert admin.post(f"/refunds/{refund.id}/review", data={"recommendation": "approve", "notes": "x"}).status_code == 403
    assert admin.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 409

    reviewer.post(f"/refunds/{refund.id}/review", data={"recommendation": "approve", "notes": "Duplicate confirmed"})
    assert first(Refund, id=refund.id).status == "pending_approval"
    assert reviewer.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 403

    admin.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"})
    done = first(Refund, id=refund.id)
    assert done.status == "approved" and done.approved_by == "Dana Okafor"
    assert done.processor_refund_id.startswith("re_")


def test_reviewer_rejection_closes_refund(login):
    refund = first(Refund, status="pending_review")
    login("priya").post(f"/refunds/{refund.id}/review", data={"recommendation": "reject", "notes": "Fraud pattern"})
    assert first(Refund, id=refund.id).status == "rejected"
    assert login("dana").post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 409


def test_flag_toggle_and_create_are_audited(login):
    c = login("dana")
    with SessionLocal() as db:
        before = db.query(FlagAuditLog).count()
    c.post("/flags/1/toggle")
    c.post("/flags", data={"key": "new_card_design", "description": "Test"})
    with SessionLocal() as db:
        entries = db.query(FlagAuditLog).order_by(FlagAuditLog.id.desc()).limit(2).all()
        assert db.query(FlagAuditLog).count() == before + 2
    assert [e.action for e in entries] == ["created", entries[1].action]
    assert entries[1].action in ("enabled", "disabled") and all(e.actor == "Dana Okafor" for e in entries)
    assert "new_card_design" in c.get("/flags/audit").text
