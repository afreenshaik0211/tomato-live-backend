import os
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from auth import create_access_token
from database import SessionLocal
from models import User

load_dotenv()

router = APIRouter()


class NearLocation(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class CreateActors(BaseModel):
    riders: int = Field(ge=0, le=1000)
    restaurants: int = Field(ge=0, le=1000)
    customers: int = Field(ge=0, le=1000)
    near: NearLocation
    rider_capacity: int = Field(ge=1, le=10)


@router.post("/api/eval/actors")
def create_eval_actors(request: CreateActors):

    if os.getenv("ENABLE_EVAL_HOOKS") != "true":
        raise HTTPException(
            status_code=404,
            detail="Evaluation hooks disabled"
        )

    db = SessionLocal()

    result = {
        "riders": [],
        "restaurants": [],
        "customers": []
    }

    try:
        for role, count, response_key in [
            ("RIDER", request.riders, "riders"),
            ("RESTAURANT", request.restaurants, "restaurants"),
            ("CUSTOMER", request.customers, "customers")
        ]:
            for _ in range(count):
                actor_id = str(uuid4())

                user = User(
                    id=actor_id,
                    username=f"eval_{role.lower()}_{actor_id}",
                    password_hash="EVAL_ONLY_NO_PASSWORD",
                    role=role
                )

                db.add(user)

                token = create_access_token(
                    actor_id,
                    role
                )

                actor = {
                    "id": actor_id,
                    "token": token
                }

                if role == "RIDER":
                    actor["capacity"] = request.rider_capacity

                result[response_key].append(actor)

        db.commit()

        return result

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
