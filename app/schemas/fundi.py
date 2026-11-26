from datetime import datetime
from decimal import Decimal

from pydantic import AliasPath, AnyHttpUrl, BaseModel, ConfigDict, Field

from app.schemas.common import VerificationStatus


class FundiProfileBase(BaseModel):
    bio: str | None = Field(
        default=None,
        max_length=1000,
        examples=["Experienced plumber serving Nairobi residents."],
    )
    experience_years: int = Field(
        default=0,
        ge=0,
        examples=[5],
    )
    hourly_rate: Decimal | None = Field(
        default=None,
        ge=0,
        decimal_places=2,
        examples=[1500],
    )
    county: str | None = Field(default=None, max_length=100, examples=["Nairobi"])
    sub_county: str | None = Field(
        default=None,
        max_length=100,
        examples=["Westlands"],
    )
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class FundiProfileCreate(FundiProfileBase):
    user_id: int = Field(gt=0)
    skill_ids: list[int] = Field(
        default_factory=list,
        description="IDs of skills assigned to this fundi.",
    )


class FundiProfileUpdate(BaseModel):
    bio: str | None = Field(default=None, max_length=1000)
    experience_years: int | None = Field(default=None, ge=0)
    hourly_rate: Decimal | None = Field(
        default=None,
        ge=0,
        decimal_places=2,
    )
    county: str | None = Field(default=None, max_length=100)
    sub_county: str | None = Field(default=None, max_length=100)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    verification_status: VerificationStatus | None = None
    is_verified: bool | None = None
    skill_ids: list[int] | None = None
    is_active: bool | None = None


class FundiVerificationRequest(BaseModel):
    national_id_number: str = Field(
        min_length=6,
        max_length=20,
        pattern=r"^[0-9]{6,20}$",
        examples=["12345678"],
    )
    certificate_url: AnyHttpUrl = Field(
        description="Public link to a trade certificate or portfolio.",
        examples=["https://example.com/certificate"],
    )


class FundiVerificationDecision(BaseModel):
    approve: bool


class FundiVerificationAdminResponse(BaseModel):
    id: int
    user_id: int
    full_name: str = Field(
        validation_alias=AliasPath("user", "full_name"),
    )
    national_id_number: str | None
    certificate_url: str | None
    verification_status: VerificationStatus
    is_verified: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FundiProfileResponse(FundiProfileBase):
    id: int
    user_id: int
    verification_status: VerificationStatus
    is_verified: bool
    is_available: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "user_id": 2,
                "bio": "Experienced plumber serving Nairobi residents.",
                "experience_years": 5,
                "hourly_rate": "1500.00",
                "county": "Nairobi",
                "sub_county": "Westlands",
                "latitude": -1.263,
                "longitude": 36.801,
                "is_verified": True,
                "is_available": True,
                "verification_status": "verified",
                "is_active": True,
                "created_at": "2026-11-25T18:52:12Z",
                "updated_at": "2026-11-25T18:52:12Z",
            }
        },
    )
