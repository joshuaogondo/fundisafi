from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.fundi import FundiProfile
from app.models.job import JobRequest, JobStatus
from app.models.review import Review
from app.models.user import User, UserRole
from app.schemas.review import ReviewCreate, ReviewResponse


router = APIRouter(tags=["reviews"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post(
    "/reviews",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_review(
    review_data: ReviewCreate,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> ReviewResponse:
    """Create one review for the authenticated customer's completed job."""

    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can submit reviews.",
        )
    if review_data.customer_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A customer can only submit a review for their own account.",
        )

    job = await session.scalar(
        select(JobRequest)
        .where(
            JobRequest.id == review_data.job_request_id,
            JobRequest.is_active.is_(True),
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job request not found.",
        )
    if job.customer_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can review only your own completed jobs.",
        )
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A job can be reviewed only after it is completed.",
        )
    if review_data.fundi_profile_id != job.fundi_profile_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The review's fundi profile must match the job request.",
        )

    existing_review = await session.scalar(
        select(Review.id).where(
            Review.job_request_id == job.id,
        )
    )
    if existing_review is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job request already has a review.",
        )

    review = Review(
        job_request_id=job.id,
        customer_id=current_user.id,
        fundi_profile_id=job.fundi_profile_id,
        rating=review_data.rating,
        comment=review_data.comment,
    )
    session.add(review)
    try:
        await session.commit()
        await session.refresh(review)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job request already has a review.",
        ) from None

    return ReviewResponse.model_validate(review)


@router.get(
    "/fundis/{fundi_id}/reviews",
    response_model=list[ReviewResponse],
)
async def list_fundi_reviews(
    fundi_id: int,
    session: DatabaseSession,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[ReviewResponse]:
    """List active reviews for a public fundi profile."""

    profile_exists = await session.scalar(
        select(FundiProfile.id).where(
            FundiProfile.id == fundi_id,
            FundiProfile.is_active.is_(True),
            FundiProfile.user.has(
                and_(
                    User.is_active.is_(True),
                    User.role == UserRole.FUNDI,
                )
            ),
        )
    )
    if profile_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fundi profile not found.",
        )

    reviews = await session.scalars(
        select(Review)
        .join(Review.job_request)
        .where(
            Review.fundi_profile_id == fundi_id,
            Review.is_active.is_(True),
            JobRequest.status == JobStatus.COMPLETED,
        )
        .order_by(Review.created_at.desc(), Review.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return [ReviewResponse.model_validate(review) for review in reviews]
