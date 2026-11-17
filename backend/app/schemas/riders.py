"""Riders: passengers and their inquiries (requirements 5.2; UI in M2)."""

from pydantic import BaseModel, Field

from app.schemas.common import Email, InputModel, LongText, Phone, RegionScoped, UtcDatetime
from app.schemas.enums import InquiryStatus, InquiryType, PassengerStatus, SignupType


class Passenger(RegionScoped):
    """A rider. Minor flag only, never a birth date (NFR-PRIV-04).

    email and phone are stored in full; the API returns them masked unless the
    caller has pii.reveal (NFR-PRIV-02).
    """

    public_id: str = Field(pattern=r"^[A-Z0-9]{2,8}\d{6}$", examples=["DJ000123"])
    nickname: str = Field(min_length=1, max_length=40)
    signup_type: SignupType
    is_minor: bool = False
    email: Email | None = None
    phone: Phone | None = None
    signed_up_at: UtcDatetime
    status: PassengerStatus = PassengerStatus.ACTIVE


class PassengerIn(InputModel):
    """A rider registered by staff for a phone-in call (FR-CS-02; signup_type staff_registered).

    The provider refuses a phone number already registered in the region (phone_taken).
    """

    nickname: str = Field(min_length=1, max_length=40)
    phone: Phone
    email: Email | None = None
    is_minor: bool = False


class PassengerContact(BaseModel):
    """A passenger's full contact details, shown only on request (FR-PAX-02, pii.reveal)."""

    email: str | None = None
    phone: str | None = None


class Inquiry(RegionScoped):
    """A question a rider sent through the app, and staff's answer (FR-CS-04).

    answered_by is the console user who answered last. The last three fields are read-only
    labels for lists: the rider's public ID and nickname (from the provider) and the
    answering user's display name (from the console store, added by the API).
    """

    passenger_id: str
    type: InquiryType
    title: str = Field(min_length=1, max_length=200)
    body: LongText
    status: InquiryStatus = InquiryStatus.PENDING
    answer: LongText | None = None
    answered_by: str | None = None
    answered_at: UtcDatetime | None = None
    passenger_public_id: str | None = None
    passenger_nickname: str | None = None
    answered_by_name: str | None = None


class InquiryAnswerIn(InputModel):
    """Staff's answer to an inquiry; saving again replaces it (FR-CS-04)."""

    answer: str = Field(min_length=1, max_length=2000)
