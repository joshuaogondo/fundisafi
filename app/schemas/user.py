from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UserRole


class UserBase(BaseModel):
    phone: str = Field(
        min_length=7,
        max_length=20,
        examples=["254712345678"],
    )
    full_name: str = Field(
        min_length=1,
        max_length=120,
        examples=["Amina Njeri"],
    )
    county: str | None = Field(default=None, max_length=100, examples=["Nairobi"])
    sub_county: str | None = Field(
        default=None,
        max_length=100,
        examples=["Westlands"],
    )


class UserCreate(UserBase):
    role: UserRole = Field(
        default=UserRole.CUSTOMER,
        description="Account role: customer or fundi.",
    )


class UserUpdate(BaseModel):
    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
    )
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    role: UserRole | None = None
    county: str | None = Field(default=None, max_length=100)
    sub_county: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class UserResponse(UserBase):
    id: int
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "phone": "254712345678",
                "full_name": "Amina Njeri",
                "role": "customer",
                "county": "Nairobi",
                "sub_county": "Westlands",
                "is_active": True,
                "created_at": "2026-11-25T18:52:12Z",
                "updated_at": "2026-11-25T18:52:12Z",
            }
        },
    )
