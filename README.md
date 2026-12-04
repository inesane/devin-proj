# AinePay Internal Tools — Devin-built Power Apps replacement (prototype)

A proof of concept showing how a fintech engineering team can use **Devin** to build its internal tools as a regular codebase instead of in Microsoft Power Apps. One portal with mock SSO and role-based access hosts the three apps the client runs in Power Apps today:

| App | Who | What it does |
| --- | --- | --- |
| **KYC Review Queue** | Reviewer (admin read-only) | Opens on an Overview tab (cases by status and open cases by risk as pie charts, plus open / past-SLA / high-risk counts). Queue of flagged signups sorted by risk score, with a "My cases" tab, name/email search, and cases past a 24h SLA highlighted. Each case shows ID document, expiry, selfie match, sanctions/PEP screening. Reviewer claims a case, then approves, rejects, or requests more info (notes required for reject / more info). Only the assigned reviewer can decide. |
| **Refunds Dashboard** | Reviewer → Admin | Opens on an Overview tab (requests by status and by reason as pie charts, plus value in flight and total refunded). Two-stage approval. Reviewer does the initial analysis (transaction, customer risk signals like account age and refunds in the last 90 days) and either rejects (closes the request) or recommends approval. Admin gives final approval, which issues the refund through a mock payment-processor connector. |
| **Feature Flag Admin** | Admin only | Toggle flags on/off separately for staging and prod (prod changes ask for confirmation) and create new flags. Every change is written to an audit log (who, what, which environment, when). Services read flag values from a JSON API. |

KYC cases and refunds each have an **activity timeline** (system events, decisions with notes, comments) so anyone can see the full history of a record, and reviewers/admins can leave comments.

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
git clone https://github.com/inesane/devin-proj.git
cd devin-proj
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

1. Open http://localhost:8000. You'll land on the mock SSO page.
2. Sign in as **Priya Shah** (reviewer) to work the KYC queue and do first-pass refund reviews.
3. Sign out and sign in as **LeGoat James** (admin) to give final refund approval and manage feature flags.

A SQLite database is created at `data/app.db` and seeded with synthetic customers, KYC cases, refunds and flags on first start. Delete `data/` to reset (also required after pulling changes that alter the schema — there are no migrations).

Configuration (optional env vars):

- `DATABASE_URL` — SQLAlchemy URL, default `sqlite:///./data/app.db`
- `SESSION_SECRET` — cookie signing secret (set this anywhere other than a laptop)
- `FLAGS_API_KEY` — key services send to the flag read API, default `dev-flags-key`

Flag read API:

```bash
curl -H "X-API-Key: dev-flags-key" "http://localhost:8000/api/flags?env=prod"
# {"environment": "prod", "flags": {"card_freeze_v2": true, "crypto_wallet_beta": false, ...}}
```

## Tests

```bash
pytest
```

Covers the role boundaries (reviewer blocked from flags, admin can't act on KYC, reviewer can't give final refund approval), the KYC and refund state machines, overview charts, timelines/comments, KYC search and My cases, per-environment flag toggles, audit logging and the flag API.

## Stack and layout

FastAPI + SQLAlchemy + SQLite, server-rendered Jinja templates, no JS build step.

```
app/
  main.py              app setup, session middleware, error handlers
  auth.py              current_user / require_role dependencies
  apps.py              app registry shown on the dashboard (name, url, allowed roles)
  models.py            User, KycCase, Refund, Activity, FeatureFlag, FlagAuditLog
  activity.py          per-record timeline helpers (KYC cases, refunds)
  seed.py              synthetic B2C fintech data
  connectors/payments.py   mock payment-processor refund call
  routers/             auth, home, kyc, refunds, flags, api (flag read API)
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
- **Audit:** flag changes have an audit log and KYC/refund records have activity timelines, but they're separate tables and not tamper-evident. A compliance-grade system would use one append-only audit log across all apps.
- **Flags:** on/off per environment only — no percentage rollouts or user targeting, and services poll the API rather than using a cached SDK.
- **Ops:** hosting (e.g. ECS), logging/monitoring (CloudWatch), backups, CI.
