"""Mock payment-processor connector. Swap for the real Stripe/Adyen SDK call in production."""
import secrets


def issue_refund(transaction_id: str, amount_cents: int) -> str:
    return f"re_{secrets.token_hex(8)}"
