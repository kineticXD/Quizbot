"""
Advance Quiz Bot — Open Source Project
This project was originally developed by Gagan (github.com/devgaganin).
Reference: https://t.me/advance_quiz_bot
The codebase has been reviewed and verified with the assistance of Claude AI.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from typing import Optional

from quizbot.shared import config
from quizbot.shared.utils.http import request_json

logger = logging.getLogger(__name__)

RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


def _auth_header() -> dict[str, str]:
    raw = f"{config.RAZORPAY_KEY_ID}:{config.RAZORPAY_KEY_SECRET}".encode()
    token = base64.b64encode(raw).decode()
    return {"Authorization": f"Basic {token}", "Content-Type": "application/json"}


def verify_razorpay_webhook_signature(
    payload_bytes: bytes, signature: str, secret: Optional[str] = None
) -> bool:
    """Verify Razorpay webhook ``X-Razorpay-Signature`` HMAC-SHA256."""
    webhook_secret = secret or getattr(config, "RAZORPAY_WEBHOOK_SECRET", None) or config.RAZORPAY_KEY_SECRET
    if not webhook_secret or not signature or not payload_bytes:
        return False
    expected = hmac.new(
        webhook_secret.encode("utf-8"), payload_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_razorpay_payment_signature(
    payment_link_id: str,
    payment_link_reference_id: str,
    payment_link_status: str,
    razorpay_payment_id: str,
    signature: str,
    secret: Optional[str] = None,
) -> bool:
    """Verify Razorpay Payment Link callback signature."""
    key_secret = secret or config.RAZORPAY_KEY_SECRET
    if not key_secret or not signature:
        return False
    msg = f"{payment_link_id}|{payment_link_reference_id}|{payment_link_status}|{razorpay_payment_id}"
    expected = hmac.new(key_secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


async def create_payment_link(
    amount_paise: int, token: str, bot_username: str
) -> Optional[dict]:
    """Create a Razorpay payment link (amount in minor units / paise).

    Returns the Razorpay link object (contains ``short_url``, ``id``) or None.
    """
    if not config.RAZORPAY_KEY_ID or not config.RAZORPAY_KEY_SECRET:
        logger.warning("Razorpay credentials are not configured (RAZORPAY_KEY_ID/SECRET)")
        return None
    if amount_paise <= 0:
        logger.warning("Refusing to create Razorpay payment link with non-positive amount: %s", amount_paise)
        return None
    payload = {
        "amount": int(amount_paise),
        "currency": "INR",
        "description": "Quiz Bot Premium",
        "reference_id": token,
        "callback_url": f"https://t.me/{bot_username}?start=pay_{token}",
        "callback_method": "get",
        "reminder_enable": False,
    }
    try:
        status, body = await request_json(
            "POST",
            f"{RAZORPAY_API_BASE}/payment_links",
            headers=_auth_header(),
            json_body=payload,
        )
    except Exception:
        logger.exception("Razorpay payment-link request failed")
        return None
    if status != 200 or not isinstance(body, dict):
        logger.warning("Razorpay rejected payment-link request: %s %s", status, body)
        return None
    return body


def calc_price(plan_key: str, qty: int) -> dict:
    """Bulk-discount price calculator for a given plan key and quantity.
    All monetary values are in paise (minor units).
    """
    if qty < 1:
        raise ValueError("qty must be >= 1")
    plan = config.PLANS[plan_key]
    amount_per_unit = plan["amount"]
    days_per_unit = plan["days"]
    original = amount_per_unit * qty
    days = days_per_unit * qty

    if plan_key == "1_month":
        disc = 20 if original > 40000 else (10 if original > 20000 else 0)
    elif plan_key == "3_month":
        disc = 15 if original > 60000 else (5 if original > 30000 else 0)
    else:
        disc = 0

    price = round(original * (1 - disc / 100))
    return {
        "price": price,
        "price_inr": round(price / 100, 2),
        "original": original,
        "discount_pct": disc,
        "days": days,
        "label": plan["label"],
        "qty": qty,
    }
