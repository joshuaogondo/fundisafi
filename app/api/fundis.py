from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import Select

from app.api.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.fundi import FundiProfile, VerificationStatus
from app.models.skill import Skill
from app.models.user import User, UserRole
from app.schemas.fundi import (
    FundiProfileCreate,
    FundiProfileResponse,
    FundiProfileUpdate,
    FundiVerificationAdminResponse,
    FundiVerificationDecision,
    FundiVerificationRequest,
)
from app.schemas.skill import SkillResponse


router = APIRouter(prefix="/fundis", tags=["fundis"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


class FundiProfileWithSkills(FundiProfileResponse):
    """Fundi profile response including its assigned skills."""

    skills: list[SkillResponse]

    model_config = ConfigDict(from_attributes=True)


def _require_fundi(user: User) -> None:
    if user.role != UserRole.FUNDI:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is available to fundi accounts only.",
        )


def require_admin_key(
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
) -> None:
    """Protect verification review endpoints with a configured admin key."""

    settings = get_settings()
    expected_key = (
        settings.admin_api_key.get_secret_value()
        if settings.admin_api_key is not None
        else ""
    )
    if not expected_key.strip():
        expected_key = settings.secret_key.get_secret_value()
    if not expected_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin verification access is not configured.",
        )
    if x_admin_key is None or not compare_digest(x_admin_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid X-Admin-Key header is required.",
        )


async def _get_active_skills(
    session: AsyncSession,
    skill_ids: list[int],
) -> list[Skill]:
    unique_ids = list(dict.fromkeys(skill_ids))
    if not unique_ids:
        return []

    skills = list(
        await session.scalars(
            select(Skill).where(
                Skill.id.in_(unique_ids),
                Skill.is_active.is_(True),
            )
        )
    )
    skills_by_id = {skill.id: skill for skill in skills}
    if len(skills_by_id) != len(unique_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more skill IDs are invalid or inactive.",
        )
    return [skills_by_id[skill_id] for skill_id in unique_ids]


def _public_profiles_query() -> Select[tuple[FundiProfile]]:
    return (
        select(FundiProfile)
        .join(FundiProfile.user)
        .where(
            FundiProfile.is_active.is_(True),
            User.is_active.is_(True),
            User.role == UserRole.FUNDI,
        )
        .options(selectinload(FundiProfile.skills))
    )


@router.post(
    "/profile",
    response_model=FundiProfileWithSkills,
    status_code=status.HTTP_201_CREATED,
)
async def create_fundi_profile(
    profile_data: FundiProfileCreate,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> FundiProfileWithSkills:
    """Create the authenticated fundi's profile once."""

    _require_fundi(current_user)
    if profile_data.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A fundi can only create their own profile.",
        )

    existing = await session.scalar(
        select(FundiProfile.id).where(
            FundiProfile.user_id == current_user.id
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A fundi profile already exists for this account.",
        )

    skills = await _get_active_skills(session, profile_data.skill_ids)
    profile_fields = profile_data.model_dump(
        exclude={"user_id", "skill_ids"}
    )
    profile = FundiProfile(
        **profile_fields,
        user_id=current_user.id,
        skills=skills,
    )
    session.add(profile)

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A fundi profile already exists for this account.",
        ) from None

    created_profile = await session.scalar(
        select(FundiProfile)
        .where(FundiProfile.id == profile.id)
        .options(selectinload(FundiProfile.skills))
    )
    if created_profile is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The fundi profile could not be loaded after creation.",
        )
    return FundiProfileWithSkills.model_validate(created_profile)


@router.get(
    "/profile/me",
    response_model=FundiProfileWithSkills,
)
async def read_my_fundi_profile(
    session: DatabaseSession,
    current_user: CurrentUser,
) -> FundiProfileWithSkills:
    """Return the authenticated fundi's profile and skills."""

    _require_fundi(current_user)
    profile = await session.scalar(
        select(FundiProfile)
        .where(FundiProfile.user_id == current_user.id)
        .options(selectinload(FundiProfile.skills))
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found.",
        )
    return FundiProfileWithSkills.model_validate(profile)


@router.patch(
    "/profile/me",
    response_model=FundiProfileWithSkills,
)
async def update_my_fundi_profile(
    profile_data: FundiProfileUpdate,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> FundiProfileWithSkills:
    """Update profile details and, optionally, the assigned skills."""

    _require_fundi(current_user)
    profile = await session.scalar(
        select(FundiProfile)
        .where(FundiProfile.user_id == current_user.id)
        .options(selectinload(FundiProfile.skills))
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found.",
        )

    changes = profile_data.model_dump(exclude_unset=True)
    if (
        "verification_status" in changes
        or "is_verified" in changes
        or "is_active" in changes
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Verification and active status cannot be changed here.",
        )

    skill_ids = changes.pop("skill_ids", None)
    if skill_ids is not None:
        profile.skills = await _get_active_skills(session, skill_ids)
    for field, value in changes.items():
        setattr(profile, field, value)

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The profile update conflicts with existing data.",
        ) from None

    updated_profile = await session.scalar(
        select(FundiProfile)
        .where(FundiProfile.id == profile.id)
        .options(selectinload(FundiProfile.skills))
    )
    if updated_profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found after update.",
        )
    return FundiProfileWithSkills.model_validate(updated_profile)


@router.post(
    "/profile/verify-request",
    response_model=FundiProfileResponse,
)
async def submit_verification_request(
    verification_data: FundiVerificationRequest,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> FundiProfileResponse:
    """Submit identity and trade evidence for admin review."""

    _require_fundi(current_user)
    profile = await session.scalar(
        select(FundiProfile).where(FundiProfile.user_id == current_user.id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found.",
        )
    if profile.verification_status not in {
        VerificationStatus.UNVERIFIED,
        VerificationStatus.REJECTED,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This profile cannot submit another verification request.",
        )

    profile.national_id_number = verification_data.national_id_number
    profile.certificate_url = str(verification_data.certificate_url)
    profile.verification_status = VerificationStatus.PENDING
    profile.is_verified = False
    await session.commit()
    await session.refresh(profile)
    return FundiProfileResponse.model_validate(profile)


@router.get(
    "/admin/pending-verifications",
    response_model=list[FundiVerificationAdminResponse],
    dependencies=[Depends(require_admin_key)],
)
async def list_pending_verifications(
    session: DatabaseSession,
) -> list[FundiVerificationAdminResponse]:
    """List pending identity and certificate submissions for an admin."""

    profiles = await session.scalars(
        select(FundiProfile)
        .where(FundiProfile.verification_status == VerificationStatus.PENDING)
        .options(selectinload(FundiProfile.user))
        .order_by(FundiProfile.created_at, FundiProfile.id)
    )
    return [
        FundiVerificationAdminResponse.model_validate(profile)
        for profile in profiles.all()
    ]


@router.patch(
    "/admin/{fundi_id}/verify",
    response_model=FundiVerificationAdminResponse,
    dependencies=[Depends(require_admin_key)],
)
async def review_verification(
    fundi_id: int,
    decision: FundiVerificationDecision,
    session: DatabaseSession,
) -> FundiVerificationAdminResponse:
    """Approve or reject a pending fundi verification request."""

    profile = await session.scalar(
        select(FundiProfile)
        .where(FundiProfile.id == fundi_id)
        .options(selectinload(FundiProfile.user))
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found.",
        )
    if profile.verification_status != VerificationStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending verification requests can be reviewed.",
        )

    profile.verification_status = (
        VerificationStatus.VERIFIED
        if decision.approve
        else VerificationStatus.REJECTED
    )
    profile.is_verified = decision.approve
    await session.commit()
    await session.refresh(profile)
    return FundiVerificationAdminResponse.model_validate(profile)


@router.get("", response_model=list[FundiProfileWithSkills])
async def search_fundis(
    session: DatabaseSession,
    skill_id: Annotated[int | None, Query(gt=0)] = None,
    county: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    sub_county: Annotated[
        str | None,
        Query(min_length=1, max_length=100),
    ] = None,
    is_verified: bool | None = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[FundiProfileWithSkills]:
    """Search active fundi profiles using skill and location filters."""

    query = _public_profiles_query()
    if skill_id is not None:
        query = query.where(FundiProfile.skills.any(Skill.id == skill_id))
    if county is not None:
        query = query.where(FundiProfile.county.ilike(county.strip()))
    if sub_county is not None:
        query = query.where(FundiProfile.sub_county.ilike(sub_county.strip()))
    if is_verified is not None:
        query = query.where(FundiProfile.is_verified.is_(is_verified))

    profiles = await session.scalars(
        query.order_by(FundiProfile.id).offset(skip).limit(limit)
    )
    return [
        FundiProfileWithSkills.model_validate(profile)
        for profile in profiles.unique().all()
    ]


@router.get(
    "/{fundi_id}",
    response_model=FundiProfileWithSkills,
)
async def read_fundi(
    fundi_id: int,
    session: DatabaseSession,
) -> FundiProfileWithSkills:
    """Return the public details and skills for an active fundi."""

    profile = await session.scalar(
        _public_profiles_query().where(FundiProfile.id == fundi_id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi not found.",
        )
    return FundiProfileWithSkills.model_validate(profile)
