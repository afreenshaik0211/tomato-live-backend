from evaluation import router as evaluation_router
from riders import router as rider_router
from dispatch import router as dispatch_router
from tracking import router as tracking_router
from ai_support import router as ai_support_router
from models import PaymentEvent
from payments import router as payment_router
from auth import require_role
from fastapi import Depends
from fastapi.middleware.cors import CORSMiddleware
from auth import get_current_user
from auth import verify_password, create_access_token
from sqlalchemy.exc import IntegrityError
from auth import hash_password
from models import User

from typing import Literal
from sqlalchemy import select

import hashlib
import json
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.dialects.postgresql import insert

from database import SessionLocal
from models import IdempotencyRecord, Order


app = FastAPI(
    title="Tomato Live",
    description="Food Delivery Backend",
    version="1.0.0"
)

# Allow the dev frontend (file:// or any localhost port) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(payment_router)
app.include_router(rider_router)
app.include_router(evaluation_router)
app.include_router(dispatch_router)
app.include_router(tracking_router)
app.include_router(ai_support_router)



@app.get("/")
def home():
    return {
        "message": "Welcome to Tomato Live!"
    }


@app.get("/api/health")
def health():
    return {
        "status": "running",
        "project": "Tomato Live"
    }


class OrderItem(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    price: int = Field(ge=0)


class CreateOrder(BaseModel):
    restaurant_id: str = Field(min_length=1)
    items: list[OrderItem] = Field(min_length=1)


def order_response(order):
    return {
        "id": order.id,
        "status": order.status,
        "total": order.total,
        "restaurant_id": order.restaurant_id,
        "customer_id": order.customer_id
    }


@app.post("/api/orders", status_code=201)
def create_order(
    order: CreateOrder,
    idempotency_key: str = Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=255
    ),
    current_user: dict = Depends(
        require_role("CUSTOMER")
    )
):

    # Create a consistent representation of the request
    request_data = json.dumps(
        order.model_dump(),
        sort_keys=True,
        separators=(",", ":")
    )

    # Generate a fingerprint of the request
    request_hash = hashlib.sha256(
        request_data.encode("utf-8")
    ).hexdigest()

    # Calculate the food order total
    total = sum(
        item.price * item.quantity
        for item in order.items
    )

    # Create a new order ID
    order_id = str(uuid4())

    db = SessionLocal()

    try:

        with db.begin():

            # Reserve the idempotency key atomically
            statement = (
                insert(IdempotencyRecord)
                .values(
                    key=idempotency_key,
                    request_hash=request_hash,
                    order_id=order_id
                )
                .on_conflict_do_nothing(
                    index_elements=["key"]
                )
                .returning(IdempotencyRecord.key)
            )

            inserted_key = db.execute(
                statement
            ).scalar_one_or_none()

            if inserted_key is None:

                # This key has already been used
                existing_record = db.get(
                    IdempotencyRecord,
                    idempotency_key
                )

                if existing_record.request_hash != request_hash:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Idempotency-Key already used "
                            "for a different order"
                        )
                    )

                # Return the original order
                saved_order = db.get(
                    Order,
                    existing_record.order_id
                )

                if saved_order is None:
                    raise HTTPException(
                        status_code=500,
                        detail="Original order not found"
                    )

                result = order_response(saved_order)

            else:

                # This is a new request
                new_order = Order(
                    id=order_id,
                    status="PLACED",
                    total=total,
                    restaurant_id=order.restaurant_id,
                    customer_id=current_user["id"]
)

                db.add(new_order)

                result = order_response(new_order)

        return result

    finally:
        db.close()

@app.get("/api/orders/{order_id}")
def get_order(
    order_id: str,
    current_user: dict = Depends(get_current_user)
):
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

        elif current_user["role"] != "ADMIN":
            raise HTTPException(
                status_code=403,
                detail="Access denied"
            )

        return order_response(order)

    finally:
        db.close()
 
# Allowed order status transitions
ALLOWED_TRANSITIONS = {
    "PLACED": ["ACCEPTED", "CANCELLED"],
    "ACCEPTED": ["READY", "CANCELLED"],
    "READY": ["PICKED_UP", "CANCELLED"],
    "PICKED_UP": ["DELIVERED"],
    "DELIVERED": [],
    "CANCELLED": []
}


# Request body for changing order status
class UpdateOrderStatus(BaseModel):
    status: Literal[
        "PLACED",
        "ACCEPTED",
        "READY",
        "PICKED_UP",
        "DELIVERED",
        "CANCELLED"
    ]


@app.post("/api/orders/{order_id}/status")
def update_order_status(
    order_id: str,
    request: UpdateOrderStatus
):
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

            current_status = order.status
            new_status = request.status

            allowed = ALLOWED_TRANSITIONS.get(
                current_status,
                []
            )

            if new_status not in allowed:
                raise HTTPException(
                    status_code=409,
                    detail="Invalid order status transition"
                )

            if new_status == "ACCEPTED":
                payment = db.execute(
                    select(PaymentEvent).where(
                        PaymentEvent.order_id == order.id,
                        PaymentEvent.event_type == "payment.succeeded"
                    )
                ).scalar_one_or_none()

                if payment is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Payment verification is required"
                    )

            order.status = new_status

            result = {
                "id": order.id,
                "status": order.status,
                "total": order.total
            }

        return result

    finally:
        db.close()


class RegisterUser(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=100
    )

    password: str = Field(
        min_length=8,
        max_length=128
    )


@app.post("/api/auth/register", status_code=201)
def register_user(request: RegisterUser):

    db = SessionLocal()

    try:
        new_user = User(
            id=str(uuid4()),
            username=request.username,
            password_hash=hash_password(
                request.password
            ),
            role="CUSTOMER"
        )

        db.add(new_user)
        db.commit()

        return {
            "id": new_user.id,
            "username": new_user.username,
            "role": new_user.role
        }

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Username already exists"
        )

    finally:
        db.close() 
class LoginUser(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login_user(request: LoginUser):
    db = SessionLocal()

    try:
        user = db.execute(
            select(User).where(
                User.username == request.username
            )
        ).scalar_one_or_none()

        if user is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        if not verify_password(
            request.password,
            user.password_hash
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        token = create_access_token(
            user.id,
            user.role
        )

        return {
            "access_token": token,
            "token_type": "bearer"
        }

    finally:
        db.close()  
@app.get("/api/auth/me")
def get_my_profile(
    current_user: dict = Depends(get_current_user)
):
    return current_user          