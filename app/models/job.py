from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base

if TYPE_CHECKING:
    from app.models.fundi import FundiProfile
    from app.models.review import Review
    from app.models.user import User


class JobStatus(str, Enum):
    """Lifecycle states for a customer job request."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class JobRequest(Base):
    """A customer's request for work from a specific fundi."""

    __tablename__ = "job_requests"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    fundi_profile_id: Mapped[int] = mapped_column(
        ForeignKey("fundi_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    county: Mapped[str | None] = mapped_column(String(100))
    sub_county: Mapped[str | None] = mapped_column(String(100))
    budget: Mapped[float | None] = mapped_column(Numeric(12, 2))
    status: Mapped[JobStatus] = mapped_column(
        SqlEnum(JobStatus, name="job_status", validate_strings=True),
        default=JobStatus.PENDING,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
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

    customer: Mapped["User"] = relationship(
        back_populates="job_requests",
    )
    fundi_profile: Mapped["FundiProfile"] = relationship(
        back_populates="job_requests",
    )
    review: Mapped["Review | None"] = relationship(
        back_populates="job_request",
        cascade="all, delete-orphan",
        uselist=False,
    )
