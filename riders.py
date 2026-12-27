import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user
from redis_client import redis_client


router = APIRouter()


class RiderLocation(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@router.post("/api/riders/{rider_id}/location")
def update_rider_location(
    rider_id: str,
    location: RiderLocation,
    current_user: dict = Depends(get_current_user)
):
    # Only riders can update their own locations
    if current_user["role"] != "RIDER":
        raise HTTPException(
            status_code=403,
            detail="Only riders can update locations"
        )

    if current_user["id"] != rider_id:
        raise HTTPException(
            status_code=403,
            detail="Cannot update another rider's location"
        )

    # Redis GEO uses longitude before latitude
    redis_client.geoadd(
        "riders:locations",
        [location.lng, location.lat, rider_id]
    )

    # Save last-seen timestamp
    redis_client.set(
        f"rider:lastseen:{rider_id}",
        int(time.time()),
        ex=60
    )

    return {
        "rider_id": rider_id,
        "status": "online",
        "lat": location.lat,
        "lng": location.lng
    }


@router.get("/api/riders/{rider_id}/location")
def get_rider_location(
    rider_id: str,
    current_user: dict = Depends(get_current_user)
):
    if (
        current_user["role"] != "ADMIN"
        and current_user["id"] != rider_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Access denied"
        )

    # Check whether the rider is online
    last_seen = redis_client.get(
        f"rider:lastseen:{rider_id}"
    )

    if last_seen is None:
        return {
            "rider_id": rider_id,
            "status": "offline",
            "location": None
        }

    # Fetch coordinates from Redis GEO
    positions = redis_client.geopos(
        "riders:locations",
        rider_id
    )

    if not positions or positions[0] is None:
        return {
            "rider_id": rider_id,
            "status": "offline",
            "location": None
        }

    lng, lat = positions[0]

    return {
        "rider_id": rider_id,
        "status": "online",
        "location": {
            "lat": lat,
            "lng": lng
        }
    }