import logging
from dataclasses import dataclass
from typing import Literal

import httpx

from app.config import get_settings
from app.core.mpesa import normalize_ke_phone


logger = logging.getLogger(__name__)
Language = Literal["en", "sw"]
_AT_API_URLS = {
    "sandbox": "https://api.sandbox.africastalking.com/version1/messaging",
    "production": "https://api.africastalking.com/version1/messaging",
}


class SMSDeliveryError(RuntimeError):
    """Africa's Talking could not accept an SMS for delivery."""


class SMSConfigurationError(SMSDeliveryError):
    """Africa's Talking credentials or environment are misconfigured."""


@dataclass(frozen=True)
class SMSDeliveryResult:
    delivered: bool
    mocked: bool = False


def _mask_phone(phone: str) -> str:
    return f"+{phone[:3]}****{phone[-3:]}"


async def send_sms(
    phone_number: str,
    message: str,
) -> SMSDeliveryResult:
    """Send an SMS through Africa's Talking, or log a development mock."""

    try:
        normalized_phone = normalize_ke_phone(phone_number)
    except ValueError as error:
        raise SMSDeliveryError(str(error)) from error
    if not message.strip():
        raise ValueError("SMS message cannot be blank.")

    settings = get_settings()
    username = (settings.at_username or "").strip()
    api_key = (
        settings.at_api_key.get_secret_value().strip()
        if settings.at_api_key is not None
        else ""
    )
    if not username and not api_key:
        if settings.app_env.lower() != "development":
            raise SMSConfigurationError(
                "Africa's Talking credentials are required outside development."
            )
        logger.info(
            "Mock Africa's Talking SMS to %s: %s",
            _mask_phone(normalized_phone),
            message,
        )
        return SMSDeliveryResult(delivered=False, mocked=True)
    if not username or not api_key:
        raise SMSConfigurationError(
            "Set both AT_USERNAME and AT_API_KEY to send SMS."
        )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                _AT_API_URLS[settings.at_environment],
                data={
                    "username": username,
                    "to": f"+{normalized_phone}",
                    "message": message,
                },
                headers={"apiKey": api_key, "Accept": "application/json"},
            )
    except httpx.HTTPError as error:
        raise SMSDeliveryError(
            "Unable to reach the Africa's Talking SMS service."
        ) from error

    if response.is_error:
        raise SMSDeliveryError(
            "Africa's Talking rejected the SMS request "
            f"(HTTP {response.status_code})."
        )
    try:
        response_data = response.json()
    except ValueError as error:
        raise SMSDeliveryError(
            "Africa's Talking returned invalid JSON."
        ) from error
    if not isinstance(response_data, dict):
        raise SMSDeliveryError(
            "Africa's Talking returned an invalid response."
        )

    sms_data = response_data.get("SMSMessageData")
    recipients = sms_data.get("Recipients") if isinstance(sms_data, dict) else None
    if not isinstance(recipients, list) or not recipients:
        raise SMSDeliveryError(
            "Africa's Talking did not confirm an SMS recipient."
        )
    if any(
        not isinstance(recipient, dict)
        or (
            str(recipient.get("statusCode")) != "101"
            and str(recipient.get("status", "")).lower() != "success"
        )
        for recipient in recipients
    ):
        raise SMSDeliveryError(
            "Africa's Talking did not accept the SMS for delivery."
        )
    return SMSDeliveryResult(delivered=True)


def _short_title(title: str) -> str:
    return " ".join(title.split())[:70]


async def send_new_job_requested_sms(
    fundi_phone: str,
    job_id: int,
    title: str,
    language: Language = "en",
) -> SMSDeliveryResult:
    """Notify a fundi that a customer has requested a job."""

    if language == "sw":
        message = (
            f"FUNDISAFI: Kazi mpya #{job_id}: {_short_title(title)}. "
            "Ingia kuikagua na kuikubali."
        )
    else:
        message = (
            f"FUNDISAFI: New job #{job_id}: {_short_title(title)}. "
            "Sign in to review and accept."
        )
    return await send_sms(fundi_phone, message)


async def send_job_accepted_sms(
    customer_phone: str,
    job_id: int,
    language: Language = "en",
) -> SMSDeliveryResult:
    """Notify a customer that their fundi accepted the job."""

    if language == "sw":
        message = (
            f"FUNDISAFI: Fundi amekubali kazi #{job_id}. "
            "Tazama dashibodi yako kwa maelezo."
        )
    else:
        message = (
            f"FUNDISAFI: Your fundi accepted job #{job_id}. "
            "See your dashboard for details."
        )
    return await send_sms(customer_phone, message)


async def send_escrow_funded_sms(
    phone_number: str,
    job_id: int,
    language: Language = "en",
) -> SMSDeliveryResult:
    """Notify either job participant that payment is held in escrow."""

    if language == "sw":
        message = (
            f"FUNDISAFI: Malipo ya kazi #{job_id} yamehifadhiwa. "
            "Kazi inaweza kuanza; fedha zitatolewa ikikamilika."
        )
    else:
        message = (
            f"FUNDISAFI: Escrow for job #{job_id} is secured. "
            "Work may begin; funds release after completion."
        )
    return await send_sms(phone_number, message)
