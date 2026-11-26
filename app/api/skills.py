from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.skill import Skill
from app.models.user import User
from app.schemas.skill import SkillCreate, SkillResponse


router = APIRouter(prefix="/skills", tags=["skills"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[SkillResponse])
async def list_skills(session: DatabaseSession) -> list[SkillResponse]:
    """List active skills in alphabetical order."""

    result = await session.scalars(
        select(Skill)
        .where(Skill.is_active.is_(True))
        .order_by(Skill.name)
    )
    return [SkillResponse.model_validate(skill) for skill in result]


@router.post(
    "",
    response_model=SkillResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_skill(
    skill_data: SkillCreate,
    session: DatabaseSession,
    current_user: Annotated[User, Depends(get_current_user)],
) -> SkillResponse:
    """Create a skill; requires an authenticated user."""

    skill = Skill(
        name=skill_data.name.strip(),
        description=skill_data.description,
    )
    session.add(skill)

    try:
        await session.commit()
        await session.refresh(skill)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A skill with this name already exists.",
        ) from None

    return SkillResponse.model_validate(skill)
