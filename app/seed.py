import random
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .activity import log_activity
from .models import FeatureFlag, FlagAuditLog, KycCase, Refund, User

FIRST = ["Aarav", "Maya", "Liam", "Sofia", "Noah", "Zara", "Ethan", "Chloe", "Omar", "Isla",
         "Lucas", "Ana", "Kenji", "Fatima", "Mateo", "Hannah", "Ravi", "Grace", "Diego", "Leah"]
LAST = ["Patel", "Nguyen", "Smith", "Garcia", "Kim", "Okafor", "Müller", "Rossi", "Silva", "Chen",
        "Haddad", "Johnson", "Tanaka", "Singh", "Lopez", "Brown", "Ivanova", "Wilson", "Mensah", "Cohen"]
COUNTRIES = ["United States", "Canada", "United Kingdom", "Mexico", "Brazil", "Nigeria", "India", "Philippines"]
DOC_TYPES = ["Passport", "Driver's licence", "National ID"]
KYC_FLAGS = [
    ("Possible sanctions list name match", {"sanctions_hit": True}),
    ("Politically exposed person (PEP) match", {"pep_hit": True}),
    ("Low selfie-to-ID match", {"selfie_low": True}),
    ("ID document expired", {"expired": True}),
    ("Address / IP country mismatch", {}),
    ("Possible duplicate account", {}),
    ("Velocity: multiple signups from same device", {}),
]
MERCHANTS = ["Amazon", "Uber", "Netflix", "Spotify", "Airbnb", "DoorDash", "Apple", "Steam", "Walmart", "Delta Air Lines"]
REFUND_REASONS = [
    ("Duplicate charge", "I was charged twice for the same order."),
    ("Unauthorized transaction", "I don't recognise this transaction. My card may have been compromised."),
    ("Item not received", "The order never arrived and the merchant isn't responding."),
    ("Subscription cancelled", "I cancelled this subscription last month but was still charged."),
    ("Incorrect amount", "I was charged more than the price shown at checkout."),
]
FLAGS = [  # key, description, staging, prod
    ("instant_payouts", "Allow instant bank payouts for verified users", True, True),
    ("new_onboarding_flow", "Redesigned signup + KYC capture flow", True, False),
    ("card_freeze_v2", "New card freeze/unfreeze experience in the mobile app", True, True),
    ("referral_bonus_q4", "Show $20 referral bonus banner", True, True),
    ("crypto_wallet_beta", "Crypto wallet beta for internal testers", True, False),
    ("high_risk_country_block", "Block signups from high-risk jurisdictions", True, True),
    ("savings_goals", "Savings goals feature in the app", False, False),
]


def _name(rng: random.Random) -> tuple[str, str]:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    return f"{first} {last}", f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example.com"


def seed(db: Session) -> None:
    rng = random.Random(42)
    now = datetime.utcnow()

    db.add_all([
        User(username="priya", name="Priya Shah", email="priya@ainepay.example", role="reviewer"),
        User(username="marcus", name="Marcus Lee", email="marcus@ainepay.example", role="reviewer"),
        User(username="legoat", name="LeGoat James", email="legoat@ainepay.example", role="admin"),
    ])

    for i in range(24):
        name, email = _name(rng)
        reason, traits = rng.choice(KYC_FLAGS)
        expiry = now + timedelta(days=rng.randint(200, 2500))
        if traits.get("expired"):
            expiry = now - timedelta(days=rng.randint(10, 400))
        selfie = rng.randint(35, 62) if traits.get("selfie_low") else rng.randint(80, 99)
        risk = rng.randint(30, 65)
        if traits.get("sanctions_hit") or traits.get("pep_hit"):
            risk = rng.randint(70, 95)
        status = rng.choices(["pending", "in_review", "needs_info", "approved", "rejected"], [12, 3, 2, 4, 3])[0]
        case = KycCase(
            customer_name=name,
            customer_email=email,
            country=rng.choice(COUNTRIES),
            date_of_birth=f"{rng.randint(1960, 2005)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
            document_type=rng.choice(DOC_TYPES),
            document_number=f"•••• {rng.randint(1000, 9999)}",
            document_expiry=expiry.strftime("%Y-%m-%d"),
            selfie_match=selfie,
            sanctions_hit=bool(traits.get("sanctions_hit")),
            pep_hit=bool(traits.get("pep_hit")),
            risk_score=risk,
            flag_reason=reason,
            status=status,
            created_at=now - timedelta(hours=rng.randint(1, 120)),
        )
        if status in ("in_review", "needs_info", "approved", "rejected"):
            case.assigned_to = rng.choice(["Priya Shah", "Marcus Lee"])
        if status in ("needs_info", "approved", "rejected"):
            case.decided_by, case.last_decision = case.assigned_to, status
            case.decided_at = case.created_at + timedelta(hours=rng.randint(1, 10))
            case.decision_notes = {
                "needs_info": "Requested proof of address.",
                "approved": "False positive on screening; DOB and nationality do not match the listed entity.",
                "rejected": "Document appears altered; selfie does not match ID.",
            }[status]
        db.add(case)
        db.flush()
        log_activity(db, "kyc", case.id, "System", "Flagged for review", reason, case.created_at)
        if case.assigned_to:
            log_activity(db, "kyc", case.id, case.assigned_to, "Started review", None,
                         case.created_at + timedelta(minutes=30))
        if case.decided_by:
            action = {"needs_info": "Requested more info", "approved": "Approved", "rejected": "Rejected"}[status]
            log_activity(db, "kyc", case.id, case.decided_by, action, case.decision_notes, case.decided_at)

    for i in range(20):
        name, email = _name(rng)
        reason, message = rng.choice(REFUND_REASONS)
        status = rng.choices(["pending_review", "pending_approval", "approved", "rejected"], [8, 6, 4, 2])[0]
        created = now - timedelta(hours=rng.randint(1, 96))
        refund = Refund(
            customer_name=name,
            customer_email=email,
            account_age_days=rng.choice([3, 12, 45, 180, 400, 900]),
            prior_refunds_90d=rng.choices([0, 1, 2, 4], [6, 3, 2, 1])[0],
            transaction_id=f"txn_{rng.randint(10**9, 10**10 - 1)}",
            transaction_date=(created - timedelta(days=rng.randint(1, 20))).strftime("%Y-%m-%d"),
            merchant=rng.choice(MERCHANTS),
            payment_method=f"{rng.choice(['Visa', 'Mastercard'])} debit •••• {rng.randint(1000, 9999)}",
            amount_cents=rng.choice([999, 1599, 2450, 4999, 8900, 15000, 32000, 74999]),
            reason=reason,
            customer_message=message,
            status=status,
            created_at=created,
        )
        if status != "pending_review":
            refund.reviewed_by = rng.choice(["Priya Shah", "Marcus Lee"])
            refund.reviewed_at = created + timedelta(hours=2)
            refund.review_notes = "Checked transaction against ledger and claim details; customer in good standing. Recommend approve."
            if status == "rejected" and rng.random() < 0.5:
                refund.review_notes = "Customer has 4 refunds in 90 days and transaction matches device history. Reject."
        if status == "approved":
            refund.approved_by = "LeGoat James"
            refund.approved_at = created + timedelta(hours=5)
            refund.processor_refund_id = f"re_{rng.randint(10**11, 10**12):x}"
        if status == "rejected" and "Reject." not in (refund.review_notes or ""):
            refund.approved_by = "LeGoat James"
            refund.approved_at = created + timedelta(hours=5)
            refund.approval_notes = "Merchant already issued a credit."
        db.add(refund)
        db.flush()
        log_activity(db, "refund", refund.id, name, "Refund requested", message, created)
        if refund.reviewed_by:
            action = "Rejected request" if refund.review_notes.endswith("Reject.") else "Recommended approval"
            log_activity(db, "refund", refund.id, refund.reviewed_by, action, refund.review_notes, refund.reviewed_at)
        if refund.approved_by:
            action = "Final approval" if status == "approved" else "Final rejection"
            log_activity(db, "refund", refund.id, refund.approved_by, action, refund.approval_notes, refund.approved_at)
        if refund.processor_refund_id:
            log_activity(db, "refund", refund.id, "Payments", "Refund issued", refund.processor_refund_id,
                         refund.approved_at)

    for key, description, staging, prod in FLAGS:
        updated = now - timedelta(days=rng.randint(1, 30))
        db.add(FeatureFlag(key=key, description=description, staging_enabled=staging, prod_enabled=prod,
                           updated_by="LeGoat James", updated_at=updated))
        db.add(FlagAuditLog(flag_key=key, action="created", actor="LeGoat James", created_at=updated - timedelta(days=7)))
        if staging:
            db.add(FlagAuditLog(flag_key=key, action="enabled", environment="staging", actor="LeGoat James",
                                created_at=updated - timedelta(days=3)))
        if prod:
            db.add(FlagAuditLog(flag_key=key, action="enabled", environment="prod", actor="LeGoat James",
                                created_at=updated))

    db.commit()
