from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.skill import fundi_profile_skills

if TYPE_CHECKING:
    from app.models.job import JobRequest
    from app.models.review import Review
    from app.models.skill import Skill
    from app.models.user import User


class VerificationStatus(str, Enum):
    """Verification state of a fundi profile."""

    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class FundiProfile(Base):
    """Public professional profile for a fundi user."""

    __tablename__ = "fundi_profiles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    bio: Mapped[str | None] = mapped_column(String(1000))
    experience_years: Mapped[int] = mapped_column(default=0, nullable=False)
    hourly_rate: Mapped[float | None] = mapped_column(
        Numeric(10, 2),
        nullable=True,
    )
    county: Mapped[str | None] = mapped_column(String(100))
    sub_county: Mapped[str | None] = mapped_column(String(100))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    national_id_number: Mapped[str | None] = mapped_column(String(50))
    certificate_url: Mapped[str | None] = mapped_column(String(2048))
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SqlEnum(
            VerificationStatus,
            name="verification_status",
            validate_strings=True,
        ),
        default=VerificationStatus.UNVERIFIED,
        server_default=VerificationStatus.UNVERIFIED.name,
        nullable=False,
    )
    is_verified: Mapped[bool] = mapped_column(
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    is_available: Mapped[bool] = mapped_column(
        default=True,
        server_default=text("true"),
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

    user: Mapped["User"] = relationship(
        back_populates="fundi_profile",
    )
    skills: Mapped[list["Skill"]] = relationship(
        secondary=fundi_profile_skills,
        back_populates="fundi_profiles",
    )
    job_requests: Mapped[list["JobRequest"]] = relationship(
        back_populates="fundi_profile",
        cascade="all, delete-orphan",
    )
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="fundi_profile",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "experience_years >= 0",
            name="ck_fundi_profiles_experience_years",
        ),
        CheckConstraint(
            "hourly_rate IS NULL OR hourly_rate >= 0",
            name="ck_fundi_profiles_hourly_rate",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)",
            name="ck_fundi_profiles_latitude",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_fundi_profiles_longitude",
        ),
    )
