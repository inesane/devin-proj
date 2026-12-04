APPS = [
    {
        "slug": "kyc",
        "name": "KYC Review Queue",
        "description": "Review flagged signups: ID document, selfie match, sanctions/PEP screening.",
        "url": "/kyc",
        "roles": {"reviewer", "admin"},
    },
    {
        "slug": "refunds",
        "name": "Refunds Dashboard",
        "description": "Reviewer analyses refund requests; admin gives final approval and issues the refund.",
        "url": "/refunds",
        "roles": {"reviewer", "admin"},
    },
    {
        "slug": "flags",
        "name": "Feature Flag Admin",
        "description": "Toggle product feature flags, with a full audit log of changes.",
        "url": "/flags",
        "roles": {"admin"},
    },
]
