from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PaymentStatus


class PaymentInitiateRequest(BaseModel):
    job_id: int = Field(gt=0, examples=[42])
    phone_number: str | None = Field(
        default=None,
        min_length=9,
        max_length=16,
        examples=["0712345678"],
        description="Kenyan mobile number; omitted to use the account number.",
    )


class PaymentResponse(BaseModel):
    id: int
    job_id: int
    customer_id: int
    fundi_id: int
    amount: Decimal
    phone_number: str
    merchant_request_id: str | None
    checkout_request_id: str | None
    mpesa_receipt_number: str | None
    status: PaymentStatus
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentSTKPushResponse(BaseModel):
    payment: PaymentResponse
    customer_message: str
    simulated: bool


CallbackValue = Annotated[
    str | int | float | None,
    Field(validation_alias="Value"),
]


class DarajaCallbackItem(BaseModel):
    name: str = Field(validation_alias="Name")
    value: CallbackValue = None

    model_config = ConfigDict(populate_by_name=True)


class DarajaCallbackMetadata(BaseModel):
    items: list[DarajaCallbackItem] = Field(validation_alias="Item")

    model_config = ConfigDict(populate_by_name=True)


class DarajaSTKCallback(BaseModel):
    merchant_request_id: str = Field(validation_alias="MerchantRequestID")
    checkout_request_id: str = Field(validation_alias="CheckoutRequestID")
    result_code: int = Field(validation_alias="ResultCode")
    result_description: str = Field(validation_alias="ResultDesc")
    callback_metadata: DarajaCallbackMetadata | None = Field(
        default=None,
        validation_alias="CallbackMetadata",
    )

    model_config = ConfigDict(populate_by_name=True)


class DarajaCallbackBody(BaseModel):
    stk_callback: DarajaSTKCallback = Field(validation_alias="stkCallback")

    model_config = ConfigDict(populate_by_name=True)


class DarajaCallbackEnvelope(BaseModel):
    body: DarajaCallbackBody = Field(validation_alias="Body")

    model_config = ConfigDict(populate_by_name=True)


class PaymentCallbackAck(BaseModel):
    result_code: int = Field(default=0, alias="ResultCode")
    result_description: str = Field(
        default="Accepted",
        alias="ResultDesc",
    )

    model_config = ConfigDict(populate_by_name=True)
