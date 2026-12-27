from sqlalchemy import String, Integer, Float
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="PLACED"
    )

    total: Mapped[int] = mapped_column(
        Integer
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(100)
    )

    customer_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True
    )

    # Set when a rider accepts the order
    rider_id: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    key: Mapped[str] = mapped_column(
        String(255),
        primary_key=True
    )

    request_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True
    )

    username: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )


class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id: Mapped[str] = mapped_column(
        String(100),
        primary_key=True
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False
    )

    amount: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )


class RiderProfile(Base):
    __tablename__ = "rider_profiles"

    rider_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True
    )

    capacity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=2
    )

    active_orders: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0
    )


class RiderOffer(Base):
    """Tracks a dispatch offer sent to a rider for an order."""
    __tablename__ = "rider_offers"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True
    )

    order_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False
    )

    rider_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False
    )

    # PENDING, ACCEPTED, DECLINED, EXPIRED
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING"
    )

    created_at: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )
