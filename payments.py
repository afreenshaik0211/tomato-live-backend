import os
import hmac
import hashlib
import json
import time

from fastapi import APIRouter, Request, Header, HTTPException
from sqlalchemy import select

from dotenv import load_dotenv

from database import SessionLocal
from models import Order, PaymentEvent


load_dotenv()

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or "whsec_air2_test"


if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing from .env")


router = APIRouter()


@router.post("/api/payments/webhook")
async def payment_webhook(
    request: Request,
    x_signature: str = Header(alias="X-Signature")
):
    # Read the exact raw request body
    raw_body = await request.body()

    # Parse the signature header
    try:
        parts = dict(
            item.split("=", 1)
            for item in x_signature.split(",")
        )

        timestamp = int(parts["t"])
        received_signature = parts["v1"]

    except (ValueError, KeyError):
        raise HTTPException(
            status_code=400,
            detail="Invalid signature format"
        )

    # Reject old or future timestamps
    current_time = int(time.time())

    if abs(current_time - timestamp) > 300:
        raise HTTPException(
            status_code=401,
            detail="Webhook timestamp expired"
        )

    # Calculate expected HMAC signature
    signed_payload = (
        str(timestamp).encode("utf-8")
        + b"."
        + raw_body
    )

    expected_signature = hmac.new(
        WEBHOOK_SECRET.encode("utf-8"),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    # Compare signatures securely
    if not hmac.compare_digest(
        expected_signature,
        received_signature
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid webhook signature"
        )

    # Parse verified event
    try:
        event = json.loads(raw_body)

        event_id = event["id"]
        event_type = event["type"]
        order_id = event["data"]["order_id"]
        amount = event["data"]["amount"]

    except (ValueError, KeyError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid webhook payload"
        )

    if event_type != "payment.succeeded":
        return {"status": "ignored"}

    if (
        not isinstance(event_id, str)
        or not event_id
        or not isinstance(order_id, str)
        or not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount < 0
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid payment data"
        )

    db = SessionLocal()

    try:
        with db.begin():
            order = db.execute(
                select(Order)
                .where(Order.id == order_id)
                .with_for_update()
            ).scalar_one_or_none()

            if order is None:
                raise HTTPException(
                    status_code=404,
                    detail="Order not found"
                )

            if order.total != amount:
                raise HTTPException(
                    status_code=409,
                    detail="Payment amount mismatch"
                )

            existing = db.get(PaymentEvent, event_id)

            if existing is not None:
                return {"status": "already_processed"}

            # Prevent a second payment success event
            # from processing the same order again
            existing_payment = db.execute(
                select(PaymentEvent).where(
                    PaymentEvent.order_id == order_id,
                    PaymentEvent.event_type == "payment.succeeded"
                )
            ).scalar_one_or_none()

            if existing_payment is not None:
                return {"status": "already_paid"}

            payment = PaymentEvent(
                id=event_id,
                order_id=order_id,
                amount=amount,
                event_type=event_type
            )

            db.add(payment)

        return {"status": "processed"}

    finally:
        db.close()
