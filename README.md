# AinePay Internal Tools — Devin-built Power Apps replacement (prototype)

A proof of concept showing how a fintech engineering team can use **Devin** to build its internal tools as a regular codebase instead of in Microsoft Power Apps. One portal with mock SSO and role-based access hosts the three apps the client runs in Power Apps today:

| App | Who | What it does |
| --- | --- | --- |
| **KYC Review Queue** | Reviewer (admin read-only) | Queue of flagged signups sorted by risk score. Each case shows ID document, expiry, selfie match, sanctions/PEP screening. Reviewer claims a case, then approves, rejects, or requests more info (notes required for reject / more info). Only the assigned reviewer can decide. |
| **Refunds Dashboard** | Reviewer → Admin | Two-stage approval. Reviewer does the initial analysis (transaction, customer risk signals like account age and refunds in the last 90 days) and either rejects (closes the request) or recommends approval. Admin gives final approval, which issues the refund through a mock payment-processor connector. |
| **Feature Flag Admin** | Admin only | Toggle flags on/off and create new flags. Every change is written to an audit log (who, what, when) shown in the app. |

## Roles

| | KYC queue | Refunds | Feature flags |
| --- | --- | --- | --- |
| **Reviewer** | View + decide | View + initial review | No access |
| **Admin** | View | View + final approval | Full access + audit log |

Seeded users (pick one on the mock SSO page):

- Priya Shah — reviewer
- Marcus Lee — reviewer
- LeGoat James — admin

## Run it

Requires Python 3.10+.

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000. A SQLite database is created at `data/app.db` and seeded with synthetic customers, KYC cases, refunds and flags on first start. Delete `data/` to reset.

Configuration (optional env vars):

- `DATABASE_URL` — SQLAlchemy URL, default `sqlite:///./data/app.db`
- `SESSION_SECRET` — cookie signing secret (set this anywhere other than a laptop)

## Tests

```bash
pytest
```

Covers the role boundaries (reviewer blocked from flags, admin can't act on KYC, reviewer can't give final refund approval), the KYC and refund state machines, and flag audit logging.

## Stack and layout

FastAPI + SQLAlchemy + SQLite, server-rendered Jinja templates, no JS build step.

```
app/
  main.py              app setup, session middleware, error handlers
  auth.py              current_user / require_role dependencies
  apps.py              app registry shown on the dashboard (name, url, allowed roles)
  models.py            User, KycCase, Refund, FeatureFlag, FlagAuditLog
  seed.py              synthetic B2C fintech data
  connectors/payments.py   mock payment-processor refund call
  routers/             auth, home, kyc, refunds, flags
  templates/, static/
tests/
```

Adding a new internal tool = a model, a router, templates, and one entry in `app/apps.py`. That is the unit of work you hand to Devin.

## What's mocked / not production-ready

This is a prototype. Before real use:

- **SSO:** the login page is a user picker. Replace with OIDC against the company IdP (Okta / Entra ID / Google), mapping IdP groups to roles.
- **Database:** SQLite → Postgres (e.g. RDS), with migrations (Alembic).
- **Connectors:** `issue_refund` returns a fake id. Replace with the real Stripe/Adyen call, plus KYC vendor (Persona/Onfido/etc.) data instead of seeded cases.
- **Security hardening:** CSRF tokens on forms, HTTPS-only cookies, PII masking/field-level access, rate limiting.
- **Audit:** only flag changes have a dedicated audit log; KYC/refund decisions are recorded on the record itself. A compliance-grade system would use one append-only audit log across all apps.
- **Ops:** hosting (e.g. ECS), logging/monitoring (CloudWatch), backups, CI.
