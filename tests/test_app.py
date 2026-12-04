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
    admin = login("legoat").get("/").text
    assert 'href="/kyc"' in admin and 'href="/refunds"' in admin and 'href="/flags"' in admin


def test_reviewer_cannot_access_flags(login):
    c = login("priya")
    assert c.get("/flags").status_code == 403
    assert c.get("/flags/audit").status_code == 403
    assert c.post("/flags/1/toggle", data={"environment": "prod"}).status_code == 403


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
    c = login("legoat")
    assert c.get(f"/kyc/{case.id}").status_code == 200
    assert c.post(f"/kyc/{case.id}/claim").status_code == 403


def test_refund_requires_reviewer_then_admin(login):
    refund = first(Refund, status="pending_review")
    reviewer, admin = login("marcus"), login("legoat")

    assert admin.post(f"/refunds/{refund.id}/review", data={"recommendation": "approve", "notes": "x"}).status_code == 403
    assert admin.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 409

    reviewer.post(f"/refunds/{refund.id}/review", data={"recommendation": "approve", "notes": "Duplicate confirmed"})
    assert first(Refund, id=refund.id).status == "pending_approval"
    assert reviewer.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 403

    admin.post(f"/refunds/{refund.id}/approve", data={"decision": "approve"})
    done = first(Refund, id=refund.id)
    assert done.status == "approved" and done.approved_by == "LeGoat James"
    assert done.processor_refund_id.startswith("re_")


def test_reviewer_rejection_closes_refund(login):
    refund = first(Refund, status="pending_review")
    login("priya").post(f"/refunds/{refund.id}/review", data={"recommendation": "reject", "notes": "Fraud pattern"})
    assert first(Refund, id=refund.id).status == "rejected"
    assert login("legoat").post(f"/refunds/{refund.id}/approve", data={"decision": "approve"}).status_code == 409


def test_flag_toggle_per_environment_and_create_are_audited(login):
    from app.models import FeatureFlag

    c = login("legoat")
    before = first(FeatureFlag, id=1)
    c.post("/flags/1/toggle", data={"environment": "staging"})
    c.post("/flags", data={"key": "new_card_design", "description": "Test"})
    after = first(FeatureFlag, id=1)
    assert after.staging_enabled != before.staging_enabled and after.prod_enabled == before.prod_enabled
    with SessionLocal() as db:
        toggled, created = db.query(FlagAuditLog).order_by(FlagAuditLog.id.desc()).limit(2).all()[::-1]
    assert toggled.environment == "staging" and toggled.actor == "LeGoat James"
    assert created.action == "created" and created.flag_key == "new_card_design"
    assert "new_card_design" in c.get("/flags/audit").text


def test_flags_read_api(login):
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    assert client.get("/api/flags").status_code == 401
    r = client.get("/api/flags?env=staging", headers={"X-API-Key": "dev-flags-key"})
    assert r.status_code == 200 and r.json()["flags"]["new_onboarding_flow"] is True
    r = client.get("/api/flags?env=prod", headers={"X-API-Key": "dev-flags-key"})
    assert r.json()["flags"]["new_onboarding_flow"] is False
    login("legoat").post("/flags/2/toggle", data={"environment": "prod"})  # flags ordered by insert: id 2 = new_onboarding_flow
    r = client.get("/api/flags?env=prod", headers={"X-API-Key": "dev-flags-key"})
    assert r.json()["flags"]["new_onboarding_flow"] is True


def test_case_timeline_and_comments(login):
    case = first(KycCase, status="pending")
    c = login("priya")
    c.post(f"/kyc/{case.id}/claim")
    c.post(f"/kyc/{case.id}/comment", data={"body": "Checking DOB against OFAC entry"})
    page = c.get(f"/kyc/{case.id}").text
    assert "Flagged for review" in page and "Started review" in page and "Checking DOB against OFAC entry" in page

    refund = first(Refund, status="pending_review")
    c.post(f"/refunds/{refund.id}/review", data={"recommendation": "approve", "notes": "Duplicate confirmed"})
    login("legoat").post(f"/refunds/{refund.id}/approve", data={"decision": "approve"})
    page = c.get(f"/refunds/{refund.id}").text
    assert "Recommended approval" in page and "Final approval" in page and "Refund issued" in page


def test_kyc_my_cases_and_search(login):
    case = first(KycCase, status="pending")
    c = login("marcus")
    c.post(f"/kyc/{case.id}/claim")
    mine = c.get("/kyc?tab=mine").text
    assert f"KYC-{case.id}<" in mine
    assert "Priya Shah" not in mine
    found = c.get("/kyc", params={"tab": "open", "q": case.customer_email}).text
    assert f"KYC-{case.id}<" in found
    assert "My cases" not in login("legoat").get("/kyc").text


def test_kyc_resume_keeps_last_decision(login):
    case = first(KycCase, status="pending")
    c = login("priya")
    c.post(f"/kyc/{case.id}/claim")
    c.post(f"/kyc/{case.id}/decide", data={"decision": "needs_info", "notes": "Need proof of address"})
    c.post(f"/kyc/{case.id}/claim")
    updated = first(KycCase, id=case.id)
    assert updated.status == "in_review" and updated.last_decision == "needs_info"
    assert "Needs info by Priya Shah" in c.get(f"/kyc/{case.id}").text


def test_kyc_search_is_unicode_case_insensitive(login):
    with SessionLocal() as db:
        case = db.query(KycCase).filter(KycCase.customer_name.like("%ü%")).first()
    assert case is not None
    page = login("priya").get("/kyc", params={"tab": case.status, "q": case.customer_name.upper()}).text
    assert f"KYC-{case.id}<" in page


def test_overview_is_default_with_charts(login):
    from app.models import Refund as R

    c = login("priya")
    kyc = c.get("/kyc").text
    assert "Cases by status" in kyc and "Open cases by risk" in kyc and "Assigned to me" in kyc
    with SessionLocal() as db:
        pending = db.query(KycCase).filter_by(status="pending").count()
        awaiting = db.query(R).filter_by(status="pending_approval").count()
    assert f"Pending</a>\n        <span class=\"muted\">{pending} ·" in kyc
    refunds = login("legoat").get("/refunds").text
    assert "Requests by status" in refunds and "Requests by reason" in refunds
    assert f"Pending approval</a>\n        <span class=\"muted\">{awaiting} ·" in refunds
    assert "<table>" in c.get("/refunds?tab=pending_review").text
    assert "KYC-" in c.get("/kyc", params={"q": "a"}).text  # searching from overview shows results
