from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.otp import (
    OTPAttemptsExceeded,
    OTPDeliveryNotConfigured,
    OTPInvalidOrExpired,
    OTPResendTooSoon,
    deliver_otp,
    otp_service,
)
from app.core.security import (
    create_access_token,
    create_registration_token,
    decode_token,
)
from app.database import get_db
from app.models.fundi import FundiProfile
from app.models.user import User, UserRole
from app.schemas.auth import (
    AuthenticatedUserResponse,
    RegisterRequest,
    SendOTPRequest,
    SendOTPResponse,
    VerifyOTPRequest,
    VerifyOTPResponse,
)
from app.schemas.user import UserResponse


router = APIRouter(prefix="/auth", tags=["authentication"])
bearer_scheme = HTTPBearer(auto_error=False)

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: DatabaseSession,
) -> User:
    """Resolve the active user represented by a signed access token."""

    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        claims = decode_token(credentials.credentials)
        if claims.get("type") != "access":
            raise unauthorized
        user_id = int(claims["sub"])
        token_role = UserRole(claims["role"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise unauthorized from None

    user = await session.get(User, user_id)
    if user is None or not user.is_active or user.role != token_role:
        raise unauthorized
    return user


@router.post(
    "/send-otp",
    response_model=SendOTPResponse,
    status_code=status.HTTP_200_OK,
)
async def send_otp(request: SendOTPRequest) -> SendOTPResponse:
    """Issue a one-time phone verification code."""

    settings = get_settings()
    try:
        code = otp_service.issue(request.phone)
    except OTPResendTooSoon:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait before requesting another verification code.",
        ) from None

    try:
        await deliver_otp(request.phone, code)
    except OTPDeliveryNotConfigured:
        otp_service.discard(request.phone)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SMS delivery is not configured.",
        ) from None

    return SendOTPResponse(
        message="If the number can receive SMS, a verification code has been sent.",
        expires_in_seconds=settings.otp_expire_minutes * 60,
        development_otp=(
            code
            if settings.app_env.lower() == "development" and settings.debug
            else None
        ),
    )


@router.post(
    "/verify-otp",
    response_model=VerifyOTPResponse,
)
async def verify_otp(
    request: VerifyOTPRequest,
    session: DatabaseSession,
) -> VerifyOTPResponse:
    """Verify a phone code and either log in or authorize registration."""

    try:
        otp_service.verify(request.phone, request.code)
    except OTPAttemptsExceeded:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect codes. Request a new verification code.",
        ) from None
    except OTPInvalidOrExpired:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The verification code is invalid or expired.",
        ) from None

    result = await session.execute(
        select(User).where(User.phone == request.phone)
    )
    user = result.scalar_one_or_none()
    if user is None:
        return VerifyOTPResponse(
            message="Phone verified. Continue by completing registration.",
            registration_token=create_registration_token(request.phone),
            requires_registration=True,
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    return VerifyOTPResponse(
        message="Phone verified successfully.",
        access_token=create_access_token(user.id, user.role),
        requires_registration=False,
    )


@router.post(
    "/register",
    response_model=AuthenticatedUserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    request: RegisterRequest,
    session: DatabaseSession,
) -> AuthenticatedUserResponse:
    """Create a customer or fundi account after phone verification."""

    try:
        claims = decode_token(request.registration_token)
        if (
            claims.get("type") != "registration"
            or claims.get("sub") != request.phone
        ):
            raise ValueError("Invalid registration token.")
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired phone verification token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    existing_user = await session.execute(
        select(User.id).where(User.phone == request.phone)
    )
    if existing_user.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this phone number already exists.",
        )

    role = UserRole(request.role.value)
    user = User(
        phone=request.phone,
        full_name=request.full_name.strip(),
        role=role,
        county=request.county,
        sub_county=request.sub_county,
    )
    if role == UserRole.FUNDI:
        user.fundi_profile = FundiProfile(
            county=request.county,
            sub_county=request.sub_county,
        )
    session.add(user)

    try:
        await session.commit()
        await session.refresh(user)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this phone number already exists.",
        ) from None

    return AuthenticatedUserResponse(
        access_token=create_access_token(user.id, user.role),
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
async def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    """Return the authenticated user's public profile."""

    return UserResponse.model_validate(current_user)

