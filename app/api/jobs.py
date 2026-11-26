from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.auth import get_current_user
from app.core.sms import (
    send_job_accepted_sms,
    send_new_job_requested_sms,
)
from app.database import get_db
from app.models.fundi import FundiProfile
from app.models.job import JobRequest, JobStatus
from app.models.user import User, UserRole
from app.schemas.job import JobRequestCreate, JobRequestResponse, JobRequestUpdate


router = APIRouter(prefix="/jobs", tags=["jobs"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def _get_job(
    session: AsyncSession,
    job_id: int,
    *,
    lock: bool = False,
) -> JobRequest:
    query = (
        select(JobRequest)
        .where(
            JobRequest.id == job_id,
            JobRequest.is_active.is_(True),
        )
        .options(
            selectinload(JobRequest.fundi_profile),
            selectinload(JobRequest.customer),
        )
    )
    if lock:
        query = query.with_for_update()
    job = await session.scalar(query)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job request not found.",
        )
    return job


def _is_assigned_fundi(job: JobRequest, user: User) -> bool:
    return (
        user.role == UserRole.FUNDI
        and job.fundi_profile.user_id == user.id
    )


def _ensure_job_participant(job: JobRequest, user: User) -> None:
    is_customer = (
        user.role == UserRole.CUSTOMER
        and job.customer_id == user.id
    )
    if not is_customer and not _is_assigned_fundi(job, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access this job request.",
        )


@router.post(
    "",
    response_model=JobRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_job(
    job_data: JobRequestCreate,
    background_tasks: BackgroundTasks,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> JobRequestResponse:
    """Create a job request as a customer for an active fundi."""

    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can create job requests.",
        )
    if job_data.customer_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A customer can only create requests for their own account.",
        )

    fundi_profile = await session.scalar(
        select(FundiProfile)
        .join(FundiProfile.user)
        .where(
            FundiProfile.id == job_data.fundi_profile_id,
            FundiProfile.is_active.is_(True),
            User.is_active.is_(True),
            User.role == UserRole.FUNDI,
        )
        .options(selectinload(FundiProfile.user))
    )
    if fundi_profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active fundi profile not found.",
        )

    job = JobRequest(
        customer_id=current_user.id,
        fundi_profile_id=fundi_profile.id,
        title=job_data.title,
        description=job_data.description,
        county=job_data.county,
        sub_county=job_data.sub_county,
        budget=job_data.budget,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    background_tasks.add_task(
        send_new_job_requested_sms,
        fundi_profile.user.phone,
        job.id,
        job.title,
    )
    return JobRequestResponse.model_validate(job)


@router.get("/me", response_model=list[JobRequestResponse])
async def list_my_jobs(
    session: DatabaseSession,
    current_user: CurrentUser,
    job_status: Annotated[JobStatus | None, Query(alias="status")] = None,
) -> list[JobRequestResponse]:
    """List active jobs associated with the authenticated customer or fundi."""

    query = select(JobRequest).where(JobRequest.is_active.is_(True))
    if current_user.role == UserRole.CUSTOMER:
        query = query.where(JobRequest.customer_id == current_user.id)
    elif current_user.role == UserRole.FUNDI:
        profile_id = await session.scalar(
            select(FundiProfile.id).where(
                FundiProfile.user_id == current_user.id
            )
        )
        if profile_id is None:
            return []
        query = query.where(JobRequest.fundi_profile_id == profile_id)
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers and fundis can list their job requests.",
        )

    if job_status is not None:
        query = query.where(JobRequest.status == job_status)

    jobs = await session.scalars(
        query.order_by(JobRequest.created_at.desc(), JobRequest.id.desc())
    )
    return [JobRequestResponse.model_validate(job) for job in jobs]


@router.get("/{job_id}", response_model=JobRequestResponse)
async def read_job(
    job_id: int,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> JobRequestResponse:
    """Return job details to its customer or assigned fundi."""

    job = await _get_job(session, job_id)
    _ensure_job_participant(job, current_user)
    return JobRequestResponse.model_validate(job)


@router.patch(
    "/{job_id}/status",
    response_model=JobRequestResponse,
)
async def update_job_status(
    job_id: int,
    update: JobRequestUpdate,
    background_tasks: BackgroundTasks,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> JobRequestResponse:
    """Apply a permitted job status transition."""

    if update.status is None or update.model_fields_set != {"status"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide only the status field.",
        )

    job = await _get_job(session, job_id, lock=True)
    desired_status = JobStatus(update.status.value)

    if _is_assigned_fundi(job, current_user):
        allowed_transitions = {
            JobStatus.PENDING: {JobStatus.ACCEPTED, JobStatus.CANCELLED},
            JobStatus.ACCEPTED: {
                JobStatus.IN_PROGRESS,
                JobStatus.COMPLETED,
            },
            JobStatus.IN_PROGRESS: {JobStatus.COMPLETED},
        }
        allowed = allowed_transitions.get(job.status, set())
    elif (
        current_user.role == UserRole.CUSTOMER
        and job.customer_id == current_user.id
    ):
        allowed = (
            {JobStatus.CANCELLED}
            if job.status == JobStatus.PENDING
            else set()
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to update this job request.",
        )

    if desired_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot change job status from '{job.status.value}' "
                f"to '{desired_status.value}'."
            ),
        )

    job.status = desired_status
    await session.commit()
    await session.refresh(job)
    if desired_status == JobStatus.ACCEPTED:
        background_tasks.add_task(
            send_job_accepted_sms,
            job.customer.phone,
            job.id,
        )
    return JobRequestResponse.model_validate(job)
