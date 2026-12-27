"""
Rider dispatch and offers.

Flow:
  1. POST /api/orders/{order_id}/dispatch  → find nearby available riders,
     create a RiderOffer for each, return the list of offer IDs.
  2. POST /api/riders/offers/{offer_id}/accept  → rider accepts an offer;
     the order gets assigned and all other pending offers for that order are
     declined automatically.
  3. POST /api/riders/offers/{offer_id}/decline → rider declines; offer marked
     DECLINED.
  4. GET  /api/riders/offers/{offer_id}   → check offer status.
"""

import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from auth import get_current_user, require_role
from database import SessionLocal
from models import Order, RiderProfile, RiderOffer
from redis_client import redis_client

router = APIRouter()

# How many metres radius to search for riders
DISPATCH_RADIUS_METRES = 5000
# Max simultaneous offers sent per dispatch call
MAX_OFFERS = 5


class DispatchRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    radius_metres: int = Field(
        default=DISPATCH_RADIUS_METRES,
        ge=100,
        le=50000
    )


@router.post("/api/orders/{order_id}/dispatch")
def dispatch_order(
    order_id: str,
    request: DispatchRequest,
    current_user: dict = Depends(require_role("ADMIN", "RESTAURANT"))
):
    """
    Find nearby online riders who have capacity, create offers, and return
    their IDs. Restaurants or admins can call this once an order is ACCEPTED.
    """
    db = SessionLocal()

    try:
        order = db.get(Order, order_id)

        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status not in ("ACCEPTED",):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Order must be in ACCEPTED status to dispatch "
                    f"(current: {order.status})"
                )
            )

        if order.rider_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Order already has a rider assigned"
            )

        # Find riders within radius using Redis GEORADIUS (GEOSEARCH)
        nearby_rider_ids: list[str] = redis_client.geosearch(
            "riders:locations",
            longitude=request.lng,
            latitude=request.lat,
            radius=request.radius_metres,
            unit="m",
            sort="ASC",
            count=MAX_OFFERS * 3  # fetch extras so we can filter unavailable
        )

        if not nearby_rider_ids:
            raise HTTPException(
                status_code=404,
                detail="No riders found near the given location"
            )

        # Only send to online riders (last-seen key still alive in Redis)
        online_ids = [
            rid for rid in nearby_rider_ids
            if redis_client.exists(f"rider:lastseen:{rid}")
        ]

        if not online_ids:
            raise HTTPException(
                status_code=404,
                detail="No online riders found near the given location"
            )

        now = int(time.time())
        offers_created = []

        with db.begin():
            for rider_id in online_ids[:MAX_OFFERS]:
                # Check capacity in DB
                profile = db.get(RiderProfile, rider_id)

                if profile is None:
                    # Rider registered but no profile yet — skip
                    continue

                if profile.active_orders >= profile.capacity:
                    continue

                # Skip if rider already has a pending offer for this order
                existing = db.execute(
                    select(RiderOffer).where(
                        RiderOffer.order_id == order_id,
                        RiderOffer.rider_id == rider_id,
                        RiderOffer.status == "PENDING"
                    )
                ).scalar_one_or_none()

                if existing is not None:
                    offers_created.append(existing.id)
                    continue

                offer_id = str(uuid4())

                offer = RiderOffer(
                    id=offer_id,
                    order_id=order_id,
                    rider_id=rider_id,
                    status="PENDING",
                    created_at=now
                )

                db.add(offer)
                offers_created.append(offer_id)

        if not offers_created:
            raise HTTPException(
                status_code=404,
                detail="No available riders with capacity found nearby"
            )

        return {
            "order_id": order_id,
            "offers_dispatched": len(offers_created),
            "offer_ids": offers_created
        }

    finally:
        db.close()


@router.post("/api/riders/offers/{offer_id}/accept")
def accept_offer(
    offer_id: str,
    current_user: dict = Depends(require_role("RIDER"))
):
    """Rider accepts an offer. Assigns the order and declines other offers."""
    db = SessionLocal()

    try:
        with db.begin():
            offer = db.execute(
                select(RiderOffer)
                .where(RiderOffer.id == offer_id)
                .with_for_update()
            ).scalar_one_or_none()

            if offer is None:
                raise HTTPException(
                    status_code=404,
                    detail="Offer not found"
                )

            if offer.rider_id != current_user["id"]:
                raise HTTPException(
                    status_code=403,
                    detail="This offer is not yours"
                )

            if offer.status != "PENDING":
                raise HTTPException(
                    status_code=409,
                    detail=f"Offer is already {offer.status}"
                )

            order = db.execute(
                select(Order)
                .where(Order.id == offer.order_id)
                .with_for_update()
            ).scalar_one_or_none()

            if order is None:
                raise HTTPException(
                    status_code=404,
                    detail="Associated order not found"
                )

            if order.rider_id is not None:
                # Another rider got there first
                offer.status = "EXPIRED"
                raise HTTPException(
                    status_code=409,
                    detail="Order already taken by another rider"
                )

            # Accept the offer and assign the rider to the order
            offer.status = "ACCEPTED"
            order.rider_id = current_user["id"]
            order.status = "PICKED_UP"

            # Increment rider's active_orders
            profile = db.get(RiderProfile, current_user["id"])
            if profile is not None:
                profile.active_orders += 1

            # Decline all other pending offers for this order
            db.execute(
                update(RiderOffer)
                .where(
                    RiderOffer.order_id == offer.order_id,
                    RiderOffer.id != offer_id,
                    RiderOffer.status == "PENDING"
                )
                .values(status="DECLINED")
            )

        return {
            "offer_id": offer_id,
            "status": "ACCEPTED",
            "order_id": offer.order_id
        }

    finally:
        db.close()


@router.post("/api/riders/offers/{offer_id}/decline")
def decline_offer(
    offer_id: str,
    current_user: dict = Depends(require_role("RIDER"))
):
    """Rider declines an offer."""
    db = SessionLocal()

    try:
        with db.begin():
            offer = db.execute(
                select(RiderOffer)
                .where(RiderOffer.id == offer_id)
                .with_for_update()
            ).scalar_one_or_none()

            if offer is None:
                raise HTTPException(
                    status_code=404,
                    detail="Offer not found"
                )

            if offer.rider_id != current_user["id"]:
                raise HTTPException(
                    status_code=403,
                    detail="This offer is not yours"
                )

            if offer.status != "PENDING":
                raise HTTPException(
                    status_code=409,
                    detail=f"Offer is already {offer.status}"
                )

            offer.status = "DECLINED"

        return {
            "offer_id": offer_id,
            "status": "DECLINED"
        }

    finally:
        db.close()


@router.get("/api/riders/offers/{offer_id}")
def get_offer(
    offer_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Get the current status of an offer."""
    db = SessionLocal()

    try:
        offer = db.get(RiderOffer, offer_id)

        if offer is None:
            raise HTTPException(
                status_code=404,
                detail="Offer not found"
            )

        # Only the rider involved or an admin can see it
        if (
            current_user["role"] != "ADMIN"
            and current_user["id"] != offer.rider_id
        ):
            raise HTTPException(
                status_code=403,
                detail="Access denied"
            )

        return {
            "id": offer.id,
            "order_id": offer.order_id,
            "rider_id": offer.rider_id,
            "status": offer.status,
            "created_at": offer.created_at
        }

    finally:
        db.close()
