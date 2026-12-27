"""
Live tracking and ETA.

Endpoints:
  GET /api/orders/{order_id}/tracking  → customer or admin polls rider
                                         position + estimated arrival time.
  GET /api/orders/{order_id}/eta       → returns ETA in seconds (Haversine).

The ETA estimate is a simple distance-based calculation at an assumed average
rider speed (20 km/h). A production system would call a routing API, but this
keeps the service self-contained and dependency-free.
"""

import math

from fastapi import APIRouter, Depends, HTTPException

from auth import get_current_user
from database import SessionLocal
from models import Order
from redis_client import redis_client

router = APIRouter()

# Assumed average rider speed in km/h
RIDER_SPEED_KMH = 20.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return the great-circle distance in kilometres between two points."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)

    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )

    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _get_rider_position(rider_id: str) -> dict | None:
    """
    Return {"lat": float, "lng": float} from Redis GEO, or None if offline.
    """
    last_seen = redis_client.get(f"rider:lastseen:{rider_id}")

    if last_seen is None:
        return None

    positions = redis_client.geopos("riders:locations", rider_id)

    if not positions or positions[0] is None:
        return None

    lng, lat = positions[0]
    return {"lat": float(lat), "lng": float(lng)}


def _get_restaurant_location(restaurant_id: str) -> dict | None:
    """
    Return {"lat": float, "lng": float} for a restaurant from Redis GEO,
    or None if no location is stored.
    """
    positions = redis_client.geopos("restaurants:locations", restaurant_id)

    if not positions or positions[0] is None:
        return None

    lng, lat = positions[0]
    return {"lat": float(lat), "lng": float(lng)}


@router.get("/api/orders/{order_id}/tracking")
def get_order_tracking(
    order_id: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Return the live position of the rider assigned to an order, plus an
    estimated seconds-to-delivery based on Haversine distance.

    Access: the customer who placed the order, or any admin.
    """
    db = SessionLocal()

    try:
        order = db.get(Order, order_id)

        if order is None:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        # Authorisation
        if current_user["role"] == "CUSTOMER":
            if order.customer_id != current_user["id"]:
                raise HTTPException(
                    status_code=404,
                    detail="Order not found"
                )
        elif current_user["role"] not in ("ADMIN", "RIDER"):
            raise HTTPException(
                status_code=403,
                detail="Access denied"
            )

        if order.rider_id is None:
            return {
                "order_id": order_id,
                "status": order.status,
                "rider_assigned": False,
                "rider_location": None,
                "eta_seconds": None
            }

        rider_pos = _get_rider_position(order.rider_id)

        if rider_pos is None:
            return {
                "order_id": order_id,
                "status": order.status,
                "rider_assigned": True,
                "rider_id": order.rider_id,
                "rider_location": None,
                "rider_online": False,
                "eta_seconds": None
            }

        # Try to get the customer's delivery location from Redis (optional).
        # Falls back to restaurant location if no customer coords are stored.
        dest_key = f"order:delivery_location:{order_id}"
        dest_raw = redis_client.hgetall(dest_key)

        if dest_raw and "lat" in dest_raw and "lng" in dest_raw:
            dest_lat = float(dest_raw["lat"])
            dest_lng = float(dest_raw["lng"])
        else:
            # Fall back to restaurant location if available
            rest_pos = _get_restaurant_location(order.restaurant_id)
            if rest_pos:
                dest_lat = rest_pos["lat"]
                dest_lng = rest_pos["lng"]
            else:
                dest_lat = None
                dest_lng = None

        eta_seconds = None
        if dest_lat is not None and dest_lng is not None:
            dist_km = haversine_km(
                rider_pos["lat"], rider_pos["lng"],
                dest_lat, dest_lng
            )
            eta_seconds = int((dist_km / RIDER_SPEED_KMH) * 3600)

        return {
            "order_id": order_id,
            "status": order.status,
            "rider_assigned": True,
            "rider_id": order.rider_id,
            "rider_location": rider_pos,
            "rider_online": True,
            "eta_seconds": eta_seconds
        }

    finally:
        db.close()


@router.get("/api/orders/{order_id}/eta")
def get_order_eta(
    order_id: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Lightweight endpoint: just returns the ETA in seconds (or null).
    """
    db = SessionLocal()

    try:
        order = db.get(Order, order_id)

        if order is None:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        if current_user["role"] == "CUSTOMER":
            if order.customer_id != current_user["id"]:
                raise HTTPException(
                    status_code=404,
                    detail="Order not found"
                )
        elif current_user["role"] not in ("ADMIN", "RIDER"):
            raise HTTPException(
                status_code=403,
                detail="Access denied"
            )

        if order.rider_id is None:
            return {"order_id": order_id, "eta_seconds": None}

        rider_pos = _get_rider_position(order.rider_id)

        if rider_pos is None:
            return {"order_id": order_id, "eta_seconds": None}

        dest_key = f"order:delivery_location:{order_id}"
        dest_raw = redis_client.hgetall(dest_key)

        if dest_raw and "lat" in dest_raw and "lng" in dest_raw:
            dest_lat = float(dest_raw["lat"])
            dest_lng = float(dest_raw["lng"])
        else:
            rest_pos = _get_restaurant_location(order.restaurant_id)
            if rest_pos:
                dest_lat = rest_pos["lat"]
                dest_lng = rest_pos["lng"]
            else:
                return {"order_id": order_id, "eta_seconds": None}

        dist_km = haversine_km(
            rider_pos["lat"], rider_pos["lng"],
            dest_lat, dest_lng
        )

        eta_seconds = int((dist_km / RIDER_SPEED_KMH) * 3600)

        return {"order_id": order_id, "eta_seconds": eta_seconds}

    finally:
        db.close()


# ── Utility endpoint: set delivery location for an order ──────────────────────

from pydantic import BaseModel, Field as PydanticField


class DeliveryLocation(BaseModel):
    lat: float = PydanticField(ge=-90, le=90)
    lng: float = PydanticField(ge=-180, le=180)


@router.post("/api/orders/{order_id}/delivery-location", status_code=200)
def set_delivery_location(
    order_id: str,
    location: DeliveryLocation,
    current_user: dict = Depends(get_current_user)
):
    """
    Customer sets (or updates) the delivery coordinates for their order.
    Used by the ETA calculation.
    """
    db = SessionLocal()

    try:
        order = db.get(Order, order_id)

        if order is None:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        if current_user["role"] == "CUSTOMER":
            if order.customer_id != current_user["id"]:
                raise HTTPException(
                    status_code=403,
                    detail="Access denied"
                )
        elif current_user["role"] not in ("ADMIN",):
            raise HTTPException(
                status_code=403,
                detail="Access denied"
            )

        dest_key = f"order:delivery_location:{order_id}"
        redis_client.hset(dest_key, mapping={
            "lat": str(location.lat),
            "lng": str(location.lng)
        })
        # Expire after 24 hours
        redis_client.expire(dest_key, 86400)

        return {
            "order_id": order_id,
            "delivery_location": {
                "lat": location.lat,
                "lng": location.lng
            }
        }

    finally:
        db.close()
