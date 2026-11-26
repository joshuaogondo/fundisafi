from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base

if TYPE_CHECKING:
    from app.models.job import JobRequest
    from app.models.user import User


class PaymentStatus(str, Enum):
    """Lifecycle states for a job payment."""

    PENDING = "pending"
    ESCROW_HELD = "escrow_held"
    RELEASED = "released"
    FAILED = "failed"
    REFUNDED = "refunded"


class Payment(Base):
    """M-Pesa payment record associated with a customer job."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("job_requests.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    fundi_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )
    phone_number: Mapped[str] = mapped_column(String(20), nullable=False)
    merchant_request_id: Mapped[str | None] = mapped_column(String(100))
    checkout_request_id: Mapped[str | None] = mapped_column(
        String(100),
        unique=True,
        index=True,
    )
    mpesa_receipt_number: Mapped[str | None] = mapped_column(
        String(32),
        unique=True,
    )
    status: Mapped[PaymentStatus] = mapped_column(
        SqlEnum(
            PaymentStatus,
            name="payment_status",
            validate_strings=True,
        ),
        default=PaymentStatus.PENDING,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    job_request: Mapped["JobRequest"] = relationship()
    customer: Mapped["User"] = relationship(foreign_keys=[customer_id])
    fundi: Mapped["User"] = relationship(foreign_keys=[fundi_id])

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_payments_amount_positive",
        ),
    )
