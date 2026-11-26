from decimal import Decimal, InvalidOperation
from secrets import compare_digest, token_hex
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.auth import get_current_user
from app.config import get_settings
from app.core.mpesa import (
    MpesaError,
    initiate_stk_push,
    normalize_ke_phone,
    validate_stk_amount,
)
from app.core.sms import send_escrow_funded_sms
from app.database import get_db
from app.models.job import JobRequest, JobStatus
from app.models.payment import Payment, PaymentStatus
from app.models.user import User, UserRole
from app.schemas.payment import (
    DarajaCallbackEnvelope,
    PaymentCallbackAck,
    PaymentInitiateRequest,
    PaymentResponse,
    PaymentSTKPushResponse,
)


router = APIRouter(prefix="/payments", tags=["payments"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _callback_items(callback: DarajaCallbackEnvelope) -> dict[str, Any]:
    metadata = callback.body.stk_callback.callback_metadata
    if metadata is None:
        return {}
    return {item.name: item.value for item in metadata.items}


async def _apply_callback(
    session: AsyncSession,
    callback: DarajaCallbackEnvelope,
    background_tasks: BackgroundTasks,
) -> Payment:
    stk_callback = callback.body.stk_callback
    payment = await session.scalar(
        select(Payment)
        .where(Payment.checkout_request_id == stk_callback.checkout_request_id)
        .options(
            selectinload(Payment.customer),
            selectinload(Payment.fundi),
        )
        .with_for_update()
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment for this M-Pesa checkout was not found.",
        )
    if (
        payment.merchant_request_id is not None
        and payment.merchant_request_id != stk_callback.merchant_request_id
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The M-Pesa callback does not match the payment request.",
        )

    if payment.status != PaymentStatus.PENDING:
        return payment

    notification_phones: tuple[str, str] | None = None
    if stk_callback.result_code == 0:
        items = _callback_items(callback)
        receipt_number = items.get("MpesaReceiptNumber")
        callback_amount = items.get("Amount")
        if not isinstance(receipt_number, str) or not receipt_number:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Successful M-Pesa callbacks must include a receipt number.",
            )
        try:
            amount = Decimal(str(callback_amount))
        except (InvalidOperation, TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Successful M-Pesa callbacks must include a valid amount.",
            ) from None
        if amount != payment.amount:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The M-Pesa callback amount does not match the payment.",
            )

        callback_phone = items.get("PhoneNumber")
        if callback_phone is not None:
            try:
                normalized_phone = normalize_ke_phone(str(callback_phone))
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The M-Pesa callback phone number is invalid.",
                ) from None
            if normalized_phone != normalize_ke_phone(payment.phone_number):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The M-Pesa callback phone does not match the payment.",
                )

        payment.status = PaymentStatus.ESCROW_HELD
        payment.mpesa_receipt_number = receipt_number
        notification_phones = (
            payment.customer.phone,
            payment.fundi.phone,
        )
    else:
        payment.status = PaymentStatus.FAILED

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This M-Pesa receipt has already been applied.",
        ) from None
    await session.refresh(payment)
    if notification_phones is not None:
        for phone in notification_phones:
            background_tasks.add_task(
                send_escrow_funded_sms,
                phone,
                payment.job_id,
            )
    return payment


@router.post(
    "/stk-push",
    response_model=PaymentSTKPushResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_payment(
    request: PaymentInitiateRequest,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> PaymentSTKPushResponse:
    """Start an authenticated customer's payment for an accepted job."""

    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can initiate job payments.",
        )

    job = await session.scalar(
        select(JobRequest)
        .where(
            JobRequest.id == request.job_id,
            JobRequest.is_active.is_(True),
        )
        .options(selectinload(JobRequest.fundi_profile))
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
            detail="You can only pay for your own job requests.",
        )
    if job.status != JobStatus.ACCEPTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A fundi must accept the job before payment is initiated.",
        )
    if job.budget is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Set a job budget before starting payment.",
        )

    phone_number = request.phone_number or current_user.phone
    try:
        normalized_phone = normalize_ke_phone(phone_number)
        validate_stk_amount(Decimal(job.budget))
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from None

    latest_payment = await session.scalar(
        select(Payment)
        .where(Payment.job_id == job.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .limit(1)
        .with_for_update()
    )
    if (
        latest_payment is not None
        and latest_payment.status != PaymentStatus.FAILED
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A non-failed payment already exists for this job.",
        )

    payment = Payment(
        job_id=job.id,
        customer_id=current_user.id,
        fundi_id=job.fundi_profile.user_id,
        amount=Decimal(job.budget),
        phone_number=normalized_phone,
        status=PaymentStatus.PENDING,
    )
    session.add(payment)
    await session.commit()
    await session.refresh(payment)

    try:
        stk_result = await initiate_stk_push(
            phone_number=normalized_phone,
            amount=payment.amount,
            account_reference=f"JOB{job.id}",
            transaction_description="FUNDISAFI",
        )
    except MpesaError as error:
        payment.status = PaymentStatus.FAILED
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from None

    payment.merchant_request_id = stk_result.merchant_request_id
    payment.checkout_request_id = stk_result.checkout_request_id
    await session.commit()
    await session.refresh(payment)
    return PaymentSTKPushResponse(
        payment=PaymentResponse.model_validate(payment),
        customer_message=stk_result.customer_message,
        simulated=stk_result.simulated,
    )


@router.post("/callback", response_model=PaymentCallbackAck)
async def mpesa_callback(
    callback: DarajaCallbackEnvelope,
    session: DatabaseSession,
    background_tasks: BackgroundTasks,
    token: Annotated[str, Query(min_length=32, max_length=128)],
) -> PaymentCallbackAck:
    """Receive a Daraja callback authenticated by the configured URL token."""

    settings = get_settings()
    expected_token = settings.mpesa_callback_token
    if expected_token is None or not compare_digest(
        token,
        expected_token.get_secret_value(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid M-Pesa callback token.",
        )

    await _apply_callback(session, callback, background_tasks)
    return PaymentCallbackAck()


@router.post(
    "/{payment_id}/release",
    response_model=PaymentResponse,
)
async def release_payment(
    payment_id: int,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> PaymentResponse:
    """Record customer release approval for a completed job's held payment."""

    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can release a held payment.",
        )

    payment_reference = await session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
    )
    if payment_reference is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )

    job = await session.scalar(
        select(JobRequest)
        .where(JobRequest.id == payment_reference.job_id)
        .with_for_update()
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The payment's job request was not found.",
        )
    if job.customer_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can release payments only for your own jobs.",
        )
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Escrow can be released only after the job is completed.",
        )

    payment = await session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )
    if payment.customer_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can release payments only for your own jobs.",
        )
    if payment.status != PaymentStatus.ESCROW_HELD:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only held payments can be released.",
        )

    payment.status = PaymentStatus.RELEASED
    await session.commit()
    await session.refresh(payment)
    return PaymentResponse.model_validate(payment)


@router.get(
    "/job/{job_id}",
    response_model=list[PaymentResponse],
)
async def list_job_payments(
    job_id: int,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> list[PaymentResponse]:
    """Return payment attempts to the job's customer or assigned fundi."""

    job = await session.scalar(
        select(JobRequest)
        .where(JobRequest.id == job_id)
        .options(selectinload(JobRequest.fundi_profile))
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job request not found.",
        )

    is_customer = (
        current_user.role == UserRole.CUSTOMER
        and job.customer_id == current_user.id
    )
    is_assigned_fundi = (
        current_user.role == UserRole.FUNDI
        and job.fundi_profile.user_id == current_user.id
    )
    if not is_customer and not is_assigned_fundi:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to view payments for this job.",
        )

    payments = await session.scalars(
        select(Payment)
        .where(Payment.job_id == job_id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
    )
    return [PaymentResponse.model_validate(payment) for payment in payments]


@router.post(
    "/{payment_id}/simulate-confirm",
    response_model=PaymentResponse,
)
async def simulate_confirm(
    payment_id: int,
    session: DatabaseSession,
    background_tasks: BackgroundTasks,
    current_user: CurrentUser,
) -> PaymentResponse:
    """Simulate successful PIN confirmation in development mock or sandbox."""

    settings = get_settings()
    if (
        settings.app_env.lower() != "development"
        or settings.mpesa_env not in {"mock", "sandbox"}
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment confirmation simulation is disabled.",
        )
    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only customers can simulate their payment confirmation.",
        )

    payment = await session.scalar(
        select(Payment)
        .where(
            Payment.id == payment_id,
            Payment.customer_id == current_user.id,
        )
        .with_for_update()
    )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )
    if payment.status != PaymentStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending payments can be confirmed.",
        )
    if payment.checkout_request_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The payment has no M-Pesa checkout request.",
        )

    receipt_number = f"SIM{token_hex(5).upper()}"
    stk_callback: dict[str, Any] = {
        "MerchantRequestID": payment.merchant_request_id or "mock-merchant",
        "CheckoutRequestID": payment.checkout_request_id,
        "ResultCode": 0,
        "ResultDesc": "The simulated payment was confirmed.",
    }
    stk_callback["CallbackMetadata"] = {
        "Item": [
            {"Name": "Amount", "Value": int(payment.amount)},
            {"Name": "MpesaReceiptNumber", "Value": receipt_number},
            {"Name": "PhoneNumber", "Value": int(payment.phone_number)},
        ]
    }

    callback = DarajaCallbackEnvelope.model_validate(
        {"Body": {"stkCallback": stk_callback}}
    )
    updated_payment = await _apply_callback(
        session,
        callback,
        background_tasks,
    )
    return PaymentResponse.model_validate(updated_payment)
