from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ReviewBase(BaseModel):
    rating: int = Field(
        ge=1,
        le=5,
        examples=[5],
        description="Overall rating from 1 to 5.",
    )
    comment: str | None = Field(
        default=None,
        max_length=1000,
        examples=["Excellent work and arrived on time."],
    )


class ReviewCreate(ReviewBase):
    job_request_id: int = Field(gt=0)
    customer_id: int = Field(gt=0)
    fundi_profile_id: int = Field(gt=0)


class ReviewUpdate(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class ReviewResponse(ReviewBase):
    id: int
    job_request_id: int
    customer_id: int
    fundi_profile_id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 15,
                "job_request_id": 10,
                "customer_id": 1,
                "fundi_profile_id": 2,
                "rating": 5,
                "comment": "Excellent work and arrived on time.",
                "is_active": True,
                "created_at": "2026-11-25T18:52:12Z",
                "updated_at": "2026-11-25T18:52:12Z",
            }
        },
    )
