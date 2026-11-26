import logging
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.mpesa import normalize_ke_phone
from app.core.sms import SMSDeliveryError, send_job_accepted_sms, send_sms
from app.database import get_db
from app.models.fundi import FundiProfile
from app.models.job import JobRequest, JobStatus
from app.models.skill import Skill
from app.models.user import User, UserRole


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ussd", tags=["ussd"])
DatabaseSession = Annotated[AsyncSession, Depends(get_db)]

_ACTIVE_JOB_STATUSES = (
    JobStatus.PENDING,
    JobStatus.ACCEPTED,
    JobStatus.IN_PROGRESS,
)


def _continue(message: str) -> PlainTextResponse:
    return PlainTextResponse(f"CON {message}")


def _end(message: str) -> PlainTextResponse:
    return PlainTextResponse(f"END {message}")


def _menu() -> PlainTextResponse:
    return _continue(
        "FUNDISAFI\n"
        "1. Tafuta Fundi / Find a fundi\n"
        "2. Kazi Zangu / My jobs\n"
        "3. Hali Yangu / Availability"
    )


def _phone_number(value: str) -> str | None:
    try:
        return f"+{normalize_ke_phone(value)}"
    except ValueError:
        return None


def _integer(value: str) -> int | None:
    try:
        number = int(value)
    except ValueError:
        return None
    return number if number > 0 else None


async def _list_skills(session: AsyncSession) -> list[Skill]:
    skills = await session.scalars(
        select(Skill)
        .where(Skill.is_active.is_(True))
        .order_by(Skill.name)
        .limit(8)
    )
    return list(skills)


def _skill_for_choice(skills: list[Skill], choice: str) -> Skill | None:
    index = _integer(choice)
    if index is None or index > len(skills):
        return None
    return skills[index - 1]


async def _find_fundi(
    session: AsyncSession,
    phone: str,
    parts: list[str],
) -> PlainTextResponse:
    skills = await _list_skills(session)
    if not skills:
        return _end("No trades are available yet. Please try again later.")

    if len(parts) == 1:
        options = "\n".join(
            f"{index}. {skill.name[:24]}"
            for index, skill in enumerate(skills, start=1)
        )
        return _continue(f"Choose a trade:\n{options}")

    skill = _skill_for_choice(skills, parts[1])
    if skill is None:
        return _continue("Invalid trade. Enter a number from the trade list.")
    if len(parts) == 2:
        return _continue(
            f"Enter the county or sub-county for {skill.name} "
            "(e.g. Nairobi or Westlands)."
        )
    if len(parts) != 3:
        return _end("Invalid search. Please start again.")

    area = " ".join(parts[2].split())
    if not area or len(area) > 100:
        return _continue("Enter a county or sub-county up to 100 characters.")

    profiles = await session.scalars(
        select(FundiProfile)
        .join(FundiProfile.user)
        .where(
            FundiProfile.is_active.is_(True),
            FundiProfile.is_available.is_(True),
            FundiProfile.is_verified.is_(True),
            User.is_active.is_(True),
            User.role == UserRole.FUNDI,
            FundiProfile.skills.any(Skill.id == skill.id),
            or_(
                func.lower(FundiProfile.county) == area.lower(),
                func.lower(FundiProfile.sub_county) == area.lower(),
            ),
        )
        .options(selectinload(FundiProfile.user))
        .order_by(FundiProfile.id)
        .limit(3)
    )
    matches = list(profiles)
    if not matches:
        return _end(
            f"No verified, available {skill.name} fundis were found in {area}."
        )

    message_lines = [f"FUNDISAFI {skill.name} in {area}:"]
    for profile in matches:
        name = " ".join(profile.user.full_name.split())[:20]
        location = (profile.sub_county or profile.county or area)[:24]
        rate = (
            f"KES {profile.hourly_rate:.0f}/hr"
            if profile.hourly_rate is not None
            else "rate not listed"
        )
        message_lines.append(f"{name}, {location}, {rate}.")
    message_lines.append("Open FUNDISAFI to view and book.")

    await session.rollback()
    try:
        result = await send_sms(phone, " ".join(message_lines))
    except SMSDeliveryError:
        logger.exception("Unable to send USSD fundi search results.")
        return _end("We could not send the results by SMS. Please try again.")
    if result.mocked:
        return _end(
            "Search results were logged in SMS mock mode; no SMS was sent."
        )
    return _end("Your top fundi matches have been sent by SMS.")


def _job_description(job: JobRequest) -> str:
    title = " ".join(job.title.split())[:24]
    return f"#{job.id} {title} ({job.status.value})"


async def _list_fundi_jobs(
    session: AsyncSession,
    profile_id: int,
    statuses: tuple[JobStatus, ...],
) -> list[JobRequest]:
    jobs = await session.scalars(
        select(JobRequest)
        .where(
            JobRequest.fundi_profile_id == profile_id,
            JobRequest.is_active.is_(True),
            JobRequest.status.in_(statuses),
        )
        .options(selectinload(JobRequest.customer))
        .order_by(JobRequest.created_at.desc(), JobRequest.id.desc())
        .limit(3)
    )
    return list(jobs)


async def _fundi_jobs(
    session: AsyncSession,
    user: User,
    parts: list[str],
    background_tasks: BackgroundTasks,
) -> PlainTextResponse:
    profile = await session.scalar(
        select(FundiProfile).where(
            FundiProfile.user_id == user.id,
            FundiProfile.is_active.is_(True),
        )
    )
    if profile is None:
        return _end("No active fundi profile is linked to this account.")

    if len(parts) == 1:
        pending = await _list_fundi_jobs(
            session,
            profile.id,
            (JobStatus.PENDING,),
        )
        if not pending:
            active = await _list_fundi_jobs(
                session,
                profile.id,
                (JobStatus.ACCEPTED, JobStatus.IN_PROGRESS),
            )
            if not active:
                return _end("You have no active or pending jobs.")
            listings = "\n".join(_job_description(job) for job in active)
            return _end(f"Your active jobs:\n{listings}")
        listings = "\n".join(
            f"Job {job.id}: {' '.join(job.title.split())[:24]}"
            for job in pending
        )
        return _continue(
            f"Pending jobs:\n{listings}\nEnter a job ID to review it."
        )

    job_id = _integer(parts[1])
    if job_id is None:
        return _end("Enter a valid job ID.")
    if len(parts) == 2:
        job = await session.scalar(
            select(JobRequest).where(
                JobRequest.id == job_id,
                JobRequest.fundi_profile_id == profile.id,
                JobRequest.is_active.is_(True),
                JobRequest.status == JobStatus.PENDING,
            )
        )
        if job is None:
            return _end("That job is not pending or is not assigned to you.")
        title = " ".join(job.title.split())[:60]
        return _continue(
            f"Job #{job.id}: {title}\n1. Accept\n2. Reject"
        )
    if len(parts) != 3 or parts[2] not in {"1", "2"}:
        return _end("Invalid action. Enter 1 to accept or 2 to reject.")

    job = await session.scalar(
        select(JobRequest)
        .where(
            JobRequest.id == job_id,
            JobRequest.fundi_profile_id == profile.id,
            JobRequest.is_active.is_(True),
            JobRequest.status == JobStatus.PENDING,
        )
        .options(selectinload(JobRequest.customer))
        .with_for_update()
    )
    if job is None:
        return _end("That job is no longer pending or assigned to you.")

    if parts[2] == "1":
        job.status = JobStatus.ACCEPTED
        await session.commit()
        background_tasks.add_task(
            send_job_accepted_sms,
            job.customer.phone,
            job.id,
        )
        return _end(f"You accepted job #{job.id}.")

    job.status = JobStatus.CANCELLED
    await session.commit()
    return _end(f"You rejected job #{job.id}.")


async def _customer_jobs(
    session: AsyncSession,
    user: User,
) -> PlainTextResponse:
    jobs = await session.scalars(
        select(JobRequest)
        .where(
            JobRequest.customer_id == user.id,
            JobRequest.is_active.is_(True),
            JobRequest.status.in_(_ACTIVE_JOB_STATUSES),
        )
        .order_by(JobRequest.created_at.desc(), JobRequest.id.desc())
        .limit(3)
    )
    listings = list(jobs)
    if not listings:
        return _end("You have no pending or active jobs.")
    return _end(
        "Your jobs:\n"
        + "\n".join(_job_description(job) for job in listings)
    )


async def _my_jobs(
    session: AsyncSession,
    user: User,
    parts: list[str],
    background_tasks: BackgroundTasks,
) -> PlainTextResponse:
    if user.role == UserRole.CUSTOMER:
        if len(parts) != 1:
            return _end("Invalid job menu response. Please start again.")
        return await _customer_jobs(session, user)
    if user.role == UserRole.FUNDI:
        return await _fundi_jobs(session, user, parts, background_tasks)
    return _end("The jobs menu is available to customers and fundis.")


async def _toggle_availability(
    session: AsyncSession,
    user: User,
) -> PlainTextResponse:
    if user.role != UserRole.FUNDI:
        return _end("Availability controls are for fundi accounts only.")
    profile = await session.scalar(
        select(FundiProfile)
        .where(
            FundiProfile.user_id == user.id,
            FundiProfile.is_active.is_(True),
        )
        .with_for_update()
    )
    if profile is None:
        return _end("No active fundi profile is linked to this account.")

    profile.is_available = not profile.is_available
    await session.commit()
    state = (
        "available / uko tayari"
        if profile.is_available
        else "unavailable / haupatikani"
    )
    return _end(f"Your availability is now {state}.")


@router.post("/callback", response_class=PlainTextResponse)
async def ussd_callback(
    session: DatabaseSession,
    background_tasks: BackgroundTasks,
    session_id: Annotated[str, Form(alias="sessionId")],
    phone_number: Annotated[str, Form(alias="phoneNumber")],
    service_code: Annotated[str, Form(alias="serviceCode")],
    text: Annotated[str, Form()] = "",
    token: Annotated[str | None, Query()] = None,
) -> PlainTextResponse:
    """Handle an Africa's Talking-style URL-encoded USSD callback."""

    del session_id, service_code
    settings = get_settings()
    expected_token = settings.at_ussd_callback_token
    expected_token_value = (
        expected_token.get_secret_value().strip()
        if expected_token is not None
        else ""
    )
    if not expected_token_value:
        if settings.app_env.lower() != "development":
            logger.error("USSD callback token is not configured.")
            return _end("The service is temporarily unavailable.")
    elif token is None or not compare_digest(
        token,
        expected_token_value,
    ):
        return _end("Invalid USSD callback credentials.")

    phone = _phone_number(phone_number)
    if phone is None:
        return _end("Enter a valid Kenyan mobile number.")
    user = await session.scalar(
        select(User).where(
            User.phone == phone,
            User.is_active.is_(True),
        )
    )
    if user is None:
        return _end(
            "No active FUNDISAFI account is linked to this phone number."
        )

    parts = [part.strip() for part in text.split("*")] if text else []
    if not parts or not parts[0]:
        return _menu()

    try:
        if parts[0] == "1":
            return await _find_fundi(session, phone, parts)
        if parts[0] == "2":
            return await _my_jobs(
                session,
                user,
                parts,
                background_tasks,
            )
        if parts[0] == "3" and len(parts) == 1:
            return await _toggle_availability(session, user)
        return _end("Invalid choice. Dial again to open the main menu.")
    except SQLAlchemyError:
        await session.rollback()
        logger.exception("USSD callback database operation failed.")
        return _end("The service is temporarily unavailable. Please try again.")
