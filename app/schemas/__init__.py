"""Pydantic request and response schemas."""

from app.schemas.common import (
    JobStatus,
    Message,
    Token,
    TokenPayload,
    UserRole,
    VerificationStatus,
)
from app.schemas.auth import (
    AuthenticatedUserResponse,
    RegisterRequest,
    RegistrationRole,
    SendOTPRequest,
    SendOTPResponse,
    VerifyOTPRequest,
    VerifyOTPResponse,
)
from app.schemas.fundi import (
    FundiProfileCreate,
    FundiProfileResponse,
    FundiProfileUpdate,
    FundiVerificationAdminResponse,
    FundiVerificationDecision,
    FundiVerificationRequest,
)
from app.schemas.job import (
    JobRequestCreate,
    JobRequestResponse,
    JobRequestUpdate,
)
from app.schemas.review import (
    ReviewCreate,
    ReviewResponse,
    ReviewUpdate,
)
from app.schemas.skill import (
    SkillCreate,
    SkillResponse,
    SkillUpdate,
)
from app.schemas.user import (
    UserCreate,
    UserResponse,
    UserUpdate,
)

__all__ = [
    "AuthenticatedUserResponse",
    "FundiProfileCreate",
    "FundiProfileResponse",
    "FundiProfileUpdate",
    "FundiVerificationAdminResponse",
    "FundiVerificationDecision",
    "FundiVerificationRequest",
    "JobRequestCreate",
    "JobRequestResponse",
    "JobRequestUpdate",
    "JobStatus",
    "Message",
    "ReviewCreate",
    "ReviewResponse",
    "ReviewUpdate",
    "RegisterRequest",
    "RegistrationRole",
    "SendOTPRequest",
    "SendOTPResponse",
    "SkillCreate",
    "SkillResponse",
    "SkillUpdate",
    "Token",
    "TokenPayload",
    "UserCreate",
    "UserResponse",
    "UserRole",
    "UserUpdate",
    "VerifyOTPRequest",
    "VerifyOTPResponse",
    "VerificationStatus",
]

