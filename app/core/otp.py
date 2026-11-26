import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

from app.config import get_settings


class OTPError(Exception):
    """Base exception for OTP operations."""


class OTPResendTooSoon(OTPError):
    """Raised when a new code is requested before the cooldown expires."""


class OTPInvalidOrExpired(OTPError):
    """Raised when a code is incorrect, expired, or has no active challenge."""


class OTPAttemptsExceeded(OTPError):
    """Raised after too many incorrect code submissions."""


class OTPDeliveryNotConfigured(OTPError):
    """Raised when no SMS provider is configured outside debug mode."""


@dataclass
class _OTPChallenge:
    code_digest: str
    expires_at: float
    resend_after: float
    attempts: int = 0


class OTPService:
    """Short-lived, process-local OTP challenges for development/MVP use."""

    def __init__(self) -> None:
        self._challenges: dict[str, _OTPChallenge] = {}
        self._resend_after: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _digest(phone: str, code: str) -> str:
        secret = get_settings().jwt_secret_key.get_secret_value().encode()
        message = f"{phone}:{code}".encode()
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def issue(self, phone: str) -> str:
        """Create and store a six-digit OTP, enforcing resend cooldown."""

        settings = get_settings()
        now = time.monotonic()
        with self._lock:
            expired_phones = [
                stored_phone
                for stored_phone, resend_after in self._resend_after.items()
                if now >= resend_after
            ]
            for stored_phone in expired_phones:
                self._resend_after.pop(stored_phone, None)

            resend_after = self._resend_after.get(phone)
            if resend_after is not None and now < resend_after:
                raise OTPResendTooSoon

            code = f"{secrets.randbelow(1_000_000):06d}"
            next_resend_at = now + settings.otp_resend_cooldown_seconds
            self._challenges[phone] = _OTPChallenge(
                code_digest=self._digest(phone, code),
                expires_at=now + settings.otp_expire_minutes * 60,
                resend_after=next_resend_at,
            )
            self._resend_after[phone] = next_resend_at
            return code

    def verify(self, phone: str, code: str) -> None:
        """Verify and consume a valid, unexpired OTP challenge."""

        settings = get_settings()
        now = time.monotonic()
        with self._lock:
            challenge = self._challenges.get(phone)
            if challenge is None or now >= challenge.expires_at:
                self._challenges.pop(phone, None)
                raise OTPInvalidOrExpired

            if not hmac.compare_digest(
                challenge.code_digest,
                self._digest(phone, code),
            ):
                challenge.attempts += 1
                if challenge.attempts >= settings.otp_max_attempts:
                    self._challenges.pop(phone, None)
                    raise OTPAttemptsExceeded
                raise OTPInvalidOrExpired

            self._challenges.pop(phone, None)

    def discard(self, phone: str) -> None:
        """Remove a challenge if its delivery fails."""

        with self._lock:
            self._challenges.pop(phone, None)


otp_service = OTPService()


async def deliver_otp(phone: str, code: str) -> None:
    """Development delivery hook; replace with an SMS provider adapter."""

    settings = get_settings()
    if settings.app_env.lower() != "development" or not settings.debug:
        raise OTPDeliveryNotConfigured(
            "SMS delivery is not configured. Configure an SMS provider."
        )
    # Development responses return the code explicitly; do not log OTPs.
