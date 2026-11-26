from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import JobStatus


class JobRequestBase(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=150,
        examples=["Fix leaking kitchen sink"],
    )
    description: str = Field(
        min_length=1,
        examples=["Kitchen sink pipe is leaking underneath the cabinet."],
    )
    county: str | None = Field(default=None, max_length=100, examples=["Nairobi"])
    sub_county: str | None = Field(
        default=None,
        max_length=100,
        examples=["Westlands"],
    )
    budget: Decimal | None = Field(
        default=None,
        ge=0,
        decimal_places=2,
        examples=[2500],
    )


class JobRequestCreate(JobRequestBase):
    customer_id: int = Field(gt=0)
    fundi_profile_id: int = Field(gt=0)


class JobRequestUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, min_length=1)
    county: str | None = Field(default=None, max_length=100)
    sub_county: str | None = Field(default=None, max_length=100)
    budget: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    status: JobStatus | None = None
    is_active: bool | None = None


class JobRequestResponse(JobRequestBase):
    id: int
    customer_id: int
    fundi_profile_id: int
    status: JobStatus
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 10,
                "customer_id": 1,
                "fundi_profile_id": 2,
                "title": "Fix leaking kitchen sink",
                "description": "Kitchen sink pipe is leaking underneath the cabinet.",
                "county": "Nairobi",
                "sub_county": "Westlands",
                "budget": "2500.00",
                "status": "pending",
                "is_active": True,
                "created_at": "2026-11-25T18:52:12Z",
                "updated_at": "2026-11-25T18:52:12Z",
            }
        },
    )
