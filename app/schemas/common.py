from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class UserRole(str, Enum):
    CUSTOMER = "customer"
    FUNDI = "fundi"
    ADMIN = "admin"


class VerificationStatus(str, Enum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class JobStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    ESCROW_HELD = "escrow_held"
    RELEASED = "released"
    FAILED = "failed"
    REFUNDED = "refunded"


class Message(BaseModel):
    """Standard API response for non-data operations."""

    message: str = Field(examples=["Operation completed successfully"])


class Token(BaseModel):
    """Bearer token returned after authentication."""

    access_token: str
    token_type: str = "bearer"

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
            "token_type": "bearer",
        }
    })


class TokenPayload(BaseModel):
    """Claims used internally to identify an authenticated user."""

    sub: int
    role: UserRole
