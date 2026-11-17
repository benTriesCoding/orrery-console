"""Every enumeration in the canonical model (requirements 5.3), plus a few it implies.

Values are lowercase snake_case strings. They are stable API values: the
frontend translates them through i18n keys, so never rename one casually.
StrEnum members compare equal to their string value ("drt" == FleetType.DRT).
"""

from enum import StrEnum

# ---------------------------------------------------------------- requirements 5.3


class FleetType(StrEnum):
    DRT = "drt"
    TAXI = "taxi"  # reserved
    DELIVERY = "delivery"  # reserved
    AUTONOMOUS = "autonomous"  # reserved
    UAM = "uam"  # reserved
    PBV = "pbv"  # reserved


class VehicleStatus(StrEnum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    INACTIVE = "inactive"


class FuelType(StrEnum):
    DIESEL = "diesel"
    GASOLINE = "gasoline"
    LPG = "lpg"
    CNG = "cng"
    HYBRID = "hybrid"
    ELECTRIC = "electric"
    HYDROGEN = "hydrogen"


class LiveStatus(StrEnum):
    OFFLINE = "offline"
    IDLE = "idle"
    IN_SERVICE = "in_service"
    ON_BREAK = "on_break"
    RETURNING = "returning"


class StopCallType(StrEnum):
    ON_DEMAND = "on_demand"
    RESERVATION = "reservation"
    BOTH = "both"


class StopCategory(StrEnum):
    EXISTING = "existing"
    NEW = "new"
    TEMPORARY = "temporary"


class StopStatus(StrEnum):
    PERMANENT = "permanent"
    TEMPORARY = "temporary"
    INACTIVE = "inactive"


class AreaKind(StrEnum):
    BOUNDARY = "boundary"
    GREEN_ZONE = "green_zone"
    RESTRICTED = "restricted"
    OTHER = "other"


class BookingType(StrEnum):
    ON_DEMAND = "on_demand"
    RESERVATION = "reservation"


class CallChannel(StrEnum):
    APP = "app"
    PHONE = "phone"
    STAFF = "staff"


class CallStatus(StrEnum):
    REQUESTED = "requested"
    ASSIGNED = "assigned"
    WAITING_PICKUP = "waiting_pickup"
    ON_BOARD = "on_board"
    COMPLETED = "completed"
    CANCELLED_RIDER = "cancelled_rider"
    CANCELLED_SYSTEM = "cancelled_system"
    NO_SHOW = "no_show"


class CallOutcome(StrEnum):
    """How a call ended, for the Statistics charts (FR-STAT-04); open = not ended yet."""

    COMPLETED = "completed"
    CANCELLED_RIDER = "cancelled_rider"
    CANCELLED_SYSTEM = "cancelled_system"
    NO_SHOW = "no_show"
    OPEN = "open"


class EventType(StrEnum):
    CALL_CREATED = "call_created"
    DISPATCH_ASSIGNED = "dispatch_assigned"
    VEHICLE_ARRIVED = "vehicle_arrived"
    PASSENGER_BOARDED = "passenger_boarded"
    PASSENGER_ALIGHTED = "passenger_alighted"
    VEHICLE_DEPARTED = "vehicle_departed"
    CALL_CANCELLED = "call_cancelled"
    NO_SHOW = "no_show"
    VEHICLE_STATUS_CHANGED = "vehicle_status_changed"


class ScheduleBlockKind(StrEnum):
    PREP_WRAPUP = "prep_wrapup"
    IN_SERVICE = "in_service"
    BREAK = "break"
    RESERVED_SERVICE = "reserved_service"
    ROUTE_RESERVATION = "route_reservation"
    FIXED_ROUTE = "fixed_route"


class SignupType(StrEnum):
    APP_EMAIL = "app_email"
    APP_PHONE = "app_phone"
    APP_SOCIAL = "app_social"
    STAFF_REGISTERED = "staff_registered"


class InquiryType(StrEnum):
    PAYMENT = "payment"
    USAGE = "usage"
    LOST_ITEM = "lost_item"
    DRIVER = "driver"
    OTHER = "other"


class Role(StrEnum):
    ADMIN = "admin"
    REGION = "region"
    OPERATOR = "operator"
    COUNSELOR = "counselor"


# ------------------------------------------- implied by requirements 5.2 / 8 (not listed in 5.3)


class DistanceUnit(StrEnum):
    KM = "km"
    MI = "mi"


class FuelEfficiencyUnit(StrEnum):
    KM_PER_L = "km_per_l"
    KM_PER_KWH = "km_per_kwh"
    KM_PER_KG = "km_per_kg"  # hydrogen vehicles
    MPG = "mpg"


class PassengerStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    WITHDRAWN = "withdrawn"


class ScheduleStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"


class InquiryStatus(StrEnum):
    PENDING = "pending"
    ANSWERED = "answered"


class ContentKind(StrEnum):
    BANNER = "banner"
    SPOT_BUBBLE = "spot_bubble"
    POPUP = "popup"
    NOTICE = "notice"
    FAQ = "faq"


class ContentStatus(StrEnum):
    ON = "on"
    OFF = "off"


class PopupType(StrEnum):
    IMAGE = "image"
    TEXT = "text"


class AppKind(StrEnum):
    RIDER = "rider"
    DRIVER = "driver"


class AppPlatform(StrEnum):
    ANDROID = "android"
    IOS = "ios"


class ScheduledChangeType(StrEnum):
    SCHEDULE = "schedule"
    STOPS = "stops"
    SERVICE_AREAS = "service_areas"
    OPERATING_RULES = "operating_rules"


class ScheduledChangeStatus(StrEnum):
    SCHEDULED = "scheduled"
    APPLIED = "applied"
    FAILED = "failed"


class SuspensionScopeType(StrEnum):
    REGION = "region"
    SERVICE_AREA = "service_area"
    STOP = "stop"
    VEHICLE = "vehicle"


class SuspensionInactiveType(StrEnum):
    ALL_SERVICE = "all_service"
    ON_DEMAND = "on_demand"
    RESERVATION = "reservation"


class SuspensionStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    ENDED = "ended"


class PermissionModule(StrEnum):
    """Sidebar modules from the permission matrix (requirements 8.1), plus "pii" for pii.reveal."""

    DASHBOARD = "dashboard"
    OPERATIONS = "operations"
    FLEET = "fleet"
    APP_CONTENT = "app_content"
    MAP = "map"
    CUSTOMER_CENTER = "customer_center"
    ACCOUNTS = "accounts"
    PASSENGERS = "passengers"
    STATISTICS = "statistics"
    ADMINISTRATION = "administration"
    PII = "pii"


class PermissionAction(StrEnum):
    VIEW = "view"
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"
    EXPORT = "export"
    REVEAL = "reveal"  # only meaningful for module "pii" (pii.reveal)


class SortDirection(StrEnum):
    ASC = "asc"
    DESC = "desc"


class AuditAction(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    STATUS_CHANGE = "status_change"
    LOGIN = "login"
    LOGOUT = "logout"
    PII_REVEAL = "pii_reveal"
    PASSWORD_RESET = "password_reset"
    PASSWORD_CHANGE = "password_change"
    PUBLISH = "publish"
    APPLY = "apply"  # a scheduled change applied at its time (FR-ADM-01)
