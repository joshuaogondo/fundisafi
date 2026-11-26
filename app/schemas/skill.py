from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SkillBase(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=100,
        examples=["Plumbing"],
    )
    description: str | None = Field(
        default=None,
        max_length=500,
        examples=["Repairs, fittings, and plumbing installations"],
    )


class SkillCreate(SkillBase):
    pass


class SkillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class SkillResponse(SkillBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "name": "Plumbing",
                "description": "Repairs, fittings, and plumbing installations",
                "is_active": True,
                "created_at": "2026-11-25T18:52:12Z",
                "updated_at": "2026-11-25T18:52:12Z",
            }
        },
    )
