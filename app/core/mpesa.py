import base64
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_hex
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import httpx

from app.config import Settings, get_settings


class MpesaError(RuntimeError):
    """A Daraja request failed or returned an unusable response."""


class MpesaConfigurationError(MpesaError):
    """Daraja credentials or callback settings are incomplete."""


@dataclass(frozen=True)
class STKPushResult:
    merchant_request_id: str
    checkout_request_id: str
    response_code: str
    response_description: str
    customer_message: str
    simulated: bool = False


def normalize_ke_phone(phone_number: str) -> str:
    """Return a Kenyan mobile number in international digits-only format."""

    if not re.fullmatch(r"[+0-9\s().-]+", phone_number):
        raise ValueError("Enter a valid Kenyan mobile number.")
    digits = re.sub(r"\D", "", phone_number)
    if digits.startswith("0") and len(digits) == 10:
        digits = f"254{digits[1:]}"
    elif len(digits) == 9 and digits[0] in "17":
        digits = f"254{digits}"

    if len(digits) != 12 or not digits.startswith("254"):
        raise ValueError("Enter a valid Kenyan mobile number.")
    if digits[3] not in "17":
        raise ValueError("Enter a valid Kenyan mobile number.")
    return digits


def validate_stk_amount(amount: Decimal) -> int:
    """Validate Daraja's whole-shilling amount and return it as an integer."""

    if not amount.is_finite() or amount != amount.to_integral_value():
        raise ValueError("M-Pesa payments must be a whole number of shillings.")
    if amount < 1 or amount > 250_000:
        raise ValueError("M-Pesa payment amount must be between KES 1 and 250,000.")
    return int(amount)


def _base_url(settings: Settings) -> str:
    if settings.mpesa_env == "sandbox":
        return "https://sandbox.safaricom.co.ke"
    if settings.mpesa_env == "production":
        return "https://api.safaricom.co.ke"
    raise MpesaConfigurationError("Daraja HTTP calls are disabled in mock mode.")


def _credentials(settings: Settings) -> tuple[str, str, str, str]:
    if (
        settings.mpesa_consumer_key is None
        or settings.mpesa_consumer_secret is None
        or settings.mpesa_passkey is None
        or not settings.mpesa_shortcode
    ):
        raise MpesaConfigurationError(
            "M-Pesa Daraja credentials are not fully configured."
        )
    return (
        settings.mpesa_consumer_key.get_secret_value(),
        settings.mpesa_consumer_secret.get_secret_value(),
        settings.mpesa_shortcode,
        settings.mpesa_passkey.get_secret_value(),
    )


def _json_object(response: httpx.Response, service_name: str) -> dict[str, object]:
    try:
        response_data = response.json()
    except ValueError as error:
        raise MpesaError(f"{service_name} returned invalid JSON.") from error
    if not isinstance(response_data, dict):
        raise MpesaError(f"{service_name} returned an invalid response.")
    return response_data


def _callback_url(settings: Settings) -> str:
    if (
        settings.mpesa_callback_url is None
        or settings.mpesa_callback_token is None
    ):
        raise MpesaConfigurationError(
            "M-Pesa callback URL and token must be configured."
        )
    parsed = urlsplit(str(settings.mpesa_callback_url))
    query = parse_qsl(parsed.query, keep_blank_values=True)
    query.append(
        ("token", settings.mpesa_callback_token.get_secret_value())
    )
    return urlunsplit(parsed._replace(query=urlencode(query)))


async def generate_access_token() -> str:
    """Request a Daraja OAuth access token using configured client credentials."""

    settings = get_settings()
    if settings.mpesa_env == "mock":
        raise MpesaConfigurationError(
            "Daraja OAuth is not used in mock mode."
        )
    consumer_key, consumer_secret, _, _ = _credentials(settings)
    base_url = _base_url(settings)

    try:
        async with httpx.AsyncClient(
            timeout=settings.mpesa_timeout_seconds,
        ) as client:
            response = await client.get(
                f"{base_url}/oauth/v1/generate",
                params={"grant_type": "client_credentials"},
                auth=(consumer_key, consumer_secret),
            )
    except httpx.HTTPError as error:
        raise MpesaError("Unable to reach the M-Pesa OAuth service.") from error

    if response.is_error:
        raise MpesaError(
            f"M-Pesa OAuth request failed with HTTP {response.status_code}."
        )
    response_data = _json_object(response, "M-Pesa OAuth")

    access_token = response_data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise MpesaError("M-Pesa OAuth response did not contain an access token.")
    return access_token


async def initiate_stk_push(
    *,
    phone_number: str,
    amount: Decimal,
    account_reference: str,
    transaction_description: str,
) -> STKPushResult:
    """Start an M-Pesa STK Push, or return a mock checkout in mock mode."""

    settings = get_settings()
    phone = normalize_ke_phone(phone_number)
    whole_amount = validate_stk_amount(amount)

    if settings.mpesa_env == "mock":
        suffix = token_hex(8).upper()
        return STKPushResult(
            merchant_request_id=f"mock-merchant-{suffix}",
            checkout_request_id=f"mock-checkout-{suffix}",
            response_code="0",
            response_description="Mock STK Push accepted.",
            customer_message=(
                "Mock STK Push started. Use the mock callback endpoint "
                "to simulate its result."
            ),
            simulated=True,
        )

    _, _, shortcode, passkey = _credentials(settings)
    kenya_timezone = timezone(timedelta(hours=3))
    timestamp = datetime.now(kenya_timezone).strftime(
        "%Y%m%d%H%M%S"
    )
    password = base64.b64encode(
        f"{shortcode}{passkey}{timestamp}".encode("utf-8")
    ).decode("ascii")
    access_token = await generate_access_token()
    request_payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": settings.mpesa_transaction_type,
        "Amount": whole_amount,
        "PartyA": int(phone),
        "PartyB": shortcode,
        "PhoneNumber": int(phone),
        "CallBackURL": _callback_url(settings),
        "AccountReference": account_reference[:12],
        "TransactionDesc": transaction_description[:13],
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.mpesa_timeout_seconds,
        ) as client:
            response = await client.post(
                f"{_base_url(settings)}/mpesa/stkpush/v1/processrequest",
                json=request_payload,
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except httpx.HTTPError as error:
        raise MpesaError("Unable to reach the M-Pesa STK Push service.") from error

    if response.is_error:
        raise MpesaError(
            f"M-Pesa STK Push failed with HTTP {response.status_code}."
        )
    response_data = _json_object(response, "M-Pesa STK Push")

    if response_data.get("ResponseCode") != "0":
        raise MpesaError("M-Pesa did not accept the STK Push request.")

    merchant_request_id = response_data.get("MerchantRequestID")
    checkout_request_id = response_data.get("CheckoutRequestID")
    if not isinstance(merchant_request_id, str) or not isinstance(
        checkout_request_id,
        str,
    ):
        raise MpesaError("M-Pesa response did not include request identifiers.")

    return STKPushResult(
        merchant_request_id=merchant_request_id,
        checkout_request_id=checkout_request_id,
        response_code="0",
        response_description=str(
            response_data.get("ResponseDescription", "STK Push accepted.")
        ),
        customer_message=str(
            response_data.get("CustomerMessage", "Check your phone to pay.")
        ),
    )
