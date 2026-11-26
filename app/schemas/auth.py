import re
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserResponse


_KENYAN_MOBILE_PATTERN = re.compile(r"^(?:\+?254|0)(?:7|1)\d{8}$")


def normalize_kenyan_phone(phone: str) -> str:
    """Validate a Kenyan mobile number and normalize it to +254 format."""

    compact = re.sub(r"[\s()-]", "", phone)
    if not _KENYAN_MOBILE_PATTERN.fullmatch(compact):
        raise ValueError(
            "Enter a valid Kenyan mobile number, such as 0712345678 "
            "or +254712345678."
        )
    if compact.startswith("0"):
        return f"+254{compact[1:]}"
    if compact.startswith("+"):
        return compact
    return f"+{compact}"


class RegistrationRole(str, Enum):
    """Roles a new user can select; administrative access is not self-service."""

    CUSTOMER = "customer"
    FUNDI = "fundi"


class SendOTPRequest(BaseModel):
    phone: str = Field(examples=["0712345678"])

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, phone: str) -> str:
        return normalize_kenyan_phone(phone)

    model_config = ConfigDict(
        json_schema_extra={"example": {"phone": "0712345678"}}
    )


class SendOTPResponse(BaseModel):
    message: str
    expires_in_seconds: int
    development_otp: str | None = Field(
        default=None,
        description="Only populated when DEBUG=true for local development.",
    )


class VerifyOTPRequest(BaseModel):
    phone: str = Field(examples=["+254712345678"])
    code: str = Field(pattern=r"^\d{6}$", examples=["123456"])

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, phone: str) -> str:
        return normalize_kenyan_phone(phone)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"phone": "+254712345678", "code": "123456"}
        }
    )


class VerifyOTPResponse(BaseModel):
    message: str
    access_token: str | None = None
    registration_token: str | None = None
    token_type: str = "bearer"
    requires_registration: bool


class RegisterRequest(BaseModel):
    phone: str = Field(examples=["+254712345678"])
    registration_token: str
    full_name: str = Field(min_length=1, max_length=120, examples=["Amina Njeri"])
    role: RegistrationRole = RegistrationRole.CUSTOMER
    county: str | None = Field(default=None, max_length=100)
    sub_county: str | None = Field(default=None, max_length=100)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, full_name: str) -> str:
        normalized = full_name.strip()
        if not normalized:
            raise ValueError("Full name cannot be blank.")
        return normalized

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, phone: str) -> str:
        return normalize_kenyan_phone(phone)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "phone": "+254712345678",
                "registration_token": "signed-phone-verification-token",
                "full_name": "Amina Njeri",
                "role": "customer",
                "county": "Nairobi",
                "sub_county": "Westlands",
            }
        }
    )


class AuthenticatedUserResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
